"""Session 66 tests: LoRA models in the UI.

Two halves:
- Library: the "Model:" selector on the LoRA row (hidden without models;
  retargets Assign / Clear / strength at the chosen model; sticky across
  entries; survives Save / Duplicate; reloads after a model is deleted;
  dependency report names the model; import brings models along).
- Settings: the "LoRA models" card (add / rename / delete with limits and
  confirmation, Active model selector persisted live, renamable Default).

The Settings half builds a real MainWindow against a TEMP root (the
module-level `_app_root_dir` is patched) so the developer's own
`prompt_forge_data` is never read or written.

    QT_QPA_PLATFORM=offscreen python -m unittest tests.test_lora_models_ui_session66 -v
"""
import json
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


def _wait_io(tab, timeout=15.0):
    """Session 90: import now runs on a worker thread; pump the event loop
    until the tab is idle so the report is filled before we assert."""
    import time
    deadline = time.time() + timeout
    while getattr(tab, "_io_worker", None) is not None and time.time() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)
    QApplication.processEvents()


import main as main_module
from backend.constants import (
    ACTIVE_LORA_PROFILE_SETTING,
    CATEGORIES,
    MAX_LORA_PROFILES,
)
from backend.file_manager import (
    add_lora_profile,
    delete_lora_profile,
    export_library,
    init_folders,
    load_library_meta,
    load_lora_profiles,
    save_library_meta,
    save_lora_profiles,
    set_lora_binding,
)
from ui.dialogs import themed_message_box
from ui.tabs import library_tab as library_module
from tests.test_library_variations_session59 import LibraryVariationCase, _touch

YES = QMessageBox.StandardButton.Yes
NO = QMessageBox.StandardButton.No
OLD = "Old\\a.safetensors"
NEW = "New\\a.safetensors"


def pump():
    """Runs queued single-shot timers (the model selector re-renders on
    the next event-loop turn)."""
    for _ in range(3):
        _app.processEvents()


def meta(data_dir, name, category="characters"):
    return load_library_meta(data_dir, category, name)


class LibraryModelCase(LibraryVariationCase):
    def setUp(self):
        super().setUp()
        self.tab._available_loras = [OLD, NEW]
        self.tab.comfy_connected = True
        self.tab._refresh_lib_lora_visibility(True)

    def add_model(self, name="Anima"):
        profile = add_lora_profile(self.data_dir, name)
        self.tab.reload_lora_profiles()
        return profile["id"]

    def choose_model(self, profile_id):
        combo = self.tab.combo_lib_lora_model
        combo.setCurrentIndex(combo.findData(profile_id))
        pump()

    def label_text(self):
        from PyQt6.QtWidgets import QLabel
        texts = [w.text() for w in self.tab.layout_lib_lora.parentWidget().findChildren(QLabel)
                 if w.text().startswith("LoRA:")]
        # Replaced labels are only deleteLater()'d, so the live one is the
        # last child created.
        return texts[-1] if texts else None

    def assign(self, path):
        with patch.object(library_module.LoraAssignDialog, "get_selected_lora",
                          staticmethod(lambda *a, **k: path)):
            self.tab.btn_lib_lora_assign.click()


class TestSelectorVisibility(LibraryModelCase):
    def test_no_models_means_no_selector(self):
        self.select("Alice")
        self.assertIsNone(self.tab.combo_lib_lora_model)
        self.assertEqual(self.label_text(), "LoRA: None")

    def test_selector_lists_default_then_models_in_order(self):
        a = self.add_model("Anima")
        b = self.add_model("Other")
        self.select("Alice")
        combo = self.tab.combo_lib_lora_model
        self.assertEqual([combo.itemText(i) for i in range(combo.count())],
                         ["Default", "Anima", "Other"])
        self.assertEqual([combo.itemData(i) for i in range(combo.count())], [None, a, b])

    def test_selector_ignores_an_old_renamed_default(self):
        # Session 71 (D1): the old setting is ignored; Default is constant.
        self.tab.settings["lora_profile_default_name"] = "Illustrious"
        self.add_model("Anima")
        self.select("Alice")
        self.assertEqual(self.tab.combo_lib_lora_model.itemText(0), "Default")

    def test_selector_sits_in_the_lora_row_after_the_strength_spinner(self):
        self.add_model("Anima")
        self.select("Alice")
        layout = self.tab.layout_lib_lora
        widgets = [layout.itemAt(i).widget() for i in range(layout.count())
                   if layout.itemAt(i).widget() is not None]
        self.assertTrue(widgets[-1].findChild(type(self.tab.combo_lib_lora_model)) is
                        self.tab.combo_lib_lora_model)
        self.assertTrue(widgets[-2].findChild(type(self.tab.spin_lib_lora_strength)) is
                        self.tab.spin_lib_lora_strength)


