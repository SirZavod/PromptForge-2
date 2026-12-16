"""Shared LLM backend contract suite and fake HTTP server (Session 76).

Nothing here may assume LM Studio route names or body shapes: a
backend test module supplies the paths, a reply builder and two small
assertion hooks. Session 84's Ollama and OpenAI-compatible backends
mix in `LLMBackendContractMixin` unchanged, so every backend is held to
the same D59 promises (interface, error codes, statelessness, cancel).

This module is not a test module itself (`test_*.py` naming is what
pytest collects); importing it only defines helpers.
"""
import http.server
import json
import socket
import threading
import time
from urllib.parse import urlparse

from backend.constants import (
    LLM_ERROR_AUTH,
    LLM_ERROR_BAD_RESPONSE,
    LLM_ERROR_CANCELLED,
    LLM_ERROR_CONNECTION,
    LLM_ERROR_EMPTY_ANSWER,
    LLM_ERROR_HTTP,
    LLM_ERROR_TIMEOUT,
)
from backend.llm_client import LLMError


def _route_config(payload=None, *, status=200, delay=0.0, raw=None,
                  content_type="application/json"):
    return {
        "payload": payload,
        "status": status,
        "delay": delay,
        "raw": raw,
        "content_type": content_type,
    }


class FakeLLMServer:
    """Local HTTP server with recorded requests and scriptable routes.

    `route()` replaces a path; `route_sequence()` answers with the next
    config each call, keeping the last one forever, which is what the
    "server rejects a sampling field" retry needs.
    """

    def __init__(self):
        self.routes = {}
        self.requests = []
        self._lock = threading.Lock()
        handler = self._make_handler()
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_port
        self._thread = threading.Thread(
            target=lambda: self.httpd.serve_forever(poll_interval=0.02),
            name="fake-llm-server", daemon=True)
        self._thread.start()
        self._closed = False

    # -------------------------------------------------------- control --
    def route(self, path, payload=None, **kwargs):
        self.routes[path] = [_route_config(payload, **kwargs)]

    def route_sequence(self, path, configs):
        self.routes[path] = [_route_config(**cfg) for cfg in configs]

    def requests_for(self, path):
        with self._lock:
            return [r for r in self.requests if r["path"] == path]

    def last_request(self, path):
        found = self.requests_for(path)
        return found[-1] if found else None

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            self.httpd.shutdown()
        finally:
            self.httpd.server_close()

    @staticmethod
    def free_port():
        """A port nothing is listening on (for connection-refused)."""
        sock = socket.socket()
        try:
            sock.bind(("127.0.0.1", 0))
            return sock.getsockname()[1]
        finally:
            sock.close()

    # -------------------------------------------------------- handling --
    def _resolve(self, path):
        entries = self.routes.get(path)
        if not entries:
            return None
        with self._lock:
            if len(entries) > 1:
                return entries.pop(0)
            return entries[0]

    def _handle(self, handler):
        parsed = urlparse(handler.path)
        length = int(handler.headers.get("Content-Length") or 0)
        raw_body = handler.rfile.read(length) if length else b""
        try:
            body = json.loads(raw_body.decode("utf-8")) if raw_body else None
        except (ValueError, UnicodeDecodeError):
            body = raw_body
        with self._lock:
            self.requests.append({
                "method": handler.command,
                "path": parsed.path,
                "headers": {k.lower(): v for k, v in handler.headers.items()},
                "body": body,
            })
        config = self._resolve(parsed.path)
        if config is None:
            self._respond(handler, 404, b'{"error": "not found"}',
                          "application/json")
            return
        if config["delay"]:
            time.sleep(config["delay"])
        raw = config["raw"]
        if raw is None:
            raw = json.dumps(config["payload"]).encode("utf-8")
        self._respond(handler, config["status"], raw, config["content_type"])

    @staticmethod
    def _respond(handler, status, raw, content_type):
        try:
            handler.send_response(status)
            handler.send_header("Content-Type", content_type)
            handler.send_header("Content-Length", str(len(raw)))
            handler.end_headers()
            handler.wfile.write(raw)
        except OSError:
            # The client cancelled and closed its end, which is fine.
            pass

    def _make_handler(self):
        owner = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                owner._handle(self)

            def do_POST(self):
                owner._handle(self)

            def log_message(self, *args):
                pass

        return Handler


