"""Session 80 — the "LLM" tab (D54, renamed in S84).

Three layers:

1. Off state and persistence: the tab opens with Enhance off and creates
   no file (D33), enabling writes `_llm_settings.json`, and the
   connection fields round-trip. Session 84 shows the backend selector
   and its per-backend defaults (D63).
2. Model card: offline results keep the stored value; online results fill
   the combo; the sampling profile starts from the family defaults and a
   blank field is not sent (D40); TTL / unload text follows the
   capabilities object only (D59).
3. Modes card: built-ins first and read-only, New / Duplicate / Save /
   Delete / Export / Import / Load-.txt, markers through the S79 row,
   import never activates, deleting the active mode falls back (D42/D43).

Every network call is replaced by a fake backend; tests drive
`_apply_test_result` / `_apply_models_result` directly, so nothing blocks
and no real server is needed.

Run:  python -m pytest tests/test_llm_tab_session80.py -q
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

_app = QApplication.instance() or QApplication(sys.argv)

from backend.constants import (
    LLM_BACKEND_LMSTUDIO,
    LLM_BACKEND_OLLAMA,
    LLM_BACKEND_OPENAI_COMPAT,
    LLM_BUILTIN_MODE_IDS,
    LLM_MODE_MARKERS,
    LLM_MODE_NAME,
    LLM_MODE_SAMPLING,
    LLM_MODE_SYSTEM_PROMPT,
    LLM_OLLAMA_MAX_TOKENS,
    LLM_PROFILE_MAX_TOKENS,
    LLM_SAMPLING_FIELDS,
    LLM_SETTING_ACTIVE_MODE,
    LLM_SETTING_BACKEND,
    LLM_SETTING_ENABLED,
    LLM_SETTING_HOST,
    LLM_SETTING_MODEL,
    LLM_SETTING_PORT,
    LLM_SETTING_THINK_PROFILES,
    LLM_SETTING_TIMEOUT,
    LLM_SETTING_TOKEN,
    LLM_SETTING_TTL,
    LLM_SETTINGS_FILE_NAME,
)
from backend.llm_client import LLMCapabilities, LLMError
from backend.llm_modes import load_all_modes, modes_dir
from backend.llm_settings import load_llm_settings, save_llm_settings
from main import MainWindow
from ui.tabs.llm_tab import LLMTab
from ui.widgets.prompt_pair_row import PromptPairRow


class FakeBackend:
    """Stands in for a real backend: no sockets, fixed answers."""

    def __init__(self, settings=None, *, models=(), test_error=None,
                 list_error=None, api_v1=True, can_unload=True,
                 supports_ttl=True, supports_think_switch=False,
                 note=""):
        self.settings = dict(settings or {})
        self.timeout = self.settings.get(LLM_SETTING_TIMEOUT, 120)
        self.models = list(models)
        self.test_error = test_error
        self.list_error = list_error
        self.api_v1 = api_v1
        self.can_unload = can_unload
        self.supports_ttl = supports_ttl
        self.supports_think_switch = supports_think_switch
        self.note = note
        self.test_calls = 0
        self.list_calls = 0

    @property
    def capabilities(self):
        return LLMCapabilities(
            can_list=True,
            can_unload=self.can_unload,
            supports_ttl=self.supports_ttl,
            supports_think_switch=self.supports_think_switch,
            sampling_fields=tuple(LLM_SAMPLING_FIELDS),
            note=self.note,
        )

    def test_connection(self):
        self.test_calls += 1
        if self.test_error is not None:
            raise self.test_error
        return {"models": list(self.models), "count": len(self.models),
                "api_v1": self.api_v1}

    def list_models(self):
        self.list_calls += 1
        if self.list_error is not None:
            raise self.list_error
        return list(self.models)


def make_tab(test, backend=None, *, settings=None, data_dir=None,
             backend_factory=None):
    """A tab on a temp folder, optionally pre-seeded settings file."""
    data_dir = data_dir or tempfile.mkdtemp(prefix="pf_s80_")
    if settings is not None:
        save_llm_settings(os.path.join(data_dir, LLM_SETTINGS_FILE_NAME),
                          settings)
    backend = backend or FakeBackend()
    factory = backend_factory or (lambda _s: backend)
    tab = LLMTab(data_dir, {}, backend_factory=factory)
    tab.setParent(None)
    test.addCleanup(tab.deleteLater)
    return tab, backend, data_dir


def backend_for(settings):
    """A factory whose capabilities follow the selected backend."""
    name = (settings or {}).get(LLM_SETTING_BACKEND, LLM_BACKEND_LMSTUDIO)
    generic = name == LLM_BACKEND_OPENAI_COMPAT
    return FakeBackend(
        settings,
        can_unload=not generic,
        supports_ttl=not generic,
        supports_think_switch=(name == LLM_BACKEND_OLLAMA),
        note=("This server cannot unload and has no TTL; it manages "
              "its own memory." if generic else ""),
    )


def read_settings(data_dir):
    return load_llm_settings(
        os.path.join(data_dir, LLM_SETTINGS_FILE_NAME))


# ======================================================================
#                    Off state and persistence
# ======================================================================
class OffStateTests(unittest.TestCase):
    def test_opens_without_creating_any_file(self):
        tab, _backend, data_dir = make_tab(self)
        self.assertFalse(os.path.exists(
            os.path.join(data_dir, LLM_SETTINGS_FILE_NAME)))
        self.assertFalse(os.path.exists(modes_dir(data_dir)))
        self.assertEqual(sorted(os.listdir(data_dir)), [])
        self.assertFalse(tab.check_enabled.isChecked())
        self.assertFalse(tab.model_card.isEnabled())
        self.assertFalse(tab.modes_card.isEnabled())
        self.assertFalse(tab.btn_test.isEnabled())
        self.assertFalse(tab.btn_refresh.isEnabled())
        self.assertFalse(tab.btn_new_mode.isEnabled())
        self.assertFalse(tab.btn_import.isEnabled())
        self.assertFalse(tab.lbl_off_note.isHidden())
        self.assertFalse(tab.lbl_model_off_note.isHidden())

    def test_enable_writes_settings_and_enables_cards(self):
        tab, _backend, data_dir = make_tab(self)
        tab.check_enabled.setChecked(True)
        settings = read_settings(data_dir)
        self.assertTrue(settings[LLM_SETTING_ENABLED])
        self.assertTrue(tab.model_card.isEnabled())
        self.assertTrue(tab.modes_card.isEnabled())
        self.assertTrue(tab.btn_test.isEnabled())
        self.assertTrue(tab.btn_refresh.isEnabled())
        self.assertTrue(tab.btn_new_mode.isEnabled())
        self.assertTrue(tab.lbl_off_note.isHidden())
        self.assertTrue(tab.lbl_model_off_note.isHidden())

        tab.check_enabled.setChecked(False)
        self.assertFalse(read_settings(data_dir)[LLM_SETTING_ENABLED])
        self.assertFalse(tab.model_card.isEnabled())

    def test_backend_selector_is_visible_and_stored(self):
        tab, _backend, data_dir = make_tab(self)
        self.assertFalse(tab.combo_backend.isHidden())
        self.assertFalse(tab.lbl_backend.isHidden())
        self.assertEqual(tab.combo_backend.currentData(), LLM_BACKEND_LMSTUDIO)
        labels = [tab.combo_backend.itemData(i)
                  for i in range(tab.combo_backend.count())]
        self.assertEqual(labels, [LLM_BACKEND_LMSTUDIO, LLM_BACKEND_OLLAMA,
                                  LLM_BACKEND_OPENAI_COMPAT])
        tab.check_enabled.setChecked(True)
        self.assertEqual(read_settings(data_dir).get("backend"),
                         LLM_BACKEND_LMSTUDIO)

    def test_default_port_comes_from_the_backend(self):
        tab, _backend, _data_dir = make_tab(self)
        self.assertEqual(tab.spin_port.value(), 1234)
        self.assertEqual(tab.spin_timeout.value(), 120)
        self.assertEqual(tab.spin_ttl.value(), 600)

    def test_connection_fields_stay_editable_while_off(self):
        tab, _backend, _data_dir = make_tab(self)
        self.assertTrue(tab.edit_host.isEnabled())
        self.assertTrue(tab.spin_port.isEnabled())
        self.assertTrue(tab.edit_token.isEnabled())
        self.assertTrue(tab.spin_timeout.isEnabled())
        self.assertFalse(tab.combo_model.isHidden())

    def test_connection_values_round_trip(self):
        tab, _backend, data_dir = make_tab(self)
        tab.check_enabled.setChecked(True)
        tab.edit_host.setText("box.local")
        tab.edit_host.editingFinished.emit()
        tab.spin_port.setValue(5678)
        tab.edit_token.setText("secret")
        tab.edit_token.editingFinished.emit()
        tab.spin_timeout.setValue(45)
        tab.spin_ttl.setValue(120)

        settings = read_settings(data_dir)
        self.assertEqual(settings[LLM_SETTING_HOST], "box.local")
        self.assertEqual(settings[LLM_SETTING_PORT], 5678)
        self.assertEqual(settings[LLM_SETTING_TOKEN], "secret")
        self.assertEqual(settings[LLM_SETTING_TIMEOUT], 45)
        self.assertEqual(settings[LLM_SETTING_TTL], 120)

        again, _backend, _data_dir = make_tab(
            self, data_dir=data_dir)
        self.assertEqual(again.edit_host.text(), "box.local")
        self.assertEqual(again.spin_port.value(), 5678)
        self.assertEqual(again.edit_token.text(), "secret")
        self.assertEqual(again.spin_timeout.value(), 45)
        self.assertEqual(again.spin_ttl.value(), 120)

    def test_enabled_changed_signal(self):
        tab, _backend, _data_dir = make_tab(self)
        seen = []
        tab.enabled_changed.connect(seen.append)
        tab.check_enabled.setChecked(True)
        tab.check_enabled.setChecked(False)
        self.assertEqual(seen, [True, False])


# ======================================================================
#              Backend selector and per-backend state (S84)
# ======================================================================
class BackendSwitchTests(unittest.TestCase):
    def make(self, settings=None):
        return make_tab(self, settings=settings, backend_factory=backend_for)

    def test_switching_to_ollama_sets_its_port_and_clears_the_model(self):
        tab, _backend, data_dir = self.make(
            {LLM_SETTING_ENABLED: True, LLM_SETTING_MODEL: "qwen2.5-7b"})
        tab.combo_model.clear()
        tab.combo_model.addItem("qwen2.5-7b", "qwen2.5-7b")
        index = tab.combo_backend.findData(LLM_BACKEND_OLLAMA)
        tab.combo_backend.setCurrentIndex(index)

        settings = read_settings(data_dir)
        self.assertEqual(settings[LLM_SETTING_BACKEND], LLM_BACKEND_OLLAMA)
        self.assertEqual(settings[LLM_SETTING_PORT], 11434)
        self.assertEqual(settings[LLM_SETTING_MODEL], "")
        self.assertEqual(tab.spin_port.value(), 11434)
        self.assertEqual(tab.combo_model.count(), 0)
        self.assertIn("Backend changed", tab.lbl_test_status.text())

    def test_switching_to_the_generic_backend_blanks_the_port(self):
        tab, _backend, data_dir = self.make({LLM_SETTING_ENABLED: True})
        index = tab.combo_backend.findData(LLM_BACKEND_OPENAI_COMPAT)
        tab.combo_backend.setCurrentIndex(index)

        settings = read_settings(data_dir)
        self.assertEqual(settings[LLM_SETTING_BACKEND],
                         LLM_BACKEND_OPENAI_COMPAT)
        self.assertIsNone(settings[LLM_SETTING_PORT])
        self.assertEqual(tab.spin_port.value(), 0)
        self.assertEqual(tab.spin_port.text().strip(), "")
        self.assertFalse(tab.spin_ttl.isEnabled())
        self.assertTrue(tab.check_think.isHidden())

    def test_ollama_exposes_the_thinking_switch(self):
        tab, _backend, _data_dir = self.make(
            {LLM_SETTING_ENABLED: True,
             LLM_SETTING_BACKEND: LLM_BACKEND_OLLAMA})
        self.assertFalse(tab.check_think.isHidden())
        self.assertFalse(tab.check_think.isEnabled())
        tab._apply_models_result(
            {"ok": True, "models": ["gemma3:4b"],
             "can_unload": True, "supports_ttl": True,
             "supports_think_switch": True})
        tab.combo_model.setCurrentIndex(0)
        self.assertTrue(tab.check_think.isEnabled())

    def test_thinking_off_is_stored_per_backend_and_model(self):
        tab, _backend, data_dir = self.make(
            {LLM_SETTING_ENABLED: True,
             LLM_SETTING_BACKEND: LLM_BACKEND_OLLAMA})
        tab._apply_models_result(
            {"ok": True, "models": ["gemma3:4b"],
             "can_unload": True, "supports_ttl": True,
             "supports_think_switch": True})
        tab.combo_model.setCurrentIndex(0)
        tab.check_think.setChecked(True)

        profiles = read_settings(data_dir)[LLM_SETTING_THINK_PROFILES]
        self.assertIs(profiles[LLM_BACKEND_OLLAMA]["gemma3:4b"], True)
        self.assertIn("Thinking is off", tab.lbl_model_status.text())

        tab.check_think.setChecked(False)
        profiles = read_settings(data_dir)[LLM_SETTING_THINK_PROFILES]
        self.assertNotIn(LLM_BACKEND_OLLAMA, profiles)

    def test_sampling_profiles_do_not_collide_between_backends(self):
        tab, _backend, data_dir = self.make(
            {LLM_SETTING_ENABLED: True,
             LLM_SETTING_BACKEND: LLM_BACKEND_OLLAMA})
        tab._apply_models_result(
            {"ok": True, "models": ["gemma3:4b"],
             "can_unload": True, "supports_ttl": True,
             "supports_think_switch": True})
        tab.combo_model.setCurrentIndex(0)
        tab.sampling_edits["temperature"].setText("0.33")
        tab.sampling_edits["temperature"].editingFinished.emit()

        profiles = read_settings(data_dir)["sampling_profiles"]
        self.assertIn("gemma3:4b", profiles[LLM_BACKEND_OLLAMA])
        self.assertNotIn(LLM_BACKEND_LMSTUDIO, profiles)

        # The LM Studio profile for a model with the same id is a
        # different record and is untouched.
        tab.combo_backend.setCurrentIndex(
            tab.combo_backend.findData(LLM_BACKEND_LMSTUDIO))
        tab._apply_models_result(
            {"ok": True, "models": ["gemma3:4b"],
             "can_unload": True, "supports_ttl": True})
        tab.combo_model.setCurrentIndex(0)
        profiles = read_settings(data_dir)["sampling_profiles"]
        self.assertEqual(profiles[LLM_BACKEND_OLLAMA]["gemma3:4b"]
                         ["temperature"], 0.33)
        self.assertIn("gemma3:4b", profiles[LLM_BACKEND_LMSTUDIO])


# ======================================================================
#                    Capabilities and the model card
# ======================================================================
class CapabilityTests(unittest.TestCase):
    def test_ttl_and_unload_follow_capabilities(self):
        backend = FakeBackend(can_unload=False, supports_ttl=False)
        tab, _backend, _data_dir = make_tab(self, backend)
        tab.check_enabled.setChecked(True)
        self.assertFalse(tab.spin_ttl.isEnabled())
        self.assertIn("does not support a model TTL",
                      tab.spin_ttl.toolTip())
        self.assertIn("cannot unload", tab.lbl_lifecycle.text())

    def test_ttl_and_unload_available(self):
        backend = FakeBackend(can_unload=True, supports_ttl=True)
        tab, _backend, _data_dir = make_tab(self, backend)
        self.assertFalse(tab.spin_ttl.isEnabled())
        tab.check_enabled.setChecked(True)
        self.assertTrue(tab.spin_ttl.isEnabled())
        self.assertIn("unloads the model first", tab.lbl_lifecycle.text())

    def test_test_result_without_unload_capability_disables_unload(self):
        tab, backend, _data_dir = make_tab(self)
        tab.check_enabled.setChecked(True)
        tab._apply_test_result({
            "ok": True,
            "result": {"models": ["qwen2.5-7b"], "count": 1, "api_v1": False},
            "can_unload": False,
            "supports_ttl": True,
        })
        self.assertIn("cannot unload", tab.lbl_lifecycle.text())
        self.assertEqual(tab.combo_model.count(), 1)
        self.assertIn("1 model", tab.lbl_test_status.text())

    def test_test_result_connected_with_api_v1(self):
        tab, _backend, _data_dir = make_tab(self)
        tab.check_enabled.setChecked(True)
        tab._apply_test_result({
            "ok": True,
            "result": {"models": ["a", "b"], "count": 2, "api_v1": True},
            "can_unload": True,
            "supports_ttl": True,
        })
        self.assertIn("2 model", tab.lbl_test_status.text())
        self.assertIn("unloads the model first", tab.lbl_lifecycle.text())
        self.assertEqual(tab.combo_model.count(), 2)

    def test_test_error_shows_plain_message(self):
        tab, _backend, _data_dir = make_tab(self)
        tab.check_enabled.setChecked(True)
        tab._apply_test_result(
            {"ok": False, "error": LLMError("connection")})
        self.assertTrue(tab.lbl_test_status.text().strip())


class ModelCardTests(unittest.TestCase):
    def test_offline_keeps_the_stored_model(self):
        tab, _backend, _data_dir = make_tab(
            self, settings={LLM_SETTING_ENABLED: True,
                            LLM_SETTING_MODEL: "qwen2.5-7b"})
        self.assertEqual(tab._selected_model(), "qwen2.5-7b")
        tab._apply_models_result(
            {"ok": False, "error": LLMError("connection")})
        self.assertEqual(tab._selected_model(), "qwen2.5-7b")
        self.assertIn("stored model is kept", tab.lbl_model_status.text())

    def test_online_list_fills_the_combo(self):
        tab, _backend, _data_dir = make_tab(self)
        tab.check_enabled.setChecked(True)
        tab._apply_models_result(
            {"ok": True, "models": ["qwen2.5-7b", "gemma-3-12b"],
             "can_unload": True, "supports_ttl": True})
        self.assertEqual(tab.combo_model.count(), 2)
        self.assertEqual(tab.combo_model.itemData(0), "qwen2.5-7b")

    def test_missing_stored_model_is_kept_at_the_top(self):
        tab, _backend, _data_dir = make_tab(
            self, settings={LLM_SETTING_ENABLED: True,
                            LLM_SETTING_MODEL: "gone-model"})
        tab._apply_models_result(
            {"ok": True, "models": ["qwen2.5-7b"],
             "can_unload": True, "supports_ttl": True})
        self.assertEqual(tab.combo_model.count(), 2)
        self.assertEqual(tab.combo_model.currentData(), "gone-model")
        self.assertIn("not listed", tab.combo_model.currentText())

    def test_profile_starts_from_family_defaults(self):
        tab, _backend, data_dir = make_tab(self)
        tab.check_enabled.setChecked(True)
        tab._apply_models_result(
            {"ok": True, "models": ["qwen2.5-7b-instruct"],
             "can_unload": True, "supports_ttl": True})
        tab.combo_model.setCurrentIndex(0)
        self.assertEqual(tab.sampling_edits["temperature"].text(), "0.7")
        self.assertEqual(tab.sampling_edits["top_p"].text(), "0.8")
        self.assertEqual(tab.sampling_edits["top_k"].text(), "20")
        self.assertEqual(tab.sampling_edits["min_p"].text(), "0")
        self.assertEqual(tab.sampling_edits["presence_penalty"].text(), "0.5")
        settings = read_settings(data_dir)
        self.assertIn("qwen2.5-7b-instruct",
                      settings["sampling_profiles"][LLM_BACKEND_LMSTUDIO])

    def test_blank_field_is_not_sent(self):
        tab, _backend, data_dir = make_tab(self)
        tab.check_enabled.setChecked(True)
        tab._apply_models_result(
            {"ok": True, "models": ["gemma-3-12b"],
             "can_unload": True, "supports_ttl": True})
        tab.combo_model.setCurrentIndex(0)
        self.assertEqual(tab.sampling_edits["top_p"].text(), "0.95")
        self.assertEqual(tab.sampling_edits["presence_penalty"].text(), "")

        tab.sampling_edits["temperature"].setText("0.4")
        tab.sampling_edits["temperature"].editingFinished.emit()
        profile = read_settings(data_dir)["sampling_profiles"][
            LLM_BACKEND_LMSTUDIO]["gemma-3-12b"]
        self.assertEqual(profile["temperature"], 0.4)
        # Storage keeps the blank so the editor can tell blank from 0;
        # the request builder drops it, which is what "not sent" means.
        self.assertEqual(profile["presence_penalty"], "")
        from backend.llm_client import _sampling_body
        self.assertNotIn("presence_penalty", _sampling_body(profile))
        self.assertIn("temperature", _sampling_body(profile))

    def test_model_max_tokens_is_saved_and_clamped_per_backend(self):
        tab, _backend, data_dir = make_tab(
            self, settings={LLM_SETTING_ENABLED: True,
                            LLM_SETTING_BACKEND: LLM_BACKEND_OLLAMA})
        tab._apply_models_result(
            {"ok": True, "models": ["gemma3:4b"],
             "can_unload": True, "supports_ttl": True,
             "supports_think_switch": True})
        tab.combo_model.setCurrentIndex(0)
        tab.sampling_edits[LLM_PROFILE_MAX_TOKENS].setText("9000")
        tab.sampling_edits[LLM_PROFILE_MAX_TOKENS].editingFinished.emit()
        profile = read_settings(data_dir)["sampling_profiles"][
            LLM_BACKEND_OLLAMA]["gemma3:4b"]
        self.assertEqual(profile[LLM_PROFILE_MAX_TOKENS],
                         LLM_OLLAMA_MAX_TOKENS)
        self.assertEqual(tab.sampling_edits[LLM_PROFILE_MAX_TOKENS].text(),
                         str(LLM_OLLAMA_MAX_TOKENS))
        self.assertIn("4096", tab.lbl_model_status.text())

        tab.combo_backend.setCurrentIndex(
            tab.combo_backend.findData(LLM_BACKEND_LMSTUDIO))
        tab._apply_models_result(
            {"ok": True, "models": ["gemma-3-4b"],
             "can_unload": True, "supports_ttl": True})
        tab.combo_model.setCurrentIndex(0)
        tab.sampling_edits[LLM_PROFILE_MAX_TOKENS].setText("9000")
        tab.sampling_edits[LLM_PROFILE_MAX_TOKENS].editingFinished.emit()
        profile = read_settings(data_dir)["sampling_profiles"][
            LLM_BACKEND_LMSTUDIO]["gemma-3-4b"]
        self.assertEqual(profile[LLM_PROFILE_MAX_TOKENS], 9000)

    def test_profile_starts_with_blank_model_max_tokens(self):
        tab, _backend, _data_dir = make_tab(self)
        tab.check_enabled.setChecked(True)
        tab._apply_models_result(
            {"ok": True, "models": ["gemma-3-12b"],
             "can_unload": True, "supports_ttl": True})
        tab.combo_model.setCurrentIndex(0)
        self.assertIn(LLM_PROFILE_MAX_TOKENS, tab.sampling_edits)
        self.assertEqual(
            tab.sampling_edits[LLM_PROFILE_MAX_TOKENS].text(), "")

    def test_start_is_refused_while_off(self):
        tab, backend, _data_dir = make_tab(self)
        tab.start_test_connection()
        tab.start_refresh_models()
        self.assertFalse(tab._test_running)
        self.assertFalse(tab._models_running)
        self.assertEqual(backend.test_calls, 0)
        self.assertEqual(backend.list_calls, 0)

    def test_test_connection_caps_the_timeout_at_ten_seconds(self):
        tab, backend, _data_dir = make_tab(
            self, settings={LLM_SETTING_ENABLED: True,
                            LLM_SETTING_TIMEOUT: 120})
        tab.check_enabled.setChecked(True)
        tab._fetch_test()
        self.assertEqual(backend.timeout, 10)

    def test_refresh_uses_the_configured_timeout(self):
        tab, backend, _data_dir = make_tab(
            self, settings={LLM_SETTING_ENABLED: True,
                            LLM_SETTING_TIMEOUT: 120})
        tab.check_enabled.setChecked(True)
        tab._fetch_models()
        self.assertEqual(backend.timeout, 120)


# ======================================================================
#                            Modes card
# ======================================================================
class ModesTests(unittest.TestCase):
    def test_builtins_first_and_read_only(self):
        tab, _backend, data_dir = make_tab(self)
        self.assertEqual([row.mode_id for row in tab.rows],
                         list(LLM_BUILTIN_MODE_IDS))
        for row in tab.rows:
            self.assertTrue(row.is_builtin)
            self.assertTrue(row.btn_save.isHidden())
            self.assertTrue(row.btn_delete.isHidden())
            self.assertTrue(row.btn_load_txt.isHidden())
            self.assertTrue(row.btn_add_marker.isHidden())
            self.assertFalse(row.btn_duplicate.isHidden())
            self.assertFalse(row.btn_export.isHidden())
            self.assertFalse(row.edit_name.isEnabled())
            self.assertTrue(row.txt_prompt.isReadOnly())
        self.assertFalse(os.path.exists(modes_dir(data_dir)))

    def test_active_badge_is_on_the_first_builtin(self):
        tab, _backend, _data_dir = make_tab(self)
        self.assertFalse(tab.rows[0].active_badge.isHidden())
        self.assertTrue(tab.rows[1].active_badge.isHidden())

    def test_new_mode_creates_a_file_and_expands(self):
        tab, _backend, data_dir = make_tab(self)
        created = tab.new_mode(notify=False)
        self.assertIsNotNone(created)
        files = os.listdir(modes_dir(data_dir))
        self.assertEqual(len(files), 1)
        self.assertEqual(len(tab.rows), 4)
        row = tab._row_for(created["id"])
        self.assertIsNotNone(row)
        self.assertFalse(row.is_builtin)
        self.assertTrue(row.is_expanded())
        self.assertFalse(row.btn_save.isHidden())

    def test_save_round_trip_with_markers_and_sampling(self):
        tab, _backend, data_dir = make_tab(self)
        created = tab.new_mode(notify=False)
        row = tab._row_for(created["id"])
        row.edit_name.setText("Mine")
        row.txt_prompt.setPlainText("Rewrite this.")
        row.sampling_edits["temperature"].setText("0.3")
        marker = row.add_marker()
        marker.edit_prefix.setText("<char>")
        marker.edit_suffix.setText("</char>")
        self.assertTrue(tab.save_mode(row, notify=False))

        modes = load_all_modes(data_dir)
        saved = next(mode for mode in modes
                     if mode[LLM_MODE_NAME] == "Mine")
        self.assertEqual(saved[LLM_MODE_SYSTEM_PROMPT], "Rewrite this.")
        self.assertEqual(saved[LLM_MODE_SAMPLING]["temperature"], 0.3)
        self.assertEqual(saved[LLM_MODE_MARKERS][0]["prefix"], "<char>")
        self.assertEqual(saved[LLM_MODE_MARKERS][0]["suffix"], "</char>")

    def test_save_rejects_a_builtin_name(self):
        tab, _backend, _data_dir = make_tab(self)
        created = tab.new_mode(notify=False)
        row = tab._row_for(created["id"])
        row.edit_name.setText("Prose")
        self.assertFalse(tab.save_mode(row, notify=False))
        self.assertTrue(tab.lbl_modes_status.text().strip())

    def test_duplicate_builtin_makes_an_editable_copy(self):
        tab, _backend, data_dir = make_tab(self)
        copy = tab.duplicate_mode(LLM_BUILTIN_MODE_IDS[2], notify=False)
        self.assertIsNotNone(copy)
        self.assertNotIn(copy["id"], LLM_BUILTIN_MODE_IDS)
        self.assertFalse(copy["builtin"])
        row = tab._row_for(copy["id"])
        self.assertIsNotNone(row)
        self.assertFalse(row.is_builtin)
        self.assertEqual(row.lbl_name.text(), copy["name"])
        self.assertEqual(len(os.listdir(modes_dir(data_dir))), 1)

    def test_delete_builtin_is_refused(self):
        tab, _backend, _data_dir = make_tab(self)
        self.assertFalse(
            tab.delete_mode(LLM_BUILTIN_MODE_IDS[0], ask=False,
                            notify=False))
        self.assertTrue(tab.lbl_modes_status.text().strip())

    def test_delete_active_mode_clears_active_setting(self):
        tab, _backend, data_dir = make_tab(self)
        created = tab.new_mode(notify=False)
        tab._persist({LLM_SETTING_ACTIVE_MODE: created["id"]})
        tab.refresh_modes()
        self.assertFalse(tab._row_for(created["id"]).active_badge.isHidden())
        self.assertTrue(tab.delete_mode(created["id"], ask=False,
                                        notify=False))
        self.assertEqual(read_settings(data_dir)[LLM_SETTING_ACTIVE_MODE], "")
        self.assertIn("fell back", tab.lbl_modes_status.text())

    def test_export_and_import_never_activates(self):
        tab, _backend, data_dir = make_tab(
            self, settings={LLM_SETTING_ACTIVE_MODE:
                            LLM_BUILTIN_MODE_IDS[0]})
        path = os.path.join(tempfile.mkdtemp(prefix="pf_s80_export_"),
                            "prose.json")
        self.assertTrue(tab.export_mode_to(LLM_BUILTIN_MODE_IDS[2], path,
                                           notify=False))
        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)
        self.assertTrue(payload["mode"]["name"])
        self.assertTrue(payload["mode"]["system_prompt"])

        imported = tab.import_mode_from(path, notify=False)
        self.assertIsNotNone(imported)
        self.assertNotIn(imported["id"], LLM_BUILTIN_MODE_IDS)
        self.assertFalse(imported["builtin"])
        self.assertEqual(read_settings(data_dir)[LLM_SETTING_ACTIVE_MODE],
                         LLM_BUILTIN_MODE_IDS[0])
        self.assertIn("not activated", tab.lbl_modes_status.text())
        self.assertTrue(tab._row_for(imported["id"]).is_expanded())

    def test_load_prompt_from_txt(self):
        tab, _backend, _data_dir = make_tab(self)
        created = tab.new_mode(notify=False)
        row = tab._row_for(created["id"])
        path = os.path.join(tempfile.mkdtemp(prefix="pf_s80_txt_"),
                            "prompt.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write("A prompt from a file.")
        self.assertTrue(tab.load_prompt_from(row, path, notify=False))
        self.assertEqual(row.txt_prompt.toPlainText(),
                         "A prompt from a file.")
        self.assertTrue(row.is_expanded())
        self.assertIn("Save the mode", tab.lbl_modes_status.text())

    def test_markers_use_the_s79_row_and_stop_at_six(self):
        tab, _backend, _data_dir = make_tab(self)
        created = tab.new_mode(notify=False)
        row = tab._row_for(created["id"])
        rows = []
        for index in range(6):
            marker = row.add_marker()
            # A blank row is dropped on save by design; give each one a
            # prefix so the collected list is the full six.
            if marker is not None:
                marker.edit_prefix.setText(f"<m{index}>")
            rows.append(marker)
        self.assertTrue(all(isinstance(item, PromptPairRow)
                            for item in rows))
        self.assertEqual(len({item.scope() for item in rows}), 6)
        self.assertIsNone(row.add_marker())
        self.assertFalse(row.btn_add_marker.isEnabled())

        rows[0].check_verify.setChecked(True)
        markers = row.collect_markers()
        self.assertEqual(len(markers), 6)
        self.assertTrue(markers[0]["verify"])
        self.assertNotIn("apply", markers[0])

    def test_expanded_editor_grows_and_collapses(self):
        tab, _backend, _data_dir = make_tab(self)
        tab.show()
        QApplication.processEvents()
        row = tab.rows[0]
        collapsed = row.minimumHeight()
        card_collapsed = tab.modes_card.minimumHeight()
        row.set_expanded(True)
        QApplication.processEvents()
        expanded = row.minimumHeight()
        self.assertGreater(expanded, collapsed)
        self.assertGreater(row.editor.minimumHeight(), 0)
        self.assertGreater(tab.modes_card.minimumHeight(), card_collapsed)
        row.set_expanded(False)
        QApplication.processEvents()
        self.assertEqual(row.minimumHeight(), collapsed)


# ======================================================================
#                       MainWindow wiring
# ======================================================================
class MainWindowWiringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = MainWindow()

    @classmethod
    def tearDownClass(cls):
        cls.w.close()
        cls.w.deleteLater()

    def test_sidebar_order_and_stack_indices(self):
        labels = [label for _icon, label in MainWindow._NAV_ITEMS]
        self.assertEqual(labels,
                         ["Builder", "Library", "History", "Gallery",
                          "LLM", "LoRA", "Settings"])
        self.assertEqual(len(self.w.nav_buttons), 7)
        self.assertIn("LLM", self.w.nav_buttons[4].text())
        self.assertIs(self.w.stack.widget(4), self.w.llm_tab)
        self.assertIs(self.w.stack.widget(5), self.w.page_lora)
        self.assertIs(self.w.stack.widget(6), self.w.page_settings)
        self.assertIs(self.w.stack.widget(4), self.w.llm_tab)

    def test_nav_click_opens_the_llm_tab(self):
        self.w.nav_buttons[4].click()
        self.assertIs(self.w.stack.currentWidget(), self.w.llm_tab)
        self.assertTrue(self.w.nav_buttons[4].isChecked())


if __name__ == "__main__":
    unittest.main()
