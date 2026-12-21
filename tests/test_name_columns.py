import io
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from name_column import name_columns
from ko_text_review import count_uncertain_customer_names
from reversible_file import make_mask, make_xlsx_mask, restore_bytes

TOKEN = re.compile(rb"ZPRIV2_[0-9a-f]{32}_[0-9a-f]{32}_END")


def visible(raw, prompt=True):
    copy, mapping = make_mask(raw, '.txt', None, prompt=prompt)
    return TOKEN.sub(b' ', copy), copy, mapping


class PastedNameColumnTest(unittest.TestCase):
    """An Excel range pasted as text keeps the header but not the cell structure."""

    def test_names_under_a_name_header_are_masked_in_every_delimiter(self):
        cases = (
            '성명\t연락처\t접수일\n김민수\t010-1234-5678\t2025-11-27\n이서연\t010-2222-3333\t2025-11-28',
            '고객명,상품,접수일\n김민수,정기예금,2025-11-27\n이서연,적금,2025-11-28',
            '| 이름 | 상품 | 접수일 |\n| --- | --- | --- |\n| 김민수 | 정기예금 | 2025-11-27 |\n| 이서연 | 적금 | 2025-11-28 |',
            '번호,본인 성명,가족 성명,접수일\n1,김민수,이서연,2025-11-27',
            '예금주,은행,금액\n김민수,가상은행,1000000\n이서연,가상은행,2000000',
            'Name,Product,Date\nKim Minsu,Deposit,2025-11-27\nLee Seoyeon,Loan,2025-11-28',
            '氏名\t商品\t受付日\n김민수\t定期預金\t2025-11-27\n이서연\t定期預金\t2025-11-28',
        )
        for text in cases:
            for eol in ('\n', '\r\n'):
                for prompt in (True, False):
                    with self.subTest(text=text, eol=repr(eol), prompt=prompt):
                        raw = text.replace('\n', eol).encode()
                        shown, copy, mapping = visible(raw, prompt)
                        for name in ('김민수', '이서연', 'Kim Minsu', 'Lee Seoyeon'):
                            self.assertNotIn(name.encode(), shown)
                        self.assertEqual(restore_bytes(copy, mapping), raw)

    def test_business_values_beside_a_name_stay(self):
        raw = ('성명,상품,지점,접수일,메모\n'
               '김민수,정기예금,강남,2025-11-27,"서울, 상담"\n'
               '이서연,적금,여의도,2025-11-28,전화 완료').encode()
        shown, copy, mapping = visible(raw)
        for value in ('정기예금', '적금', '강남', '여의도', '2025-11-27', '2025-11-28',
                      '서울, 상담', '전화 완료', '성명,상품,지점,접수일,메모'):
            self.assertIn(value.encode(), shown)
        self.assertNotIn('김민수'.encode(), shown)
        self.assertEqual(restore_bytes(copy, mapping), raw)

    def test_page_breaks_short_rows_and_repeated_headers_keep_the_column(self):
        cases = (
            '성명,연락처\n김민수,010-1234-5678\n-- 2쪽 --\n이서연,010-2222-3333',
            '성명,연락처\n김민수,010-1234-5678\n\n\n이서연,010-2222-3333',
            '번호,성명,연락처\n1,김민수,010-1234-5678\n이서연,010-2222-3333',
            '성명,메모,연락처\n김민수,"서울, 상담",010-1234-5678\n이서연,"강남, 재방문",010-2222-3333',
            '성명,연락처\n김민수,010-1234-5678\n성명,연락처\n이서연,010-2222-3333',
        )
        for text in cases:
            with self.subTest(text=text):
                shown, copy, mapping = visible(text.encode())
                self.assertNotIn('이서연'.encode(), shown)
                self.assertNotIn('김민수'.encode(), shown)

    def test_headers_that_only_end_in_myeong_are_not_name_columns(self):
        for text in ('상품명,금리,가입일\n정기예금,3.1,2025-11-27',
                     '지점명,담당업무,처리일\n강남지점,여신,2025-11-27',
                     '업무명,상태\n정산,완료'):
            with self.subTest(text=text):
                self.assertEqual(name_columns(text), [])

    def test_placeholders_tokens_and_numbers_are_not_name_cells(self):
        token = 'ZPRIV2_' + 'a' * 32 + '_' + 'b' * 32 + '_END'
        text = f'성명,연락처\n미상,1\n-,2\n{token},3\n12345,4\n김민수,5'
        spans = name_columns(text)
        self.assertEqual([text[a:b] for a, b in spans], ['김민수'])

    def test_a_business_table_header_ends_the_name_table(self):
        text = '성명,연락처\n김민수,010-1234-5678\n\n업무,담당,처리일\n정산,오,2025-11-30'
        self.assertEqual([text[a:b] for a, b in name_columns(text)], ['김민수'])

    def test_broken_quotes_mask_every_lettered_cell(self):
        text = '메모,성명,연락처\n일반,김민수,010-1234-5678\n서울" 상담, 추가,이서연'
        cells = [text[a:b] for a, b in name_columns(text)]
        self.assertIn('이서연', cells)

    def test_trailing_delimiters_and_quoted_line_breaks_cost_nothing(self):
        text = '성명,상품\n김민수,적금,\n이서연,정기예금,'
        self.assertEqual([text[a:b] for a, b in name_columns(text)], ['김민수', '이서연'])
        text = '성명,메모,연락처\n김민수,"서울\n상담 완료",010-1234-5678\n이서연,일반,010-2222-3333'
        self.assertEqual([text[a:b] for a, b in name_columns(text)], ['김민수', '이서연'])
        # The name can follow a memo whose quoted text spans lines.
        text = '메모,성명,연락처\n"서울\n강남",김민수,010\n"부산",이서연,011'
        self.assertEqual([text[a:b] for a, b in name_columns(text)], ['김민수', '이서연'])

    def test_a_quote_that_never_closes_masks_the_rest(self):
        text = '메모,성명\n"끝나지 않는 메모, 김민수\n이서연'
        cells = [text[a:b] for a, b in name_columns(text)]
        self.assertIn('김민수', cells)
        self.assertIn('이서연', cells)

    def test_request_words_before_customer_do_not_stop_the_prompt(self):
        for word in ('아래', '위의', '모든', '이번', '다음', '대상', '일부'):
            with self.subTest(word=word):
                raw = (f'{word} 고객 명단을 접수일순으로 정리해줘.\n'
                       '성명\t연락처\n김민수\t010-1234-5678').encode()
                self.assertEqual(count_uncertain_customer_names(raw.decode()), 0)
                shown, copy, mapping = visible(raw)
                self.assertIn(f'{word} 고객 명단'.encode(), shown)
                self.assertNotIn('김민수'.encode(), shown)


