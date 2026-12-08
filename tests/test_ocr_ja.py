import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from ocr_ja import extract_facts

class JapaneseOCRContract(unittest.TestCase):
    def test_two_fixed_fields_and_no_raw_values(self):
        self.assertEqual(extract_facts('氏名：合成客\n受 付 状 況 ： 一 部 受 付\n回答期限：１５：００'),{
            'status':'書類を一部受領','next_business_day_time':'15:00'})
    def test_duplicate_unknown_and_multiline_hold(self):
        for data in ['受付状況：一部受付\n回答期限：午後三時\n受付状況：受付完了',
                     '受付状況：担当者想定\n回答期限：午後三時',
                     '受付状況：一部受付\n回答期限：\n午後三時',
                     '受付状況：一部受付\n期 限：午後三時',
                     '受付状況：一部受付\n回答期限：送金承認15:00']:
            with self.subTest(data=data), self.assertRaises(ValueError):
                extract_facts(data)
    def test_cli_does_not_echo_path_on_rejection(self):
        with tempfile.TemporaryDirectory() as d:
            p=subprocess.run([sys.executable,str(ROOT/'scripts/ocr_ja.py'),'QZFAKEPRIVATEPATH.ja',
                              '--tessdata-dir',d],capture_output=True,text=True)
            self.assertEqual(p.returncode,2)
            self.assertEqual(p.stdout,'')
            self.assertIn('BLOCKED_REVIEW_REQUIRED',p.stderr)
            self.assertNotIn('QZFAKEPRIVATEPATH',p.stderr)

if __name__=='__main__':unittest.main()
