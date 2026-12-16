"""Session 82 tests: LLM lifecycle with ComfyUI, cross-feature sweep.

D36/D37: pressing Generate in ComfyUI cancels a running Enhance, unloads
the model (awaited, 10 s, off the UI thread, only when the backend says
it can unload) and only then queues the job; an unload failure never
blocks generation. Enhance is unavailable while a ComfyUI job is queued
or running.

The ComfyUI side is a recorder (`_start_comfy_generation` is replaced),
so nothing here needs a real server. The LLM side is a scripted backend
that can gate its calls to let the test inspect the in-between state.

Run headless with:
    QT_QPA_PLATFORM=offscreen python -m pytest tests/test_builder_lifecycle_session82.py -q
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import tempfile
import threading
import time
import unittest
import zipfile
from unittest.mock import patch

from PyQt6.QtWidgets import QApplication

from backend.constants import (
    CATEGORIES,
    LLM_BUILTIN_MODE_IDS,
    LLM_ERROR_CONNECTION,
    LLM_ERROR_HTTP,
    LLM_ERROR_MODEL_NOT_FOUND,
    LLM_MODE_ID,
    LLM_MODE_NAME,
    LLM_MODES_DIR_NAME,
    LLM_SETTING_ACTIVE_MODE,
    LLM_SETTING_BACKEND,
    LLM_SETTING_ENABLED,
    LLM_SETTING_HOST,
    LLM_SETTING_MODEL,
    LLM_SETTING_PORT,
    LLM_SETTING_TTL,
    LLM_SETTINGS_FILE_NAME,
    LLM_UNLOAD_TIMEOUT,
    LLM_LMSTUDIO_MODELS_PATH,
    LLM_LMSTUDIO_UNLOAD_PATH,
    THEMES,
)
from backend.file_manager import export_library, init_folders
from backend.llm_client import LLMCapabilities, LLMError, LMStudioBackend
from backend.llm_modes import load_all_modes, new_user_mode, save_user_mode
from backend.llm_settings import save_llm_settings
from tests.llm_contract import FakeLLMServer
from ui.dialogs import themed_message_box
from ui.tabs.builder_tab import BuilderTab


def _touch(data_dir, category, name, content):
    with open(os.path.join(data_dir, category, f"{name}.txt"), "w",
              encoding="utf-8") as handle:
        handle.write(content)


class LifecycleBackend:
    """A scripted backend with gated chat/unload and recorded calls."""

    def __init__(self, answer="enhanced answer", chat_error=None,
                 chat_gate=None, unload_result=True, unload_error=None,
                 unload_gate=None, can_unload=True):
        self.capabilities = LLMCapabilities(
            can_list=True,
            can_unload=can_unload,
            supports_ttl=True,
            sampling_fields=(),
        )
        self.answer = answer
        self.chat_error = chat_error
        self.chat_gate = chat_gate
        self.unload_result = unload_result
        self.unload_error = unload_error
        self.unload_gate = unload_gate
        self.chat_calls = []
        self.unload_calls = []

    def chat(self, system, user, model, params=None, ttl=None, timeout=None,
             cancel_event=None):
        self.chat_calls.append({
            "system": system, "user": user, "model": model,
            "ttl": ttl, "timeout": timeout,
        })
        if self.chat_gate is not None:
            while not self.chat_gate.is_set():
                if cancel_event is not None and cancel_event.is_set():
                    raise LLMError("cancelled")
                time.sleep(0.005)
        if self.chat_error is not None:
            raise self.chat_error
        return self.answer

    def unload(self, model, timeout=None):
        self.unload_calls.append({"model": model, "timeout": timeout})
        if self.unload_gate is not None:
            self.unload_gate.wait(5)
        if self.unload_error is not None:
            raise self.unload_error
        return self.unload_result


class LifecycleCase(unittest.TestCase):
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
            LLM_SETTING_TTL: 321,
        })

        self.warnings = []
        self.criticals = []
        self._patches = [
            patch.object(themed_message_box, "information",
                         lambda *a, **k: None),
            patch.object(themed_message_box, "critical",
                         lambda *a, **k: self.criticals.append(
                             a[2] if len(a) > 2 else "")),
            patch.object(themed_message_box, "warning",
                         lambda _p, _t, text, *a, **k:
                         self.warnings.append(text)),
            patch.object(themed_message_box, "keep_discard",
                         lambda *a, **k: True),
        ]
        for item in self._patches:
            item.start()
            self.addCleanup(item.stop)

        self.backend = LifecycleBackend()
        self.builder = BuilderTab(
            self.data_dir, THEMES["dark"], {},
            os.path.join(self.data_dir, "_settings.json"))
        self.builder._llm_backend_factory = self._make_backend
        self.builder.comfy_connected = True
        self.builder._available_loras = []

        # Never touch ComfyUI from a test: record the queue item instead.
        self.started = []
        recorder = patch.object(
            self.builder, "_start_comfy_generation", self.started.append)
        recorder.start()
        self.addCleanup(recorder.stop)

    def tearDown(self):
        self.builder.shutdown_llm_worker(1000)
        self._tmp.cleanup()

    # ----------------------------------------------------------- helpers --
    def _make_backend(self, _settings):
        return self.backend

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

    def wait_unload(self, timeout=5.0):
        return self.wait_until(
            lambda: self.builder._llm_unload_worker is None, timeout)

    def press_generate(self, text="a prompt"):
        self.builder.txt_output.setPlainText(text)
        self.builder._comfy_queue_debounce_until = 0
        self.builder.on_generate_in_comfy_clicked()

    def enhance(self, text="original prompt"):
        self.builder.txt_output.setPlainText(text)
        self.builder.enhance_prompt()
        self.assertTrue(self.wait_llm(), "the worker did not finish")


class TestUnloadBeforeGenerate(LifecycleCase):
    def test_unload_runs_before_the_job_starts(self):
        self.builder._llm_may_be_loaded = True
        self.backend.unload_gate = threading.Event()
        self.press_generate()
        self.assertEqual(len(self.builder._comfy_queue), 1)
        self.assertEqual(self.started, [])
        self.assertTrue(self.wait_until(lambda: self.backend.unload_calls))
        call = self.backend.unload_calls[0]
        self.assertEqual(call["model"], "test-model")
        self.assertEqual(call["timeout"], LLM_UNLOAD_TIMEOUT)
        self.backend.unload_gate.set()
        self.assertTrue(self.wait_until(lambda: self.started))
        self.assertEqual(self.builder._comfy_queue, [])
        self.assertFalse(self.builder._llm_may_be_loaded)

    def test_nothing_is_unloaded_without_a_previous_request(self):
        self.assertFalse(self.builder._llm_may_be_loaded)
        self.press_generate()
        self.assertTrue(self.wait_until(lambda: self.started))
        self.assertEqual(self.backend.unload_calls, [])

    def test_nothing_is_unloaded_when_the_feature_is_off(self):
        save_llm_settings(self.settings_path, {LLM_SETTING_ENABLED: False})
        self.builder.refresh_llm_state()
        self.builder._llm_may_be_loaded = True
        self.press_generate()
        self.assertTrue(self.wait_until(lambda: self.started))
        self.assertEqual(self.backend.unload_calls, [])

    def test_nothing_is_unloaded_when_the_backend_cannot(self):
        self.backend.capabilities = LLMCapabilities(
            can_list=True, can_unload=False, supports_ttl=True)
        self.builder._llm_may_be_loaded = True
        self.press_generate()
        self.assertTrue(self.wait_until(lambda: self.started))
        self.assertEqual(self.backend.unload_calls, [])

    def test_unload_failure_never_blocks_generation(self):
        self.backend.unload_error = LLMError(LLM_ERROR_CONNECTION)
        self.builder._llm_may_be_loaded = True
        self.press_generate()
        self.assertTrue(self.wait_until(lambda: self.started))
        self.assertEqual(len(self.started), 1)
        self.assertIn("Generation continues",
                      self.builder.lbl_llm_status.text())
        self.assertEqual(self.criticals, [])
        self.assertEqual(self.warnings, [])

    def test_unload_failure_note_does_not_dump_the_server_body(self):
        # The user's real 400 carried a wall of JSON; the status line
        # must stay short and use the D56 text for the code only.
        self.backend.unload_error = LLMError(
            LLM_ERROR_HTTP, status=400,
            detail='{"error": {"message": "Missing required field '
                   '\'instance_id\'"}}')
        self.builder._llm_may_be_loaded = True
        self.press_generate()
        self.assertTrue(self.wait_until(lambda: self.started))
        text = self.builder.lbl_llm_status.text()
        self.assertIn("Could not unload the LLM model.", text)
        self.assertIn("TTL will free it", text)
        self.assertNotIn("instance_id", text)
        self.assertNotIn("{", text)

    def test_missing_unload_route_is_reported_once_and_not_retried(self):
        self.backend.unload_result = False
        self.builder._llm_may_be_loaded = True
        self.press_generate()
        self.assertTrue(self.wait_until(lambda: self.started))
        self.assertTrue(self.builder._llm_unload_unsupported)
        self.assertIn("after the TTL", self.builder.lbl_llm_status.text())

        self.builder._llm_may_be_loaded = True
        self.press_generate()
        self.assertTrue(self.wait_until(lambda: len(self.started) == 2))
        self.assertEqual(len(self.backend.unload_calls), 1)

    def test_a_second_click_while_unloading_does_not_unload_twice(self):
        self.builder._llm_may_be_loaded = True
        self.backend.unload_gate = threading.Event()
        self.press_generate()
        self.press_generate()
        self.assertEqual(len(self.builder._comfy_queue), 2)
        self.assertTrue(self.wait_until(lambda: self.backend.unload_calls))
        self.backend.unload_gate.set()
        self.assertTrue(self.wait_until(lambda: self.started))
        self.assertEqual(len(self.started), 1)
        self.assertEqual(len(self.backend.unload_calls), 1)

    def test_enhance_is_disabled_while_a_job_is_queued(self):
        self.builder._comfy_queue = [{"prompt_text": "queued"}]
        self.builder._refresh_comfy_queue_label()
        self.assertFalse(self.builder.btn_enhance.isEnabled())
        self.assertIn("unavailable", self.builder.btn_enhance.toolTip())

        self.builder.txt_output.setPlainText("original")
        self.builder.enhance_prompt()
        self.assertEqual(self.backend.chat_calls, [])
        self.assertIn("unavailable", self.builder.lbl_llm_status.text())

        self.builder._comfy_queue.clear()
        self.builder._refresh_comfy_queue_label()
        self.assertTrue(self.builder.btn_enhance.isEnabled())

    def test_enhance_is_disabled_while_generating(self):
        self.builder.comfy_busy = True
        self.builder._refresh_comfy_action_buttons_state()
        self.assertFalse(self.builder.btn_enhance.isEnabled())
        self.builder.comfy_busy = False
        self.builder._refresh_comfy_action_buttons_state()
        self.assertTrue(self.builder.btn_enhance.isEnabled())

    def test_generate_click_cancels_a_running_enhance(self):
        self.backend.chat_gate = threading.Event()
        self.builder.txt_output.setPlainText("original")
        self.builder.enhance_prompt()
        self.assertTrue(self.wait_until(lambda: self.backend.chat_calls))
        worker = self.builder._llm_worker
        self.assertIsNotNone(worker)

        self.press_generate("original")
        self.assertTrue(worker.cancel_requested)
        self.backend.chat_gate.set()
        self.assertTrue(self.wait_until(lambda: self.started))
        # The cancelled answer must never overwrite the prompt.
        self.assertEqual(self.builder.txt_output.toPlainText(), "original")

    def _real_backend(self, server):
        save_llm_settings(self.settings_path, {LLM_SETTING_PORT: server.port})
        self.builder._llm_backend_factory = lambda _settings: LMStudioBackend(
            host="127.0.0.1", port=server.port, timeout=5.0, ttl=321)

    def test_real_backend_lists_then_unloads_by_instance(self):
        # The actual S82 bug: the Builder's fresh backend sent the model
        # key, real LM Studio answered 400 "Missing required field
        # 'instance_id'". It must learn the loaded instance first.
        server = FakeLLMServer()
        self.addCleanup(server.close)
        server.route(LLM_LMSTUDIO_MODELS_PATH, {
            "models": [{"model_key": "test-model",
                        "loaded_instances": [{"id": "inst-real"}]}]})
        server.route(LLM_LMSTUDIO_UNLOAD_PATH, {})
        self._real_backend(server)
        self.builder._llm_may_be_loaded = True

        self.press_generate()
        self.assertTrue(self.wait_until(lambda: self.started))
        calls = server.requests_for(LLM_LMSTUDIO_UNLOAD_PATH)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["body"], {"instance_id": "inst-real"})
        self.assertFalse(self.builder._llm_unload_unsupported)
        self.assertEqual(self.builder.lbl_llm_status.text(), "")

    def test_real_backend_unload_is_a_no_op_when_not_loaded(self):
        # Listed, but with no loaded instance: nothing holds VRAM, so no
        # unload request is made and the generation starts immediately.
        server = FakeLLMServer()
        self.addCleanup(server.close)
        server.route(LLM_LMSTUDIO_MODELS_PATH,
                     {"models": [{"model_key": "test-model"}]})
        server.route(LLM_LMSTUDIO_UNLOAD_PATH, {})
        self._real_backend(server)
        self.builder._llm_may_be_loaded = True

        self.press_generate()
        self.assertTrue(self.wait_until(lambda: self.started))
        self.assertEqual(server.requests_for(LLM_LMSTUDIO_UNLOAD_PATH), [])
        self.assertFalse(self.builder._llm_unload_unsupported)
        self.assertEqual(self.builder.lbl_llm_status.text(), "")


class TestDisabledAndTtl(LifecycleCase):
    def test_ttl_is_sent_with_every_request(self):
        self.enhance("first")
        self.enhance("second")
        self.assertEqual([c["ttl"] for c in self.backend.chat_calls],
                         [321, 321])

    def test_no_calls_at_all_when_disabled(self):
        save_llm_settings(self.settings_path, {LLM_SETTING_ENABLED: False})
        self.builder.refresh_llm_state()
        self.assertTrue(self.builder._llm_controls.isHidden())

        self.builder.txt_output.setPlainText("original")
        self.builder.enhance_prompt()
        self.assertFalse(self.wait_until(
            lambda: bool(self.backend.chat_calls), timeout=0.3))

        self.builder._llm_may_be_loaded = True
        self.press_generate()
        self.assertTrue(self.wait_until(lambda: self.started))
        self.assertEqual(self.backend.unload_calls, [])


class TestCrossFeature(LifecycleCase):
    def test_deleted_active_mode_falls_back_with_a_note(self):
        mode = new_user_mode(
            "My mode",
            existing_ids={m[LLM_MODE_ID] for m in load_all_modes(self.data_dir)})
        mode = save_user_mode(self.data_dir, mode)
        mode_id = mode[LLM_MODE_ID]
        save_llm_settings(self.settings_path,
                          {LLM_SETTING_ACTIVE_MODE: mode_id})
        self.builder.refresh_llm_state()
        self.assertEqual(self.builder.combo_llm_mode.currentData(), mode_id)

        os.remove(os.path.join(self.data_dir, LLM_MODES_DIR_NAME,
                               f"{mode_id}.json"))
        save_llm_settings(self.settings_path, {LLM_SETTING_ACTIVE_MODE: ""})
        self.builder.refresh_llm_state()
        self.assertEqual(self.builder.combo_llm_mode.currentData(),
                         LLM_BUILTIN_MODE_IDS[0])
        self.assertIn("was removed", self.builder.lbl_llm_status.text())

    def test_model_removed_in_lm_studio_shows_the_hint(self):
        self.backend.chat_error = LLMError(LLM_ERROR_MODEL_NOT_FOUND)
        self.enhance()
        self.assertTrue(self.warnings)
        self.assertIn("Pick the model again", self.warnings[-1])
        self.assertTrue(self.builder.btn_enhance.isEnabled())

    def test_server_stopped_mid_request_clears_the_loaded_flag(self):
        self.backend.chat_error = LLMError(LLM_ERROR_CONNECTION)
        self.enhance()
        self.assertIn("Check that the server is running", self.warnings[-1])
        self.assertFalse(self.builder._llm_may_be_loaded)

    def test_host_change_during_a_request_does_not_reach_it(self):
        hosts = []

        def factory(settings):
            hosts.append(settings.get(LLM_SETTING_HOST))
            return self.backend

        self.builder._llm_backend_factory = factory
        self.backend.chat_gate = threading.Event()
        self.builder.txt_output.setPlainText("original")
        self.builder.enhance_prompt()
        self.assertTrue(self.wait_until(lambda: self.backend.chat_calls))

        save_llm_settings(self.settings_path, {LLM_SETTING_HOST: "10.0.0.5"})
        self.backend.chat_gate.set()
        self.assertTrue(self.wait_llm())
        self.assertEqual(hosts, ["127.0.0.1"])
        self.assertEqual(self.builder.txt_output.toPlainText(),
                         "enhanced answer")

    def test_library_export_skips_modes_and_llm_settings(self):
        mode = new_user_mode(
            "Shared mode",
            existing_ids={m[LLM_MODE_ID] for m in load_all_modes(self.data_dir)})
        save_user_mode(self.data_dir, mode)
        self.assertTrue(os.path.exists(self.settings_path))

        zip_dir = tempfile.TemporaryDirectory()
        self.addCleanup(zip_dir.cleanup)
        zip_path = os.path.join(zip_dir.name, "export.zip")
        export_library(self.data_dir, zip_path)
        with zipfile.ZipFile(zip_path) as zf:
            names = zf.namelist()
        self.assertIn("characters/Alice.txt", names)
        self.assertNotIn(LLM_SETTINGS_FILE_NAME, names)
        self.assertFalse([n for n in names if n.startswith(LLM_MODES_DIR_NAME)])


if __name__ == "__main__":
    unittest.main()
