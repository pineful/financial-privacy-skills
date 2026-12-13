"""Regression: never release the other half of a locally labelled ID."""
import io
from itertools import product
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

    def test_component_notation_dimensions_and_foreign_fields(self):
        front, back = '991357', '7000049'
        for heading, fields, layout in product(
            ('주민 등록 번호', '실명 번호', '외국인등록번호'),
            (('앞부분','뒤 부분'), ('첫 여섯 자리','마지막 7 자리'),
             ('앞자리','뒷자리')),
            ('{h}: {a}({f}) (본인 확인), {b}（{z}）',
             '| {h} | {b} | {z} | {a} | {f} |',
             '{h} = {a} {f}\r\n- {b}({z})',
             '{h}：{a}：{f}\u3000{b}\u202f{z}'),
        ):
            sample = layout.format(h=heading,a=fields[0],b=fields[1],f=front,z=back)
            with self.subTest(sample=sample):
                self.assertEqual(self.terms(sample), {front,back})
                raw=sample.encode()
                masked,mapping=make_mask(raw,'.txt','auto',prompt=True)
                self.assertNotIn(front.encode(),masked)
                self.assertNotIn(back.encode(),masked)
                self.assertEqual(restore_bytes(masked,mapping),raw)
        for other in ('카드','계좌','사번','문서번호','전화','가입번호','쿠폰번호','접수번호'):
            with self.subTest(other=other):
                self.assertEqual(self.terms(f'| 실명번호 | 앞부분 | {front} | {other} | 뒷부분 | {back} |'), {front})
                self.assertEqual(self.terms(f'실명번호 앞부분({front}) ({other}) 뒷부분({back})'), {front})
        self.assertEqual(self.terms(f'주민번호: 끝 일곱 자리（{back}）'), {back})
        self.assertEqual(self.terms(f'주민번호: 끝 여섯 자리 {back}'), set())
        self.assertEqual(self.terms(f'주민번호: 끝 일곱 자리({back}'), set())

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

    def test_generated_split_fields_preserve_other_text_and_restore(self):
        # Deliberately impossible dates and artificial suffixes; a labelled
        # component counts as sensitive without confirming the owner's number.
        headers = ('외국인등록번호=', '주민: ', '주민 등록 번호\r\n1. ')
        fields = (('앞 번호는 ', '뒤 번호는 '), ('앞여섯자리=', '뒷일곱자리='),
                  ('앞자리가: ', '뒤 7자리: '))
        separators = (' ｜ ', ' (검증 완료) — 이어서 ', '\r\n2. ', ']; [')
        for i, (header, (front_label, back_label), separator, reverse) in enumerate(
                product(headers, fields, separators, (False, True))):
            front, back = f'9913{i:02}', f'7{i:06}'
            parts = [(front_label, front), (back_label, back)]
            if reverse:
                parts.reverse()
            if separator == ']; [':
                prefix, tail = '[', ']'
            else:
                prefix, tail = '', ''
            phrase = header + prefix + separator.join(k+v for k,v in parts) + tail
            with self.subTest(phrase=phrase):
                self.assertEqual(self.terms(phrase), {front, back})
                masked, mapping = make_mask(phrase.encode(), '.txt', 'auto', review_note_spans=True)
                self.assertNotIn(front.encode(), masked)
                self.assertNotIn(back.encode(), masked)
                self.assertEqual(restore_bytes(masked, mapping), phrase.encode())

    def test_generated_isolated_components_and_scope_counterexamples(self):
        front, back = '991350', '7000042'
        self.assertEqual(self.terms('주민등록번호: 앞여섯자리=' + front), {front})
        self.assertEqual(self.terms('외국인번호: 뒤일곱자리=' + back), {back})
        self.assertEqual(self.terms('주민번호 뒷자리 9000042'), {'9000042'})
        for boundary in (' (다른 계좌) | ', ' / 보험 ', '\r\n\r\n* ',
                         ' | 송장 번호: ', ' 맞춰 입력한 뒤 ', ' 7000000 / '):
            phrase = '주민번호 앞자리 '+front+boundary+'뒷자리 '+back
            with self.subTest(phrase=phrase):
                self.assertEqual(self.terms(phrase), {front})
        for bad in (
            '주민센터 앞번호 '+front+' / 뒤번호 '+back,
            '주민 카드번호 앞자리 '+front+' / 뒷자리 '+back,
            '신규 접수: 7000042 / '+front,
            '주민번호 앞 일곱자리 '+front,
            '주민번호 뒤 여섯자리 '+back,
            '주민: 뒤 일곱자리 9000042',
            '주민번호 앞번호 '+front+'-4444',
            '주민번호 뒤번호 '+back+'●',
        ):
            with self.subTest(phrase=bad):
                self.assertEqual(self.terms(bad), set())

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