class TestAssignPerModel(LibraryModelCase):
    def test_default_still_writes_the_legacy_fields(self):
        self.add_model("Anima")
        self.select("Alice")
        self.assign(OLD)
        m = meta(self.data_dir, "Alice")
        self.assertEqual(m["lora"], OLD)
        self.assertEqual(m["loras"], {})

    def test_assign_under_a_model_writes_only_that_binding(self):
        pid = self.add_model("Anima")
        self.select("Alice")
        self.assign(OLD)
        self.choose_model(pid)
        self.assertEqual(self.label_text(), "LoRA: None")
        self.assign(NEW)
        m = meta(self.data_dir, "Alice")
        self.assertEqual(m["lora"], OLD)
        self.assertEqual(m["loras"][pid]["lora"], NEW)
        self.assertEqual(self.label_text(), f"LoRA: {os.path.basename(NEW)}")

    def test_switching_back_shows_default_again(self):
        pid = self.add_model("Anima")
        self.select("Alice")
        self.assign(OLD)
        self.choose_model(pid)
        self.assign(NEW)
        self.choose_model(None)
        self.assertEqual(self.tab.lib_edit_profile, None)
        self.assertIn("a.safetensors", self.label_text())
        self.assertEqual(self.tab._current_lib_lora()[0], OLD)

    def test_clear_under_a_model_keeps_default(self):
        pid = self.add_model("Anima")
        self.select("Alice")
        self.assign(OLD)
        self.choose_model(pid)
        self.assign(NEW)
        self.tab.btn_lib_lora_clear.click()
        m = meta(self.data_dir, "Alice")
        self.assertEqual(m["lora"], OLD)
        self.assertEqual(m["loras"], {})

    def test_strength_is_per_model(self):
        pid = self.add_model("Anima")
        self.select("Alice")
        self.assign(OLD)
        self.tab.spin_lib_lora_strength.setValue(0.6)
        self.choose_model(pid)
        self.assign(NEW)
        self.tab.spin_lib_lora_strength.setValue(0.3)
        m = meta(self.data_dir, "Alice")
        self.assertAlmostEqual(m["lora_strength"], 0.6)
        self.assertAlmostEqual(m["loras"][pid]["strength"], 0.3)
        self.choose_model(None)
        self.assertAlmostEqual(self.tab.spin_lib_lora_strength.value(), 0.6)

    def test_strength_waits_for_an_assign_under_a_model(self):
        pid = self.add_model("Anima")
        self.select("Alice")
        self.choose_model(pid)
        self.assertFalse(self.tab.spin_lib_lora_strength.isEnabled())
        self.assign(NEW)
        self.assertTrue(self.tab.spin_lib_lora_strength.isEnabled())

    def test_default_strength_spinner_stays_editable_without_a_lora(self):
        self.add_model("Anima")
        self.select("Alice")
        self.assertTrue(self.tab.spin_lib_lora_strength.isEnabled())

    def test_selector_is_sticky_across_entries(self):
        pid = self.add_model("Anima")
        self.select("Alice")
        self.choose_model(pid)
        self.assign(NEW)
        self.select("Bob")
        self.assertEqual(self.tab.lib_edit_profile, pid)
        self.assertEqual(self.tab.combo_lib_lora_model.currentData(), pid)
        self.assertEqual(self.label_text(), "LoRA: None")
        self.select("Alice")
        self.assertEqual(self.label_text(), f"LoRA: {os.path.basename(NEW)}")

    def test_variation_gets_its_own_binding(self):
        pid = self.add_model("Anima")
        v = self.make_variation(label="Red")
        self.select(v)
        self.choose_model(pid)
        self.assign(NEW)
        self.assertEqual(meta(self.data_dir, v)["loras"][pid]["lora"], NEW)
        self.assertEqual(meta(self.data_dir, "Alice")["loras"], {})
        self.assertEqual(meta(self.data_dir, v)["variation_of"], "Alice")

    def test_other_editor_writes_do_not_erase_bindings(self):
        pid = self.add_model("Anima")
        self.select("Alice")
        self.choose_model(pid)
        self.assign(NEW)
        # Tags edit + Save goes through save_to_library.
        self.tab.txt_lib_tags.setPlainText("1girl, alice, edited")
        self.tab.save_to_library()
        self.assertEqual(meta(self.data_dir, "Alice")["loras"][pid]["lora"], NEW)

    def test_new_entry_bindings_are_saved_with_the_entry(self):
        pid = self.add_model("Anima")
        self.tab.start_new_library_entry()
        self.tab.ent_lib_name.setText("Carol")
        self.tab.txt_lib_tags.setPlainText("1girl, carol")
        self.choose_model(pid)
        self.assign(NEW)
        self.assertFalse(os.path.exists(
            os.path.join(self.data_dir, "characters", "Carol.meta.json")))
        self.tab.save_to_library()
        self.assertEqual(meta(self.data_dir, "Carol")["loras"][pid]["lora"], NEW)

    def test_new_entry_starts_without_the_previous_entrys_bindings(self):
        pid = self.add_model("Anima")
        self.select("Alice")
        self.choose_model(pid)
        self.assign(NEW)
        self.tab.start_new_library_entry()
        self.assertEqual(self.tab.lib_entry_loras, {})

    def test_duplicate_copies_the_bindings(self):
        pid = self.add_model("Anima")
        self.select("Alice")
        self.choose_model(pid)
        self.assign(NEW)
        self.tab.duplicate_library_entry()
        copies = [n for n in os.listdir(os.path.join(self.data_dir, "characters"))
                  if n.endswith(".meta.json") and n != "Alice.meta.json"]
        self.assertEqual(len(copies), 1)
        copy_name = copies[0][:-len(".meta.json")]
        self.assertEqual(meta(self.data_dir, copy_name)["loras"][pid]["lora"], NEW)


