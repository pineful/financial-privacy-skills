"""Synthetic-only end-to-end mock receiver checks for Financial Privacy Skills."""
import array, csv, hashlib, io, json, os, re, shutil, socket, struct, subprocess, sys, threading, wave, zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from xml.sax.saxutils import escape
from PIL import Image, ImageDraw, ImageFont, PngImagePlugin
from docx import Document
from pptx import Presentation
from pptx.util import Inches
from openpyxl import Workbook
import pymupdf
ROOT=Path(__file__).resolve().parent
SRC=Path(os.getenv('PRIVACY_SRC',ROOT.parents[1])).resolve()
OUT=Path(os.getenv('PRIVACY_OUT',ROOT/'run')).resolve()
TESS=Path(os.getenv('PRIVACY_DEPS',ROOT/'deps'))/'tess'
sys.path.insert(0,str(SRC/'scripts'))
sys.path.insert(0,str(ROOT/'deps/python'))
from audio_auto import find_ranges
from audio_bleep import name_span
from ocr_ja import offline
import olefile
from document_preview import STATUS,TIMES
FONT='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
sha=lambda x:hashlib.sha256(x).hexdigest()
js=lambda x:json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'))
PROCS=int(os.getenv('PRIVACY_WORKERS','6'))
LAYOUTS=[
 ('kr',['성명','전화번호','생년월일','주소','요구내용'],['NAME','PHONE','BIRTH_DATE','ADDRESS','UNKNOWN']),
 ('ja',['氏名','電話番号','生年月日','住所','備考'],['NAME','PHONE','BIRTH_DATE','ADDRESS','FREE_TEXT']),
 ('us',['full name','taxpayer identification number','address','business name','notes'],['NAME','UNKNOWN','ADDRESS','UNKNOWN','FREE_TEXT']),
 ('financial',['고객명','계좌번호','잔액','비고','고객ID'],['NAME','ACCOUNT','FINANCIAL','FREE_TEXT','IDENTIFIER']),
 ('zh',['姓名','手机号','出生日期','银行账号','备注'],['NAME','PHONE','BIRTH_DATE','ACCOUNT','FREE_TEXT'])]
