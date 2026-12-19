"""Local review-only structural masking. Never returns an original input key or value."""
import csv
import io
import json
import re
import sys
import unicodedata
import zipfile
from html.parser import HTMLParser
from pathlib import Path

from document_preview import A, P, W, S, MAX_FILE, MAX_TEXT, ini_form, markdown, xml_part, xroot, yaml_form
from hancom_input import HP, hwpx_lines, hwpx_sections
from local_no_egress import SafeArguments, require_no_egress

def normalize(label):
    return ''.join(c for c in unicodedata.normalize('NFKC',label).casefold() if c.isalnum())

# Canonical vocabulary only. Matching is exact after normalization, never substring.
LABELS = {
    'NAME': ('고객명','고객성명','성명','이름','수취인','예금주','customer name','full name','name','氏名','顧客名','姓名'),
    'PHONE': ('연락처','전화','전화번호','휴대전화','휴대전화번호','휴대폰','휴대폰번호','mobile','phone','phone number','電話番号','手机号'),
    'BIRTH_DATE': ('생년월일','생일','출생일','dob','date of birth','birth date','生年月日','出生日期'),
    'ACCOUNT': ('계좌','계좌번호','은행계좌','입금계좌','출금계좌','수취계좌','account number','bank account','iban','口座番号','银行账号'),
    'IDENTIFIER': ('주민등록번호','주민번호','사업자등록번호','사업자번호','여권번호','고객번호','고객id','고객식별번호','차량번호','자동차등록번호','등록차량번호','ip','ip주소','접속ip','ip address','customer id','passport number','国民識別番号'),
    'CARD': ('카드번호','신용카드번호','card number','credit card number','カード番号'),
    'ADDRESS': ('주소','자택주소','이메일','메일주소','email','email address','address','住所','电子邮件'),
    'SECRET': ('비밀번호','패스워드','비밀키','인증번호','api key','password','access token','otp','パスワード'),
    'FINANCIAL': ('금액','이체금','거래금액','이체금액','입금금액','출금금액','송금액','결제금액','납부금액','잔액','보유자산','소득','대출금액','계좌잔액','balance','account balance','amount','income','loan amount','残高'),
    'FREE_TEXT': ('상담메모','비고','메모','특이사항','방문사유','notes','comments','memo','備考','备注'),
}
ALIASES = {normalize(alias): category for category, names in LABELS.items() for alias in names}
MAX_CELLS = 10000
MAX_DEPTH = 16
MAX_BLOCKS = 20
HIDE = '[가림]'

def field(key):
    if not isinstance(key,str) or not key.strip():
        raise ValueError('invalid key')
    return ALIASES.get(normalize(key),'UNKNOWN')

def shape(rows,layout):
    if not rows or sum(map(len,rows))>MAX_CELLS:
        raise ValueError('table bounds')
    if layout=='pairs':
        if any(len(r)!=2 for r in rows):
            raise ValueError('two columns required')
        return {'fields':[{'category':field(r[0]),'value':HIDE} for r in rows]}
    if layout!='columns' or len(rows)<2 or not rows[0] or any(len(r)!=len(rows[0]) for r in rows):
        raise ValueError('explicit rectangular layout required')
    norm=[normalize(k) for k in rows[0]]
    if not all(norm) or len(set(norm))!=len(norm):
        raise ValueError('ambiguous header row')
    return {'columns':[field(k) for k in rows[0]], 'rows':[[HIDE]*len(r) for r in rows[1:]]}

def mapping(obj,depth=0):
    if depth>MAX_DEPTH:
        raise ValueError('mapping depth')
    if isinstance(obj,dict):
        res=[]
        for key,val in obj.items():
            cat=field(key)
            r={'category':cat,'value':HIDE}
            # A sensitive label covers the entire subtree. Only fixed structural
            # wrappers can be traversed. Anonymous labels are never copied.
            if cat=='UNKNOWN' and normalize(key) in {'customer','record','records','form','rows','data','고객','기록','자료'} and isinstance(val,(dict,list)):
                r={'category':'GROUP','value':mapping(val,depth+1)}
            res.append(r)
        return res
    if isinstance(obj,list) and obj and all(isinstance(x,dict) for x in obj):
        return [mapping(x,depth+1) for x in obj]
    raise ValueError('require records')