class TestModelListChanges(LibraryModelCase):
    def test_deleting_the_edited_model_resets_the_selector_and_does_not_resurrect_it(self):
        pid = self.add_model("Anima")
        self.select("Alice")
        self.choose_model(pid)
        self.assign(NEW)
        delete_lora_profile(self.data_dir, pid)
        self.tab.reload_lora_profiles()
        self.assertIsNone(self.tab.lib_edit_profile)
        self.assertIsNone(self.tab.combo_lib_lora_model)
        self.assertEqual(self.tab.lib_entry_loras, {})
        # A later write from the editor must not bring the pruned binding back.
        self.assign(OLD)
        self.assertEqual(meta(self.data_dir, "Alice")["loras"], {})

    def test_deleting_another_model_keeps_the_selection(self):
        a = self.add_model("Anima")
        b = self.add_model("Other")
        self.select("Alice")
        self.choose_model(a)
        delete_lora_profile(self.data_dir, b)
        self.tab.reload_lora_profiles()
        self.assertEqual(self.tab.lib_edit_profile, a)

    def test_rename_is_reflected_without_touching_entries(self):
        pid = self.add_model("Anima")
        self.select("Alice")
        self.choose_model(pid)
        self.assign(NEW)
        before = meta(self.data_dir, "Alice")
        profiles = load_lora_profiles(self.data_dir)
        profiles[0]["name"] = "Anima 3"
        save_lora_profiles(self.data_dir, profiles)
        self.tab.reload_lora_profiles()
        self.assertEqual(self.tab.combo_lib_lora_model.itemText(1), "Anima 3")
        self.assertEqual(meta(self.data_dir, "Alice"), before)


class TestOpenEntryAfterCandidateApply(LibraryModelCase):
    """Regression: a re-point applied from the dependency dialog must not be
    undone by the stale editor state on the next edit."""

    def test_default_binding_survives_a_later_edit(self):
        self.select("Alice")
        self.assign(OLD)
        self.tab._apply_lora_candidate_and_refresh(OLD, NEW, [("characters", "Alice")])
        self.assertEqual(self.tab.lib_entry_lora, NEW)
        self.tab.spin_lib_lora_strength.setValue(0.5)
        self.assertEqual(meta(self.data_dir, "Alice")["lora"], NEW)

    def test_model_binding_survives_a_later_edit(self):
        pid = self.add_model("Anima")
        self.select("Alice")
        self.choose_model(pid)
        self.assign(OLD)
        self.tab._apply_lora_candidate_and_refresh(OLD, NEW, [("characters", "Alice")])
        self.assertEqual(self.tab.lib_entry_loras[pid]["lora"], NEW)
        self.tab.spin_lib_lora_strength.setValue(0.5)
        self.assertEqual(meta(self.data_dir, "Alice")["loras"][pid]["lora"], NEW)
        self.assertAlmostEqual(meta(self.data_dir, "Alice")["loras"][pid]["strength"], 0.5)

    def test_apply_with_no_entry_open_is_harmless(self):
        _touch(self.data_dir, "characters", "Zed")
        save_library_meta(self.data_dir, "characters", "Zed", lora=OLD)
        self.tab.start_new_library_entry()
        self.assertEqual(
            self.tab._apply_lora_candidate_and_refresh(OLD, NEW, [("characters", "Zed")]), 1)
        self.assertEqual(meta(self.data_dir, "Zed")["lora"], NEW)