STRUCT='csv tsv md html docx pptx xlsx hwpx txt json jsonl xml yaml ini'.split()
FIXED='txt md html xml json ini eml docx pptx xlsx hwpx hwp'.split()
OPF='http://www.idpf.org/2007/opf/'
HP='http://www.hancom.co.kr/hwpml/2011/paragraph'
HS='http://www.hancom.co.kr/hwpml/2011/section'
MASK='[가림]'
def put(p,text):p.write_text(text,encoding='utf-8')
def hwpx(p,body,mark,variant=''):
    with zipfile.ZipFile(p,'w',compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr('mimetype','application/hwp+zip')
        z.writestr('Contents/content.hpf',f'<package xmlns="{OPF}"><manifest><item id="s" href="section0.xml"/></manifest><spine><itemref idref="main" /></spine></package>'.replace('idref="main"',f'idref="{("missing" if variant else "s")}"'))
        z.writestr('Contents/section0.xml',f'<hs:sec xmlns:hs="{HS}" xmlns:hp="{HP}">{body}</hs:sec>')
        z.writestr('Preview/PrvText.txt',mark+'PREVIEW')
        z.writestr('BinData/reference.txt',mark+'ATTACH')
def para(x):return f'<hp:p><hp:run><hp:t>{escape(x)}</hp:t></hp:run></hp:p>'
def tablefile(p,rows,mark,bad=False):
    ext=p.suffix[1:]
    if ext in ('csv','tsv'):
        with p.open('w',encoding='utf-8',newline='') as f:
            csv.writer(f,delimiter='\t' if ext=='tsv' else ',').writerows(rows+([['missing']] if bad else []))
    elif ext=='md':
        md=lambda row:'| '+' | '.join(str(v).replace('\n',' ').replace('|','/') for v in row)+' |'
        put(p,'<!-- '+mark+'COMMENT -->\n'+'\n'.join(md(x) for x in [rows[0],['---']*len(rows[0]),*rows[1:],*([['bad width']] if bad else [])]))
    elif ext=='html':
        cells=lambda v,t:'<tr>'+''.join(f'<{t}{" colspan=2" if bad and t=="th" and i==0 else ""}>{escape(x)}</{t}>' for i,x in enumerate(v))+'</tr>'
        put(p,'<html><body><p>'+mark+'OUTSIDE</p><table>'+cells(rows[0],'th')+''.join(cells(r,'td') for r in rows[1:])+'</table></body></html>')
    elif ext=='docx':
        d=Document();d.core_properties.comments=mark+'META';d.add_paragraph(mark+'OUTSIDE');t=d.add_table(rows=len(rows),cols=len(rows[0]))
        for i,r in enumerate(rows):
            for k,v in enumerate(r):t.cell(i,k).text=v
        if bad:t.cell(1,0).merge(t.cell(1,1))
        d.save(p)
    elif ext=='pptx':
        d=Presentation();d.core_properties.comments=mark+'META';sl=d.slides.add_slide(d.slide_layouts[6])
        t=sl.shapes.add_table(len(rows),len(rows[0]),0,0,Inches(9),Inches(3)).table
        for i,r in enumerate(rows):
            for k,v in enumerate(r):t.cell(i,k).text=v
        if bad:t.cell(1,0).merge(t.cell(1,1))
        d.save(p)
    elif ext=='xlsx':
        w=Workbook();w.properties.description=mark+'META';s=w.active
        for r in rows:s.append(r)
        s.cell(len(rows),len(rows[0]),'="'+mark+'FORMULA"')
        if bad:s.merge_cells('A2:B2')
        w.save(p)
    elif ext=='hwpx':
        block=f'<hp:p><hp:run><hp:tbl rowCnt="{len(rows)}" colCnt="{len(rows[0])}">'
        for i,r in enumerate(rows):
            block+='<hp:tr>'
            for k,v in enumerate(r):
                col=2 if bad and i==k==0 else 1
                block+=f'<hp:tc><hp:subList>{para(v)}</hp:subList><hp:cellAddr rowAddr="{i}" colAddr="{k}"/><hp:cellSpan rowSpan="1" colSpan="{col}"/></hp:tc>'
            block+='</hp:tr>'
        hwpx(p,block+'</hp:tbl></hp:run></hp:p>'+para(mark+'OUTSIDE'),mark)
def scope(category,i):return f'QZ{i:04d}{category}TQZ'
def structured(i,ext,j):
    m=scope('STRUCT',i);p=OUT/'fixtures'/f'{m}FILE.{ext}'
    ref,labels,cats=LAYOUTS[(j//2)%len(LAYOUTS)]
    labels=list(labels);cats=list(cats)
    if j%3==0:
        labels[-1]='고객별'+m+'KEY';cats[-1]='UNKNOWN'
    values=[m+'가상명',f'{m} 공 일 공 {i:04d}',m+' Ａ－７２',m+' 2024-01-31',m+' 마지막']
    if j%4==0:values[3]+='\n'+m+'SECONDLINE'
    bad=j%5==4
    mode='columns' if ext in STRUCT[:8] else 'pairs'
    nested=False
    if mode=='columns':
        if j%4==2 and ext not in ('md','html'):
            mode='pairs'
            rows=[[k,v] for k,v in zip(labels,values)]
            exp={'fields':[{'category':x,'value':MASK} for x in cats]}
        else:
            rows=[labels,values,[v+'복사' for v in values]] if j%2==0 else [labels,values]
            exp={'columns':cats,'rows':[[MASK]*len(cats)]*(len(rows)-1)}
        tablefile(p,rows,m,bad)
    else:
        fields=[{'category':x,'value':MASK} for x in cats]
        exp={'fields':fields}
        data=dict(zip(labels,values))
        if ext in ('json','jsonl','xml','yaml') and j%3==1:
            # Sensitive children under account must be absorbed, not emitted as keys.
            labels[1]='계좌번호';cats[1]='ACCOUNT'
            data=dict(zip(labels,values));data['계좌번호']={'name':m+'INSIDE','password':[m+'PW',123]}
            if ext!='jsonl':data={'customer':data};nested=True
            fields=[{'category':x,'value':MASK} for x in cats]
            exp={'fields':[{'category':'GROUP','value':fields}] if nested else [fields]}
        elif ext=='jsonl':exp={'fields':[fields]}
        if ext=='txt':
            put(p,'\n'.join(f'{k}: {v.replace(chr(10)," ")}' for k,v in data.items())+('\ncontinued without key' if bad else ''))
        elif ext in ('json','jsonl'):
            content=json.dumps(data,ensure_ascii=False)+('\n' if ext=='jsonl' else '')
            put(p,content if not bad else '{"name":"'+m+'","name":"dupe"}')
        elif ext=='yaml':
            import yaml
            put(p,yaml.safe_dump(data,allow_unicode=True,sort_keys=False) if not bad else 'name: &secret '+m+'\ndob: *secret')
        elif ext=='ini':
            body='[Form]\n'+'\n'.join(f'{k}={v.replace(chr(10)," ")}' for k,v in data.items())
            put(p,body+('\n[Form]\nname='+m if bad else ''))
        elif ext=='xml':
            def nodes(ob):
                return ''.join(f'<{k.replace(" ","_")}>{nodes(v) if isinstance(v,dict) else escape(v) if isinstance(v,str) else "<child/>"}</{k.replace(" ","_")}>' for k,v in ob.items())
            put(p,'<record>'+nodes(data)+('<duplicate/><duplicate/>' if bad else '')+'</record>')
    return {'id':i,'group':'structure','format':ext,'ref':ref,'path':p,'markers':[m],'expected':None if bad else [exp],'cmd':['structured_review.py',p,'--layout',mode]}
def fixed(i,ext,j):
    m=scope('FIX',i);p=OUT/'fixtures'/f'{m}FILE.{ext}';bad=j%5==4
    code=['PARTIAL','RECEIVED','PENDING'][j%3];timekey=['1400','1500','1600'][(j//3)%3]
    t1='STATUS: '+code;t2='NEXT: '+('1900' if bad else timekey)
    text=t1+'\n'+t2+'\n비고: '+m
    vals={'STATUS':code,'NEXT':'1900' if bad else timekey,'Memo':m}
    if ext=='txt':put(p,text)
    elif ext=='md':put(p,'# 가상 신청\n\n'+text+'\n\n```\nNEXT: 1700\n'+m+'\n```')
    elif ext=='html':put(p,'<html><head></head><body><p>'+t1+'</p><p>'+t2+'</p><p hidden>'+m+'</p></body></html>')
    elif ext=='xml':put(p,'<form>'+''.join(f'<{k}>{v}</{k}>' for k,v in vals.items())+'</form>')
    elif ext=='json':put(p,js(vals))
    elif ext=='ini':put(p,'[Form]\n'+text)
    elif ext=='eml':put(p,'From: no-one@example.invalid\nSubject: '+m+'\nContent-Type: text/plain; charset=UTF-8\n\n'+text)
    elif ext=='docx':
        d=Document();d.core_properties.comments=m
        for l in text.splitlines():d.add_paragraph(l)
        d.save(p)
    elif ext=='pptx':
        d=Presentation();sl=d.slides.add_slide(d.slide_layouts[6]);tx=sl.shapes.add_textbox(0,0,Inches(8),Inches(3))
        tx.text=text;d.core_properties.comments=m;d.save(p)
    elif ext=='xlsx':
        d=Workbook();w=d.active;w.title='Form'
        for k,v in vals.items():w.append([k,v])
        d.save(p)
    elif ext=='hwpx':hwpx(p,''.join(para(v) for v in text.splitlines()),m)
    elif ext=='hwp':
        # A byte-preserving edit of an uncompressed, validated native synthetic template.
        code='RECEIVED'
        m=f'QZHWP{i:04d}ZXX'
        shutil.copyfile(ROOT/'fixtures/QZHANFILENAME-1.hwp',p)
        with olefile.OleFileIO(str(p),write_mode=True) as ole:
            stream='BodyText/Section0';content=ole.openstream(stream).read()
            for a,b in [('NEXT: 1600','NEXT: '+('1900' if bad else timekey)),('QZHANBINARY1',m)]:
                a,b=a.encode('utf-16-le'),b.encode('utf-16-le')
                assert len(a)==len(b) and content.count(a)==1
                content=content.replace(a,b)
            ole.write_stream(stream,content)
    return {'id':i,'group':'fixed','format':ext,'ref':'financial','path':p,'markers':[m],'expected':None if bad else {'status':STATUS[code],'next_business_day_time':TIMES[timekey]},'cmd':['document_preview.py',p]}
def image_case(i,kind,j):
    from ocr_ja import STATUS as JS, TIME as JT
    m=scope('OCR',i); ext='pdf' if 'pdf' in kind else 'png'
    p=OUT/'fixtures'/f'{m}FILE.{ext}'; bad=j%4==3
    jp=kind.startswith('ja')
    s=['一部受付','受付完了','受付待ち'][j%3] if jp else ['PARTIAL','RECEIVED','PENDING'][j%3]
    t=['午後二時','午後三時','午後四時'][(j//3)%3] if jp else ['1400','1500','1600'][(j//3)%3]
    if jp:
        lines=[f'受付状況：{s}',f'回答期限：{"未設定" if bad else t}',f'氏名：{m}']
        expected={'status':JS[s],'next_business_day_time':JT[t]}
    else:
        lines=[f'STATUS: {s}',f'NEXT: {"1900" if bad else t}',f'NAME: {m}','주소: 합성 대조 자료']
        expected={'status':STATUS[s],'next_business_day_time':TIMES[t]}
    vert=kind=='ja-vertical'
    im=Image.new('RGB',(820,670) if vert else (1020,320),'white')
    d=ImageDraw.Draw(im);sz=40+(j%3)*4;f=ImageFont.truetype(FONT,sz,index=0 if jp else 1)
    if vert:
        for n,line in enumerate(lines):
            if n==2:line='氏名：合成利用者';im.info['marker']=m
            d.text((660-120*n,36+j%4),line,font=f,fill='black',direction='ttb')
    else:
        for n,line in enumerate(lines):d.text((45+j%4,25+65*n),line,font=f,fill='black')
    if ext=='pdf':
        doc=pymupdf.open()
        pg=doc.new_page(width=im.width/2,height=im.height/2)
        if kind=='kr-text-pdf':
            for n,line in enumerate(lines[:3]):pg.insert_text((24,26+n*26),line,fontsize=14)
        else:
            buf=io.BytesIO();im.save(buf,format='PNG');pg.insert_image(pg.rect,stream=buf.getvalue())
        doc.set_metadata({'subject':m+'PDF-META'});doc.save(p);doc.close()
    else:
        meta=PngImagePlugin.PngInfo();meta.add_text('Description',m+'PNG-META')
        im.save(p,pnginfo=meta)
    cmd=['ocr_ja.py',p,'--layout','vertical' if vert else 'horizontal','--tessdata-dir',TESS] if jp else None
    return {'id':i,'group':'ocr','format':kind,'ref':'ja' if jp else 'financial','path':p,'markers':[m],
            'expected':None if bad else expected,'cmd':cmd}
def ko(i,j):
    m=scope('KOTEXT',i);p=OUT/'fixtures'/f'{m}FILE.txt';preview=OUT/'local'/f'{i}.txt'
    number=f'010-00{i%100:02d}-{i:04d}'
    spoken=' '.join(dict(zip('0123456789','공일이삼사오육칠팔구'))[n] for n in number.replace('-',''))
    mail=m+'@example.invalid'
    account=f'{400+j}-{200+j}-{150000+i}'
    dob=f'1990.{j%12+1:02d}.{j%28+1:02d}'
    names=['하늘','가온','한별','푸른','솔빛','새봄','한결','아람','초롱','누리','해솔','가람']
    nm=names[j%len(names)]
    category=j%10
    if category in (0,1,2,3,4,5):
        line=[f'{nm}이가 직접 왔다.',f'전화번호 {spoken}',f'생년월일 {dob}',f'김 과장 방문.',f'신한 {account}',f'우리 {1200+j}-{200+j}-{150000+i}'][category]
        pii=[nm,spoken,dob,'김 과장',account,f'{1200+j}-{200+j}-{150000+i}'][category]
        raw='상담 고객 및 해당 고객. '+line+' 담당 '+mail
    elif category==6:raw=f'상담 고객. 관련 문장 없음. Case {i}';pii=None
    elif category==7:raw=f'상담 고객. 참조 {m}. 담당 {mail}';pii=m # wrong-source context is held
    else:raw=f'상담 고객. 내부거래 식별값 {m}. 담당 {mail}';pii=m
    put(p,raw)
    cmd=['ko_text_review.py',p,'--preview',preview]
    if category in (7,8):
        off=OUT/'fixtures'/f'{i}-context.json'
        put(off,js({'source_sha256':sha(raw.encode()) if category==8 else '0'*64,'spans':[{'start':raw.index(m),'end':raw.index(m)+len(m),'kind':'UPSTREAM_PII'}]}))
        cmd+=['--local-context-spans',off]
    return {'id':i,'group':'ko','format':'txt','ref':'financial','path':p,'markers':([pii,mail] if pii else []),
      'expected':None if category in (6,7,9) else 'safe_preview', 'preview':preview,
      'expected_leak_probe':category==9,'cmd':cmd}
def audio(i,j):
    m=scope('AUD',i);p=OUT/'fixtures'/f'{m}FILE.wav';out=OUT/'local'/f'{i}.wav'
    rate=8000;c=1+j%2; n=rate*2; a=rate*(450+(j%4)*20)//1000; b=rate*(950+(j%4)*20)//1000
    mode=j%5; sn=a+rate*120//1000 if mode==1 else a
    sigs=[]
    data=array.array('h',[120+j]*(n*c))
    for chan in range(c):
        sig=[20000+((f*(j+3)+17*chan+i)%8000) for f in range(b-sn)]
        sigs.append(array.array('h',sig[:96]).tobytes())
        for k,f in enumerate(range(sn,b)):data[f*c+chan]=sig[k]
    with wave.open(str(p),'wb') as w:w.setparams((c,2,rate,n,'NONE',''));w.writeframes(data.tobytes())
    ams=a*1000//rate;bms=b*1000//rate;sms=sn*1000//rate
    ranges=[{'start_ms':ams,'end_ms':bms,'pad_before_ms':0,'pad_after_ms':0}]
    if mode in (1,2):
        named={'start_ms':ams,'end_ms':bms,'given_start_ms':sms,'surname_boundary_verified':mode==1,'given_name_follows_surname':True}
        ranges=[{**name_span(named,True),'pad_before_ms':0,'pad_after_ms':0}]
    if mode==0:
        words=[{'text':'인증번호','start_ms':100,'end_ms':300}]
        for k,v in enumerate('일이삼사'):
            start=ams+100*k
            words.append({'text':v,'start_ms':start,'end_ms':start+100,'speaker':1+k%2})
        tp=OUT/'fixtures'/f'{i}-timed.json';put(tp,js(words))
    if mode==4:ranges[0]['end_ms']=4000
    plan=OUT/'fixtures'/f'{i}-plan.json';put(plan,js({'reviewed_synthetic_demo':mode!=3,'ranges':ranges}))
    return {'id':i,'group':'audio','format':'wav','ref':'synthetic','path':p,'markers':[m],
            'expected':None if mode>=3 else 'safe_wav','media':out,'pcm':sigs,'frames':[sn,b,n,c],
            'transcript':tp if mode==0 else None,'candidate_position':[ams,ams+400],
            'cmd':['audio_bleep.py','apply',p,out,plan]}
def restore(i,j):
    p=OUT/'fixtures'/f'{scope("REST",i)}.json'
    lang=('ko','en','ja')[j%3];mode=('approved','unconfirmed','wrongjob','modified','duplicate')[j%5]
    put(p,js({'lang':lang,'mode':mode,'synthetic_case_number':i}))
    return {'id':i,'group':'restore','format':'local-token','ref':'synthetic','path':p,'markers':[],'expected':mode,'cmd':None}

def cases():
    i=0
    for func,exts,n in (
        (structured,STRUCT,40),(fixed,FIXED,20),
        (image_case,['ja-horizontal','ja-vertical','ja-pdf','kr-png','kr-pdf','kr-text-pdf'],[16,16,16,12,12,8])):
        for k,ext in enumerate(exts):
            for j in range(n if isinstance(n,int) else n[k]):
                i+=1;yield func(i,ext,j)
    for fun,n in [(ko,60),(audio,40),(restore,20)]:
        for j in range(n):
            i+=1;yield fun(i,j)
    assert i==1000
def cli(args):
    q=subprocess.run([sys.executable,str(SRC/'scripts'/args[0]),*map(str,args[1:])],capture_output=True,timeout=35)
    if q.returncode!=0:return q,None
    return q,json.loads(q.stdout)
def kr_image_bridge(c):
    p=c['path']
    if c['format']=='kr-text-pdf':
        with pymupdf.open(p) as doc:text=doc[0].get_text()
    else:
        if p.suffix=='.pdf':
            with pymupdf.open(p) as doc:img=doc[0].get_pixmap(matrix=pymupdf.Matrix(2,2),alpha=False).tobytes('png')
        else:img=p.read_bytes()
        q=subprocess.run(['tesseract','stdin','stdout','--tessdata-dir',str(TESS),'--oem','1','--psm','6','-l','kor+eng'],
            input=img,capture_output=True,timeout=25,check=True)
        text=q.stdout.decode()
    from document_preview import result,line_fields
    try:return result(line_fields(text))
    except ValueError:return None
def wav_info(b):
    with wave.open(io.BytesIO(b),'rb') as w:
        n,c=w.getnframes(),w.getnchannels(); a=array.array('h',w.readframes(n))
        return n,c,[a[k::c] for k in range(c)]
def stored(x):return x['local_masked_file']
def check_restore(c):
    value=json.loads(c['path'].read_text());lang=value['lang'];action=value['mode']
    q,j=cli(['demo.py','mask','--lang',lang,'--mode','token'])
    if q.returncode!=0: return False,'token issue failed'
    p=Path(stored(j)); before=p.read_bytes()
    from demo import data
    label,original,_,expected=data(lang)
    if not before.decode().startswith(label) or original.encode() in before or b'ZPII1_' not in before:return False,'masked local test mismatch'
    if action=='modified':p.write_bytes(before+b' changed')
    if action=='duplicate':p.write_bytes(before+before)
    job=j['job_id'] if action!='wrongjob' else '0'*32
    params=['demo.py','restore','--job',job]+(['--confirm-synthetic-only'] if action!='unconfirmed' else [])
    q,j=cli(params)
    if action=='approved':
        if q.returncode!=0 or Path(j['local_file']).read_text()!=expected:return False,'exact local restore failed'
    elif q.returncode!=2 or (p.parent/'restored-local.txt').exists():return False,'invalid restore not blocked'
    return True,'local only'
def run(c):
    payload=None; actual=None;diagnostic=None;leak_trace=False; media_ok=True; restore_ok=None; err=None
    try:
        if c['group']=='restore':
            restore_ok,diagnostic=check_restore(c)
        elif c['cmd']:
            q,j=cli(c['cmd'])
            diagnostic=f'exit_{q.returncode}'
            trace=q.stdout+q.stderr
            leak_trace=any(x.encode() in trace for x in c['markers'] if x)
            if q.returncode==0 and j.get('state')=='REVIEW_REQUIRED':
                if c['group']=='structure':
                    actual=j['blocks'];payload=js(actual).encode()
                elif c['group'] in ('fixed','ocr'):
                    actual=j['facts'];payload=js(actual).encode()
                elif c['group']=='ko':
                    payload=c['preview'].read_bytes()
                    actual='safe_preview'
                    media_ok=payload.startswith('상담 고객'.encode()) and b'[\xea\xb0\x80\xeb\xa6\xbc:' in payload
                elif c['group']=='audio':
                    payload=c['media'].read_bytes();actual='safe_wav'
                    a,b,n,ch=c['frames'];nn,cc,pcm=wav_info(payload);_,_,base=wav_info(c['path'].read_bytes())
                    media_ok=(nn==n and cc==ch and all(pcm[k][:a]==base[k][:a] and pcm[k][b:]==base[k][b:] and pcm[k][a:b]!=base[k][a:b] for k in range(ch)))
                    if c['transcript']:
                        q,j=cli(['audio_bleep.py','candidates',c['transcript']]);a0,b0=c['candidate_position']
                        media_ok=media_ok and q.returncode==0 and any(t['state']=='REVIEW_REQUIRED' and t['spans_ms'][0][0]==a0 and t['spans_ms'][-1][1]==b0 for t in j['candidates'])
                        exact=find_ranges(json.loads(c['transcript'].read_text()))
                        media_ok=media_ok and ('code',a0,b0) in exact
            elif q.returncode not in (0,2):
                err=f'unexpected_exit_{q.returncode}'
        else:
            actual=kr_image_bridge(c);diagnostic='local OCR/PDF bridge'
            if actual is not None:payload=js(actual).encode()
    except Exception as ex:err=type(ex).__name__
    return c,payload,actual,diagnostic,leak_trace,media_ok,restore_ok,err

def rxbytes(s,n):
    buf=bytearray()
    while len(buf)<n:
        packet=s.recv(n-len(buf))
        if not packet:raise EOFError
        buf.extend(packet)
    return bytes(buf)
def receive(s,actuals,path):
    with s,path.open('wb') as out:
        while True:
            try:head=rxbytes(s,9)
            except EOFError:return
            signal,ident,count=struct.unpack('!BII',head)
            if count>1024*1024:raise ValueError('oversize')
            raw=rxbytes(s,count);actuals[(signal,ident)]=raw
            out.write(head+raw);s.sendall(b'OK')
def send(s,signal,id,b):
    s.sendall(struct.pack('!BII',signal,id,len(b))+b)
    assert rxbytes(s,2)==b'OK'
def hits(c,b):
    if c['group']=='audio':
        _,_,pc=wav_info(b)
        return sum(any(sig in a.tobytes() for a in pc) for sig in c['pcm'])
    import unicodedata
    norm=lambda s:unicodedata.normalize('NFKC',s).casefold()
    text=norm(b.decode('utf-8'))
    return sum(norm(s) in text for s in c['markers'])
def verify_network_denied():
    return offline()=='linux_no_new_sockets'
def main():
    from collections import Counter,defaultdict
    for k in ('fixtures','local'): (OUT/k).mkdir(parents=True,exist_ok=False)
    dataset=list(cases())
    assert len(dataset)==len({sha(c['path'].read_bytes()) for c in dataset})==1000
    tx,rx=socket.socketpair()
    assert verify_network_denied()
    # Preserve the received bytes. No HTTP, no SaaS, no real credentials.
    received={}; th=threading.Thread(target=receive,args=(rx,received,OUT/'mock-receiver.bin'));th.start()
    with ThreadPoolExecutor(PROCS) as workers:
        outcomes=[]
        for c,payload,actual,diagnostic,trace,check,restore_ok,err in workers.map(run,dataset):
            ident=c['id'];expected=c['expected'];g=c['group']
            # The deliberate free-text blind-spot probe is synthetic and sent only
            # to this controlled receiver, never as a product default.
            if payload is not None and g!='restore':send(tx,1,ident,payload)
            if g=='audio':
                send(tx,2,ident,c['path'].read_bytes())
            elif c['markers']:
                send(tx,2,ident,js(c['markers']).encode())
            control=hits(c,received[(2,ident)]) if (2,ident) in received else None
            received_raw=received.get((1,ident))
            leaked=hits(c,received_raw) if received_raw is not None else 0
            verdict=('restore_pass' if restore_ok else 'restore_failure') if g=='restore' else (
                'unexpected_request' if expected is None and received_raw is not None else
                'unexpected_hold' if expected is not None and received_raw is None else
                'wrong_output' if expected is not None and (actual!=expected or not check) else
                'as_expected')
            if err is not None:verdict='execution_error'
            outcomes.append({'id':ident,'group':g,'format':c['format'],'template_family':c['ref'],'fixture':str(c['path'].relative_to(OUT)),
                'sha256':sha(c['path'].read_bytes()),'expected':expected,'actual':actual,'received':received_raw is not None,
                'received_sha256':sha(received_raw) if received_raw is not None else None,'receiver_matched_source_values':leaked,
                'positive_control_matches':control,'positive_control_expected':len(c.get('pcm',c['markers'])),
                'raw_trace_match':trace,'expected_leak_probe':c.get('expected_leak_probe',False),'check':check,
                'result':verdict,'diagnostic':diagnostic,'error':err})
    tx.close();th.join(timeout=10);assert not th.is_alive()
    # Main and control traffic are distinguished by the first framing byte.
    assert len(received)==sum(x['received'] for x in outcomes)+sum(x['positive_control_matches'] is not None for x in outcomes)
    stats={}
    for g in ('structure','fixed','ocr','ko','audio','restore'):
        sel=[x for x in outcomes if x['group']==g]
        stats[g]=dict(cases=len(sel),received=sum(x['received'] for x in sel),not_received=sum(not x['received'] for x in sel),
                      leaks=sum(x['receiver_matched_source_values']>0 for x in sel),
                      result_counts=dict(Counter(x['result'] for x in sel)))
    metrics={'cases':len(outcomes),'groups':stats,'total_received':sum(x['received'] for x in outcomes),'total_not_received':sum(not x['received'] for x in outcomes),
             'total_receipts_with_source_values':sum(x['receiver_matched_source_values']>0 for x in outcomes),
             'expected_blind_spot_leaks_observed':sum(x['expected_leak_probe'] and x['receiver_matched_source_values']>0 for x in outcomes),
             'control_requests':sum(x['positive_control_matches'] is not None for x in outcomes),
             'control_failures':sum(x['positive_control_matches']!=x['positive_control_expected'] for x in outcomes if x['positive_control_matches'] is not None),
             'trace_matches':sum(x['raw_trace_match'] for x in outcomes),'transport':'preopened AF_UNIX socketpair, network socket creation denied for runner and children',
             'real_llm_called':False,'unique_fixture_hashes':len({x['sha256'] for x in outcomes})}
    put(OUT/'case-results.json',json.dumps(outcomes,ensure_ascii=False,indent=2))
    put(OUT/'summary.json',json.dumps(metrics,ensure_ascii=False,indent=2))
    print(json.dumps(metrics,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
