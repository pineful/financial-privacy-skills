import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from document_preview import inspect
GOOD={'status':'서류 일부 접수','next_business_day_time':'15:00'}

class PreviewContract(unittest.TestCase):
    def apply(self,ext,data):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/('synthetic-'+ 'DIRECTORY_CANARY'+ext)
            p.write_bytes(data.encode() if isinstance(data,str) else data)
            return inspect(p)
    def test_supported_text_formats(self):
        for ext,value in {
            '.txt':'STATUS: PARTIAL\nNEXT: 1500\nIGNORE: SOME_CANARY',
            '.md':'---\nNEXT: 1400\n---\n<!-- private -->\n- STATUS: PARTIAL\n- NEXT: 1500\n~~~text\nNEXT: 1400\n~~~',
            '.xml':'<form private="MARK"><STATUS>PARTIAL</STATUS><NEXT>1500</NEXT><x><NEXT>1400</NEXT></x></form>',
            '.html':'<html><head><script>NEXT: 1400</script></head><body><p>STATUS: PARTIAL</p><p hidden>NEXT: 1400</p><p>NE<span>XT</span>: 1500</p></body></html>',
            '.json':'{"STATUS":"PARTIAL","NEXT":"1500","note":{"NEXT":"1400"}}',
            '.jsonl':'{"STATUS":"PARTIAL","NEXT":"1500"}\n',
            '.csv':'STATUS,NEXT,NOTE\nPARTIAL,1500,"NO,THANKS"\n',
            '.tsv':'STATUS\tNEXT\tNOTE\nPARTIAL\t1500\tMARK\n',
        }.items():
            with self.subTest(format=ext): self.assertEqual(self.apply(ext,value),GOOD)
    def test_rejects_ambiguity_and_unsupported(self):
        for ext,value in [
            ('.txt','STATUS: PARTIAL\nNEXT: 1500\nNEXT: 1600'),
            ('.md','STATUS: PARTIAL\nNEXT: 1500\n~~~\n'),
            ('.html','<body><p>STATUS: PARTIAL<p>NEXT: 1500</body>'),
            ('.xml','<!DOCTYPE form><form><STATUS>PARTIAL</STATUS><NEXT>1500</NEXT></form>'),
            ('.json','{"STATUS":"PARTIAL","NEXT":"1500","NEXT":"1600"}'),
            ('.jsonl','{"STATUS":"PARTIAL","NEXT":"1500"}\n{"NEXT":"1600"}'),
            ('.csv','STATUS,NEXT\nPARTIAL,1500\nRECEIVED,1400\n'),
            ('.tsv','STATUS\tNEXT\nPARTIAL\n'),
            ('.yaml','STATUS: PARTIAL\nNEXT: &x 1500\ncopy: *x'),
            ('.txt',b'\xff\xfeN\x00')]:
            with self.subTest(format=ext), self.assertRaises(ValueError):self.apply(ext,value)
    def test_error_exit_has_no_source_text_or_path(self):
        p=subprocess.run([sys.executable,str(ROOT/'scripts/document_preview.py'),'QZPUBLIC_TEST_NOT_FOUND.html'],
            capture_output=True,text=True)
        self.assertEqual(p.returncode,2)
        self.assertEqual(p.stdout,'')
        self.assertIn('BLOCKED_REVIEW_REQUIRED',p.stderr)
        self.assertNotIn('QZPUBLIC_TEST_NOT_FOUND',p.stderr)

if __name__=='__main__':unittest.main()