class TestDependencyReportNamesTheModel(LibraryModelCase):
    def run_check(self):
        captured = {}

        class FakeDialog:
            def __init__(self, text, *a, **k):
                captured["text"] = text

            def exec(self):
                return 0

        with patch.object(library_module, "LoraDependencyReportDialog", FakeDialog):
            self.tab._available_loras = ["Present\\p.safetensors"]
            self.tab.check_library_lora_dependencies()
        return captured.get("text", "")

    def test_report_is_unchanged_without_models(self):
        _touch(self.data_dir, "characters", "Zed")
        save_library_meta(self.data_dir, "characters", "Zed", lora="Gone\\g.safetensors")
        text = self.run_check()
        self.assertIn("used by: [Character] Zed\n", text + "\n")
        self.assertNotIn("(Default", text)

    def test_report_names_default_and_model_labels(self):
        pid = self.add_model("Anima")
        _touch(self.data_dir, "characters", "Zed")
        save_library_meta(self.data_dir, "characters", "Zed", lora="Gone\\g.safetensors",
                          loras={pid: {"lora": "Gone\\g.safetensors", "strength": 1.0}})
        _touch(self.data_dir, "characters", "Yan")
        save_library_meta(self.data_dir, "characters", "Yan",
                          loras={pid: {"lora": "Gone\\g.safetensors", "strength": 1.0}})
        text = self.run_check()
        self.assertIn("[Character] Zed (Default, Anima)", text)
        self.assertIn("[Character] Yan (Anima)", text)


class TestImportBringsModels(LibraryModelCase):
    def test_import_adds_models_refreshes_the_row_and_signals(self):
        src = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, src, ignore_errors=True)
        init_folders(src, CATEGORIES)
        _touch(src, "characters", "Imported")
        save_library_meta(src, "characters", "Imported",
                          loras={"zz1111": {"lora": NEW, "strength": 0.5}})
        save_lora_profiles(src, [{"id": "zz1111", "name": "Anima"}])
        zip_path = os.path.join(src, "lib.zip")
        export_library(src, zip_path)

        emitted = []
        self.tab.lora_profiles_changed.connect(lambda: emitted.append(True))
        reports = []
        with patch.object(library_module.QFileDialog, "getOpenFileName",
                          staticmethod(lambda *a, **k: (zip_path, ""))), \
                patch.object(library_module.LibraryExportImportDialog, "show_report",
                             staticmethod(lambda parent, title, text: reports.append(text))):
            self.tab.import_library()
            _wait_io(self.tab)
        self.assertEqual(load_lora_profiles(self.data_dir), [{"id": "zz1111", "name": "Anima"}])
        self.assertEqual(emitted, [True])
        self.assertIn("Added LoRA models: Anima", reports[0])
        self.select("Imported")
        self.assertIsNotNone(self.tab.combo_lib_lora_model)

    def test_import_without_models_does_not_signal(self):
        src = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, src, ignore_errors=True)
        init_folders(src, CATEGORIES)
        _touch(src, "characters", "Plain")
        zip_path = os.path.join(src, "lib.zip")
        export_library(src, zip_path)
        emitted = []
        self.tab.lora_profiles_changed.connect(lambda: emitted.append(True))
        with patch.object(library_module.QFileDialog, "getOpenFileName",
                          staticmethod(lambda *a, **k: (zip_path, ""))), \
                patch.object(library_module.LibraryExportImportDialog, "show_report",
                             staticmethod(lambda *a, **k: None)):
            self.tab.import_library()
            _wait_io(self.tab)
        self.assertEqual(emitted, [])


# =====================================================================
#                        Settings: "LoRA models"
# =====================================================================
_SHARED = {}


def setUpModule():
    # One MainWindow for the whole module (building it is the slow part).
    _SHARED["root"] = tempfile.mkdtemp(prefix="pf_s66_")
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


