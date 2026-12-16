"""Session 76 — LM Studio backend and the shared D59 contract.

Run:
    python -m pytest tests/test_llm_client_session76.py -q
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.constants import (
    LLM_BACKEND_DEFAULT_PORTS,
    LLM_BACKEND_LMSTUDIO,
    LLM_CHAT_PATH,
    LLM_CLEANING_DEFAULTS,
    LLM_CLEANING_UNDERSCORES,
    LLM_DEFAULT_TIMEOUT,
    LLM_DEFAULT_TTL,
    LLM_ERROR_AUTH,
    LLM_ERROR_BAD_RESPONSE,
    LLM_ERROR_CANCELLED,
    LLM_ERROR_CONNECTION,
    LLM_ERROR_EMPTY_ANSWER,
    LLM_ERROR_EMPTY_ANSWER_LIMIT,
    LLM_ERROR_HINTS,
    LLM_ERROR_HTTP,
    LLM_ERROR_LOCKED_CHANGED,
    LLM_ERROR_MODEL_NOT_FOUND,
    LLM_ERROR_TEXT,
    LLM_ERROR_TIMEOUT,
    LLM_LMSTUDIO_MODELS_PATH,
    LLM_LMSTUDIO_UNLOAD_PATH,
    LLM_OPENAI_MODELS_PATH,
    LLM_SCOPE_LABELS,
    LLM_SCOPES,
    LLM_UNLOAD_TIMEOUT,
    LLM_WARN_CUT_OFF,
    LLM_WARN_REPEATED_TAGS,
    LLM_WARNING_TEXT,
)
from backend.llm_client import LLMError, LMStudioBackend, get_backend
from tests.llm_contract import FakeLLMServer, LLMBackendContractMixin


class TestLMStudioContract(LLMBackendContractMixin, unittest.TestCase):
    """The same suite S84 runs against Ollama and the generic backend."""

    expected_model = "gemma-3-4b-it"

    def make_backend(self, port, token=""):
        return LMStudioBackend(host="127.0.0.1", port=port, token=token,
                               timeout=5.0, ttl=600)

    def models_route(self):
        return LLM_LMSTUDIO_MODELS_PATH

    def chat_route(self):
        return LLM_CHAT_PATH

    def unload_route(self):
        return LLM_LMSTUDIO_UNLOAD_PATH

    def models_payload(self, models):
        items = [{"model_key": m} if isinstance(m, str) else m
                 for m in models]
        return {"models": items}

    def chat_payload(self, text):
        return {"choices": [{"message": {"role": "assistant",
                                         "content": text}}]}


class LMStudioCase(unittest.TestCase):
    def setUp(self):
        self.server = FakeLLMServer()
        self.addCleanup(self.server.close)
        self.backend = LMStudioBackend(host="127.0.0.1",
                                       port=self.server.port,
                                       timeout=5.0, ttl=600)

    def chat(self, **kwargs):
        params = kwargs.pop("params", {"temperature": 0.7})
        return self.backend.chat("SYS", "USR", "m1", params=params, **kwargs)

    def serve_answer(self, text="ok"):
        self.server.route(LLM_CHAT_PATH, {
            "choices": [{"message": {"content": text}}]})


class TestModelListAndFallback(LMStudioCase):
    def test_v1_list_is_used_when_available(self):
        self.server.route(LLM_LMSTUDIO_MODELS_PATH, {
            "models": [{"model_key": "a"}, {"model_key": "b"}]})
        self.assertEqual(self.backend.list_models(), ["a", "b"])
        self.assertTrue(self.backend.capabilities.can_unload)

    def test_missing_api_v1_falls_back_to_openai_models(self):
        self.server.route(LLM_LMSTUDIO_MODELS_PATH, {"error": "no"},
                          status=404)
        self.server.route(LLM_OPENAI_MODELS_PATH, {
            "object": "list", "data": [{"id": "old-model"}]})
        self.assertEqual(self.backend.list_models(), ["old-model"])
        self.assertTrue(self.backend.test_connection()["api_v1"] is False)

    def test_missing_api_v1_disables_unload(self):
        self.server.route(LLM_LMSTUDIO_MODELS_PATH, {"error": "no"},
                          status=404)
        self.server.route(LLM_OPENAI_MODELS_PATH,
                          {"data": [{"id": "old-model"}]})
        self.backend.list_models()
        self.assertFalse(self.backend.capabilities.can_unload)
        self.assertFalse(self.backend.unload("old-model"))
        self.assertEqual(
            self.server.requests_for(LLM_LMSTUDIO_UNLOAD_PATH), [])

    def test_a_connection_error_does_not_start_the_fallback(self):
        backend = LMStudioBackend(host="127.0.0.1",
                                  port=FakeLLMServer.free_port())
        with self.assertRaises(LLMError) as caught:
            backend.list_models()
        self.assertEqual(caught.exception.code, LLM_ERROR_CONNECTION)

    def test_connection_failure_on_the_fallback_is_reported(self):
        self.server.route(LLM_LMSTUDIO_MODELS_PATH, {"error": "no"},
                          status=404)
        with self.assertRaises(LLMError) as caught:
            self.backend.list_models()
        self.assertEqual(caught.exception.code, LLM_ERROR_HTTP)
        self.assertEqual(caught.exception.status, 404)

    def test_api_v1_entries_use_key_and_loaded_instances(self):
        # Session 80 fix: LM Studio's /api/v1/models calls the id "key"
        # and puts the loaded instance under "loaded_instances". Before
        # the fix every entry was skipped and Test connection reported
        # 0 models.
        self.server.route(LLM_LMSTUDIO_MODELS_PATH, {
            "data": [
                {"type": "llm", "key": "qwen/qwen3-4b",
                 "loaded_instances": [{"id": "qwen/qwen3-4b"}]},
                {"type": "llm", "key": "google/gemma-3-4b"},
            ]})
        self.assertEqual(self.backend.list_models(),
                         ["qwen/qwen3-4b", "google/gemma-3-4b"])
        result = self.backend.test_connection()
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["models"],
                         ["qwen/qwen3-4b", "google/gemma-3-4b"])

    def test_api_v1_embedding_models_are_skipped(self):
        self.server.route(LLM_LMSTUDIO_MODELS_PATH, {
            "data": [
                {"type": "llm", "key": "chat-model"},
                {"type": "embedding", "key": "text-embedding-nomic"},
                {"type": "embeddings", "key": "another-embedding"},
            ]})
        self.assertEqual(self.backend.list_models(), ["chat-model"])

    def test_loaded_instances_supply_the_unload_id(self):
        self.server.route(LLM_LMSTUDIO_MODELS_PATH, {
            "data": [{"type": "llm", "key": "m1",
                      "loaded_instances": [{"id": "inst-42"}]}]})
        self.server.route(LLM_LMSTUDIO_UNLOAD_PATH, {})
        self.backend.list_models()
        self.assertTrue(self.backend.unload("m1"))
        body = self.server.last_request(LLM_LMSTUDIO_UNLOAD_PATH)["body"]
        self.assertEqual(body, {"instance_id": "inst-42"})


class TestUnload(LMStudioCase):
    def test_instance_id_from_the_list_is_used(self):
        self.server.route(LLM_LMSTUDIO_MODELS_PATH, {
            "models": [{"model_key": "m1", "instance_id": "inst-9"}]})
        self.server.route(LLM_LMSTUDIO_UNLOAD_PATH, {})
        self.backend.list_models()
        self.assertTrue(self.backend.unload("m1"))
        body = self.server.last_request(LLM_LMSTUDIO_UNLOAD_PATH)["body"]
        self.assertEqual(body, {"instance_id": "inst-9"})

    def test_model_id_is_used_without_an_instance(self):
        # Listed without a loaded instance means it is not in VRAM: the
        # unload is a silent no-op, not a request with the model key.
        self.server.route(LLM_LMSTUDIO_MODELS_PATH,
                          {"models": [{"model_key": "m1"}]})
        self.assertTrue(self.backend.unload("m1"))
        self.assertEqual(
            self.server.requests_for(LLM_LMSTUDIO_UNLOAD_PATH), [])
        self.assertFalse(self.backend.last_unload_unsupported)

    def test_model_id_is_used_without_a_list_call(self):
        # S82 fix: the Builder's fresh backend knows no instance id, so
        # it asks the list first and unloads by the id it finds there.
        self.server.route(LLM_LMSTUDIO_MODELS_PATH, {
            "models": [{"model_key": "m1",
                        "loaded_instances": [{"id": "inst-77"}]}]})
        self.server.route(LLM_LMSTUDIO_UNLOAD_PATH, {})
        self.assertTrue(self.backend.unload(
            "m1", timeout=LLM_UNLOAD_TIMEOUT))
        body = self.server.last_request(LLM_LMSTUDIO_UNLOAD_PATH)["body"]
        self.assertEqual(body, {"instance_id": "inst-77"})
        self.assertFalse(self.backend.last_unload_unsupported)

    def test_unload_404_switches_the_capability_off(self):
        self.server.route(LLM_LMSTUDIO_MODELS_PATH, {
            "models": [{"model_key": "m1", "instance_id": "inst-9"}]})
        self.server.route(LLM_LMSTUDIO_UNLOAD_PATH, {"error": "no route"},
                          status=404)
        self.assertFalse(self.backend.unload("m1"))
        self.assertTrue(self.backend.last_unload_unsupported)
        self.assertFalse(self.backend.capabilities.can_unload)
        self.assertFalse(self.backend.unload("m1"))
        self.assertEqual(
            len(self.server.requests_for(LLM_LMSTUDIO_UNLOAD_PATH)), 1)

    def test_instance_body_rejected_retries_with_the_model_id(self):
        self.server.route(LLM_LMSTUDIO_MODELS_PATH, {
            "models": [{"model_key": "m1", "instance_id": "inst-9"}]})
        self.server.route_sequence(LLM_LMSTUDIO_UNLOAD_PATH, [
            {"status": 400, "payload": {"error": "unknown instance_id"}},
            {"status": 200, "payload": {}},
        ])
        self.backend.list_models()
        self.assertTrue(self.backend.unload("m1"))
        bodies = [r["body"] for r in
                  self.server.requests_for(LLM_LMSTUDIO_UNLOAD_PATH)]
        self.assertEqual(bodies[0], {"instance_id": "inst-9"})
        self.assertEqual(bodies[1], {"model": "m1"})


class TestChatBody(LMStudioCase):
    def test_default_ttl_is_sent(self):
        self.serve_answer()
        self.chat()
        body = self.server.last_request(LLM_CHAT_PATH)["body"]
        self.assertEqual(body["ttl"], 600)

    def test_per_request_ttl_overrides_the_default(self):
        self.serve_answer()
        self.chat(ttl=30)
        body = self.server.last_request(LLM_CHAT_PATH)["body"]
        self.assertEqual(body["ttl"], 30)

    def test_blank_sampling_fields_are_not_sent(self):
        self.serve_answer()
        self.chat(params={
            "temperature": "0.8", "top_p": "0.95", "top_k": "64",
            "min_p": 0, "repeat_penalty": "1.0",
            "presence_penalty": "", "max_tokens": "500",
        })
        body = self.server.last_request(LLM_CHAT_PATH)["body"]
        self.assertEqual(body["temperature"], 0.8)
        self.assertEqual(body["top_p"], 0.95)
        self.assertEqual(body["top_k"], 64)
        self.assertIsInstance(body["top_k"], int)
        self.assertEqual(body["min_p"], 0.0)
        self.assertEqual(body["repeat_penalty"], 1.0)
        self.assertEqual(body["max_tokens"], 500)
        self.assertIsInstance(body["max_tokens"], int)
        self.assertNotIn("presence_penalty", body)

    def test_rejected_sampling_field_is_dropped_and_reported(self):
        self.server.route_sequence(LLM_CHAT_PATH, [
            {"status": 400, "payload": {"error": "Invalid parameter: top_k"}},
            {"status": 200,
             "payload": {"choices": [{"message": {"content": "ok"}}]}},
        ])
        text = self.chat(params={"temperature": 0.7, "top_k": 20})
        self.assertEqual(text, "ok")
        self.assertEqual(self.backend.last_dropped_params, ["top_k"])
        bodies = [r["body"] for r in
                  self.server.requests_for(LLM_CHAT_PATH)]
        self.assertIn("top_k", bodies[0])
        self.assertNotIn("top_k", bodies[1])
        self.assertIn("temperature", bodies[1])

    def test_rejected_ttl_is_dropped_and_reported(self):
        self.server.route_sequence(LLM_CHAT_PATH, [
            {"status": 400, "payload": {"error": "ttl is not supported"}},
            {"status": 200,
             "payload": {"choices": [{"message": {"content": "ok"}}]}},
        ])
        self.assertEqual(self.chat(), "ok")
        self.assertEqual(self.backend.last_dropped_params, ["ttl"])
        body = self.server.last_request(LLM_CHAT_PATH)["body"]
        self.assertNotIn("ttl", body)

    def test_unrelated_400_is_not_retried(self):
        self.server.route(LLM_CHAT_PATH, {"error": "bad request"},
                          status=400)
        with self.assertRaises(LLMError) as caught:
            self.chat()
        self.assertEqual(caught.exception.code, LLM_ERROR_HTTP)
        self.assertEqual(len(self.server.requests_for(LLM_CHAT_PATH)), 1)

    def test_unknown_model_404_maps_to_model_not_found(self):
        self.server.route(LLM_CHAT_PATH, {"error": "model not found"},
                          status=404)
        with self.assertRaises(LLMError) as caught:
            self.chat()
        self.assertEqual(caught.exception.code, LLM_ERROR_MODEL_NOT_FOUND)

    def test_reasoning_only_reply_gets_the_limit_error(self):
        self.server.route(LLM_CHAT_PATH, {
            "choices": [{"message": {"content": "",
                                     "reasoning_content": "step 1..."},
                         "finish_reason": "length"}]})
        with self.assertRaises(LLMError) as caught:
            self.chat()
        self.assertEqual(caught.exception.code, LLM_ERROR_EMPTY_ANSWER_LIMIT)

    def test_empty_model_raises_without_a_request(self):
        with self.assertRaises(LLMError) as caught:
            self.backend.chat("SYS", "USR", "   ")
        self.assertEqual(caught.exception.code, LLM_ERROR_MODEL_NOT_FOUND)
        self.assertEqual(self.server.requests_for(LLM_CHAT_PATH), [])


class TestFactory(unittest.TestCase):
    def test_defaults(self):
        backend = get_backend()
        self.assertIsInstance(backend, LMStudioBackend)
        self.assertEqual(backend.host, "127.0.0.1")
        self.assertEqual(backend.port, 1234)
        self.assertEqual(backend.token, "")
        self.assertEqual(backend.timeout, LLM_DEFAULT_TIMEOUT)
        self.assertEqual(backend.ttl, LLM_DEFAULT_TTL)

    def test_saved_values_are_read_tolerantly(self):
        backend = get_backend({
            "backend": " LMSTUDIO ",
            "host": "http://10.0.0.5:4321/",
            "port": "  ",
            "token": " secret ",
            "timeout": "30",
            "ttl": "0",
        })
        self.assertEqual(backend.host, "10.0.0.5")
        self.assertEqual(backend.port, 4321)
        self.assertEqual(backend.token, "secret")
        self.assertEqual(backend.timeout, 30.0)
        self.assertEqual(backend.ttl, 0)

    def test_explicit_port_wins_over_the_host_suffix(self):
        backend = get_backend({"host": "10.0.0.5:4321", "port": "9999"})
        self.assertEqual(backend.host, "10.0.0.5")
        self.assertEqual(backend.port, 9999)

    def test_garbage_falls_back_to_defaults(self):
        backend = get_backend({
            "port": "garbage", "timeout": "-5", "ttl": "NaN",
            "host": "", "token": None})
        self.assertEqual(backend.port, 1234)
        self.assertEqual(backend.timeout, LLM_DEFAULT_TIMEOUT)
        self.assertEqual(backend.ttl, LLM_DEFAULT_TTL)
        self.assertEqual(backend.host, "127.0.0.1")
        self.assertEqual(backend.token, "")

    def test_out_of_range_port_falls_back_to_default(self):
        self.assertEqual(get_backend({"port": 70000}).port, 1234)
        self.assertEqual(get_backend({"port": 0}).port, 1234)

    def test_unknown_backend_falls_back_to_lmstudio(self):
        backend = get_backend({"backend": "not-a-real-backend"})
        self.assertIsInstance(backend, LMStudioBackend)
        self.assertEqual(backend.port,
                         LLM_BACKEND_DEFAULT_PORTS[LLM_BACKEND_LMSTUDIO])

    def test_non_dict_settings_are_accepted(self):
        self.assertIsInstance(get_backend(None), LMStudioBackend)
        self.assertIsInstance(get_backend(["nope"]), LMStudioBackend)


class TestSharedConstants(unittest.TestCase):
    def test_scopes_and_labels_agree(self):
        self.assertEqual(len(LLM_SCOPES), 6)
        self.assertEqual(set(LLM_SCOPES), set(LLM_SCOPE_LABELS))
        self.assertEqual(len(set(LLM_SCOPES)), 6)

    def test_every_error_code_has_text_and_a_hint(self):
        codes = (LLM_ERROR_CONNECTION, LLM_ERROR_TIMEOUT, LLM_ERROR_AUTH,
                 LLM_ERROR_HTTP, LLM_ERROR_MODEL_NOT_FOUND,
                 LLM_ERROR_EMPTY_ANSWER, LLM_ERROR_EMPTY_ANSWER_LIMIT,
                 LLM_ERROR_BAD_RESPONSE,
                 LLM_ERROR_CANCELLED, LLM_ERROR_LOCKED_CHANGED)
        for code in codes:
            self.assertIn(code, LLM_ERROR_TEXT)
            self.assertIn(code, LLM_ERROR_HINTS)
            self.assertTrue(LLM_ERROR_HINTS[code])

    def test_warning_codes_have_text(self):
        self.assertIn(LLM_WARN_REPEATED_TAGS, LLM_WARNING_TEXT)
        self.assertIn(LLM_WARN_CUT_OFF, LLM_WARNING_TEXT)

    def test_new_user_modes_keep_underscores(self):
        self.assertFalse(LLM_CLEANING_DEFAULTS[LLM_CLEANING_UNDERSCORES])

    def test_transport_defaults(self):
        self.assertEqual(LLM_DEFAULT_TIMEOUT, 120)
        self.assertEqual(LLM_DEFAULT_TTL, 600)
        self.assertEqual(LLM_BACKEND_DEFAULT_PORTS[LLM_BACKEND_LMSTUDIO], 1234)


if __name__ == "__main__":
    unittest.main()
