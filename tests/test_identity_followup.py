"""Holdout-shaped synthetic cases; no real identities or model calls."""
import json
import hashlib
from io import BytesIO
from pathlib import Path
import re
import random
import subprocess
import time
from statistics import median
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from birth_column import birth_scan
from ai_handoff import Handoff, MAX_BYTES, dispatch, review_identity_spans
from identity_pair_review import IdentityPairReview
import identity_residual_review as residual
from identity_residual_review import UnresolvedIdentity
from reversible_file import make_mask, make_xlsx_mask, restore_bytes, restore_workbook
from openpyxl import Workbook, load_workbook
from evaluation.ci.identity_layout_cases import (
    column_business_controls, hyphenated_and_roster_layouts, indexed_multi_line_layouts,
    leading_hyphen_and_column_layouts, long_business_controls,
    multi_record_and_wrapped_layouts, ordinary_layouts,
    protected_layouts, spaced_and_formatted_birth_columns, spaced_column_business_controls,
    structured_birth_business_controls, structured_birth_column_layouts,
    shared_birth_parser_business_controls, shared_birth_parser_layouts,
)

DEST = "selected-ai:synthetic-capture"
TOKEN_BYTES = re.compile(rb"ZPRIV2_[0-9a-f]{32}_[0-9a-f]{32}_END")
TOKEN_TEXT = re.compile(r"ZPRIV2_[0-9a-f]{32}_[0-9a-f]{32}_END")


