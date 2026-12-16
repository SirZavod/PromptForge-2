"""`_llm_settings.json` and sampling profiles (Session 78, D39/D40/D62).

One file holds everything the feature remembers between runs: whether it
is enabled at all (D33), which backend and connection to use, the chosen
model, the timeout/TTL, the active mode id and one sampling profile per
(backend, model id). The file is written only by the feature's own tab
and only when it is in use.

The reader is tolerant on purpose (D39): a hand-edited or truncated file
must never make the tab unopenable. Wrong types fall back to the
default, unknown top-level keys are kept on the next write, and a broken
profile is read as "nothing set". A blank profile field means "do not
send this parameter" (D40); a fresh model starts from the family
defaults of Appendix B.

Nothing here touches Qt or the network.
"""
import os

from backend.constants import (
    LLM_BACKEND_LABELS,
    LLM_BACKEND_MAX_TOKENS_LIMITS,
    LLM_BUILTIN_MODE_PROSE,
    LLM_DEFAULT_BACKEND,
    LLM_DEFAULT_TIMEOUT,
    LLM_DEFAULT_TTL,
    LLM_FAMILY_DEFAULTS,
    LLM_FAMILY_GEMMA,
    LLM_FAMILY_OTHER,
    LLM_FAMILY_QWEN,
    LLM_LOOPING_PRESENCE_PENALTY,
    LLM_MAX_TOKENS_DEFAULT,
    LLM_MAX_TOKENS_LIMIT,
    LLM_MODE_ID,
    LLM_MODE_MAX_TOKENS,
    LLM_MODE_SAMPLING,
    LLM_PROFILE_MAX_TOKENS,
    LLM_SAMPLING_FIELDS,
    LLM_SETTING_ACTIVE_MODE,
    LLM_SETTING_BACKEND,
    LLM_SETTING_ENABLED,
    LLM_SETTING_HOST,
    LLM_SETTING_MODEL,
    LLM_SETTING_PORT,
    LLM_SETTING_SAMPLING_PROFILES,
    LLM_SETTING_THINK_PROFILES,
    LLM_SETTING_TIMEOUT,
    LLM_SETTING_TOKEN,
    LLM_SETTING_TTL,
)
from backend.file_manager import load_json, save_json
from backend.llm_modes import normalize_sampling

_TRUE_STRINGS = ("1", "true", "yes", "on")
_FALSE_STRINGS = ("0", "false", "no", "off")

_KNOWN_KEYS = (
    LLM_SETTING_ENABLED, LLM_SETTING_BACKEND, LLM_SETTING_HOST,
    LLM_SETTING_PORT, LLM_SETTING_TOKEN, LLM_SETTING_TIMEOUT,
    LLM_SETTING_TTL, LLM_SETTING_MODEL, LLM_SETTING_SAMPLING_PROFILES,
    LLM_SETTING_THINK_PROFILES, LLM_SETTING_ACTIVE_MODE,
)


def _as_flag(value, default=False):
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in _TRUE_STRINGS:
            return True
        if lowered in _FALSE_STRINGS:
            return False
    return default


def _as_text(value):
    return value.strip() if isinstance(value, str) else ""


def _as_number(value, *, integer=False):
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


def _as_port(value):
    port = _as_number(value, integer=True)
    return port if port is not None and 1 <= port <= 65535 else None


def _profile_value(value, *, integer=False):
    """A profile field: a number, or `""` for "not sent"."""
    number = _as_number(value, integer=integer)
    return "" if number is None else number


def normalize_profile(raw):
    """The six sampling fields plus `max_tokens`; blanks kept.

    Blanks are kept here (unlike a mode's overrides) because the profile
    is the base of the request: an empty sampling field means "do not
    send it", and a blank `max_tokens` means "use the mode's limit".
    The editor shows the difference between 0 and blank.
    """
    raw = raw if isinstance(raw, dict) else {}
    profile = {
        name: _profile_value(raw.get(name), integer=(name == "top_k"))
        for name in LLM_SAMPLING_FIELDS
    }
    tokens = _as_number(raw.get(LLM_PROFILE_MAX_TOKENS), integer=True)
    profile[LLM_PROFILE_MAX_TOKENS] = (
        tokens if tokens is not None and tokens > 0 else "")
    return profile


