"""Session 63 tests: attaching an image to a character VARIATION.

Bug: the Name field of a variation holds its display label, and
`handle_image_drop` used that text as the file name, so the picture was
stored as "<label>.png" and never found again for `<Parent>__V<n>`.

Run headless with:
    QT_QPA_PLATFORM=offscreen python -m unittest tests.test_variation_image_session63 -v
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import unittest

from PIL import Image

from backend.file_manager import find_library_image
from tests.test_library_variations_session59 import LibraryVariationCase, _touch


class TestVariationImageAttach(LibraryVariationCase):
    def make_png(self, name="src.png", color=(200, 30, 30)):
        path = os.path.join(self.data_dir, name)
        Image.new("RGB", (32, 32), color).save(path)
        return path

    def test_image_is_stored_under_the_real_variation_name(self):
        v = self.make_variation(label="Red")
        self.select(v)
        self.tab.handle_image_drop(self.make_png())
        self.assertIsNotNone(find_library_image(self.data_dir, "characters", v))

    def test_no_phantom_image_under_the_label(self):
        v = self.make_variation(label="Red")
        self.select(v)
        self.tab.handle_image_drop(self.make_png())
        self.assertIsNone(find_library_image(self.data_dir, "characters", "Red"))

    def test_image_survives_reselecting_the_variation(self):
        v = self.make_variation(label="Red")
        self.select(v)
        self.tab.handle_image_drop(self.make_png())
        self.select("Bob")
        self.select(v)
        self.assertIsNotNone(find_library_image(self.data_dir, "characters", v))

    def test_same_label_on_two_parents_does_not_collide(self):
        va = self.make_variation("Alice", label="Red")
        vb = self.make_variation("Bob", label="Red")
        self.select(va)
        self.tab.handle_image_drop(self.make_png("a.png", (255, 0, 0)))
        self.select(vb)
        self.tab.handle_image_drop(self.make_png("b.png", (0, 0, 255)))
        pa = find_library_image(self.data_dir, "characters", va)
        pb = find_library_image(self.data_dir, "characters", vb)
        self.assertTrue(pa and pb and pa != pb)

    def test_parent_image_is_not_affected(self):
        v = self.make_variation(label="Red")
        self.select("Alice")
        self.tab.handle_image_drop(self.make_png())
        self.assertIsNotNone(find_library_image(self.data_dir, "characters", "Alice"))
        self.assertIsNone(find_library_image(self.data_dir, "characters", v))

    def test_ordinary_character_still_uses_its_name_field(self):
        self.select("Bob")
        self.tab.handle_image_drop(self.make_png())
        self.assertIsNotNone(find_library_image(self.data_dir, "characters", "Bob"))


if __name__ == "__main__":
    unittest.main()
