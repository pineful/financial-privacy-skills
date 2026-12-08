from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest

from openpyxl import Workbook, load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from merge_xlsx_local import merge


class LocalMergeTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.src=self.root/'inputs'
        self.src.mkdir()
        self.out=self.root/'merged.xlsx'

    def book(self, name, rows, *, text=False):
        book=Workbook()
        for row in rows:
            book.active.append(row)
        if text:
            book.active['A2'].data_type='s'
        path=self.src/name
        book.save(path)
        return path

    def test_reorders_headers_and_preserves_plain_text_safely(self):
        a=self.book('a.xlsx',[['상품','건수'],['=literal',2]],text=True)
        b=self.book('b.xlsx',[['건수','상품'],[3,'합성 B']])
        before=[a.read_bytes(),b.read_bytes()]
        receipt=merge(self.src,self.out)
        self.assertEqual(receipt,{'state':'MERGED_LOCAL','files':2,'rows':2,'columns':2})
        out=load_workbook(self.out)
        self.assertEqual(list(out.active.values),[('상품','건수'),('=literal',2),('합성 B',3)])
        self.assertEqual(out.active['A2'].data_type,'s')
        out.close()
        self.assertEqual([a.read_bytes(),b.read_bytes()],before)
        with self.assertRaises(ValueError):
            merge(self.src,self.out)

    def test_wrong_headers_and_formula_leave_no_output(self):
        self.book('a.xlsx',[['a','b'],[1,2]])
        b=self.book('b.xlsx',[['a','c'],[3,4]])
        with self.assertRaises(ValueError):
            merge(self.src,self.out)
        self.assertFalse(self.out.exists())
        b.unlink()
        self.book('b.xlsx',[['a','b'],['=SUM(1,2)',4]])
        with self.assertRaises(ValueError):
            merge(self.src,self.out)
        self.assertFalse(self.out.exists())
