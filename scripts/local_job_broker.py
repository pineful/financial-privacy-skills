"""Optional local-only stdio broker. Stage real paths in the local terminal, not in prompts."""
import argparse
from contextlib import contextmanager
import errno
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import sys
import threading

from reversible_file import (config, digest, read_regular, write_new, WINDOWS, ADDRESS_POLICIES,
                             MAX_SOURCE, MAX_WORKBOOK, SUFFIXES)

JOB = re.compile(r'[0-9a-f]{32}\Z')
MAX_MSG = 64 * 1024
ENGINE = Path(__file__).resolve().with_name('reversible_file.py')
TOOLS = {'mask_job':'mask','restore_job':'restore-result'}


TRACE_TYPES = (PermissionError, FileExistsError, FileNotFoundError, OSError,
               ValueError, KeyError, TypeError, RuntimeError, subprocess.TimeoutExpired)
TRACE_PHASES = {
    'validate','record','scope','slot-directory','slot-init','slot-acl','slot-stat',
    'slot-open','slot-verify','slot-acquire','slot-close','claim','engine','engine-receipt',
    'hook-validate','hook-scope','hook-ticket',
}


def trace_failure(phase, exc):
    """Synthetic CI only. No exception message, job ID, file path, or contents."""
    if os.environ.get('CI')!='true' or os.environ.get('PRIVACY_CI_SYNTHETIC_TRACE')!='1' or phase not in TRACE_PHASES:
        return
    def bounded(n):
        return n if type(n) is int and 0<=n<=65535 else None
    obj={'phase':phase,'category':next((t.__name__ for t in TRACE_TYPES if isinstance(exc,t)), 'Other'),
         'errno':bounded(getattr(exc,'errno',None)),'winerror':bounded(getattr(exc,'winerror',None))}
    print('privacy-ci-trace: '+json.dumps(obj,separators=(',',':')),file=sys.stderr,flush=True)


@contextmanager
def trace_step(phase):
    try:
        yield
    except Exception as exc:
        trace_failure(phase,exc)
        raise


def protected(path, *, create=False):
    if WINDOWS:
        from windows_local_security import require_local, restrict_private, check_private
        path = require_local(path)
    if create:
        try:
            path.mkdir(mode=0o700)
            if WINDOWS:
                restrict_private(path)
        except FileExistsError:
            pass
    if path.is_symlink() or not path.is_dir():
        raise ValueError('private directory required')
    if WINDOWS:
        check_private(path)
    else:
        info = path.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('private directory required')
    return path


def job_root(create=False):
    base=config()
    # Key setup stays a separate, human-run action.
    protected(base)
    return protected(base/'jobs',create=create)


def local_path(value):
    p=Path(value)
    if WINDOWS:
        from windows_local_security import require_local
        return str(require_local(p))
    if not p.is_absolute() or p.is_symlink():
        raise ValueError('local absolute path required')
    return str(p)


def stage(root, kind, inputs):
    job=secrets.token_hex(16)
    d=protected(root/job,create=True)
    record={'kind':kind,**inputs}
    raw=json.dumps(record,ensure_ascii=False).encode()
    if not 0 < len(raw) <= MAX_MSG:
        raise ValueError('staged job size limit')
    write_new(d/'request.json',raw)
    return {'state':'STAGED_LOCAL','job_id':job}



def windows_slots(root):
    """Publish only a complete owner-only slot directory; never expose a half-initialized ACL."""
    from windows_local_security import check_private, require_local
    target=require_local(root/'.execution-slots')
    try:
        return protected(target)
    except ValueError:
        # The target may appear concurrently. Build privately; Windows rename
        # is no-replace, and the winner is checked again below.
        pass
    # The containing jobs root has already passed the private ACL check.
    # Build privately under that same NTFS directory; rename keeps object ACLs.
    staging=protected(root/('.slot-init-'+secrets.token_hex(16)),create=True)
    try:
        for i in range(4):
            write_new(staging/f'{i}.lock',b'.')
            check_private(staging/f'{i}.lock')
        try:
            os.rename(staging,target)
        except FileExistsError:
            # A concurrent initializer already published the complete directory.
            pass
        return protected(target)
    finally:
        if staging.exists():
            shutil.rmtree(staging)


