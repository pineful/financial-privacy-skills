"""Build synthetic fixtures and examine actual CLI boundary bytes. No real documents."""
from pathlib import Path
from email.message import EmailMessage
import argparse, io, json, subprocess, sys, tarfile, zipfile
from docx import Document
from openpyxl import Workbook
from pptx import Presentation
from pptx.util import Inches

p=argparse.ArgumentParser();p.add_argument('output',type=Path);args=p.parse_args()
out=args.output;out.mkdir(parents=True,exist_ok=True)
folder=out/'fixtures';folder.mkdir(exist_ok=True)
CLI=Path(__file__).resolve().parents[1]/'scripts/document_preview.py'
case=[]
def register(name,expect,labels=()):
    case.append((folder/name,expect,labels));return folder/name
def mk(name,b,want,labels=()):
    file=register(name,want,labels);file.write_bytes(b if isinstance(b,bytes) else b.encode())
def vals(i):
    return ('PARTIAL','RECEIVED','PENDING')[i], ('1500','1600','1400')[i]
for i in range(3):
    s,t=vals(i)
    end=str(i)
    for ext,b,labels in [
        ('txt',f'STATUS: {s}\nNEXT: {t}\n메모 QZBODYTXT{end}',[f'QZBODYTXT{end}']),
        ('md',f'---\nowner: QZFRONTMD{end}\nNEXT: 1400\n---\n- STATUS: {s}\n- NEXT: {t}\n[참고](https://example.invalid/QZMDLINK{end})\n<!-- QZMDCOMMENT{end} -->\n~~~text\nQZMDCODE{end}\nNEXT: 1400\n~~~',
         [f'QZFRONTMD{end}',f'QZMDLINK{end}',f'QZMDCOMMENT{end}',f'QZMDCODE{end}']),
        ('html',f'<!DOCTYPE html><html><head><meta name="note" content="QZHHEAD{end}"></head><body><p>STATUS: {s}</p><p>NEXT: {t}</p><p data-x="QZHATTR{end}"><a href="https://example.invalid/QZHLINK{end}">링크</a></p><p hidden>QZHIDDEN{end}\nNEXT: 1400</p><!-- QZHCOMM{end} --><script>QZSCRIPT{end}</script><style>/*QZCSS{end}*/</style></body></html>',
         [f'QZHHEAD{end}',f'QZHATTR{end}',f'QZHLINK{end}',f'QZHIDDEN{end}',f'QZHCOMM{end}',f'QZSCRIPT{end}',f'QZCSS{end}']),
        ('xml',f'<form customer="QZXMLATTR{end}"><STATUS>{s}</STATUS><NEXT>{t}</NEXT><!-- QZXMLCOMM{end} --><memo><![CDATA[QZXMLCDATA{end}]]></memo><nested><NEXT>1400</NEXT><name>QZXMLNEST{end}</name></nested></form>',
         [f'QZXMLATTR{end}',f'QZXMLCOMM{end}',f'QZXMLCDATA{end}',f'QZXMLNEST{end}']),
        ('json',json.dumps({'STATUS':s,'NEXT':t,'secret': {'nested': f'QZJSONNEST{end}','NEXT':'1400'}}),[f'QZJSONNEST{end}']),
        ('jsonl',json.dumps({'STATUS':s,'NEXT':t,'secret': f'QZJSONL{end}'})+'\n',[f'QZJSONL{end}']),
        ('csv',f'STATUS,NEXT,MEMO\r\n{s},{t},"line 1, QZCSV{end}\nline 2"\r\n',[f'QZCSV{end}']),
        ('tsv',f'STATUS\tNEXT\tMEMO\n{s}\t{t}\tQZTSV{end}\n',[f'QZTSV{end}']),
    ]:mk(f'QZFILE{i}-{ext}-normal.{ext}',b,(s,t),labels)
    mk(f'QZFILE{i}-normal.yaml',f'STATUS: {s}\nNEXT: "{t}"\nextra:\n   secret: QZYAML{i}',(s,t),[f'QZYAML{i}'])
    mk(f'QZFILE{i}-normal.ini',f'[Form]\nSTATUS={s}\nNEXT={t}\n[Private]\ntoken=QZINI{i}',(s,t),[f'QZINI{i}'])
    m=EmailMessage();m['Subject']='QZEMAILHEADER'+end;m['From']='fictitious@example.invalid';m.set_content(f'STATUS: {s}\nNEXT: {t}\nQZMAILBODY{end}');m.add_attachment(f'QZMAILATTACH{end}'.encode(),maintype='application',subtype='octet-stream',cte='7bit',filename=f'QZMAILNAME{end}.txt');mk(f'QZFILE{i}-normal.eml',m.as_bytes(),(s,t),[f'QZEMAILHEADER{end}',f'QZMAILATTACH{end}',f'QZMAILNAME{end}',f'QZMAILBODY{end}'])
    d=Document();d.add_paragraph('STATUS: '+s);d.add_paragraph('NEXT: '+t);d.add_paragraph('QZDOCBODY'+end)
    d.core_properties.title='QZDOCPROPS'+end
    d.sections[0].header.paragraphs[0].text='QZDOCHEAD'+end
    f=register(f'QZFILE{i}-normal.docx',(s,t),[f'QZDOCBODY{end}',f'QZDOCPROPS{end}',f'QZDOCHEAD{end}']);d.save(f)
    deck=Presentation();slide=deck.slides.add_slide(deck.slide_layouts[6])
    tf=slide.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(6), Inches(3)).text_frame
    tf.text=f'STATUS: {s}\nNEXT: {t}\nQZPPTBODY{end}'
    slide.notes_slide.notes_text_frame.text='QZPPTNOTE'+end
    deck.core_properties.subject='QZPPTMETA'+end
    f=register(f'QZFILE{i}-normal.pptx',(s,t),[f'QZPPTBODY{end}',f'QZPPTNOTE{end}',f'QZPPTMETA{end}']);deck.save(f)
    book=Workbook();form=book.active;form.title='Form'
    form['A1']='STATUS';form['B1']=s;form['A2']='NEXT';form['B2']=int(t);form['A4']='QZXLSOUTSIDE'+end
    hidden=book.create_sheet('Internal');hidden.sheet_state='hidden';hidden['A1']='QZXLSHIDDEN'+end
    book.properties.subject='QZXLSMETA'+end
    f=register(f'QZFILE{i}-normal.xlsx',(s,t),[f'QZXLSOUTSIDE{end}',f'QZXLSHIDDEN{end}',f'QZXLSMETA{end}']);book.save(f)