if __name__ == '__main__':
    unittest.main()


class PastedTableAmbiguityTest(unittest.TestCase):
    def test_equal_width_is_not_evidence_after_an_unquoted_memo(self):
        # Extra comma(s) in the memo and omitted trailing fields cancel out.
        for text, names in (
            ('메모,성명,연락처\n서울, 상담,이서연', ('이서연',)),
            ('번호,비고,성명,상품,연락처\n3,서울,대면,다시방문,박서진', ('박서진',)),
            ('memo,Name,product,phone\nSeoul, call, urgent, Zoë Šarić', ('Zoë Šarić',)),
            ('메모,성명,연락처\n서울, 이름,이서연', ('이서연',)),
            ('비고,성명,연락처\n서울, 상담,Ελένη Νικολάου', ('Ελένη Νικολάου',)),
        ):
            for eol in ('\n', '\r\n', '\r'):
                for prompt in (True, False):
                    with self.subTest(text=text, eol=eol, prompt=prompt):
                        raw = text.replace('\n', eol).encode()
                        shown, copy, mapping = visible(raw, prompt=prompt)
                        for name in names:
                            self.assertNotIn(name.encode(), shown)
                        self.assertEqual(restore_bytes(copy, mapping), raw)

    def test_quoted_memo_preserves_other_business_columns(self):
        text = ('메모,성명,상품,접수일,연락처\n'
                '"서울, ""상담""\n다시 방문",박서진,정기예금,2026-12-21,010-1234-5678')
        shown, copy, mapping = visible(text.encode())
        self.assertIn('"서울, ""상담""\n다시 방문"'.encode(), shown)
        self.assertIn('정기예금,2026-12-21'.encode(), shown)
        self.assertNotIn('박서진'.encode(), shown)
        self.assertEqual(restore_bytes(copy, mapping), text.encode())

    def test_blank_line_note_and_page_continuation_are_distinguished(self):
        raw = ('성명,연락처\r\n김민수,010-1234-5678\r\n\r\n'
               '참고로, 다음 접수는 금요일에 진행합니다.\r\n\r\n'
               '-- 2쪽 --\r\n이서연,010-2222-3333\r\n\r\n'
               '최가온,010-3333-4444').encode()
        shown, copy, mapping = visible(raw)
        self.assertIn('참고로, 다음 접수는 금요일에 진행합니다.'.encode(), shown)
        for word in ('김민수', '이서연', '최가온', '010-2222-3333'):
            self.assertNotIn(word.encode(), shown)
        self.assertEqual(restore_bytes(copy, mapping), raw)

    def test_note_prefix_alone_does_not_make_a_row_safe(self):
        raw = ('메모,성명,연락처\n서울, 상담,김민수\n\n'
               '참고로, 이서연,010-1234-5678').encode()
        shown, copy, mapping = visible(raw)
        self.assertNotIn('이서연'.encode(), shown)
        self.assertEqual(restore_bytes(copy, mapping), raw)

    def test_broken_quote_keeps_only_unambiguous_labelled_amount_by_default(self):
        for tail in ('"금액 150000원, 이서연', '앞"메모,금액 150000원,이서연'):
            raw = ('메모,성명,연락처\n' + tail).encode()
            with self.subTest(tail=tail):
                shown, copy, mapping = visible(raw)
                self.assertIn('150000원'.encode(), shown)
                self.assertNotIn('이서연'.encode(), shown)
                self.assertEqual(restore_bytes(copy, mapping), raw)
                masked, mapping = make_mask(raw, '.txt', None, prompt=True, mask_amounts=True)
                self.assertNotIn(b'150000', masked)
                self.assertNotIn('이서연'.encode(), masked)
                self.assertEqual(restore_bytes(masked, mapping), raw)
        raw = '메모,성명\n"금액 150000원 이서연'.encode()
        shown, _, _ = visible(raw)
        self.assertNotIn('이서연'.encode(), shown)
        self.assertNotIn(b'150000', shown)

    def test_request_grammar_does_not_exempt_a_customer_honorific(self):
        self.assertEqual(count_uncertain_customer_names('아래 고객 명단을 정리해줘.'), 0)
        self.assertEqual(count_uncertain_customer_names('다음 고객님이 방문했습니다.'), 1)