def parse_json(text):
    def unique(pairs):
        out={}
        for k,v in pairs:
            if k in out:raise ValueError('duplicate')
            out[k]=v
        return out
    return json.loads(text,object_pairs_hook=unique,
                     parse_constant=lambda _: (_ for _ in ()).throw(ValueError('number')))

def parse_xml(text):
    root=xroot(text)
    if root.tag not in ('form','record','records') or root.attrib or (root.text or '').strip():
        raise ValueError('unsupported XML container')
    def convert(el,depth=0):
        if depth>MAX_DEPTH or el.attrib or (el.text or '').strip() or any((c.tail or '').strip() for c in el):
            raise ValueError('unsupported mixed XML')
        out={}
        for child in el:
            if child.tag in out:raise ValueError('duplicate element')
            # Values are discarded, including attributes and nested content of unknown or sensitive fields.
            if field(child.tag)=='UNKNOWN' and normalize(child.tag) in {'customer','record','form','data','고객','기록','자료'} and len(child):
                out[child.tag]=convert(child,depth+1)
            else:out[child.tag]=None
        return out
    if root.tag=='records':
        if not len(root) or any(c.tag!='record' or (c.tail or '').strip() for c in root):
            raise ValueError('expected records')
        return [convert(c) for c in root]
    return convert(root)

def pairs(text):
    # Strict text format: a single field per line; fail rather than guess continuations.
    rows=[]
    for line in text.splitlines():
        if not line.strip():continue
        m=re.fullmatch(r'\s*(?:[-*] +)?([^:=\r\n]{1,120})\s*[:=：]\s*(.*)',line)
        if not m:raise ValueError('not a simple key-value record')
        rows.append([m[1],m[2]])
    return rows

def md_tables(text):
    # Extraction only: no links, comments, headings, or front matter become output.
    out=[]; rows=[]
    for line in (markdown(text)+'\n\n').splitlines():
        clean=line.strip()
        if clean.startswith('|') and clean.endswith('|') and '\\|' not in clean:
            rows.append([v.strip() for v in clean[1:-1].split('|')])
        elif rows:
            if len(rows)<3 or len(rows[0])!=len(rows[1]) or not all(re.fullmatch(r':?-{3,}:?',c) for c in rows[1]):
                raise ValueError('invalid Markdown table')
            out.append([rows[0],*rows[2:]])
            rows=[]
    return out

