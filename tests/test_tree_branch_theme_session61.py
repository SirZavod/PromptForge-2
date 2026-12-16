"""Session 61 — the Library tree's expander arrow follows the theme palette.

Run:  QT_QPA_PLATFORM=offscreen python -m unittest tests.test_tree_branch_theme_session61 -v
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import re
import unittest

from PyQt6.QtGui import QImage

from backend.constants import THEMES
from ui.theme import build_qss


class BranchArrowTests(unittest.TestCase):
    def test_every_theme_emits_branch_images_that_exist(self):
        for name in THEMES:
            qss = build_qss(name)
            urls = re.findall(r"QTreeWidget::branch:has-children:(?:closed|open) \{ image: url\(([^)]+)\)", qss)
            self.assertEqual(len(urls), 2, name)
            for url in urls:
                self.assertTrue(os.path.exists(url), f"{name}: {url}")

    def test_arrow_uses_the_theme_text_color(self):
        for name in ("dark", "light"):
            qss = build_qss(name)
            url = re.search(r"branch:has-children:closed \{ image: url\(([^)]+)\)", qss).group(1)
            img = QImage(url)
            self.assertFalse(img.isNull())
            want = THEMES[name]["fg"].lstrip("#").lower()
            found = {f"{img.pixelColor(x, y).red():02x}{img.pixelColor(x, y).green():02x}{img.pixelColor(x, y).blue():02x}"
                     for x in range(img.width()) for y in range(img.height())
                     if img.pixelColor(x, y).alpha() > 200}
            self.assertIn(want, found, name)

    def test_selected_row_stays_continuous_across_the_branch_area(self):
        self.assertIn("QTreeWidget::branch:selected", build_qss("dark"))

    def test_dark_and_light_arrows_differ(self):
        d = re.search(r"closed \{ image: url\(([^)]+)\)", build_qss("dark")).group(1)
        l = re.search(r"closed \{ image: url\(([^)]+)\)", build_qss("light")).group(1)
        self.assertNotEqual(d, l)


if __name__ == "__main__":
    unittest.main()
