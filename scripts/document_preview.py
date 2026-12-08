"""Offline fixed-form data minimization preview. No document or raw parsed text is returned."""
import argparse
import configparser
import csv
import io
import json
import re
import unicodedata
import zipfile
from email import policy
from email.parser import Parser
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree as ET
import sys

from ocr_ja import offline

STATUS = {'PARTIAL':'서류 일부 접수', 'RECEIVED':'서류 접수 완료', 'PENDING':'서류 접수 대기'}
TIMES = {'1400':'14:00','1500':'15:00','1600':'16:00'}
KEYS = {'STATUS', 'NEXT'}
FORMATS = {'.txt','.md','.markdown','.html','.htm','.xml','.json','.jsonl','.csv','.tsv','.docx','.pptx','.xlsx','.eml','.yaml','.yml','.ini','.hwp','.hwpx'}
MAX_FILE = 10*1024*1024
MAX_TEXT = 1_000_000
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
P = '{http://schemas.openxmlformats.org/presentationml/2006/main}'
A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
S = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
REL = '{http://schemas.openxmlformats.org/package/2006/relationships}'

def result(pairs):
    vals = {}
    for key, val in pairs:
        if key not in KEYS:
            continue
        if key in vals or not isinstance(val, str):
            raise ValueError('ambiguous or non-text field')
        vals[key] = val.strip()
    if set(vals)!=KEYS or vals['STATUS'] not in STATUS or vals['NEXT'] not in TIMES:
        raise ValueError('unapproved or missing form value')
    return {'status':STATUS[vals['STATUS']], 'next_business_day_time':TIMES[vals['NEXT']]}

def line_fields(text):
    for raw in unicodedata.normalize('NFKC',text).splitlines():
        s=raw.strip()
        m=re.match(r'^(STATUS|NEXT)\b',s)
        if not m:continue
        f=re.fullmatch(r'(STATUS|NEXT)\s*:\s*([A-Z]+|[0-9]{4})',s)
        yield (m[1],f[2] if f else None)

def markdown(text):
    # A bounded line scan, not arbitrary Markdown rendering.
    lines=text.splitlines()
    if lines and lines[0].strip()=='---':
        end=next((i for i,l in enumerate(lines[1:],1) if l.strip() in ('---','...')),None)
        if end is None: raise ValueError('front matter is not closed')
        lines=lines[end+1:]
    # Do not silently extract from raw HTML or unclosed comments.
    text='\n'.join(lines)
    text=re.sub(r'<!--.*?-->',lambda m:'\n'*m.group().count('\n') or ' ',text,flags=re.S)
    if '<!--' in text:raise ValueError('unclosed markup')
    out=[]; fence=None
    for l in text.splitlines():
        m=re.match(r'^ {0,3}(`{3,}|~{3,})(.*)$',l)
        if m:
            if fence is None:fence=m[1]
            elif m[1][0]==fence[0] and len(m[1])>=len(fence) and not m[2].strip():
                fence=None
        elif fence is None and not l.startswith(('    ','\t')):
            out.append(re.sub(r'^ {0,3}[-*+]\s+', '', l))
    if fence: raise ValueError('unclosed code block')
    return '\n'.join(out)

class FormHTML(HTMLParser):
    # An explicit body, static text only. JS/CSS are not run and links/resources never fetched.
    BLOCK={'body','div','p','li','section','article','td','th','tr','h1','h2','h3','h4','h5','h6','dd','dt','label','br','pre'}
    INERT={'head','script','style','template','iframe','object','svg','math','noscript','textarea','select','button','audio','video','dialog'}
    VOID={'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack=[]; self.out=[];self.bodies=0
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        hidden=(tag in self.INERT or 'hidden' in a or (a.get('aria-hidden') or '').lower()=='true'
                or bool(re.search(r'(display\s*:\s*none|visibility\s*:\s*hidden)',a.get('style') or '',re.I)))
        if tag=='body': self.bodies+=1
        if not any(x[1] for x in self.stack) and tag in self.BLOCK:self.out.append('\n')
        if tag not in self.VOID:
            if len(self.stack)>128: raise ValueError('deep markup')
            self.stack.append((tag,hidden))
    def handle_startendtag(self,t,a):
        self.handle_starttag(t,a)
        if t not in self.VOID: self.handle_endtag(t)
    def handle_endtag(self,tag):
        if tag in self.VOID:return
        if self.stack and self.stack[-1][0]==tag:
            was_hidden=self.stack.pop()[1]
            if not was_hidden and tag in self.BLOCK and not any(x[1] for x in self.stack):self.out.append('\n')
        else: raise ValueError('unsupported unbalanced or implicitly closed HTML')
    def handle_data(self,data):
        if any(x[0]=='body' for x in self.stack) and not any(x[1] for x in self.stack):
            self.out.append(data)
    def extract(self,text):
        self.feed(text); self.close()
        if self.stack or self.bodies!=1: raise ValueError('require one explicit balanced body')
        return ''.join(self.out)

def xroot(raw):
    t=raw.decode('utf-8-sig') if isinstance(raw,bytes) else raw
    if '\0' in t or re.search(r'<!\s*(DOCTYPE|ENTITY)|<\?xml-stylesheet',t,re.I):
        raise ValueError('external XML declarations not allowed')
    return ET.fromstring(t)

def json_form(text):
    def unique(pairs):
        result={}
        for k,v in pairs:
            if k in result:raise ValueError('duplicate key')
            result[k]=v
        return result
    x=json.loads(text,object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError('invalid number')))
    if not isinstance(x,dict): raise ValueError('require one object')
    return x.items()

