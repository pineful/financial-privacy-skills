import os
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import windows_local_security as s


class WindowsPathTests(unittest.TestCase):
    def test_absolute_fixed_drive_syntax_with_korean_and_spaces(self):
        self.assertEqual(s._split("C:/검수 자료/원본.xlsx"),
                         ("C:\\", ["검수 자료", "원본.xlsx"]))

    def test_path_tricks_refused(self):
        for path in (
            r"\\server\share\original.txt", r"\\?\C:\original.txt",
            r"\\.\C:\original.txt", r"C:relative.txt", r"\path\file.txt",
            r"C:\file.txt:secret", r"C:\test\..\file.txt", r"C:\.\file.txt",
            "C:\\test \\file.txt", r"C:\test.\file.txt", r"C:\NUL.txt",
            r"C:\ABC\CONIN$", r"C:\LPT¹.dat", r"C:\NUL .txt", "C:\\embedded\nnewline.txt",
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                s._split(path)

    def test_mapped_drive_stops_before_stat(self):
        def lstat(_):
            raise AssertionError("Do not access invalid drive")
        with self.assertRaises(ValueError):
            s._validate_components("Z:\\", ["filepath"], lstat, lambda _: False)

    def test_reparse_and_offline_stops_before_descendants(self):
        for attrs in (0x400, 0x1000, 0x40000, 0x400000):
            calls = []
            def lstat(name):
                calls.append(name)
                return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=attrs if len(calls) == 2 else 0)
            with self.assertRaises(ValueError):
                s._validate_components("C:\\", ["possible_cloud", "secret.txt"], lstat, lambda _: True)
            self.assertEqual(calls, ["C:\\", "C:\\possible_cloud"])

    def test_file_cannot_be_parent(self):
        def lstat(name):
            return SimpleNamespace(st_mode=stat.S_IFDIR if name == "C:\\" else stat.S_IFREG)
        with self.assertRaises(ValueError):
            s._validate_components("C:\\", ["file.txt", "unexpected"], lstat, lambda _: True)

    def test_allow_nonexistent_output_only_beneath_existing_valid_components(self):
        def lstat(name):
            if name in ("C:\\", "C:\\private"):
                return SimpleNamespace(st_mode=stat.S_IFDIR)
            raise FileNotFoundError
        self.assertEqual(s._validate_components("C:\\", ["private", "new", "masked"], lstat, lambda _: True),
                         "C:\\private\\new\\masked")


@unittest.skipUnless(os.name == "nt", "native Windows APIs require a Windows host")
class WindowsNativeTests(unittest.TestCase):
    def test_real_owner_private_directory_and_file(self):
        with tempfile.TemporaryDirectory() as td:
            directory = s.require_local(Path(td))
            s.restrict_private(directory)
            s.check_private(directory)
            path = directory / "시험.txt"
            path.write_text("synthetic only", encoding="utf-8")
            s.restrict_private(path)
            s.check_private(path)

    def test_reject_hardlink_for_private_file(self):
        with tempfile.TemporaryDirectory() as td:
            d = s.require_local(Path(td))
            s.restrict_private(d)
            p = d / "source"
            p.write_text("synthetic only", encoding="utf-8")
            os.link(p, d / "another-name")
            with self.assertRaises(ValueError):
                s.restrict_private(p)

    def test_reject_non_hardened_child_before_setting_explicit_acl(self):
        with tempfile.TemporaryDirectory() as td:
            d = s.require_local(Path(td))
            s.restrict_private(d)
            p = d / "inherited"
            p.write_text("synthetic only", encoding="utf-8")
            with self.assertRaises(ValueError):
                s.check_private(p)
            s.restrict_private(p)
            s.check_private(p)


if __name__ == "__main__":
    unittest.main()