def max_tokens_limit(backend):
    """The largest per-model `max_tokens` a backend accepts."""
    return LLM_BACKEND_MAX_TOKENS_LIMITS.get(backend, LLM_MAX_TOKENS_LIMIT)


def _clamp_profile_tokens(profile, backend):
    """Clamps a profile's `max_tokens` to its backend's cap in place."""
    value = _as_number(profile.get(LLM_PROFILE_MAX_TOKENS), integer=True)
    if value is None or value <= 0:
        profile[LLM_PROFILE_MAX_TOKENS] = ""
    else:
        profile[LLM_PROFILE_MAX_TOKENS] = min(
            value, max_tokens_limit(backend))
    return profile


def normalize_profiles(raw):
    """`{backend: {model_id: profile}}`, losing nothing usable.

    Backend keys are not restricted to the three known ids: profiles for
    a backend added later (or written by a newer build) survive a trip
    through this build instead of being deleted.
    """
    out = {}
    if not isinstance(raw, dict):
        return out
    for backend, models in raw.items():
        if not isinstance(backend, str) or not backend.strip():
            continue
        if not isinstance(models, dict):
            continue
        bucket = {}
        for model, profile in models.items():
            if not isinstance(model, str) or not model.strip():
                continue
            if isinstance(profile, dict):
                bucket[model.strip()] = normalize_profile(profile)
        if bucket:
            out[backend.strip()] = bucket
    return out


def normalize_think_profiles(raw):
    """`{backend: {model_id: True}}` for models whose thinking is off.

    Only an explicit `True` is kept: a missing key means "do not send
    the think switch", which is the safe default for every backend.
    Unknown backend/model ids survive, exactly like sampling profiles.
    """
    out = {}
    if not isinstance(raw, dict):
        return out
    for backend, models in raw.items():
        if not isinstance(backend, str) or not backend.strip():
            continue
        if not isinstance(models, dict):
            continue
        bucket = {}
        for model, value in models.items():
            if not isinstance(model, str) or not model.strip():
                continue
            if value is True:
                bucket[model.strip()] = True
        if bucket:
            out[backend.strip()] = bucket
    return out


def default_llm_settings():
    """D39 defaults: off (D33), LM Studio, no model, no active mode."""
    return {
        LLM_SETTING_ENABLED: False,
        LLM_SETTING_BACKEND: LLM_DEFAULT_BACKEND,
        LLM_SETTING_HOST: "",
        LLM_SETTING_PORT: None,
        LLM_SETTING_TOKEN: "",
        LLM_SETTING_TIMEOUT: LLM_DEFAULT_TIMEOUT,
        LLM_SETTING_TTL: LLM_DEFAULT_TTL,
        LLM_SETTING_MODEL: "",
        LLM_SETTING_SAMPLING_PROFILES: {},
        LLM_SETTING_THINK_PROFILES: {},
        LLM_SETTING_ACTIVE_MODE: "",
    }


def _normalize_settings(raw):
    raw = raw if isinstance(raw, dict) else {}
    out = default_llm_settings()

    backend = _as_text(raw.get(LLM_SETTING_BACKEND)).lower()
    if backend not in LLM_BACKEND_LABELS:
        backend = LLM_DEFAULT_BACKEND
    out[LLM_SETTING_BACKEND] = backend

    out[LLM_SETTING_ENABLED] = _as_flag(raw.get(LLM_SETTING_ENABLED), False)
    out[LLM_SETTING_HOST] = _as_text(raw.get(LLM_SETTING_HOST))
    out[LLM_SETTING_PORT] = _as_port(raw.get(LLM_SETTING_PORT))
    out[LLM_SETTING_TOKEN] = _as_text(raw.get(LLM_SETTING_TOKEN))

    timeout = _as_number(raw.get(LLM_SETTING_TIMEOUT))
    out[LLM_SETTING_TIMEOUT] = (timeout if timeout is not None and timeout > 0
                                else LLM_DEFAULT_TIMEOUT)
    ttl = _as_number(raw.get(LLM_SETTING_TTL), integer=True)
    out[LLM_SETTING_TTL] = (ttl if ttl is not None and ttl >= 0
                            else LLM_DEFAULT_TTL)

    out[LLM_SETTING_MODEL] = _as_text(raw.get(LLM_SETTING_MODEL))
    out[LLM_SETTING_SAMPLING_PROFILES] = normalize_profiles(
        raw.get(LLM_SETTING_SAMPLING_PROFILES))
    out[LLM_SETTING_THINK_PROFILES] = normalize_think_profiles(
        raw.get(LLM_SETTING_THINK_PROFILES))
    out[LLM_SETTING_ACTIVE_MODE] = _as_text(raw.get(LLM_SETTING_ACTIVE_MODE))
    return out


