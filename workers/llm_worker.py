"""QThread workers for the LLM feature (Session 81, D38; Session 82, D36).

`LLMWorker` is the only place a chat request is made. It talks to the
`LLMBackend` interface from `backend.llm_client` and to the pure string
helpers in `backend.llm_text`; it has no Qt widgets and never touches
the Builder's state machine. The Builder starts one worker, keeps the
reference and reacts to the four signals below.

`LLMUnloadWorker` (bottom of this file) is the only place a model is
unloaded. It exists so the D36 "unload before Generate in ComfyUI" step
is awaited without freezing the window; generation continues whatever
the unload reports.

Signals (D38):
  status(code)          - `LLM_STATUS_LOADING` then `LLM_STATUS_GENERATING`
  finished(text)        - the cleaned answer, markers still in it
  failed(code, message) - a D56 code and a message the UI can show
  cancelled()           - the user cancelled, or the backend saw the
                          cancel event while the request was in flight

`finished` intentionally shadows `QThread.finished`: the plan's D38
contract names the result signal that way. PyQt resolves the attribute
to this class's signal, so the inherited thread-completion signal is
**not** reachable through it — the Builder therefore attaches its
cleanup to all three terminal signals and retries until
`isFinished()` is true (see `BuilderTab._on_llm_thread_done`).

The answer is cleaned here (`clean_answer`, D45) but **not** stripped of
markers: D51's `verify_locked` needs the text between a `verify` pair
before the markers are removed, and the Builder owns the mode snapshot
that knows those markers. An answer that cleans down to nothing is
reported as `empty_answer`, not as an empty result.
"""
import threading

from PyQt6.QtCore import QThread, pyqtSignal

from backend.constants import (
    LLM_ERROR_BAD_RESPONSE,
    LLM_ERROR_CANCELLED,
    LLM_ERROR_EMPTY_ANSWER,
    LLM_ERROR_EMPTY_ANSWER_LIMIT,
    LLM_ERROR_TEXT,
    LLM_STATUS_GENERATING,
    LLM_STATUS_LOADING,
)
from backend.llm_client import LLMError
from backend.llm_text import clean_answer, strip_think_blocks


def _error_message(exc):
    """The short message shown by the Builder, with server detail."""
    message = (exc.message or LLM_ERROR_TEXT.get(exc.code, "")
               if isinstance(exc, LLMError) else str(exc))
    detail = (getattr(exc, "detail", "") or "").strip()
    if detail and detail not in message:
        message = f"{message} ({detail})"
    return message or LLM_ERROR_TEXT.get(LLM_ERROR_BAD_RESPONSE, "")


class LLMWorker(QThread):
    """One blocking `backend.chat()` call, off the main thread."""

    status = pyqtSignal(str)
    finished = pyqtSignal(str)
    failed = pyqtSignal(str, str)
    cancelled = pyqtSignal()

    def __init__(self, backend, system_prompt, user_text, model,
                 params=None, ttl=None, timeout=None, cleaning=None,
                 request_id=None, parent=None, think=None):
        super().__init__(parent)
        self.backend = backend
        self.system_prompt = system_prompt or ""
        self.user_text = user_text or ""
        self.model = model or ""
        self.params = dict(params) if isinstance(params, dict) else {}
        self.ttl = ttl
        self.timeout = timeout
        self.think = think
        self.cleaning = dict(cleaning) if isinstance(cleaning, dict) else None
        # D43: the Builder freezes the mode at click time and can use
        # this id to ignore a stale worker's late signals.
        self.request_id = request_id
        self._cancel_event = threading.Event()
        self._cancel_requested = False

    # -------------------------------------------------------- control --
    def cancel(self):
        """Asks the backend to abort; safe from the main thread.

        The client polls the event while it waits for the response and
        closes the connection, so a cancel does not have to wait for the
        server's timeout (D38).
        """
        self._cancel_requested = True
        self._cancel_event.set()

    @property
    def cancel_requested(self):
        return self._cancel_requested

    # ------------------------------------------------------------ run --
    def run(self):
        if self._cancel_requested:
            self.cancelled.emit()
            return

        try:
            self.status.emit(LLM_STATUS_LOADING)
            if self._cancel_requested:
                self.cancelled.emit()
                return
            self.status.emit(LLM_STATUS_GENERATING)
            extra = {}
            if self.think is not None:
                # Older fake/third-party backends may not accept the
                # keyword; only send it when the user chose a value.
                extra["think"] = self.think
            answer = self.backend.chat(
                self.system_prompt,
                self.user_text,
                self.model,
                params=self.params,
                ttl=self.ttl,
                timeout=self.timeout,
                cancel_event=self._cancel_event,
                **extra,
            )
        except LLMError as exc:
            if exc.code == LLM_ERROR_CANCELLED or self._cancel_requested:
                self.cancelled.emit()
            else:
                self.failed.emit(exc.code, _error_message(exc))
            return
        except Exception as exc:  # noqa: BLE001 - never a traceback in the UI
            if self._cancel_requested:
                self.cancelled.emit()
            else:
                self.failed.emit(LLM_ERROR_BAD_RESPONSE, _error_message(exc))
            return

        if self._cancel_requested:
            self.cancelled.emit()
            return

        cleaned = clean_answer(answer, self.cleaning)
        if not cleaned.strip():
            # A reply that was nothing but a <think> block means the
            # model spent its whole budget thinking; show the token hint.
            code = (LLM_ERROR_EMPTY_ANSWER_LIMIT
                    if answer.strip() and not strip_think_blocks(answer).strip()
                    else LLM_ERROR_EMPTY_ANSWER)
            self.failed.emit(code, LLM_ERROR_TEXT[code])
            return

        # Markers are stripped by the Builder after `verify_locked`, so
        # the answer still carries them here (D51).
        self.finished.emit(cleaned)


class LLMUnloadWorker(QThread):
    """One `backend.unload()` call, off the main thread (S82, D36).

    D36 wants the unload awaited before a ComfyUI job is queued, but a
    slow or wedged server must never freeze the window: the HTTP call
    runs here with `LLM_UNLOAD_TIMEOUT` and the Builder starts the
    generation when this thread reports back (success, "this server
    cannot unload" or failure — generation continues in every case).

    The result signal is called `unloaded`, not `finished`, so the
    inherited `QThread.finished` stays reachable for cleanup (the same
    trap `LLMWorker.finished` documents).
    """

    unloaded = pyqtSignal(bool)
    failed = pyqtSignal(str, str)

    def __init__(self, backend, model, timeout=None, parent=None):
        super().__init__(parent)
        self.backend = backend
        self.model = model or ""
        self.timeout = timeout

    def run(self):
        try:
            ok = self.backend.unload(self.model, timeout=self.timeout)
        except LLMError as exc:
            self.failed.emit(exc.code, _error_message(exc))
            return
        except Exception as exc:  # noqa: BLE001 - never a traceback in the UI
            self.failed.emit(LLM_ERROR_BAD_RESPONSE, _error_message(exc))
            return
        self.unloaded.emit(bool(ok))
