"""Local comparisons for the post-v1.2.1 user feedback; synthetic values only."""
from io import BytesIO
from pathlib import Path
import sys
import unittest
from openpyxl import Workbook, load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from ko_text_review import local_candidates
from reversible_file import make_mask, make_xlsx_mask, restore_bytes

# 43 independently specified expected sensitive spans; opt-in for the four amounts.
POSITIVE = (
    ('김하늘 고객님께 연락했다', '김하늘'), ('하늘이가 직접 왔다', '하늘'),
    ('김 과장이 안내했다', '김 과장'), ('김하늘이 송금했다', '김하늘'),
    ('성명: 홍기록', '홍기록'), ('고객명: 문하늘', '문하늘'),
    ('계좌 000-00-200001로 12월에 이체했다', '000-00-200001'),
    ('계좌 예시 000-0000-200002', '000-0000-200002'),
    ('은행계좌: 1234-123-500001', '1234-123-500001'),
    ('계좌 555-123-000001', '555-123-000001'),
    ('계좌번호 661234567891', '661234567891'),
    ('생년월일: 1992.07.23', '1992.07.23'),
    ('생년월일 19920723', '19920723'),
    ('주민번호 990231-1******', '990231-1******'),
    ('외국인번호: 990231-5******', '990231-5******'),
    ('010-0000-3822입니다', '010-0000-3822'),
    ('전화 714-0123', '714-0123'), ('연락처：8003–0050', '8003–0050'),
    ('+82 10 0000 0000', '+82 10 0000 0000'),
    ('공일공 일이삼사 오육칠팔', '공일공 일이삼사 오육칠팔'),
    ('메일 synthetic@example.invalid', 'synthetic@example.invalid'),
    ('카드번호 0000111122223333', '0000111122223333'),
    ('결제 0000-1111-2222-3333', '0000-1111-2222-3333'),
    ('여권번호: X123A4567', 'X123A4567'),
    ('차량번호 12가3456', '12가3456'), ('렌터카 123하 0001', '123하 0001'),
    ('차량 37배0001', '37배0001'),
    ('배송지는 가상시 예시구 샘플동', '가상시 예시구 샘플동'),
    ('거주지는 가상군 예시면입니다.', '가상군 예시면'),
    ('주소는 시범대로입니다. 배송지: 모형대로', '모형대로'),
    ('도로명 주소 예시로 42', '예시로 42'),
    ('배달지는 샘플동 10번지', '샘플동 10번지'),
    ('고객번호 AB-49352', 'AB-49352'), ('고객 ID: EX_9811', 'EX_9811'),
    ('customer ID: TEST-0042', 'TEST-0042'),
    ('고객 식별번호는 1000042', '1000042'),
    ('접속 IP 주소 192.0.2.42', '192.0.2.42'),
    ('서버 [2001:db8::a]를 검사했다', '2001:db8::a'),
    ('주소: 203.0.113.2', '203.0.113.2'),
    ('이체금 3억2천만원', '3억2천만'),
    ('예시 1억 2,340만 원', '1억 2,340만 '),
    ('금액 12,340,000원', '12,340,000'),
    ('가상 45000 KRW', '45000 '),
)
NEGATIVE = (
    '신규 고객에게 안내했다.', '연체 고객님께 연락했다.', '상담 고객에게 전달했다.',
    '해당 고객이 왔다.', '기존 고객님이 문의했다.', '우수 고객으로 분류했다.',
    '관리자에게 전달했다.', '일반 고객을 등록했다.', '휴면 고객이 조회했다.',
    '등록 고객은 확인 대상이다.', '문서번호 123-4567-890123으로 접수했다.',
    '공문 번호: 111-3333-000005', '접수번호 777-123-012345',
    '주문번호 4321-321-111222', '공지 제13호', '배포 버전 1.2.3.4',
    '오류 코드 2026-03-18', '부서 회의 13:40:00', '표시용 :: 구분자', '잘못된 IP 999.0.2.3',
)

