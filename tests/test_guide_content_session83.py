"""Session 83/84 — the Guide's "LLM servers" section, in all four
hand-written languages.

Pure data, no Qt. This is the release documentation for Enhance, so the
contract is deliberately about *facts a user needs*, not exact wording:

- the section exists in en / ru / zh / ja, is real text (not a pending
  placeholder) and sits right after "Models" in the nav order;
- setup names LM Studio, Ollama and OpenAI-compatible servers, the model,
  "Enable Enhance" and "Test connection";
- the three built-in modes and when to use them are listed;
- custom modes say built-ins can only be duplicated, and an import is
  never activated automatically;
- VRAM is explained: TTL, unload before "Generate in ComfyUI", the
  generic backend managing its own memory, and Enhance being unavailable
  while a ComfyUI job runs;
- markers are LLM-only, never reach Positive/ComfyUI, and Verify can
  trigger Keep / Discard;
- the Appendix C system-prompt rules, Max tokens and the 10-run test are
  present;
- the older-build caveat names `_llm_settings.json` and `llm_modes/`;
- the Settings section points at the LLM page for markers and Verify;
- the text is plain (no Markdown `**bold**`, since the Guide is a
  QPlainTextEdit) and never claims bracket weight/emphasis.

Run:  python -m unittest tests.test_guide_content_session83 -v
"""
import unittest

from backend.guide_content import (
    GUIDE_CONTENT,
    GUIDE_LANGUAGES,
    GUIDE_SECTION_ORDER,
)

SECTION = "lm_studio"

# UI labels stay in English in every translation on purpose (they are
# what the user sees in the tab), so they are shared anchors.
COMMON_ANCHORS = [
    "LM Studio",
    "Ollama",
    "OpenAI",
    "Enable Enhance",
    "Test connection",
    "Disable thinking",
    "num_ctx",
    "Danbooru Tags Strict",
    "Non-Strict",
    "Prose",
    "Undo",
    "in ComfyUI",
    "TTL",
    "VRAM",
    "system prompt",
    "Max tokens",
    "Verify",
    "Duplicate",
    "Export",
    "Import",
    "_llm_settings.json",
    "llm_modes",
]

LOCAL_ANCHORS = {
    "en": ["Markers", "Writing your own system prompt", "keep the result",
           "discard it", "Older builds", "unload"],
    "ru": ["Маркеры", "написать", "оставить результат", "отменить",
           "Старые сборки", "выгрузить"],
    "zh": ["标记", "编写", "保留", "丢弃", "旧版本", "卸载"],
    "ja": ["マーカー", "書く", "残す", "破棄", "古いビルド", "アンロード"],
}

WEIGHT_TERMS = {
    "en": ["weight", "emphasis", "stronger"],
    "ru": ["вес", "акцент", "усилива"],
    "zh": ["权重", "强调", "加强"],
    "ja": ["重み", "強調", "強く"],
}


class LmStudioGuideTests(unittest.TestCase):
    def test_all_four_hand_written_languages_have_the_section(self):
        for code in ("en", "ru", "zh", "ja"):
            self.assertIn(code, GUIDE_LANGUAGES)
            self.assertIn(SECTION, GUIDE_CONTENT[code])

    def test_section_is_placed_right_after_models_in_the_nav(self):
        self.assertIn(SECTION, GUIDE_SECTION_ORDER)
        index = GUIDE_SECTION_ORDER.index(SECTION)
        self.assertEqual(GUIDE_SECTION_ORDER[index - 1], "lora_models")

    def test_section_is_real_text_not_a_pending_placeholder(self):
        for code in ("en", "ru", "zh", "ja"):
            title, body = GUIDE_CONTENT[code][SECTION]
            self.assertEqual(title, "LLM servers")
            self.assertFalse(body.startswith("["),
                             f"{code!r} LLM section is a placeholder")
            self.assertGreater(len(body), 1500,
                               f"{code!r} LLM section looks truncated")

    def test_section_documents_setup_modes_vram_markers_and_rules(self):
        for code in ("en", "ru", "zh", "ja"):
            body = GUIDE_CONTENT[code][SECTION][1]
            for anchor in COMMON_ANCHORS + LOCAL_ANCHORS[code]:
                self.assertIn(anchor, body,
                              f"{code!r} guide lost {anchor!r}")

    def test_section_does_not_claim_weight_semantics(self):
        for code, terms in WEIGHT_TERMS.items():
            body = GUIDE_CONTENT[code][SECTION][1].lower()
            for term in terms:
                self.assertNotIn(term.lower(), body,
                                 f"{code!r} guide implies weight with {term!r}")

    def test_section_is_plain_text_without_markdown_bold(self):
        for code in ("en", "ru", "zh", "ja"):
            body = GUIDE_CONTENT[code][SECTION][1]
            self.assertNotIn("**", body,
                             f"{code!r} LLM section uses Markdown bold")

    def test_settings_section_points_at_the_llm_page_for_markers(self):
        for code in ("en", "ru", "zh", "ja"):
            body = GUIDE_CONTENT[code]["settings"][1]
            self.assertIn("LLM", body, f"{code!r} settings lost the LLM page")
            self.assertIn("Verify", body, f"{code!r} settings lost Verify")
            self.assertNotIn("**", body,
                             f"{code!r} settings section uses Markdown bold")


if __name__ == "__main__":
    unittest.main()
