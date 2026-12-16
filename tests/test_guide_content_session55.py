"""Session 55 / 83 — the Guide's Settings section documents the wrapper.

Pure data, no Qt. The wrapper is a Settings-page feature, so the only
user-facing documentation is `GUIDE_CONTENT[lang]["settings"]`.

Contract (S83 rewrote the section from one multi-character wrapper to
the per-scope wrapper rows):
- all four hand-written languages explain the optional wrapper;
- "Add wrapper" and the category scopes are named;
- the character scopes explain Always vs Multiple (default);
- Custom templates are explicitly unaffected;
- a row is active only with a prefix or suffix;
- nobody claims bracket-weight/emphasis semantics (it is grouping only).

Run:  python -m unittest tests.test_guide_content_session55 -v
"""
import unittest

from backend.guide_content import GUIDE_CONTENT, GUIDE_LANGUAGES

SECTION = "settings"

ANCHORS = {
    "en": ["Prompt assembly", "off by default", "Add wrapper",
           "Character + Outfit", "Always", "Multiple",
           "template path is not affected"],
    "ru": ["Сборка промпта", "по умолчанию их нет", "Add wrapper",
           "Character + Outfit", "Always", "Multiple", "Custom-шаблона"],
    "zh": ["提示词组装", "默认关闭", "Add wrapper",
           "Character + Outfit", "Always", "Multiple", "Custom 模板"],
    "ja": ["プロンプトの組み立て", "既定ではオフ", "Add wrapper",
           "Character + Outfit", "Always", "Multiple", "Custom テンプレート"],
}

# Bracket-weight folklore must not sneak back in: the wrapper only
# groups text, it does not promise emphasis.
WEIGHT_TERMS = {
    "en": ["weight", "emphasis", "stronger"],
    "ru": ["вес", "акцент", "усилива"],
    "zh": ["权重", "强调", "加强"],
    "ja": ["重み", "強調", "強く"],
}


class SettingsSectionWrapperTests(unittest.TestCase):
    def test_all_four_hand_written_languages_have_the_section(self):
        for code in ("en", "ru", "zh", "ja"):
            self.assertIn(code, GUIDE_LANGUAGES)
            self.assertIn(SECTION, GUIDE_CONTENT[code])

    def test_section_explains_the_wrapper(self):
        for code, anchors in ANCHORS.items():
            body = GUIDE_CONTENT[code][SECTION][1]
            for anchor in anchors:
                self.assertIn(anchor, body, f"{code!r} guide lost {anchor!r}")

    def test_section_does_not_claim_weight_semantics(self):
        for code, terms in WEIGHT_TERMS.items():
            body = GUIDE_CONTENT[code][SECTION][1].lower()
            for term in terms:
                self.assertNotIn(term.lower(), body,
                                 f"{code!r} guide implies weight with {term!r}")

    def test_section_is_not_truncated(self):
        for code in ("en", "ru", "zh", "ja"):
            title, body = GUIDE_CONTENT[code][SECTION]
            self.assertTrue(title.strip())
            # CJK sections are denser per character; 400 is the floor.
            self.assertGreater(len(body), 400, f"{code!r} section looks truncated")


if __name__ == "__main__":
    unittest.main()