class HTMLTables(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables=[]; self.table=None; self.row=None; self.cell=None; self.inert=[]
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style','template','textarea','iframe','noscript'):
            self.inert.append(tag)
            return
        if self.inert:return
        a=dict(attrs)
        if tag=='table':
            if self.table is not None:raise ValueError('nested table')
            self.table=[]
        if self.table is None:return
        if tag=='tr':
            if self.row is not None:raise ValueError('row nesting')
            self.row=[]
        if tag in ('th','td'):
            if self.row is None or self.cell is not None or a.get('rowspan','1')!='1' or a.get('colspan','1')!='1':
                raise ValueError('unsupported span')
            self.cell=(tag,[])
    def handle_data(self,data):
        if self.cell is not None and not self.inert:
            self.cell[1].append(data)
    def handle_endtag(self,tag):
        if self.inert:
            if tag==self.inert[-1]:self.inert.pop()
            return
        if self.table is None:return
        if tag in ('td','th'):
            if self.cell is None or self.cell[0]!=tag:raise ValueError('cell end')
            self.row.append((''.join(self.cell[1]),tag))
            self.cell=None
        if tag=='tr':
            if self.row is None or self.cell is not None or not self.row:raise ValueError('row end')
            self.table.append(self.row);self.row=None
        if tag=='table':
            if self.row is not None or not self.table:raise ValueError('table end')
            self.tables.append(self.table); self.table=None

def ooxml(path,ext):
    with zipfile.ZipFile(path) as z:
        parts=z.infolist()
        if len(parts)>1000 or len({i.filename for i in parts})!=len(parts) or sum(i.file_size for i in parts)>32*MAX_TEXT or any(i.flag_bits&1 for i in parts):
            raise ValueError('package bounds')
        types=xml_part(z,'[Content_Types].xml')
        if any('macroenabled' in (e.get('ContentType') or '').lower() for e in types):
            raise ValueError('macro-enabled')
        if ext=='.docx':
            root=xml_part(z,'word/document.xml')
            body=root.find(W+'body')
            if body is None:raise ValueError('missing body')
            for t in body.findall(W+'tbl'):
                if sum(1 for _ in t.iter(W+'tbl'))!=1 or any(e.tag in {W+'vMerge',W+'hMerge',W+'gridSpan',W+'gridBefore',W+'gridAfter',W+'ins',W+'del'} for e in t.iter()):
                    raise ValueError('nonrectangular Word table')
                yield [[''.join(e.text or '' for e in c.iter(W+'t')) for c in r.findall(W+'tc')] for r in t.findall(W+'tr')]
        elif ext=='.pptx':
            for p in parts:
                if not re.fullmatch(r'ppt/slides/slide\d+\.xml',p.filename):continue
                root=xml_part(z,p.filename)
                if root.tag!=P+'sld' or root.get('show') in ('0','false'):raise ValueError('unsupported slide')
                for t in root.iter(A+'tbl'):
                    rows=[]
                    for row in t.findall(A+'tr'):
                        cells=row.findall(A+'tc')
                        if any({'rowSpan','gridSpan','hMerge','vMerge'} & c.attrib.keys() for c in cells):
                            raise ValueError('nonrectangular slide table')
                        rows.append([''.join(e.text or '' for e in c.iter(A+'t')) for c in cells])
                    yield rows
        else:
            book=xml_part(z,'xl/workbook.xml')
            sheets=list(book.iter(S+'sheet'))
            if len(sheets)!=1 or sheets[0].get('state','visible')!='visible':
                raise ValueError('require one visible worksheet')
            from document_preview import R, REL
            assoc=xml_part(z,'xl/_rels/workbook.xml.rels')
            links=[r for r in assoc.iter(REL+'Relationship') if r.get('Id')==sheets[0].get(R+'id')]
            if len(links)!=1 or links[0].get('TargetMode') is not None:
                raise ValueError('require internal sheet')
            p=links[0].get('Target','')
            if not re.fullmatch(r'(?:/xl/)?worksheets/sheet\d+\.xml',p):
                raise ValueError('worksheet location')
            root=xml_part(z,p.lstrip('/') if p.startswith('/') else 'xl/'+p)
            if root.find(S+'mergeCells') is not None or root.find(S+'sheetData') is None:
                raise ValueError('worksheet layout')
            shared=None
            rows=[]
            for ir,row in enumerate(root.find(S+'sheetData').findall(S+'row'),1):
                cells=[]
                if row.get('r')!=str(ir):raise ValueError('sparse rows')
                for ic,c in enumerate(row.findall(S+'c'),1):
                    if ic>26 or c.get('r')!=f'{chr(64+ic)}{ir}':
                        raise ValueError('sparse or too wide')
                    if ir!=1 and ic!=1: # only potential labels are decoded
                        cells.append('')
                        continue
                    if c.find(S+'f') is not None:
                        cells.append('')
                        continue
                    if c.get('t')=='s':
                        if shared is None:
                            shared=[''.join(e.text or '' for e in n.iter(S+'t')) for n in xml_part(z,'xl/sharedStrings.xml').findall(S+'si')]
                        index=int(c.findtext(S+'v','-1'))
                        if not 0<=index<len(shared):raise ValueError('shared string')
                        cells.append(shared[index])
                    elif c.get('t')=='inlineStr':
                        cells.append(''.join(e.text or '' for e in c.iter(S+'t')))
                    else:cells.append(c.findtext(S+'v',''))
                rows.append(cells)
            yield rows

def hwpx_tables(path):
    for sec in hwpx_sections(path):
        for t in sec.findall(f'./{HP}p/{HP}run/{HP}tbl'):
            if sum(1 for _ in t.iter(HP+'tbl'))!=1:raise ValueError('nested table')
            rows=[]
            for ri,r in enumerate(t.findall(HP+'tr')):
                rr=[]
                for ci,c in enumerate(r.findall(HP+'tc')):
                    span=c.find(HP+'cellSpan'); addr=c.find(HP+'cellAddr')
                    if span is None or addr is None or span.get('rowSpan')!='1' or span.get('colSpan')!='1' or addr.get('rowAddr')!=str(ri) or addr.get('colAddr')!=str(ci):
                        raise ValueError('missing address or merged cell')
                    rr.append(''.join(e.text or '' for e in c.iter(HP+'t')))
                rows.append(rr)
            if len(rows)!=int(t.get('rowCnt','-1')) or any(len(r)!=int(t.get('colCnt','-1')) for r in rows):
                raise ValueError('invalid HWPX table geometry')
            yield rows

def inspect(path,layout):
    if not path.is_file() or not 0<path.stat().st_size<=MAX_FILE:
        raise ValueError('file size')
    ext=path.suffix.lower()
    if ext in ('.docx','.pptx','.xlsx','.hwpx'):
        tables=hwpx_tables(path) if ext=='.hwpx' else ooxml(path,ext)
        if ext=='.hwpx' and layout=='pairs':
            tables=list(tables)
            if not tables:tables=[pairs('\n'.join(hwpx_lines(path)))]
    else:
        raw=path.read_bytes()
        if len(raw)>MAX_TEXT:raise ValueError('text size')
        t=raw.decode('utf-8-sig')
        if '\x00' in t:raise ValueError('binary')
        if ext in ('.json','.jsonl','.xml','.yml','.yaml','.ini'):
            if layout!='pairs':raise ValueError('use pairs for mappings')
            if ext=='.xml': data=parse_xml(t)
            elif ext=='.ini': data=dict(ini_form(t))
            elif ext in ('.yml','.yaml'): data=dict(yaml_form(t))
            elif ext=='.jsonl': data=[parse_json(l) for l in t.splitlines() if l.strip()]
            else:data=parse_json(t)
            return [{'fields':mapping(data)}]
        if ext in ('.csv','.tsv'):
            tables=[list(csv.reader(io.StringIO(t,newline=''),delimiter='\t' if ext=='.tsv' else ',',strict=True))]
        elif ext in ('.md','.markdown'):
            if any(l.strip().startswith('|') for l in markdown(t).splitlines()):
                tables=md_tables(t)
                if layout=='pairs':
                    tables=[r[1:] if len(r[0])==2 and [normalize(x) for x in r[0]] in (['항목','값'],['field','value']) else r for r in tables]
            elif layout=='pairs':tables=[pairs(markdown(t))]
            else:raise ValueError('expected Markdown table')
        elif ext in ('.html','.htm'):
            parser=HTMLTables()
            parser.feed(t); parser.close()
            if parser.table is not None or parser.inert:raise ValueError('unclosed markup')
            if layout=='columns' and any(any(tag!='th' for _,tag in table[0]) for table in parser.tables):
                raise ValueError('explicit HTML headers required')
            tables=[[[val for val,_ in row] for row in table] for table in parser.tables]
        elif ext=='.txt' and layout=='pairs':tables=[pairs(t)]
        else:raise ValueError('unsupported structured format')
    blocks=[]
    for table in tables:
        blocks.append(shape(table,layout))
        if len(blocks)>MAX_BLOCKS:raise ValueError('too many tables')
    if not blocks:raise ValueError('no supported structure')
    return blocks

def main():
    p=SafeArguments(description=__doc__)
    p.add_argument('source',type=Path)
    p.add_argument('--layout',choices=('pairs','columns'),required=True)
    a=p.parse_args()
    try:
        guard=require_no_egress()
        import resource
        resource.setrlimit(resource.RLIMIT_AS,(512*1024*1024,512*1024*1024))
        resource.setrlimit(resource.RLIMIT_CPU,(8,9))
    except Exception:
        print('BLOCKED_REVIEW_REQUIRED: verified Linux network isolation is unavailable.',file=sys.stderr)
        return 2
    try:
        blocks=inspect(a.source,a.layout)
        encoded=json.dumps({'state':'REVIEW_REQUIRED','network_guard':guard,'blocks':blocks},ensure_ascii=False)
        if len(encoded.encode('utf-8'))>MAX_TEXT:raise ValueError('output bounds')
    except Exception:
        print('BLOCKED_REVIEW_REQUIRED: unsupported or ambiguous structure.',file=sys.stderr)
        return 2
    sys.stdout.buffer.write((encoded+'\n').encode('utf-8'))
    return 0
if __name__=='__main__':sys.exit(main())