@contextmanager
def execution_slot(root):
    """A nonblocking four-slot limit shared by cooperating launcher processes."""
    with trace_step('slot-directory'):
        slots = windows_slots(root) if WINDOWS else protected(root/'.execution-slots',create=True)
    for index in range(4):
        path = slots/f'{index}.lock'
        if not WINDOWS:
            with trace_step('slot-init'):
                try:
                    write_new(path,b'.')
                except FileExistsError:
                    pass
        if WINDOWS:
            with trace_step('slot-acl'):
                from windows_local_security import check_private, require_local
                path = require_local(path)
                check_private(path)
        with trace_step('slot-stat'):
            before=path.lstat()
            if (not stat.S_ISREG(before.st_mode) or before.st_size!=1
                    or (not WINDOWS and (before.st_uid!=os.getuid() or before.st_mode&0o077))):
                raise ValueError('invalid execution lock')
        with trace_step('slot-open'):
            fd = os.open(path,os.O_RDWR|getattr(os,'O_BINARY',0)|getattr(os,'O_NOFOLLOW',0))
        try:
            with trace_step('slot-verify'):
                live=os.fstat(fd)
                if not stat.S_ISREG(live.st_mode) or not os.path.samestat(live,before):
                    raise ValueError('invalid execution lock')
            with trace_step('slot-acquire'):
                if WINDOWS:
                    import msvcrt
                    lock = lambda: msvcrt.locking(fd,msvcrt.LK_NBLCK,1)
                else:
                    import fcntl
                    lock = lambda: fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                try:
                    lock()
                except OSError as exc:
                    if exc.errno not in (errno.EACCES,errno.EAGAIN,errno.EDEADLK):
                        raise
                    continue
            yield True
            return
        finally:
            with trace_step('slot-close'):
                os.close(fd)
    yield False


def run_job(root, name, arguments, *, expected_record_sha256=None):
    job=None
    phase='validate'
    try:
        candidate=arguments['job_id'] if isinstance(arguments,dict) and set(arguments)=={'job_id'} else None
        if not isinstance(candidate,str) or not JOB.fullmatch(candidate) or name not in TOOLS:
            raise ValueError('invalid request')
        job=candidate
        phase='record'
        d=protected(root/job)
        raw=read_regular(d/'request.json',MAX_MSG,private=True)
        if expected_record_sha256 is not None and hashlib.sha256(raw).hexdigest()!=expected_record_sha256:
            raise ValueError('approved request bytes changed')
        record=json.loads(raw)
        phase='scope'
        op=TOOLS[name]
        if record['kind'] != op:
            raise ValueError('wrong operation')
        if (op=='mask' and set(record)=={'kind','source','source_sha256','layout','address_policy'}
                and record['layout'] in ('auto','pairs','columns')
                and record['address_policy'] in ADDRESS_POLICIES
                and re.fullmatch(r'[0-9a-f]{64}',record['source_sha256'])):
            policy=record['address_policy']
            args=[op,local_path(record['source']),'--output-dir',str(d/'result'),'--layout',record['layout'],
                  '--address-policy',policy,'--expected-source-sha256',record['source_sha256']]
            expected='REVIEW_REQUIRED' if policy=='mask' else 'LOCAL_ONLY'
        elif op=='restore-result' and set(record)=={'kind','result','pairs','digest'} and re.fullmatch(r'[0-9a-f]{64}',record['digest']):
            path=local_path(record['result'])
            if not isinstance(record['pairs'],list) or not 1<=len(record['pairs'])<=16:
                raise ValueError('pair scope')
            args=[op,path,'--approval-digest',record['digest'],'--confirm-local-restore','--output',str(d/('restored'+Path(path).suffix.lower()))]
            for pair in record['pairs']:
                if not isinstance(pair,list) or len(pair)!=2:
                    raise ValueError('pair scope')
                args+=['--pair',*(local_path(p) for p in pair)]
            expected='RESTORED_LOCAL'
        else:
            raise ValueError('bad job scope')
        # Atomically claim only the intended action: prevent race/replay across server instances.
        phase='slot-acquire'
        with execution_slot(root) as reserved:
            if not reserved:
                return {'state':'BUSY','job_id':job}
            phase='claim'
            write_new(d/'claimed',b'local only\n')
            phase='engine'
            result=subprocess.run([sys.executable,str(ENGINE),*args],capture_output=True,timeout=90)
        if result.returncode or len(result.stdout)>MAX_MSG:
            raise ValueError('local processor did not complete')
        phase='engine-receipt'
        state=json.loads(result.stdout)['state']
        if state not in ({expected,'RESULT_RESTORED_LOCAL'} if op=='restore-result' else {expected}):
            raise ValueError('unexpected local processor status')
        return {'state':expected,'job_id':job}
    except Exception as exc:
        trace_failure(phase,exc)
        return {'state':'BLOCKED',**({'job_id':job} if job else {})}


