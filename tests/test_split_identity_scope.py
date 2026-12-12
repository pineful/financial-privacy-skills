"""Regression: never release the other half of a locally labelled ID."""
import io
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from ko_text_review import local_candidates
from reversible_file import make_mask, make_xlsx_mask, restore_bytes


class SplitIdentityScope(unittest.TestCase):
    def terms(self, s):
        return {s[a:b] for a,b,kind in local_candidates(s)
                if kind == 'KOREAN_ID_CANDIDATE'}

    def test_explicit_scope_binds_each_semantic_part_with_complete_width(self):
        for label in ('주민번호','주민 등록 번호','외국인 번호'):
            for sep in (', ', ' / ', ' 및 ', ' '):
                for fmt in ('앞 6자리: 880633{sep}뒷자리 5******',
                            '뒤 7자리 5******{sep}앞자리 880633'):
                    phrase = label+' '+fmt.format(sep=sep)
                    with self.subTest(phrase=phrase):
                        self.assertEqual(self.terms(phrase), {'880633','5******'})
        self.assertEqual(self.terms('주민번호 앞 6자리 330245'), {'330245'})
        self.assertEqual(self.terms('주민번호 앞자리 880633, 뒷자리 1456789'), {'880633','1456789'})

    def test_scope_ends_at_record_boundaries_or_other_labels(self):
        cases = [
            ('주민번호 앞자리 880633\n\n뒷자리 5******', {'880633'}),
            ('주민번호 앞자리 880633. 상담 종료. 뒷자리 5******', {'880633'}),
            ('주민번호 앞자리 880633\n카드 뒷자리 5******', {'880633'}),
            ('주민번호 앞자리 880633, 계좌 뒷자리 5******', {'880633'}),
            ('주민번호 앞자리 880633, 앞자리 880634', {'880633'}),
            ('주민번호 앞자리 8806331, 뒷자리 5******', set()),
            ('주민번호 앞자리 880633, 뒤 7자리 5*****', {'880633'}),
            ('접수번호 앞자리 880633, 뒷자리 5******', set()),
            ('앞자리 880633, 뒷자리 5******', set()),
        ]
        for phrase, expected in cases:
            with self.subTest(phrase=phrase):
                self.assertEqual(self.terms(phrase),expected)

    def test_variants_bind_the_same_fields_and_keep_grammar(self):
        for text in (
            '주민번호는 앞자리 000101이고 뒷자리 3******입니다',
            '주민번호 앞자리가 000101, 뒷자리는 3******',
            '주민번호 앞 000101 뒤 3******',
            '주민번호(앞자리 000101, 뒷자리 3******)',
            '주민번호 앞자리 000101\n뒷자리 3******',
            '외국인 번호 앞자리 000101. 뒤 3******',
            '외국인 등록 번호: 앞 6자리=000101; 뒤 7자리:3******',
            '주민번호 앞자리 000101입니다.\r\n  - 뒷자리 3******',
            '주민번호: 뒤 3****** / 앞자리는 000101',
            '주민번호: \n앞 000101. 뒷자리 3******',
            '주민번호는 (앞 자리 : 000101, 뒤 3******)',
            '주민 등록 번호 앞자리 000101이며 그리고 뒷자리가 3******입니다',
        ):
            with self.subTest(text=text):
                self.assertEqual(self.terms(text), {'000101','3******'})
                raw = text.encode()
                masked, mapping = make_mask(raw,'.txt','auto',review_note_spans=True)
                self.assertNotIn(b'000101',masked)
                self.assertNotIn(b'3******',masked)
                self.assertEqual(restore_bytes(masked,mapping),raw)

    def test_selective_note_txt_and_xlsx_keep_prose_and_restore(self):
        from openpyxl import Workbook, load_workbook
        note = '검토 예시. 주민등록번호 앞 6자리 880633\n뒷자리는 5******로 기록'
        raw = ('상담메모: '+note+'\n').encode()
        masked,mapping = make_mask(raw,'.txt','auto',review_note_spans=True)
        for value in ('880633','5******'):
            self.assertNotIn(value.encode(),masked)
        self.assertIn('뒷자리'.encode(),masked)
        self.assertIn('로 기록'.encode(),masked)
        self.assertEqual(restore_bytes(masked,mapping),raw)

        book=Workbook()
        book.active.append(['상담메모'])
        book.active.append([note])
        tmp=io.BytesIO()
        book.save(tmp)
        book.close()
        raw=tmp.getvalue()
        masked,mapping=make_xlsx_mask(raw,'columns',review_note_spans=True)
        book=load_workbook(io.BytesIO(masked))
        try:
            val=book.active['A2'].value
            self.assertIn('로 기록',val)
            self.assertNotIn('880633',val)
            self.assertNotIn('5******',val)
        finally:
            book.close()
        self.assertEqual(restore_bytes(masked,mapping),raw)
