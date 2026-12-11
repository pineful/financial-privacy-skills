"""Independent synthetic cases for attached Korean particles and audit setup."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from ko_text_review import count_uncertain_customer_names, local_candidates, redact
from reversible_file import make_mask, restore_bytes, require_private_directory


class FeedbackV7(unittest.TestCase):
    def spans(self, s, kind):
        return {s[a:b] for a, b, k in local_candidates(s) if k == kind}

    def test_units_leave_complete_particles_and_prose_in_place(self):
        for number in ('202동1504호', '101동1203호', '305동 702호', '88 동 612 호'):
            for suffix in ('에', '로', '에서', '으로', '에는', '에서부터', '으로만', '으로까지는', '의'):
                with self.subTest(number=number, suffix=suffix):
                    text = f'방문 장소 {number}{suffix} 확인'
                    hits = local_candidates(text)
                    self.assertEqual(self.spans(text, 'ADDRESS_CANDIDATE'), {number})
                    self.assertEqual(redact(text, hits)[0], f'방문 장소 [가림:ADDRESS_CANDIDATE]{suffix} 확인')
        self.assertEqual(self.spans('배송지: 101-1203호에서 확인', 'ADDRESS_CANDIDATE'), {'101-1203호'})
        s = '배송지: 101-1203호로 2회 안내'
        self.assertEqual(redact(s, local_candidates(s))[0], '배송지: [가림:ADDRESS_CANDIDATE]로 2회 안내')
        for text in ('공문 제101-1203호에 따름', '회의실 702호로 이동', '305동702호선',
                     '코드 AB101동1203호', '단계 202동1504호로봇', '주소: 99동\n공문 제101-1203호'):
            with self.subTest(text=text):
                self.assertFalse(self.spans(text, 'ADDRESS_CANDIDATE'))

    def test_attached_honorifics_and_noticeable_negatives(self):
        for text, name in (('Emily Clark님', 'Emily Clark'),
                           ('Alice O’Neil님', 'Alice O’Neil'),
                           ("Maya O'Neil 씨에게만 전달", "Maya O'Neil"),
                           ('고객 Helen Finch에게서 연락', 'Helen Finch'),
                           ('Sofia Reed 고객님께서 문의', 'Sofia Reed'),
                           ('담당 김가온 고객님에게도 전달', '김가온')):
            with self.subTest(text=text):
                self.assertEqual(self.spans(text, 'PERSON_CONTEXT'), {name} if name else set())
        text = '예린 고객, 하람 고객님께서 확인'
        self.assertEqual(self.spans(text, 'AMBIGUOUS_PERSON_CANDIDATE'), {'예린', '하람'})
        self.assertEqual(count_uncertain_customer_names(text), 2)
        for ordinary in ('신규 고객', '연체 고객님에게', '신혼 고객에게만', 'Customer Service Center',
                         'Sales Team님께 전달', 'Emily Clark님들의', 'Blue Harbor라는 회사'):
            self.assertFalse(self.spans(ordinary, 'PERSON_CONTEXT'))
            self.assertFalse(self.spans(ordinary, 'AMBIGUOUS_PERSON_CANDIDATE'))

    def test_explicit_identifier_context_and_roundtrip(self):
        fields = [('여권번호: m420b0897에 기재', 'm420b0897', 'GOVERNMENT_ID_CANDIDATE'),
                  ('passport number: t00123456', 't00123456', 'GOVERNMENT_ID_CANDIDATE'),
                  ('계좌번호: 58307269142로', '58307269142', 'ACCOUNT_CANDIDATE'),
                  ('주민등록번호 앞자리: 970106', '970106', 'KOREAN_ID_CANDIDATE'),
                  ('외국인 등록 번호 뒷 자리: 6******', '6******', 'KOREAN_ID_CANDIDATE'),
                  ('고객님을 305동 702호로 안내', '305동 702호', 'ADDRESS_CANDIDATE'),
                  ('Emily Clark님과 통화', 'Emily Clark', 'PERSON_CONTEXT')]
        for text, value, kind in fields:
            with self.subTest(text=text):
                self.assertIn(value, self.spans(text, kind))
        for text in ('상품코드 m420b0897', '장부 58307269142', '상품코드: 58307269142',
                     '일련번호 앞자리: 970106', '외국인등록번호\n뒷자리: 6******'):
            with self.subTest(text=text):
                self.assertEqual(local_candidates(text), [])
        raw = ''.join(f'상담메모: {s}\n' for s, _, _ in fields).encode()
        masked, receipt = make_mask(raw, '.txt', 'auto', review_note_spans=True)
        for _, value, _ in fields:
            self.assertNotIn(value.encode(), masked)
        self.assertIn('로 안내'.encode(), masked)
        self.assertIn('님과 통화'.encode(), masked)
        self.assertEqual(restore_bytes(masked, receipt), raw)

    def test_explicit_audit_setup_validates_input_and_never_replaces_existing_directory(self):
        def cli(path):
            return subprocess.run(
                [sys.executable, str(ROOT / 'scripts/privacy.py'), 'setup-local-audit', str(path)],
                capture_output=True, env={**os.environ, 'XDG_CONFIG_HOME': str(parent / 'config')})
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp).resolve()
            audit = parent / 'audit'
            self.assertEqual(cli('relative-audit').returncode, 2)
            p = cli(audit)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(json.loads(p.stdout)['state'], 'LOCAL_AUDIT_DIRECTORY_READY')
            self.assertEqual(require_private_directory(audit), audit)
            marker = audit / 'retain'
            marker.touch()
            self.assertEqual(cli(audit).returncode, 2)
            self.assertTrue(marker.is_file())
            if os.name != 'nt':
                self.assertEqual(audit.stat().st_mode & 0o777, 0o700)
                self.assertEqual(cli(parent / 'config').returncode, 2)
