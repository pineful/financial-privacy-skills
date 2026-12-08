import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
CLI=ROOT/'scripts/document_preview.py'
OPF='http://www.idpf.org/2007/opf/'
HS='http://www.hancom.co.kr/hwpml/2011/section'
HP='http://www.hancom.co.kr/hwpml/2011/paragraph'

class HancomPreview(unittest.TestCase):
    def make(self,path,*,repeat=False,content=True):
        doc=f'<hs:sec xmlns:hs="{HS}" xmlns:hp="{HP}">'
        for line in (['STATUS: PARTIAL','NEXT: 1500','SYNTHETIC_SECRET'] if content else ['SYNTHETIC_SECRET'])+(['NEXT: 1600'] if repeat else []):
            doc+=f'<hp:p><hp:run><hp:t>{line}</hp:t></hp:run></hp:p>'
        with zipfile.ZipFile(path,'w') as z:
            z.writestr('mimetype','application/hwp+zip')
            z.writestr('Contents/content.hpf',f'<package xmlns="{OPF}"><manifest><item id="main" href="section0.xml"/></manifest><spine><itemref idref="main"/></spine></package>')
            z.writestr('Contents/section0.xml',doc+'</hs:sec>')
            z.writestr('Preview/PrvText.txt','STATUS: PARTIAL\nNEXT: 1500\nSYNTHETIC_PREVIEW')
    def exec(self,path):
        return subprocess.run([sys.executable,str(CLI),str(path)],capture_output=True,check=False)
    def test_body_not_preview_and_duplicate_blocks(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'SYNTHETIC_FILENAME.hwpx'
            self.make(path); r=self.exec(path)
            self.assertEqual(r.returncode,0)
            self.assertEqual(json.loads(r.stdout)['facts'],{'status':'서류 일부 접수','next_business_day_time':'15:00'})
            self.assertNotIn(b'SYNTHETIC_',r.stdout+r.stderr)
            for options in ({'repeat':True},{'content':False}):
                self.make(path,**options);r=self.exec(path)
                self.assertEqual(r.returncode,2)
                self.assertEqual(r.stdout,b'')
    def test_binary_extension_is_not_an_alias_for_zip(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'SYNTHETIC_FILENAME.hwp'
            self.make(path);r=self.exec(path)
            self.assertEqual(r.returncode,2)
            self.assertEqual(r.stdout,b'')
            self.assertNotIn(b'SYNTHETIC_',r.stderr)
if __name__=='__main__':unittest.main()
