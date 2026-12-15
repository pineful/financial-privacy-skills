"""Synthetic data only; the stand-in receiver is an in-process list."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ai_handoff import (Handoff, IdentityPromptReview, MAX_BYTES, _prepare, dispatch,
                        review_identity_spans)
from openpyxl import Workbook

DEST = "selected-ai:synthetic-capture"
ID = "__FP_ROW_ID__"
HANDLE = "FPROW_" + "a" * 32
TOKEN = "ZPRIV2_" + "a" * 32 + "_" + "b" * 32 + "_END"
FRONT = "871224"
BACK = "2123456"


class PayloadBoundaryTest(unittest.TestCase):
    def dispatch(self, *, prompt="표를 결합해 주세요.", columns=("날짜", "확인값"), rows=None, blocked):
        if rows is None:
            rows = [{columns[0]: TOKEN, columns[1]: 9}]
        raw = json.dumps({
            "profile": "xlsx-header-alignment-v1", "destination": DEST, "prompt": prompt,
            "books": [{"columns": [ID, *columns], "rows": [{ID: HANDLE, **row} for row in rows]}],
        }, ensure_ascii=False).encode()
        proof = sha256(raw).hexdigest()
        receiver = []
        args = Handoff(raw, proof), proof, DEST, receiver.append
        if blocked:
            with self.assertRaises(ValueError) as err:
                dispatch(*args, full_input_byte_limit=MAX_BYTES)
            self.assertNotIn(BACK, str(err.exception))
            self.assertEqual(receiver, [])
        else:
            dispatch(*args, full_input_byte_limit=MAX_BYTES)
            self.assertEqual(receiver, [raw])

    def test_raw_values_hidden_from_receiver(self):
        for prompt in (f"{BACK} / {FRONT}", f"{BACK} / 1987-12-24", f"87년12월24일 / {BACK}"):
            with self.subTest(prompt=prompt):
                self.dispatch(prompt=prompt, blocked=True)
        self.dispatch(columns=(f"{FRONT}-{BACK}", "확인값"), blocked=True)
        self.dispatch(rows=[{"날짜": TOKEN, "확인값": f"{BACK} / {FRONT}"}], blocked=True)
        self.dispatch(rows=[{"날짜": int(FRONT), "확인값": int(BACK)}], blocked=True)
        self.dispatch(rows=[{"날짜": f"{FRONT[:2]} {FRONT[2:4]} {FRONT[4:]}", "확인값": BACK}], blocked=True)

    def test_reviewed_business_pair_requires_exact_prompt_and_whole_payload(self):
        prompt = "적금 만기 2026-01-15 / 계약번호 3120459"

        def staged(value=prompt, *, books=(), destination=DEST):
            blob = json.dumps({"prompt": value, "books": books, "destination": destination},
                              ensure_ascii=False).encode()
            return Handoff(blob, sha256(blob).hexdigest())

        def sent(ticket, review=None):
            received = []
            dispatch(ticket, ticket.approval_digest, DEST, received.append,
                     full_input_byte_limit=MAX_BYTES, reviewed_identity=review)
            self.assertEqual(received, [ticket.outbound])

        ticket = staged()
        review = review_identity_spans(ticket)
        self.assertEqual([[prompt[a:b] for a,b in g] for g in review.groups],
                         [["2026-01-15", "3120459"]])
        with self.assertRaises(ValueError):
            sent(ticket)
        sent(ticket, review)
        # Identical coordinates do not transfer to changed values,
        # adjacent cells, a changed destination or a larger replacement span.
        bad = [
            (staged(prompt.replace("3120459", "3120460")), review),
            (staged(" " + prompt), review),
            (staged(books=[{"columns": ["A", "B"], "rows": [{"A": "2026-01-15", "B": "3120459"}]}]), review),
            (staged(destination="different-ai"), review),
            (ticket, IdentityPromptReview(review.digest, (((0, len(prompt)),),))),
        ]
        for candidate, decision in bad:
            with self.subTest(decision=decision):
                with self.assertRaises(ValueError):
                    sent(candidate, decision)
        # Matching prompt approval itself can never waive a header/row hit.
        for books in ([{"columns": ["2026-01-15-3120459"], "rows": []}],
                      [{"columns": ["A", "B"], "rows": [{"A": "2026-01-15", "B": "3120459"}]}]):
            candidate = staged(books=books)
            with self.assertRaises(ValueError):
                sent(candidate, review_identity_spans(candidate))
        for value in (
            "주민번호 260115-3120459",
            "상품코드 PRD-2026-0115-3120459",
            "문서번호: 123-4567-890123",
            "실명 확인 251128 / 고객번호 7340286",
            prompt + " / 3130460",
        ):
            candidate = staged(value)
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    sent(candidate, review_identity_spans(candidate))

    def test_final_review_rejects_ambiguous_or_mutable_request_bytes(self):
        raw = ('{"prompt":"synthetic candidate","prompt":"clean",'
               '"destination":"' + DEST + '","books":[]}').encode()
        clean = json.dumps({"prompt": "clean", "destination": DEST, "books": []}).encode()
        for blob in (raw, bytearray(clean)):
            proof = sha256(blob).hexdigest()
            receiver = []
            ticket = Handoff(blob, proof)
            with self.assertRaises(ValueError):
                review_identity_spans(ticket)
            with self.assertRaises(ValueError):
                dispatch(ticket, proof, DEST, receiver.append, full_input_byte_limit=MAX_BYTES)
            self.assertEqual(receiver, [])

    def test_stage_then_dispatch_checks_columns_and_rows(self):
        configurations = [
            (("날짜","번호"), [(int(FRONT),int(BACK)), (0,0)], True),
            (("날짜","번호"), [(int(FRONT),0), (0,int(BACK))], False),
            ((f"{FRONT}-{BACK}","번호"), [(0,0)], True),
            (("날짜","번호"), [(f"{FRONT} / {BACK}",0)], True),
        ]
        for fields, values, blocked in configurations:
            with self.subTest(fields=fields, values=values):
                book = Workbook()
                stream = BytesIO()
                row_ids = ["FPROW_" + f"{i:032x}" for i in range(len(values))]
                try:
                    book.active.append([ID, *fields, "고객명"])
                    for i, (row_id, vals) in enumerate(zip(row_ids,values,strict=True)):
                        book.active.append([row_id, *vals, TOKEN if i == 0 else None])
                    book.save(stream)
                finally:
                    book.close()
                policy = {fields[0]: tuple(x[0] for x in values),
                          fields[1]: tuple(x[1] for x in values), "고객명": ()}
                ticket = _prepare("표를 결합해 주세요.", DEST, [stream.getvalue()],
                                  policy, {TOKEN: (row_ids[0], "고객명")}, set(row_ids))
                receiver = []
                args = ticket, ticket.approval_digest, DEST, receiver.append
                if blocked:
                    with self.assertRaises(ValueError):
                        dispatch(*args, full_input_byte_limit=MAX_BYTES)
                    self.assertEqual(receiver, [])
                else:
                    dispatch(*args, full_input_byte_limit=MAX_BYTES)
                    self.assertEqual(receiver, [ticket.outbound])

    def test_stops_at_record_boundaries(self):
        self.dispatch(blocked=False)
        self.dispatch(rows=[{"날짜": int(FRONT), "확인값": 9},
                            {"날짜": TOKEN, "확인값": int(BACK)}], blocked=False)
        self.dispatch(prompt="2025-11-30 전화 010-1234-5678", blocked=False)
        self.dispatch(prompt="처리일 2025-11-30\n\n# 다음 문서\n4019283", blocked=False)


if __name__ == "__main__":
    unittest.main()
