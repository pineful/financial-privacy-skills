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

    def test_money_and_account_overlap_is_not_an_address(self):
        for source, account, amount in [
            ('계좌 000-00-200001로 12,340,000원', '000-00-200001', '12,340,000'),
            ('계좌번호: 000-00-200001로 12,340,000원', '000-00-200001', '12,340,000'),
            ('000-0000-200001로 1억 2,340만 원', '000-0000-200001', '1억 2,340만'),
            ('0000‑000‑200001로 45000 KRW', '0000‑000‑200001', '45000'),
            ('000-0000-200001로 12,340,000원을 이체했다.', '000-0000-200001', '12,340,000'),
        ]:
            with self.subTest(source=source):
                spans = local_candidates(source, mask_amounts=True)
                self.assertEqual({source[a:b] for a,b,k in spans if k == 'ACCOUNT_CANDIDATE'}, {account})
                self.assertEqual({source[a:b].strip() for a,b,k in spans if k == 'FINANCIAL_AMOUNT'}, {amount})
                self.assertNotIn('ADDRESS_CANDIDATE', {k for _,_,k in spans})
                preview, _ = redact(source, spans)
                self.assertNotIn(account.split('-')[0] if '-' in account else account, preview)
                self.assertNotIn(amount, preview)

    def test_genuine_numeric_road_survives_overlap_fix(self):
        source = '배송지: 1100로 12 101동 501호'
        preview, counts = redact(source, local_candidates(source))
        self.assertEqual(counts, {'ADDRESS_CANDIDATE': 2})
        self.assertNotIn('1100로 12', preview)
        self.assertNotIn('101동 501호', preview)

    def test_context_name_and_two_card_shapes(self):
        source = '김하늘이 송금했다. 결제에 0000-1111-2222-3333 사용. 카드번호 0000111122223333.'
        preview, counts = redact(source, local_candidates(source))
        for value in ('김하늘', '0000-1111-2222-3333', '0000111122223333'):
            self.assertNotIn(value, preview)
        self.assertEqual(counts['CARD_CANDIDATE'], 2)
