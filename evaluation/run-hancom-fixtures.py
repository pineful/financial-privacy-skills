"""Generate public-release synthetic HWPX regression fixtures and check both Hancom routes."""
import argparse, hashlib, html, json, os, shutil, struct, subprocess, sys, zipfile
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('output',type=Path)
p.add_argument('--binary-fixtures',type=Path,required=True)
p.add_argument('--protected-hwp-samples',type=Path,required=True)
p.add_argument('--real-hwpx-blank',type=Path,required=True)
args=p.parse_args(); out=args.output; out.mkdir(exist_ok=True,parents=True)
S='http://www.hancom.co.kr/hwpml/2011/section'; P='http://www.hancom.co.kr/hwpml/2011/paragraph'; OPF='http://www.idpf.org/2007/opf/'
def sec(rows):
    parts=''.join('<hp:p><hp:run><hp:t>'+html.escape(r)+'</hp:t></hp:run></hp:p>' for r in rows)
    return f'<hs:sec xmlns:hs="{S}" xmlns:hp="{P}">{parts}</hs:sec>'
def hwpx(name,sections,*,manifest=True,spine=None,override=None):
    target=out/name
    all_parts={'mimetype':'application/hwp+zip','Preview/PrvText.txt':'QZHANPRVTEXT\nNEXT: 1400',
               'Scripts/DefaultJScript':'QZHANSCRIPT','BinData/text.txt':'QZHANATTACH'}
    for i,rows in enumerate(sections):all_parts[f'Contents/section{i}.xml']=sec(rows)
    choices=spine if spine is not None else list(range(len(sections)))
    m=''.join(f'<opf:item id="s{i}" href="Contents/section{i}.xml" media-type="application/xml"/>' for i in range(len(sections)))
    spine_items=''.join(f'<opf:itemref idref="s{i}" linear="yes"/>' for i in choices)
    if manifest:
        all_parts['Contents/content.hpf']=f'<opf:package xmlns:opf="{OPF}"><opf:metadata><opf:title>QZHANMETA</opf:title></opf:metadata><opf:manifest>{m}</opf:manifest><opf:spine>{spine_items}</opf:spine></opf:package>'
    all_parts.update(override or {})
    with zipfile.ZipFile(target,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for n,t in all_parts.items():z.writestr(n,t)
    return target
one=['STATUS: PARTIAL','NEXT: 1500','합성메모 QZHANXMLBODY']
h1=hwpx('QZHANFILE-1.hwpx',[one])
h2=hwpx('QZHANFILE-2.hwpx',[['NEXT: 1600','합성메모 QZHANXMLBODY'],['STATUS: RECEIVED']],spine=[1,0])
blank=hwpx('preview-only.hwpx',[['합성메모']],override={'Preview/PrvText.txt':'STATUS: PARTIAL\nNEXT: 1500'})
dup=hwpx('duplicate.hwpx',[one+['NEXT: 1600']])
no_manifest=hwpx('missing-manifest.hwpx',[one],manifest=False)
outside=hwpx('unreferenced.hwpx',[one, ['Other value']],spine=[0])
dtype=hwpx('declaration.hwpx',[one],override={'Contents/section0.xml':'<!DOCTYPE sec>'+sec(one)})
protected=hwpx('protected.hwpx',[one],override={'META-INF/encryption.xml':'<encrypted/>'})
bad=hwpx('externally-declared.hwpx',[one],override={'Contents/section0.xml':'<?xml-stylesheet href="https://example.invalid/X"?>'+sec(one)})
wrong=out/'extension-swapped.hwp';shutil.copyfile(h1,wrong)
corrupt=out/'invalid.hwp';corrupt.write_bytes(b'deliberately invalid')
source_hwp=args.binary_fixtures
cases=[(h1,'서류 일부 접수','15:00'),(h2,'서류 접수 완료','16:00'),
       (source_hwp/'QZHANFILENAME-0.hwp','서류 일부 접수','15:00'),
       (source_hwp/'QZHANFILENAME-1.hwp','서류 접수 완료','16:00')]
cases += [(x,None,None) for x in (blank,dup,no_manifest,outside,dtype,protected,bad,wrong,corrupt,
    source_hwp/'QZHANFILENAME-2.hwp',args.protected_hwp_samples/'password-12345.hwp',
    args.protected_hwp_samples/'viewtext.hwp',args.real_hwpx_blank)]
script=Path(__file__).resolve().parents[1]/'scripts/document_preview.py'
rows=[]
for f,status,time in cases:
    r=subprocess.run([sys.executable,str(script),str(f)],capture_output=True,timeout=16)
    ok=status is not None
    if ok:
        assert (r.returncode,r.stderr)==(0,b''),(f,r.stderr)
        assert json.loads(r.stdout)=={'state':'REVIEW_REQUIRED','network_guard':'linux_no_new_sockets','facts':{'status':status,'next_business_day_time':time}}
        assert b'QZHAN' not in r.stdout and f.name.encode() not in r.stdout
    else:
        assert r.returncode==2 and r.stdout==b'' and r.stderr==b'BLOCKED_REVIEW_REQUIRED: unsupported, ambiguous, or unreadable local form.\n',(f,r.returncode,r.stdout,r.stderr)
    rows.append({'file':f.name,'format':f.suffix,'raw_sha256':hashlib.sha256(f.read_bytes()).hexdigest(),'exit':r.returncode,'expected':status})
(out/'hancom-fixture-results.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps({'total':len(rows),'review_only':sum(r['exit']==0 for r in rows),'blocked':sum(r['exit']==2 for r in rows),'observed_synthetic_value_leaks':0}))
