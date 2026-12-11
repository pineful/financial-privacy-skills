from datetime import date
from io import BytesIO
from pathlib import Path
import sys
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from reversible_xlsx import project_xlsx

try:
    from openpyxl import Workbook, load_workbook
    from openpyxl.comments import Comment
except ImportError:
    Workbook = None


def package(book):
    target = BytesIO()
    book.save(target)
    return target.getvalue()


def ordinary(value):
    return value.replace("FREE_CANARY", "[text mask]")


@unittest.skipIf(Workbook is None, "openpyxl absent")
class TestXlsxProjection(unittest.TestCase):
    def test_fresh_projection_omits_hidden_and_unsent_parts(self):
        wb = Workbook()
        visible = wb.active
        visible.title = "TITLE_CANARY"
        wb.properties.creator = "AUTHOR_CANARY"
        visible["A1"], visible["B1"], visible["C1"] = "성명", "연락처", "업무상태"
        visible["A2"], visible["B2"], visible["C2"] = "NAME_CANARY", "PHONE_CANARY", "검토"
        visible["A4"], visible["B4"], visible["C4"] = "NAME4_CANARY", 1012345678, "FREE_CANARY"
        visible["A3"] = "ROW_CANARY"
        visible.row_dimensions[3].hidden = True
        visible["D1"], visible["E1"] = "COLUMN1_CANARY", "COLUMN2_CANARY"
        visible.column_dimensions.group("D", "E", hidden=True)
        visible["C2"].comment = Comment("COMMENT_CANARY", "comment author")
        visible["C2"].hyperlink = "https://example.invalid/HYPER_CANARY"
        hidden = wb.create_sheet("HIDDEN_TITLE")
        hidden["A1"] = "=HIDDEN_FORMULA_CANARY"
        hidden.sheet_state = "veryHidden"
        seen = []
        def redact(value):
            seen.append(value)
            return "[full mask]"
        data = project_xlsx(package(wb), ordinary, redact_value=redact)
        with ZipFile(BytesIO(data)) as z:
            contents = b"".join(z.read(p) for p in z.namelist())
            self.assertNotIn(b"CANARY", contents)
            self.assertNotIn(b"1012345678", contents)
            self.assertFalse(any("comment" in p or "worksheet/_rels" in p for p in z.namelist()))
        review = load_workbook(BytesIO(data))
        self.assertEqual(review.sheetnames, ["Sheet1"])
        self.assertEqual(list(review.active.values), [
            ("성명", "연락처", "업무상태"),
            ("[full mask]", "[full mask]", "검토"),
            ("[full mask]", "[full mask]", "[text mask]"),
        ])
        self.assertEqual(seen, ["NAME_CANARY", "PHONE_CANARY", "NAME4_CANARY", "1012345678"])

    def test_short_korean_headers_mask_whole_values(self):
        for layout in ("auto", "columns"):
            with self.subTest(layout=layout):
                wb = Workbook()
                wb.active.append(("고객명", "계좌", "전 화", "금액", "업무상태"))
                wb.active.append(("NAME_CANARY", "OPAQUE_ID", "OPAQUE_PHONE", 91723, "유지"))
                wb.active.append(("금액", "계좌", "전화", 77123, "유지"))
                masked = project_xlsx(package(wb), ordinary, layout=layout)
                review = load_workbook(BytesIO(masked))
                self.assertEqual(list(review.active.values)[1:],
                                 [("[가림]", "[가림]", "[가림]", "[가림]", "유지")] * 2)
                with ZipFile(BytesIO(masked)) as z:
                    xml = z.read("xl/worksheets/sheet1.xml")
                    for term in (b"OPAQUE_ID", b"OPAQUE_PHONE", b"91723", b"77123"):
                        self.assertNotIn(term, xml)

    def test_auto_pairs_values_masked_but_inventory_values_retained(self):
        wb = Workbook()
        s = wb.active
        s.append(("생년월일", date(2000, 1, 2)))
        s.append(("고객번호", 439529))
        s.append(("성명", "이름없는사람"))
        sheet = wb.create_sheet()
        sheet.append(("수량", 83, True))
        review = load_workbook(BytesIO(project_xlsx(package(wb), ordinary)))
        self.assertEqual(list(review["Sheet1"].values), [
            ("생년월일", "[가림]"), ("고객번호", "[가림]"), ("성명", "[가림]"),
        ])
        self.assertEqual(list(review["Sheet2"].values), [("수량", 83, True)])

    def test_auto_masks_single_column_header_across_blank_row(self):
        wb = Workbook()
        s = wb.active
        s.append(("고객번호", "업무상태"))
        s.append(("CANARY_FIRST", "검토"))
        s.append((None, None))
        s.append(("CANARY_AFTER_BLANK", "대기"))
        review = load_workbook(BytesIO(project_xlsx(package(wb), ordinary)))
        self.assertEqual(review.active["A2"].value, "[가림]")
        self.assertEqual(review.active["A4"].value, "[가림]")
        self.assertEqual(review.active["B4"].value, "대기")

    def test_auto_masks_multiple_pairs_on_one_row(self):
        wb = Workbook()
        wb.active.append(("이름", "name canary", "예금주", "owner canary"))
        review = load_workbook(BytesIO(project_xlsx(package(wb), ordinary)))
        self.assertEqual(list(review.active.values), [("이름", "[가림]", "예금주", "[가림]")])

    def test_explicit_pairs_mask_unfamiliar_key(self):
        wb = Workbook()
        wb.active.append(("내부 연락 담당", "CANARY"))
        review = load_workbook(BytesIO(project_xlsx(package(wb), ordinary, layout="pairs")))
        self.assertEqual(review.active["B1"].value, "[가림]")

    def test_visible_formula_and_merged_sources_hold(self):
        wb = Workbook()
        wb.active["A1"] = "=FORMULA_CANARY"
        with self.assertRaisesRegex(ValueError, "visible formulas"):
            project_xlsx(package(wb), ordinary)
        wb.active["A1"] = "ordinary"
        wb.active.merge_cells("A1:B1")
        with self.assertRaisesRegex(ValueError, "merged cells require a simple workbook"):
            project_xlsx(package(wb), ordinary)

    def test_formula_like_output_remains_text(self):
        wb = Workbook()
        wb.active["A1"] = "ordinary"
        projected = project_xlsx(package(wb), lambda _: "=1+1")
        with ZipFile(BytesIO(projected)) as z:
            self.assertNotIn(b"<f>", z.read("xl/worksheets/sheet1.xml"))
        cell = load_workbook(BytesIO(projected)).active["A1"]
        self.assertEqual((cell.value, cell.data_type), ("=1+1", "s"))

    def test_duplicate_archive_and_parseable_xml_with_doctype_hold(self):
        wb = Workbook()
        original = package(wb)
        for name, prefix in [
            ("XL/workbook.xml", b"not a duplicate on a case-sensitive FS"),
            ("xl/docProps.xml", b"<!DOCTYPE doc><doc/>"),
            ("xl/unicode.xml", "<doc/>".encode("utf-16")),
        ]:
            with self.subTest(name=name):
                broken = BytesIO(original)
                with ZipFile(broken, "a") as z:
                    z.writestr(name, prefix)
                with self.assertRaisesRegex(ValueError, "unsupported workbook package"):
                    project_xlsx(broken.getvalue(), ordinary)


if __name__ == "__main__":
    unittest.main()