def load_llm_settings(path):
    """The normalized settings record; never raises, never writes.

    A missing file is the default record, so the tab can open and offer
    the Enable switch. Reading does not create the folder or file (D33).
    """
    return _normalize_settings(load_json(path, {}))


def save_llm_settings(path, changes=None):
    """Writes the settings, merging `changes` into what is on disk.

    Unknown top-level keys already in the file are kept (D39), so a
    newer build's settings and the feature's own future keys are not
    wiped by this writer. Returns the normalized record that was
    written.
    """
    current = load_llm_settings(path)
    raw = load_json(path, {})
    unknown = {}
    if isinstance(raw, dict):
        unknown = {key: value for key, value in raw.items()
                   if key not in _KNOWN_KEYS}
    if isinstance(changes, dict):
        current.update(changes)
    final = _normalize_settings(current)
    data = dict(unknown)
    data.update(final)
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    save_json(path, data)
    return final


def llm_enabled(settings):
    """D33: the feature is off unless the file says otherwise."""
    if not isinstance(settings, dict):
        return False
    return _as_flag(settings.get(LLM_SETTING_ENABLED), False)


# ------------------------------------------------------------------
# Sampling profiles (D40/D62)
# ------------------------------------------------------------------
def family_for_model(model_id):
    """`qwen`, `gemma` or `other` from the model id (D40)."""
    name = model_id.lower() if isinstance(model_id, str) else ""
    if LLM_FAMILY_QWEN in name:
        return LLM_FAMILY_QWEN
    if LLM_FAMILY_GEMMA in name:
        return LLM_FAMILY_GEMMA
    return LLM_FAMILY_OTHER


def family_defaults(model_id, *, mode_id=None):
    """Appendix B starting points for a model, all six fields.

    Presence penalty is the looping knob: the qwen default is 0.5, but
    Appendix B names 1.0 for the Prose mode, so a profile first created
    for Prose starts there. Everything remains user-editable (D40).
    """
    family = family_for_model(model_id)
    profile = dict(LLM_FAMILY_DEFAULTS[family])
    if family == LLM_FAMILY_QWEN and mode_id == LLM_BUILTIN_MODE_PROSE:
        profile["presence_penalty"] = LLM_LOOPING_PRESENCE_PENALTY
    return normalize_profile(profile)


def sampling_profile(settings, backend, model, *, mode_id=None):
    """The stored profile for (backend, model), else family defaults."""
    settings = settings if isinstance(settings, dict) else {}
    profiles = settings.get(LLM_SETTING_SAMPLING_PROFILES)
    if isinstance(profiles, dict) and isinstance(backend, str) \
            and isinstance(model, str):
        stored = (profiles.get(backend) or {}).get(model)
        if isinstance(stored, dict):
            return _clamp_profile_tokens(normalize_profile(stored), backend)
    return _clamp_profile_tokens(
        family_defaults(model, mode_id=mode_id), backend)


def _with_profile(settings, backend, model, profile):
    profiles = normalize_profiles(
        (settings or {}).get(LLM_SETTING_SAMPLING_PROFILES))
    profiles.setdefault(backend, {})[model] = normalize_profile(profile)
    return profiles


