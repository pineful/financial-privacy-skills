"""Frozen public synthetic cases. Score mask and actual dispatch separately.

Run without provider credentials. Dispatch receives only an in-process
collector. Results contain case/fragment IDs and statuses, never values.
"""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts'))

DEST = 'evaluation/offline'
CANARY = 'E-mail: shadow@example.invalid\n'


def cases():
    # Materialize field/layout families, not wording from external reports.
    formats = ('{y}-{m}-{d}', '{y}.{m}.{d}', '{y}{m}{d}', '{y}/{m}/{d}')
    for n,(day,fmt,order,layout) in enumerate(product(
            (('1956','02','29','1'), ('2004','02','29','3')), formats,
            ('forward','reverse'), ('birth','plain','fields'))):
        y,m,d,code = day
        front=fmt.format(y=y,m=m,d=d)
        rear=code+'069'+f'{n:03d}'
        if layout == 'birth':
            left,right='출생일자 '+front,'심사 코드 '+rear
        elif layout == 'fields':
            left,right='개통일 '+front,'업무 식별자 '+rear
        else:
            if order == 'reverse':
                continue  # Unlabelled reverse is not evidenced as an ID in this gate.
            left,right='대조 자료 '+front,rear
        if order == 'reverse':
            left,right=right,left
        yield f'long/{layout}/{n:02}', left+' / '+right, (front,rear)
    for n,(prefix,divider,style) in enumerate(product(
            ('생년','출생일자','생일'), (' / ', '\n- '), ('{}','**{}**','__{}__'))):
        front='720229'
        rear='2706'+f'{n:03d}'
        yield f'reverse/{n:02}', '처리 번호 '+style.format(rear)+divider+prefix+' '+style.format(front), (front,rear)
    for n,(fmt,template) in enumerate(product(formats,(
            '개통일 {} / 수납 코드 {}','승인 번호 {} / 대사일 {}',
            '- 작성일 {}\n- 관리번호 {}','메모 {} / 총액 {}원'))):
        day=fmt.format(y='2024',m='02',d='29')
        code='1706'+f'{n:03d}'  # incompatible with the explicit 2000s date
        parts=(code,day) if n%4==1 else (day,code)
        yield f'business/long/{n:02}',template.format(*parts),()
    for n,(date_label,num_label) in enumerate(product(
            ('품의일','정리일자'),('집계 건수','접수 식별자','교부 코드'))):
        yield f'business/short/{n:02}',f'{date_label} 241109 / {num_label} 3706{n:03d}',()


def delivered(prompt):
    from ai_handoff import Handoff, dispatch, MAX_BYTES
    blob=json.dumps({'prompt':prompt,'destination':DEST},ensure_ascii=False).encode()
    digest=sha256(blob).hexdigest()
    outputs=[]
    try:
        dispatch(Handoff(blob,digest),digest,DEST,outputs.append,full_input_byte_limit=MAX_BYTES)
    except ValueError:
        return None
    if outputs != [blob]:
        raise AssertionError('unexpected fixture receiver behavior')
    return json.loads(outputs[0])['prompt']


