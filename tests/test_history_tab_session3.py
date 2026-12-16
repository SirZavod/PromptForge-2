"""Session 3 tests: HistoryTab's data logic (filtering, CRUD), exercised
through the real widget against a temp data dir. The visual shell
(MainWindow, top bar, theme toggle, tab order) is what
`tests/_manual_check_session3.py` is for — this file only covers logic
that doesn't need eyeballs.

Session 52 rewrite: the Favorites filter and the Favorite button are
gone from the UI, so the favorite-specific assertions went with them
(the `favorite` key itself is still preserved on disk, per the
additive-only rule). New coverage here matches what the redesigned tab
actually does: the `Generated Images / All` toggle, selection preserved
by entry id across a filter change, the empty-state row, and the three
image-preview outcomes (real file / no image / file deleted from disk —
Q2).

Converted from pytest to unittest in Session 52: the widget logic here
needs no fixture machinery beyond a QApplication + temp dir, and this
keeps the file runnable with the project's documented
`python -m unittest tests.<module> -v` command even on a machine
without pytest installed.

Run headless with:
    QT_QPA_PLATFORM=offscreen python -m unittest tests.test_history_tab_session3 -v
"""
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QMessageBox

from ui.dialogs import themed_message_box
from ui.clipboard import copy_to_clipboard
from ui.tabs.history_tab import HistoryTab
from ui.widgets.copy_icon_button import CopyIconButton
from backend.file_manager import resolve_output_folder_for

_APP = None


def setUpModule():
    global _APP
    _APP = QApplication.instance() or QApplication(sys.argv[:1])


