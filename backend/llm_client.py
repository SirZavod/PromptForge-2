"""LLM Enhance transport layer (Session 76, D59).

`LLMBackend` is the interface every server implementation fills in.
Worker, lifecycle and UI code see this interface and the
`LLMCapabilities` object only and never branch on a backend name (D59).
Session 76 ships `LMStudioBackend`; S84 adds Ollama and the generic
OpenAI-compatible backend through the same factory and contract suite.

Plain standard library on purpose (D34): `http.client` + `json`, no new
dependency. Every method here is blocking and belongs in a worker
thread (S81); there are no Qt imports.

Requests are stateless (D35): exactly a `system` message and a `user`
message, no history, nothing stored by the app. Failures are raised as
`LLMError` with a D56 code, a message and a hint for the UI.
"""
import http.client
import json
import socket
import threading
import time
from dataclasses import dataclass

from backend.constants import (
    LLM_BACKEND_DEFAULT_PORTS,
    LLM_BACKEND_LMSTUDIO,
    LLM_BACKEND_OLLAMA,
    LLM_BACKEND_OPENAI_COMPAT,
    LLM_CHAT_PATH,
    LLM_DEFAULT_BACKEND,
    LLM_DEFAULT_HOST,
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
    LLM_ERROR_MODEL_NOT_FOUND,
    LLM_ERROR_TEXT,
    LLM_ERROR_TIMEOUT,
    LLM_LMSTUDIO_MODELS_PATH,
    LLM_LMSTUDIO_UNLOAD_PATH,
    LLM_OLLAMA_CHAT_PATH,
    LLM_OLLAMA_DEFAULT_NUM_CTX,
    LLM_OLLAMA_GENERATE_PATH,
    LLM_OLLAMA_MAX_TOKENS,
    LLM_OLLAMA_PS_PATH,
    LLM_OLLAMA_TAGS_PATH,
    LLM_OPENAI_MODELS_PATH,
    LLM_SAMPLING_FIELDS,
    LLM_SETTING_BACKEND,
    LLM_SETTING_HOST,
    LLM_SETTING_PORT,
    LLM_SETTING_TIMEOUT,
    LLM_SETTING_TTL,
    LLM_SETTING_TOKEN,
)


class LLMError(Exception):
    """A failure the UI can show as-is (D56): code, message and hint.

    `status` is the HTTP status when there was one; `detail` keeps the
    server's own text (used to drop a rejected sampling parameter).
    """

    def __init__(self, code, message=None, *, hint=None, status=None, detail=""):
        self.code = code
        self.message = message or LLM_ERROR_TEXT.get(code, "")
        self.hint = LLM_ERROR_HINTS.get(code, "") if hint is None else hint
        self.status = status
        self.detail = detail or ""
        super().__init__(self.message)


@dataclass(frozen=True)
class LLMCapabilities:
    """What a backend can do (D59). Read by the worker, the lifecycle
    and the tab; nothing may check the backend's name instead."""

    can_list: bool = False
    can_unload: bool = False
    supports_ttl: bool = False
    supports_think_switch: bool = False
    sampling_fields: tuple = ()
    # A short, backend-owned note for the tab (D63). Keeping it here
    # instead of branching on the backend name preserves D59.
    note: str = ""


class LLMBackend:
    """Interface of one server implementation (D59)."""

    name = ""

    @property
    def capabilities(self):
        raise NotImplementedError

    def list_models(self):
        raise NotImplementedError

    def chat(self, system, user, model, params=None, ttl=None, token=None,
             timeout=None, cancel_event=None, think=None):
        raise NotImplementedError

    def unload(self, model_or_instance):
        raise NotImplementedError

    def test_connection(self):
        raise NotImplementedError


# ------------------------------------------------------------------
# HTTP transport (stdlib only, D34)
# ------------------------------------------------------------------
def _error_detail(raw):
    """Decodes an HTTP error body for the user, keeping it short."""
    text = raw.decode("utf-8", errors="replace").strip()
    if len(text) > 400:
        text = text[:397] + "..."
    return text


