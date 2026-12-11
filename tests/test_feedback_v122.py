"""Regression fixtures are synthetic and independent of the reviewer's files."""
import io
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1] / 'scripts'))
from ko_text_review import count_uncertain_customer_names, local_candidates
from result_rehydration import UnsafeResultText, check_plain_result
from reversible_file import make_mask, make_xlsx_mask, restore_bytes


class Feedback122(unittest.TestCase):
    def test_ambiguous_business_terms_not_promoted_to_names(self):
        ordinary = ['한도 고객을 상담했다.','구매 고객님께 안내했다.',
                    '주택 고객 연락 건','편의 고객에게 설명했다.','소액 고객 명단']
        for text in ordinary:
            with self.subTest(text=text):
                self.assertFalse(any(k.startswith('PERSON') for a,b,k in local_candidates(text)))
                self.assertGreater(count_uncertain_customer_names(text),0)
        text = '하늘 고객님이 기다린다. 박하늘 고객님이 접수했다.\n고객명: 이하'
        self.assertNotIn('하늘 고객님', {text[a:b] for a,b,k in local_candidates(text)})
        got = {text[a:b] for a,b,k in local_candidates(text) if k.startswith('PERSON')}
        self.assertTrue({'박하늘','이하'} <= got)
        raw = '고객명: 이하\n이하 고객에게 설명했다.'.encode()
        masked,receipt=make_mask(raw,'.txt','auto')
        self.assertNotIn('이하'.encode(),masked)
        self.assertEqual(restore_bytes(masked,receipt),raw)

    def test_branch_context_does_not_weaken_address_fields(self):
        for text in ('가상구 모의동 지점에서 상담','예시시 가상구 모의동 영업점'):
            self.assertFalse(any(k=='ADDRESS_CANDIDATE' for a,b,k in local_candidates(text)),text)
        raw = '주소: 가상구 모의동 지점 맞은편\n가상구 예시동 123번지 지점 근처'.encode()
        masked,receipt=make_mask(raw,'.txt','auto')
        for value in ('가상구 모의동','예시동 123번지'):
            self.assertNotIn(value.encode(),masked)
        self.assertEqual(restore_bytes(masked,receipt),raw)

    def test_keep_only_verified_note_metadata_and_opt_in_for_prose(self):
        raw = ('상담일시: 2026-02-10 14:30\n상품: 정기예금\n금리: 연 3.25%\n'
               '임의키: 합성 보류값\n상품: 비표준 전용 제안\n'
               '상담메모: 가벼운 안내 후 010-2222-3333 연락.\n'
               '고객번호: MOCK-9005\n상담메모: 재문의 MOCK-9005').encode()
        default,_=make_mask(raw,'.txt','auto')
        selective,receipt=make_mask(raw,'.txt','auto',review_note_spans=True)
        for retained in ('2026-02-10 14:30','정기예금','연 3.25%'):
            self.assertIn(retained.encode(),default)
        self.assertNotIn('가벼운 안내'.encode(),default)
        self.assertIn('가벼운 안내'.encode(),selective)
        for denied in ('합성 보류값','비표준 전용 제안','010-2222-3333','MOCK-9005'):
            self.assertNotIn(denied.encode(),selective)
        self.assertEqual(restore_bytes(selective,receipt),raw)

    def test_excel_selective_notes_keep_public_prose_and_known_value_stays_masked(self):
        from openpyxl import Workbook, load_workbook
        book=Workbook()
        book.active.append(['고객번호','상담메모'])
        book.active.append(['MOCK-9123','다음 안내 MOCK-9123 / 010-2222-3333'])
        buf=io.BytesIO()
        book.save(buf)
        raw=buf.getvalue()
        for selective in (False,True):
            masked,receipt=make_xlsx_mask(raw,'columns',review_note_spans=selective)
            with io.BytesIO(masked) as f:
                out=load_workbook(f)
                note=out.active['B2'].value
                out.close()
            self.assertEqual('다음 안내' in note,selective)
            self.assertNotIn('MOCK-9123',note)
            self.assertNotIn('010-2222-3333',note)
            self.assertEqual(restore_bytes(masked,receipt),raw)

    def test_local_path_exception_is_narrow(self):
        check_plain_result('저장 위치 report.v2/final 폴더')
        for text in ('https://example.invalid/path','example.invalid/path',
                     'report.v2/final?q=1','report.v2/final#x',
                     'report.v2/ZPRIV2_abc_END','[열기](report.v2/final)',
                     'report.v2%2Ffinal','ｒeport.v2/final'):
            with self.subTest(text=text), self.assertRaises(UnsafeResultText):
                check_plain_result(text)
