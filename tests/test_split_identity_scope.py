"""Regression: never release the other half of a locally labelled ID."""
import io
from itertools import product
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from ko_text_review import local_candidates
from reversible_file import make_mask, make_xlsx_mask, restore_bytes
from identity_residual_review import (UnresolvedIdentity, candidate_fragments,
                                      identity_findings, require_covered)


class SplitIdentityScope(unittest.TestCase):
    def terms(self, s):
        return {s[a:b] for a,b,kind in local_candidates(s)
                if kind == 'KOREAN_ID_CANDIDATE'}

    def test_unlabelled_shape_is_checked_without_a_resident_field_label(self):
        for left,right,separator in (
            ('02,0228','8,391,457',' / '),
            ('⓪③⓪⑨①④','⑦②③④⑤⑥⑦','\n수납카드 끝부분 '),
            ('(04)0630','6~340527',', 기재값 '),
            ('03~0131','5~345176',' / '),
        ):
            record = f'내부 대조자료: {left}{separator}{right}'
            with self.subTest(separator=separator):
                with self.assertRaises(UnresolvedIdentity):
                    require_covered(record)
                protected={i for lo,hi in candidate_fragments(record) for i in range(lo,hi)}
                for value in (left,right):
                    start=record.index(value)
                    self.assertTrue(all(start+i in protected for i,c in enumerate(value)
                                        if c.isnumeric()))
        for record in (
            '대조 일정 020228\n## 독립 거래\n자료 8391457',
            '거래량 020228건\n청구액 8391457원',
            '가맹점번호 앞부분 020228 뒷부분 8391457',
        ):
            with self.subTest(record=record):
                require_covered(record)

    def test_distant_unlabelled_shape_is_not_eligible_for_raw_send(self):
        # Without labels a distant date and 7-digit value may still be one
        # ID. Protect it without treating uncertainty as send permission.
        record = '정해진 값 020228\n' + '\n'*4 + '새 구역 8391457'
        with self.assertRaises(UnresolvedIdentity):
            require_covered(record)
        self.assertTrue(identity_findings(record).shaped)
        self.assertFalse(identity_findings(record).reviewable)

    def test_unfamiliar_phrasing_is_safe_or_held_never_a_partial_copy(self):
        # Unfamiliar pseudo-field titles are deliberately unrelated to
        # Korean position words. Only record ownership and number width count.
        for i,(record,(left,right),(opening,closing),sep) in enumerate(product(
            ('주민 번호','주민등록','RRN','외국인등록번호','실명번호'),
            (('코드 묶음 가','나머지 묶음 나'),('가람처리번호','실험구획')),
            (('[',']'),('「','」'),('"','"'),('','')),
            (' / ', ' (임시 분류)\r\n- ', ' ｜ '),
        )):
            front,back=f'9913{i%90:02}',f'7{i:06}'
            s=f'{record}: {left} {opening}{front}{closing}{sep}{right} {opening}{back}{closing}'
            with self.subTest(record=record,style=i):
                self.assertEqual([s[a:b] for a,b in candidate_fragments(s)], [front,back])
                try:
                    masked, mapping = make_mask(s.encode(),'.txt','auto',prompt=True)
                except UnresolvedIdentity:
                    continue
                self.assertNotIn(front.encode(),masked)
                self.assertNotIn(back.encode(),masked)
                self.assertEqual(restore_bytes(masked,mapping),s.encode())

    def test_separate_owner_does_not_trigger_identity_hold(self):
        front, back = '991357', '7000049'
        for owner,templ in product(
            ('카드','계좌','가입이 아닌 회원번호','사번','법인등록번호',
             '가맹점번호','송장','거래번호','쿠폰번호'),
            ('; {owner} 뒷자리 ', ' ｜ {owner} ｜ ', '\r\n{owner}: '),
        ):
            phrase=f'주민번호 앞 {front}'+templ.format(owner=owner)+back
            with self.subTest(owner=owner,templ=templ):
                self.assertEqual([phrase[a:b] for a,b in candidate_fragments(phrase)],[front])
        for phrase in (f'주민등록증 신청 업무: {front}',f'앞자리 {front} 뒤 {back}',
                       f'주민번호 확인\n\n접수 자료 {front}'):
            self.assertEqual(list(candidate_fragments(phrase)),[])
        s=f'주민번호 비정형 {front} / {back}'
        a,b=list(candidate_fragments(s))[0]
        with self.assertRaises(UnresolvedIdentity):
            require_covered(s,[(a,b-1,False)])

    def test_equivalent_digit_shapes_and_structural_continuations(self):
        for label,(front,back),template in product(
            ('주민No','신분 번호','개인 식별 번호','외국인 등록 No.', 'Resident ID','주번'),
            (('991 357','7000 049'),('구구일삼오칠','칠공공공공사구'),
             ('99\u20601357','700\u200b0049'),('９９１３５７','７００００４９')),
            ('{label}: [{front}] / {back}', '{label} {front}\n\n고객 뒤쪽 {back}',
             '{label}\r\n확인 메모\r\n{front}\r\n뒷자리 {back}'),
        ):
            text=template.format(label=label,front=front,back=back)
            spans=list(candidate_fragments(text))
            with self.subTest(label=label,layout=template):
                for raw in (front,back):
                    at=text.index(raw)
                    secret={i for i in range(at,at+len(raw))
                            if text[i].isdecimal() or text[i] in '공일이삼사오육칠팔구영'}
                    self.assertTrue(secret <= {i for a,b in spans for i in range(a,b)})
                with self.assertRaises(UnresolvedIdentity):
                    require_covered(text)
        self.assertTrue(list(candidate_fragments('주번 991 357 7000 049 11')))
        self.assertEqual(len(list(candidate_fragments('생년 991357 성별코드 7000049'))),2)

    def test_typed_values_require_local_evidence_and_do_not_end_record(self):
        for benign in (
            '상담 시각 235959','계약일 261224', '기관코드 999112',
            '금액 768000원', '잔액 123456원','이체 한도 9100000원',
            '집계 건수 960000','조회번호 7000049',
        ):
            text='신분증 번호 확인 뒤 '+benign
            with self.subTest(benign=benign):
                self.assertEqual(list(candidate_fragments(text)),[])
        for uncertain in ('대출금 7000049','상담 시각 296161','계약일 261399',
                          '앞자리 991357, 예금 1200000원, 뒤 7000049'):
            with self.subTest(uncertain=uncertain):
                self.assertTrue(list(candidate_fragments('주민번호 '+uncertain)))

    def test_numeric_and_layout_transformations_do_not_remove_protection(self):
        for label,sep,layout in product(
            ('SSN','외국인 등록 ID','주민 등록상 번호','신원 확인 No.','주민#'),
            ('.','_', '－', '・','·','\u200b'),
            ('{record} 앞 {front}, 뒤 {back}',
             '{record}\n앞 {front}\n비고: 접수 확인\n\n\n내용 확인\n- 뒤 {back}'),
        ):
            front=sep.join(('240','229'))
            back=sep.join(('7000','049'))
            record=layout.format(record=label,front=front,back=back)
            spans=[record[a:b] for a,b in candidate_fragments(record)]
            actual=''.join(c for p in spans for c in p if c.isdecimal())
            with self.subTest(label=label,sep=sep,layout=layout):
                self.assertEqual(actual,'2402297000049')
        mixed='주민 ID 앞 이4공2이9 뒤 7공0공0사9'
        self.assertEqual([mixed[a:b] for a,b in candidate_fragments(mixed)],
                         ['이4공2이9','7공0공0사9'])

    def test_pair_evidence_precedes_weak_exceptions_not_explicit_other_owner(self):
        for actual in (
            '신원번호 방문일 240229, 상품코드 7000049',
            '주민번호 조회번호 7000049, 계약일 240229',
            '주민번호 앞 240229, 전화 뒷자리 7000049',
            '생일 240229, 뒷번호 7000049',
        ):
            with self.subTest(actual=actual):
                self.assertEqual({actual[a:b] for a,b in candidate_fragments(actual)},
                                 {'240229','7000049'})
        for benign in (
            '주민번호 확인 (2027－05－30 재방문)',
            '주민번호 확인 후 한도 4400000원',
            '주민번호 확인 뒤, 적금 월 460000원',
            '주민번호 확인 다음\n2. 상품 변경 440000원',
            '주민번호 확인 후 사번 앞단 240229 뒷단 7000049',
            '실명확인번호 확인 후 가맹점번호 앞자리 240229 뒷자리 7000049',
        ):
            with self.subTest(benign=benign):
                self.assertEqual(list(candidate_fragments(benign)),[])

    def test_record_scanning_preserves_original_coordinates_across_width_variants(self):
        labels = ('Resident No', 'RRN', '외국인 등록 ID', '주민＃')
        for label,(front,back),form in product(
            labels, (('280229','7000102'),('２８０．２２９','７０００－１０２')),
            ('{label} {front} / {back}', '({label}): 前 {front}\n        뒤 {back}'),
        ):
            wide = ''.join(chr(ord(c)+0xFEE0) if '!' <= c <= '~' else c for c in label)
            record = form.format(label=wide,front=front,back=back)
            spans = list(candidate_fragments(record))
            with self.subTest(label=label,layout=form):
                for fragment in (front,back):
                    lo=record.index(fragment)
                    digits={i for i in range(lo,lo+len(fragment)) if record[i].isdecimal()}
                    self.assertTrue(digits <= {i for a,b in spans for i in range(a,b)})
                with self.assertRaises(UnresolvedIdentity):
                    require_covered(record)

    def test_whole_value_evidence_beats_weak_labels_without_binding_other_fields(self):
        # A six-digit string can be both a clock reading and a birth-date span.
        # Weak labels do not beat a plausible pair; actual units and explicitly
        # owned continuations remain separate values.
        front,back='111212','7000102'
        for left, right, sep in product(
            ('시각','기관코드','대상건수'), ('조회번호','사원번호'), (', ', ' ｜ '),
        ):
            record = f'신원확인번호 {left} {front}{sep}{right} {back}'
            with self.subTest(left=left,right=right,join=sep):
                self.assertEqual([record[a:b] for a,b in candidate_fragments(record)], [front,back])
        for unit, boundary, mark in product(
            ('건','원','KRW'), (' ',''), ('','은','까지','입니다'),
        ):
            record = f'신원확인번호 검토 예정, 모의 계약 {back}{boundary}{unit}{mark}'
            with self.subTest(unit=unit,space=boundary,mark=mark):
                self.assertEqual(list(candidate_fragments(record)), [])
        for field, nl, prefix in product(('법인등록번호','거래번호','문서번호'),
                                        ('\n','\r\n'), ('','  - ')):
            record=f'주민등록번호 미기재, {field} 앞부분 {front}{nl}{prefix}뒷부분 {back}'
            with self.subTest(field=field,line=nl,prefix=prefix):
                self.assertEqual(list(candidate_fragments(record)), [])
        for boundary in ('\n\n', '\n비고 재확인\n'):
            record=f'주민등록번호 확인, 거래번호 앞부분 {front}{boundary}뒷부분 {back}'
            self.assertEqual([record[a:b] for a,b in candidate_fragments(record)], [back])
        for value in ('２０２８／０２／２９','2028-02-29','2028．02．29'):
            self.assertEqual(list(candidate_fragments(f'주민번호 확인은 {value} 예정')), [])

    def test_cli_holds_uncovered_id_without_files_or_secret_diagnostics(self):
        from openpyxl import Workbook
        CLI=Path(__file__).resolve().parents[1]/'scripts'/'privacy.py'
        with tempfile.TemporaryDirectory() as path:
            root=Path(path).resolve()
            value='RRN 샘플 [991357], 끝쪽 「7000049」'
            for cmd,suffix in (('mask','.txt'),('mask-prompt','.txt'),('mask','.xlsx')):
                with self.subTest(cmd=cmd,suffix=suffix):
                    p=root/('SOURCE_CANARY'+suffix)
                    if suffix=='.xlsx':
                        wb=Workbook()
                        wb.active.append(['상담메모'])
                        wb.active.append([value])
                        wb.save(p)
                        wb.close()
                    else:
                        p.write_text('자료 안내\n'+value,encoding='utf-8')
                    out=root/('absent-'+cmd+suffix)
                    options=('--review-note-spans',) if suffix=='.xlsx' else ()
                    r=subprocess.run([sys.executable,str(CLI),cmd,str(p),'--output-dir',str(out),*options],
                                     capture_output=True,timeout=30)
                    self.assertEqual(r.returncode,2)
                    self.assertIn(b'E22:',r.stderr)
                    self.assertIn(b'line',r.stderr)
                    for secret in ('991357','7000049','SOURCE_CANARY',str(root)):
                        self.assertNotIn(secret.encode(),r.stderr+r.stdout)
                    self.assertFalse(r.stdout or out.exists())
                    self.assertFalse(list(root.rglob('*.age')))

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