class SettingsCardCase(unittest.TestCase):
    answer = YES

    @classmethod
    def setUpClass(cls):
        cls.w = _SHARED["w"]
        cls.data_dir = cls.w.data_dir

    def setUp(self):
        self.warnings = []
        self.questions = []

        def _question(*a, **k):
            self.questions.append(a[2] if len(a) > 2 else "")
            return self.answer

        self._patches = [
            patch.object(themed_message_box, "warning",
                         lambda *a, **k: self.warnings.append(a[2] if len(a) > 2 else "")),
            patch.object(themed_message_box, "question", _question),
        ]
        for p in self._patches:
            p.start()
        # Start every test from "no models, Default active".
        save_lora_profiles(self.data_dir, [])
        self.w.settings[ACTIVE_LORA_PROFILE_SETTING] = ""
        # Session 71: keep the file-list provider offline-free in tests
        # that do not exercise it (S71's own module does).
        self.w._model_files_state = None
        self.w._model_files_cache = None
        self.w._model_files_loading = True
        self.w._refresh_lora_models_card()
        self.w._notify_lora_profiles_changed()

    def tearDown(self):
        for p in self._patches:
            p.stop()

    # helpers
    def add(self, name):
        self.w.settings_ent_lora_new.setText(name)
        self.w.settings_btn_lora_add.click()

    def rows(self):
        return list(self.w._model_rows.values())

    def model_rows(self):
        return [row for pid, row in self.w._model_rows.items() if pid]

    def row_names(self):
        return [row.name_edit.text() for row in self.model_rows()]

    def delete_model(self, index):
        self.model_rows()[index].btn_delete.click()

    def active_items(self):
        combo = self.w.settings_combo_lora_active
        return [combo.itemText(i) for i in range(combo.count())]


class TestCardBasics(SettingsCardCase):
    def test_card_starts_with_one_default_row(self):
        self.assertEqual(len(self.rows()), 1)
        self.assertTrue(self.rows()[0].is_default)
        self.assertEqual(self.rows()[0]._summary_text(), "Default")
        self.assertEqual(self.active_items(), ["Default"])
        self.assertTrue(self.w.settings_btn_lora_add.isEnabled())

    def test_the_old_default_name_row_is_gone(self):
        self.assertFalse(hasattr(self.w, "settings_ent_lora_default_name"))

    def test_settings_page_scrolls_instead_of_squeezing(self):
        from PyQt6.QtWidgets import QScrollArea
        page = self.w.page_settings
        self.assertIsInstance(page, QScrollArea)
        self.assertTrue(page.widgetResizable())

    def test_card_is_the_last_one_on_the_page(self):
        layout = self.w.page_settings.widget().layout()
        widgets = [layout.itemAt(i).widget() for i in range(layout.count())
                   if layout.itemAt(i).widget() is not None]
        self.assertEqual(widgets[-1].layout().itemAt(0).widget().text(), "Models")

    def test_add_creates_a_row_an_active_option_and_updates_library(self):
        self.add("Anima 2.9b")
        self.assertEqual(self.row_names(), ["Anima 2.9b"])
        self.assertEqual(self.active_items(), ["Default", "Anima 2.9b"])
        self.assertEqual([p["name"] for p in load_lora_profiles(self.data_dir)], ["Anima 2.9b"])
        self.assertEqual(self.w.settings_ent_lora_new.text(), "")
        self.assertIsNotNone(self.w.tab_library.combo_lib_lora_model)

    def test_empty_name_is_ignored_silently(self):
        self.add("   ")
        self.assertEqual(self.row_names(), [])
        self.assertEqual(self.warnings, [])

    def test_duplicate_and_default_names_are_refused_with_a_message(self):
        self.add("Anima")
        self.add("anima")
        self.add("Default")
        self.assertEqual(self.row_names(), ["Anima"])
        self.assertEqual(len(self.warnings), 2)

    def test_limit_disables_adding(self):
        for i in range(MAX_LORA_PROFILES):
            self.add(f"Model {i}")
        self.assertEqual(len(self.row_names()), MAX_LORA_PROFILES)
        self.assertFalse(self.w.settings_btn_lora_add.isEnabled())
        self.assertFalse(self.w.settings_ent_lora_new.isEnabled())
        self.assertTrue(self.w.settings_btn_lora_add.toolTip())

    def test_return_key_adds_too(self):
        self.w.settings_ent_lora_new.setText("Via Enter")
        self.w.settings_ent_lora_new.returnPressed.emit()
        self.assertEqual(self.row_names(), ["Via Enter"])


