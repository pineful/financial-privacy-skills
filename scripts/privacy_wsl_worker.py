"""Thin policy wrapper for running the reversible engine in a local WSL2 distro."""
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import stat
import subprocess
import sys
import tempfile

from reversible_file import mask, restore, setup
from local_no_egress import SafeArguments, require_no_egress

JOB=re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}\Z')
FILENAME=re.compile(r'[^\W_][\w .-]{0,79}\.(?:txt|md|markdown|csv|tsv|json|jsonl)\Z')

class Blocked(Exception):
    pass

def ensure_wsl2():
    kernel=Path('/proc/sys/kernel/osrelease').read_text().lower()
    if sys.platform!='linux' or 'microsoft-standard-wsl2' not in kernel:
        raise Blocked('WSL2_REQUIRED')

def filesystem(path):
    """Resolve Linux mount points rather than trusting the textual /home prefix."""
    s=Path('/proc/self/mountinfo').read_text()
    where=path.resolve()
    hits=[]
    for raw in s.splitlines():
        left,right=raw.split(' - ',1)
        loc=Path(re.sub(r'\\([0-7]{3})',lambda m:chr(int(m[1],8)),left.split()[4]))
        if where.is_relative_to(loc):
            hits.append((len(loc.parts),right.split()[0]))
    if not hits:raise Blocked('PRIVATE_STORAGE_REQUIRED')
    return max(hits)[1]

def home_path():
    home=Path(pwd.getpwuid(os.getuid()).pw_dir).resolve(strict=True)
    if (os.getuid()==0 or len(home.parts)<3 or home.parts[1]!='home'
        or filesystem(home) not in ('ext4','btrfs','xfs')):
        raise Blocked('PRIVATE_STORAGE_REQUIRED')
    return home

def secure_dir(home,sub,create=True):
    p=home
    for s in sub:
        p=p/s
        if create:
            p.mkdir(mode=0o700,exist_ok=True)
        v=p.lstat()
        if not stat.S_ISDIR(v.st_mode) or v.st_uid!=os.getuid() or v.st_mode&0o022:
            raise Blocked('PRIVATE_STORAGE_REQUIRED')
    if v.st_mode&0o077 or filesystem(p) not in ('ext4','btrfs','xfs'):
        raise Blocked('PRIVATE_STORAGE_REQUIRED')
    return p

def allowed_file(value,work):
    p=Path(value)
    if not p.is_absolute() or not p.resolve(strict=True).is_relative_to(work):
        raise Blocked('PRIVATE_STORAGE_REQUIRED')
    return p

def age_ready():
    for name in ('age','age-keygen'):
        p=shutil.which(name)
        if not p or filesystem(Path(p).resolve(strict=True)) not in ('ext4','btrfs','xfs'):
            raise Blocked('AGE_REQUIRED')
    r=subprocess.run(['age','--version'],capture_output=True,text=True,timeout=15,stdin=subprocess.DEVNULL)
    m=re.fullmatch(r'v(\d+)\.(\d+)\.(\d+)',r.stdout.strip())
    if r.returncode!=0 or not m or m[1]!='1' or int(m[2])<4:
        raise Blocked('AGE_REQUIRED')

def self_test(work,cfg):
    """Never touches operational keys or files; uses a fresh synthetic identity."""
    with tempfile.TemporaryDirectory(prefix='.self-test-',dir=work) as tmp:
        t=Path(tmp)
        os.environ['XDG_CONFIG_HOME']=str(t/'config')
        try:
            setup()
            raw='성명: 합성고객 QZWSLSELFCHECK\r\n'.encode()
            marker=b'QZWSLSELFCHECK'
            src=t/'synthetic.txt'
            src.write_bytes(raw)
            pair=t/'pair'
            mask(src,pair,'columns',None,legacy_private_pair=True)
            a=pair/'masked.txt'; b=pair/'mapping.age'
            if marker in a.read_bytes() or marker in b.read_bytes():
                raise Blocked('PAIR_OR_SOURCE_REVIEW_REQUIRED')
            restored=t/'restored.txt'
            restore(a,b,restored,True)
            if restored.read_bytes()!=raw:
                raise Blocked('PAIR_OR_SOURCE_REVIEW_REQUIRED')
        finally:
            os.environ['XDG_CONFIG_HOME']=str(cfg.parent)
    return {'state':'WSL2_SYNTHETIC_ROUNDTRIP_OK'}

def run(a):
    ensure_wsl2()
    home=home_path()
    # Avoid Windows PATH entries, WSLENV custom config, and provider credentials.
    os.environ.clear()
    os.environ.update({'HOME':str(home),'PATH':str(home/'.local'/'bin')+':/usr/local/bin:/usr/bin:/bin','LANG':'C.UTF-8'})
    os.umask(0o077)
    try:
        require_no_egress()
    except Exception:
        raise Blocked('LOCAL_GUARD_REQUIRED') from None
    age_ready()
    # Keep mask+mapping+restored files on the Linux filesystem, not DrvFS/OneDrive.
    work=secure_dir(home,['.local','share','financial-privacy','work'])
    cfg=secure_dir(home,['.config','financial-privacy'])
    os.environ['XDG_CONFIG_HOME']=str(cfg.parent)
    if a.action=='check':
        result={'state':'WSL2_LOCAL_READY'}
    elif a.action=='self-test':
        result=self_test(work,cfg)
    elif a.action=='setup-local-keys':
        result=setup()
    elif a.action=='mask':
        if not JOB.fullmatch(a.job) or '..' in a.job or not Path(a.source).is_absolute():
            raise Blocked('PRIVATE_STORAGE_REQUIRED')
        result=mask(Path(a.source),work/a.job,a.layout,None,legacy_private_pair=True)
    else:
        if not FILENAME.fullmatch(a.output_name) or '..' in a.output_name:
            raise Blocked('PRIVATE_STORAGE_REQUIRED')
        result=restore(allowed_file(a.masked,work),allowed_file(a.mapping,work),
                       work/a.output_name,a.confirm_local_restore)
    return {**result,'environment':'local_wsl2','network_guard':'linux_no_new_sockets'}

def parser():
    p=SafeArguments(description=__doc__)
    mode=p.add_subparsers(dest='action',required=True)
    mode.add_parser('check');mode.add_parser('self-test');mode.add_parser('setup-local-keys')
    m=mode.add_parser('mask');m.add_argument('source');m.add_argument('--job',required=True)
    m.add_argument('--layout',choices=['columns','pairs'],default='columns')
    r=mode.add_parser('restore');r.add_argument('masked');r.add_argument('mapping')
    r.add_argument('--output-name',required=True);r.add_argument('--confirm-local-restore',action='store_true')
    return p

def main():
    a=parser().parse_args()
    try:
        result=run(a)
    except Blocked as e:
        print(json.dumps({'state':'BLOCKED_REVIEW_REQUIRED','reason':str(e)}))
        return 2
    except Exception:
        print(json.dumps({'state':'BLOCKED_REVIEW_REQUIRED','reason':'PAIR_OR_SOURCE_REVIEW_REQUIRED'}))
        return 2
    print(json.dumps(result))
    return 0

if __name__=='__main__':
    sys.exit(main())
