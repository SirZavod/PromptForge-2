"""Session 75 — the Guide's "Models" section in all four languages.

S75 item 1: the `lora_models` section is rewritten as "Models" and is the
only place where the S73-extra fields (text-encoder type, Sampler,
Scheduler) are described. It also has to name the History record (S74),
the Sampling card, the node-pack version note and the GGUF caveat.

The structural checks and the UI-string verbatim checks stay in
`test_guide_content_session68.py`; this module owns the S75 content.

Pure data, no Qt.

Run:  python -m unittest tests.test_guide_content_session75 -v
"""
import unittest

from backend.guide_content import GUIDE_CONTENT

SECTION = "lora_models"

TITLES = {
    "en": "Models",
    "ru": "Модели",
    "zh": "模型",
    "ja": "モデル",
}

# Shared tokens every language must contain: the S73-extra fields, the
# History record and the node-pack version requirement.
SHARED = ["Sampler", "Scheduler", "Steps", "CFG", "VAE", "1.2.0", "GGUF",
          "Text encoder type"]

# The History paragraph is translated, so each language names it its own way.
HISTORY = {
    "en": "History.",
    "ru": "История.",
    "zh": "历史。",
    "ja": "履歴。",
}


def flat(text):
    return " ".join(text.split())


class ModelsGuideSession75Tests(unittest.TestCase):
    def test_section_is_titled_models(self):
        for code, title in TITLES.items():
            self.assertEqual(GUIDE_CONTENT[code][SECTION][0], title)

    def test_s73_extra_fields_are_described(self):
        for code in ("en", "ru", "zh", "ja"):
            body = flat(GUIDE_CONTENT[code][SECTION][1])
            for token in SHARED:
                self.assertIn(token, body,
                              f"{code!r} Models section lost {token!r}")

    def test_history_record_is_described(self):
        for code, marker in HISTORY.items():
            body = flat(GUIDE_CONTENT[code][SECTION][1])
            self.assertIn(marker, body)
            self.assertIn("Model:", body)

    def test_sampling_card_and_workflow_default_are_described(self):
        for code in ("en", "ru", "zh", "ja"):
            body = flat(GUIDE_CONTENT[code][SECTION][1])
            self.assertIn("Sampling", body)
            self.assertIn("Workflow default", body)
            self.assertIn("From workflow", body)

    def test_list_source_rules_are_described(self):
        for code in ("en", "ru", "zh", "ja"):
            body = flat(GUIDE_CONTENT[code][SECTION][1])
            for token in ("Own", "Same as Default", "LoRA list:"):
                self.assertIn(token, body)

    def test_default_cannot_be_renamed(self):
        markers = {
            "en": "cannot be renamed",
            "ru": "не переименовывается",
            "zh": "不能重命名",
            "ja": "名前は変更できません",
        }
        for code, marker in markers.items():
            self.assertIn(marker, flat(GUIDE_CONTENT[code][SECTION][1]))

    def test_node_pack_note_and_gguf_caveat(self):
        for code in ("en", "ru", "zh", "ja"):
            body = flat(GUIDE_CONTENT[code][SECTION][1])
            self.assertIn(
                "Update the PromptForge node pack to 1.2.0 or newer", body)
            self.assertIn("GGUF", body)

    def test_section_is_still_substantial(self):
        # CJK is denser than English: 3k characters is already a long
        # section there, while en / ru / ja stay well above 4k.
        for code in ("en", "ru", "zh", "ja"):
            body = GUIDE_CONTENT[code][SECTION][1]
            self.assertGreater(len(body), 3000, f"{code!r} looks truncated")


if __name__ == "__main__":
    unittest.main()