class HistoryTabTestBase(unittest.TestCase):
    """Fresh temp data dir + a fresh tab per test, with the themed
    message boxes patched out (they would block forever offscreen)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = self._tmp.name
        self._patches = [
            patch.object(themed_message_box, "information", lambda *a, **k: None),
            patch.object(themed_message_box, "critical", lambda *a, **k: None),
            patch.object(themed_message_box, "warning", lambda *a, **k: None),
            patch.object(
                themed_message_box, "question",
                lambda *a, **k: QMessageBox.StandardButton.Yes),
        ]
        for p in self._patches:
            p.start()
        self.tab = HistoryTab(self.tmp_path)

    def tearDown(self):
        for p in self._patches:
            p.stop()
        self.tab.deleteLater()
        self._tmp.cleanup()

    # -- helpers -------------------------------------------------------
    def _png(self, name="shot.png"):
        from PIL import Image

        path = os.path.join(self.tmp_path, name)
        Image.new("RGB", (16, 16), (20, 30, 40)).save(path)
        return path

    @staticmethod
    def _image_ref(path):
        return {"local_path": path, "remote_filename": None, "remote_subfolder": ""}


class TestAddToHistory(HistoryTabTestBase):
    def test_returns_id_and_prepends(self):
        id1 = self.tab.add_to_history("first")
        id2 = self.tab.add_to_history("second")
        self.assertEqual(self.tab.history[0]["text"], "second")
        self.assertEqual(self.tab.history[1]["text"], "first")
        self.assertNotEqual(id1, id2)

    def test_persists_to_disk(self):
        self.tab.add_to_history("persisted entry")
        with open(self.tab.history_file, encoding="utf-8") as fh:
            on_disk = json.load(fh)
        self.assertEqual(on_disk[0]["text"], "persisted entry")

    def test_caps_at_200(self):
        for i in range(205):
            self.tab.history.insert(
                0, {"id": str(i), "text": f"e{i}", "timestamp": "", "favorite": False})
        self.tab.add_to_history("one more")
        self.assertEqual(len(self.tab.history), 200)

    def test_lora_used_and_image_ref_round_trip(self):
        self.tab.add_to_history(
            "with extras",
            lora_used=[{"name": "x", "strength": 1.0, "auto": True}],
            image_ref={"local_path": "p", "remote_filename": "f", "remote_subfolder": ""})
        self.assertEqual(self.tab.history[0]["lora_used"][0]["name"], "x")
        self.assertEqual(self.tab.history[0]["image_ref"]["local_path"], "p")

    def test_plain_entry_has_no_extra_keys(self):
        self.tab.add_to_history("plain")
        self.assertNotIn("lora_used", self.tab.history[0])
        self.assertNotIn("image_ref", self.tab.history[0])
        # The stored `favorite` key is still written (additive-only rule);
        # only the UI stopped using it.
        self.assertFalse(self.tab.history[0]["favorite"])


class TestAddComfyHistoryEntry(HistoryTabTestBase):
    def test_filters_out_none_slots(self):
        slots = [
            {"name": "loraA.safetensors", "strength": 0.8, "auto": False},
            {"name": "None", "strength": 1.0, "auto": False},
        ]
        self.tab.add_comfy_history_entry("prompt text", slots)
        self.assertEqual(len(self.tab.history[0]["lora_used"]), 1)
        self.assertEqual(self.tab.history[0]["lora_used"][0]["name"], "loraA.safetensors")

    def test_all_none_slots_yields_no_lora_used_key(self):
        slots = [{"name": "None", "strength": 1.0, "auto": False}]
        self.tab.add_comfy_history_entry("prompt text", slots)
        self.assertNotIn("lora_used", self.tab.history[0])


class TestFilterAndSelection(HistoryTabTestBase):
    def test_generated_images_is_the_default_filter(self):
        self.assertTrue(self.tab.btn_filter_generated.isChecked())
        self.assertFalse(self.tab.btn_filter_all.isChecked())

    def test_generated_filter_hides_text_only_entries(self):
        self.tab.add_to_history("text only")
        self.tab.add_to_history("with image", image_ref=self._image_ref(self._png()))
        self.assertEqual(self.tab.list_history.count(), 1)
        self.assertIn("with image", self.tab.list_history.item(0).text())

    def test_all_filter_shows_every_entry(self):
        self.tab.add_to_history("text only")
        self.tab.add_to_history("with image", image_ref=self._image_ref(self._png()))
        self.tab.btn_filter_all.click()
        self.assertEqual(self.tab.list_history.count(), 2)

    def test_index_map_maps_back_to_real_history(self):
        self.tab.add_to_history("text only")                                   # history[1]
        self.tab.add_to_history("with image", image_ref=self._image_ref(self._png()))  # history[0]
        # Only the generated entry is displayed, at row 0, and it is
        # entry 0 of self.history.
        self.assertEqual(self.tab._history_index_map, [0])

    def test_select_updates_preview(self):
        self.tab.add_to_history("hello world")
        self.tab.btn_filter_all.click()
        self.tab.list_history.setCurrentRow(0)
        self.assertEqual(self.tab.txt_preview.toPlainText(), "hello world")

    def test_new_entry_is_selected_after_add(self):
        self.tab.add_to_history("older", image_ref=self._image_ref(self._png("a.png")))
        self.tab.add_to_history("newest", image_ref=self._image_ref(self._png("b.png")))
        self.assertEqual(self.tab.txt_preview.toPlainText(), "newest")

    def test_selection_survives_filter_change(self):
        self.tab.add_to_history("text only")
        self.tab.add_to_history("with image", image_ref=self._image_ref(self._png()))
        selected_id = self.tab._get_selected_history_entry()[1]["id"]
        self.tab.btn_filter_all.click()
        self.assertEqual(self.tab._get_selected_history_entry()[1]["id"], selected_id)
        self.tab.btn_filter_generated.click()
        self.assertEqual(self.tab._get_selected_history_entry()[1]["id"], selected_id)

    def test_empty_state_row_is_not_selectable(self):
        self.tab.add_to_history("text only")
        self.assertEqual(self.tab.list_history.count(), 1)
        item = self.tab.list_history.item(0)
        self.assertEqual(item.flags(), Qt.ItemFlag.NoItemFlags)
        self.assertEqual(self.tab._history_index_map, [])
        self.assertIsNone(self.tab._get_selected_history_entry())

    def test_filter_hint_explains_comfyui_only_images(self):
        """Post-S52 user feedback: images reach History only via ComfyUI.
        An empty `Generated Images` list must say so instead of looking
        like a broken filter."""
        self.tab.add_to_history("text only")
        self.assertFalse(self.tab.lbl_filter_hint.isHidden())
        self.tab.btn_filter_all.click()
        self.assertTrue(self.tab.lbl_filter_hint.isHidden())

    def test_filter_hint_hidden_when_generated_entries_exist(self):
        self.tab.add_to_history("with image", image_ref=self._image_ref(self._png()))
        self.assertTrue(self.tab.lbl_filter_hint.isHidden())


class TestImagePreview(HistoryTabTestBase):
    def test_real_file_is_loaded_and_actions_enabled(self):
        self.tab.add_to_history("with image", image_ref=self._image_ref(self._png()))
        self.assertTrue(self.tab.image_viewer._has_image)
        self.assertTrue(self.tab.btn_hist_open_image.isEnabled())
        self.assertTrue(self.tab.btn_hist_open_folder.isEnabled())

    def test_entry_without_image_shows_placeholder_and_disables_actions(self):
        self.tab.add_to_history("text only")
        self.tab.btn_filter_all.click()
        self.assertFalse(self.tab.image_viewer._has_image)
        self.assertFalse(self.tab.btn_hist_open_image.isEnabled())
        self.assertFalse(self.tab.btn_hist_open_folder.isEnabled())

    def test_missing_file_stays_listed_with_explicit_message(self):
        """Q2: the entry is still shown in `Generated Images` (an image
        really was generated), but the preview says the file is gone and
        only `Open folder` remains usable."""
        gone = os.path.join(self.tmp_path, "deleted.png")
        self.tab.add_to_history("generated then deleted", image_ref=self._image_ref(gone))

        self.assertEqual(self.tab.list_history.count(), 1)
        self.assertEqual(self.tab._history_index_map, [0])
        self.assertFalse(self.tab.image_viewer._has_image)
        self.assertEqual(self.tab.image_viewer._placeholder_text,
                         "Image file no longer available")
        self.assertFalse(self.tab.btn_hist_open_image.isEnabled())
        self.assertTrue(self.tab.btn_hist_open_folder.isEnabled())

    def test_old_entry_without_generation_hides_cards_without_errors(self):
        self.tab.history.insert(0, {"id": "old", "text": "legacy", "timestamp": "2026-01-01"})
        self.tab.refresh_history_list()
        self.tab.btn_filter_all.click()
        self.tab.list_history.setCurrentRow(0)
        self.assertEqual(self.tab.txt_preview.toPlainText(), "legacy")
        self.assertTrue(self.tab.cards_container.isHidden())

    def test_switching_entries_updates_preview_cache(self):
        first = self._png("a.png")
        second = self._png("b.png")
        self.tab.add_to_history("first", image_ref=self._image_ref(first))
        self.tab.add_to_history("second", image_ref=self._image_ref(second))
        self.assertEqual(self.tab._image_path_cache, second)
        self.tab.list_history.setCurrentRow(1)
        self.assertEqual(self.tab._image_path_cache, first)


class TestMutations(HistoryTabTestBase):
    def test_delete_removes_entry(self):
        self.tab.add_to_history("keep")
        self.tab.add_to_history("delete me")
        self.tab.btn_filter_all.click()
        self.tab.list_history.setCurrentRow(0)
        self.tab.delete_selected_history()
        self.assertEqual(len(self.tab.history), 1)
        self.assertEqual(self.tab.history[0]["text"], "keep")

    def test_delete_the_only_entry_leaves_an_empty_tab(self):
        """Regression guard: deleting the last entry used to index past the
        end of `self.history` while `refresh_history_list` read the stale
        row -> entry map (IndexError inside a Qt slot = hard crash)."""
        self.tab.add_to_history("only one", image_ref=self._image_ref(self._png()))
        self.tab.list_history.setCurrentRow(0)
        self.tab.delete_selected_history()
        self.assertEqual(self.tab.history, [])
        self.assertIsNone(self.tab._get_selected_history_entry())
        self.assertEqual(self.tab.txt_preview.toPlainText(), "")
        self.assertFalse(self.tab.image_viewer._has_image)
        # The empty-state row is the only thing left in the list.
        self.assertEqual(self.tab.list_history.count(), 1)
        self.assertEqual(self.tab.list_history.item(0).flags(), Qt.ItemFlag.NoItemFlags)

    def test_delete_last_row_moves_selection_to_a_real_entry(self):
        self.tab.add_to_history("older", image_ref=self._image_ref(self._png("a.png")))
        self.tab.add_to_history("newest", image_ref=self._image_ref(self._png("b.png")))
        self.tab.list_history.setCurrentRow(1)
        self.tab.delete_selected_history()
        self.assertEqual(len(self.tab.history), 1)
        self.assertEqual(self.tab._get_selected_history_entry()[1]["text"], "newest")


class TestCopyIcons(HistoryTabTestBase):
    """Session 53: per-field clipboard icons (D6 / Q5)."""

    def _entry_with_details(self):
        self.tab.add_to_history(
            "positive prompt text",
            lora_used=[
                {"name": "styleA.safetensors", "strength": 0.8, "auto": False},
                {"name": "charB.safetensors", "strength": 1.0, "auto": False},
            ],
            generation={
                "seed": 123456,
                "width": 896,
                "height": 1152,
                "steps": 30,
                "negative_text": "bad hands, blurry",
            },
        )
        self.tab.btn_filter_all.click()
        self.tab.list_history.setCurrentRow(0)

    def test_lora_rows_have_one_copy_icon_each(self):
        self._entry_with_details()
        buttons = self.tab.card_lora.findChildren(CopyIconButton)
        self.assertEqual(len(buttons), 2)
        buttons[0].click()
        self.assertEqual(QApplication.clipboard().text(), "styleA.safetensors — 0.8")
        buttons[1].click()
        self.assertEqual(QApplication.clipboard().text(), "charB.safetensors — 1.0")

    def test_generation_has_resolution_and_seed_but_not_steps(self):
        """Q5: Resolution yes, Steps no."""
        self._entry_with_details()
        buttons = self.tab.card_generation.findChildren(CopyIconButton)
        self.assertEqual(len(buttons), 2)
        buttons[0].click()
        self.assertEqual(QApplication.clipboard().text(), "Resolution: 896×1152")
        buttons[1].click()
        self.assertEqual(QApplication.clipboard().text(), "123456")

    def test_negative_icon_copies_the_raw_prompt(self):
        self._entry_with_details()
        buttons = self.tab.card_negative.findChildren(CopyIconButton)
        self.assertEqual(len(buttons), 1)
        buttons[0].click()
        self.assertEqual(QApplication.clipboard().text(), "bad hands, blurry")

    def test_prompt_icon_copies_the_positive_prompt(self):
        self._entry_with_details()
        self.tab.txt_preview.btn_copy_prompt.click()
        self.assertEqual(QApplication.clipboard().text(), "positive prompt text")

    def test_feedback_shows_copied_then_resets(self):
        self._entry_with_details()
        btn = self.tab.txt_preview.btn_copy_prompt
        btn.click()
        self.assertTrue(btn._copied)
        self.assertEqual(btn.toolTip(), "Copied!")
        btn._reset_feedback()
        self.assertFalse(btn._copied)
        self.assertEqual(btn.toolTip(), "Copy prompt")

    def test_empty_value_does_not_claim_success(self):
        self.tab.add_to_history(
            "no negative here",
            generation={"seed": 1, "width": 512, "height": 512, "steps": 20},
        )
        self.tab.btn_filter_all.click()
        self.tab.list_history.setCurrentRow(0)
        btn = self.tab.card_negative.findChildren(CopyIconButton)[0]
        btn.click()
        self.assertFalse(btn._copied)
        self.assertEqual(btn.toolTip(), "Nothing to copy")

    def test_copy_helper_never_raises(self):
        self.assertFalse(copy_to_clipboard(""))
        self.assertFalse(copy_to_clipboard(None))
        self.assertTrue(copy_to_clipboard("hello"))
        self.assertEqual(QApplication.clipboard().text(), "hello")


class _FakeGallery:
    """Minimal stand-in for GalleryTab's path resolution (Session 54).

    History only needs `comfy_output_dir` and `_gallery_resolve_target`;
    building a real GalleryTab here would drag in thumbnails, timers and
    the whole widget tree for no benefit.
    """

    def __init__(self, out_dir):
        self.comfy_output_dir = out_dir

    def _gallery_resolve_target(self, entry):
        folder = resolve_output_folder_for(
            self.comfy_output_dir, entry.get("remote_subfolder"))
        if folder and entry.get("remote_filename"):
            return os.path.join(folder, entry["remote_filename"]), folder
        target = os.path.abspath(entry["local_path"])
        return target, os.path.dirname(target)


class TestRestartImageResolution(HistoryTabTestBase):
    """Session 54: `_comfy_previews/` is wiped on every startup, so after
    a restart the image must resolve through ComfyUI's output folder.
    That folder is remembered in settings and seeded by `main.py`; these
    tests cover History's half of the contract (and the honest
    placeholder when the folder has never been learned)."""

    def _image_ref_with_remote(self, remote="shot.png", subfolder=""):
        # Exactly what a restart looks like: the local cache path is gone.
        local = os.path.join(self.tmp_path, "_comfy_previews", "result_001.png")
        return {"local_path": local, "remote_filename": remote,
                "remote_subfolder": subfolder}

    def test_unknown_output_folder_asks_to_connect_not_claims_deleted(self):
        self.tab.gallery_tab = _FakeGallery(None)
        self.tab.add_to_history(
            "generated last session",
            image_ref=self._image_ref_with_remote())
        self.assertEqual(self.tab.image_viewer._placeholder_text,
                         "Connect to ComfyUI to view this image")
        self.assertFalse(self.tab.btn_hist_open_image.isEnabled())
        # No folder is known, so "Open folder" has nothing to open.
        self.assertFalse(self.tab.btn_hist_open_folder.isEnabled())

    def test_known_output_folder_with_missing_file_says_file_gone(self):
        self.tab.gallery_tab = _FakeGallery(self.tmp_path)
        self.tab.add_to_history(
            "generated last session",
            image_ref=self._image_ref_with_remote())
        self.assertEqual(self.tab.image_viewer._placeholder_text,
                         "Image file no longer available")
        self.assertTrue(self.tab.btn_hist_open_folder.isEnabled())

    def test_remembered_output_folder_loads_previous_session_image(self):
        out_dir = os.path.join(self.tmp_path, "comfy_output")
        sub = os.path.join(out_dir, "Anima", "Ani")
        os.makedirs(sub)
        source = self._png("Tests_00002_.png")
        os.replace(source, os.path.join(sub, "Tests_00002_.png"))

        self.tab.gallery_tab = _FakeGallery(out_dir)
        self.tab.add_to_history(
            "generated last session",
            image_ref=self._image_ref_with_remote(
                remote="Tests_00002_.png", subfolder="Anima/Ani"))

        self.assertTrue(self.tab.image_viewer._has_image)
        self.assertTrue(self.tab.btn_hist_open_image.isEnabled())
        self.assertTrue(self.tab.btn_hist_open_folder.isEnabled())

    def test_refresh_current_image_after_folder_becomes_known(self):
        """Regression for the startup-order bug found in Session 54:
        History renders its first selection while `gallery_tab` is still
        unset, so the preview says "Connect to ComfyUI…" even after the
        saved folder is seeded. `refresh_current_image()` must fix the
        already-selected row without the user reselecting it."""
        out_dir = os.path.join(self.tmp_path, "comfy_output")
        sub = os.path.join(out_dir, "Anima", "Ani")
        os.makedirs(sub)
        source = self._png("Tests_00002_.png")
        os.replace(source, os.path.join(sub, "Tests_00002_.png"))

        self.tab.gallery_tab = _FakeGallery(None)
        self.tab.add_to_history(
            "generated last session",
            image_ref=self._image_ref_with_remote(
                remote="Tests_00002_.png", subfolder="Anima/Ani"))
        self.assertFalse(self.tab.image_viewer._has_image)

        self.tab.gallery_tab.comfy_output_dir = out_dir
        self.tab.refresh_current_image()

        self.assertTrue(self.tab.image_viewer._has_image)
        self.assertTrue(self.tab.btn_hist_open_image.isEnabled())
        self.assertTrue(self.tab.btn_hist_open_folder.isEnabled())


class TestLoadsExistingFile(unittest.TestCase):
    def test_loads_pre_existing_history_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "_history.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump([{"id": "x", "text": "preexisting",
                            "timestamp": "t", "favorite": False}], f)
            tab = HistoryTab(tmp)
            self.assertEqual(tab.history[0]["text"], "preexisting")
            # Default filter is `Generated Images`, and this entry has no
            # image_ref — so the list shows the empty-state row instead.
            self.assertEqual(tab.list_history.count(), 1)
            tab.btn_filter_all.click()
            self.assertEqual(tab.list_history.count(), 1)
            self.assertEqual(tab._history_index_map, [0])
            tab.deleteLater()


if __name__ == "__main__":
    unittest.main(verbosity=2)