def _perform_http(conn, host, port, path, method, payload, headers, timeout,
                  allow_empty):
    """Runs one request on `conn` and maps every failure to `LLMError`."""
    try:
        body = None
        if payload is not None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        hdrs = {"Accept": "application/json", "Connection": "close"}
        hdrs.update(headers or {})
        if body is not None:
            hdrs["Content-Type"] = "application/json"
        conn.request(method, path, body=body, headers=hdrs)
        response = conn.getresponse()
        status = response.status
        raw = response.read()
    except TimeoutError:
        raise LLMError(
            LLM_ERROR_TIMEOUT,
            message=f"The LLM server did not answer within {timeout} s.")
    except (OSError, http.client.HTTPException) as exc:
        raise LLMError(
            LLM_ERROR_CONNECTION,
            message=f"Could not reach the LLM server at {host}:{port}: {exc}")
    finally:
        try:
            conn.close()
        except OSError:
            pass

    detail = _error_detail(raw)
    if status in (401, 403):
        raise LLMError(LLM_ERROR_AUTH, status=status, detail=detail)
    if not 200 <= status < 300:
        code = (LLM_ERROR_MODEL_NOT_FOUND
                if status == 404 and path == LLM_CHAT_PATH
                else LLM_ERROR_HTTP)
        raise LLMError(code, status=status, detail=detail,
                       message=f"{LLM_ERROR_TEXT[code]} ({status})")
    if not raw.strip():
        if allow_empty:
            return {}
        raise LLMError(LLM_ERROR_BAD_RESPONSE,
                       detail=f"Empty body from {path}.")
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise LLMError(LLM_ERROR_BAD_RESPONSE,
                       detail=f"{path}: {exc}")


def _http_request(host, port, path, *, method="GET", payload=None,
                  headers=None, timeout=None, cancel_event=None,
                  allow_empty=False):
    """One HTTP request that can be abandoned on cancel (D38).

    The blocking work runs on a helper thread; the caller only waits for
    it in short slices. On cancel the socket is closed and the caller
    gets `cancelled` immediately, even on Windows, where closing a
    socket does not always wake a thread blocked in recv() until the
    server answers. The helper stays behind as a daemon and ends by
    itself when the connection times out.
    """
    if cancel_event is not None and cancel_event.is_set():
        raise LLMError(LLM_ERROR_CANCELLED)

    timeout = LLM_DEFAULT_TIMEOUT if timeout is None else timeout
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    outcome = {}

    def _run():
        try:
            outcome["payload"] = _perform_http(
                conn, host, port, path, method, payload, headers, timeout,
                allow_empty)
        except BaseException as exc:  # noqa: BLE001 - handed to the caller
            outcome["error"] = exc

    worker = threading.Thread(target=_run, name="llm-http", daemon=True)
    worker.start()
    while worker.is_alive():
        worker.join(0.05)
        if cancel_event is not None and cancel_event.is_set():
            sock = conn.sock
            if sock is not None:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            try:
                conn.close()
            except OSError:
                pass
            raise LLMError(LLM_ERROR_CANCELLED)
    error = outcome.get("error")
    if error is not None:
        raise error
    return outcome["payload"]


def _model_entries(payload):
    """Tolerant model-list reader: accepts the shapes LM Studio (both
    API versions) and other OpenAI-compatible servers use.

    LM Studio's `/api/v1/models` names the id `key`, marks non-chat
    entries with `type: "embedding"` and reports the loaded instance in
    `loaded_instances`; all three are handled here (S80 fix, found on a
    real server).

    Returns `(model_ids, {model_id: instance_id})`, order-preserving and
    de-duplicated. Unknown items are skipped instead of raising.
    """
    if isinstance(payload, dict):
        items = payload.get("data")
        if not isinstance(items, list):
            items = payload.get("models")
        if not isinstance(items, list):
            return [], {}
    elif isinstance(payload, list):
        items = payload
    else:
        return [], {}

    ids, instances, seen = [], {}, set()
    for item in items:
        instance = ""
        if isinstance(item, str):
            key = item.strip()
        elif isinstance(item, dict):
            # LM Studio /api/v1/models also lists embedding models;
            # they cannot chat, so they are not offered (S80 fix).
            if str(item.get("type") or "").lower() in (
                    "embedding", "embeddings"):
                continue
            key = ""
            for name in ("model_key", "key", "id", "name", "model"):
                value = item.get(name)
                if isinstance(value, str) and value.strip():
                    key = value.strip()
                    break
            raw_instance = item.get("instance_id") or item.get("instanceId")
            instance = str(raw_instance).strip() if raw_instance else ""
            loaded = item.get("loaded_instances")
            if not instance and isinstance(loaded, list) and loaded:
                first = loaded[0]
                if isinstance(first, dict) and first.get("id"):
                    instance = str(first["id"]).strip()
                elif isinstance(first, str):
                    instance = first.strip()
        else:
            continue
        if not key or key in seen:
            continue
        seen.add(key)
        ids.append(key)
        if instance:
            instances[key] = instance
    return ids, instances


