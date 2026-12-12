"""Synthetic inputs only; no reviewer corpus or customer data."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from ko_text_review import local_candidates
import reversible_file as rf


class FeedbackV6(unittest.TestCase):
    def test_selective_note_masks_compact_identifiers_and_contextual_names(self):
        pairs = [('동호수 101동1203호 확인','101동1203호'),
                 ('식별값 M00000999 확인','M00000999'),
                 ('입금 대상 999123456789 확인','999123456789'),
                 ('Jane Example called','Jane Example'),
                 ('고객 Sarah Example와 상담','Sarah Example')]
        raw = ('\n'.join('상담메모: 일반 안내. '+s for s,_ in pairs)+'\n').encode()
        masked, receipt = rf.make_mask(raw,'.txt','auto',review_note_spans=True)
        self.assertIn('일반 안내'.encode(),masked)
        for _, v in pairs:
            self.assertNotIn(v.encode(),masked)
        self.assertEqual(rf.restore_bytes(masked,receipt),raw)

    def test_narrow_business_and_log_exceptions(self):
        for ordinary in ('주부 고객 상담','신혼 고객 안내','Customer Service Center',
                         '로그 20261211153045', '상품코드 9998887773'):
            with self.subTest(ordinary=ordinary):
                self.assertEqual(local_candidates(ordinary),[])
        for candidate in ('계좌 20261211153045','로그 20261311153045','박가온 고객 상담'):
            with self.subTest(candidate=candidate):
                self.assertTrue(local_candidates(candidate))

    def test_encrypted_identity_never_falls_back_or_prompts_without_tty(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d).resolve()
            for path, data in ((p/rf.PLAIN_IDENTITY,b'AGE-SECRET-KEY-PQ-fake'),
                               (p/rf.ENCRYPTED_IDENTITY,rf.AGE_HEADER+b'-> scrypt example\n')):
                path.write_bytes(data)
            with patch.object(rf,'config',return_value=p), patch.object(rf,'require_private_directory',return_value=p), patch.object(rf,'crypto') as crypto:
                with self.assertRaises(rf.IdentityProtectionError):
                    rf.decrypt_map_bytes(rf.AGE_HEADER)
                crypto.assert_not_called()
        with patch.object(rf.sys.stdin,'isatty',return_value=False):
            with self.assertRaises(rf.IdentityProtectionError):
                rf.crypto('age',['--passphrase'],b'not a key',interactive=True)

    def test_audit_minimal_records_and_failure_before_output(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d).resolve()
            audit=p/'audit'; audit.mkdir(mode=0o700)
            output=p/'synthetic-customer.txt'; private=b'not for the audit'
            if rf.WINDOWS:
                from windows_local_security import restrict_private
                restrict_private(audit)
            rf.audited_output(audit,output,private,'restore')
            records=[json.loads(x.read_text()) for x in audit.iterdir()]
            self.assertEqual(output.read_bytes(),private)
            self.assertEqual({r['phase'] for r in records},{'started','completed'})
            self.assertEqual(len({r['event'] for r in records}),1)
            for event in records:
                self.assertEqual(set(event),{'schema','event','utc','operation','phase'})
            new=p/'output-must-not-exist.txt'
            with self.assertRaises(rf.AuditRecordError):
                rf.audited_output(p/'missing',new,private,'restore-result')
            self.assertFalse(new.exists())
