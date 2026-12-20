"""5th review reproductions using newly generated, synthetic fixtures."""
import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from ko_text_review import count_uncertain_customer_names, local_candidates
from reversible_file import make_mask, make_xlsx_mask, residual_number_runs, restore_bytes


SENSITIVE = (
    ('윤호 씨에게 안내 후 윤호 고객님이 연락했다', '윤호'),
    ('서진 씨에게 안내 후 서진 고객과 통화했다', '서진'),
    ('고객 강가온 과장에게 전달', '강가온'),
    ('식별 정보 000101.3000000 확인', '000101.3000000'),
    ('식별 정보 000101-3000000 확인', '000101-3000000'),
    ('입금 대상 99900000042000 확인', '99900000042000'),
    ('사업자번호 9998887770 확인', '9998887770'),
    ('기록 M000Z0042 확인', 'M000Z0042'),
    ('예시단지 102동 304호 방문', '예시단지 102동 304호'),
    ('주차 차량 서울12가0000 확인', '서울12가0000'),
    ('Customer Jane Example requested a callback', 'Jane Example'),
    ('자택은 가상구 모의동 지점 근처', '가상구 모의동'),
)
ORDINARY = (
    '한도 고객 상담', '구매 고객님 문의', '주택 고객 안내',
    '편의 고객 연결', '소액 고객 설명', '모바일 고객 문의',
    '박람회 고객 행사', '신규 고객 상담', '연체 고객님 응대',
    '가상구 모의동 영업점에서 진행',
    '문의번호 2026-1211-0001', '접수번호 2026-1211-0002',
    '보고서에 2026.12.11 기록', '전체 12345678901234원',
)


class FeedbackV5(unittest.TestCase):
    def test_candidate_ranges_and_standalone_review(self):
        for text, original in SENSITIVE:
            with self.subTest(text=text):
                start = text.index(original)
                self.assertTrue(any(a <= start and start+len(original) <= b
                                    for a,b,_ in local_candidates(text)))
        self.assertEqual(count_uncertain_customer_names('윤호 고객님이 연락'), 1)
        for text in ORDINARY:
            with self.subTest(text=text):
                self.assertEqual(local_candidates(text), [])

    def test_note_file_selective_mask_and_exact_restore(self):
        raw = ('상품: 정기예금 12개월\n' +
               '\n'.join('상담메모: 일반 안내. '+text for text,_ in SENSITIVE) +
               '\n문의번호: 2026-1211-0001\n').encode()
        masked, pair = make_mask(raw, '.txt', 'auto', review_note_spans=True)
        result = masked.decode()
        for _, original in SENSITIVE:
            self.assertNotIn(original, result)
        self.assertIn('정기예금 12개월', result)
        self.assertIn('일반 안내', result)
        self.assertIn('2026-1211-0001', result)
        self.assertEqual(restore_bytes(masked, pair), raw)

    def test_selective_workbook_note_mask_and_exact_restore(self):
        from openpyxl import Workbook, load_workbook
        book = Workbook()
        book.active.append(['상담메모'])
        for text,_ in SENSITIVE:
            book.active.append(['일반 안내. '+text])
        buf=io.BytesIO()
        book.save(buf)
        raw=buf.getvalue()
        stats={'residual_number_runs':0}
        masked, pair=make_xlsx_mask(raw,'columns',review_note_spans=True,stats=stats)
        out=load_workbook(io.BytesIO(masked))
        self.addCleanup(out.close)
        for i,(_,original) in enumerate(SENSITIVE, 2):
            v=out.active.cell(i,1).value
            self.assertIn('일반 안내',v)
            self.assertNotIn(original,v)
        self.assertEqual(stats['customer_name_review_candidates'],0)
        self.assertEqual(restore_bytes(masked,pair),raw)

    def test_dotted_and_hyphenated_residual_count(self):
        self.assertEqual(residual_number_runs('991399.9999999 991399-9999999'),2)
        self.assertEqual(residual_number_runs('991399\n9999999 2026.12.11'),0)
        self.assertEqual(residual_number_runs('ZPRIV2_'+'1'*32+'_'+'2'*32+'_END'),0)