def _content_text(value):
    """Turns an OpenAI-style `content` (string or parts list) into text."""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = []
        for part in value:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict):
                text = part.get("text") or part.get("content")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)
    if isinstance(value, dict):
        for name in ("text", "content"):
            text = value.get(name)
            if isinstance(text, str):
                return text
    return ""


def _extract_answer(payload):
    """Tolerant answer reader. Returns "" when the server answered with
    an empty string; raises only when there is no recognizable answer
    structure at all."""
    if not isinstance(payload, dict):
        raise LLMError(LLM_ERROR_BAD_RESPONSE, detail="Answer is not an object.")
    choices = payload.get("choices")
    if isinstance(choices, list) and choices:
        first = choices[0]
        if isinstance(first, dict):
            message = first.get("message")
            if isinstance(message, dict) and "content" in message:
                return _content_text(message.get("content"))
            for name in ("text", "content"):
                if isinstance(first.get(name), str):
                    return first[name]
    # Some servers (and Ollama's non-chat route) answer this way.
    if isinstance(payload.get("response"), str):
        return payload["response"]
    message = payload.get("message")
    if isinstance(message, dict) and "content" in message:
        return _content_text(message.get("content"))
    raise LLMError(LLM_ERROR_BAD_RESPONSE,
                   detail="No content in the server's answer.")