def ensure_sampling_profile(path, backend, model, *, mode_id=None,
                            settings=None):
    """Prefills and stores a model's profile on first use (D40).

    An existing profile is returned untouched; a missing one is created
    from Appendix B and written, so the tab shows the same values on the
    next open. Callers that already hold the settings can pass them to
    avoid a double read.
    """
    settings = settings if isinstance(settings, dict) else load_llm_settings(path)
    profiles = (settings or {}).get(LLM_SETTING_SAMPLING_PROFILES) or {}
    stored = (profiles.get(backend) or {}).get(model) if isinstance(profiles, dict) else None
    if isinstance(stored, dict):
        return _clamp_profile_tokens(normalize_profile(stored), backend)
    profile = _clamp_profile_tokens(
        family_defaults(model, mode_id=mode_id), backend)
    save_llm_settings(path, {
        LLM_SETTING_SAMPLING_PROFILES: _with_profile(settings, backend, model,
                                                     profile)})
    return profile


def save_sampling_profile(path, backend, model, profile):
    """Stores one edited profile and returns the normalized record."""
    settings = load_llm_settings(path)
    normalized = _clamp_profile_tokens(normalize_profile(profile), backend)
    save_llm_settings(path, {
        LLM_SETTING_SAMPLING_PROFILES: _with_profile(settings, backend, model,
                                                     normalized)})
    return normalized


def effective_sampling(settings, backend, model, mode=None):
    """The `params` dict for `LLMBackend.chat` (S81).

    Starts from the model profile, lets a mode's sampling overrides win
    (blank means "use the profile", D41) and always adds `max_tokens` —
    a small model without a limit can loop forever (Appendix B). The
    profile's `max_tokens`, when set, wins over the mode's limit; a
    blank profile value falls back to the mode, then to the default.
    Every result is clamped to the backend's cap (Ollama: 4096). Blank
    profile fields are omitted, so the backend does not send them.
    """
    profile = sampling_profile(
        settings, backend, model,
        mode_id=(mode or {}).get(LLM_MODE_ID) if isinstance(mode, dict) else None)
    params = {}
    for name in LLM_SAMPLING_FIELDS:
        value = profile.get(name)
        if value != "" and value is not None:
            params[name] = value
    overrides = normalize_sampling(
        (mode or {}).get(LLM_MODE_SAMPLING) if isinstance(mode, dict) else None)
    params.update(overrides)
    max_tokens = _as_number(profile.get(LLM_PROFILE_MAX_TOKENS), integer=True)
    if max_tokens is None or max_tokens <= 0:
        max_tokens = ((mode or {}).get(LLM_MODE_MAX_TOKENS)
                      if isinstance(mode, dict) else None)
        max_tokens = _as_number(max_tokens, integer=True)
    if max_tokens is None or max_tokens <= 0:
        max_tokens = LLM_MAX_TOKENS_DEFAULT
    params["max_tokens"] = min(int(max_tokens), max_tokens_limit(backend))
    return params


def think_disabled(settings, backend, model):
    """True when the user ticked "thinking off" for this backend/model.

    A missing entry means the request carries no `think` field at all,
    which is the safe default (D60): older Ollama versions reject it.
    """
    settings = settings if isinstance(settings, dict) else {}
    profiles = settings.get(LLM_SETTING_THINK_PROFILES)
    if not isinstance(profiles, dict) or not isinstance(backend, str) \
            or not isinstance(model, str):
        return False
    models = profiles.get(backend)
    return isinstance(models, dict) and models.get(model) is True


def save_think_disabled(path, backend, model, disabled):
    """Stores or clears one model's think switch and returns the record."""
    if not isinstance(backend, str) or not backend.strip():
        return load_llm_settings(path)
    if not isinstance(model, str) or not model.strip():
        return load_llm_settings(path)
    settings = load_llm_settings(path)
    profiles = normalize_think_profiles(
        settings.get(LLM_SETTING_THINK_PROFILES))
    bucket = profiles.setdefault(backend, {})
    if disabled:
        bucket[model] = True
    else:
        bucket.pop(model, None)
        if not bucket:
            profiles.pop(backend, None)
    save_llm_settings(path, {LLM_SETTING_THINK_PROFILES: profiles})
    return load_llm_settings(path)