def serve(root):
    # No environment sampling, paths, subprocess output, results or request text are echoed.
    lock=threading.Lock()
    slots=threading.BoundedSemaphore(4)

    def respond(i, result=None, error=None):
        if i is None:
            return
        outgoing={'jsonrpc':'2.0','id':i}
        outgoing.update({'error':error} if error else {'result':result})
        with lock:
            print(json.dumps(outgoing,separators=(',',':')),flush=True)

    def reply_call(i, params):
        try:
            status=run_job(root,params.get('name'),params.get('arguments'))
            respond(i,{'content':[{'type':'text','text':json.dumps(status,separators=(',',':'))}],
                       'isError':status['state']=='BLOCKED'})
        finally:
            slots.release()

    with ThreadPoolExecutor(max_workers=4) as pool:
        while True:
            line=sys.stdin.buffer.readline(MAX_MSG+1)
            if not line or len(line)>MAX_MSG:
                break
            try:
                msg=json.loads(line)
                i=msg.get('id')
                if (i is not None and type(i) not in (str,int)) or (isinstance(i,str) and len(i)>128):
                    continue
                if msg.get('jsonrpc')!='2.0' or i is None:
                    continue
                method=msg.get('method')
                params=msg.get('params',{})
                if not isinstance(params,dict):
                    raise ValueError()
                if method=='initialize':
                    version=params.get('protocolVersion')
                    supported={'2024-11-05','2025-03-26','2025-06-18','2025-11-25'}
                    respond(i,{'protocolVersion':version if version in supported else '2025-06-18',
                               'capabilities':{'tools':{}},'serverInfo':{'name':'financial-privacy-local','version':'1'}})
                elif method=='ping':
                    respond(i,{})
                elif method=='tools/list':
                    respond(i,{'tools':[{'name':tool,'description':'Run a separately staged local job. Accepts only its opaque ID.',
                      'inputSchema':{'type':'object','properties':{'job_id':{'type':'string','pattern':'^[0-9a-f]{32}$'}},
                                     'required':['job_id'],'additionalProperties':False}} for tool in TOOLS]})
                elif method=='tools/call':
                    if slots.acquire(blocking=False):
                        pool.submit(reply_call,i,params)
                    else:
                        respond(i,{'content':[{'type':'text','text':'{"state":"BUSY"}'}],'isError':True})
                else:
                    respond(i,error={'code':-32601,'message':'Unsupported method'})
            except (AttributeError, ValueError, TypeError):
                continue


def main():
    p=argparse.ArgumentParser(description=__doc__)
    modes=p.add_subparsers(dest='mode',required=True)
    modes.add_parser('serve')
    mask=modes.add_parser('stage-mask')
    mask.add_argument('source')
    mask.add_argument('--layout',choices=['auto','columns','pairs'],default='auto')
    mask.add_argument('--address-policy',choices=ADDRESS_POLICIES,default='mask')
    restore=modes.add_parser('stage-restore-result')
    restore.add_argument('result')
    restore.add_argument('--pair',nargs=2,action='append',required=True)
    restore.add_argument('--approval-digest',required=True)
    restore.add_argument('--confirm-local-restore',action='store_true')
    args=p.parse_args()
    try:
        if not WINDOWS:
            os.umask(0o077)
        root=job_root(create=True)
        if args.mode=='serve':
            serve(root)
        elif args.mode=='stage-mask':
            source=Path(local_path(args.source))
            ext=source.suffix.lower()
            if ext not in SUFFIXES | {'.xlsx'} or (args.address_policy!='mask' and ext!='.txt'):
                raise ValueError('unsupported source or policy')
            checksum=digest(read_regular(source,MAX_WORKBOOK if ext=='.xlsx' else MAX_SOURCE))
            print(json.dumps(stage(root,'mask',{'source':str(source),'source_sha256':checksum,
                  'layout':args.layout,'address_policy':args.address_policy})))
        else:
            if (not args.confirm_local_restore or not re.fullmatch(r'[0-9a-f]{64}',args.approval_digest)
                    or not 1<=len(args.pair)<=16):
                raise ValueError('approval scope is required')
            print(json.dumps(stage(root,'restore-result',{'result':local_path(args.result),
                  'pairs':[[local_path(p) for p in pair] for pair in args.pair],'digest':args.approval_digest})))
    except Exception:
        print('BLOCKED: verify local trust, paths and approval.',file=sys.stderr)
        return 2
    return 0


if __name__=='__main__':
    sys.exit(main())
