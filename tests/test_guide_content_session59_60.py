"""Sessions 59/60 — the Library guide section explains character variations
in all four hand-written languages. Pure data, no Qt.

Run:  python -m unittest tests.test_guide_content_session59_60 -v
"""
import unittest

from backend.guide_content import GUIDE_CONTENT

ANCHORS = {
    "en": ["Add variation…", "COPY", "Variant:", "__V<n>"],
    "ru": ["Add variation…", "КОПИЯ", "Variant:", "__V<n>"],
    "zh": ["Add variation…", "副本", "Variant:", "__V<n>"],
    "ja": ["Add variation…", "コピー", "Variant:", "__V<n>"],
}


class VariationGuideTests(unittest.TestCase):
    def test_library_section_covers_variations_in_every_language(self):
        for code, anchors in ANCHORS.items():
            body = GUIDE_CONTENT[code]["library"][1]
            for anchor in anchors:
                self.assertIn(anchor, body, f"{code!r} guide lost {anchor!r}")

    def test_existing_alias_text_is_still_there(self):
        for code in ANCHORS:
            self.assertIn("Character_Canon_N", GUIDE_CONTENT[code]["library"][1])


if __name__ == "__main__":
    unittest.main()
