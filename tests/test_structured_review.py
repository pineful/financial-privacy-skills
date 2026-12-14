import csv
import io
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
CLI=ROOT/'scripts/structured_review.py'
sys.path.insert(0,str(CLI.parent))
import structured_review
MARKER='QZPRIVATEMARKER'
OPF='http://www.idpf.org/2007/opf/'
HP='http://www.hancom.co.kr/hwpml/2011/paragraph'
HS='http://www.hancom.co.kr/hwpml/2011/section'
EXPECTED=['ACCOUNT','NAME','FREE_TEXT','UNKNOWN']
HEADERS=['계좌번호','고객명','비고',MARKER+'헤더']
ROWS=[['신한 공 일 공 / 가상 QZPRIVATEMARKER','하늘이가 직접 왔다','첫 줄\n비공개 QZPRIVATEMARKER','987654'],
      ['顧客-１２３／abc','[가림]','010-0000-0000','QZPRIVATEMARKER']]
HIDE='[가림]'

def hancom(path,merged=False):
    out=f'<hs:sec xmlns:hs="{HS}" xmlns:hp="{HP}"><hp:p><hp:run><hp:tbl rowCnt="3" colCnt="4">'
    for ri,row in enumerate([HEADERS,*ROWS]):
        out+='<hp:tr>'
        for ci,val in enumerate(row):
            span=2 if merged and ri==ci==0 else 1
            out+=f'<hp:tc><hp:subList><hp:p><hp:run><hp:t>{val}</hp:t></hp:run></hp:p></hp:subList><hp:cellAddr colAddr="{ci}" rowAddr="{ri}"/><hp:cellSpan colSpan="{span}" rowSpan="1"/></hp:tc>'
        out+='</hp:tr>'
    out+=f'</hp:tbl></hp:run></hp:p><hp:p><hp:run><hp:t>{MARKER}</hp:t></hp:run></hp:p></hs:sec>'
    with zipfile.ZipFile(path,'w') as z:
        z.writestr('mimetype','application/hwp+zip')
        z.writestr('Contents/content.hpf',f'<package xmlns="{OPF}"><manifest><item id="s" href="section0.xml"/></manifest><spine><itemref idref="s"/></spine></package>')
        z.writestr('Contents/section0.xml',out)
        z.writestr('Preview/PrvText.txt',MARKER)

