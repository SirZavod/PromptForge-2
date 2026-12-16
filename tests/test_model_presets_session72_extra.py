"""Session 72 extra tests (D33): model files are picked through a
two-row dropdown + assign dialog, never typed.

    QT_QPA_PLATFORM=offscreen python -m pytest tests/test_model_presets_session72_extra.py -q

Headless only. The MainWindow fixture runs against a TEMP root, so the
developer's own `prompt_forge_data` is never touched.
"""
import os
import shutil
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QFontMetrics, QWheelEvent
from PyQt6.QtWidgets import QApplication, QDialog, QLabel

_app = QApplication.instance() or QApplication(sys.argv)

import main as main_module
from backend.constants import ACTIVE_LORA_PROFILE_SETTING
from backend.file_manager import get_model_preset, update_lora_profile_fields
from tests.test_model_presets_session71 import FakeClient
from ui.dialogs.lora_assign_dialog import LoraAssignDialog
from ui.widgets.model_file_select import (
    ASSIGN_ROW,
    VALUE_ROW,
    ModelFileSelect,
    elide_middle,
)
from workers.comfy_worker import collect_model_files

FILES = [
    "flux1-dev.safetensors",
    "flux1-dev-kv.safetensors",
    "sdxl_base.safetensors",
    "sub\\t5xxl_fp16.safetensors",
]


