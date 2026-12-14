"""Holdout-shaped synthetic cases; no real identities or model calls."""
import json
import hashlib
from io import BytesIO
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ai_handoff import Handoff, MAX_BYTES, dispatch
from identity_residual_review import UnresolvedIdentity
from reversible_file import make_mask, make_xlsx_mask, restore_bytes, restore_workbook
from openpyxl import Workbook, load_workbook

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

    def test_explicit_uncovered_fragment_still_holds(self):
        with self.assertRaises(UnresolvedIdentity):
            make_mask("SSN 뒷자리 2452087".encode(), ".txt", None)
