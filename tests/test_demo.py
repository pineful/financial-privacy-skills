import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from demo import FIXTURES, mask, restore

class Demo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
    def test_all_languages_minimum(self):
        for lang,(label,name,status) in FIXTURES.items():
            with self.subTest(lang=lang):
                ans=mask(lang,'minimal',self.root)
                self.assertEqual(ans['facts']['status'],status)
                self.assertEqual(ans['state'],'REVIEW_REQUIRED')
                self.assertNotIn(name,str(ans))
        self.assertEqual(list(self.root.iterdir()),[])
    def test_all_languages_roundtrip(self):
        for lang,(label,name,status) in FIXTURES.items():
            with self.subTest(lang=lang):
                ans=mask(lang,'token',self.root)
                original=Path(ans['local_masked_file']).read_text(encoding='utf-8')
                self.assertIn(label,original)
                self.assertNotIn(name,original)
                receipt=restore(ans['job_id'],True,self.root)
                self.assertNotIn(name,str(receipt))
                self.assertIn(name,Path(receipt['local_file']).read_text(encoding='utf-8'))
    def test_no_confirmation_or_invalid_job(self):
        a=mask('ko','token',self.root)
        for args in [(a['job_id'],False),('../bad',True)]:
            with self.assertRaises(ValueError):
                restore(*args,self.root)
    def test_changed_duplicate_or_wrong_job(self):
        a=mask('ja','token',self.root)
        b=mask('en','token',self.root)
        target=Path(a['local_masked_file'])
        orig=target.read_text(encoding='utf-8')
        for txt in [orig+' extra',orig+orig,Path(b['local_masked_file']).read_text(encoding='utf-8')]:
            target.write_text(txt,encoding='utf-8')
            with self.assertRaises(ValueError):
                restore(a['job_id'],True,self.root)
        self.assertFalse((target.parent/'restored-local.txt').exists())
