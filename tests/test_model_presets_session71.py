"""Session 71 tests: Settings' "Models" card and its collapsible rows.

Headless only (QT_QPA_PLATFORM=offscreen). One MainWindow is built against
a TEMP root, so the developer's own `prompt_forge_data` is never touched.

    QT_QPA_PLATFORM=offscreen python -m unittest tests.test_model_presets_session71 -v
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QEvent
from PyQt6.QtWidgets import QApplication, QMessageBox

_app = QApplication.instance() or QApplication(sys.argv)

import main as main_module
from backend.comfy_client import ComfyUIError
from backend.file_manager import (
    add_lora_profile,
    get_model_preset,
    load_lora_profiles,
    lora_profile_binding_entries,
    set_lora_binding,
    update_lora_profile_fields,
)
from backend.constants import ACTIVE_LORA_PROFILE_SETTING, MAX_LORA_PROFILES
from tests.test_library_variations_session59 import _touch
from ui.dialogs.lora_assign_dialog import LoraAssignDialog
from ui.widgets.model_preset_row import parse_cfg, parse_steps
from workers.comfy_worker import collect_model_files

YES = QMessageBox.StandardButton.Yes
NO = QMessageBox.StandardButton.No


class FakeClient:
    """Stands in for ComfyUIClient in `collect_model_files`."""

    def __init__(self, online=True, new_pack=True, files=None, fail=False):
        self.online = online
        self.new_pack = new_pack
        self.files = files or {}
        self.fail = fail
        self.calls = []

    # Session 73 extra: a real ComfyUI always lists its samplers, and the
    # PromptForge clip loader (hence its `type`) exists with the 1.2.0 pack.
    OBJECT_INFO = {
        "KSampler": {"input": {"required": {
            "sampler_name": [["euler", "dpmpp_2m"], {}],
            "scheduler": [["normal", "karras"], {}]}}},
        "PromptForgeClipLoader": {"input": {"required": {
            "type": [["stable_diffusion", "qwen_image"], {}]}}},
    }

    def get_object_info(self, class_type):
        if not self.online:
            raise ComfyUIError("offline")
        if class_type == "PromptForgeClipLoader" and not self.new_pack:
            return {}
        if class_type in self.OBJECT_INFO:
            return {class_type: self.OBJECT_INFO[class_type]}
        return {}

    def get_node_info(self):
        if not self.online or not self.new_pack:
            raise ComfyUIError("no /promptforge/info")
        return {"name": "PromptForge", "version": "1.2.0"}

    def check_connection(self):
        if not self.online:
            raise ComfyUIError("offline")
        return {"ok": True}

    def get_model_files(self, kind, refresh=False):
        self.calls.append((kind, refresh))
        if self.fail:
            raise ComfyUIError("listing failed")
        return list(self.files.get(kind, []))


# =====================================================================
#                         Field parsers (no Qt window)
# =====================================================================
class TestFieldParsers(unittest.TestCase):
    def test_steps_blank_is_none(self):
        self.assertIsNone(parse_steps(""))
        self.assertIsNone(parse_steps("   "))

    def test_steps_accepts_whole_numbers_in_range(self):
        self.assertEqual(parse_steps("1"), 1)
        self.assertEqual(parse_steps(" 8 "), 8)
        self.assertEqual(parse_steps("10000"), 10000)

    def test_steps_rejects_fraction_zero_negative_and_text(self):
        for bad in ("0", "-1", "8.5", "10001", "steps"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_steps(bad)

    def test_cfg_blank_is_none(self):
        self.assertIsNone(parse_cfg(""))

    def test_cfg_accepts_dot_and_comma(self):
        self.assertEqual(parse_cfg("7.5"), 7.5)
        self.assertEqual(parse_cfg("7,5"), 7.5)
        self.assertEqual(parse_cfg("0"), 0.0)
        self.assertEqual(parse_cfg("100"), 100.0)

    def test_cfg_rejects_out_of_range_and_text(self):
        for bad in ("-0.1", "100.1", "high"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_cfg(bad)


# =====================================================================
#                          MainWindow fixture
# =====================================================================
_SHARED = {}


def setUpModule():
    _SHARED["root"] = tempfile.mkdtemp(prefix="pf_s71_")
    _SHARED["patch"] = patch.object(main_module, "_app_root_dir", lambda: _SHARED["root"])
    _SHARED["patch"].start()
    _SHARED["w"] = main_module.MainWindow()
    # Never start a real network thread from these tests. Individual tests
    # feed `_apply_model_files_state` with a fake client's result.
    _SHARED["w"]._request_model_files = lambda: None
    _SHARED["w"]._model_files_loading = False
    # Session 85 (D64): these modules test the file widgets, so start from
    # the connected state; the offline gating has its own S85 module.
    _SHARED["w"].tab_builder.comfy_connected = True
    _SHARED["w"]._refresh_models_card_visibility()


def tearDownModule():
    w = _SHARED.get("w")
    if w is not None:
        w.close()
        w.deleteLater()
    if "patch" in _SHARED:
        _SHARED["patch"].stop()
    shutil.rmtree(_SHARED.get("root", ""), ignore_errors=True)


class ModelsCase(unittest.TestCase):
    answer = YES

    @classmethod
    def setUpClass(cls):
        cls.w = _SHARED["w"]
        cls.data_dir = cls.w.data_dir

    def setUp(self):
        path = os.path.join(self.data_dir, "_lora_profiles.json")
        if os.path.exists(path):
            os.remove(path)
        self.w.settings[ACTIVE_LORA_PROFILE_SETTING] = ""
        self.w.settings.pop("lora_profile_default_name", None)
        self.w._expanded_model_ids = set()
        self.w._model_files_state = None
        self.w._model_files_cache = None
        self.w._model_files_loading = False
        self.warnings = []
        self.questions = []
        self._patches = [
            patch.object(main_module.themed_message_box, "warning",
                         lambda *a, **k: self.warnings.append(a[2] if len(a) > 2 else "")),
            patch.object(main_module.themed_message_box, "question",
                         lambda *a, **k: self.questions.append(a[2] if len(a) > 2 else "")
                         or self.answer),
        ]
        for p in self._patches:
            p.start()
        self.w._refresh_lora_models_card()

    def tearDown(self):
        for p in self._patches:
            p.stop()

    # ---------------------------------------------------------- helpers --
    def add(self, name):
        self.w.settings_ent_lora_new.setText(name)
        self.w.settings_btn_lora_add.click()

    def add_many(self, names):
        for name in names:
            self.add(name)

    def pid(self, index=0):
        return load_lora_profiles(self.data_dir)[index]["id"]

    def row(self, profile_id):
        return self.w._model_rows[profile_id]

    def default_row(self):
        return self.w._model_rows[""]

    def model_rows(self):
        return [row for pid, row in self.w._model_rows.items() if pid]

    def row_names(self):
        return [row.name_edit.text() for row in self.model_rows()]

    def expand(self, row):
        row.set_expanded(True)
        return row

    def apply_state(self, **kwargs):
        state = collect_model_files(FakeClient(**kwargs))
        self.w._apply_model_files_state(state)
        return state

    def bind(self, name, profile_id):
        _touch(self.data_dir, "characters", name)
        set_lora_binding(self.data_dir, "characters", name, profile_id, "x.safetensors", 1.0)

    def set_file(self, row, field, text):
        """Session 72 extra: drive the picker like a user -- Workflow
        default clears, Assign goes through the (patched) dialog."""
        attr = {"diffusion_model": "diffusion", "clip": "clip", "vae": "vae"}[field]
        combo = getattr(row, f"combo_{attr}")
        if not text:
            combo.activated.emit(0)
            return
        if not combo.is_assign_enabled():
            # The real control disables Assign… until a list is loaded.
            self.apply_state(files={attr: [text]})
        with patch.object(LoraAssignDialog, "get_selected_file",
                          return_value=text):
            combo.activated.emit(1)

    def set_steps(self, row, text):
        row.edit_steps.setText(text)
        row.edit_steps.editingFinished.emit()

    def set_cfg(self, row, text):
        row.edit_cfg.setText(text)
        row.edit_cfg.editingFinished.emit()


# =====================================================================
#                            Card structure
# =====================================================================
class TestCardStructure(ModelsCase):
    def test_heading_is_models(self):
        layout = self.w.page_settings.widget().layout()
        widgets = [layout.itemAt(i).widget() for i in range(layout.count())
                   if layout.itemAt(i).widget() is not None]
        self.assertEqual(widgets[-1].layout().itemAt(0).widget().text(), "Models")
        self.assertNotIn("LoRA models",
                         [label.text() for label in widgets[-1].findChildren(
                             main_module.QLabel)])

    def test_default_row_is_first_and_active_selector_lists_it_first(self):
        self.add("Anima")
        first = list(self.w._model_rows)[0]
        self.assertEqual(first, "")
        self.assertTrue(self.default_row().is_default)
        combo = self.w.settings_combo_lora_active
        self.assertEqual([combo.itemText(i) for i in range(combo.count())],
                         ["Default", "Anima"])
        self.assertEqual([combo.itemData(i) for i in range(combo.count())],
                         ["", self.pid(0)])

    def test_default_row_cannot_be_renamed_copied_or_deleted(self):
        row = self.expand(self.default_row())
        self.assertTrue(row.name_row.isHidden())
        self.assertTrue(row.btn_duplicate.isHidden())
        self.assertTrue(row.btn_delete.isHidden())
        self.assertIsNone(row.combo_source)

    def test_regular_row_has_name_duplicate_delete_and_source(self):
        self.add("Anima")
        row = self.expand(self.model_rows()[0])
        self.assertFalse(row.name_row.isHidden())
        self.assertFalse(row.btn_duplicate.isHidden())
        self.assertFalse(row.btn_delete.isHidden())
        self.assertIsNotNone(row.combo_source)

    def test_rows_start_collapsed(self):
        self.add("Anima")
        for row in self.w._model_rows.values():
            self.assertFalse(row.is_expanded())
            self.assertTrue(row.body.isHidden())

    def test_the_removed_default_name_row_leaves_no_widget(self):
        self.assertFalse(hasattr(self.w, "settings_ent_lora_default_name"))
        self.assertFalse(hasattr(self.w, "_on_lora_default_name_edited"))


# =====================================================================
#                              Expansion
# =====================================================================
class TestExpansion(ModelsCase):
    def test_expand_shows_fields_and_collapse_hides_them(self):
        self.add("Anima")
        row = self.model_rows()[0]
        row.set_expanded(True)
        self.assertFalse(row.body.isHidden())
        self.assertIn("▾", row.btn_header.text())
        row.set_expanded(False)
        self.assertTrue(row.body.isHidden())

    def test_hover_reveals_the_expander(self):
        self.add("Anima")
        row = self.model_rows()[0]
        self.assertNotIn("▸", row.btn_header.text())
        row.eventFilter(row.btn_header, QEvent(QEvent.Type.Enter))
        self.assertTrue(row.btn_header.text().startswith("▸"))
        row.eventFilter(row.btn_header, QEvent(QEvent.Type.Leave))
        self.assertFalse(row.btn_header.text().startswith("▸"))

    def test_expansion_survives_a_card_rebuild(self):
        self.add("Anima")
        self.model_rows()[0].set_expanded(True)
        self.w._refresh_lora_models_card()
        self.assertTrue(self.row(self.pid(0)).is_expanded())
        self.row(self.pid(0)).set_expanded(False)
        self.w._refresh_lora_models_card()
        self.assertFalse(self.row(self.pid(0)).is_expanded())

    def test_each_row_remembers_its_own_state(self):
        self.add_many(["A", "B"])
        a, b = self.pid(0), self.pid(1)
        self.row(a).set_expanded(True)
        self.w._refresh_lora_models_card()
        self.assertTrue(self.row(a).is_expanded())
        self.assertFalse(self.row(b).is_expanded())

    def test_reexpanding_retries_an_unfinished_file_fetch(self):
        self.add("Anima")
        row = self.model_rows()[0]
        calls = []

        def fake_request():
            calls.append(True)
            self.w._model_files_loading = True

        old = self.w._request_model_files
        self.w._request_model_files = fake_request
        try:
            row.set_expanded(True)
            self.assertEqual(len(calls), 1)
            self.w._model_files_loading = False
            row.set_expanded(False)
            row.set_expanded(True)
            self.assertEqual(len(calls), 2)
        finally:
            self.w._request_model_files = old
            self.w._model_files_loading = False

    def test_opening_settings_refreshes_the_expanded_file_lists(self):
        self.add("Anima")
        row = self.expand(self.model_rows()[0])
        self.apply_state(files={"diffusion": ["old.safetensors"], "clip": [], "vae": []})
        calls = []

        def fake_request():
            calls.append(True)
            self.w._model_files_loading = True

        old = self.w._request_model_files
        self.w._request_model_files = fake_request
        try:
            self.w.stack.setCurrentWidget(self.w.tab_builder)
            index = self.w.stack.indexOf(self.w.page_settings)
            self.w._on_nav_clicked(index)
            self.assertEqual(len(calls), 1)
            self.assertIsNone(self.w._model_files_state)
            self.assertTrue(row._choices_loaded)
        finally:
            self.w._request_model_files = old
            self.w._model_files_loading = False
            self.w.stack.setCurrentWidget(self.w.tab_builder)

    def test_summary_names_the_model_its_list_and_sampling(self):
        self.add("Anima")
        row = self.expand(self.model_rows()[0])
        self.set_steps(row, "8")
        self.set_cfg(row, "7,5")
        row = self.row(self.pid(0))
        self.assertEqual(row._summary_text(), "Anima · own LoRAs · 8 steps · CFG 7.5")

    def test_default_summary_uses_the_constant_name(self):
        self.w.settings["lora_profile_default_name"] = "Illustrious"
        self.w._refresh_lora_models_card()
        self.assertEqual(self.default_row()._summary_text(), "Default")


# =====================================================================
#                               Fields
# =====================================================================
class TestFields(ModelsCase):
    def test_file_field_is_saved_from_the_assign_dialog(self):
        self.add("Anima")
        row = self.expand(self.model_rows()[0])
        self.set_file(row, "diffusion_model", "anima.safetensors")
        preset = get_model_preset(self.data_dir, self.pid(0))
        self.assertEqual(preset["diffusion_model"], "anima.safetensors")

    def test_clearing_a_file_field_returns_to_workflow_default(self):
        self.add("Anima")
        row = self.expand(self.model_rows()[0])
        self.set_file(row, "vae", "vae.pt")
        self.set_file(row, "vae", "")
        preset = get_model_preset(self.data_dir, self.pid(0))
        self.assertEqual(preset["vae"], "")

    def test_steps_are_saved_and_shown_in_the_summary(self):
        self.add("Anima")
        row = self.expand(self.model_rows()[0])
        self.set_steps(row, "12")
        self.assertEqual(get_model_preset(self.data_dir, self.pid(0))["steps"], 12)
        self.assertIn("12 steps", self.row(self.pid(0)).btn_header.text())

    def test_invalid_steps_warn_and_revert(self):
        self.add("Anima")
        row = self.expand(self.model_rows()[0])
        self.set_steps(row, "0")
        self.assertEqual(len(self.warnings), 1)
        self.assertEqual(row.edit_steps.text(), "")
        self.assertIsNone(get_model_preset(self.data_dir, self.pid(0))["steps"])

    def test_cfg_accepts_a_comma_and_stores_a_decimal(self):
        self.add("Anima")
        row = self.expand(self.model_rows()[0])
        self.set_cfg(row, "7,5")
        self.assertEqual(get_model_preset(self.data_dir, self.pid(0))["cfg"], 7.5)
        self.assertEqual(row.edit_cfg.text(), "7.5")

    def test_invalid_cfg_warns_and_keeps_the_old_value(self):
        self.add("Anima")
        row = self.expand(self.model_rows()[0])
        self.set_cfg(row, "7.5")
        self.set_cfg(row, "101")
        self.assertEqual(len(self.warnings), 1)
        self.assertEqual(row.edit_cfg.text(), "7.5")

    def test_clearing_steps_writes_none(self):
        self.add("Anima")
        row = self.expand(self.model_rows()[0])
        self.set_steps(row, "20")
        self.set_steps(row, "")
        self.assertIsNone(get_model_preset(self.data_dir, self.pid(0))["steps"])

    def test_default_row_fields_go_to_the_default_preset(self):
        row = self.expand(self.default_row())
        self.set_steps(row, "30")
        self.set_file(row, "clip", "t5.safetensors")
        preset = get_model_preset(self.data_dir, None)
        self.assertEqual(preset["steps"], 30)
        self.assertEqual(preset["clip"], "t5.safetensors")

    def test_no_signal_when_the_value_does_not_change(self):
        self.add("Anima")
        row = self.expand(self.model_rows()[0])
        seen = []
        self.w.model_presets_changed.connect(lambda: seen.append(True))
        try:
            self.set_steps(row, "10")
            self.set_steps(row, "10")
        finally:
            self.w.model_presets_changed.disconnect()
        self.assertEqual(len(seen), 1)


# =====================================================================
#                        File list states
# =====================================================================
class TestFileStates(ModelsCase):
    def test_loading_note_appears_until_the_fetch_finishes(self):
        self.add("Anima")
        row = self.expand(self.model_rows()[0])
        self.assertFalse(row.lbl_note.isHidden())
        self.assertIn("Loading", row.lbl_note.text())
        self.assertFalse(row.combo_diffusion.isEnabled())

    def test_ok_state_fills_all_three_combos(self):
        self.add("Anima")
        row = self.expand(self.model_rows()[0])
        self.apply_state(files={
            "diffusion": ["anima.safetensors", "other.safetensors"],
            "clip": ["clip_l.safetensors"],
            "vae": ["vae.pt"],
        })
        self.assertTrue(row.lbl_note.isHidden())
        self.assertTrue(row.combo_diffusion.isEnabled())
        self.assertEqual(row.combo_diffusion.count(), 3)  # 2 rows + hidden value
        self.assertTrue(row.combo_diffusion.view().isRowHidden(2))
        self.assertTrue(row.combo_diffusion.is_assign_enabled())
        self.assertEqual(row.combo_clip._files, ["clip_l.safetensors"])
        self.assertEqual(row.combo_vae._files, ["vae.pt"])

    def test_choosing_a_listed_file_is_saved(self):
        self.add("Anima")
        row = self.expand(self.model_rows()[0])
        self.apply_state(files={"diffusion": ["a.safetensors"], "clip": [], "vae": []})
        self.set_file(row, "diffusion_model", "a.safetensors")
        self.assertEqual(get_model_preset(self.data_dir, self.pid(0))["diffusion_model"],
                         "a.safetensors")

    def test_offline_keeps_the_stored_value_and_disables_the_field(self):
        self.add("Anima")
        update_lora_profile_fields(self.data_dir, self.pid(0),
                                   diffusion_model="saved.safetensors")
        self.w._refresh_lora_models_card()
        row = self.expand(self.row(self.pid(0)))
        state = self.apply_state(online=False)
        self.assertEqual(state["status"], "offline")
        self.assertIn("offline", row.lbl_note.text())
        self.assertEqual(row.combo_diffusion.currentText(), "saved.safetensors")
        # Session 85 (D64): the whole picker is disabled offline, so no
        # Workflow-default clear from the UI either.
        self.assertFalse(row.combo_diffusion.isEnabled())
        self.assertFalse(row.combo_diffusion.is_assign_enabled())

    def test_an_old_pack_disables_the_combos_with_an_update_note(self):
        self.add("Anima")
        row = self.expand(self.model_rows()[0])
        state = self.apply_state(new_pack=False)
        self.assertEqual(state["status"], "old_pack")
        self.assertIn("Update", row.lbl_note.text())
        self.assertIn("1.2.0", row.lbl_note.text())
        self.assertFalse(row.combo_diffusion.isEnabled())
        self.assertFalse(row.combo_clip.isEnabled())
        self.assertFalse(row.combo_vae.isEnabled())

    def test_listing_error_keeps_values_and_says_why(self):
        self.add("Anima")
        row = self.expand(self.model_rows()[0])
        state = self.apply_state(fail=True)
        self.assertEqual(state["status"], "error")
        self.assertIn("could not list", row.lbl_note.text())
        # Session 85 (D64): a failed/absent list leaves the picker disabled;
        # a stored value is still shown.
        self.assertFalse(row.combo_diffusion.isEnabled())
        self.assertFalse(row.combo_diffusion.is_assign_enabled())

    def test_newly_expanded_row_uses_the_cached_state(self):
        self.add_many(["A", "B"])
        self.apply_state(files={"diffusion": ["one.gguf"], "clip": [], "vae": []})
        row = self.expand(self.row(self.pid(1)))
        self.assertEqual(row.combo_diffusion._files, ["one.gguf"])
        self.assertTrue(row.lbl_note.isHidden())


# =====================================================================
#                           LoRA list source
# =====================================================================
class TestSourceRules(ModelsCase):
    def test_options_are_own_default_and_other_own_list_models(self):
        self.add_many(["A", "B", "C"])
        a, b, c = self.pid(0), self.pid(1), self.pid(2)
        combo = self.expand(self.row(b)).combo_source
        texts = [combo.itemText(i) for i in range(combo.count())]
        data = [combo.itemData(i) for i in range(combo.count())]
        self.assertEqual(texts, ["Own", "Same as Default", "Same as A", "Same as C"])
        self.assertEqual(data, ["own", "default", a, c])
        self.assertNotIn(b, data)

    def test_shared_model_is_not_offered_as_a_source_itself(self):
        self.add_many(["A", "B", "C"])
        a, b, c = self.pid(0), self.pid(1), self.pid(2)
        self.w._on_model_source_changed(b, a)
        combo = self.expand(self.row(c)).combo_source
        data = [combo.itemData(i) for i in range(combo.count())]
        self.assertIn(a, data)
        self.assertNotIn(b, data)

    def test_switching_to_another_list_is_saved(self):
        self.add_many(["A", "B"])
        a, b = self.pid(0), self.pid(1)
        combo = self.expand(self.row(b)).combo_source
        index = combo.findData(a)
        combo.setCurrentIndex(index)
        combo.activated.emit(index)
        preset = get_model_preset(self.data_dir, b)
        self.assertEqual(preset["lora_source"], a)
        self.assertEqual(preset["list_owner"], a)
        self.assertEqual(preset["list_owner_name"], "A")

    def test_switching_back_to_own_restores_the_owner(self):
        self.add_many(["A", "B"])
        a, b = self.pid(0), self.pid(1)
        self.w._on_model_source_changed(b, a)
        combo = self.expand(self.row(b)).combo_source
        index = combo.findData("own")
        combo.setCurrentIndex(index)
        combo.activated.emit(index)
        self.assertEqual(get_model_preset(self.data_dir, b)["list_owner"], b)

    def test_a_source_with_dependents_cannot_switch_away(self):
        self.add_many(["A", "B"])
        a, b = self.pid(0), self.pid(1)
        self.w._on_model_source_changed(b, a)
        row = self.expand(self.row(a))
        self.assertFalse(row.combo_source.isEnabled())
        self.assertIn('"B"', row.combo_source.toolTip())
        self.w._on_model_source_changed(a, "default")
        self.assertEqual(get_model_preset(self.data_dir, a)["lora_source"], "own")
        self.assertTrue(self.warnings)

    def test_leaving_own_with_bindings_asks_first_and_declining_keeps_own(self):
        self.add("A")
        a = self.pid(0)
        self.bind("Alice", a)
        self.answer = NO
        self.w._on_model_source_changed(a, "default")
        self.assertEqual(get_model_preset(self.data_dir, a)["lora_source"], "own")
        self.assertIn("1 entry has", self.questions[0])

    def test_leaving_own_with_bindings_proceeds_after_yes(self):
        self.add("A")
        a = self.pid(0)
        self.bind("Alice", a)
        self.answer = YES
        self.w._on_model_source_changed(a, "default")
        self.assertEqual(get_model_preset(self.data_dir, a)["lora_source"], "default")
        # Dormant, not deleted.
        self.assertEqual(len(lora_profile_binding_entries(self.data_dir, a)), 1)


# =====================================================================
#                         Duplicate / delete
# =====================================================================
class TestDuplicateAndDelete(ModelsCase):
    def test_duplicate_copies_fields_and_source(self):
        self.add_many(["A", "B"])
        a, b = self.pid(0), self.pid(1)
        update_lora_profile_fields(self.data_dir, a, diffusion_model="a.safetensors",
                                   clip="c.safetensors", vae="v.pt", steps=9, cfg=3.5)
        self.w._refresh_lora_models_card()
        self.row(a).btn_duplicate.click()
        profiles = load_lora_profiles(self.data_dir)
        self.assertEqual([p["name"] for p in profiles], ["A", "B", "A copy"])
        copy = get_model_preset(self.data_dir, profiles[2]["id"])
        self.assertEqual(copy["diffusion_model"], "a.safetensors")
        self.assertEqual(copy["clip"], "c.safetensors")
        self.assertEqual(copy["vae"], "v.pt")
        self.assertEqual(copy["steps"], 9)
        self.assertEqual(copy["cfg"], 3.5)
        self.assertEqual(copy["lora_source"], "own")

    def test_duplicate_does_not_copy_bindings(self):
        self.add("A")
        a = self.pid(0)
        self.bind("Alice", a)
        self.row(a).btn_duplicate.click()
        copy_id = load_lora_profiles(self.data_dir)[1]["id"]
        self.assertEqual(lora_profile_binding_entries(self.data_dir, copy_id), [])

    def test_duplicated_row_opens_expanded(self):
        self.add("A")
        self.row(self.pid(0)).btn_duplicate.click()
        copy_id = load_lora_profiles(self.data_dir)[1]["id"]
        self.assertTrue(self.row(copy_id).is_expanded())

    def test_duplicate_at_the_limit_warns(self):
        self.add_many([f"Model {i}" for i in range(MAX_LORA_PROFILES)])
        self.row(self.pid(0)).btn_duplicate.click()
        self.assertEqual(len(self.warnings), 1)
        self.assertEqual(len(load_lora_profiles(self.data_dir)), MAX_LORA_PROFILES)

    def test_delete_confirmation_names_dependents_and_repoints_them(self):
        self.add_many(["A", "B"])
        a, b = self.pid(0), self.pid(1)
        self.w._on_model_source_changed(b, a)
        self.w._refresh_lora_models_card()
        self.row(a).btn_delete.click()
        self.assertIn('"B"', self.questions[0])
        self.assertIn("Same as Default", self.questions[0])
        self.assertEqual([p["name"] for p in load_lora_profiles(self.data_dir)], ["B"])
        self.assertEqual(get_model_preset(self.data_dir, b)["lora_source"], "default")

    def test_delete_declined_changes_nothing(self):
        self.add("A")
        self.answer = NO
        self.row(self.pid(0)).btn_delete.click()
        self.assertEqual(load_lora_profiles(self.data_dir)[0]["name"], "A")

    def test_delete_removes_the_expanded_state(self):
        self.add("A")
        a = self.pid(0)
        self.row(a).set_expanded(True)
        self.row(a).btn_delete.click()
        self.assertNotIn(a, self.w._expanded_model_ids)


# =====================================================================
#                          Active model signals
# =====================================================================
class TestActiveSignals(ModelsCase):
    def test_switch_emits_once_with_the_new_id(self):
        self.add_many(["A", "B"])
        a, b = self.pid(0), self.pid(1)
        seen = []
        self.w.active_model_changed.connect(seen.append)
        combo = self.w.settings_combo_lora_active
        try:
            combo.setCurrentIndex(combo.findData(a))
            combo.setCurrentIndex(combo.findData(a))
            combo.setCurrentIndex(combo.findData(b))
            combo.setCurrentIndex(0)
        finally:
            self.w.active_model_changed.disconnect()
        self.assertEqual(seen, [a, b, ""])

    def test_switch_is_saved_live(self):
        self.add("A")
        a = self.pid(0)
        combo = self.w.settings_combo_lora_active
        combo.setCurrentIndex(combo.findData(a))
        self.assertEqual(self.w.settings[ACTIVE_LORA_PROFILE_SETTING], a)

    def test_deleting_the_active_model_emits_a_switch_to_default(self):
        self.add("A")
        a = self.pid(0)
        combo = self.w.settings_combo_lora_active
        combo.setCurrentIndex(combo.findData(a))
        seen = []
        self.w.active_model_changed.connect(seen.append)
        try:
            self.row(a).btn_delete.click()
        finally:
            self.w.active_model_changed.disconnect()
        self.assertEqual(seen, [""])

    def test_card_rebuild_does_not_emit_a_false_switch(self):
        self.add("A")
        a = self.pid(0)
        combo = self.w.settings_combo_lora_active
        combo.setCurrentIndex(combo.findData(a))
        seen = []
        self.w.active_model_changed.connect(seen.append)
        try:
            self.w._refresh_lora_models_card()
        finally:
            self.w.active_model_changed.disconnect()
        self.assertEqual(seen, [])

    def test_field_change_emits_model_presets_changed(self):
        self.add("A")
        row = self.expand(self.model_rows()[0])
        seen = []
        self.w.model_presets_changed.connect(lambda: seen.append(True))
        try:
            self.set_cfg(row, "4.5")
        finally:
            self.w.model_presets_changed.disconnect()
        self.assertEqual(len(seen), 1)


# =====================================================================
#                              Import
# =====================================================================
class TestImportRefresh(ModelsCase):
    def test_a_signal_from_library_rebuilds_the_rows(self):
        add_lora_profile(self.data_dir, "FromImport")
        self.w.tab_library.lora_profiles_changed.emit()
        self.assertEqual(self.row_names(), ["FromImport"])
        self.assertEqual(self.w.settings_combo_lora_active.itemText(1), "FromImport")


if __name__ == "__main__":
    unittest.main()
