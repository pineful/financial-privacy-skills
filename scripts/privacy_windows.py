"""Windows-local launcher: pass only file path references to a named WSL2 distro."""
import argparse
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import subprocess
import sys

DISTRO = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z')
SAFE_REASON = {'WSL2_REQUIRED','PRIVATE_STORAGE_REQUIRED','AGE_REQUIRED','LOCAL_GUARD_REQUIRED','PAIR_OR_SOURCE_REVIEW_REQUIRED'}

class Blocked(Exception):
    pass

def clean(value):
    if (not isinstance(value,str) or not value or len(value)>4096
        or any(ord(c)<32 or c=='"' for c in value)):
        raise Blocked('INVALID_PATH')
    return value

def linux(value):
    path=PurePosixPath(clean(value))
    if path.root!='/' or '..' in path.parts or '\\' in value:
        raise Blocked('INVALID_PATH')
    return str(path)

def local_wsl():
    if sys.platform!='win32':
        raise Blocked('WINDOWS_LAUNCHER_REQUIRED')
    root=Path(os.environ.get('SystemRoot',r'C:\Windows'))
    for p in (root/'Sysnative'/'wsl.exe', root/'System32'/'wsl.exe'):
        if p.is_file():
            return str(p)
    raise Blocked('WSL_NOT_AVAILABLE')

def host_path(value,distro,invoke):
    value=clean(value)
    if value.startswith('/'):
        return linux(value)
    p=PureWindowsPath(value)
    if not p.is_absolute() or '..' in p.parts:
        raise Blocked('ABSOLUTE_PATH_REQUIRED')
    if p.drive.startswith('\\\\'):
        chunks=p.drive.lstrip('\\').split('\\')
        if (len(chunks)!=2 or chunks[0].casefold() not in {'wsl$','wsl.localhost'}
            or chunks[1].casefold()!=distro.casefold()):
            raise Blocked('DIFFERENT_OR_REMOTE_DISTRIBUTION')
        return linux('/'+'/'.join(p.parts[1:]))
    if not re.fullmatch(r'[A-Za-z]:',p.drive):
        raise Blocked('INVALID_WINDOWS_DRIVE')
    if sys.platform=='win32':
        import ctypes
        drive_type=ctypes.windll.kernel32.GetDriveTypeW
        drive_type.argtypes=[ctypes.c_wchar_p]
        drive_type.restype=ctypes.c_uint
        if drive_type(p.anchor)!=3: # DRIVE_FIXED
            raise Blocked('LOCAL_FIXED_DRIVE_REQUIRED')
    result=invoke(['/usr/bin/wslpath','-a','-u',str(p)])
    if result.returncode:
        raise Blocked('WINDOWS_PATH_UNAVAILABLE')
    converted=linux(result.stdout.strip())
    if not converted.startswith('/mnt/'+p.drive[0].casefold()+'/'):
        raise Blocked('UNVERIFIED_WINDOWS_MOUNT')
    return converted

def run_request(a,wsl=None,process=subprocess.run):
    wsl=wsl or local_wsl()
    if not DISTRO.fullmatch(a.distro):
        raise Blocked('INVALID_DISTRIBUTION')
    repo=linux(a.wsl_repo)
    if not repo.startswith('/home/') or len(PurePosixPath(repo).parts)<4:
        raise Blocked('INSTALL_REPO_IN_WSL_HOME')

    def invoke(args):
        return process([wsl,'--distribution',a.distro,'--exec',*args],
                       capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=120,
                       shell=False,stdin=subprocess.DEVNULL)

    args=['/usr/bin/python3','-E',repo+'/scripts/privacy_wsl_worker.py',a.action]
    if a.action=='mask':
        args += [host_path(a.source,a.distro,invoke),'--job',a.job,'--layout',a.layout]
    elif a.action=='restore':
        if not a.confirm_local_restore:
            raise Blocked('EXPLICIT_RESTORE_CONFIRMATION_REQUIRED')
        args += [host_path(a.masked,a.distro,invoke),host_path(a.mapping,a.distro,invoke),
                 '--output-name',a.output_name,'--confirm-local-restore']
    p=invoke(args)
    if not p.stdout.strip():
        raise Blocked('WSL_WORKER_UNAVAILABLE')
    try:
        receipt=json.loads(p.stdout)
    except ValueError:
        raise Blocked('UNVERIFIED_WORKER_RESPONSE')
    if not isinstance(receipt,dict):
        raise Blocked('UNVERIFIED_WORKER_RESPONSE')
    if p.returncode:
        reason=receipt.get('reason')
        raise Blocked(reason if isinstance(reason,str) and reason in SAFE_REASON else 'WSL_WORKER_BLOCKED')
    exp={'check':'WSL2_LOCAL_READY','self-test':'WSL2_SYNTHETIC_ROUNDTRIP_OK','setup-local-keys':'LOCAL_KEYS_READY',
         'mask':'REVIEW_REQUIRED','restore':'RESTORED_LOCAL'}[a.action]
    if receipt.get('environment')!='local_wsl2' or receipt.get('state')!=exp or receipt.get('network_guard')!='linux_no_new_sockets':
        raise Blocked('UNVERIFIED_WORKER_RESPONSE')
    answer={k:receipt[k] for k in ('state','environment','network_guard')}
    if a.action=='mask':
        name=receipt.get('masked','')
        if not isinstance(name,str) or not re.fullmatch(r'masked\.(txt|md|markdown|csv|tsv|json|jsonl)',name) or receipt.get('mapping')!='mapping.age':
            raise Blocked('UNVERIFIED_WORKER_RESPONSE')
        answer.update({'masked':name,'mapping':'mapping.age'})
    key = 'masked_spans' if a.action=='mask' else 'restored_spans' if a.action=='restore' else None
    if key:
        if type(receipt.get(key)) is not int or not 1<=receipt[key]<=10000:
            raise Blocked('UNVERIFIED_WORKER_RESPONSE')
        answer[key]=receipt[key]
    return answer

def parser():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--distro',required=True)
    p.add_argument('--wsl-repo',required=True)
    actions=p.add_subparsers(dest='action',required=True)
    actions.add_parser('check');actions.add_parser('self-test');actions.add_parser('setup-local-keys')
    m=actions.add_parser('mask');m.add_argument('source')
    m.add_argument('--job',required=True);m.add_argument('--layout',choices=['columns','pairs'],default='columns')
    r=actions.add_parser('restore')
    r.add_argument('masked');r.add_argument('mapping');r.add_argument('--output-name',required=True)
    r.add_argument('--confirm-local-restore',action='store_true')
    return p

def main():
    try:
        answer=run_request(parser().parse_args())
    except Blocked as e:
        print(json.dumps({'state':'BLOCKED_REVIEW_REQUIRED','reason':str(e)}))
        return 2
    except (ValueError,OSError,subprocess.SubprocessError):
        print(json.dumps({'state':'BLOCKED_REVIEW_REQUIRED','reason':'WSL_WORKER_UNAVAILABLE'}))
        return 2
    print(json.dumps(answer))
    return 0

if __name__=='__main__':
    sys.exit(main())