class TestRenameAndDelete(SettingsCardCase):
    def test_rename_updates_list_and_active_selector(self):
        self.add("Anima")
        edit = self.model_rows()[0].name_edit
        edit.setText("  Anima   3 ")
        edit.editingFinished.emit()
        self.assertEqual(self.row_names(), ["Anima 3"])
        self.assertEqual(self.active_items(), ["Default", "Anima 3"])

    def test_invalid_rename_reverts_and_warns(self):
        self.add("A")
        self.add("B")
        edit = self.model_rows()[1].name_edit
        edit.setText("a")
        edit.editingFinished.emit()
        self.assertEqual(self.model_rows()[1].name_edit.text(), "B")
        self.assertEqual(len(self.warnings), 1)
        self.assertEqual([p["name"] for p in load_lora_profiles(self.data_dir)], ["A", "B"])

    def test_delete_asks_with_the_binding_count_and_prunes(self):
        self.add("Anima")
        pid = load_lora_profiles(self.data_dir)[0]["id"]
        for name in ("Alice", "Bob"):
            _touch(self.data_dir, "characters", name)
            set_lora_binding(self.data_dir, "characters", name, pid, NEW, 1.0)
        self.delete_model(0)
        self.assertIn("2 entries", self.questions[0])
        self.assertEqual(load_lora_profiles(self.data_dir), [])
        self.assertEqual(meta(self.data_dir, "Alice")["loras"], {})
        self.assertEqual(self.row_names(), [])

    def test_delete_declined_changes_nothing(self):
        self.add("Anima")
        type(self).answer = NO
        try:
            self.delete_model(0)
        finally:
            type(self).answer = YES
        self.assertEqual(self.row_names(), ["Anima"])

    def test_delete_without_bindings_has_no_count_line(self):
        self.add("Anima")
        self.delete_model(0)
        self.assertNotIn("bindings on", self.questions[0])

    def test_deleting_makes_library_drop_its_selector(self):
        self.add("Anima")
        self.assertIsNotNone(self.w.tab_library.combo_lib_lora_model)
        self.delete_model(0)
        self.assertIsNone(self.w.tab_library.combo_lib_lora_model)


class TestActiveModel(SettingsCardCase):
    def pick(self, index):
        self.w.settings_combo_lora_active.setCurrentIndex(index)

    def test_selection_is_saved_live_without_restart(self):
        self.add("Anima")
        self.pick(1)
        pid = load_lora_profiles(self.data_dir)[0]["id"]
        self.assertEqual(self.w.settings[ACTIVE_LORA_PROFILE_SETTING], pid)
        with open(self.w.settings_file, encoding="utf-8") as f:
            self.assertEqual(json.load(f)[ACTIVE_LORA_PROFILE_SETTING], pid)

    def test_selecting_default_saves_an_empty_id(self):
        self.add("Anima")
        self.pick(1)
        self.pick(0)
        self.assertEqual(self.w.settings[ACTIVE_LORA_PROFILE_SETTING], "")

    def test_deleting_the_active_model_falls_back_to_default(self):
        self.add("Anima")
        self.pick(1)
        self.delete_model(0)
        self.assertEqual(self.w.settings[ACTIVE_LORA_PROFILE_SETTING], "")
        self.assertEqual(self.active_items(), ["Default"])

    def test_deleting_another_model_keeps_the_active_one(self):
        self.add("A")
        self.add("B")
        self.pick(2)
        pid_b = load_lora_profiles(self.data_dir)[1]["id"]
        self.delete_model(0)
        self.assertEqual(self.w.settings[ACTIVE_LORA_PROFILE_SETTING], pid_b)
        self.assertEqual(self.w.settings_combo_lora_active.currentText(), "B")

    def test_unknown_active_id_is_reset_on_refresh(self):
        self.w.settings[ACTIVE_LORA_PROFILE_SETTING] = "ghost1"
        self.w._refresh_lora_models_card()
        self.assertEqual(self.w.settings[ACTIVE_LORA_PROFILE_SETTING], "")


class TestImportRefreshesSettings(SettingsCardCase):
    def test_library_signal_refreshes_the_list(self):
        add_lora_profile(self.data_dir, "FromImport")
        self.w.tab_library.lora_profiles_changed.emit()
        self.assertEqual(self.row_names(), ["FromImport"])


if __name__ == "__main__":
    unittest.main()
