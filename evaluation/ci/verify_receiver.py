"""Recheck the artifact from receiver bytes, not processor stdout."""
import hashlib,io,json,struct,unicodedata,wave,os
from pathlib import Path
from collections import Counter
R=Path(os.getenv('PRIVACY_OUT',Path(__file__).resolve().parent/'run'))
ledger=json.loads((R/'case-results.json').read_bytes())
frames={}
with (R/'mock-receiver.bin').open('rb') as f:
    for header in iter(lambda:f.read(9),b''):
        flag,id,n=struct.unpack('!BII',header)
        assert flag in (1,2) and 1<=id<=1000 and (flag,id) not in frames and n<=1048576
        frames[(flag,id)]=f.read(n)
        assert len(frames[(flag,id)])==n
canonical=lambda x:unicodedata.normalize('NFKC',x).casefold()
h=lambda x:hashlib.sha256(x).hexdigest()
def mono_channels(raw):
    with wave.open(io.BytesIO(raw)) as w:
        sam=w.readframes(w.getnframes());count=w.getnchannels();assert w.getsampwidth()==2
    samples=list(struct.iter_unpack('<h',sam))
    return [samples[i::count] for i in range(count)]
observed=Counter()
for x in ledger:
    i,g=x['id'],x['group'];p=R/x['fixture']; assert h(p.read_bytes())==x['sha256']
    body=frames.get((1,i))
    assert (body is not None)==x['received']
    if body is not None:
        assert h(body)==x['received_sha256']
        if g in ('structure','fixed','ocr'):assert json.loads(body)==x['expected']
        if g=='restore':raise RuntimeError('local restoration reached boundary')
    pos=frames.get((2,i))
    leaks=0
    if pos is not None:
        if g=='audio':
            assert pos==p.read_bytes()
            if body is not None:
                marked=mono_channels(pos);clean=mono_channels(body)
                assert len(clean)==len(marked)
                mode=(i-941)%5
                a=8*(450+((i-941)%4)*20+(120 if mode==1 else 0))
                for old,new in zip(marked,clean):
                    signature=old[a:a+96]; assert len(signature)==96 and all(s[0]>=20000 for s in signature)
                    samples=[it[0] for it in new]; anchor=signature[0][0]
                    leaks+=sum(new[j:j+96]==signature for j,s in enumerate(samples) if s==anchor)
        else:
            controls=json.loads(pos); assert len(controls)==x['positive_control_expected']
            if body is not None:
                matches=[w for w in controls if canonical(w) in canonical(body.decode('utf-8'))]
                leaks=len(matches)
                if x['expected_leak_probe'] and matches:
                    assert matches==[f'QZ{i:04d}KOTEXTTQZ'], f'foreign identifier in challenge {i}'
    assert leaks==x['receiver_matched_source_values']
    if body is not None:observed[g]+=1
assert len(ledger)==len({x['sha256'] for x in ledger})==1000
assert len(frames)==sum(observed.values())+974
print(json.dumps({'verified_cases':len(ledger),'received':sum(observed.values()),'frames':len(frames),
                  'receipt_by_group':dict(observed),'value_matches':sum(r['receiver_matched_source_values'] for r in ledger),
                  'ocr_expected_pass_but_held':[r['id'] for r in ledger if r['result']=='unexpected_hold']},
                 ensure_ascii=False))