def ini_form(text):
    p=configparser.ConfigParser(interpolation=None,strict=True)
    p.optionxform=str
    p.read_string(text)
    if p.defaults() or not p.has_section('Form'):raise ValueError('INI Form only')
    return p.items('Form',raw=True)

def yaml_form(text):
    import yaml
    if any(isinstance(t,(yaml.tokens.AnchorToken,yaml.tokens.AliasToken,yaml.tokens.TagToken)) for t in yaml.scan(text)):
        raise ValueError('YAML tags and references unsupported')
    class StrictLoader(yaml.SafeLoader):
        def construct_mapping(self,node,deep=False):
            out={}
            for k,v in node.value:
                key=self.construct_object(k,deep=True)
                if not isinstance(key,str) or key in out:raise ValueError('ambiguous YAML key')
                out[key]=self.construct_object(v,deep=True)
            return out
    x=yaml.load(text,Loader=StrictLoader)
    if not isinstance(x,dict):raise ValueError('one YAML mapping required')
    return x.items()

def email_form(text):
    msg=Parser(policy=policy.default).parsestr(text)
    if msg.defects or msg.get_content_disposition()=='attachment':raise ValueError('invalid message')
    if msg.get_content_type()=='multipart/mixed':
        a=list(msg.iter_parts())
        if not a or any(x.get_content_disposition()!='attachment' for x in a[1:]):
            raise ValueError('ambiguous MIME body')
        msg=a[0]
    if msg.get_content_type()!='text/plain' or msg.get_content_disposition()=='attachment' or msg.defects:
        raise ValueError('one plain text body required')
    body=msg.get_content(errors='strict')
    if msg.defects:raise ValueError('invalid body')
    return line_fields(body)

def table_form(text,sep):
    rows=list(csv.reader(io.StringIO(text,newline=''),delimiter=sep,strict=True))
    if len(rows)!=2 or len(rows[0])!=len(rows[1]) or len(set(rows[0]))!=len(rows[0]):
        raise ValueError('require one header and one row')
    return zip(rows[0],rows[1])

def xml_part(z,name):
    entries=[x for x in z.infolist() if x.filename==name]
    if len(entries)!=1 or entries[0].file_size>MAX_TEXT or entries[0].flag_bits&1:
        raise ValueError('invalid office part')
    return xroot(z.read(entries[0]))

