"""Session 68 — the Guide documents Models in all four languages.

Session 75 rewrote the section (then titled "LoRA models") as "Models":
presets with files, Steps / CFG, Sampler / Scheduler and the text-encoder
type; the LoRA list source; the Sampling card; the History record; export
/ import. This module keeps the original structural checks and verifies
the rewritten UI strings. The S75-specific content anchors live in
`test_guide_content_session75.py`.

Pure data, no Qt.

Run:  python -m unittest tests.test_guide_content_session68 -v
"""
import unittest

from backend.guide_content import GUIDE_CONTENT, GUIDE_SECTION_ORDER

SECTION = "lora_models"

# UI strings that must match the real widgets / dialogs verbatim.
# Whitespace is normalised before checking, because the Guide wraps lines.
UI_STRINGS = [
    "Models", "Active model:", "New model name", "+ Add model", "Model:",
    "Workflow default", "Assign…", "LoRA list:", "Same as Default",
    "Missing LoRA for model", "Missing model file", "Added LoRA models",
    "Check LoRA dependencies", "Find candidates", "Generate in ComfyUI",
    "Sampling", "[A]", "[M]",
]
# Content anchors per language: 99 models, no fallback, variation rule,
# deletion asks, id matching on import, older builds.
ANCHORS = {
    "en": ["at most 99", "NO LoRA", "never falls back", "otherwise the parent",
           "asks first", "internal id", "Older versions", "Anima 2.9b"],
    "ru": ["до 99", "НЕ добавляет", "никогда не подставляет",
           "иначе LoRA родителя", "сначала спросит", "внутреннему id",
           "Старые версии", "Anima 2.9b"],
    "zh": ["最多可添加 99 个", "不会添加任何 LoRA", "绝不会回退", "否则用父角色",
           "会先询问", "内部 id", "旧版本", "Anima 2.9b"],
    "ja": ["最大 99 つ", "LoRA は追加されません", "代替することは決してありません",
           "なければ親の", "先に確認", "内部 id", "古いバージョン", "Anima 2.9b"],
}


def flat(text):
    """One-line form of a wrapped Guide paragraph."""
    return " ".join(text.split())


class LoraModelsGuideTests(unittest.TestCase):
    def test_section_is_registered_after_lora_manager(self):
        order = GUIDE_SECTION_ORDER
        self.assertIn(SECTION, order)
        self.assertEqual(order.index(SECTION), order.index("lora_manager") + 1)

    def test_all_four_languages_have_a_real_section(self):
        for code in ("en", "ru", "zh", "ja"):
            title, body = GUIDE_CONTENT[code][SECTION]
            self.assertTrue(title.strip())
            self.assertFalse(body.startswith("["), f"{code!r} is a placeholder")
            self.assertGreater(len(body), 1000, f"{code!r} looks truncated")

    def test_non_english_is_not_a_copy_of_english(self):
        en = GUIDE_CONTENT["en"][SECTION][1]
        for code in ("ru", "zh", "ja"):
            self.assertNotEqual(GUIDE_CONTENT[code][SECTION][1], en)

    def test_ui_strings_are_kept_verbatim(self):
        for code in ("en", "ru", "zh", "ja"):
            body = flat(GUIDE_CONTENT[code][SECTION][1])
            for s in UI_STRINGS:
                self.assertIn(flat(s), body,
                              f"{code!r} guide lost UI string {s!r}")

    def test_content_anchors(self):
        for code, anchors in ANCHORS.items():
            body = flat(GUIDE_CONTENT[code][SECTION][1])
            for anchor in anchors:
                self.assertIn(anchor, body,
                              f"{code!r} guide lost {anchor!r}")

    def test_removed_default_name_setting_is_not_documented(self):
        for code in ("en", "ru", "zh", "ja"):
            body = flat(GUIDE_CONTENT[code][SECTION][1])
            self.assertNotIn("Default model is called:", body)

    def test_existing_lora_manager_section_untouched(self):
        for code in ("en", "ru", "zh", "ja"):
            self.assertIn("[A]", GUIDE_CONTENT[code]["lora_manager"][1])


if __name__ == "__main__":
    unittest.main()
