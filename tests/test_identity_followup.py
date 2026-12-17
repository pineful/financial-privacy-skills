"""Holdout-shaped synthetic cases; no real identities or model calls."""
import json
import hashlib
from io import BytesIO
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ai_handoff import Handoff, MAX_BYTES, dispatch, review_identity_spans
from identity_pair_review import IdentityPairReview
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


class IdentityFollowupTest(unittest.TestCase):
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