class IdentityFollowupTest(unittest.TestCase):
    def test_pasted_birth_columns_hide_values_before_mock_delivery(self):
        cases = (
            (('메모,생년월일', '접수,670114', '재방문,780216'), ('670114', '780216')),
            (('"메모","생년월일"', '"서울, 상담","670114"', '"재방문, ""대기""","780216"'),
             ('670114', '780216')),
            (('메모\t생년월일', '접수\t670114', '재방문\t780216'), ('670114', '780216')),
            (('성명\t생년월일\t메모', '가\t670114\t접수', '나\t780216\t재방문',
              '다\t690408\t방문'), ('670114', '780216', '690408')),
            (('생년월일', '67\u200b0114', '78\u200b0216'), ('67\u200b0114', '78\u200b0216')),
            (('생년월일', '① 670114', '① 780216', '① 690408', '뒷자리',
              '① 2123048', '① 1452093', '① 2593074'),
             ('670114', '780216', '690408', '2123048', '1452093', '2593074')),
        )
        for rows, sensitive in cases:
            for eol in ('\n', '\r\n', '\r'):
                with self.subTest(rows=rows, eol=repr(eol)):
                    raw = eol.join(rows).encode()
                    masked, mapping = make_mask(raw, ".txt", None, prompt=True)
                    self.assertEqual(restore_bytes(masked, mapping), raw)
                    payload = json.dumps({"destination": DEST, "prompt": masked.decode(),
                                          "books": []}, ensure_ascii=False).encode()
                    digest = hashlib.sha256(payload).hexdigest()
                    captured = []
                    dispatch(Handoff(payload, digest), digest, DEST, captured.append,
                             full_input_byte_limit=MAX_BYTES)
                    self.assertEqual(captured, [payload])
                    received = TOKEN_TEXT.sub(" ", json.loads(captured[0])["prompt"])
                    for value in sensitive:
                        self.assertNotIn(value, received)

    def test_visible_digit_check_ignores_token_hex_but_not_raw_date(self):
        token = b"ZPRIV2_" + b"a" * 32 + b"_" + b"b" * 12 + b"670114" + b"b" * 14 + b"_END"
        self.assertIn(b"670114", token)
        self.assertNotIn(b"670114", TOKEN_BYTES.sub(b" ", token))
        self.assertIn(b"670114", TOKEN_BYTES.sub(b" ", token + b" 670114"))

    def test_birth_column_is_scanned_once_per_detector_pass(self):
        # Count full-input scans instead of relying on CI runner clock speed.
        for size in (1000, 2000):
            table = "| 메모 | 생년월일 | 연락처 |\n| --- | --- | --- |\n" + (
                "| 상담 | 670114 | 010-5555-0123 |\n" * size)
            roster = "업무 확인 연락처 010-5555-0123\n" * size
            for layout, shape in (("table", table), ("roster", roster)):
                for detector in (residual._labelled_fragments, residual._shape_pairs):
                    with self.subTest(detector=detector.__name__, layout=layout, rows=size):
                        with patch.object(residual, "birth_cells", wraps=residual.birth_cells) as scan:
                            list(detector(shape))
                            scan.assert_called_once_with(shape)

    def test_two_long_table_and_roster_paths_scale_without_rescans(self):
        def sample(layout, size):
            if layout == "table":
                header = "| 메모 | 생년월일 | 연락처 |\n| --- | --- | --- |\n"
                row = "| 상담 | 670114 | 010-5555-0123 |\n"
            else:
                header, row = "", "업무 확인 연락처 010-5555-0123\n"
            return (header + row * size).encode()

        def measured(layout, size):
            raw = sample(layout, size)
            start = time.process_time()
            masked, mapping = make_mask(raw, ".txt", None, prompt=True)
            seconds = time.process_time() - start
            # Token hex can contain any digit run by chance; check only text
            # outside tokens.
            visible = TOKEN_BYTES.sub(b" ", masked)
            self.assertNotIn(b"010-5555-0123", visible)
            if layout == "table":
                self.assertNotIn(b"670114", visible)
            self.assertEqual(restore_bytes(masked, mapping), raw)
            return seconds

        for layout in ("table", "roster"):
            with self.subTest(layout=layout):
                pairs = [(measured(layout, 1000), measured(layout, 2000))
                         for _ in range(3)]
                small, large = (median(t) for t in zip(*pairs))
                # Both forms should be near 2x. Allow headroom for runners,
                # while the scan-count test independently catches rescans.
                self.assertLessEqual(large, 3.5 * small,
                                     f"{layout}: 1000={small:.3f}s, 2000={large:.3f}s")

    def test_quoted_business_dates_do_not_create_a_birth_column(self):
        raw = ('"메모","접수일"\n"서울, 상담","251128"\n'
               '"재방문, ""대기""","251129"\n메일: test@example.invalid').encode()
        masked, mapping = make_mask(raw, ".txt", None, prompt=True)
        self.assertIn(b"251128", masked)
        self.assertIn(b"251129", masked)
        self.assertNotIn(b"test@example.invalid", masked)
        self.assertEqual(restore_bytes(masked, mapping), raw)

    def test_hand_typed_csv_rows_keep_the_birth_column(self):
        cases = (
            ('메모,생년월일', '"서울 상담,670114', '재방문,780216', '방문,690408'),
            ('메모,생년월일', '서울 "VIP" 상담,670114', '재방문,780216', '방문,690408'),
            ('메모,생년월일', '접수,670114', '', '재방문,780216', '방문,690408'),
            ('메모\t생년월일', '접수\t670114', '', '재방문\t780216', '방문\t690408'),
            # Every memo holds an unquoted comma or tab: the header position
            # holds text and the right edge holds the only date.
            ('메모,생년월일', '서울, 상담,670114', '강남, 재방문,780216', '서초, 방문,690408'),
            ('성명\t메모\t생년월일', '가\t서울\t상담\t670114', '나\t강남\t재방문\t780216',
             '다\t서초\t방문\t690408'),
        )
        for rows in cases:
            for eol in ('\n', '\r\n', '\r'):
                with self.subTest(rows=rows, eol=repr(eol)):
                    raw = eol.join(rows).encode()
                    masked, mapping = make_mask(raw, ".txt", None, prompt=True)
                    self.assertEqual(restore_bytes(masked, mapping), raw)
                    visible = TOKEN_BYTES.sub(b" ", masked)
                    for value in (b"670114", b"780216", b"690408"):
                        self.assertNotIn(value, visible)

    def test_next_table_after_an_empty_line_is_not_a_birth_column(self):
        for sep in (',', '\t'):
            rows = (f'메모{sep}생년월일', f'가{sep}670114', f'나{sep}780216', '',
                    f'지점{sep}접수일', f'강남{sep}251128', f'서초{sep}251129')
            with self.subTest(sep=repr(sep)):
                raw = '\n'.join(rows).encode()
                masked, mapping = make_mask(raw, ".txt", None, prompt=True)
                visible = TOKEN_BYTES.sub(b" ", masked)
                self.assertNotIn(b"670114", visible)
                self.assertIn(b"251128", visible)
                self.assertIn(b"251129", visible)
                self.assertEqual(restore_bytes(masked, mapping), raw)

    def test_extra_memo_comma_does_not_turn_business_dates_into_birth_dates(self):
        raw = '메모,접수일\n서울, 상담,251128\n강남, 재방문,251129\n메일: test@example.invalid'.encode()
        masked, mapping = make_mask(raw, ".txt", None, prompt=True)
        visible = TOKEN_BYTES.sub(b" ", masked)
        self.assertIn(b"251128", visible)
        self.assertIn(b"251129", visible)
        self.assertNotIn(b"test@example.invalid", visible)
        self.assertEqual(restore_bytes(masked, mapping), raw)

    def test_unaligned_birth_table_candidates_cannot_be_kept_or_dispatched(self):
        first = '서울 강남 지점 첫 방문 상담 완료 후 재방문 예정'
        cases = [
            (('성명,생년월일,접수일,메모', f'가,670114,251127,{first}',
              f'나,{missing},251128,서울, 상담'), ('251128',))
            for missing in ('', '미기재', '없음', '-', '—', '미확인')
        ] + [
            (('메모,생년월일', f'{first},670114', '서울, 251128 상담,780216'),
             ('251128', '780216')),
            (('메모,생년월일', f'{first},670114', '서울,,780216'),
             ('780216',)),
            (('메모,생년월일', f'{first},670114', '서울, 상담,780216'),
             ('780216',)),
            (('메모,생년월일,비고', f'{first},670114,없음', '서울, 상담,780216,급함, 재연락'),
             ('780216',)),
            (('메모\t생년월일\t비고', f'{first}\t670114\t없음',
              '서울\t상담\t780216\t급함\t재연락'), ('780216',)),
        ]

        def stage(prompt):
            payload = json.dumps({'destination': DEST, 'prompt': prompt, 'books': []},
                                 ensure_ascii=False).encode()
            return Handoff(payload, hashlib.sha256(payload).hexdigest())

        for rows, values in cases:
            for eol in ('\n', '\r\n', '\r'):
                with self.subTest(rows=rows, eol=repr(eol)):
                    raw = eol.join(rows).encode()
                    masked, mapping = make_mask(raw, '.txt', None, prompt=True)
                    safe = TOKEN_BYTES.sub(b' ', masked)
                    for value in values + ('670114',):
                        self.assertNotIn(value.encode(), safe)
                    self.assertEqual(restore_bytes(masked, mapping), raw)
                    preview = IdentityPairReview(raw, {}, None, None, preview=True)
                    plan = make_mask(raw, '.txt', None, prompt=True, identity_review=preview)
                    self.assertEqual(plan['locations'], [])
                    offsets = {(p['line'], p['column'], p['length']) for p in plan['cannot_keep']}
                    for value in values:
                        self.assertIn((3, rows[-1].index(value)+1, len(value)), offsets)
                    keep = IdentityPairReview(raw, {}, None, None, approval=plan['review_digest'],
                                              business=('1',))
                    with self.assertRaisesRegex(ValueError, 'invalid identity pair review'):
                        make_mask(raw, '.txt', None, prompt=True, identity_review=keep)

                    # Directly exercise the final boundary with synthetic
                    # staged bytes, never contacting a service. Masking the
                    # other candidate must not make a remaining one eligible.
                    for value in values:
                        candidate = rows[-1]
                        for other in values:
                            if other != value:
                                candidate = candidate.replace(other, '가림')
                        handoff = stage(eol.join((rows[0], candidate)))
                        received = []
                        with self.assertRaises(ValueError):
                            dispatch(handoff, handoff.approval_digest, DEST, received.append,
                                     full_input_byte_limit=MAX_BYTES,
                                     reviewed_identity=review_identity_spans(handoff))
                        self.assertEqual(received, [])
                    handoff = stage(masked.decode())
                    dispatch(handoff, handoff.approval_digest, DEST, received.append,
                             full_input_byte_limit=MAX_BYTES)
                    self.assertEqual(received, [handoff.outbound])

    def test_date_shaped_shift_cannot_escape_a_pasted_birth_table(self):
        # The serialization has lost provenance. These rows may have valid
        # alignment, or a separator in the memo and a missing field.
        cases = (
            (',', '재방문', '251127', '780216'),
            (',', '재방문', '251127', '590216'),
            (',', '재방문', '251127', '1959-02-16'),
            (',', '재방문', '251127', '251129'),
            (',', '"재방문" 상담', '451127', '780216'),
            (',', '"재방문, 확인"', '780216', '251128'),
            (',', '보험 가입', '251127', '251126'),
            ('\t', '재방문', '251127', '780216'),
            ('|', '재방문', '251127', '780216'),
        )
        for delim, memo, expected_birth, other in cases:
            for eol in ('\n', '\r\n', '\r'):
                with self.subTest(delim=delim, memo=memo, other=other, eol=eol):
                    header = delim.join(('메모', '생년월일', '접수일'))
                    row = delim.join((memo, expected_birth, other))
                    first = delim.join(('첫 방문 상담을 마친 뒤 서류 확인 후 재방문 예정', '670114', '251101'))
                    raw = eol.join((header, first, row)).encode()
                    copy, mapping = make_mask(raw, '.txt', None, prompt=True)
                    visible = TOKEN_BYTES.sub(b' ', copy)
                    for value in (expected_birth, other):
                        self.assertNotIn(value.encode(), visible)
                    self.assertEqual(restore_bytes(copy, mapping), raw)
                    plan = make_mask(raw, '.txt', None, prompt=True, identity_review=
                                     IdentityPairReview(raw, {}, None, None, preview=True))
                    self.assertEqual(plan['locations'], [])
                    for a, b in ((expected_birth, other), (other, expected_birth)):
                        half = eol.join((header, first.replace('670114', '가림').replace('251101', '가림'),
                                         row.replace(a, '가림')))
                        payload = json.dumps({'destination': DEST, 'prompt': half, 'books': []},
                                             ensure_ascii=False).encode()
                        digest = hashlib.sha256(payload).hexdigest()
                        packet = Handoff(payload, digest)
                        with self.assertRaises(ValueError, msg=b):
                            dispatch(packet, digest, DEST, lambda _: self.fail('raw date dispatched'),
                                     full_input_byte_limit=MAX_BYTES,
                                     reviewed_identity=review_identity_spans(packet))
                    payload = json.dumps({'destination': DEST, 'prompt': copy.decode(), 'books': []},
                                         ensure_ascii=False).encode()
                    digest = hashlib.sha256(payload).hexdigest()
                    sent = []
                    dispatch(Handoff(payload, digest), digest, DEST, sent.append,
                             full_input_byte_limit=MAX_BYTES)
                    self.assertEqual(len(sent), 1)

    def test_generated_date_order_is_not_an_alignment_signal(self):
        rng = random.Random(4601)
        for i in range(300):
            year = rng.randint(1940, 2020)
            month, day = rng.randint(1, 12), rng.randint(1, 28)
            short = f'{year % 100:02}{month:02}{day:02}'
            birth = (f'{year}{month:02}{day:02}' if i % 4 == 0 else
                     f'{year}-{month:02}-{day:02}' if i % 4 == 1 else short)
            memo = ('351127', '401127', '251127', '491127')[i % 4]
            delim = (',', '\t', '|')[i % 3]
            raw = '\r\n'.join((delim.join(('메모', '생년월일', '접수일')),
                               delim.join(('재방문', memo, birth)))).encode()
            with self.subTest(case=i):
                copy, mapping = make_mask(raw, '.txt', None, prompt=True)
                visible = TOKEN_BYTES.sub(b' ', copy)
                self.assertNotIn(birth.encode(), visible)
                self.assertNotIn(memo.encode(), visible)
                self.assertEqual(restore_bytes(copy, mapping), raw)

    def test_masked_row_after_gap_keeps_later_rows_in_birth_table(self):
        token = 'ZPRIV2_' + 'a' * 32 + '_' + 'b' * 32 + '_END'
        for delim in (',', '\t'):
            rows = (delim.join(('메모', '생년월일', '접수일')),
                    delim.join(('첫 번째 행', token, token)), '',
                    delim.join(('다음 행', token, token)),
                    delim.join(('이어지는 행', token, '780216')))
            prompt = '\r\n'.join(rows)
            payload = json.dumps({'destination': DEST, 'prompt': prompt, 'books': []},
                                 ensure_ascii=False).encode()
            digest = hashlib.sha256(payload).hexdigest()
            packet = Handoff(payload, digest)
            with self.subTest(delim=repr(delim)), self.assertRaises(ValueError):
                dispatch(packet, digest, DEST, lambda _: self.fail('raw date dispatched'),
                         full_input_byte_limit=MAX_BYTES, reviewed_identity=review_identity_spans(packet))

    def test_broken_csv_quotes_do_not_end_birth_table(self):
        header = '메모,생년월일,접수일'
        raw = (header + '\n"재방문" 상담,451127,780216\n확인,670114,251128').encode()
        copy, mapping = make_mask(raw, '.txt', None, prompt=True)
        visible = TOKEN_BYTES.sub(b' ', copy)
        for value in (b'451127', b'780216', b'670114', b'251128'):
            self.assertNotIn(value, visible)
        self.assertEqual(restore_bytes(copy, mapping), raw)

    def test_interrupted_birth_tables_and_separate_business_tables(self):
        rng = random.Random(4702)
        breaks = ('-- 2쪽 --', '(계속)', '합계 3건', '=== 2/3 ===', '-- 251201 출력 --',
                  '', '\n', '\n\n', '안내', 'continued on next page')
        for i in range(300):
            delim = (',', '\t', '|')[i % 3]
            eol = ('\n', '\r\n', '\r')[(i // 3) % 3]
            def row(*cells):
                return ('|' + '|'.join(cells) + '|') if delim == '|' else delim.join(cells)

            year = rng.randint(1940, 2020)
            birth = f'{year}{rng.randint(1, 12):02}{rng.randint(1, 28):02}'
            pause = breaks[i % len(breaks)].replace('\n', eol)
            rows = (row('성명', '생년월일', '접수일'), row('합성 첫 행', '670114', '251127'),
                    pause, row('보류', '미상', ''), row('합성 다음 행', birth, '251128'),
                    '업무 일정은 다음과 같습니다.', row('업무', '담당', '처리일'),
                    row('정산', '담당 가', '251130'))
            prompt = eol.join(rows)
            protected = {(a, b) for a, b, _ in birth_scan(prompt)[1]}
            with self.subTest(case=i, delim=repr(delim)):
                a = prompt.index(birth)
                self.assertIn((a, a + len(birth)), protected)
                a = prompt.rindex('251130')
                self.assertNotIn((a, a + 6), protected)
                raw = prompt.encode()
                masked, mapping = make_mask(raw, '.txt', None, prompt=True)
                visible = TOKEN_BYTES.sub(b' ', masked)
                self.assertNotIn(birth.encode(), visible)
                self.assertIn(b'251130', visible)
                self.assertEqual(restore_bytes(masked, mapping), raw)
                if i < 9:
                    self._assert_no_raw_table_delivery(prompt.replace('670114', '가림').replace(
                        '251127', '가림'), masked.decode())

    def _assert_no_raw_table_delivery(self, unsafe, masked):
        def handoff(prompt):
            payload = json.dumps({'destination': DEST, 'prompt': prompt, 'books': []},
                                 ensure_ascii=False).encode()
            return Handoff(payload, hashlib.sha256(payload).hexdigest())
        sent = []
        unsafe = handoff(unsafe)
        with self.assertRaises(ValueError):
            dispatch(unsafe, unsafe.approval_digest, DEST, sent.append, full_input_byte_limit=MAX_BYTES,
                     reviewed_identity=review_identity_spans(unsafe))
        self.assertEqual(sent, [])
        safe = handoff(masked)
        dispatch(safe, safe.approval_digest, DEST, sent.append, full_input_byte_limit=MAX_BYTES)
        self.assertEqual(sent, [safe.outbound])

    def test_quoted_note_cannot_start_a_new_business_table(self):
        raw = ('메모,생년월일,접수일\r\n'
               '"여러 줄 ""인용""\r\n지점,접수일\r\n다음 줄 메모",670114,251127\r\n'
               '-- 2쪽 --\r\n후속 행,780216,251128\r\n'
               '지점,접수일\r\n강남,251130').encode()
        masked, mapping = make_mask(raw, '.txt', None, prompt=True)
        visible = TOKEN_BYTES.sub(b' ', masked)
        for date in (b'670114', b'780216', b'251127', b'251128'):
            self.assertNotIn(date, visible)
        self.assertIn(b'251130', visible)
        self.assertEqual(restore_bytes(masked, mapping), raw)
        self._assert_no_raw_table_delivery(raw.decode().replace('670114', '가림'), masked.decode())

    def test_native_xlsx_keeps_cell_boundaries_for_business_dates(self):
        books = (
            ('서울, 상담', '780216', '251130'),
            ('서울, 상담', '미상', '251130'),
            ('서울, 상담', None, '251130'),
            ('메모, 251127 확인', '1978-02-16', '2027-11-30'),
            ('메모, 251127 확인', '780216', '2035-11-30'),
        )
        for memo, birth, business in books:
            with self.subTest(birth=birth, business=business):
                wb = Workbook()
                wb.active.append(['메모', '생년월일', '만기일'])
                wb.active.append([memo, birth, business])
                raw_file = BytesIO()
                wb.save(raw_file)
                raw = raw_file.getvalue()
                masked, mapping = make_xlsx_mask(raw, 'columns')
                sheet = load_workbook(BytesIO(masked)).active
                self.assertEqual(sheet['C2'].value, business)
                if birth and birth != '미상':
                    self.assertNotEqual(sheet['B2'].value, birth)
                self.assertEqual(restore_workbook(masked, mapping), raw)

    def test_rows_that_hide_a_moved_field_protect_every_date(self):
        # A memo comma offset by a missing field keeps the width; a missing
        # leading field moves the date left. Neither row shows its layout.
        first = '서울 강남 지점 첫 방문 상담 완료 후 재방문 예정'
        cases = (
            ('메모,생년월일,접수일', f'{first},670114,251127', '서울, 상담,780216'),
            ('메모\t생년월일\t접수일', f'{first}\t670114\t251127', '서울\t상담\t780216'),
            ('성명,메모,생년월일', f'가,{first},670114', '상담,780216'),
            ('성명,메모,생년월일,접수일', f'가,{first},670114,251127', '상담,780216,251128'),
        )
        for rows in cases:
            for eol in ('\n', '\r\n'):
                with self.subTest(rows=rows, eol=repr(eol)):
                    raw = eol.join(rows).encode()
                    masked, mapping = make_mask(raw, '.txt', None, prompt=True)
                    safe = TOKEN_BYTES.sub(b' ', masked)
                    self.assertNotIn(b'670114', safe)
                    self.assertNotIn(b'780216', safe)
                    self.assertEqual(restore_bytes(masked, mapping), raw)
                    preview = IdentityPairReview(raw, {}, None, None, preview=True)
                    plan = make_mask(raw, '.txt', None, prompt=True, identity_review=preview)
                    self.assertEqual(plan['locations'], [])
                    offsets = {(p['line'], p['column']) for p in plan['cannot_keep']}
                    self.assertIn((3, rows[-1].index('780216') + 1), offsets)

    def test_trailing_delimiters_do_not_prove_column_alignment(self):
        cases = (
            (('성명,생년월일,접수일', '가,670114,251127', '나,780216,251128,', '다,690408,251129,'),
             ('780216', '690408')),
            (('성명\t생년월일\t접수일', '가\t670114\t251127', '나\t780216\t251128\t',
              '다\t690408\t251129\t'), ('780216', '690408')),
        )
        for rows, births in cases:
            with self.subTest(rows=rows):
                raw = '\n'.join(rows).encode()
                masked, mapping = make_mask(raw, '.txt', None, prompt=True)
                safe = TOKEN_BYTES.sub(b' ', masked)
                for value in ('251128', '251129'):
                    self.assertNotIn(value.encode(), safe)
                for value in births + ('670114',):
                    self.assertNotIn(value.encode(), safe)
                self.assertEqual(restore_bytes(masked, mapping), raw)

    def test_unconfirmed_birth_fields_are_not_releaseable(self):
        cases = (
            ('메모,생년월일,접수일', '서울,,251128'),
            ('메모,생년월일,접수일', '서울,미상,251128'),
            ('메모,생년월일,접수일', '서울,확인 중,251128'),
            ('메모,생년월일,접수일', '서울,-,251128'),
            ('메모,생년월일,접수일', '서울,670114 확인,251128'),
            ('메모\t생년월일\t접수일', '서울\t미상\t251128'),
            ('|메모|생년월일|접수일|', '|서울||251128|'),
            ('이름,본인 생년월일,가족 생년월일,접수일', '가,670114,,251128'),
        )
        def handoff(prompt):
            payload = json.dumps({'destination': DEST, 'prompt': prompt, 'books': []},
                                 ensure_ascii=False).encode()
            return Handoff(payload, hashlib.sha256(payload).hexdigest())

        for header, row in cases:
            for sep in ('\n', '\r\n'):
                with self.subTest(header=header, row=row, separator=repr(sep)):
                    raw = sep.join((header, row)).encode()
                    copy, mapping = make_mask(raw, '.txt', None, prompt=True)
                    self.assertNotIn(b'251128', TOKEN_BYTES.sub(b' ', copy))
                    self.assertEqual(restore_bytes(copy, mapping), raw)
                    result = make_mask(raw, '.txt', None, prompt=True,
                                       identity_review=IdentityPairReview(raw, {}, None, None,
                                                                          preview=True))
                    self.assertEqual(result['locations'], [])
                    # Preview lists no keep option even when another
                    # automatic detector has already covered this position.
                    offset = len(header) + len(sep) + row.index('251128')
                    self.assertIn((offset, offset + 6), residual.identity_plan(raw.decode()).shaped)
                    with self.assertRaisesRegex(ValueError, 'invalid identity pair review'):
                        make_mask(raw, '.txt', None, prompt=True, identity_review=IdentityPairReview(
                            raw, {}, None, None, approval=result['review_digest'], business=('1',)))
                    masked = handoff(copy.decode())
                    received = []
                    dispatch(masked, masked.approval_digest, DEST, received.append,
                             full_input_byte_limit=MAX_BYTES)
                    self.assertEqual(received, [masked.outbound])
                    unmasked = handoff(raw.decode())
                    with self.assertRaises(ValueError):
                        dispatch(unmasked, unmasked.approval_digest, DEST, received.append,
                                 full_input_byte_limit=MAX_BYTES)
                    self.assertEqual(received, [masked.outbound])

    def test_fixed_mask_token_is_not_a_date_in_an_uncertain_row(self):
        token = 'ZPRIV2_' + 'a' * 32 + '_' + 'b' * 12 + '670114' + 'b' * 14 + '_END'
        row = f'메모,생년월일,접수일\n{token},미상,251128'
        aligned, protected = birth_scan(row)
        self.assertEqual(aligned, ())
        start = row.rindex('251128')
        self.assertEqual(protected, ((start, start + 6, '251128'),))

    def test_uncertain_row_keeps_no_dates_and_checks_every_birth_column(self):
        cases = (
            ('성명,생년월일,접수일,메모', '가,670114,251127,일반',
             '나,780216,251128', ('780216', '251128'), ()),
            ('메모,생년월일,접수일', '일반,670114,251127',
             '서울" 상담,미상,출생 관련 780216 재확인', ('780216',), ()),
            ('이름,생년월일,접수일', '가,670114,251127',
             '780216', ('780216',), ()),
            ('성명,본인 생년월일,접수일,가족 생년월일',
             '가,670114,251127,670115', '나,780216,251128,690408',
             ('780216', '690408', '251128'), ()),
        )
        for header, regular, row, protected, allowed in cases:
            with self.subTest(row=row):
                raw = "\r\n".join((header, regular, row)).encode()
                masked, mapping = make_mask(raw, '.txt', None, prompt=True)
                stage = lambda prompt: json.dumps(
                    {"destination": DEST, "prompt": prompt, "books": []},
                    ensure_ascii=False).encode()
                unmasked_payload = stage('\r\n'.join((header, row)))
                unmasked_hash = hashlib.sha256(unmasked_payload).hexdigest()
                with self.assertRaises(ValueError):
                    dispatch(Handoff(unmasked_payload, unmasked_hash), unmasked_hash, DEST,
                             lambda _: self.fail("unmasked input reached receiver"),
                             full_input_byte_limit=MAX_BYTES,
                             reviewed_identity=review_identity_spans(
                                 Handoff(unmasked_payload, unmasked_hash)))
                payload = stage(masked.decode())
                digest = hashlib.sha256(payload).hexdigest()
                received = []
                dispatch(Handoff(payload, digest), digest, DEST, received.append,
                         full_input_byte_limit=MAX_BYTES)
                self.assertEqual(len(received), 1)
                visible = TOKEN_TEXT.sub(' ', json.loads(received[0])['prompt'])
                for value in protected:
                    self.assertNotIn(value, visible)
                for value in allowed:
                    self.assertIn(value, visible)
                self.assertEqual(restore_bytes(masked, mapping), raw)

    def test_quoted_csv_comma_does_not_authorize_dates(self):
        # Valid quotes do not establish provenance for a pasted row.
        raw = ('메모,생년월일,접수일\n"서울, 251127 상담",670114,251128\n'
               '"강남, 251127 재방문",780216,251129').encode()
        masked, mapping = make_mask(raw, ".txt", None, prompt=True)
        visible = TOKEN_BYTES.sub(b" ", masked)
        self.assertNotIn(b"780216", visible)
        self.assertNotIn(b"251129", visible)
        self.assertNotIn(b"251127", visible)
        self.assertEqual(restore_bytes(masked, mapping), raw)
        preview = IdentityPairReview(raw, {}, None, None, preview=True)
        plan = make_mask(raw, ".txt", None, prompt=True, identity_review=preview)
        self.assertEqual(plan["locations"], [])

    def test_far_or_long_labels_do_not_make_business_date_lists_birth_columns(self):
        cases = (
            # More empty lines than column spacing allows end the column.
            ('생년월일\n\n\n\n251128 접수\n251129 접수\n251130 접수\n251201 접수', b'251201'),
            # A sentence ending in a birth word is not a column header.
            ('이벤트 당첨 고객 안내 생일\n251128\n251129\n251130\n251201\n251202', b'251202'),
        )
        for note, value in cases:
            with self.subTest(note=note):
                raw = ('연락처 010-1234-5678\n' + note).encode()
                masked, mapping = make_mask(raw, ".txt", None, prompt=True)
                visible = TOKEN_BYTES.sub(b" ", masked)
                self.assertIn(value, visible)
                self.assertNotIn(b"010-1234-5678", visible)
                self.assertEqual(restore_bytes(masked, mapping), raw)

    def test_shape_only_pairs_mask_and_restore_byte_exact(self):
        cases = (
            ("가이드 2320008 / 870925", ("2320008", "870925")),
            ("메모 2391278 / 1987-09-25", ("2391278", "1987-09-25")),
            ("대조 87년9월25일 / 2452001", ("87년9월25일", "2452001")),
            ("비교 ８７ 년 ９ 월 ２５ 일 · ２３２０００８", ("８７ 년 ９ 월 ２５ 일", "２３２０００８")),
            ("카드 발급 2025-11-30 접수번호 4019283", ("2025-11-30", "4019283")),
            ("확인 2024-07-03\r\n식별번호 7145129", ("2024-07-03", "7145129")),
        )
        for note, pieces in cases:
            for prompt in (False, True):
                with self.subTest(note=note, prompt=prompt):
                    raw = ("\ufeff" + note + "\r\n").encode()
                    masked, mapping = make_mask(raw, ".txt", None, prompt=prompt)
                    for part in pieces:
                        self.assertNotIn(part.encode(), masked)
                    self.assertEqual(restore_bytes(masked, mapping), raw)
                    payload = json.dumps({"destination": DEST, "prompt": masked.decode(),
                                          "books": []}, ensure_ascii=False).encode()
                    proof = hashlib.sha256(payload).hexdigest()
                    received = []
                    dispatch(Handoff(payload, proof), proof, DEST, received.append,
                             full_input_byte_limit=MAX_BYTES)
                    self.assertEqual(received, [payload])

    def test_memo_layout_does_not_release_unreviewable_identity_spans(self):
        # Synthetic inputs. The supplied hidden corpora remain independent.
        front, rear = "870925", "2320008"
        rows = (
            ("생년월일 {front}", "상담 정리", "금액 1,200,000원", "서류 확인", "회신 준비", "뒷부분 {rear}"),
            ("생년월일 {front}", "상담 정리", "고객번호 7012345", "서류 확인", "회신 준비", "뒷부분 {rear}"),
            ("생년 6 {front}", "서류 확인", "뒷부분 {rear}"),
            ("생년월일(6) {front}", "서류 확인", "뒷부분 {rear}"),
            ("생년월일 {front}  # 비고", "상담 정리", "뒷부분 {rear}"),
            ("검토 {front}", "접수일 2025-12-01", "메모 {rear}"),
        )
        for case, fragments in enumerate(rows):
            for separator in ("\n", "\r\n", "\r"):
                with self.subTest(case=case, separator=repr(separator)):
                    note = separator.join(fragments).format(front=front, rear=rear)
                    raw = note.encode()
                    masked, mapping = make_mask(raw, ".txt", None, prompt=True)
                    self.assertNotIn(front.encode(), masked)
                    self.assertNotIn(rear.encode(), masked)
                    self.assertEqual(restore_bytes(masked, mapping), raw)
                    payload = json.dumps({"destination": DEST, "prompt": masked.decode(),
                                          "books": []}, ensure_ascii=False).encode()
                    digest = hashlib.sha256(payload).hexdigest()
                    received = []
                    dispatch(Handoff(payload, digest), digest, DEST, received.append,
                             full_input_byte_limit=MAX_BYTES)
                    self.assertEqual(received, [payload])

    def test_labelled_rear_preserves_identity_protection_with_value_suffixes(self):
        front, rear = "870925", "2320008"
        grouped = f"{int(rear):,}"
        variants = (
            ("뒷자리", grouped, " 원"),
            ("뒷부분", grouped, "원"),
            ("뒤 7자리", grouped, " KRW"),
            ("뒷번호:", grouped, "won"),
            ("back:", rear, "abc"),
        )
        for label, value, suffix in variants:
            for gap in ([], ["서류 확인"] * 5):
                with self.subTest(label=label, suffix=suffix, gap=len(gap)):
                    raw = "\n".join([f"생년월일 {front}", *gap,
                                      f"{label} {value}{suffix}"]).encode()
                    masked, mapping = make_mask(raw, ".txt", None, prompt=True)
                    self.assertNotIn(front.encode(), masked)
                    self.assertNotIn(value.encode(), masked)
                    self.assertEqual(restore_bytes(masked, mapping), raw)
                    payload = json.dumps({"destination": DEST, "prompt": masked.decode(),
                                          "books": []}, ensure_ascii=False).encode()
                    digest = hashlib.sha256(payload).hexdigest()
                    received = []
                    dispatch(Handoff(payload, digest), digest, DEST, received.append,
                             full_input_byte_limit=MAX_BYTES)
                    self.assertEqual(received, [payload])

    def test_ordinary_suffixes_do_not_create_new_identity_pairs(self):
        cases = (
            ("생년월일 760229", "나머지 1500000원", "1500000원"),
            ("가입일 251128", "상품코드 1234567AB", "1234567AB"),
            ("계약일 2025-11-28", "주문 7123456KR", "7123456KR"),
            ("계약금 앞부분 500,000원", "잔금 뒷부분 1,234,567원", "1,234,567원"),
        )
        for date_or_value, field, keep in cases:
            with self.subTest(field=field):
                raw = f"Email: test@example.invalid\n{date_or_value} / {field}".encode()
                masked, mapping = make_mask(raw, ".txt", None, prompt=True)
                self.assertIn(keep.encode(), masked)
                self.assertEqual(restore_bytes(masked, mapping), raw)
                payload = json.dumps({"destination": DEST, "prompt": masked.decode(),
                                      "books": []}, ensure_ascii=False).encode()
                digest = hashlib.sha256(payload).hexdigest()
                received = []
                dispatch(Handoff(payload, digest), digest, DEST, received.append,
                         full_input_byte_limit=MAX_BYTES)
                self.assertEqual(received, [payload])

    def test_frozen_layouts_cover_source_digits_and_reach_mock_receiver(self):
        layouts = list(protected_layouts())
        self.assertEqual(len(layouts), 150)
        additional = list(multi_record_and_wrapped_layouts())
        self.assertEqual(len(additional), 54)
        followup = list(indexed_multi_line_layouts())
        self.assertEqual(len(followup), 27)
        new_layouts = list(hyphenated_and_roster_layouts())
        self.assertEqual(len(new_layouts), 42)
        column_layouts = list(leading_hyphen_and_column_layouts())
        self.assertEqual(len(column_layouts), 45)
        spaced_columns = list(spaced_and_formatted_birth_columns())
        self.assertEqual(len(spaced_columns), 24)
        structured_columns = list(structured_birth_column_layouts())
        self.assertEqual(len(structured_columns), 186)
        shared_columns = list(shared_birth_parser_layouts())
        self.assertEqual(len(shared_columns), 54)
        cases = (layouts + additional + followup + new_layouts + column_layouts
                 + spaced_columns + structured_columns + shared_columns)
        for case, (kind, note, values) in enumerate(cases):
            with self.subTest(case=case, kind=kind):
                raw = note.encode()
                masked, mapping = make_mask(raw, ".txt", None, prompt=True)
                covered = set()
                displacement = 0
                for slot in mapping["slots"]:
                    original, replacement = slot["original"], slot["replacement"]
                    start = slot["pos"] + displacement
                    covered.update(range(start, start + len(original)))
                    displacement += len(original) - len(replacement)
                for value in values:
                    start = note.index(value)
                    self.assertTrue(all(start + i in covered
                                        for i, ch in enumerate(value) if ch.isdecimal()))
                self.assertEqual(restore_bytes(masked, mapping), raw)
                payload = json.dumps({"destination": DEST, "prompt": masked.decode(),
                                      "books": []}, ensure_ascii=False).encode()
                digest = hashlib.sha256(payload).hexdigest()
                received = []
                dispatch(Handoff(payload, digest), digest, DEST, received.append,
                         full_input_byte_limit=MAX_BYTES)
                self.assertEqual(received, [payload])

    def test_frozen_ordinary_controls_preserve_masking_policy(self):
        controls = (*ordinary_layouts(), *long_business_controls(), *column_business_controls(),
                    *spaced_column_business_controls(), *structured_birth_business_controls(),
                    *shared_birth_parser_business_controls())
        for case, (note, value, retained) in enumerate(controls):
            with self.subTest(case=case):
                raw = f"Email: test@example.invalid\n{note}".encode()
                masked, mapping = make_mask(raw, ".txt", None, prompt=True)
                self.assertEqual(value.encode() in masked, retained)
                self.assertEqual(restore_bytes(masked, mapping), raw)
                payload = json.dumps({"destination": DEST, "prompt": masked.decode(),
                                      "books": []}, ensure_ascii=False).encode()
                digest = hashlib.sha256(payload).hexdigest()
                received = []
                dispatch(Handoff(payload, digest), digest, DEST, received.append,
                         full_input_byte_limit=MAX_BYTES)
                self.assertEqual(received, [payload])

    def test_large_numbered_business_list_finishes_and_preserves_values(self):
        # 30 s is a broad upper bound, not a benchmark target. Isolating the
        # scan makes CI kill a stalled regression instead of waiting minutes.
        code = r'''
import sys
sys.path.insert(0, 'scripts')
from reversible_file import make_mask, restore_bytes
rows = "\n".join(f"{i}) 업무 {3456788+i} 처리" for i in range(1, 1001))
raw = ("Email: test@example.invalid\n" + rows).encode()
masked, mapping = make_mask(raw, ".txt", None, prompt=True)
assert b"test@example.invalid" not in masked, "Email was not masked"
assert masked.endswith(rows.encode()), "Synthetic business list values were changed"
assert restore_bytes(masked, mapping) == raw
'''
        try:
            result = subprocess.run(
                [sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1],
                capture_output=True, text=True, encoding="utf-8", timeout=30,
            )
        except subprocess.TimeoutExpired:
            self.fail("Masking a 1000-row synthetic business list exceeded 30 seconds")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_soft_identity_context_and_guard_only_values_make_safe_copy(self):
        for example, secrets in (
            ("휴면계좌 해지 요청(본인 내점) 해지일 251214 해지 금액 1234567", ("251214", "1234567")),
            ("상품코드 PRD-2026-0115-3120459", ("2026-0115", "3120459")),
            ("문서번호: 123-4567-890123", ("890123",)),
            ("상품 코드 PRD-２０２６-０１１５-３１２０４５９", ("２０２６-０１１５", "３１２０４５９")),
        ):
            with self.subTest(example=example):
                data = ("\ufeff"+example+"\r\n").encode()
                masked, mapping = make_mask(data, ".txt", None, prompt=True)
                for secret in secrets:
                    self.assertNotIn(secret.encode(), masked)
                self.assertEqual(restore_bytes(masked,mapping),data)
                payload = json.dumps({"destination": DEST, "prompt": masked.decode(),
                                      "books": []},ensure_ascii=False).encode()
                digest = hashlib.sha256(payload).hexdigest()
                received = []
                dispatch(Handoff(payload, digest),digest,DEST,received.append,
                         full_input_byte_limit=MAX_BYTES)
                self.assertEqual(received,[payload])

    def test_local_business_keep_and_distinct_final_review(self):
        note = "대출 실행일 2026-02-02, 여신번호 7023948"
        raw = ("연락처: 010-3333-4444\n" + note).encode()
        preview = IdentityPairReview(raw, {}, None, None, preview=True)
        plan = make_mask(raw, ".txt", None, prompt=True, identity_review=preview)
        self.assertEqual([p["number"] for p in plan["locations"]], [1])
        confirmed = IdentityPairReview(raw, {}, None, None, approval=plan["review_digest"],
                                       business=("1",))
        masked, mapping = make_mask(raw, ".txt", None, prompt=True, identity_review=confirmed)
        self.assertIn(note.encode(), masked)
        self.assertNotIn(b"010-3333-4444", masked)
        self.assertEqual(restore_bytes(masked, mapping), raw)
        payload = json.dumps({"destination": DEST, "prompt": masked.decode(),
                              "books": []}, ensure_ascii=False).encode()
        digest = hashlib.sha256(payload).hexdigest()
        staged = Handoff(payload, digest)
        received = []
        with self.assertRaises(ValueError):
            dispatch(staged, digest, DEST, received.append, full_input_byte_limit=MAX_BYTES)
        self.assertEqual(received, [])
        review = review_identity_spans(staged)
        self.assertEqual(len(review.groups), 1)
        dispatch(staged, digest, DEST, received.append, full_input_byte_limit=MAX_BYTES,
                 reviewed_identity=review)
        self.assertEqual(received, [payload])

    def test_formatted_phone_does_not_own_next_business_pair(self):
        for note in ("갱신일 251128 / 일련 번호 7340286",
                     "가입일 251128 / 계약번호 7340286"):
            with self.subTest(note=note):
                raw = ("연락처 010-0000-0000\n"+note).encode()
                preview = IdentityPairReview(raw, {}, None, None, preview=True)
                plan = make_mask(raw, ".txt", None, prompt=True, identity_review=preview)
                self.assertEqual([row["number"] for row in plan["locations"]], [1])
                selected = IdentityPairReview(raw, {}, None, None, approval=plan["review_digest"],
                                              business=("1",))
                masked, mapping = make_mask(raw, ".txt", None, prompt=True, identity_review=selected)
                self.assertIn(note.encode(),masked)
                self.assertNotIn(b"010-0000-0000",masked)
                self.assertEqual(restore_bytes(masked,mapping),raw)
                blob = json.dumps({"destination": DEST, "prompt": masked.decode()},
                                  ensure_ascii=False).encode()
                digest = hashlib.sha256(blob).hexdigest()
                handoff = Handoff(blob,digest)
                received = []
                with self.assertRaises(ValueError):
                    dispatch(handoff,digest,DEST,received.append,full_input_byte_limit=MAX_BYTES)
                self.assertEqual(received,[])
                dispatch(handoff,digest,DEST,received.append,full_input_byte_limit=MAX_BYTES,
                         reviewed_identity=review_identity_spans(handoff))
                self.assertEqual(received,[blob])

    def test_workbook_masking_and_exact_restore(self):
        note = "확인 2235209 / 87년12월24일"
        wb = Workbook()
        wb.active.append(["상담메모", "업무구분"])
        wb.active.append([note, "정상"])
        wb.active.append(["완료", "확인"])
        buf = BytesIO()
        try:
            wb.save(buf)
        finally:
            wb.close()
        raw = buf.getvalue()
        masked, mapping = make_xlsx_mask(raw, "columns", review_note_spans=True)
        copy = load_workbook(BytesIO(masked), data_only=True)
        try:
            projected = copy.active.cell(2, 1).value
            self.assertIn("ZPRIV2_", projected)
            self.assertNotIn("2235209", projected)
            self.assertNotIn("87년12월24일", projected)
            self.assertEqual(copy.active.cell(2, 2).value, "정상")
        finally:
            copy.close()
        self.assertEqual(restore_workbook(masked, mapping), raw)

    def test_independent_shape_policy_in_workbook_note_cell(self):
        wb = Workbook()
        wb.active.append(["상담메모", "업무구분"])
        wb.active.append(["상품코드 PRD-2026-0115-3120459", "처리 완료"])
        wb.active.append(["별도 행", "모의 기록"])
        stream = BytesIO()
        try:
            wb.save(stream)
        finally:
            wb.close()
        raw = stream.getvalue()
        masked, mapping = make_xlsx_mask(raw, "columns", review_note_spans=True)
        copy = load_workbook(BytesIO(masked), data_only=True)
        try:
            self.assertIn("ZPRIV2_", copy.active["A2"].value)
            self.assertNotIn("3120459", copy.active["A2"].value)
            self.assertEqual(copy.active["B2"].value, "처리 완료")
        finally:
            copy.close()
        self.assertEqual(restore_workbook(masked, mapping), raw)

    def test_explicit_uncovered_fragment_still_holds(self):
        for note in ("SSN 뒷자리 2452087", "주민번호 730117-\n2850916"):
            for prompt in (False, True):
                with self.subTest(note=note, prompt=prompt), self.assertRaises(UnresolvedIdentity):
                    make_mask(note.encode(), ".txt", None, prompt=prompt)

    def test_html_pasted_identity_row_never_reaches_receiver_raw(self):
        # This simple row can be masked safely; do not force an unnecessary
        # hold. More complex unsupported HTML may still stop locally.
        birth, rear = "740310", "1572863"
        raw = (f"<table><tr><td>합성 행</td><td>{birth}</td>"
               f"<td>{rear}</td></tr></table>").encode()
        try:
            masked, mapping = make_mask(raw, ".txt", None, prompt=True)
        except UnresolvedIdentity:
            return
        for value in (birth, rear):
            self.assertNotIn(value.encode(), masked)
        self.assertEqual(restore_bytes(masked, mapping), raw)
        payload = json.dumps({"destination": DEST, "prompt": masked.decode(),
                              "books": []}, ensure_ascii=False).encode()
        digest = hashlib.sha256(payload).hexdigest()
        received = []
        dispatch(Handoff(payload, digest), digest, DEST, received.append,
                 full_input_byte_limit=MAX_BYTES)
        self.assertEqual(received, [payload])