class PastedAndWorkbookPolicyTest(unittest.TestCase):
    def test_same_synthetic_fields_in_xlsx_and_pasted_txt(self):
        from openpyxl import Workbook, load_workbook

        headers = ('성명', '생년월일', '접수일', '금액')
        name, birth, receipt_date, amount = '합성가온', '1991-07-24', '2026-12-18', 156000
        sheet = Workbook()
        sheet.active.append(headers)
        sheet.active.append((name, birth, receipt_date, amount))
        buf = io.BytesIO()
        sheet.save(buf)
        original_workbook = buf.getvalue()
        bare_text = ('\t'.join(headers) + '\r\n'
                     + '\t'.join(map(str, (name, birth, receipt_date, amount)))).encode()
        explicit_amount_text = bare_text + '원'.encode()

        for option in (False, True):
            with self.subTest(mask_amounts=option):
                masked, mapping = make_xlsx_mask(original_workbook, 'columns', mask_amounts=option)
                _, row = list(load_workbook(io.BytesIO(masked), read_only=True).active.values)
                self.assertNotEqual(row[0], name)
                self.assertNotEqual(row[1], birth)
                self.assertEqual(row[2], receipt_date)
                self.assertEqual(row[3] == amount, not option)
                self.assertEqual(restore_bytes(masked, mapping), original_workbook)
                for raw in (bare_text, explicit_amount_text):
                    masked, mapping = make_mask(raw, '.txt', None, prompt=True, mask_amounts=option)
                    for term in (name, birth, receipt_date):
                        self.assertNotIn(term.encode(), masked)
                    self.assertEqual(str(amount).encode() in masked,
                                     not option or raw == bare_text)
                    self.assertEqual(restore_bytes(masked, mapping), raw)
