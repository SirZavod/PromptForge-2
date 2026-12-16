"""Session 78 — `_llm_settings.json` and sampling profiles.

Pure data, no Qt. Covers D39 (one tolerant file, off by default, unknown
keys kept), D40/D62 (a profile per backend + model id, family defaults
from Appendix B, blanks not sent) and the D41 mode overrides on top.

Run:  python -m pytest tests/test_llm_settings_session78.py -q
"""
import json
import os
import shutil
import tempfile
import unittest

from backend.constants import (
    LLM_BACKEND_LMSTUDIO,
    LLM_BACKEND_OLLAMA,
    LLM_DEFAULT_TIMEOUT,
    LLM_DEFAULT_TTL,
    LLM_FAMILY_GEMMA,
    LLM_FAMILY_OTHER,
    LLM_FAMILY_QWEN,
    LLM_OLLAMA_MAX_TOKENS,
    LLM_PROFILE_FIELDS,
    LLM_PROFILE_MAX_TOKENS,
    LLM_SAMPLING_FIELDS,
)
from backend.llm_settings import (
    default_llm_settings,
    effective_sampling,
    ensure_sampling_profile,
    family_defaults,
    family_for_model,
    llm_enabled,
    load_llm_settings,
    max_tokens_limit,
    normalize_profile,
    normalize_profiles,
    sampling_profile,
    save_llm_settings,
    save_sampling_profile,
)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="pf_s78_settings_")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.path = os.path.join(self.dir, "_llm_settings.json")

    def raw(self):
        with open(self.path, encoding="utf-8") as f:
            return json.load(f)

    def write_raw(self, data):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def mode(self, **overrides):
        mode = {"sampling": {}, "max_tokens": 400}
        mode.update(overrides)
        return mode


class DefaultsTests(Fixture):
    def test_missing_file_is_off_by_default(self):
        settings = load_llm_settings(self.path)
        self.assertEqual(settings, default_llm_settings())
        self.assertFalse(settings["enabled"])
        self.assertEqual(settings["backend"], "lmstudio")
        self.assertEqual(settings["host"], "")
        self.assertIsNone(settings["port"])
        self.assertEqual(settings["timeout"], LLM_DEFAULT_TIMEOUT)
        self.assertEqual(settings["ttl"], LLM_DEFAULT_TTL)
        self.assertEqual(settings["model"], "")
        self.assertEqual(settings["sampling_profiles"], {})
        self.assertEqual(settings["active_mode"], "")

    def test_reading_creates_nothing(self):
        load_llm_settings(self.path)
        self.assertFalse(os.path.exists(self.path))

    def test_default_record_is_a_fresh_copy(self):
        first = default_llm_settings()
        first["sampling_profiles"]["x"] = {}
        self.assertEqual(default_llm_settings()["sampling_profiles"], {})


