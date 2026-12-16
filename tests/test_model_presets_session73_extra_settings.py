"""Session 73 extra tests, checkpoint B (Settings): the text encoder
type, sampler and scheduler pickers in the Models card (D34 / D35 / D37).

One MainWindow is built against a TEMP root, so the developer's own
`prompt_forge_data` is never touched.

    QT_QPA_PLATFORM=offscreen python -m pytest tests/test_model_presets_session73_extra_settings.py -q
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QLabel

_app = QApplication.instance() or QApplication(sys.argv)

import main as main_module
from backend.constants import ACTIVE_LORA_PROFILE_SETTING
from backend.file_manager import get_model_preset, update_lora_profile_fields
from tests.test_model_presets_session71 import FakeClient
from ui.dialogs.lora_assign_dialog import LoraAssignDialog
from ui.widgets.model_preset_row import CHOICE_FIELDS, choice_states
from workers.comfy_worker import collect_model_files

_SHARED = {}


def setUpModule():
    _SHARED["root"] = tempfile.mkdtemp(prefix="pf_s73x_")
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


def ok_state(**choices):
    base = {"clip_type": ["stable_diffusion", "qwen_image"],
            "sampler": ["euler", "heun"],
            "scheduler": ["normal", "karras"]}
    base.update(choices)
    return {"status": "ok", "message": "",
            "files": {"diffusion": ["a.safetensors"], "clip": [], "vae": []},
            "choices": base}


# ------------------------------------------------------- pure helper ----
class TestChoiceStates(unittest.TestCase):
    def test_loading(self):
        states = choice_states(None)
        for field in CHOICE_FIELDS:
            self.assertEqual(states[field][0], [])
            self.assertIn("Loading", states[field][1])

    def test_a_state_without_choices_is_unknown(self):
        self.assertIsNone(choice_states({"status": "ok", "files": {}}))

    def test_lists_are_passed_through_without_a_note(self):
        states = choice_states(ok_state())
        self.assertEqual(states["sampler"], (["euler", "heun"], ""))
        self.assertEqual(states["clip_type"][1], "")

    def test_non_strings_and_blanks_are_dropped(self):
        states = choice_states(ok_state(sampler=["euler", "", None, 3]))
        self.assertEqual(states["sampler"][0], ["euler"])

    def test_empty_list_in_an_ok_state_says_what_is_missing(self):
        states = choice_states(ok_state(sampler=[]))
        self.assertEqual(states["sampler"][0], [])
        self.assertIn("samplers", states["sampler"][1])
        self.assertEqual(states["scheduler"][1], "")

    def test_offline_and_old_pack_use_the_states_own_message(self):
        for status in ("offline", "old_pack"):
            state = {"status": status, "message": "state message",
                     "files": {}, "choices": {"clip_type": [], "sampler": [],
                                              "scheduler": []}}
            for field in CHOICE_FIELDS:
                self.assertEqual(choice_states(state)[field][1],
                                 "state message")

    def test_an_error_state_keeps_its_lists_usable(self):
        state = ok_state()
        state["status"] = "error"
        state["message"] = "could not list files"
        self.assertEqual(choice_states(state)["sampler"], (["euler", "heun"], ""))


# ------------------------------------------------------------- the row --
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

    def add(self, name):
        self.w.settings_ent_lora_new.setText(name)
        self.w.settings_btn_lora_add.click()

    def pid(self, index=0):
        from backend.file_manager import load_lora_profiles
        return load_lora_profiles(self.data_dir)[index]["id"]

    def row(self, profile_id):
        return self.w._model_rows[profile_id]

    def expanded(self, pid=None):
        if pid is None:
            self.add("Qwen")
            pid = self.pid(0)
        row = self.row(pid)
        row.set_expanded(True)
        return row

    def apply(self, state):
        self.w._apply_model_files_state(state)

    def combos(self, row):
        return (row.combo_clip_type, row.combo_sampler, row.combo_scheduler)


class TestLayout(RowCase):
    def test_rows_appear_in_the_planned_order(self):
        row = self.expanded()
        grid = row.body.layout().itemAt(1).layout()
        labels = {}
        for index in range(grid.count()):
            item = grid.itemAt(index)
            widget = item.widget()
            if isinstance(widget, QLabel) and widget.text().endswith(":"):
                labels[grid.getItemPosition(index)[0]] = widget.text()
        ordered = [labels[r] for r in sorted(labels)]
        self.assertEqual(ordered[:8], [
            "Diffusion model:", "Text encoder:", "Text encoder type:",
            "VAE:", "Steps:", "CFG:", "Sampler:", "Scheduler:"])

    def test_default_row_has_the_fields_too(self):
        default = self.row("")
        default.set_expanded(True)
        self.apply(ok_state())
        for combo in self.combos(default):
            self.assertTrue(combo.isEnabled())
            self.assertTrue(combo.is_assign_enabled())
        self.assertEqual(default.combo_sampler._files, ["euler", "heun"])


class TestEnabling(RowCase):
    def test_disabled_while_loading(self):
        row = self.expanded()
        self.assertIn("Loading", row.lbl_note.text())
        for combo in self.combos(row):
            self.assertFalse(combo.isEnabled())

    def test_lists_enable_all_three(self):
        row = self.expanded()
        self.apply(ok_state())
        for combo in self.combos(row):
            self.assertTrue(combo.isEnabled())
            self.assertTrue(combo.is_assign_enabled())
        self.assertEqual(row.combo_sampler._files, ["euler", "heun"])
        self.assertEqual(row.combo_clip_type._files,
                         ["stable_diffusion", "qwen_image"])
        self.assertTrue(row.lbl_note.isHidden())

    def test_old_pack_disables_only_the_type(self):
        row = self.expanded()
        state = collect_model_files(FakeClient(new_pack=False))
        self.assertEqual(state["status"], "old_pack")
        self.apply(state)
        self.assertFalse(row.combo_clip_type.isEnabled())
        self.assertTrue(row.combo_sampler.isEnabled())
        self.assertTrue(row.combo_scheduler.isEnabled())
        self.assertIn(state["message"], row.lbl_note.text())

    def test_offline_disables_all_three_and_keeps_the_values(self):
        row = self.expanded()
        update_lora_profile_fields(self.data_dir, self.pid(0),
                                   sampler="euler")
        row.apply_preset(get_model_preset(self.data_dir, self.pid(0)))
        self.apply(collect_model_files(FakeClient(online=False)))
        for combo in self.combos(row):
            self.assertFalse(combo.isEnabled())
        self.assertEqual(row.combo_sampler.currentText(), "euler")

    def test_one_empty_list_disables_only_its_field(self):
        row = self.expanded()
        self.apply(ok_state(sampler=[]))
        self.assertTrue(row.combo_clip_type.isEnabled())
        self.assertFalse(row.combo_sampler.isEnabled())
        self.assertTrue(row.combo_scheduler.isEnabled())
        self.assertIn("samplers", row.lbl_note.text())

    def test_a_legacy_state_without_choices_changes_nothing(self):
        row = self.expanded()
        state = ok_state()
        del state["choices"]
        self.apply(state)
        for combo in self.combos(row):
            self.assertFalse(combo.isEnabled())

    def test_a_newly_expanded_row_uses_the_cached_state(self):
        self.add("A")
        self.add("B")
        self.apply(ok_state())
        row = self.expanded(self.pid(1))
        self.assertTrue(row.combo_sampler.isEnabled())
        self.assertEqual(row.combo_sampler._files, ["euler", "heun"])

    def test_the_real_request_state_reaches_the_pickers(self):
        row = self.expanded()
        self.apply(collect_model_files(FakeClient()))
        self.assertEqual(row.combo_sampler._files, ["euler", "dpmpp_2m"])
        self.assertEqual(row.combo_scheduler._files, ["normal", "karras"])
        self.assertEqual(row.combo_clip_type._files,
                         ["stable_diffusion", "qwen_image"])


class TestStoredValues(RowCase):
    def test_a_stored_value_shows_and_a_missing_one_is_flagged(self):
        self.add("Qwen")
        pid = self.pid(0)
        update_lora_profile_fields(
            self.data_dir, pid, clip_type="qwen_image", sampler="ghost",
            scheduler="karras")
        self.w._refresh_lora_models_card()
        row = self.expanded(pid)
        self.apply(ok_state())
        self.assertEqual(row.combo_clip_type.currentText(), "qwen_image")
        self.assertFalse(row.combo_clip_type.is_missing())
        self.assertEqual(row.combo_sampler.currentText(), "ghost")
        self.assertTrue(row.combo_sampler.is_missing())
        self.assertFalse(row.combo_scheduler.is_missing())

    def test_nothing_is_flagged_while_the_list_is_unknown(self):
        self.add("Qwen")
        pid = self.pid(0)
        update_lora_profile_fields(self.data_dir, pid, sampler="euler")
        self.w._refresh_lora_models_card()
        row = self.expanded(pid)
        self.assertFalse(row.combo_sampler.is_missing())
        self.apply(ok_state(sampler=[]))
        self.assertFalse(row.combo_sampler.is_missing())
        self.assertEqual(row.combo_sampler.currentText(), "euler")


class TestAssigning(RowCase):
    def assign(self, combo, chosen):
        with patch.object(LoraAssignDialog, "get_selected_file",
                          return_value=chosen) as dialog:
            combo.activated.emit(1)
        return dialog

    def test_assign_persists_each_field_independently(self):
        row = self.expanded()
        self.apply(ok_state())
        pid = self.pid(0)
        self.assign(row.combo_clip_type, "qwen_image")
        self.assign(row.combo_sampler, "heun")
        self.assign(row.combo_scheduler, "karras")
        preset = get_model_preset(self.data_dir, pid)
        self.assertEqual(
            (preset["clip_type"], preset["sampler"], preset["scheduler"]),
            ("qwen_image", "heun", "karras"))
        # Other preset fields were not disturbed.
        self.assertEqual(preset["diffusion_model"], "")
        self.assertIsNone(preset["steps"])

    def test_dialog_titles_and_lists(self):
        row = self.expanded()
        self.apply(ok_state())
        calls = {}
        for combo, title in ((row.combo_clip_type, "Assign text encoder type"),
                             (row.combo_sampler, "Assign sampler"),
                             (row.combo_scheduler, "Assign scheduler")):
            dialog = self.assign(combo, None)
            args = dialog.call_args.args
            calls[title] = (args[1], args[2])
            self.assertEqual(args[2], title)
        self.assertEqual(calls["Assign sampler"][0], ["euler", "heun"])
        self.assertEqual(calls["Assign scheduler"][0], ["normal", "karras"])

    def test_cancel_changes_nothing(self):
        row = self.expanded()
        self.apply(ok_state())
        self.assign(row.combo_sampler, None)
        self.assertEqual(get_model_preset(self.data_dir, self.pid(0))["sampler"], "")

    def test_workflow_default_clears_the_field(self):
        row = self.expanded()
        self.apply(ok_state())
        self.assign(row.combo_sampler, "heun")
        row.combo_sampler.activated.emit(0)
        self.assertEqual(get_model_preset(self.data_dir, self.pid(0))["sampler"], "")
        self.assertEqual(row.combo_sampler.currentText(), "Workflow default")

    def test_a_disabled_picker_cannot_open_the_dialog(self):
        row = self.expanded()
        self.apply(ok_state(sampler=[]))
        dialog = self.assign(row.combo_sampler, "euler")
        dialog.assert_not_called()
        self.assertEqual(get_model_preset(self.data_dir, self.pid(0))["sampler"], "")

    def test_default_preset_is_editable_too(self):
        default = self.row("")
        default.set_expanded(True)
        self.apply(ok_state())
        self.assign(default.combo_scheduler, "karras")
        self.assertEqual(
            get_model_preset(self.data_dir, None)["scheduler"], "karras")

    def test_the_wheel_does_not_change_a_choice(self):
        row = self.expanded()
        self.apply(ok_state())
        self.assign(row.combo_sampler, "heun")
        event = MagicMock()
        row.combo_sampler.wheelEvent(event)
        event.ignore.assert_called_once()
        self.assertEqual(row.combo_sampler.value(), "heun")


if __name__ == "__main__":
    unittest.main()