def score():
    from identity_pair_review import IdentityPairReview
    from identity_residual_review import UnresolvedIdentity
    from reversible_file import make_mask
    ledger={}
    for ident,memo,spans in cases():
        # Deliberately unmodified synthetic fixture must also face the last gate.
        original=delivered(memo)
        data=(CANARY+memo).encode()
        row={'local':None,'residual':{},'dispatch_raw':original is not None}
        reviewed=None
        try:
            raw,_=make_mask(data,'.txt','auto',prompt=True)
        except UnresolvedIdentity:
            review=IdentityPairReview(data,{},None,None,preview=True)
            plan=make_mask(data,'.txt','auto',prompt=True,identity_review=review)
            row['local']='review' if plan['locations'] and not plan['cannot_keep'] else 'hold'
            if row['local']=='review':
                chosen=IdentityPairReview(data,{},None,None,approval=plan['review_digest'],
                    business=tuple(str(x['number']) for x in plan['locations']))
                reviewed,_=make_mask(data,'.txt','auto',prompt=True,identity_review=chosen)
            raw=None
        else:
            row['local']='normal' if raw.decode().split('\n',1)[1]==memo else 'changed'
        copy=raw.decode() if raw is not None else None
        reviewed_copy=reviewed.decode() if reviewed is not None else None
        flows={'copy':copy, 'reviewed_copy':reviewed_copy, 'dispatch_raw':original,
               'dispatch_copy':delivered(copy if copy is not None else reviewed_copy)
                               if copy is not None or reviewed_copy is not None else None}
        for flow,value in flows.items():
            row['residual'][flow]=[i for i,span in enumerate(spans) if value is not None and span in value]
        ledger[ident]=row
    return ledger


def summarize(ledger):
    groups=defaultdict(Counter)
    for ident,row in ledger.items():
        m=groups[ident.rsplit('/',1)[0]]
        m[row['local']]+=1
        for path,remaining in row['residual'].items():
            m[path+'_leak_cases']+=bool(remaining)
    return dict(groups)


def gate(base, now):
    if set(base)!=set(now):
        return ['fixture IDs differ; investigate before updating the baseline']
    errors=[]
    for ident,row in now.items():
        old=base[ident]
        for path,parts in row['residual'].items():
            before=set(old['residual'][path])
            if path=='reviewed_copy':
                # A raw value already exposed before may move behind a human
                # review. A previously protected value may not move there.
                before.update(old['residual']['copy'])
            for new in sorted(set(parts)-before):
                errors.append(f'new residual: {ident} {path} fragment {new}')
        # Do not trade usable business examples for extra holds or extra
        # forced local redactions; compare each frozen ID, not just totals.
        if ident.startswith('business/'):
            rank={'normal':0,'changed':1,'review':2,'hold':3}
            if rank[row['local']]>rank[old['local']]:
                errors.append(f'new work interruption: {ident} {old["local"]} -> {row["local"]}')
    return errors


def job_summary(before, after, errors):
    target=os.environ.get('GITHUB_STEP_SUMMARY')
    if not target:
        return
    names=('normal','changed','review','hold','copy_leak_cases',
           'reviewed_copy_leak_cases','dispatch_raw_leak_cases','dispatch_copy_leak_cases')
    with Path(target).open('a',encoding='utf-8') as f:
        f.write('### Identity-note regression: historical baseline → current\n\n')
        f.write('| Fixture family | Normal | Changed | Review | Hold | Unreviewed copy residual | After local keep residual | Raw dispatch residual | Copy dispatch residual |\n')
        f.write('|---|'+'---:|'*len(names)+'\n')
        for group in sorted(before):
            f.write(f'| {group} | '+' | '.join(
                f'{before[group][n]} → {after[group][n]}' for n in names)+' |\n')
        f.write('\nCase/fragment-level checks against the accepted floor: '
                + ('FAIL' if errors else 'PASS')+'.\n')
        for item in errors:
            f.write(f'- {item}\n')


def main():
    current=score()
    if sys.argv[1:]==['--snapshot']:
        print(json.dumps(current,ensure_ascii=False,sort_keys=True,indent=2))
        return 0
    baseline=json.loads((Path(__file__).parent/'fixtures'/'identity-regression-baseline.json').read_text())
    old, floor=baseline['historical'], baseline['accepted_floor']
    print(json.dumps({'baseline':summarize(old),'accepted_floor':summarize(floor),
                      'current':summarize(current)},sort_keys=True))
    errors=gate(old,floor)+gate(floor,current)
    job_summary(summarize(old),summarize(current),errors)
    for error in errors:
        print(error,file=sys.stderr)
    return bool(errors)


if __name__=='__main__':
    sys.exit(main())
