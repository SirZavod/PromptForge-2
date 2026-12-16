"""Session 81 tests: Builder Enhance / Undo / mode selector (D50-D53).

A scripted backend stands in for LM Studio; the worker itself is covered
by `test_llm_worker_session81.py`. These tests check the UI contract:
which text is sent, what is applied, button/Undo state after every path,
the Keep / Discard dialog and the non-blocking warnings.

Run headless with:
    QT_QPA_PLATFORM=offscreen python -m pytest tests/test_builder_enhance_session81.py -q
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from PyQt6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QPushButton,
)

from backend.constants import (
    CATEGORIES,
    LLM_BUILTIN_MODE_IDS,
    LLM_ERROR_CANCELLED,
    LLM_ERROR_CONNECTION,
    LLM_MODE_ID,
    LLM_MODE_MARKERS,
    LLM_MODE_MAX_TOKENS,
    LLM_MODE_NAME,
    LLM_MODE_SYSTEM_PROMPT,
    LLM_SETTING_ACTIVE_MODE,
    LLM_SETTING_BACKEND,
    LLM_SETTING_ENABLED,
    LLM_SETTING_HOST,
    LLM_SETTING_MODEL,
    LLM_SETTING_PORT,
    LLM_SETTING_THINK_PROFILES,
    LLM_SETTINGS_FILE_NAME,
    PIPELINE_MODE_I2I,
    THEMES,
)
from backend.file_manager import init_folders
from backend.llm_builtin_modes import get_builtin_mode
from backend.llm_client import LLMError
from backend.llm_modes import load_all_modes, new_user_mode, save_user_mode
from backend.llm_settings import load_llm_settings, save_llm_settings
from ui.dialogs import themed_message_box
from ui.tabs.builder_tab import BuilderTab

_keepalive = []


def _touch(data_dir, category, name, content):
    with open(os.path.join(data_dir, category, f"{name}.txt"), "w",
              encoding="utf-8") as handle:
        handle.write(content)


class ScriptedBackend:
    """A stand-in LLMBackend: records calls, returns or raises on cue."""

    def __init__(self, answer="enhanced answer", error=None, gate=None):
        self.answer = answer
        self.error = error
        self.gate = gate
        self.calls = []

    def chat(self, system, user, model, params=None, ttl=None, timeout=None,
             cancel_event=None, think=None):
        self.calls.append({
            "system": system, "user": user, "model": model,
            "params": dict(params or {}), "ttl": ttl, "timeout": timeout,
            "think": think,
        })
        if self.gate is not None:
            while not self.gate.is_set():
                if cancel_event is not None and cancel_event.is_set():
                    raise LLMError(LLM_ERROR_CANCELLED)
                time.sleep(0.01)
        if self.error is not None:
            raise self.error
        return self.answer


class FakeCapabilities:
    def __init__(self, supports_think_switch=False):
        self.can_list = True
        self.can_unload = True
        self.supports_ttl = True
        self.supports_think_switch = supports_think_switch
        self.sampling_fields = ()
        self.note = ""


class ThinkScriptedBackend(ScriptedBackend):
    def __init__(self, supports_think_switch=True, **kwargs):
        super().__init__(**kwargs)
        self.capabilities = FakeCapabilities(supports_think_switch)


class BuilderEnhanceCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = self._tmp.name
        init_folders(self.data_dir, CATEGORIES)
        _touch(self.data_dir, "styles", "Cinematic", "cinematic lighting")
        _touch(self.data_dir, "characters", "Alice", "red hair")

        self.settings_path = os.path.join(self.data_dir, LLM_SETTINGS_FILE_NAME)
        save_llm_settings(self.settings_path, {
            LLM_SETTING_ENABLED: True,
            LLM_SETTING_BACKEND: "lmstudio",
            LLM_SETTING_HOST: "127.0.0.1",
            LLM_SETTING_PORT: 1234,
            LLM_SETTING_MODEL: "test-model",
        })

        self.warnings = []
        self.keep_answer = False
        # Captured before the stub below replaces it, so the dialog test
        # can exercise the real `keep_discard` helper.
        self._real_keep_discard = themed_message_box.keep_discard
        self._patches = [
            patch.object(themed_message_box, "information",
                         lambda *a, **k: None),
            patch.object(themed_message_box, "critical",
                         lambda *a, **k: None),
            patch.object(themed_message_box, "warning",
                         lambda _p, _t, text, *a, **k:
                         self.warnings.append(text)),
            patch.object(themed_message_box, "keep_discard",
                         lambda *a, **k: self.keep_answer),
        ]
        for item in self._patches:
            item.start()

        self.backend = ScriptedBackend()
        self.builder = BuilderTab(
            self.data_dir, THEMES["dark"], {},
            os.path.join(self.data_dir, "_settings.json"))
        self.builder._llm_backend_factory = lambda _settings: self.backend
        _keepalive.append(self.builder)

    def tearDown(self):
        self.builder.shutdown_llm_worker(1000)
        for item in self._patches:
            item.stop()
        self._tmp.cleanup()

    # ----------------------------------------------------------- helpers --
    def add_mode(self, name, *, markers=None, system_prompt="SYS",
                 max_tokens=500):
        mode = new_user_mode(
            name,
            existing_ids={m[LLM_MODE_ID]
                          for m in load_all_modes(self.data_dir)})
        mode[LLM_MODE_SYSTEM_PROMPT] = system_prompt
        mode[LLM_MODE_MAX_TOKENS] = max_tokens
        if markers is not None:
            mode[LLM_MODE_MARKERS] = markers
        return save_user_mode(self.data_dir, mode)

    def set_active_mode(self, mode_id):
        save_llm_settings(self.settings_path,
                          {LLM_SETTING_ACTIVE_MODE: mode_id})
        self.builder.refresh_llm_state()

    def wait_until(self, predicate, timeout=5.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.app.processEvents()
            if predicate():
                return True
            time.sleep(0.005)
        self.app.processEvents()
        return predicate()

    def wait_llm(self, timeout=5.0):
        return self.wait_until(
            lambda: self.builder._llm_worker is None
            and not self.builder._llm_retired, timeout)

    def generate_standard(self):
        self.builder.combo_template_category.setCurrentText("Standard")
        self.builder.combo_style.set_value("Cinematic")
        self.builder._generate_standard_prompt()
        return self.builder.txt_output.toPlainText()

    def enhance(self, text=None):
        if text is not None:
            self.builder.txt_output.setPlainText(text)
        self.builder.enhance_prompt()
        self.assertTrue(self.wait_llm(), "the worker did not finish")


class TestControlsAndMode(BuilderEnhanceCase):
    def test_row_is_hidden_when_the_feature_is_off(self):
        save_llm_settings(self.settings_path, {LLM_SETTING_ENABLED: False})
        self.builder.refresh_llm_state()
        self.assertTrue(self.builder._llm_controls.isHidden())

    def test_row_is_visible_and_lists_builtins_first_when_enabled(self):
        self.builder.refresh_llm_state()
        self.assertFalse(self.builder._llm_controls.isHidden())
        shown = [self.builder.combo_llm_mode.itemText(i)
                 for i in range(self.builder.combo_llm_mode.count())]
        self.assertEqual(shown[:3], [
            get_builtin_mode(mode_id)[LLM_MODE_NAME]
            for mode_id in LLM_BUILTIN_MODE_IDS])

    def test_mode_selection_is_persisted_and_signalled(self):
        captured = []
        self.builder.llm_mode_changed.connect(captured.append)
        self.builder.combo_llm_mode.setCurrentIndex(1)
        wanted = LLM_BUILTIN_MODE_IDS[1]
        self.assertEqual(
            load_llm_settings(self.settings_path)[LLM_SETTING_ACTIVE_MODE],
            wanted)
        self.assertEqual(captured, [wanted])

    def test_no_model_shows_a_warning_and_starts_nothing(self):
        save_llm_settings(self.settings_path, {LLM_SETTING_MODEL: ""})
        self.builder.refresh_llm_state()
        self.enhance("hand typed")
        self.assertTrue(self.warnings)
        self.assertIn("Pick a model", self.warnings[-1])
        self.assertIsNone(self.builder._llm_worker)

    def test_enhance_does_nothing_when_the_feature_is_off(self):
        save_llm_settings(self.settings_path, {LLM_SETTING_ENABLED: False})
        self.builder.refresh_llm_state()
        self.builder.txt_output.setPlainText("hand typed")
        self.builder.enhance_prompt()
        self.assertEqual(self.backend.calls, [])
        self.assertIsNone(self.builder._llm_worker)


class TestPlainTextPath(BuilderEnhanceCase):
    def test_hand_typed_text_is_sent_exactly_and_applied(self):
        self.enhance("hand typed prompt")
        call = self.backend.calls[0]
        self.assertEqual(call["user"], "hand typed prompt")
        self.assertEqual(call["model"], "test-model")
        self.assertEqual(self.builder.txt_output.toPlainText(),
                         "enhanced answer")
        self.assertTrue(self.builder.btn_undo.isEnabled())
        self.assertIn("Enhanced with", self.builder.lbl_llm_status.text())

    def test_generate_status_line_is_not_touched(self):
        self.builder._finalize_generated_prompt("fresh prompt")
        before = self.builder.lbl_copy_status.text()
        self.assertIn("Prompt generated", before)
        self.enhance("hand typed")
        self.assertEqual(self.builder.lbl_copy_status.text(), before)

    def test_enhancing_twice_reuses_the_original_source(self):
        self.enhance("original")
        self.enhance()
        self.assertEqual(len(self.backend.calls), 2)
        self.assertEqual(self.backend.calls[1]["user"], "original")

    def test_a_hand_edit_after_enhance_becomes_the_new_source(self):
        self.enhance("original")
        self.builder.txt_output.setPlainText("edited by hand")
        self.enhance()
        self.assertEqual(self.backend.calls[1]["user"], "edited by hand")
        self.builder.undo_enhance()
        self.assertEqual(self.builder.txt_output.toPlainText(), "edited by hand")

    def test_enhance_does_not_touch_the_clipboard(self):
        clipboard = QApplication.clipboard()
        clipboard.setText("clipboard sentinel")
        self.enhance("hand typed")
        self.assertEqual(clipboard.text(), "clipboard sentinel")

    def test_undo_restores_the_source_and_disables_itself(self):
        self.enhance("original")
        self.builder.undo_enhance()
        self.assertEqual(self.builder.txt_output.toPlainText(), "original")
        self.assertFalse(self.builder.btn_undo.isEnabled())

    def test_generate_clears_the_undo_state(self):
        self.enhance("original")
        self.assertTrue(self.builder.btn_undo.isEnabled())
        self.builder._finalize_generated_prompt("fresh prompt")
        self.assertFalse(self.builder.btn_undo.isEnabled())
        self.assertFalse(self.builder._llm_enhance.can_undo)


class TestLlmViewPath(BuilderEnhanceCase):
    def test_generated_text_is_sent_as_the_marked_view(self):
        mode = self.add_mode("Marker mode", markers=[
            {"scope": "style", "prefix": "[STYLE]", "suffix": "[/STYLE]",
             "verify": False},
        ])
        self.set_active_mode(mode[LLM_MODE_ID])
        generated = self.generate_standard()
        self.assertEqual(generated, "cinematic lighting")
        self.backend.answer = "[STYLE]cinematic, dramatic[/STYLE]"
        self.enhance()
        self.assertEqual(self.backend.calls[0]["user"],
                         "[STYLE]cinematic lighting[/STYLE]")
        self.assertEqual(self.builder.txt_output.toPlainText(),
                         "cinematic, dramatic")
        self.builder.undo_enhance()
        self.assertEqual(self.builder.txt_output.toPlainText(), generated)

    def test_custom_template_sends_plain_text_even_when_unchanged(self):
        mode = self.add_mode("Marker mode", markers=[
            {"scope": "style", "prefix": "[STYLE]", "suffix": "[/STYLE]",
             "verify": False},
        ])
        self.set_active_mode(mode[LLM_MODE_ID])
        self.builder._llm_enhance.note_generated("same text")
        self.builder.combo_template_category.setCurrentText("Custom")
        self.enhance("same text")
        self.assertEqual(self.backend.calls[0]["user"], "same text")

    def test_i2i_sends_plain_text_even_when_unchanged(self):
        self.builder._llm_enhance.note_generated("same text")
        self.builder.pipeline_mode = PIPELINE_MODE_I2I
        self.enhance("same text")
        self.assertEqual(self.backend.calls[0]["user"], "same text")

    def test_marker_is_stripped_and_a_leftover_core_warns(self):
        mode = self.add_mode("Marker mode", markers=[
            {"scope": "style", "prefix": "[STYLE]", "suffix": "[/STYLE]",
             "verify": False},
        ])
        self.set_active_mode(mode[LLM_MODE_ID])
        self.generate_standard()
        self.backend.answer = "STYLE cinematic"
        self.enhance()
        self.assertEqual(self.builder.txt_output.toPlainText(),
                         "STYLE cinematic")
        self.assertIn("marker was left", self.builder.lbl_llm_status.text())

    def test_lost_wrapper_is_a_status_warning(self):
        self.builder.settings["prompt_wrappers"] = [
            {"scope": "character_outfit", "prefix": "(", "suffix": ")",
             "apply": "always"},
        ]
        self.builder.add_character_slot()
        slot = self.builder.active_characters[-1]
        slot["char_combo"].set_value("Alice")
        self.builder._on_who_changed(
            slot["char_combo"], slot["outfit_combo"],
            slot["variant_combo"], slot["variant_row"])
        generated = self.generate_standard()
        self.assertIn("(", generated)
        self.backend.answer = "cinematic lighting, red hair"
        self.enhance()
        self.assertIn("wrapper", self.builder.lbl_llm_status.text())


class TestLockedText(BuilderEnhanceCase):
    def locked_mode(self):
        mode = self.add_mode("Locked mode", markers=[
            {"scope": "style", "prefix": "[LOCK]", "suffix": "[/LOCK]",
             "verify": True},
        ])
        self.set_active_mode(mode[LLM_MODE_ID])
        self.generate_standard()
        return mode

    def test_discard_leaves_the_prompt_unchanged(self):
        self.locked_mode()
        self.keep_answer = False
        self.backend.answer = "[LOCK]changed text[/LOCK]"
        self.enhance()
        self.assertEqual(self.builder.txt_output.toPlainText(),
                         "cinematic lighting")
        self.assertIn("discarded", self.builder.lbl_llm_status.text())
        self.assertFalse(self.builder.btn_undo.isEnabled())

    def test_keep_applies_the_changed_result(self):
        self.locked_mode()
        self.keep_answer = True
        self.backend.answer = "[LOCK]changed text[/LOCK]"
        self.enhance()
        self.assertEqual(self.builder.txt_output.toPlainText(),
                         "changed text")
        self.assertTrue(self.builder.btn_undo.isEnabled())

    def test_a_matching_locked_block_needs_no_dialog(self):
        self.locked_mode()
        self.backend.answer = "[LOCK]cinematic lighting[/LOCK]"
        self.enhance()
        self.assertEqual(self.builder.txt_output.toPlainText(),
                         "cinematic lighting")
        self.assertTrue(self.builder.btn_undo.isEnabled())


class TestFailureAndCancel(BuilderEnhanceCase):
    def test_failure_shows_a_warning_and_resets_the_button(self):
        self.backend = ScriptedBackend(error=LLMError(LLM_ERROR_CONNECTION))
        self.builder._llm_backend_factory = lambda _settings: self.backend
        self.enhance("hand typed")
        self.assertTrue(self.warnings)
        self.assertIn("Could not reach", self.warnings[-1])
        self.assertEqual(self.builder.btn_enhance.text(), "✨ Enhance")
        self.assertTrue(self.builder.btn_enhance.isEnabled())

    def test_cancel_stops_the_request_and_resets_the_button(self):
        gate = threading.Event()
        self.backend = ScriptedBackend(gate=gate)
        self.builder._llm_backend_factory = lambda _settings: self.backend
        self.builder.txt_output.setPlainText("hand typed")
        self.builder.enhance_prompt()
        self.assertTrue(self.wait_until(
            lambda: self.builder._llm_worker is not None
            and self.builder._llm_worker.isRunning()))
        self.assertEqual(self.builder.btn_enhance.text(), "Cancel")
        self.builder.enhance_prompt()  # acts as Cancel
        self.assertTrue(self.wait_llm())
        gate.set()
        self.assertEqual(self.builder.lbl_llm_status.text(),
                         "Enhance cancelled.")
        self.assertEqual(self.builder.btn_enhance.text(), "✨ Enhance")
        self.assertTrue(self.builder.btn_enhance.isEnabled())

    def test_shutdown_stops_a_running_worker(self):
        gate = threading.Event()
        self.backend = ScriptedBackend(gate=gate)
        self.builder._llm_backend_factory = lambda _settings: self.backend
        self.builder.txt_output.setPlainText("hand typed")
        self.builder.enhance_prompt()
        self.assertTrue(self.wait_until(
            lambda: self.builder._llm_worker is not None
            and self.builder._llm_worker.isRunning()))
        self.builder.shutdown_llm_worker(2000)
        gate.set()
        self.assertIsNone(self.builder._llm_worker)
        self.assertEqual(self.builder._llm_retired, [])

    def test_mode_is_frozen_at_click_time(self):
        first = self.add_mode("Mode A", markers=[
            {"scope": "style", "prefix": "[A]", "suffix": "[/A]",
             "verify": False},
        ])
        second = self.add_mode("Mode B", markers=[
            {"scope": "style", "prefix": "[B]", "suffix": "[/B]",
             "verify": False},
        ])
        self.set_active_mode(first[LLM_MODE_ID])
        self.generate_standard()

        gate = threading.Event()
        self.backend = ScriptedBackend(
            answer="[A]cinematic, dramatic[/A]", gate=gate)
        self.builder._llm_backend_factory = lambda _settings: self.backend
        self.builder.enhance_prompt()
        self.assertTrue(self.wait_until(
            lambda: self.builder._llm_worker is not None))
        # Switch the active mode while the request is in flight.
        self.set_active_mode(second[LLM_MODE_ID])
        gate.set()
        self.assertTrue(self.wait_llm())
        # The click-time markers ([A]) are the ones that were removed.
        self.assertEqual(self.builder.txt_output.toPlainText(),
                         "cinematic, dramatic")


class TestBuiltinModesEndToEnd(BuilderEnhanceCase):
    def test_each_builtin_mode_sends_its_prompt_limit_and_cleaning(self):
        self.backend.answer = "red_hair, blue_eyes"
        for mode_id in LLM_BUILTIN_MODE_IDS:
            self.set_active_mode(mode_id)
            builtin = get_builtin_mode(mode_id)
            self.enhance("a prompt")
            call = self.backend.calls[-1]
            self.assertEqual(call["system"], builtin[LLM_MODE_SYSTEM_PROMPT])
            self.assertEqual(call["params"]["max_tokens"],
                             builtin[LLM_MODE_MAX_TOKENS])
            self.assertEqual(self.builder.txt_output.toPlainText(),
                             "red hair, blue eyes")


class TestKeepDiscardDialog(BuilderEnhanceCase):
    def test_labels_are_keep_result_and_discard(self):
        dialog = themed_message_box._ThemedMessageBox(
            self.builder, THEMES["dark"], "warning", "Locked text", "Text",
            QDialogButtonBox.StandardButton.NoButton,
            button_labels=("Keep result", "Discard"))
        labels = {button.text() for button in dialog.findChildren(QPushButton)}
        self.assertIn("Keep result", labels)
        self.assertIn("Discard", labels)
        dialog.deleteLater()

    def test_accept_means_keep_and_reject_means_discard(self):
        # `exec` is a Qt method; patching it on the class does not take
        # effect, so the dialog class itself is replaced for this test.
        created = []

        class FakeBox:
            result = QDialog.DialogCode.Accepted

            def __init__(self, *args, **kwargs):
                created.append(kwargs)

            def exec(self):
                return type(self).result

        with patch.object(themed_message_box, "keep_discard",
                          self._real_keep_discard), \
             patch.object(themed_message_box, "_ThemedMessageBox", FakeBox):
            FakeBox.result = QDialog.DialogCode.Accepted
            self.assertTrue(themed_message_box.keep_discard(
                self.builder, "Locked text", "Text"))
            FakeBox.result = QDialog.DialogCode.Rejected
            self.assertFalse(themed_message_box.keep_discard(
                self.builder, "Locked text", "Text"))
        self.assertEqual(created[0].get("button_labels"),
                         ("Keep result", "Discard"))


class TestThinkPassThrough(BuilderEnhanceCase):
    """S84/D60: the Builder sends think: false only when asked to."""

    def use_backend(self, supports_think_switch=True):
        self.backend = ThinkScriptedBackend(
            supports_think_switch=supports_think_switch)
        self.builder._llm_backend_factory = lambda _settings: self.backend

    def test_think_false_is_sent_for_an_ollama_model_with_the_switch_on(self):
        self.use_backend(True)
        save_llm_settings(self.settings_path, {
            LLM_SETTING_BACKEND: "ollama",
            LLM_SETTING_MODEL: "gemma3:4b",
            LLM_SETTING_THINK_PROFILES: {
                "ollama": {"gemma3:4b": True},
            },
        })
        self.builder.refresh_llm_state()
        self.enhance("hand typed")
        self.assertIs(self.backend.calls[-1]["think"], False)

    def test_think_is_not_sent_when_the_switch_is_off(self):
        self.use_backend(True)
        save_llm_settings(self.settings_path, {
            LLM_SETTING_BACKEND: "ollama",
            LLM_SETTING_MODEL: "gemma3:4b",
        })
        self.builder.refresh_llm_state()
        self.enhance("hand typed")
        self.assertIsNone(self.backend.calls[-1]["think"])

    def test_no_think_key_for_a_backend_without_the_switch(self):
        self.use_backend(False)
        save_llm_settings(self.settings_path, {
            LLM_SETTING_MODEL: "test-model",
            LLM_SETTING_THINK_PROFILES: {
                "lmstudio": {"test-model": True},
            },
        })
        self.builder.refresh_llm_state()
        self.enhance("hand typed")
        self.assertIsNone(self.backend.calls[-1]["think"])


if __name__ == "__main__":
    unittest.main()
