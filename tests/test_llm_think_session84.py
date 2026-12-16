"""Session 84 — per-model thinking switch storage (D60).

Pure data, no Qt and no network: `_llm_settings.json` keeps a
`think_profiles` record keyed by backend and model. A missing entry means
"send no think field", which is the safe default for older Ollama
versions.

Run:
    python -m pytest tests/test_llm_think_session84.py -q
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.constants import (
    LLM_BACKEND_LMSTUDIO,
    LLM_BACKEND_OLLAMA,
    LLM_SETTING_THINK_PROFILES,
    LLM_SETTINGS_FILE_NAME,
)
from backend.llm_settings import (
    load_llm_settings,
    save_llm_settings,
    save_think_disabled,
    think_disabled,
)


class ThinkProfileTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = os.path.join(self._tmp.name, LLM_SETTINGS_FILE_NAME)

    def test_default_record_is_empty(self):
        settings = load_llm_settings(self.path)
        self.assertEqual(settings.get(LLM_SETTING_THINK_PROFILES), {})
        self.assertFalse(think_disabled(settings, LLM_BACKEND_OLLAMA, "m"))

    def test_save_and_clear_one_model(self):
        save_think_disabled(self.path, LLM_BACKEND_OLLAMA, "gemma3:4b", True)
        settings = load_llm_settings(self.path)
        self.assertTrue(
            think_disabled(settings, LLM_BACKEND_OLLAMA, "gemma3:4b"))
        self.assertFalse(
            think_disabled(settings, LLM_BACKEND_OLLAMA, "other"))
        self.assertFalse(
            think_disabled(settings, LLM_BACKEND_LMSTUDIO, "gemma3:4b"))

        save_think_disabled(self.path, LLM_BACKEND_OLLAMA, "gemma3:4b", False)
        settings = load_llm_settings(self.path)
        self.assertFalse(
            think_disabled(settings, LLM_BACKEND_OLLAMA, "gemma3:4b"))
        self.assertEqual(settings.get(LLM_SETTING_THINK_PROFILES), {})

    def test_backends_do_not_collide(self):
        save_think_disabled(self.path, LLM_BACKEND_OLLAMA, "same", True)
        save_think_disabled(self.path, LLM_BACKEND_LMSTUDIO, "same", False)
        settings = load_llm_settings(self.path)
        self.assertTrue(think_disabled(settings, LLM_BACKEND_OLLAMA, "same"))
        self.assertFalse(
            think_disabled(settings, LLM_BACKEND_LMSTUDIO, "same"))

    def test_garbage_is_read_as_no_switch(self):
        save_llm_settings(self.path, {
            LLM_SETTING_THINK_PROFILES: {
                LLM_BACKEND_OLLAMA: {"ok": True, "bad": "yes", "n": 1},
                "broken": "not-a-dict",
                5: {"x": True},
            },
        })
        settings = load_llm_settings(self.path)
        self.assertTrue(think_disabled(settings, LLM_BACKEND_OLLAMA, "ok"))
        self.assertFalse(think_disabled(settings, LLM_BACKEND_OLLAMA, "bad"))
        self.assertFalse(think_disabled(settings, LLM_BACKEND_OLLAMA, "n"))
        self.assertFalse(think_disabled(settings, "broken", "x"))

    def test_blank_backend_or_model_is_ignored(self):
        before = load_llm_settings(self.path)
        after = save_think_disabled(self.path, "", "m", True)
        self.assertEqual(after, before)
        after = save_think_disabled(self.path, LLM_BACKEND_OLLAMA, "  ", True)
        self.assertEqual(after, before)


if __name__ == "__main__":
    unittest.main()
