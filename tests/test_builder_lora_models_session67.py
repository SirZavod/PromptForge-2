"""Session 67 tests: Builder and LoRA models.

Builder gets NO new control. The active model is picked in Settings; here
it only (1) selects which binding Builder's LoRA auto-fill uses, (2) is
re-applied when Settings changes it, and (3) triggers one confirmation
when "Generate in ComfyUI" is pressed while some active entries carry a
LoRA under another model but none under the active one.

    QT_QPA_PLATFORM=offscreen python -m unittest tests.test_builder_lora_models_session67 -v
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QMessageBox

_app = QApplication.instance() or QApplication(sys.argv)

from backend.constants import (
    ACTIVE_LORA_PROFILE_SETTING,
    LORA_NONE_VALUE,
)
from backend.file_manager import (
    add_lora_profile,
    save_library_meta,
    set_lora_binding,
)
from ui.dialogs import themed_message_box
from tests.test_builder_variations_session60 import BuilderVariantCase, _touch

YES = QMessageBox.StandardButton.Yes
NO = QMessageBox.StandardButton.No
OLD = "Old\\a.safetensors"
NEW = "New\\a.safetensors"
OTHER = "Other\\o.safetensors"


class ModelCase(BuilderVariantCase):
    def setUp(self):
        super().setUp()
        self.builder.comfy_connected = True
        self.builder._available_loras = [OLD, NEW, OTHER]
        self.questions = []
        self.answer = YES
        self.criticals = []

        def _question(*a, **k):
            self.questions.append(a[2] if len(a) > 2 else "")
            return self.answer

        for p in (
            patch.object(themed_message_box, "question", _question),
            patch.object(themed_message_box, "critical",
                         lambda *a, **k: self.criticals.append(a[2] if len(a) > 2 else "")),
        ):
            p.start()
            self.addCleanup(p.stop)
        # Never touch ComfyUI from a test.
        p = patch.object(self.builder, "_maybe_start_next_queued_generation", lambda: None)
        p.start()
        self.addCleanup(p.stop)

    def add_model(self, name="Anima"):
        return add_lora_profile(self.data_dir, name)["id"]

    def activate(self, pid):
        self.builder.settings[ACTIVE_LORA_PROFILE_SETTING] = pid or ""

    def bind(self, category, name, pid, path, strength=1.0):
        set_lora_binding(self.data_dir, category, name, pid, path, strength)

    def slot_names(self):
        return [e["name"] for e in self.builder.lora_slots_data
                if e.get("name", LORA_NONE_VALUE) != LORA_NONE_VALUE]

    def autofill(self):
        self.builder._lora_autofill_from_library()
        return self.slot_names()

    def press_generate(self):
        self.builder.txt_output.setPlainText("a prompt")
        self.builder._comfy_queue_debounce_until = 0
        self.builder._comfy_queue.clear()
        self.builder.on_generate_in_comfy_clicked()
        return len(self.builder._comfy_queue)


class TestAutofillUsesTheActiveModel(ModelCase):
    def test_default_is_unchanged(self):
        self.bind("characters", "Alice", None, OLD)
        self.add_slot("Alice")
        self.assertEqual(self.autofill(), [OLD])

    def test_active_model_uses_its_binding_and_ignores_default(self):
        pid = self.add_model()
        self.bind("characters", "Alice", None, OLD)
        self.bind("characters", "Alice", pid, NEW, 0.4)
        self.add_slot("Alice")
        self.activate(pid)
        self.assertEqual(self.autofill(), [NEW])
        self.assertAlmostEqual(self.builder.lora_slots_data[0]["strength"], 0.4)

    def test_entry_without_a_binding_for_the_model_adds_nothing(self):
        pid = self.add_model()
        self.bind("characters", "Alice", None, OLD)
        self.add_slot("Alice")
        self.activate(pid)
        self.assertEqual(self.autofill(), [])

    def test_unknown_active_id_behaves_as_default(self):
        self.bind("characters", "Alice", None, OLD)
        self.add_slot("Alice")
        self.activate("ghost1")
        self.assertIsNone(self.builder._active_lora_profile_id())
        self.assertEqual(self.autofill(), [OLD])

    def test_variation_inherits_the_parents_binding_for_the_active_model(self):
        pid = self.add_model()
        self.bind("characters", "Alice", pid, NEW)
        slot = self.add_slot("Alice")
        self.pick_variant(slot, self.v1)
        self.activate(pid)
        self.assertEqual(self.autofill(), [NEW])

    def test_custom_template_path_uses_the_active_model_too(self):
        pid = self.add_model()
        self.bind("characters", "Alice", pid, NEW)
        self.add_slot("Alice")
        self.activate(pid)
        self.builder.combo_template_category.setCurrentText("Standard")
        self.assertEqual(self.autofill(), [NEW])


class TestRefreshWhenSettingsChange(ModelCase):
    def test_switching_the_model_rewrites_auto_slots(self):
        pid = self.add_model()
        self.bind("characters", "Alice", None, OLD)
        self.bind("characters", "Alice", pid, NEW)
        self.add_slot("Alice")
        self.assertEqual(self.autofill(), [OLD])
        self.activate(pid)
        self.builder.refresh_lora_model()
        self.assertEqual(self.slot_names(), [NEW])
        self.activate(None)
        self.builder.refresh_lora_model()
        self.assertEqual(self.slot_names(), [OLD])

    def test_manual_slots_survive_a_switch(self):
        pid = self.add_model()
        self.bind("characters", "Alice", None, OLD)
        self.bind("characters", "Alice", pid, NEW)
        self.add_slot("Alice")
        self.autofill()
        self.builder.lora_slots_data.append(
            {"name": OTHER, "strength": 0.7, "auto": False})
        self.activate(pid)
        self.builder.refresh_lora_model()
        self.assertCountEqual(self.slot_names(), [NEW, OTHER])

    def test_nothing_happens_while_disconnected(self):
        pid = self.add_model()
        self.bind("characters", "Alice", None, OLD)
        self.bind("characters", "Alice", pid, NEW)
        self.add_slot("Alice")
        self.autofill()
        self.builder.comfy_connected = False
        self.activate(pid)
        self.builder.refresh_lora_model()
        self.assertEqual(self.slot_names(), [OLD])


class TestGapLines(ModelCase):
    def test_default_active_never_lists_anything(self):
        self.bind("characters", "Alice", None, OLD)
        self.add_slot("Alice")
        self.assertEqual(self.builder._lora_model_gap_lines(), [])

    def test_lists_entries_bound_elsewhere_but_not_here(self):
        pid = self.add_model()
        self.bind("characters", "Alice", None, OLD)
        self.add_slot("Alice")
        self.activate(pid)
        self.assertEqual(self.builder._lora_model_gap_lines(), ["- [Character] Alice"])

    def test_entries_without_any_lora_are_not_listed(self):
        pid = self.add_model()
        self.add_slot("Bob")
        self.activate(pid)
        self.assertEqual(self.builder._lora_model_gap_lines(), [])

    def test_bound_for_the_active_model_is_not_listed(self):
        pid = self.add_model()
        self.bind("characters", "Alice", None, OLD)
        self.bind("characters", "Alice", pid, NEW)
        self.add_slot("Alice")
        self.activate(pid)
        self.assertEqual(self.builder._lora_model_gap_lines(), [])

    def test_variation_is_shown_by_parent_and_label(self):
        pid = self.add_model()
        self.bind("characters", "Alice", None, OLD)
        slot = self.add_slot("Alice")
        self.pick_variant(slot, self.v1)
        self.activate(pid)
        self.assertEqual(self.builder._lora_model_gap_lines(),
                         ["- [Character] Alice (fox-human)"])

    def test_canon_outfit_is_shown_as_character_canon_n(self):
        pid = self.add_model()
        self.bind("outfits", "Alice_Canon_1", None, OLD)
        slot = self.add_slot("Alice")
        slot["outfit_combo"].set_value("Canon 1")
        self.activate(pid)
        lines = self.builder._lora_model_gap_lines()
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].endswith("Alice — Canon 1"), lines)


class TestGenerateInComfyConfirmation(ModelCase):
    def setUp(self):
        super().setUp()
        self.pid = self.add_model("Anima 2.9b")
        self.bind("characters", "Alice", None, OLD)
        self.add_slot("Alice")
        self.activate(self.pid)

    def test_confirmation_names_the_model_and_the_entry(self):
        self.answer = NO
        self.press_generate()
        self.assertEqual(len(self.questions), 1)
        self.assertIn('"Anima 2.9b"', self.questions[0])
        self.assertIn("- [Character] Alice", self.questions[0])

    def test_no_cancels_nothing_is_queued(self):
        self.answer = NO
        self.assertEqual(self.press_generate(), 0)

    def test_yes_generates_without_those_loras(self):
        self.answer = YES
        self.assertEqual(self.press_generate(), 1)
        self.assertEqual(self.builder._comfy_queue[0]["lora_slots_snapshot"], [])

    def test_no_prompt_when_everything_is_bound(self):
        self.bind("characters", "Alice", self.pid, NEW)
        self.builder._lora_autofill_from_library()
        self.assertEqual(self.press_generate(), 1)
        self.assertEqual(self.questions, [])
        self.assertEqual(
            [e["name"] for e in self.builder._comfy_queue[0]["lora_slots_snapshot"]
             if e["name"] != LORA_NONE_VALUE], [NEW])

    def test_no_prompt_with_the_default_model(self):
        self.activate(None)
        self.assertEqual(self.press_generate(), 1)
        self.assertEqual(self.questions, [])

    def test_missing_file_error_comes_first_and_is_not_followed_by_the_question(self):
        self.activate(None)
        self.builder.lora_slots_data = [{"name": "Nope\\x.safetensors", "strength": 1.0, "auto": False}]
        self.activate(self.pid)
        self.assertEqual(self.press_generate(), 0)
        self.assertEqual(len(self.criticals), 1)
        self.assertEqual(self.questions, [])

    def test_long_lists_are_truncated(self):
        for i in range(12):
            name = f"Extra{i:02d}"
            _touch(self.data_dir, "characters", name, name)
            self.bind("characters", name, None, OLD)
            self.add_slot(name)
        self.answer = NO
        self.press_generate()
        text = self.questions[0]
        self.assertEqual(text.count("- [Character]"), 10)
        self.assertIn("... and 3 more", text)


# =====================================================================
#                  Settings -> Builder, through a real window
# =====================================================================
_SHARED = {}


def setUpModule():
    import main as main_module
    _SHARED["main"] = main_module
    _SHARED["root"] = tempfile.mkdtemp(prefix="pf_s67_")
    _SHARED["patch"] = patch.object(main_module, "_app_root_dir", lambda: _SHARED["root"])
    _SHARED["patch"].start()
    _SHARED["w"] = main_module.MainWindow()


def tearDownModule():
    w = _SHARED.get("w")
    if w is not None:
        w.close()
        w.deleteLater()
    if "patch" in _SHARED:
        _SHARED["patch"].stop()
    shutil.rmtree(_SHARED.get("root", ""), ignore_errors=True)


class TestSettingsDrivesBuilder(unittest.TestCase):
    def setUp(self):
        self.w = _SHARED["w"]
        self.data_dir = self.w.data_dir
        from backend.file_manager import save_lora_profiles
        save_lora_profiles(self.data_dir, [])
        self.w.settings[ACTIVE_LORA_PROFILE_SETTING] = ""
        self.w._refresh_lora_models_card()
        self.calls = []
        p = patch.object(self.w.tab_builder, "refresh_lora_model",
                         lambda: self.calls.append(True))
        p.start()
        self.addCleanup(p.stop)

    def test_changing_the_active_model_refreshes_builder(self):
        add_lora_profile(self.data_dir, "Anima")
        self.w._refresh_lora_models_card()
        self.calls.clear()
        self.w.settings_combo_lora_active.setCurrentIndex(1)
        self.assertEqual(self.calls, [True])

    def test_adding_or_deleting_a_model_refreshes_builder(self):
        self.w.settings_ent_lora_new.setText("Anima")
        self.w.settings_btn_lora_add.click()
        self.assertEqual(len(self.calls), 1)

    def test_builder_reads_the_setting_live(self):
        pid = add_lora_profile(self.data_dir, "Anima")["id"]
        self.assertIsNone(self.w.tab_builder._active_lora_profile_id())
        self.w.settings[ACTIVE_LORA_PROFILE_SETTING] = pid
        self.assertEqual(self.w.tab_builder._active_lora_profile_id(), pid)
        self.assertEqual(self.w.tab_builder._active_lora_profile_name(), "Anima")


if __name__ == "__main__":
    unittest.main()