class StructuredPreview(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
    def file(self,ext,text=None):
        path=Path(self.temp.name)/(MARKER+ext)
        if text is not None:path.write_text(text,encoding='utf-8')
        return path
    def call(self,path,layout='pairs',ok=True):
        if not sys.platform.startswith('linux'):
            # Exercise only the parser with synthetic fixtures here. The
            # production CLI must not read input without verified isolation.
            if not ok:
                with self.assertRaises((ValueError, csv.Error)):
                    structured_review.inspect(path,layout)
                return None
            blocks=structured_review.inspect(path,layout)
            trace=json.dumps(blocks,ensure_ascii=False)
            for literal in (MARKER, ROWS[0][1], ROWS[1][0], '010-0000-0000','987654'):
                self.assertNotIn(literal,trace)
            return blocks[0]
        r=subprocess.run([sys.executable,str(CLI),str(path),'--layout',layout],capture_output=True,timeout=12)
        trace=r.stdout+r.stderr
        self.assertNotIn(MARKER.encode(),trace)
        for literal in ('하늘이가','顧客-','010-0000-0000','987654'):
            self.assertNotIn(literal.encode(),trace)
        if not ok:
            self.assertEqual((r.returncode,r.stdout),(2,b''))
            self.assertEqual(r.stderr,b'BLOCKED_REVIEW_REQUIRED: unsupported or ambiguous structure.\n')
            return None
        self.assertEqual((r.returncode,r.stderr),(0,b''))
        data=json.loads(r.stdout)
        self.assertEqual(set(data),{'state','network_guard','blocks'})
        self.assertEqual((data['state'],data['network_guard']),('REVIEW_REQUIRED','linux_no_new_sockets'))
        return data['blocks'][0]
    def test_cli_guard_stops_before_parser_without_isolation(self):
        valid=self.file('.json',json.dumps({'name': MARKER}))
        with patch.object(structured_review,'require_no_egress',side_effect=RuntimeError), \
             patch.object(structured_review,'inspect') as parse, \
             patch.object(sys,'argv',[str(CLI),str(valid),'--layout','pairs']), \
             patch('sys.stderr',new_callable=io.StringIO) as err:
            self.assertEqual(structured_review.main(),2)
            parse.assert_not_called()
            self.assertEqual(err.getvalue().splitlines(),
                             ['BLOCKED_REVIEW_REQUIRED: verified Linux network isolation is unavailable.'])
        if not sys.platform.startswith('linux'):
            r=subprocess.run([sys.executable,str(CLI),str(valid),'--layout','pairs'],
                             capture_output=True,text=True,encoding='utf-8',timeout=12)
            self.assertEqual((r.returncode,r.stdout),(2,''))
            self.assertEqual(r.stderr.splitlines(),
                             ['BLOCKED_REVIEW_REQUIRED: verified Linux network isolation is unavailable.'])

    def table(self,path):
        self.assertEqual(self.call(path,'columns'),{'columns':EXPECTED,'rows':[[HIDE]*4,[HIDE]*4]})
    def fields(self,path,cats):
        self.assertEqual(self.call(path)['fields'],[{'category':c,'value':HIDE} for c in cats])
    def test_words_not_value_shape(self):
        for v in ('NULL','공 일 공','-','xyz/A','하늘이가 직접 왔다','１２３','2020年1月2日','',HIDE,'=1+999'):
            with self.subTest(value=v):
                self.fields(self.file('.txt',f'계좌번호: {v} {MARKER}\n고객 ID = {v}\n備考: {v}'),['ACCOUNT','IDENTIFIER','FREE_TEXT'])
    def test_mapping_nested_and_unknown(self):
        p=self.file('.json',json.dumps({'customer':{'顧客名':MARKER, 'api_key':{'pieces':[MARKER,1]},MARKER:MARKER},'dob':None}))
        blocks=self.call(p)
        self.assertEqual(blocks,{'fields':[{'category':'GROUP','value':[{'category':x,'value':HIDE} for x in ('NAME','SECRET','UNKNOWN')]},{'category':'BIRTH_DATE','value':HIDE}]})
        self.fields(self.file('.json',json.dumps({'accountNumber':[MARKER],'email':{},'name':False})),['ACCOUNT','ADDRESS','NAME'])
    def test_xml_yaml_ini(self):
        self.fields(self.file('.xml',f'<form><口座番号><value data="{MARKER}"/></口座番号><birth_date>{MARKER}</birth_date><memo>{MARKER}</memo></form>'),['ACCOUNT','BIRTH_DATE','FREE_TEXT'])
        self.fields(self.file('.yml',f'고객명: {MARKER}\n계좌번호: [a, b]\n비고: |\n  {MARKER}\n  이어지는 메모'),['NAME','ACCOUNT','FREE_TEXT'])
        self.fields(self.file('.ini',f'[Form]\n고객명={MARKER}\n계좌번호=not-a-number'),['NAME','ACCOUNT'])
    def test_delimiters(self):
        for ext,sep in (('.csv',','),('.tsv','\t')):
            path=self.file(ext)
            with path.open('w',encoding='utf8',newline='') as f:csv.writer(f,delimiter=sep).writerows([HEADERS,*ROWS])
            self.table(path)
    def test_md_html(self):
        md='\n'.join('| '+' | '.join(x)+' |' for x in [HEADERS,['---']*4,*[[v.replace('\n',' ') for v in r] for r in ROWS]])
        self.table(self.file('.md',md))
        tags=lambda tag,row:'<tr>'+''.join(f'<{tag}>{v}</{tag}>' for v in row)+'</tr>'
        self.table(self.file('.html','<body><p>'+MARKER+'</p><table>'+tags('th',HEADERS)+''.join(tags('td',r) for r in ROWS)+'</table></body>'))
        self.fields(self.file('.md',f'|항목|값|\n|---|---|\n|계좌번호|{MARKER}|\n|성명|{MARKER}|'),['ACCOUNT','NAME'])
    def test_hancom_table(self):
        path=self.file('.hwpx');hancom(path)
        self.table(path)
        hancom(path,True);self.call(path,'columns',ok=False)
    def test_hancom_paragraphs_and_jsonl(self):
        path=self.file('.hwpx')
        with zipfile.ZipFile(path,'w') as z:
            z.writestr('mimetype','application/hwp+zip')
            z.writestr('Contents/content.hpf',f'<package xmlns="{OPF}"><manifest><item id="s" href="section0.xml"/></manifest><spine><itemref idref="s"/></spine></package>')
            z.writestr('Contents/section0.xml',f'<hs:sec xmlns:hs="{HS}" xmlns:hp="{HP}"><hp:p><hp:run><hp:t>계좌번호: {MARKER}</hp:t></hp:run></hp:p></hs:sec>')
        self.fields(path,['ACCOUNT'])
        p=self.file('.jsonl',f'{{"name":"{MARKER}"}}\n{{"dob":"{MARKER}"}}\n')
        self.assertEqual(self.call(p)['fields'],[[{'category':c,'value':HIDE}] for c in ('NAME','BIRTH_DATE')])
    def test_office_real_packages(self):
        try:
            import openpyxl
            from docx import Document
            from pptx import Presentation
            from pptx.util import Inches
        except ImportError:
            self.skipTest('optional synthetic fixture generators missing')
        table_data=[HEADERS,*ROWS]
        w=Document();w.add_paragraph(MARKER)
        tbl=w.add_table(rows=3,cols=4)
        for ri,row in enumerate(table_data):
            for ci,v in enumerate(row):tbl.cell(ri,ci).text=v
        p=self.file('.docx');w.save(p);self.table(p)
        tbl.cell(1,0).merge(tbl.cell(1,1));w.save(p);self.call(p,'columns',ok=False)
        p=self.file('.pptx');deck=Presentation();sl=deck.slides.add_slide(deck.slide_layouts[6])
        tbl=sl.shapes.add_table(3,4,0,0,Inches(7),Inches(4)).table
        for ri,row in enumerate(table_data):
            for ci,v in enumerate(row):tbl.cell(ri,ci).text=v
        deck.save(p);self.table(p)
        p=self.file('.xlsx');book=openpyxl.Workbook();sheet=book.active
        for row in table_data:sheet.append(row)
        sheet['B3']='=1+999'
        book.save(p);self.table(p)
        sheet.merge_cells('A2:B2');book.save(p);self.call(p,'columns',ok=False)
    def test_fail_closed(self):
        for ext,t,layout in (
            ('.csv',f'연락처,전화번호\n{MARKER}','columns'),
            ('.json',f'{{"dob":"{MARKER}","dob":"{MARKER}"}}','pairs'),
            ('.txt',f'계좌번호: {MARKER}\n  {MARKER}','pairs'),
            ('.xml',f'<!DOCTYPE form><form><name>{MARKER}</name></form>','pairs'),
            ('.html',f'<table><tr><th colspan="2">name</th></tr><tr><td>{MARKER}</td></tr></table>','columns'),
            ('.html',f'<table><tr><th>name</th></tr><tr><td>{MARKER}</td></tr>','columns'),
            ('.yaml',f'dob: &a {MARKER}\nname: *a','pairs'),
            ('.hwp',MARKER,'pairs'),
            ('.pdf',MARKER,'pairs'),
        ):
            with self.subTest(ext=ext):
                self.call(self.file(ext,t),layout,ok=False)
if __name__=='__main__':unittest.main()