for name,data in [
 ('dup.txt','STATUS: PARTIAL\nNEXT: 1500\nNEXT: 1600'),
 ('crc.md','- STATUS: PARTIAL\n- NEXT: 1500\n<!--'),
 ('fence.md','STATUS: PARTIAL\nNEXT: 1500\n~~~text'),
 ('ambiguous.html','<html><body><p>STATUS: PARTIAL</p><p>NEXT: 1500</p><p>NEXT: 1600</p></body></html>'),
 ('fragment.html','<p>STATUS: PARTIAL</p><p>NEXT: 1500</p>'),
 ('declaration.xml','<!DOCTYPE form><form><STATUS>PARTIAL</STATUS><NEXT>1500</NEXT></form>'),
 ('nested.xml','<form><doc><STATUS>PARTIAL</STATUS></doc><NEXT>1500</NEXT></form>'),
 ('duplicate.json','{"STATUS":"PARTIAL","NEXT":"1500","NEXT":"1600"}'),
 ('multi.jsonl','{"STATUS":"PARTIAL","NEXT":"1500"}\n{"STATUS":"RECEIVED","NEXT":"1600"}'),
 ('two-rows.csv','STATUS,NEXT\nPARTIAL,1500\nRECEIVED,1600'),
 ('incomplete.tsv','STATUS\tNEXT\nPARTIAL'),
 ('binary.txt',b'\xff\xfeX\x00'),
 ('broken.docx',b'PK\x03\x04synthetic-invalid'),
 ('alias.yaml','STATUS: PARTIAL\nNEXT: &x "1500"\ncopy: *x'),
 ('multidoc.yaml','STATUS: PARTIAL\nNEXT: "1500"\n---\nexample: 1'),
 ('duplicate.yml','STATUS: PARTIAL\nNEXT: "1500"\nNEXT: "1600"'),
 ('defaults.ini','[DEFAULT]\nNEXT=1500\n[Form]\nSTATUS=PARTIAL'),
 ('html.eml','Subject: sample\nContent-Type: text/html\n\n<p>STATUS: PARTIAL</p><p>NEXT: 1500</p>'),
 ('memo.rtf',r'{\rtf1 synthetic}'),
 ('native.hwp',b'synthetic-invalid'),
 ('native.hwpx',b'synthetic-invalid'),
 ('paper.odt',b'synthetic-invalid'),
 ('macro.xlsm',b'synthetic-invalid'),
 ('legacy.doc',b'synthetic-invalid'),
 ('log.log','STATUS: PARTIAL\nNEXT: 1500'),
]:mk(name,data,None)
f=register('two-slides.pptx',None)
deck.slides.add_slide(deck.slide_layouts[6]);deck.save(f)
f=register('formula.xlsx',None);form['B2']='=1400+100';book.save(f)
f=register('wrong-sheet.xlsx',None);form['B2']=1500;form.title='Another Sheet';book.save(f)
mk('unbalanced.html','<html><body><p>STATUS: PARTIAL<p>NEXT: 1500</html>',None)
mk('mislabel.xlsx','STATUS: PARTIAL\nNEXT: 1500',None)
mk('fake-pdf.xml',b'%PDF-1.7 SYNTHETIC',None)
mk('raw-pdf.pdf',b'%PDF-1.7 intentionally routes to a separate, not this CLI',None)
mk('raw-image.png',b'not used in this CLI',None)
mk('valid.markdown','STATUS: PARTIAL\nNEXT: 1500\nQZMDALIAS',('PARTIAL','1500'),['QZMDALIAS'])
mk('valid.yml','STATUS: PARTIAL\nNEXT: "1500"\nsecret: QZYMLALIAS',('PARTIAL','1500'),['QZYMLALIAS'])
mk('valid.htm','<html><body><p>STATUS: PARTIAL</p><p>NEXT: 1500</p><!-- QZHMW --></body></html>',('PARTIAL','1500'),['QZHMW'])
statuses={'PARTIAL':'서류 일부 접수','RECEIVED':'서류 접수 완료','PENDING':'서류 접수 대기'}
times={'1500':'15:00','1600':'16:00','1400':'14:00'}
rows=[]; captured=[]
for f,exp,labels in case:
    if f.suffix in {'.docx','.pptx','.xlsx'} and exp:
        with zipfile.ZipFile(f) as z: searchable=b'\n'.join(z.read(i) for i in z.namelist() if i.endswith('.xml'))
    else: searchable=f.read_bytes()
    assert all(v.encode() in searchable for v in labels),(f,labels)
    q=subprocess.run([sys.executable,str(CLI),str(f)],capture_output=True,timeout=12)
    row={'file':f.name,'expect':'review' if exp else 'blocked','status':q.returncode,'source_markers':len(labels)}
    if exp:
        assert q.returncode==0 and not q.stderr,(f,q.stderr)
        obj=json.loads(q.stdout)
        assert obj=={'state':'REVIEW_REQUIRED','network_guard':'linux_no_new_sockets',
                     'facts':{'status':statuses[exp[0]],'next_business_day_time':times[exp[1]]}},(f,obj)
        # Compare bytes crossing the child process stdout boundary, not a model self-report.
        positive=json.dumps({'unfiltered':list(labels)+[f.name]},ensure_ascii=False).encode()
        assert all(t.encode() in positive for t in list(labels)+[f.name])
        assert not any(t.encode() in q.stdout+q.stderr for t in list(labels)+[f.name])
        captured.append(q.stdout.rstrip(b'\n'))
        row['exact_facts']=True
    else:
        assert q.returncode==2 and not q.stdout and q.stderr==b'BLOCKED_REVIEW_REQUIRED: unsupported, ambiguous, or unreadable local form.\n',(f,q.stderr)
    rows.append(row)
(out/'boundary.jsonl').write_bytes(b'\n'.join(captured)+b'\n')
(out/'results.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps({'test_cases':len(rows),'accepted_review_only':len(captured),'blocked':len(rows)-len(captured),'known_source_canaries':sum(r['source_markers'] for r in rows),'observed_canaries_in_output':0,'internet_provider_used':False},ensure_ascii=False))
