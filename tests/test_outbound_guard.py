"""Synthetic data only; the stand-in receiver is an in-process list."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ai_handoff import Handoff, MAX_BYTES, _prepare, dispatch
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
