"""Session 64 tests: the window/taskbar icon in a frozen build.

Bug: the .exe had the icon embedded (Explorer showed it) but the window
icon was only loaded from an `icon.ico` NEXT TO the .exe, which a clean
build folder does not have -> blank page in the taskbar. The icon is now
also bundled (PromptForge.spec `datas`) and found via `sys._MEIPASS`.

    QT_QPA_PLATFORM=offscreen python -m unittest tests.test_app_icon_session64 -v
"""
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import unittest
from unittest.mock import patch

import main

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _touch(folder, name):
    path = os.path.join(folder, name)
    with open(path, "wb") as f:
        f.write(b"x")
    return path


class TestFindAppIconFile(unittest.TestCase):
    def setUp(self):
        self.exe_dir = tempfile.mkdtemp()
        self.bundle = tempfile.mkdtemp()
        self._patches = [
            patch.object(sys, "frozen", True, create=True),
            patch.object(sys, "executable", os.path.join(self.exe_dir, "PromptForge.exe")),
            patch.object(sys, "_MEIPASS", self.bundle, create=True),
        ]
        for p in self._patches:
            p.start()
            self.addCleanup(p.stop)

    def test_found_in_bundle_when_nothing_next_to_exe(self):
        ico = _touch(self.bundle, "icon.ico")
        self.assertEqual(main._find_app_icon_file(), ico)

    def test_file_next_to_exe_overrides_the_bundled_one(self):
        _touch(self.bundle, "icon.ico")
        mine = _touch(self.exe_dir, "icon.ico")
        self.assertEqual(main._find_app_icon_file(), mine)

    def test_png_is_used_when_there_is_no_ico(self):
        png = _touch(self.bundle, "icon.png")
        self.assertEqual(main._find_app_icon_file(), png)

    def test_none_when_nothing_exists(self):
        self.assertIsNone(main._find_app_icon_file())


class TestNotFrozen(unittest.TestCase):
    def test_source_run_finds_the_repo_icon(self):
        self.assertTrue(main._find_app_icon_file().endswith("icon.ico"))


class TestSpecBundlesTheIcon(unittest.TestCase):
    def test_spec_adds_icon_to_datas(self):
        with open(os.path.join(ROOT, "PromptForge.spec"), encoding="utf-8") as f:
            spec = f.read()
        self.assertRegex(spec, r"\(ICON_PATH,\s*\"\.\"\)")
        self.assertTrue(os.path.exists(os.path.join(ROOT, "icon.ico")))


if __name__ == "__main__":
    unittest.main()