# =====================================================================
#                           ModelFileSelect
# =====================================================================
class TestModelFileSelect(unittest.TestCase):
    def make(self, value="", files=None, known=True):
        combo = ModelFileSelect("Assign diffusion model",
                                "Select a diffusion model:")
        if files is not None:
            combo.set_files(files, known=known)
        if value:
            combo.set_value(value)
        return combo

    def test_empty_field_shows_workflow_default(self):
        combo = self.make()
        self.assertEqual(combo.value(), "")
        self.assertEqual(combo.currentIndex(), 0)
        self.assertEqual(combo.currentText(), "Workflow default")
        self.assertFalse(combo.isEditable())

    def test_set_value_shows_the_name_without_emitting(self):
        combo = self.make()
        seen = []
        combo.value_changed.connect(seen.append)
        combo.set_value("flux1-dev-kv.safetensors")
        self.assertEqual(combo.value(), "flux1-dev-kv.safetensors")
        self.assertEqual(combo.currentIndex(), VALUE_ROW)
        self.assertEqual(combo.currentText(), "flux1-dev-kv.safetensors")
        self.assertEqual(seen, [])

    def test_the_popup_always_has_exactly_two_visible_rows(self):
        for value in ("", "flux1-dev.safetensors"):
            with self.subTest(value=value):
                combo = self.make(value=value, files=FILES)
                self.assertEqual(combo.count(), 3)  # + hidden value row
                self.assertFalse(combo.view().isRowHidden(0))
                self.assertFalse(combo.view().isRowHidden(ASSIGN_ROW))
                self.assertTrue(combo.view().isRowHidden(VALUE_ROW))

    def test_workflow_default_clears_and_emits_once(self):
        combo = self.make(value="a.safetensors", files=["a.safetensors"])
        seen = []
        combo.value_changed.connect(seen.append)
        combo.activated.emit(0)
        self.assertEqual(combo.value(), "")
        self.assertEqual(combo.currentIndex(), 0)
        self.assertEqual(seen, [""])

    def test_workflow_default_emits_nothing_when_already_empty(self):
        combo = self.make()
        seen = []
        combo.value_changed.connect(seen.append)
        combo.activated.emit(0)
        self.assertEqual(seen, [])

    def test_assign_ok_saves_the_chosen_file(self):
        combo = self.make(value="old.safetensors", files=FILES)
        seen = []
        combo.value_changed.connect(seen.append)
        with patch.object(LoraAssignDialog, "get_selected_file",
                          return_value="flux1-dev-kv.safetensors") as dialog:
            combo.activated.emit(ASSIGN_ROW)
        self.assertEqual(combo.value(), "flux1-dev-kv.safetensors")
        self.assertEqual(combo.currentIndex(), VALUE_ROW)
        self.assertEqual(combo.itemText(VALUE_ROW), "flux1-dev-kv.safetensors")
        self.assertEqual(seen, ["flux1-dev-kv.safetensors"])
        dialog.assert_called_once()
        self.assertEqual(dialog.call_args.args[2], "Assign diffusion model")

    def test_assign_cancel_restores_the_previous_value(self):
        combo = self.make(value="old.safetensors", files=FILES)
        seen = []
        combo.value_changed.connect(seen.append)
        with patch.object(LoraAssignDialog, "get_selected_file",
                          return_value=None):
            combo.activated.emit(ASSIGN_ROW)
        self.assertEqual(combo.value(), "old.safetensors")
        self.assertEqual(combo.currentIndex(), VALUE_ROW)
        self.assertEqual(seen, [])

    def test_disabled_assign_does_not_open_the_dialog(self):
        combo = self.make(files=FILES)
        combo.set_assign_enabled(False)
        with patch.object(LoraAssignDialog, "get_selected_file") as dialog:
            combo.activated.emit(ASSIGN_ROW)
        dialog.assert_not_called()
        self.assertEqual(combo.currentIndex(), 0)
        self.assertFalse(combo.model().item(ASSIGN_ROW).isEnabled())

    def test_a_stored_value_missing_from_the_list_is_kept_and_marked(self):
        combo = self.make(value="ghost.gguf", files=FILES)
        self.assertEqual(combo.value(), "ghost.gguf")
        self.assertTrue(combo.is_missing())
        self.assertIn("not found in ComfyUI's list", combo.toolTip())

    def test_an_unknown_list_does_not_mark_the_value_missing(self):
        combo = self.make(value="saved.safetensors", files=[], known=False)
        self.assertFalse(combo.is_missing())
        combo.set_files(FILES, known=True)
        self.assertTrue(combo.is_missing())
        self.assertEqual(combo.value(), "saved.safetensors")

    def test_a_list_refresh_keeps_the_value(self):
        combo = self.make(value="a.safetensors", files=["a.safetensors"])
        combo.set_files(["b.safetensors"], known=True)
        self.assertEqual(combo.value(), "a.safetensors")
        self.assertEqual(combo.currentText(), "a.safetensors")

    def test_the_wheel_does_not_change_the_value(self):
        combo = self.make(files=FILES)
        event = QWheelEvent(
            combo.rect().center().toPointF(),
            combo.mapToGlobal(combo.rect().center()).toPointF(),
            combo.rect().center(), combo.rect().center() + combo.rect().center(),
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase, False)
        combo.wheelEvent(event)
        self.assertFalse(event.isAccepted())
        self.assertEqual(combo.currentIndex(), 0)

    def test_middle_elision_keeps_the_tail_of_a_long_name(self):
        metrics = QFontMetrics(self.make().font())
        text = "flux1-dev-kv-9b.safetensors"
        elided = elide_middle(text, 280, metrics)
        self.assertNotEqual(elided, text)
        self.assertIn("…", elided)
        self.assertTrue(elided.endswith("safetensors"))
        self.assertTrue(elided.startswith("flux1"))