class ReviewFeedback(unittest.TestCase):
    def test_detect_expected_spans_without_protecting_a_substring_only(self):
        self.assertEqual(len(POSITIVE),43)
        for text,want in POSITIVE:
            with self.subTest(text=text):
                self.assertIn(want,{text[a:b] for a,b,_ in local_candidates(text, mask_amounts=True)})

    def test_no_mask_on_clean_controls(self):
        self.assertEqual(len(NEGATIVE),20)
        for text in NEGATIVE:
            with self.subTest(text=text):
                self.assertEqual(local_candidates(text),[])

    def test_mask_and_restore_with_both_policies_across_formats(self):
        for suffix,src in [
            ('.txt','문서번호: 123-4567-890123\n고객번호: EX-42\n대출금액: 3억2천만원\n'),
            ('.csv','고객번호,금액\nEX-42,3억2천만원\n'),
            ('.tsv','고객번호\t금액\nEX-42\t3억2천만원\n'),
            ('.json','{"고객번호":"EX-42","금액":"3억2천만원"}'),
            ('.jsonl','{"고객번호":"EX-42","금액":"3억2천만원"}\n'),
        ]:
            for opt in (False,True):
                with self.subTest(suffix=suffix,opt=opt):
                    raw=src.encode()
                    masked,mapping=make_mask(raw,suffix,'columns',mask_amounts=opt)
                    self.assertNotIn(b'EX-42',masked)
                    if suffix=='.txt':
                        # The final boundary independently recognizes an identity-shaped
                        # suffix. Keep neither that suffix nor an unmasked half.
                        self.assertNotIn(b'123-4567-890123',masked)
                        self.assertNotIn(b'890123',masked)
                    self.assertEqual('3억2천만원'.encode() in masked,not opt)
                    self.assertEqual(restore_bytes(masked,mapping),raw)

    def test_policy_does_not_exempt_nonfinancial_or_mixed_workbook_cells(self):
        for layout in ('auto','columns','pairs'):
            with self.subTest(layout=layout):
                book=Workbook()
                rows=(('고객번호','EX-42'),('금액','3억2천만원'),('잔액','192.0.2.42')) if layout=='pairs' else (
                    ('고객번호','금액'),('EX-42','3억2천만원'),('EX-43','192.0.2.42'))
                for row in rows:
                    book.active.append(row)
                stream=BytesIO()
                book.save(stream)
                book.close()
                raw=stream.getvalue()
                for opt in (False,True):
                    masked,receipt=make_xlsx_mask(raw,layout,mask_amounts=opt)
                    review=load_workbook(BytesIO(masked))
                    combined=str(list(review.active.values))
                    review.close()
                    self.assertNotIn('EX-42',combined)
                    self.assertNotIn('192.0.2.42',combined)
                    self.assertEqual('3억2천만원' in combined,not opt)
                    self.assertEqual(restore_bytes(masked,receipt),raw)

    def test_punctuation_in_real_label_is_not_a_prose_exception(self):
        raw='고객.I.D: SYNTHETIC-42'.encode()
        masked, receipt = make_mask(raw,'.txt','columns',prompt=True)
        self.assertNotIn(b'SYNTHETIC-42',masked)
        self.assertEqual(restore_bytes(masked,receipt),raw)

    def test_money_registration_and_contact_conflicts(self):
        src='요청: 신규 고객, 김하늘 고객님, 계좌 000-00-200001로 3억2천만원을 이체했다.'
        raw=src.encode()
        for opt in (False,True):
            masked,receipt=make_mask(raw,'.txt','columns',prompt=True,mask_amounts=opt)
            self.assertNotIn('김하늘'.encode(),masked)
            self.assertNotIn(b'000-00-200001',masked)
            self.assertIn('신규 고객'.encode(),masked)
            self.assertEqual('3억2천만원'.encode() in masked,not opt)
            self.assertEqual(restore_bytes(masked,receipt),raw)
