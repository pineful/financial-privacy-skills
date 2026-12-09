from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from ko_text_review import local_candidates, redact


class ResidualTest(unittest.TestCase):
    def test_address_and_truncated_phone_families(self):
        cases = [
            ('배송지: 모형길 18 104동 1204호','모형길 18','104동 1204호'),
            ('주소: 220동 9505호','220동 9505호'),
            ('전화: 714-0123','714-0123'),
            ('02-900-0000 / 031 9000 0000','02-900-0000','031 9000 0000'),
            ('담당 연락처：8003–0050','8003–0050'),
        ]
        for text,*private in cases:
            for fragment in private:
                draft,_ = redact(text,local_candidates(text))
                self.assertNotIn(fragment,draft)

    def test_ordinary_context_unmodified_by_new_review_heuristics(self):
        text = '상담 고객 / 해당 고객 / 공지 제13호 / 일반 123-4567 / 초안'
        self.assertEqual(local_candidates(text),[])
