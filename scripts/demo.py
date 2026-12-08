"""Synthetic only. This program never reads arbitrary original documents or makes network calls."""
import argparse
import hashlib
import json
import re
import secrets
from pathlib import Path

FIXTURES = {
    'ko': ('[고객_1]', '합성고객아', '서류 일부 접수'),
    'en': ('[customer_1]', 'Synthetic Customer A', 'Documents partially received'),
    'ja': ('[顧客_1]', '合成利用者あ', '書類を一部受領'),
}
JOB_RE = re.compile(r'[0-9a-f]{32}\Z')
STATUS = 'REVIEW_REQUIRED'
def bytehash(s):
    return hashlib.sha256(s.encode('utf-8')).hexdigest()
def data(case):
    label, value, status = FIXTURES[case]
    text = f'{label} | {value} | {status}'
    return label, value, status, text
def mask(lang, mode, dest):
    label, value, status, orig = data(lang)
    response = {'state':STATUS,'facts':{'status':status,'next_business_day_time':'15:00'}}
    if mode == 'minimal':
        return response
    # This store is for synthetic data and contains only the case ID, not the raw name.
    for _ in range(5):
        job = secrets.token_hex(16)
        prefix = f'ZPII1_{job}_'
        if prefix not in orig:
            break
    else:
        raise ValueError('no collision-free namespace')
    token = f'{prefix}{secrets.token_hex(16)}_ENDZ'
    i = len(label) + 3
    approved = orig[:i] + token + orig[i+len(value):]
    run = dest / job
    run.mkdir(mode=0o700, parents=True, exist_ok=False)
    path = run / 'masked.txt'
    path.write_text(approved, encoding='utf-8', newline='')
    (run/'synthetic-receipt.json').write_text(json.dumps({
        'lang':lang,'job':job,'token':token,'offset':i,'sha256':bytehash(approved)
    }), encoding='utf-8')
    return {**response,'job_id':job,'local_masked_file':str(path)}
def restore(job, confirmed, dest):
    if not confirmed or not JOB_RE.fullmatch(job):
        raise ValueError('restore not explicitly requested or invalid job')
    run = dest / job
    receipt = json.loads((run/'synthetic-receipt.json').read_text(encoding='utf-8'))
    if (set(receipt) != {'lang','job','token','offset','sha256'} or receipt['job']!=job
        or receipt['lang'] not in FIXTURES or not isinstance(receipt['offset'],int)
        or not re.fullmatch(f'ZPII1_{job}_[0-9a-f]{{32}}_ENDZ',receipt['token'])):
        raise ValueError('receipt mismatch')
    _, value, _, orig = data(receipt['lang'])
    masked = (run/'masked.txt').read_bytes().decode('utf-8')
    t,i=receipt['token'],receipt['offset']
    if i<0 or bytehash(masked)!=receipt['sha256'] or masked.count(t)!=1 or not masked.startswith(t,i):
        raise ValueError('masked file version, slot or count mismatch')
    restored = masked[:i]+value+masked[i+len(t):]
    if restored != orig:
        raise ValueError('synthetic template mismatch')
    target=run/'restored-local.txt'
    with target.open('x',encoding='utf-8',newline='') as stream:
        stream.write(restored)
    return {'state':'SYNTHETIC_RESTORED_LOCAL','restored_count':1,'local_file':str(target)}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    s=p.add_subparsers(dest='action',required=True)
    m=s.add_parser('mask');m.add_argument('--lang',choices=tuple(FIXTURES),required=True);m.add_argument('--mode',choices=('minimal','token'),default='minimal')
    r=s.add_parser('restore');r.add_argument('--job',required=True);r.add_argument('--confirm-synthetic-only',action='store_true')
    a=p.parse_args()
    try:
        dest=Path(__file__).resolve().parents[1]/'demo-out'
        ans=mask(a.lang,a.mode,dest) if a.action=='mask' else restore(a.job,a.confirm_synthetic_only,dest)
    except (ValueError,OSError,KeyError,TypeError):
        p.exit(2,'BLOCKED: synthetic operation prerequisites did not pass.\n')
    print(json.dumps(ans,ensure_ascii=False))
if __name__=='__main__':
    main()