def _number(value, *, integer=False):
    """Config values arrive as strings from the settings file/UI. Blank,
    booleans and garbage become None so the field is simply not sent."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None
    try:
        return int(float(value)) if integer else float(value)
    except (TypeError, ValueError):
        return None


def _sampling_body(params):
    out = {}
    if isinstance(params, dict):
        for name in LLM_SAMPLING_FIELDS:
            number = _number(params.get(name), integer=(name == "top_k"))
            if number is not None:
                out[name] = number
    return out


def _has_text(value):
    return isinstance(value, str) and bool(value.strip())


def _empty_answer_code(payload):
    """Picks the hint for an empty answer (D56, per-model max_tokens).

    A `length` finish or a reasoning-only message means the token limit
    was eaten before any final answer; other empty answers stay generic.
    """
    if not isinstance(payload, dict):
        return LLM_ERROR_EMPTY_ANSWER
    if str(payload.get("done_reason") or "").strip().lower() == "length":
        return LLM_ERROR_EMPTY_ANSWER_LIMIT
    message = payload.get("message")
    if isinstance(message, dict):
        for key in ("thinking", "reasoning_content", "reasoning"):
            if _has_text(message.get(key)):
                return LLM_ERROR_EMPTY_ANSWER_LIMIT
    choices = payload.get("choices")
    if isinstance(choices, list) and choices:
        first = choices[0] if isinstance(choices[0], dict) else {}
        if str(first.get("finish_reason") or "").strip().lower() == "length":
            return LLM_ERROR_EMPTY_ANSWER_LIMIT
        msg = first.get("message")
        if isinstance(msg, dict):
            for key in ("reasoning_content", "reasoning", "thinking"):
                if _has_text(msg.get(key)):
                    return LLM_ERROR_EMPTY_ANSWER_LIMIT
    return LLM_ERROR_EMPTY_ANSWER


def _rejected_fields(detail, body):
    """Names of optional body fields the server complained about (D40)."""
    text = (detail or "").lower()
    names = []
    for name in list(LLM_SAMPLING_FIELDS) + ["ttl"]:
        if name in body and name in text:
            names.append(name)
    return names


# ------------------------------------------------------------------
# LM Studio (the only backend in S76-S83, D34)
# ------------------------------------------------------------------
class LMStudioBackend(LLMBackend):
    """LM Studio's OpenAI-compatible chat plus its optional /api/v1 API.

    Model loading is implicit: the chat request names the model and
    carries `ttl`, so a crash or a closed app frees VRAM by itself
    (D36). When /api/v1 is missing, `can_unload` turns False and only
    the TTL frees the model (D34).
    """

    name = LLM_BACKEND_LMSTUDIO

    def __init__(self, host=LLM_DEFAULT_HOST, port=None, token="",
                 timeout=LLM_DEFAULT_TIMEOUT, ttl=LLM_DEFAULT_TTL):
        self.host = host or LLM_DEFAULT_HOST
        self.port = port or LLM_BACKEND_DEFAULT_PORTS[LLM_BACKEND_LMSTUDIO]
        self.token = token or ""
        self.timeout = timeout if timeout else LLM_DEFAULT_TIMEOUT
        self.ttl = LLM_DEFAULT_TTL if ttl is None else ttl
        # None = not checked yet, True/False = /api/v1 is there or not.
        # Assumed available until a list call proves otherwise, so the
        # tab can show an unload button before the first refresh.
        self._api_v1_available = None
        self._instance_ids = {}
        # Session 82 fix: set by `unload` when the server has no working
        # unload route, so the Builder can say "TTL only" once instead of
        # retrying on every generation.
        self.last_unload_unsupported = False
        self.last_dropped_params = []

    @property
    def base_url(self):
        return f"http://{self.host}:{self.port}"

    @property
    def capabilities(self):
        return LLMCapabilities(
            can_list=True,
            can_unload=self._api_v1_available is not False,
            supports_ttl=True,
            supports_think_switch=False,
            sampling_fields=LLM_SAMPLING_FIELDS,
        )

    # ------------------------------------------------------- transport --
    def _request(self, method, path, payload=None, *, token=None,
                 timeout=None, cancel_event=None, allow_empty=False):
        headers = {}
        header_token = (self.token if token is None else token) or ""
        header_token = header_token.strip()
        if header_token:
            headers["Authorization"] = f"Bearer {header_token}"
        return _http_request(
            self.host, self.port, path, method=method, payload=payload,
            headers=headers,
            timeout=self.timeout if timeout is None else timeout,
            cancel_event=cancel_event, allow_empty=allow_empty)

    # ----------------------------------------------------------- query --
    def list_models(self, timeout=None):
        try:
            payload = self._request(
                "GET", LLM_LMSTUDIO_MODELS_PATH, timeout=timeout)
            api_v1 = True
        except LLMError as exc:
            if exc.status not in (400, 404):
                raise
            payload = self._request(
                "GET", LLM_OPENAI_MODELS_PATH, timeout=timeout)
            api_v1 = False
        self._api_v1_available = api_v1
        models, instances = _model_entries(payload)
        self._instance_ids = instances
        return models

    def test_connection(self):
        models = self.list_models()
        return {
            "models": models,
            "count": len(models),
            "api_v1": bool(self._api_v1_available),
        }

    # ------------------------------------------------------------ chat --
    def chat(self, system, user, model, params=None, ttl=None, token=None,
             timeout=None, cancel_event=None, think=None):
        if not isinstance(model, str) or not model.strip():
            raise LLMError(LLM_ERROR_MODEL_NOT_FOUND,
                           detail="No model selected.")
        body = {
            "model": model.strip(),
            "messages": [
                {"role": "system", "content": system or ""},
                {"role": "user", "content": user or ""},
            ],
            "stream": False,
        }
        body.update(_sampling_body(params))
        max_tokens = _number(
            (params if isinstance(params, dict) else {}).get("max_tokens"),
            integer=True)
        if max_tokens is not None:
            body["max_tokens"] = max_tokens
        ttl_value = _number(self.ttl if ttl is None else ttl, integer=True)
        if ttl_value is not None and ttl_value >= 0:
            body["ttl"] = ttl_value

        self.last_dropped_params = []
        attempts = 0
        while True:
            try:
                payload = self._request(
                    "POST", LLM_CHAT_PATH, body, token=token,
                    timeout=timeout, cancel_event=cancel_event)
                break
            except LLMError as exc:
                attempts += 1
                if exc.status not in (400, 422) or attempts > 8:
                    raise
                rejected = _rejected_fields(exc.detail, body)
                if not rejected:
                    raise
                for name in rejected:
                    body.pop(name, None)
                self.last_dropped_params.extend(rejected)
        text = _extract_answer(payload)
        if not text.strip():
            raise LLMError(_empty_answer_code(payload))
        return text

    # ---------------------------------------------------------- unload --
    def unload(self, model_or_instance, timeout=None):
        """Frees the model's VRAM (D36).

        LM Studio's unload route wants the *loaded instance* id, not the
        model key: a fresh backend (the one the Builder creates right
        before a ComfyUI job) knows neither, so it asks the model list
        first — one extra local call, inside the same time budget.

        Returns True when the model is no longer resident: the unload
        call succeeded, or the list showed it is not loaded at all.
        Returns False only when this server cannot unload explicitly
        (no /api/v1, or a 404 on the route) and sets
        `last_unload_unsupported` so the caller stops asking.
        """
        self.last_unload_unsupported = False
        if not self.capabilities.can_unload:
            self.last_unload_unsupported = True
            return False
        key = str(model_or_instance or "").strip()
        if not key:
            return False

        budget = self.timeout if timeout is None else timeout
        deadline = time.monotonic() + max(0.05, budget)

        def remaining():
            return max(0.05, deadline - time.monotonic())

        instance = self._instance_ids.get(key, "")
        if not instance:
            # Fresh backend, or a list from before this load: ask once.
            self.list_models(timeout=remaining())
            instance = self._instance_ids.get(key, "")
        if self._api_v1_available is False:
            # Older LM Studio without /api/v1 (D34): only the TTL helps.
            self.last_unload_unsupported = True
            return False
        if not instance:
            # Listed with no loaded instance: nothing is in VRAM.
            return True

        body = {"instance_id": instance}
        try:
            self._request("POST", LLM_LMSTUDIO_UNLOAD_PATH, body,
                          timeout=remaining(), allow_empty=True)
            return True
        except LLMError as exc:
            if exc.status == 404:
                # An older LM Studio without the unload route (D34).
                self._api_v1_available = False
                self.last_unload_unsupported = True
                return False
            if exc.status in (400, 422):
                # Very old server: it rejects the instance id and wants
                # the model key instead. Kept for compatibility.
                try:
                    self._request(
                        "POST", LLM_LMSTUDIO_UNLOAD_PATH, {"model": key},
                        timeout=remaining(), allow_empty=True)
                    return True
                except LLMError as second:
                    if second.status == 404:
                        self._api_v1_available = False
                        self.last_unload_unsupported = True
                        return False
                    raise
            raise


# ------------------------------------------------------------------
# Ollama (Session 84, D60)
# ------------------------------------------------------------------
def _ollama_options(params):
    """Sampling fields, `max_tokens` and the mandatory context size."""
    params = params if isinstance(params, dict) else {}
    options = {}
    for name in LLM_SAMPLING_FIELDS:
        number = _number(params.get(name), integer=(name == "top_k"))
        if number is not None:
            options[name] = number
    max_tokens = _number(params.get("max_tokens"), integer=True)
    if max_tokens is not None:
        max_tokens = max(1, min(max_tokens, LLM_OLLAMA_MAX_TOKENS))
        options["num_predict"] = max_tokens
    # A small default context truncates a long prompt without an error
    # (D60), so this field is always present.
    num_ctx = _number(params.get("num_ctx"), integer=True)
    options["num_ctx"] = max(LLM_OLLAMA_DEFAULT_NUM_CTX, num_ctx or 0)
    return options


class OllamaBackend(LLMBackend):
    """Ollama's native API (D60).

    Stateless chat, `keep_alive` as the TTL, unload by `keep_alive: 0`,
    and a mandatory `num_ctx`. Thinking can be disabled per model with
    `think: false`; a server that rejects the field is retried without it
    and the rejection is remembered for this backend object.
    """

    name = LLM_BACKEND_OLLAMA

    def __init__(self, host=LLM_DEFAULT_HOST, port=None, token="",
                 timeout=LLM_DEFAULT_TIMEOUT, ttl=LLM_DEFAULT_TTL):
        self.host = host or LLM_DEFAULT_HOST
        self.port = port or LLM_BACKEND_DEFAULT_PORTS[LLM_BACKEND_OLLAMA]
        self.token = token or ""
        self.timeout = timeout if timeout else LLM_DEFAULT_TIMEOUT
        self.ttl = LLM_DEFAULT_TTL if ttl is None else ttl
        self.last_dropped_params = []
        self.last_think_unsupported = False
        self.last_unload_unsupported = False

    @property
    def capabilities(self):
        return LLMCapabilities(
            can_list=True,
            can_unload=True,
            supports_ttl=True,
            supports_think_switch=True,
            sampling_fields=LLM_SAMPLING_FIELDS,
            note=("Experimental: Ollama behaviour varies by version and "
                  "model. The per-mode 10-run test is still pending."),
        )

    # ------------------------------------------------------- transport --
    def _request(self, method, path, payload=None, *, token=None,
                 timeout=None, cancel_event=None, allow_empty=False):
        headers = {}
        header_token = (self.token if token is None else token) or ""
        header_token = header_token.strip()
        if header_token:
            headers["Authorization"] = f"Bearer {header_token}"
        return _http_request(
            self.host, self.port, path, method=method, payload=payload,
            headers=headers,
            timeout=self.timeout if timeout is None else timeout,
            cancel_event=cancel_event, allow_empty=allow_empty)

    # ----------------------------------------------------------- query --
    def list_models(self, timeout=None):
        payload = self._request("GET", LLM_OLLAMA_TAGS_PATH,
                                timeout=timeout)
        models, _instances = _model_entries(payload)
        return models

    def loaded_models(self, timeout=None):
        """Model ids currently resident in Ollama (`/api/ps`)."""
        payload = self._request("GET", LLM_OLLAMA_PS_PATH, timeout=timeout)
        models, _instances = _model_entries(payload)
        return models

    def test_connection(self):
        models = self.list_models()
        loaded = []
        try:
            loaded = self.loaded_models()
        except LLMError:
            # A version without /api/ps can still chat and unload.
            pass
        return {
            "models": models,
            "count": len(models),
            "loaded": loaded,
        }

    # ------------------------------------------------------------ chat --
    def chat(self, system, user, model, params=None, ttl=None, token=None,
             timeout=None, cancel_event=None, think=None):
        if not isinstance(model, str) or not model.strip():
            raise LLMError(LLM_ERROR_MODEL_NOT_FOUND,
                           detail="No model selected.")
        options = _ollama_options(params)
        body = {
            "model": model.strip(),
            "messages": [
                {"role": "system", "content": system or ""},
                {"role": "user", "content": user or ""},
            ],
            "stream": False,
            "options": options,
        }
        ttl_value = _number(self.ttl if ttl is None else ttl, integer=True)
        if ttl_value is not None and ttl_value >= 0:
            body["keep_alive"] = ttl_value
        if think is not None:
            body["think"] = bool(think)

        self.last_dropped_params = []
        self.last_think_unsupported = False
        attempts = 0
        while True:
            try:
                payload = self._request(
                    "POST", LLM_OLLAMA_CHAT_PATH, body, token=token,
                    timeout=timeout, cancel_event=cancel_event)
                break
            except LLMError as exc:
                if exc.status == 404:
                    raise LLMError(
                        LLM_ERROR_MODEL_NOT_FOUND, status=404,
                        detail=exc.detail,
                        message=LLM_ERROR_TEXT[LLM_ERROR_MODEL_NOT_FOUND])
                attempts += 1
                if exc.status not in (400, 422) or attempts > 8:
                    raise
                detail = (exc.detail or "").lower()
                dropped = []
                if "think" in body and "think" in detail:
                    body.pop("think", None)
                    self.last_think_unsupported = True
                    dropped.append("think")
                # `num_ctx` is required; never drop it. Everything else
                # in `options` is optional and can be retried without.
                for name in list(options):
                    if name == "num_ctx":
                        continue
                    if name.lower() in detail:
                        options.pop(name, None)
                        dropped.append(name)
                if not dropped:
                    raise
                self.last_dropped_params.extend(dropped)
        text = _extract_answer(payload)
        if not text.strip():
            raise LLMError(_empty_answer_code(payload))
        return text

    # ---------------------------------------------------------- unload --
    def unload(self, model_or_instance, timeout=None):
        """Frees the model with `keep_alive: 0` (D60).

        `/api/ps` is checked first so an already-unloaded model costs no
        request. `/api/generate` is the canonical unload; an empty
        `/api/chat` is the fallback for versions that reject it.
        """
        self.last_unload_unsupported = False
        key = str(model_or_instance or "").strip()
        if not key:
            return False

        budget = self.timeout if timeout is None else timeout
        deadline = time.monotonic() + max(0.05, budget)

        def remaining():
            return max(0.05, deadline - time.monotonic())

        try:
            loaded = self.loaded_models(timeout=remaining())
        except LLMError:
            loaded = None
        if loaded is not None and key not in loaded:
            return True

        generate_body = {
            "model": key, "prompt": "", "stream": False, "keep_alive": 0,
        }
        try:
            self._request("POST", LLM_OLLAMA_GENERATE_PATH, generate_body,
                          timeout=remaining(), allow_empty=True)
            return True
        except LLMError as exc:
            if exc.status not in (400, 404, 405, 422):
                raise
        chat_body = {
            "model": key, "messages": [], "stream": False, "keep_alive": 0,
        }
        try:
            self._request("POST", LLM_OLLAMA_CHAT_PATH, chat_body,
                          timeout=remaining(), allow_empty=True)
            return True
        except LLMError as exc:
            if exc.status in (400, 404, 405, 422):
                self.last_unload_unsupported = True
                return False
            raise


# ------------------------------------------------------------------
# Generic OpenAI-compatible server (Session 84, D61)
# ------------------------------------------------------------------
class OpenAICompatBackend(LLMBackend):
    """Any server with `/v1/models` and `/v1/chat/completions` (D61).

    Unlike LM Studio and Ollama, this backend cannot unload or set a TTL;
    the capabilities say so and the lifecycle skips those steps. The
    token is optional. Rejected sampling fields are dropped on retry,
    exactly like LM Studio's client.
    """

    name = LLM_BACKEND_OPENAI_COMPAT

    def __init__(self, host=LLM_DEFAULT_HOST, port=None, token="",
                 timeout=LLM_DEFAULT_TIMEOUT, ttl=LLM_DEFAULT_TTL):
        self.host = host or LLM_DEFAULT_HOST
        self.port = port or None
        self.token = token or ""
        self.timeout = timeout if timeout else LLM_DEFAULT_TIMEOUT
        self.ttl = ttl
        self.last_dropped_params = []
        self.last_unload_unsupported = False

    @property
    def capabilities(self):
        return LLMCapabilities(
            can_list=True,
            can_unload=False,
            supports_ttl=False,
            supports_think_switch=False,
            sampling_fields=LLM_SAMPLING_FIELDS,
            note=("This server cannot unload and has no TTL; it manages "
                  "its own memory."),
        )

    # ------------------------------------------------------- transport --
    def _request(self, method, path, payload=None, *, token=None,
                 timeout=None, cancel_event=None, allow_empty=False):
        if not self.port:
            raise LLMError(
                LLM_ERROR_CONNECTION,
                message="Set the server port for the OpenAI-compatible "
                        "backend.")
        headers = {}
        header_token = (self.token if token is None else token) or ""
        header_token = header_token.strip()
        if header_token:
            headers["Authorization"] = f"Bearer {header_token}"
        return _http_request(
            self.host, self.port, path, method=method, payload=payload,
            headers=headers,
            timeout=self.timeout if timeout is None else timeout,
            cancel_event=cancel_event, allow_empty=allow_empty)

    # ----------------------------------------------------------- query --
    def list_models(self, timeout=None):
        payload = self._request("GET", LLM_OPENAI_MODELS_PATH,
                                timeout=timeout)
        models, _instances = _model_entries(payload)
        return models

    def test_connection(self):
        models = self.list_models()
        return {"models": models, "count": len(models)}

    # ------------------------------------------------------------ chat --
    def chat(self, system, user, model, params=None, ttl=None, token=None,
             timeout=None, cancel_event=None, think=None):
        if not isinstance(model, str) or not model.strip():
            raise LLMError(LLM_ERROR_MODEL_NOT_FOUND,
                           detail="No model selected.")
        body = {
            "model": model.strip(),
            "messages": [
                {"role": "system", "content": system or ""},
                {"role": "user", "content": user or ""},
            ],
            "stream": False,
        }
        body.update(_sampling_body(params))
        max_tokens = _number(
            (params if isinstance(params, dict) else {}).get("max_tokens"),
            integer=True)
        if max_tokens is not None:
            body["max_tokens"] = max_tokens

        self.last_dropped_params = []
        attempts = 0
        while True:
            try:
                payload = self._request(
                    "POST", LLM_CHAT_PATH, body, token=token,
                    timeout=timeout, cancel_event=cancel_event)
                break
            except LLMError as exc:
                attempts += 1
                if exc.status not in (400, 422) or attempts > 8:
                    raise
                rejected = _rejected_fields(exc.detail, body)
                if not rejected:
                    raise
                for name in rejected:
                    body.pop(name, None)
                self.last_dropped_params.extend(rejected)
        text = _extract_answer(payload)
        if not text.strip():
            raise LLMError(_empty_answer_code(payload))
        return text

    # ---------------------------------------------------------- unload --
    def unload(self, model_or_instance, timeout=None):
        self.last_unload_unsupported = True
        return False


# ------------------------------------------------------------------
# Factory (D59)
# ------------------------------------------------------------------
_BACKEND_CLASSES = {
    LLM_BACKEND_LMSTUDIO: LMStudioBackend,
    LLM_BACKEND_OLLAMA: OllamaBackend,
    LLM_BACKEND_OPENAI_COMPAT: OpenAICompatBackend,
}


def _clean_host(value):
    """Accepts "127.0.0.1", "http://127.0.0.1/" and "127.0.0.1:1234".
    Returns `(host, embedded_port)`, the port only when the text had
    one and the settings file did not."""
    text = str(value or "").strip()
    if not text:
        return LLM_DEFAULT_HOST, None
    if "://" in text:
        text = text.split("://", 1)[1]
    text = text.split("/", 1)[0]
    port = None
    if text.count(":") == 1:
        host, tail = text.rsplit(":", 1)
        if tail.isdigit():
            port = int(tail)
            text = host
    return text or LLM_DEFAULT_HOST, port


def _as_port(value, default):
    try:
        port = int(str(value).strip())
    except (TypeError, ValueError):
        return default
    return port if 1 <= port <= 65535 else default


def _as_timeout(value, default):
    number = _number(value)
    return number if number is not None and number > 0 else default


def _as_ttl(value, default):
    number = _number(value, integer=True)
    return number if number is not None and number >= 0 else default


def get_backend(settings=None):
    """Builds the backend chosen by the `backend` setting (D59).

    Unknown ids fall back to LM Studio. Every value is read tolerantly;
    a broken settings file must never make the feature unopenable (D39).
    """
    settings = settings if isinstance(settings, dict) else {}
    name = str(settings.get(LLM_SETTING_BACKEND) or LLM_DEFAULT_BACKEND)
    name = name.strip().lower()
    cls = _BACKEND_CLASSES.get(name)
    if cls is None:
        name = LLM_DEFAULT_BACKEND
        cls = _BACKEND_CLASSES[name]

    host, embedded_port = _clean_host(settings.get(LLM_SETTING_HOST))
    port = _as_port(settings.get(LLM_SETTING_PORT), None)
    if port is None:
        port = embedded_port
    if port is None:
        port = LLM_BACKEND_DEFAULT_PORTS.get(name)

    token = settings.get(LLM_SETTING_TOKEN)
    token = "" if token is None else str(token).strip()

    return cls(
        host=host,
        port=port,
        token=token,
        timeout=_as_timeout(settings.get(LLM_SETTING_TIMEOUT),
                            LLM_DEFAULT_TIMEOUT),
        ttl=_as_ttl(settings.get(LLM_SETTING_TTL), LLM_DEFAULT_TTL),
    )