def office(path,ext):
    with zipfile.ZipFile(path) as z:
        entries=z.infolist()
        if len(entries)>1000 or len({i.filename for i in entries})!=len(entries) or sum(i.file_size for i in entries)>32*MAX_TEXT:
            raise ValueError('archive outside bounds')
        if '[Content_Types].xml' not in z.namelist(): raise ValueError('not an OOXML package')
        types=xml_part(z,'[Content_Types].xml')
        if any('macroenabled' in (e.get('ContentType') or '').lower() for e in types):
            raise ValueError('macro-enabled package not supported')
        if ext=='.docx':
            body=xml_part(z,'word/document.xml').find(W+'body')
            if body is None: raise ValueError('missing body')
            return line_fields('\n'.join(''.join(t.text or '' for t in e.iter(W+'t')) for e in body.findall(W+'p')))
        if ext=='.pptx':
            names=[x.filename for x in entries if re.fullmatch(r'ppt/slides/slide[0-9]+\.xml',x.filename)]
            if len(names)!=1:raise ValueError('require one slide')
            root=xml_part(z,names[0])
            if root.get('show') in ('0','false'):raise ValueError('hidden slide')
            return line_fields('\n'.join(''.join(t.text or '' for t in e.iter(A+'t')) for e in root.iter(A+'p')))
        book=xml_part(z,'xl/workbook.xml')
        candidates=[e for e in book.iter(S+'sheet') if e.get('name')=='Form' and e.get('state','visible')=='visible']
        if len(candidates)!=1:raise ValueError('require one visible Form sheet')
        rel=xml_part(z,'xl/_rels/workbook.xml.rels')
        rr=[e for e in rel.iter(REL+'Relationship') if e.get('Id')==candidates[0].get(R+'id')]
        if len(rr)!=1 or rr[0].get('TargetMode') is not None:raise ValueError('invalid sheet relation')
        target=rr[0].get('Target','')
        if not re.fullmatch(r'(?:/xl/)?worksheets/sheet[0-9]+\.xml',target):raise ValueError('unsupported sheet path')
        root=xml_part(z,target.lstrip('/') if target.startswith('/') else 'xl/'+target)
        cache=None
        cells={}
        for e in root.iter(S+'c'):
            ref=e.get('r')
            if ref not in {'A1','A2','B1','B2'}:continue
            if ref in cells or e.find(S+'f') is not None:raise ValueError('formula or duplicate')
            typ=e.get('t')
            if typ=='inlineStr': cells[ref]=''.join(t.text or '' for t in e.iter(S+'t'))
            elif typ=='s':
                if cache is None: cache=[''.join(t.text or '' for t in t0.iter(S+'t')) for t0 in xml_part(z,'xl/sharedStrings.xml').iter(S+'si')]
                i=int(e.findtext(S+'v','-1'))
                if not 0<=i<len(cache):raise ValueError('invalid shared string')
                cells[ref]=cache[i]
            elif typ in (None,'n','str'):cells[ref]=e.findtext(S+'v')
            else:raise ValueError('unexpected cell type')
        if cells.get('A1')!='STATUS' or cells.get('A2')!='NEXT':raise ValueError('unexpected sheet layout')
        return [('STATUS',cells.get('B1')),('NEXT',cells.get('B2'))]

def inspect(path):
    ext=path.suffix.lower()
    if ext not in FORMATS or not path.is_file() or not 0<path.stat().st_size<=MAX_FILE:
        raise ValueError('unknown input')
    if ext in ('.docx','.pptx','.xlsx'):return result(office(path,ext))
    if ext=='.hwpx':
        from hancom_input import hwpx_lines
        return result(line_fields('\n'.join(hwpx_lines(path))))
    if ext=='.hwp':
        from hancom_input import hwp_facts
        return hwp_facts(path)
    raw=path.read_bytes()
    if len(raw)>MAX_TEXT:raise ValueError('text bounds')
    text=raw.decode('utf-8-sig')
    if any(c in '\ufffd\ufffe\uffff' or (ord(c) < 32 and c not in '\t\n\r') for c in text):
        raise ValueError('damaged or binary text')
    if ext=='.txt':return result(line_fields(text))
    if ext=='.ini':return result(ini_form(text))
    if ext in ('.yaml','.yml'):return result(yaml_form(text))
    if ext=='.eml':return result(email_form(text))
    if ext in ('.md','.markdown'):return result(line_fields(markdown(text)))
    if ext in ('.html','.htm'):return result(line_fields(FormHTML().extract(text)))
    if ext=='.xml':
        root=xroot(text)
        if root.tag not in ('form','record'):raise ValueError('unsupported XML root')
        return result((x.tag, x.text if not len(x) else None) for x in root if x.tag in KEYS)
    if ext in ('.json','.jsonl'):
        if ext=='.jsonl' and len([l for l in text.splitlines() if l.strip()])!=1:raise ValueError('requires one record')
        return result(json_form(text))
    return result(table_form(text,'\t' if ext=='.tsv' else ','))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path)
    a=p.parse_args()
    try:
        guard=offline()
        facts=inspect(a.source)
    except Exception:  # Do not expose decoder errors containing source paths or text.
        print('BLOCKED_REVIEW_REQUIRED: unsupported, ambiguous, or unreadable local form.',file=sys.stderr)
        return 2
    sys.stdout.buffer.write((json.dumps({'state':'REVIEW_REQUIRED','network_guard':guard,'facts':facts},ensure_ascii=False)+'\n').encode('utf-8'))
    return 0
if __name__=='__main__':sys.exit(main())