class TolerantReadTests(Fixture):
    def test_a_corrupt_file_is_the_default_record(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertEqual(load_llm_settings(self.path), default_llm_settings())

    def test_wrong_types_fall_back(self):
        self.write_raw({
            "enabled": "maybe", "backend": "unknown", "host": 5,
            "port": "99999", "token": None, "timeout": -3, "ttl": -1,
            "model": ["x"], "active_mode": 7,
            "sampling_profiles": ["nope"],
        })
        settings = load_llm_settings(self.path)
        self.assertFalse(settings["enabled"])
        self.assertEqual(settings["backend"], "lmstudio")
        self.assertEqual(settings["host"], "")
        self.assertIsNone(settings["port"])
        self.assertEqual(settings["token"], "")
        self.assertEqual(settings["timeout"], LLM_DEFAULT_TIMEOUT)
        self.assertEqual(settings["ttl"], LLM_DEFAULT_TTL)
        self.assertEqual(settings["model"], "")
        self.assertEqual(settings["active_mode"], "")
        self.assertEqual(settings["sampling_profiles"], {})

    def test_enabled_accepts_honest_spellings_only(self):
        for raw, expected in ((True, True), (1, True), ("true", True),
                              ("ON", True), ("yes", True), (False, False),
                              (0, False), ("false", False), ("off", False),
                              ("garbage", False), (None, False), ([], False)):
            self.write_raw({"enabled": raw})
            self.assertIs(load_llm_settings(self.path)["enabled"], expected, raw)

    def test_port_and_token_are_normalised(self):
        self.write_raw({"port": "1234", "token": "  abc  "})
        settings = load_llm_settings(self.path)
        self.assertEqual(settings["port"], 1234)
        self.assertEqual(settings["token"], "abc")

    def test_known_backends_are_kept(self):
        for backend in ("lmstudio", "ollama", "openai_compat"):
            self.write_raw({"backend": backend.upper()})
            self.assertEqual(load_llm_settings(self.path)["backend"], backend)

    def test_timeout_and_ttl_come_from_strings(self):
        self.write_raw({"timeout": "45.5", "ttl": "0"})
        settings = load_llm_settings(self.path)
        self.assertEqual(settings["timeout"], 45.5)
        self.assertEqual(settings["ttl"], 0)


class SaveTests(Fixture):
    def test_partial_save_keeps_everything_else(self):
        save_llm_settings(self.path, {"enabled": True})
        save_llm_settings(self.path, {"model": "gemma-3-4b-it"})
        settings = load_llm_settings(self.path)
        self.assertTrue(settings["enabled"])
        self.assertEqual(settings["model"], "gemma-3-4b-it")
        self.assertEqual(settings["backend"], "lmstudio")

    def test_changes_are_normalized(self):
        saved = save_llm_settings(self.path, {"port": "1234", "ttl": "-5",
                                              "enabled": "true"})
        self.assertEqual(saved["port"], 1234)
        self.assertEqual(saved["ttl"], LLM_DEFAULT_TTL)
        self.assertTrue(saved["enabled"])
        self.assertEqual(load_llm_settings(self.path), saved)

    def test_unknown_keys_survive(self):
        self.write_raw({"enabled": True, "future_key": {"a": 1},
                        "another": [1, 2]})
        save_llm_settings(self.path, {"model": "x"})
        raw = self.raw()
        self.assertEqual(raw["future_key"], {"a": 1})
        self.assertEqual(raw["another"], [1, 2])
        self.assertEqual(raw["model"], "x")
        self.assertTrue(raw["enabled"])

    def test_saving_creates_the_folder_and_file(self):
        nested = os.path.join(self.dir, "data", "_llm_settings.json")
        save_llm_settings(nested, {"enabled": True})
        self.assertTrue(os.path.isfile(nested))

    def test_corrupt_file_is_replaced_with_a_valid_one(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{oops")
        save_llm_settings(self.path, {"enabled": True})
        self.assertTrue(self.raw()["enabled"])

    def test_llm_enabled_helper(self):
        self.assertTrue(llm_enabled({"enabled": True}))
        self.assertFalse(llm_enabled({"enabled": "false"}))
        self.assertFalse(llm_enabled({}))
        self.assertFalse(llm_enabled(None))


class ProfileTests(Fixture):
    def test_profile_shape_and_blanks(self):
        profile = normalize_profile({"temperature": "0.7", "top_k": "20",
                                     "min_p": 0, "presence_penalty": "",
                                     "junk": 1})
        self.assertEqual(list(profile), list(LLM_PROFILE_FIELDS))
        self.assertEqual(profile["temperature"], 0.7)
        self.assertEqual(profile["top_k"], 20)
        self.assertEqual(profile["min_p"], 0.0)
        self.assertEqual(profile["presence_penalty"], "")
        self.assertEqual(profile[LLM_PROFILE_MAX_TOKENS], "")

    def test_profile_max_tokens_is_an_integer_or_blank(self):
        self.assertEqual(
            normalize_profile({"max_tokens": "1200"})[LLM_PROFILE_MAX_TOKENS],
            1200)
        for bad in (0, -5, "junk", "", None, True):
            self.assertEqual(
                normalize_profile({"max_tokens": bad})[LLM_PROFILE_MAX_TOKENS],
                "")

    def test_save_sampling_profile_clamps_to_backend_cap(self):
        save_sampling_profile(self.path, LLM_BACKEND_OLLAMA, "gemma3:4b",
                              {"max_tokens": 9000})
        saved = self.raw()["sampling_profiles"][LLM_BACKEND_OLLAMA]["gemma3:4b"]
        self.assertEqual(saved[LLM_PROFILE_MAX_TOKENS], LLM_OLLAMA_MAX_TOKENS)
        saved = save_sampling_profile(self.path, LLM_BACKEND_LMSTUDIO,
                                      "gemma-3-4b", {"max_tokens": 12000})
        self.assertEqual(saved[LLM_PROFILE_MAX_TOKENS], 12000)
        self.assertGreater(max_tokens_limit(LLM_BACKEND_LMSTUDIO),
                           LLM_OLLAMA_MAX_TOKENS)

    def test_profiles_are_nested_per_backend(self):
        profiles = normalize_profiles({
            "lmstudio": {"gemma": {"temperature": 0.8}},
            "ollama": {"qwen": {"temperature": 0.7}},
            "future": {"model": {"top_p": 0.5}},
            "": {"x": {"temperature": 1}},
            "lmstudio2": "nope",
        })
        self.assertEqual(profiles["lmstudio"]["gemma"]["temperature"], 0.8)
        self.assertEqual(profiles["ollama"]["qwen"]["temperature"], 0.7)
        self.assertEqual(profiles["future"]["model"]["top_p"], 0.5)
        self.assertNotIn("", profiles)
        self.assertNotIn("lmstudio2", profiles)

    def test_family_detection(self):
        self.assertEqual(family_for_model("qwen3.5-2b-instruct"), LLM_FAMILY_QWEN)
        self.assertEqual(family_for_model("Gemma-3-4B-IT"), LLM_FAMILY_GEMMA)
        self.assertEqual(family_for_model("llama-3.2"), LLM_FAMILY_OTHER)
        self.assertEqual(family_for_model(""), LLM_FAMILY_OTHER)
        self.assertEqual(family_for_model(None), LLM_FAMILY_OTHER)

    def test_family_defaults_match_appendix_b(self):
        qwen = family_defaults("qwen3.5-2b")
        self.assertEqual(qwen["temperature"], 0.7)
        self.assertEqual(qwen["top_p"], 0.8)
        self.assertEqual(qwen["top_k"], 20)
        self.assertEqual(qwen["min_p"], 0.0)
        self.assertEqual(qwen["repeat_penalty"], 1.0)
        self.assertEqual(qwen["presence_penalty"], 0.5)
        gemma = family_defaults("gemma-3-4b-it")
        self.assertEqual(gemma["temperature"], 0.8)
        self.assertEqual(gemma["top_p"], 0.95)
        self.assertEqual(gemma["top_k"], 64)
        self.assertEqual(gemma["min_p"], 0.0)
        self.assertEqual(gemma["repeat_penalty"], 1.0)
        self.assertEqual(gemma["presence_penalty"], "")
        other = family_defaults("mystery-model")
        self.assertEqual(other["temperature"], 0.7)
        self.assertEqual(other["top_p"], "")
        self.assertEqual(other["presence_penalty"], "")

    def test_prose_raises_presence_for_qwen_only(self):
        self.assertEqual(family_defaults("qwen3.5-2b",
                                         mode_id="builtin_prose")["presence_penalty"],
                         1.0)
        self.assertEqual(family_defaults("qwen3.5-2b",
                                         mode_id="builtin_tags_strict")
                         ["presence_penalty"], 0.5)
        self.assertEqual(family_defaults("gemma-3-4b",
                                         mode_id="builtin_prose")
                         ["presence_penalty"], "")

    def test_stored_profile_wins_per_backend_and_model(self):
        save_llm_settings(self.path, {"sampling_profiles": {
            "lmstudio": {"gemma-3-4b-it": {"temperature": 0.2}},
            "ollama": {"gemma-3-4b-it": {"temperature": 0.9}},
        }})
        settings = load_llm_settings(self.path)
        self.assertEqual(
            sampling_profile(settings, "lmstudio", "gemma-3-4b-it")["temperature"],
            0.2)
        self.assertEqual(
            sampling_profile(settings, "ollama", "gemma-3-4b-it")["temperature"],
            0.9)
        # Not stored for this backend/model -> family defaults.
        self.assertEqual(
            sampling_profile(settings, "openai_compat", "gemma-3-4b-it")
            ["temperature"], 0.8)
        self.assertEqual(
            sampling_profile(settings, "lmstudio", "qwen3.5-2b")["top_k"], 20)

    def test_stored_all_blank_profile_is_honoured(self):
        save_llm_settings(self.path, {"sampling_profiles": {
            "lmstudio": {"gemma": {}}}})
        profile = sampling_profile(load_llm_settings(self.path),
                                   "lmstudio", "gemma")
        self.assertTrue(all(profile[name] == "" for name in LLM_SAMPLING_FIELDS))

    def test_ensure_prefills_once_and_persists(self):
        profile = ensure_sampling_profile(self.path, "lmstudio", "gemma-3-4b",
                                          mode_id="builtin_prose")
        self.assertEqual(profile["temperature"], 0.8)
        raw = self.raw()
        self.assertEqual(
            raw["sampling_profiles"]["lmstudio"]["gemma-3-4b"]["top_k"], 64)
        # A user edit must survive a second "first use".
        save_sampling_profile(self.path, "lmstudio", "gemma-3-4b",
                              {"temperature": 0.1})
        again = ensure_sampling_profile(self.path, "lmstudio", "gemma-3-4b")
        self.assertEqual(again["temperature"], 0.1)

    def test_ensure_accepts_a_settings_dict(self):
        settings = load_llm_settings(self.path)
        profile = ensure_sampling_profile(
            self.path, "lmstudio", "qwen3.5-2b", settings=settings)
        self.assertEqual(profile["top_k"], 20)
        saved = load_llm_settings(self.path)
        self.assertIn("qwen3.5-2b",
                      saved["sampling_profiles"]["lmstudio"])

    def test_save_sampling_profile_normalizes(self):
        saved = save_sampling_profile(self.path, "lmstudio", "m",
                                      {"temperature": "0.3", "top_k": "5"})
        self.assertEqual(saved["temperature"], 0.3)
        self.assertEqual(saved["top_k"], 5)
        self.assertEqual(
            sampling_profile(load_llm_settings(self.path), "lmstudio", "m")
            ["top_k"], 5)


class EffectiveSamplingTests(Fixture):
    SETTINGS = {
        "sampling_profiles": {
            "lmstudio": {
                "gemma-3-4b": {"temperature": 0.8, "top_p": 0.95, "top_k": 64,
                               "min_p": 0, "repeat_penalty": 1.0,
                               "presence_penalty": ""},
            }
        }
    }

    def test_profile_values_are_sent_and_blanks_are_not(self):
        params = effective_sampling(self.SETTINGS, "lmstudio", "gemma-3-4b")
        self.assertEqual(params["temperature"], 0.8)
        self.assertEqual(params["top_k"], 64)
        self.assertEqual(params["min_p"], 0)
        self.assertNotIn("presence_penalty", params)
        self.assertEqual(params["max_tokens"], 500)

    def test_mode_overrides_win(self):
        mode = {"sampling": {"temperature": 0.3, "presence_penalty": 1.0},
                "max_tokens": 700}
        params = effective_sampling(self.SETTINGS, "lmstudio", "gemma-3-4b",
                                    mode)
        self.assertEqual(params["temperature"], 0.3)
        self.assertEqual(params["presence_penalty"], 1.0)
        self.assertEqual(params["top_p"], 0.95)
        self.assertEqual(params["max_tokens"], 700)

    def test_blank_override_does_not_clear_the_profile(self):
        mode = {"sampling": {"temperature": "", "top_p": None},
                "max_tokens": 400}
        params = effective_sampling(self.SETTINGS, "lmstudio", "gemma-3-4b",
                                    mode)
        self.assertEqual(params["temperature"], 0.8)
        self.assertEqual(params["top_p"], 0.95)

    def test_unstored_model_gets_family_defaults(self):
        params = effective_sampling(self.SETTINGS, "lmstudio", "qwen3.5-2b")
        self.assertEqual(params["temperature"], 0.7)
        self.assertEqual(params["top_k"], 20)
        self.assertEqual(params["max_tokens"], 500)

    def test_mode_without_limits_uses_the_default(self):
        params = effective_sampling(self.SETTINGS, "lmstudio", "gemma-3-4b",
                                    {"sampling": {}})
        self.assertEqual(params["max_tokens"], 500)
        params = effective_sampling(self.SETTINGS, "lmstudio", "gemma-3-4b",
                                    {"sampling": {}, "max_tokens": 0})
        self.assertEqual(params["max_tokens"], 500)

    def test_unstored_profile_defaults_are_mode_aware(self):
        prose = {"id": "builtin_prose", "sampling": {}, "max_tokens": 700}
        params = effective_sampling(self.SETTINGS, "lmstudio", "qwen3.5-2b",
                                    prose)
        self.assertEqual(params["presence_penalty"], 1.0)
        self.assertEqual(params["max_tokens"], 700)
        strict = {"id": "builtin_tags_strict", "sampling": {}}
        self.assertEqual(
            effective_sampling(self.SETTINGS, "lmstudio", "qwen3.5-2b",
                               strict)["presence_penalty"], 0.5)

    def test_profile_max_tokens_wins_over_mode(self):
        settings = {"sampling_profiles": {
            "lmstudio": {"gemma-3-4b": {"max_tokens": 1500}}}}
        mode = {"sampling": {}, "max_tokens": 400}
        params = effective_sampling(settings, "lmstudio", "gemma-3-4b", mode)
        self.assertEqual(params["max_tokens"], 1500)

    def test_profile_max_tokens_is_clamped_per_backend(self):
        settings = {"sampling_profiles": {
            "ollama": {"gemma3:4b": {"max_tokens": 9000}},
            "lmstudio": {"gemma-3-4b": {"max_tokens": 9000}}}}
        self.assertEqual(
            effective_sampling(settings, "ollama", "gemma3:4b")["max_tokens"],
            LLM_OLLAMA_MAX_TOKENS)
        self.assertEqual(
            effective_sampling(settings, "lmstudio", "gemma-3-4b")
            ["max_tokens"], 9000)

    def test_mode_limit_is_also_clamped_for_ollama(self):
        mode = {"sampling": {}, "max_tokens": 7000}
        params = effective_sampling(self.SETTINGS, "ollama", "gemma3:4b",
                                    mode)
        self.assertEqual(params["max_tokens"], LLM_OLLAMA_MAX_TOKENS)


if __name__ == "__main__":
    unittest.main()
