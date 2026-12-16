"""Session 84 — Ollama and generic OpenAI-compatible backends (D60/D61).

Both implementations run through the same D59 contract mixin as LM
Studio, plus their own request-shape tests. No real server is needed:
the shared `FakeLLMServer` records every body.

Run:
    python -m pytest tests/test_llm_backends_session84.py -q
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.constants import (
    LLM_BACKEND_DEFAULT_PORTS,
    LLM_BACKEND_OLLAMA,
    LLM_BACKEND_OPENAI_COMPAT,
    LLM_CHAT_PATH,
    LLM_ERROR_CONNECTION,
    LLM_ERROR_EMPTY_ANSWER_LIMIT,
    LLM_ERROR_MODEL_NOT_FOUND,
    LLM_OLLAMA_CHAT_PATH,
    LLM_OLLAMA_DEFAULT_NUM_CTX,
    LLM_OLLAMA_MAX_TOKENS,
    LLM_OLLAMA_GENERATE_PATH,
    LLM_OLLAMA_PS_PATH,
    LLM_OLLAMA_TAGS_PATH,
    LLM_OPENAI_MODELS_PATH,
)
from backend.llm_client import (
    LLMError,
    OllamaBackend,
    OpenAICompatBackend,
    get_backend,
)
from tests.llm_contract import FakeLLMServer, LLMBackendContractMixin


class TestOllamaContract(LLMBackendContractMixin, unittest.TestCase):
    expected_model = "gemma3:4b"

    def make_backend(self, port, token=""):
        return OllamaBackend(host="127.0.0.1", port=port, token=token,
                             timeout=5.0, ttl=600)

    def models_route(self):
        return LLM_OLLAMA_TAGS_PATH

    def chat_route(self):
        return LLM_OLLAMA_CHAT_PATH

    def unload_route(self):
        return LLM_OLLAMA_GENERATE_PATH

    def models_payload(self, models):
        return {"models": [{"name": m} if isinstance(m, str) else m
                           for m in models]}

    def chat_payload(self, text):
        return {"message": {"role": "assistant", "content": text}}

    def assert_ttl(self, body, value):
        self.assertEqual(body.get("keep_alive"), value)

    def assert_sampling(self, body):
        options = body.get("options") or {}
        self.assertEqual(options.get("temperature"), 0.7)
        self.assertEqual(options.get("num_predict"), 123)
        self.assertGreaterEqual(options.get("num_ctx"),
                                LLM_OLLAMA_DEFAULT_NUM_CTX)


class OllamaCase(unittest.TestCase):
    def setUp(self):
        self.server = FakeLLMServer()
        self.addCleanup(self.server.close)
        self.backend = OllamaBackend(host="127.0.0.1",
                                     port=self.server.port,
                                     timeout=5.0, ttl=600)
        self.server.route(LLM_OLLAMA_TAGS_PATH,
                          {"models": [{"name": "gemma3:4b"}]})
        self.server.route(LLM_OLLAMA_CHAT_PATH,
                          {"message": {"content": "ok"}})

    def chat(self, **kwargs):
        params = kwargs.pop("params", {"temperature": 0.7})
        return self.backend.chat("SYS", "USR", "gemma3:4b",
                                 params=params, **kwargs)


class TestOllamaRequestBody(OllamaCase):
    def test_num_ctx_is_always_present(self):
        self.chat()
        body = self.server.last_request(LLM_OLLAMA_CHAT_PATH)["body"]
        self.assertEqual(body["options"]["num_ctx"],
                         LLM_OLLAMA_DEFAULT_NUM_CTX)

    def test_max_tokens_becomes_num_predict(self):
        self.chat(params={"temperature": 0.7, "max_tokens": 321})
        body = self.server.last_request(LLM_OLLAMA_CHAT_PATH)["body"]
        self.assertEqual(body["options"]["num_predict"], 321)
        self.assertNotIn("max_tokens", body)

    def test_max_tokens_is_capped_for_ollama(self):
        self.chat(params={"temperature": 0.7, "max_tokens": 9000})
        body = self.server.last_request(LLM_OLLAMA_CHAT_PATH)["body"]
        self.assertEqual(body["options"]["num_predict"],
                         LLM_OLLAMA_MAX_TOKENS)

    def test_thinking_only_reply_gets_the_limit_error(self):
        self.server.route(LLM_OLLAMA_CHAT_PATH, {
            "message": {"role": "assistant", "content": "",
                        "thinking": "step 1..."},
            "done": True, "done_reason": "length"})
        with self.assertRaises(LLMError) as caught:
            self.chat()
        self.assertEqual(caught.exception.code, LLM_ERROR_EMPTY_ANSWER_LIMIT)

    def test_think_false_is_sent_only_when_requested(self):
        self.chat()
        body = self.server.last_request(LLM_OLLAMA_CHAT_PATH)["body"]
        self.assertNotIn("think", body)

        self.chat(think=False)
        body = self.server.last_request(LLM_OLLAMA_CHAT_PATH)["body"]
        self.assertIs(body["think"], False)

    def test_rejected_think_retries_without_it(self):
        self.server.route_sequence(LLM_OLLAMA_CHAT_PATH, [
            {"status": 400, "payload": {"error": "unknown field think"}},
            {"status": 200,
             "payload": {"message": {"content": "recovered"}}},
        ])
        self.assertEqual(self.chat(think=False), "recovered")
        body = self.server.last_request(LLM_OLLAMA_CHAT_PATH)["body"]
        self.assertNotIn("think", body)
        self.assertTrue(self.backend.last_think_unsupported)

    def test_rejected_option_is_dropped_and_retried(self):
        self.server.route_sequence(LLM_OLLAMA_CHAT_PATH, [
            {"status": 400, "payload": {"error": "unknown field top_k"}},
            {"status": 200,
             "payload": {"message": {"content": "without top_k"}}},
        ])
        answer = self.chat(params={"temperature": 0.7, "top_k": 20})
        self.assertEqual(answer, "without top_k")
        body = self.server.last_request(LLM_OLLAMA_CHAT_PATH)["body"]
        self.assertNotIn("top_k", body["options"])
        self.assertIn("top_k", self.backend.last_dropped_params)

    def test_chat_404_maps_to_model_not_found(self):
        self.server.route(LLM_OLLAMA_CHAT_PATH, {"error": "no model"},
                          status=404)
        with self.assertRaises(LLMError) as caught:
            self.chat()
        self.assertEqual(caught.exception.code, LLM_ERROR_MODEL_NOT_FOUND)


class TestOllamaModelsAndUnload(OllamaCase):
    def test_ps_lists_the_loaded_models(self):
        self.server.route(LLM_OLLAMA_PS_PATH, {
            "models": [{"name": "gemma3:4b", "size": 1},
                       {"name": "qwen3:4b", "size": 2}]})
        self.assertEqual(self.backend.loaded_models(),
                         ["gemma3:4b", "qwen3:4b"])

    def test_unload_uses_keep_alive_zero_on_generate(self):
        self.server.route(LLM_OLLAMA_PS_PATH,
                          {"models": [{"name": "gemma3:4b"}]})
        self.server.route(LLM_OLLAMA_GENERATE_PATH, {})
        self.assertTrue(self.backend.unload("gemma3:4b"))
        body = self.server.last_request(LLM_OLLAMA_GENERATE_PATH)["body"]
        self.assertEqual(body["model"], "gemma3:4b")
        self.assertEqual(body["keep_alive"], 0)

    def test_unload_is_a_noop_when_ps_says_not_loaded(self):
        self.server.route(LLM_OLLAMA_PS_PATH, {"models": []})
        self.assertTrue(self.backend.unload("gemma3:4b"))
        self.assertEqual(
            self.server.requests_for(LLM_OLLAMA_GENERATE_PATH), [])
        self.assertFalse(self.backend.last_unload_unsupported)

    def test_unload_falls_back_to_an_empty_chat(self):
        self.server.route(LLM_OLLAMA_PS_PATH,
                          {"models": [{"name": "gemma3:4b"}]})
        self.server.route(LLM_OLLAMA_GENERATE_PATH, {"error": "no route"},
                          status=404)
        self.server.route(LLM_OLLAMA_CHAT_PATH, {})
        self.assertTrue(self.backend.unload("gemma3:4b"))
        body = self.server.last_request(LLM_OLLAMA_CHAT_PATH)["body"]
        self.assertEqual(body["messages"], [])
        self.assertEqual(body["keep_alive"], 0)

    def test_unload_unsupported_when_both_routes_fail(self):
        self.server.route(LLM_OLLAMA_PS_PATH,
                          {"models": [{"name": "gemma3:4b"}]})
        self.server.route(LLM_OLLAMA_GENERATE_PATH, {"error": "no"},
                          status=404)
        self.server.route(LLM_OLLAMA_CHAT_PATH, {"error": "no"},
                          status=404)
        self.assertFalse(self.backend.unload("gemma3:4b"))
        self.assertTrue(self.backend.last_unload_unsupported)


class TestOpenAICompatContract(LLMBackendContractMixin, unittest.TestCase):
    expected_model = "local-model"

    def make_backend(self, port, token=""):
        return OpenAICompatBackend(host="127.0.0.1", port=port,
                                   token=token, timeout=5.0)

    def models_route(self):
        return LLM_OPENAI_MODELS_PATH

    def chat_route(self):
        return LLM_CHAT_PATH

    def unload_route(self):
        return LLM_OPENAI_MODELS_PATH

    def models_payload(self, models):
        return {"object": "list",
                "data": [{"id": m} if isinstance(m, str) else m
                         for m in models]}

    def chat_payload(self, text):
        return {"choices": [{"message": {"role": "assistant",
                                         "content": text}}]}


class OpenAICompatCase(unittest.TestCase):
    def setUp(self):
        self.server = FakeLLMServer()
        self.addCleanup(self.server.close)
        self.backend = OpenAICompatBackend(
            host="127.0.0.1", port=self.server.port, timeout=5.0)
        self.server.route(LLM_OPENAI_MODELS_PATH,
                          {"data": [{"id": "local-model"}]})
        self.server.route(LLM_CHAT_PATH,
                          {"choices": [{"message": {"content": "ok"}}]})

    def chat(self, **kwargs):
        params = kwargs.pop("params", {"temperature": 0.7,
                                       "max_tokens": 123})
        return self.backend.chat("SYS", "USR", "local-model",
                                 params=params, **kwargs)


class TestOpenAICompatBody(OpenAICompatCase):
    def test_capabilities_have_no_unload_and_no_ttl(self):
        caps = self.backend.capabilities
        self.assertTrue(caps.can_list)
        self.assertFalse(caps.can_unload)
        self.assertFalse(caps.supports_ttl)
        self.assertFalse(caps.supports_think_switch)
        self.assertIn("cannot unload", caps.note)

    def test_body_has_sampling_and_no_ttl_or_num_ctx(self):
        self.chat(ttl=321)
        body = self.server.last_request(LLM_CHAT_PATH)["body"]
        self.assertEqual(body["temperature"], 0.7)
        self.assertEqual(body["max_tokens"], 123)
        self.assertNotIn("ttl", body)
        self.assertNotIn("num_ctx", body)

    def test_rejected_sampling_field_is_dropped(self):
        self.server.route_sequence(LLM_CHAT_PATH, [
            {"status": 400,
             "payload": {"error": "unknown parameter temperature"}},
            {"status": 200,
             "payload": {"choices": [{"message": {"content": "clean"}}]}},
        ])
        self.assertEqual(self.chat(), "clean")
        body = self.server.last_request(LLM_CHAT_PATH)["body"]
        self.assertNotIn("temperature", body)
        self.assertIn("temperature", self.backend.last_dropped_params)

    def test_length_finish_gets_the_limit_error(self):
        self.server.route(LLM_CHAT_PATH, {
            "choices": [{"message": {"content": ""},
                         "finish_reason": "length"}]})
        with self.assertRaises(LLMError) as caught:
            self.chat()
        self.assertEqual(caught.exception.code, LLM_ERROR_EMPTY_ANSWER_LIMIT)

    def test_unload_reports_unsupported(self):
        self.assertFalse(self.backend.unload("local-model"))
        self.assertTrue(self.backend.last_unload_unsupported)

    def test_missing_port_is_a_connection_error(self):
        backend = OpenAICompatBackend(host="127.0.0.1", port=None)
        with self.assertRaises(LLMError) as caught:
            backend.list_models()
        self.assertEqual(caught.exception.code, LLM_ERROR_CONNECTION)
        self.assertIn("port", caught.exception.message.lower())


class TestFactory(unittest.TestCase):
    def test_ollama_is_registered_with_its_default_port(self):
        backend = get_backend({"backend": LLM_BACKEND_OLLAMA})
        self.assertIsInstance(backend, OllamaBackend)
        self.assertEqual(backend.port,
                         LLM_BACKEND_DEFAULT_PORTS[LLM_BACKEND_OLLAMA])

    def test_generic_backend_is_registered_without_a_default_port(self):
        backend = get_backend({"backend": LLM_BACKEND_OPENAI_COMPAT})
        self.assertIsInstance(backend, OpenAICompatBackend)
        self.assertIsNone(backend.port)

    def test_generic_backend_keeps_an_explicit_port(self):
        backend = get_backend({"backend": LLM_BACKEND_OPENAI_COMPAT,
                               "port": "8080"})
        self.assertEqual(backend.port, 8080)

    def test_unknown_backend_still_falls_back_to_lmstudio(self):
        from backend.llm_client import LMStudioBackend
        self.assertIsInstance(get_backend({"backend": "bogus"}),
                              LMStudioBackend)


if __name__ == "__main__":
    unittest.main()
