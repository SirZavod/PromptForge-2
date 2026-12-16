"""Session 81 tests: `workers/llm_worker.py` (D38/D45/D56).

The worker is exercised against the shared `FakeLLMServer` and the real
`LMStudioBackend`, so the request body, error mapping and cancel path
are the same ones the Builder uses. One test uses a stub backend that
raises a non-LLM exception to prove the UI never sees a traceback.

Run headless with:
    QT_QPA_PLATFORM=offscreen python -m pytest tests/test_llm_worker_session81.py -q
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import unittest

from PyQt6.QtCore import QEventLoop, QTimer
from PyQt6.QtWidgets import QApplication

from backend.constants import (
    LLM_CHAT_PATH,
    LLM_ERROR_AUTH,
    LLM_ERROR_BAD_RESPONSE,
    LLM_ERROR_CONNECTION,
    LLM_ERROR_EMPTY_ANSWER,
    LLM_ERROR_EMPTY_ANSWER_LIMIT,
    LLM_ERROR_HINTS,
    LLM_ERROR_HTTP,
    LLM_ERROR_TEXT,
    LLM_ERROR_TIMEOUT,
    LLM_STATUS_GENERATING,
    LLM_STATUS_LOADING,
)
from backend.llm_client import LMStudioBackend
from tests.llm_contract import FakeLLMServer
from workers.llm_worker import LLMWorker


def run_worker(worker, timeout_ms=5000):
    """Starts the worker and waits for exactly one terminal signal."""
    loop = QEventLoop()
    outcome = {}

    def finish(kind, *values):
        if outcome:
            return
        outcome["kind"] = kind
        if kind == "finished":
            outcome["text"] = values[0]
        elif kind == "failed":
            outcome["code"], outcome["message"] = values
        loop.quit()

    statuses = []
    worker.status.connect(statuses.append)
    worker.finished.connect(lambda text: finish("finished", text))
    worker.failed.connect(lambda code, message: finish("failed", code, message))
    worker.cancelled.connect(lambda: finish("cancelled"))

    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(timeout_ms)

    worker.start()
    loop.exec()
    worker.wait(3000)
    timer.stop()
    outcome["statuses"] = statuses
    return outcome


def chat_payload(text):
    return {"choices": [{"message": {"role": "assistant", "content": text}}]}


class WorkerCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def setUp(self):
        self.server = FakeLLMServer()
        self.addCleanup(self.server.close)
        self.server.route(LLM_CHAT_PATH, chat_payload("a clean answer"))
        self.backend = LMStudioBackend(
            host="127.0.0.1", port=self.server.port, token="",
            timeout=5.0, ttl=600)

    def make_worker(self, **overrides):
        kwargs = {
            "backend": self.backend,
            "system_prompt": "SYS",
            "user_text": "USR",
            "model": "test-model",
            "params": {"temperature": 0.7, "max_tokens": 123},
            "ttl": 321,
            "timeout": 5.0,
            "cleaning": None,
        }
        kwargs.update(overrides)
        return LLMWorker(**kwargs)


class TestSuccess(WorkerCase):
    def test_answer_is_cleaned_and_statuses_are_emitted_in_order(self):
        self.server.route(LLM_CHAT_PATH, chat_payload(
            "  <think>plan</think>\n```\nblurry, photo\n```  "))
        result = run_worker(self.make_worker())
        self.assertEqual(result["kind"], "finished")
        self.assertEqual(result["text"], "blurry, photo")
        self.assertEqual(result["statuses"],
                         [LLM_STATUS_LOADING, LLM_STATUS_GENERATING])

    def test_request_carries_system_user_model_sampling_and_ttl(self):
        run_worker(self.make_worker())
        body = self.server.last_request(LLM_CHAT_PATH)["body"]
        self.assertEqual(body["model"], "test-model")
        self.assertEqual([m["role"] for m in body["messages"]],
                         ["system", "user"])
        self.assertEqual(body["messages"][0]["content"], "SYS")
        self.assertEqual(body["messages"][1]["content"], "USR")
        self.assertEqual(body["temperature"], 0.7)
        self.assertEqual(body["max_tokens"], 123)
        self.assertEqual(body["ttl"], 321)

    def test_markers_are_left_in_the_answer_for_the_builder(self):
        self.server.route(LLM_CHAT_PATH, chat_payload(
            "[STYLE]a scene[/STYLE]"))
        result = run_worker(self.make_worker())
        self.assertEqual(result["text"], "[STYLE]a scene[/STYLE]")

    def test_mode_cleaning_options_are_applied(self):
        self.server.route(LLM_CHAT_PATH, chat_payload("red_hair, blue_eyes"))
        result = run_worker(self.make_worker(
            cleaning={"clean_underscores": True}))
        self.assertEqual(result["text"], "red hair, blue eyes")

    def test_fences_can_be_kept_when_the_mode_says_so(self):
        self.server.route(LLM_CHAT_PATH, chat_payload("```\nkept\n```"))
        result = run_worker(self.make_worker(
            cleaning={"strip_fences": False}))
        self.assertIn("```", result["text"])


class TestErrors(WorkerCase):
    def test_auth_failure_maps_to_auth(self):
        self.server.route(LLM_CHAT_PATH, {"error": "no"}, status=401)
        result = run_worker(self.make_worker())
        self.assertEqual(result["kind"], "failed")
        self.assertEqual(result["code"], LLM_ERROR_AUTH)
        self.assertTrue(result["message"])

    def test_server_error_maps_to_http_error(self):
        self.server.route(LLM_CHAT_PATH, {"error": "boom"}, status=500)
        result = run_worker(self.make_worker())
        self.assertEqual(result["code"], LLM_ERROR_HTTP)

    def test_connection_refused_maps_to_connection(self):
        backend = LMStudioBackend(
            host="127.0.0.1", port=FakeLLMServer.free_port(), token="",
            timeout=5.0, ttl=600)
        result = run_worker(self.make_worker(backend=backend))
        self.assertEqual(result["code"], LLM_ERROR_CONNECTION)

    def test_timeout_maps_to_timeout(self):
        self.server.route(LLM_CHAT_PATH, chat_payload("late"), delay=0.8)
        result = run_worker(self.make_worker(timeout=0.1))
        self.assertEqual(result["code"], LLM_ERROR_TIMEOUT)

    def test_non_json_body_maps_to_bad_response(self):
        self.server.route(LLM_CHAT_PATH, raw=b"<html>nope</html>",
                          content_type="text/html")
        result = run_worker(self.make_worker())
        self.assertEqual(result["code"], LLM_ERROR_BAD_RESPONSE)

    def test_empty_backend_answer_maps_to_empty_answer(self):
        self.server.route(LLM_CHAT_PATH, chat_payload("   "))
        result = run_worker(self.make_worker())
        self.assertEqual(result["code"], LLM_ERROR_EMPTY_ANSWER)

    def test_answer_that_is_only_a_think_block_gets_the_limit_hint(self):
        self.server.route(LLM_CHAT_PATH, chat_payload("<think>only</think>"))
        result = run_worker(self.make_worker())
        self.assertEqual(result["code"], LLM_ERROR_EMPTY_ANSWER_LIMIT)
        self.assertEqual(result["message"],
                         LLM_ERROR_TEXT[LLM_ERROR_EMPTY_ANSWER_LIMIT])
        self.assertIn("Max tokens",
                      LLM_ERROR_HINTS[LLM_ERROR_EMPTY_ANSWER_LIMIT])

    def test_unexpected_backend_exception_becomes_bad_response(self):
        class ExplodingBackend:
            def chat(self, *args, **kwargs):
                raise RuntimeError("boom")

        result = run_worker(self.make_worker(backend=ExplodingBackend()))
        self.assertEqual(result["kind"], "failed")
        self.assertEqual(result["code"], LLM_ERROR_BAD_RESPONSE)
        self.assertIn("boom", result["message"])


class TestCancel(WorkerCase):
    def test_cancel_in_flight_emits_cancelled_and_stops_quickly(self):
        self.server.route(LLM_CHAT_PATH, chat_payload("slow"), delay=3.0)
        worker = self.make_worker()

        # Start in the main thread's event loop, cancel from a timer.
        loop = QEventLoop()
        outcome = {}

        def finish(kind, *values):
            if outcome:
                return
            outcome["kind"] = kind
            if kind == "failed":
                outcome["code"] = values[0]
            loop.quit()

        worker.finished.connect(lambda _t: finish("finished"))
        worker.failed.connect(lambda c, _m: finish("failed", c))
        worker.cancelled.connect(lambda: finish("cancelled"))
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(worker.cancel)
        timer.start(200)
        worker.start()
        loop.exec()
        worker.wait(3000)
        self.assertEqual(outcome.get("kind"), "cancelled")

    def test_cancel_before_start_makes_no_request(self):
        worker = self.make_worker()
        worker.cancel()
        result = run_worker(worker)
        self.assertEqual(result["kind"], "cancelled")
        self.assertEqual(result["statuses"], [])
        self.assertEqual(self.server.requests_for(LLM_CHAT_PATH), [])


if __name__ == "__main__":
    unittest.main()