# =====================================================================
#                          Assign dialog
# =====================================================================
class TestAssignDialog(unittest.TestCase):
    def make(self, current=None):
        return LoraAssignDialog(
            FILES, title="Assign diffusion model",
            prompt="Select a diffusion model:", current=current,
            file_mode=True)

    def test_preselects_the_current_value_and_shows_it_in_full(self):
        dlg = self.make(current="flux1-dev-kv.safetensors")
        self.assertEqual(dlg.list_widget.currentItem().text(),
                         "flux1-dev-kv.safetensors")
        self.assertEqual(dlg.lbl_full_name.text(),
                         "flux1-dev-kv.safetensors")

    def test_search_filters_and_clearing_restores_the_preselect(self):
        dlg = self.make(current="flux1-dev-kv.safetensors")
        dlg.ent_search.setText("kv")
        self.assertEqual(dlg.list_widget.count(), 1)
        self.assertEqual(dlg.list_widget.item(0).text(),
                         "flux1-dev-kv.safetensors")
        dlg.ent_search.setText("")
        self.assertEqual(dlg.list_widget.count(), len(FILES))
        self.assertEqual(dlg.list_widget.currentItem().text(),
                         "flux1-dev-kv.safetensors")

    def test_full_name_label_follows_the_highlighted_row(self):
        dlg = self.make()
        dlg.list_widget.setCurrentRow(1)
        self.assertEqual(dlg.lbl_full_name.text(), FILES[1])
        dlg.list_widget.clearSelection()
        dlg.list_widget.setCurrentRow(-1)
        self.assertEqual(dlg.lbl_full_name.text(), "")

    def test_rows_are_middle_elided_and_carry_the_full_tooltip(self):
        dlg = self.make()
        self.assertEqual(dlg.list_widget.textElideMode(),
                         Qt.TextElideMode.ElideMiddle)
        self.assertEqual(dlg.list_widget.item(0).toolTip(), FILES[0])

    def test_double_click_accepts_the_row(self):
        dlg = self.make()
        item = dlg.list_widget.item(0)
        dlg.list_widget.setCurrentItem(item)
        dlg.list_widget.itemDoubleClicked.emit(item)
        self.assertEqual(dlg._chosen, FILES[0])
        self.assertEqual(dlg.result(),
                         int(QDialog.DialogCode.Accepted))

    def test_assign_with_nothing_selected_does_nothing(self):
        dlg = self.make()
        dlg.list_widget.clearSelection()
        dlg.list_widget.setCurrentRow(-1)
        dlg._commit()
        self.assertIsNone(dlg._chosen)
        self.assertNotEqual(dlg.result(),
                            int(QDialog.DialogCode.Accepted))

    def test_cancel_returns_none(self):
        with patch.object(LoraAssignDialog, "exec",
                          return_value=QDialog.DialogCode.Rejected):
            self.assertIsNone(
                LoraAssignDialog.get_selected_file(
                    None, FILES, "Assign diffusion model", "Select:"))

    def test_accept_returns_the_chosen_file(self):
        def fake_exec(dlg):
            dlg.list_widget.setCurrentRow(2)
            dlg._commit()
            return dlg.result()

        with patch.object(LoraAssignDialog, "exec", fake_exec):
            chosen = LoraAssignDialog.get_selected_file(
                None, FILES, "Assign diffusion model", "Select:",
                current=FILES[0])
        self.assertEqual(chosen, FILES[2])

    def test_lora_dialog_defaults_are_unchanged(self):
        dlg = LoraAssignDialog(["a.safetensors", "b.safetensors"])
        self.assertEqual(dlg.windowTitle(), "Assign LoRA")
        self.assertEqual(dlg.list_widget.count(), 2)
        self.assertIsNone(dlg.list_widget.currentItem())
        self.assertIsNone(dlg.lbl_full_name)
        self.assertNotEqual(dlg.list_widget.textElideMode(),
                            Qt.TextElideMode.ElideMiddle)
        with patch.object(LoraAssignDialog, "exec",
                          return_value=QDialog.DialogCode.Rejected):
            self.assertIsNone(LoraAssignDialog.get_selected_lora(
                None, ["a.safetensors"]))


# =====================================================================
#                          MainWindow fixture
# =====================================================================
_SHARED = {}


def setUpModule():
    _SHARED["root"] = tempfile.mkdtemp(prefix="pf_s72x_")
    _SHARED["patch"] = patch.object(
        main_module, "_app_root_dir", lambda: _SHARED["root"])
    _SHARED["patch"].start()
    _SHARED["w"] = main_module.MainWindow()
    # Never start a real network thread from these tests.
    _SHARED["w"]._request_model_files = lambda: None
    _SHARED["w"]._model_files_loading = False
    # Session 85 (D64): file-widget behaviour is tested from the connected
    # state; the offline gating lives in test_models_offline_session85.py.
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