class LLMBackendContractMixin:
    """The D59 contract every backend implementation must satisfy.

    Deliberately not a TestCase itself: it is mixed into a TestCase in
    each backend's test module, so this file defines no tests to collect.

    Hooks a backend module provides:
      * make_backend(port, token="") -> LLMBackend
      * models_route(), chat_route(), unload_route()
      * models_payload(models), chat_payload(text)
      * assert_ttl(body, value) and assert_sampling(body)
    """

    expected_model = "test-model"
    supports_token = True

    # ------------------------------------------------------------ hooks --
    def make_backend(self, port, token=""):
        raise NotImplementedError

    def models_route(self):
        raise NotImplementedError

    def chat_route(self):
        raise NotImplementedError

    def unload_route(self):
        raise NotImplementedError

    def models_payload(self, models):
        raise NotImplementedError

    def chat_payload(self, text):
        raise NotImplementedError

    def assert_ttl(self, body, value):
        self.assertEqual(body.get("ttl"), value)

    def assert_sampling(self, body):
        self.assertEqual(body.get("temperature"), 0.7)
        self.assertEqual(body.get("max_tokens"), 123)

    # ------------------------------------------------------------ setup --
    def setUp(self):
        self.server = FakeLLMServer()
        self.addCleanup(self.server.close)
        self.server.route(self.models_route(),
                          self.models_payload([self.expected_model]))
        self.server.route(self.chat_route(),
                          self.chat_payload("clean answer"))
        self.backend = self.make_backend(self.server.port)

    def chat(self, text="USR", **kwargs):
        params = {"temperature": 0.7, "max_tokens": 123}
        return self.backend.chat("SYS", text, self.expected_model,
                                 params=params, **kwargs)

    # ------------------------------------------------------ capabilities --
    def test_capabilities_object_has_the_contract_fields(self):
        caps = self.backend.capabilities
        for name in ("can_list", "can_unload", "supports_ttl",
                     "supports_think_switch", "sampling_fields"):
            self.assertTrue(hasattr(caps, name), name)

    # ------------------------------------------------------------- list --
    def test_list_models_returns_string_ids(self):
        models = self.backend.list_models()
        self.assertEqual(models, [self.expected_model])
        self.assertTrue(all(isinstance(m, str) for m in models))

    def test_list_models_drops_malformed_items(self):
        self.server.route(self.models_route(),
                          self.models_payload([self.expected_model, "", None, 5]))
        self.assertEqual(self.backend.list_models(), [self.expected_model])

    def test_list_models_is_tolerant_of_an_empty_payload(self):
        self.server.route(self.models_route(), {})
        self.assertEqual(self.backend.list_models(), [])

    # ------------------------------------------------------------- chat --
    def test_chat_returns_the_answer(self):
        self.assertEqual(self.chat(), "clean answer")

    def test_chat_is_stateless_with_exactly_two_messages(self):
        self.chat("hello")
        body = self.server.last_request(self.chat_route())["body"]
        self.assertEqual(body["model"], self.expected_model)
        self.assertEqual([m["role"] for m in body["messages"]],
                         ["system", "user"])
        self.assertEqual(body["messages"][0]["content"], "SYS")
        self.assertEqual(body["messages"][1]["content"], "hello")
        self.assertEqual(len(body["messages"]), 2)

    def test_chat_sends_sampling_and_max_tokens(self):
        self.chat()
        body = self.server.last_request(self.chat_route())["body"]
        self.assert_sampling(body)

    def test_chat_sends_ttl_when_the_backend_supports_it(self):
        if not self.backend.capabilities.supports_ttl:
            self.skipTest("this backend has no TTL")
        self.chat(ttl=321)
        body = self.server.last_request(self.chat_route())["body"]
        self.assert_ttl(body, 321)

    def test_chat_empty_answer_raises_empty_answer_code(self):
        self.server.route(self.chat_route(), self.chat_payload("   "))
        with self.assertRaises(LLMError) as caught:
            self.chat()
        self.assertEqual(caught.exception.code, LLM_ERROR_EMPTY_ANSWER)

    def test_chat_auth_failure_maps_to_auth(self):
        self.server.route(self.chat_route(), {"error": "no"}, status=401)
        with self.assertRaises(LLMError) as caught:
            self.chat()
        self.assertEqual(caught.exception.code, LLM_ERROR_AUTH)

    def test_chat_server_error_maps_to_http_error(self):
        self.server.route(self.chat_route(), {"error": "boom"}, status=500)
        with self.assertRaises(LLMError) as caught:
            self.chat()
        self.assertEqual(caught.exception.code, LLM_ERROR_HTTP)
        self.assertEqual(caught.exception.status, 500)

    def test_chat_non_json_body_maps_to_bad_response(self):
        self.server.route(self.chat_route(), raw=b"<html>nope</html>",
                          content_type="text/html")
        with self.assertRaises(LLMError) as caught:
            self.chat()
        self.assertEqual(caught.exception.code, LLM_ERROR_BAD_RESPONSE)

    def test_connection_refused_maps_to_connection(self):
        self.server.route(self.chat_route(), self.chat_payload("x"))
        backend = self.make_backend(FakeLLMServer.free_port())
        with self.assertRaises(LLMError) as caught:
            backend.chat("SYS", "USR", self.expected_model)
        self.assertEqual(caught.exception.code, LLM_ERROR_CONNECTION)

    def test_timeout_maps_to_timeout(self):
        self.server.route(self.chat_route(), self.chat_payload("late"),
                          delay=0.8)
        with self.assertRaises(LLMError) as caught:
            self.chat(timeout=0.1)
        self.assertEqual(caught.exception.code, LLM_ERROR_TIMEOUT)

    def test_cancel_aborts_a_request_in_flight(self):
        self.server.route(self.chat_route(), self.chat_payload("slow"),
                          delay=3.0)
        cancel = threading.Event()
        seen = {}

        def run():
            try:
                self.chat(cancel_event=cancel)
            except LLMError as exc:
                seen["error"] = exc

        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        time.sleep(0.2)
        cancel.set()
        worker.join(2.0)
        self.assertFalse(worker.is_alive(), "chat did not abort on cancel")
        self.assertEqual(seen["error"].code, LLM_ERROR_CANCELLED)

    # ----------------------------------------------------------- unload --
    def test_unload_matches_the_reported_capability(self):
        if self.backend.capabilities.can_unload:
            self.server.route(self.unload_route(), {})
            self.assertTrue(self.backend.unload(self.expected_model))
            # A backend that resolves a loaded instance makes exactly
            # one call; one that learns from the list that the model is
            # not resident makes none. Either way it is no longer held.
            self.assertLessEqual(
                len(self.server.requests_for(self.unload_route())), 1)
        else:
            self.assertFalse(self.backend.unload(self.expected_model))
            self.assertEqual(self.server.requests_for(self.unload_route()), [])

    # ----------------------------------------------------- test_connection --
    def test_test_connection_reports_the_models(self):
        status = self.backend.test_connection()
        self.assertIn(self.expected_model, status["models"])

    # ------------------------------------------------------------- token --
    def test_token_header_is_present_only_when_a_token_is_set(self):
        if not self.supports_token:
            self.skipTest("this backend has no token")
        with_token = self.make_backend(self.server.port, token="secret")
        with_token.chat("SYS", "USR", self.expected_model)
        headers = self.server.last_request(self.chat_route())["headers"]
        self.assertEqual(headers.get("authorization"), "Bearer secret")

        self.chat()
        headers = self.server.last_request(self.chat_route())["headers"]
        self.assertNotIn("authorization", headers)