class RowCase(unittest.TestCase):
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
        self._patches = [
            patch.object(main_module.themed_message_box, "warning",
                         lambda *a, **k: self.warnings.append(
                             a[2] if len(a) > 2 else "")),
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

    def pid(self, index=0):
        from backend.file_manager import load_lora_profiles
        return load_lora_profiles(self.data_dir)[index]["id"]

    def row(self, profile_id):
        return self.w._model_rows[profile_id]

    def expand(self, row):
        row.set_expanded(True)
        return row

    def apply_state(self, **kwargs):
        state = collect_model_files(FakeClient(**kwargs))
        self.w._apply_model_files_state(state)
        return state

    def assign(self, row, field, value):
        combo = getattr(row, f"combo_{field}")
        with patch.object(LoraAssignDialog, "get_selected_file",
                          return_value=value):
            combo.activated.emit(ASSIGN_ROW)


# =====================================================================
#               Card body offline (Session 85, D64)
# =====================================================================
class TestModelsCardOffline(RowCase):
    def tearDown(self):
        self.w.tab_builder.comfy_connected = True
        self.w._refresh_models_card_visibility()
        super().tearDown()

    def test_card_body_stays_visible_while_disconnected(self):
        self.w.tab_builder.comfy_connected = False
        self.w._refresh_models_card_visibility()
        self.assertFalse(self.w.lbl_models_offline_note.isHidden())
        self.assertFalse(self.w.settings_combo_lora_active.isHidden())
        self.assertFalse(self.w.settings_btn_lora_add.isHidden())
        self.assertFalse(self.w.settings_ent_model_filter.isHidden())

    def test_only_the_comfyui_widgets_are_disabled(self):
        self.add("Anima")
        row = self.expand(self.row(self.pid(0)))
        self.w.tab_builder.comfy_connected = False
        self.w._refresh_models_card_visibility()
        self.assertFalse(row.combo_diffusion.isEnabled())
        self.assertFalse(row.combo_clip.isEnabled())
        self.assertFalse(row.combo_vae.isEnabled())
        # Steps / CFG are not ComfyUI lists; they stay editable.
        self.assertTrue(row.edit_steps.isEnabled())
        self.assertTrue(row.edit_cfg.isEnabled())

    def test_reconnecting_restores_the_widgets(self):
        self.add("Anima")
        row = self.expand(self.row(self.pid(0)))
        self.apply_state(files={"diffusion": ["a.safetensors"],
                                "clip": ["c.safetensors"], "vae": ["v.pt"]})
        self.w.tab_builder.comfy_connected = False
        self.w._refresh_models_card_visibility()
        self.assertFalse(row.combo_diffusion.isEnabled())
        self.w.tab_builder.comfy_connected = True
        self.w._refresh_models_card_visibility()
        self.assertTrue(row.combo_diffusion.isEnabled())

    def test_connection_signal_updates_the_note(self):
        self.w.tab_builder.comfy_connected = True
        self.w._on_comfy_connection_changed(True)
        self.assertTrue(self.w.lbl_models_offline_note.isHidden())
        self.w.tab_builder.comfy_connected = False
        self.w._on_comfy_connection_changed(False)
        self.assertFalse(self.w.lbl_models_offline_note.isHidden())

    def test_heading_is_still_models(self):
        card = self.w.lbl_models_offline_note.parentWidget().parentWidget()
        first = card.layout().itemAt(0).widget()
        self.assertEqual(first.text(), "Models")


# =====================================================================
#                      File fields inside a row
# =====================================================================
class TestRowFields(RowCase):
    def test_default_and_model_rows_use_the_two_row_picker(self):
        self.add("Anima")
        for row in (self.row(""), self.row(self.pid(0))):
            row = self.expand(row)
            for attr in ("combo_diffusion", "combo_clip", "combo_vae"):
                combo = getattr(row, attr)
                self.assertIsInstance(combo, ModelFileSelect)
                self.assertFalse(combo.isEditable())
                self.assertEqual(combo.count(), 3)
                self.assertTrue(combo.view().isRowHidden(VALUE_ROW))

    def test_assign_saves_and_emits_field_changed_once(self):
        self.add("Anima")
        row = self.expand(self.row(self.pid(0)))
        self.apply_state(files={"diffusion": FILES, "clip": [], "vae": []})
        seen = []
        row.field_changed.connect(seen.append)
        self.assign(row, "diffusion", "flux1-dev-kv.safetensors")
        self.assertEqual(seen, [{"diffusion_model": "flux1-dev-kv.safetensors"}])
        self.assertEqual(
            get_model_preset(self.data_dir, self.pid(0))["diffusion_model"],
            "flux1-dev-kv.safetensors")
        self.assertEqual(row.combo_diffusion.currentText(),
                         "flux1-dev-kv.safetensors")

    def test_cancel_keeps_the_previous_value_and_emits_nothing(self):
        self.add("Anima")
        update_lora_profile_fields(self.data_dir, self.pid(0),
                                   clip="old.safetensors")
        self.w._refresh_lora_models_card()
        row = self.expand(self.row(self.pid(0)))
        self.apply_state(files={"diffusion": [], "clip": ["old.safetensors"],
                                "vae": []})
        seen = []
        row.field_changed.connect(seen.append)
        with patch.object(LoraAssignDialog, "get_selected_file",
                          return_value=None):
            row.combo_clip.activated.emit(ASSIGN_ROW)
        self.assertEqual(seen, [])
        self.assertEqual(row.combo_clip.value(), "old.safetensors")
        self.assertEqual(
            get_model_preset(self.data_dir, self.pid(0))["clip"],
            "old.safetensors")

    def test_each_field_uses_its_own_dialog_text(self):
        self.add("Anima")
        row = self.expand(self.row(self.pid(0)))
        self.apply_state(files={"diffusion": FILES, "clip": FILES, "vae": FILES})
        calls = []

        def fake(parent, files, title, prompt, current=None):
            calls.append((title, prompt, current))
            return "picked.safetensors"

        with patch.object(LoraAssignDialog, "get_selected_file", fake):
            for attr in ("combo_diffusion", "combo_clip", "combo_vae"):
                getattr(row, attr).activated.emit(ASSIGN_ROW)
        self.assertEqual([c[0] for c in calls], [
            "Assign diffusion model", "Assign text encoder", "Assign VAE"])
        for title, prompt, _current in calls:
            self.assertTrue(title.startswith("Assign "))
            self.assertIn("Select a", prompt)
        preset = get_model_preset(self.data_dir, self.pid(0))
        self.assertEqual(preset["diffusion_model"], "picked.safetensors")
        self.assertEqual(preset["clip"], "picked.safetensors")
        self.assertEqual(preset["vae"], "picked.safetensors")

    def test_offline_shows_the_value_and_disables_the_field(self):
        self.add("Anima")
        update_lora_profile_fields(self.data_dir, self.pid(0),
                                   diffusion_model="saved.safetensors")
        self.w._refresh_lora_models_card()
        row = self.expand(self.row(self.pid(0)))
        state = self.apply_state(online=False)
        self.assertEqual(state["status"], "offline")
        self.assertEqual(row.combo_diffusion.currentText(), "saved.safetensors")
        # Session 85 (D64): offline disables the picker instead of only
        # the Assign entry.
        self.assertFalse(row.combo_diffusion.isEnabled())
        self.assertFalse(row.combo_diffusion.is_assign_enabled())

    def test_loading_disables_the_fields_until_the_list_arrives(self):
        self.add("Anima")
        row = self.expand(self.row(self.pid(0)))
        self.assertIn("Loading", row.lbl_note.text())
        self.assertFalse(row.combo_diffusion.isEnabled())
        self.apply_state(files={"diffusion": FILES, "clip": [], "vae": []})
        self.assertTrue(row.combo_diffusion.isEnabled())
        self.assertTrue(row.combo_diffusion.is_assign_enabled())
        self.assertTrue(row.lbl_note.isHidden())

    def test_old_pack_disables_all_three_fields(self):
        self.add("Anima")
        row = self.expand(self.row(self.pid(0)))
        state = self.apply_state(new_pack=False)
        self.assertEqual(state["status"], "old_pack")
        self.assertIn("Update", row.lbl_note.text())
        for attr in ("combo_diffusion", "combo_clip", "combo_vae"):
            self.assertFalse(getattr(row, attr).isEnabled())

    def test_a_missing_stored_value_is_kept_and_marked(self):
        self.add("Anima")
        update_lora_profile_fields(self.data_dir, self.pid(0),
                                   vae="vanished.pt")
        self.w._refresh_lora_models_card()
        row = self.expand(self.row(self.pid(0)))
        self.apply_state(files={"diffusion": FILES, "clip": [],
                                "vae": ["vae.pt"]})
        self.assertEqual(row.combo_vae.value(), "vanished.pt")
        self.assertTrue(row.combo_vae.is_missing())
        self.assertIn("not found", row.combo_vae.toolTip())

    def test_apply_preset_syncs_without_emitting(self):
        self.add("Anima")
        row = self.expand(self.row(self.pid(0)))
        self.apply_state(files={"diffusion": FILES, "clip": [], "vae": []})
        seen = []
        row.field_changed.connect(seen.append)
        update_lora_profile_fields(self.data_dir, self.pid(0),
                                   diffusion_model="sanitized.safetensors")
        row.apply_preset(get_model_preset(self.data_dir, self.pid(0)))
        self.assertEqual(row.combo_diffusion.value(), "sanitized.safetensors")
        self.assertEqual(row.combo_diffusion.currentIndex(), VALUE_ROW)
        self.assertEqual(seen, [])

    def test_workflow_default_on_an_empty_field_emits_nothing(self):
        self.add("Anima")
        row = self.expand(self.row(self.pid(0)))
        seen = []
        row.field_changed.connect(seen.append)
        row.combo_diffusion.activated.emit(0)
        self.assertEqual(seen, [])


# =====================================================================
#              The real request path that the bugfix exposed
# =====================================================================
class FakeWorker(QObject):
    files_ready = pyqtSignal(dict)
    finished = pyqtSignal()
    instances = []

    def __init__(self, client, refresh=False):
        super().__init__()
        self.client = client
        self.refresh = refresh
        self.started = False
        FakeWorker.instances.append(self)

    def start(self):
        self.started = True


class TestFileRequestWiring(RowCase):
    def setUp(self):
        super().setUp()
        FakeWorker.instances.clear()
        self.w._model_files_loading = False
        self.w._model_files_worker = None
        self.w._request_model_files = types.MethodType(
            main_module.MainWindow._request_model_files, self.w)

    def tearDown(self):
        self.w._request_model_files = lambda: None
        self.w._model_files_loading = False
        self.w._model_files_worker = None
        super().tearDown()

    def test_request_model_files_builds_the_client_from_settings(self):
        self.assertTrue(hasattr(main_module, "ComfyUIClient"))
        self.w.settings["comfy_host"] = "10.1.2.3"
        self.w.settings["comfy_port"] = 8199
        with patch.object(main_module, "ComfyUIClient") as client_cls, \
                patch.object(main_module, "ModelFilesWorker", FakeWorker):
            client_cls.return_value = object()
            self.w._request_model_files()
            client_cls.assert_called_once_with("10.1.2.3", 8199)
            worker = FakeWorker.instances[-1]
            self.assertTrue(worker.started)
            self.assertTrue(worker.refresh)
            self.assertIs(worker.client, client_cls.return_value)
            self.assertTrue(self.w._model_files_loading)

    def test_expanding_a_row_runs_the_real_request_end_to_end(self):
        self.add("Anima")
        row = self.row(self.pid(0))
        files = {"diffusion": ["real.safetensors"],
                 "clip": ["t5xxl.safetensors"], "vae": ["vae.pt"]}
        with patch.object(main_module, "ComfyUIClient"), \
                patch.object(main_module, "ModelFilesWorker", FakeWorker):
            row.set_expanded(True)
            worker = FakeWorker.instances[-1]
            self.assertIs(self.w._model_files_worker, worker)
            worker.files_ready.emit({"status": "ok", "files": files,
                                     "message": ""})
            worker.finished.emit()
        self.assertEqual(row.combo_diffusion._files, ["real.safetensors"])
        self.assertEqual(row.combo_clip._files, ["t5xxl.safetensors"])
        self.assertTrue(row.combo_diffusion.is_assign_enabled())
        self.assertTrue(row.lbl_note.isHidden())
        self.assertFalse(self.w._model_files_loading)


if __name__ == "__main__":
    unittest.main()
