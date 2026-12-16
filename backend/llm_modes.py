"""User modes and the mode catalog for Enhance (Session 78, D41-D43).

Three built-in modes live in code (`backend/llm_builtin_modes.py`) and
are read-only. Everything a user creates lives one file per mode in
`<data_dir>/llm_modes/<id>.json`; this module owns that folder, the
tolerant reader, the name rules and the actions the "Modes" card offers
(New, Duplicate, Rename, Delete, Export / Import, load the system prompt
from a `.txt`).

Nothing here is Qt or network code, and nothing here activates a mode:
the active mode id lives in `_llm_settings.json` (D43) and is written by
the caller. An imported mode is never activated automatically (D42).

Tolerant by rule (D39/D42): a hand-edited or truncated file must never
make the tab unopenable. Unusable files are skipped (and reported
through the optional `problems` list), duplicates are numbered, an id
that belongs to a built-in is ignored, and a name longer than the sanity
limit is shortened. The limit of `LLM_MODE_LIMIT` user modes is enforced
on every action that would add one.
"""
import json
import os
import re
import uuid
from copy import deepcopy

from backend.llm_text import normalize_markers
from backend.constants import (
    LLM_BUILTIN_MODE_IDS,
    LLM_BUILTIN_MODE_NAMES,
    LLM_CLEANING_DEFAULTS,
    LLM_MAX_TOKENS_DEFAULT,
    LLM_MAX_TOKENS_LIMIT,
    LLM_MODE_BUILTIN,
    LLM_MODE_CLEANING,
    LLM_MODE_EXPORT_FORMAT,
    LLM_MODE_EXPORT_VERSION,
    LLM_MODE_FILE_EXT,
    LLM_MODE_ID,
    LLM_MODE_LIMIT,
    LLM_MODE_MARKERS,
    LLM_MODE_MAX_TOKENS,
    LLM_MODE_NAME,
    LLM_MODE_NAME_MAX_LENGTH,
    LLM_MODE_SAMPLING,
    LLM_MODE_SYSTEM_PROMPT,
    LLM_MODES_DIR_NAME,
    LLM_SAMPLING_FIELDS,
)
from backend.file_manager import FileManagerError, load_json, save_json
from backend.llm_builtin_modes import builtin_modes, get_builtin_mode

MODE_ERROR_TEXT = {
    "not_found": "The mode was not found.",
    "builtin": "Built-in modes cannot be changed. Duplicate it first.",
    "name_empty": "A mode needs a name.",
    "name_too_long": f"A mode name can be at most {LLM_MODE_NAME_MAX_LENGTH} characters.",
    "name_taken": "Another mode already uses this name.",
    "too_many": f"The limit is {LLM_MODE_LIMIT} modes. Delete one first.",
    "bad_file": "The file could not be read as a mode.",
    "empty_prompt": "The file has no text to use as a system prompt.",
    "write_failed": "The mode could not be saved.",
}

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_TRUTHY = ("1", "true", "yes", "on")
_FALSEY = ("0", "false", "no", "off")


class ModeError(Exception):
    """A mode action the UI can show as a plain message."""

    def __init__(self, code, message=""):
        self.code = code
        self.message = message or MODE_ERROR_TEXT.get(code, "")
        super().__init__(self.message)


# ------------------------------------------------------------------
# Small tolerant readers
# ------------------------------------------------------------------
def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _safe_id(value):
    text = _text(value)
    return text if _SAFE_ID_RE.match(text) else ""


def _flag(value, default=False):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in _TRUTHY:
            return True
        if lowered in _FALSEY:
            return False
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    return default


def _sampling_number(value, *, integer=False):
    """A number from a mode/profile field; blank and garbage are None."""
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


def normalize_sampling(raw):
    """A mode's sampling overrides: known fields only, blanks dropped.

    Blank means "use the model profile" (D41), so there is no reason to
    store it. Zero is a real value and is kept.
    """
    out = {}
    if not isinstance(raw, dict):
        return out
    for name in LLM_SAMPLING_FIELDS:
        number = _sampling_number(raw.get(name), integer=(name == "top_k"))
        if number is not None:
            out[name] = number
    return out


def normalize_cleaning(raw, defaults=None):
    """All four options, as booleans. A missing option takes the default
    (all on for a built-in, `clean_underscores` off for a new mode)."""
    base = dict(LLM_CLEANING_DEFAULTS if defaults is None else defaults)
    if isinstance(raw, dict):
        for key in base:
            if key in raw:
                base[key] = _flag(raw[key], base[key])
    return base


def normalize_mode(raw, *, mode_id=None, fallback_name=""):
    """One mode record the rest of the app can trust, or None.

    `mode_id` is the file stem when reading from disk; the record's own
    `id` wins when it is safe. Built-in ids are reserved and yield None
    so a stray file cannot shadow a built-in mode (D41). The `builtin`
    flag is always False: this loader only ever produces user modes.
    """
    if not isinstance(raw, dict):
        return None
    ident = _safe_id(raw.get(LLM_MODE_ID)) or _safe_id(mode_id)
    if not ident or ident in LLM_BUILTIN_MODE_IDS:
        return None
    name = _text(raw.get(LLM_MODE_NAME)) or _text(fallback_name) or ident
    name = name[:LLM_MODE_NAME_MAX_LENGTH].strip() or ident
    raw_tokens = _sampling_number(raw.get(LLM_MODE_MAX_TOKENS), integer=True)
    max_tokens = (raw_tokens if raw_tokens and 1 <= raw_tokens <= LLM_MAX_TOKENS_LIMIT
                  else LLM_MAX_TOKENS_DEFAULT)
    return {
        LLM_MODE_ID: ident,
        LLM_MODE_NAME: name,
        LLM_MODE_SYSTEM_PROMPT: (raw.get(LLM_MODE_SYSTEM_PROMPT)
                                 if isinstance(raw.get(LLM_MODE_SYSTEM_PROMPT), str)
                                 else ""),
        LLM_MODE_MAX_TOKENS: max_tokens,
        LLM_MODE_SAMPLING: normalize_sampling(raw.get(LLM_MODE_SAMPLING)),
        LLM_MODE_CLEANING: normalize_cleaning(raw.get(LLM_MODE_CLEANING)),
        LLM_MODE_MARKERS: normalize_markers(raw.get(LLM_MODE_MARKERS)),
        LLM_MODE_BUILTIN: False,
    }


# ------------------------------------------------------------------
# Names and ids
# ------------------------------------------------------------------
def _taken_names(modes, exclude_id=None):
    taken = {name.casefold() for name in LLM_BUILTIN_MODE_NAMES.values()}
    for mode in modes or ():
        if not isinstance(mode, dict):
            continue
        if exclude_id and mode.get(LLM_MODE_ID) == exclude_id:
            continue
        name = mode.get(LLM_MODE_NAME)
        if isinstance(name, str) and name.strip():
            taken.add(name.strip().casefold())
    return taken


def _with_suffix(base, suffix):
    """`base + suffix` within the name limit; the suffix is never cut."""
    room = LLM_MODE_NAME_MAX_LENGTH - len(suffix)
    return (base[:max(room, 1)].rstrip() + suffix).strip()


def _unique_numbered(base, taken):
    """`base`, `base (2)`, `base (3)` … — the loader's duplicate rule."""
    if base.casefold() not in taken:
        return base
    index = 2
    while True:
        candidate = _with_suffix(base, f" ({index})")
        if candidate.casefold() not in taken:
            return candidate
        index += 1


def _unique_copy_name(base, taken):
    if base.casefold() not in taken:
        return base
    index = 1
    while True:
        suffix = " copy" if index == 1 else f" copy {index}"
        candidate = _with_suffix(base, suffix)
        if candidate.casefold() not in taken:
            return candidate
        index += 1


def _unique_import_name(base, taken):
    if base.casefold() not in taken:
        return base
    index = 1
    while True:
        suffix = " (imported)" if index == 1 else f" (imported {index})"
        candidate = _with_suffix(base, suffix)
        if candidate.casefold() not in taken:
            return candidate
        index += 1


def name_problem(name, modes, exclude_id=None):
    """`""` when the name is usable, otherwise an error code (D42).

    Names are compared case-insensitively and may not equal a built-in
    name, even when user modes are passed alone.
    """
    clean = _text(name)
    if not clean:
        return "name_empty"
    if len(clean) > LLM_MODE_NAME_MAX_LENGTH:
        return "name_too_long"
    if clean.casefold() in _taken_names(modes, exclude_id=exclude_id):
        return "name_taken"
    return ""


def validate_mode_name(name, modes, exclude_id=None):
    """`""` when the name is usable, otherwise a message for the UI."""
    return MODE_ERROR_TEXT.get(name_problem(name, modes, exclude_id), "")


def _new_mode_id(existing_ids):
    while True:
        candidate = "mode_" + uuid.uuid4().hex[:10]
        if candidate not in existing_ids:
            return candidate


def _user_modes(modes):
    return [mode for mode in modes or ()
            if not mode.get(LLM_MODE_BUILTIN)]


# ------------------------------------------------------------------
# Folder and loading
# ------------------------------------------------------------------
def modes_dir(data_dir):
    return os.path.join(data_dir, LLM_MODES_DIR_NAME)


def load_user_modes(data_dir, problems=None):
    """Every usable user mode, sorted by name (case-insensitive).

    Missing folder -> `[]` (D33: nothing is created while off). A file
    that is not a JSON object, carries a reserved built-in id or has no
    usable id is skipped; when `problems` is a list, `(filename,
    reason)` is appended for each. Names are unique after loading: the
    first file keeps the name, later collisions get ` (2)`, ` (3)` …
    At most `LLM_MODE_LIMIT` modes are returned.
    """
    folder = modes_dir(data_dir)
    if not os.path.isdir(folder):
        return []
    modes = []
    taken = {name.casefold() for name in LLM_BUILTIN_MODE_NAMES.values()}
    for filename in sorted(os.listdir(folder), key=lambda item: item.casefold()):
        if not filename.lower().endswith(LLM_MODE_FILE_EXT):
            continue
        path = os.path.join(folder, filename)
        if not os.path.isfile(path):
            continue
        stem = filename[:-len(LLM_MODE_FILE_EXT)]
        raw = load_json(path, None)
        if not isinstance(raw, dict):
            if isinstance(problems, list):
                problems.append((filename, MODE_ERROR_TEXT["bad_file"]))
            continue
        mode = normalize_mode(raw, mode_id=stem)
        if mode is None:
            if isinstance(problems, list):
                problems.append((filename, MODE_ERROR_TEXT["bad_file"]))
            continue
        name = _unique_numbered(mode[LLM_MODE_NAME], taken)
        mode[LLM_MODE_NAME] = name
        taken.add(name.casefold())
        modes.append(mode)
    modes.sort(key=lambda mode: mode[LLM_MODE_NAME].casefold())
    if len(modes) > LLM_MODE_LIMIT:
        if isinstance(problems, list):
            problems.append(("", MODE_ERROR_TEXT["too_many"]))
        modes = modes[:LLM_MODE_LIMIT]
    return modes


def load_all_modes(data_dir, problems=None):
    """Built-ins first (fixed order), then user modes by name."""
    return builtin_modes() + load_user_modes(data_dir, problems=problems)


def find_mode(modes, mode_id):
    for mode in modes or ():
        if isinstance(mode, dict) and mode.get(LLM_MODE_ID) == mode_id:
            return mode
    return None


def resolve_active_mode(data_dir, active_mode_id, modes=None):
    """D43: the mode the Builder should use right now.

    A known id wins; an unknown or empty one falls back to the first
    built-in (Strict), which is always available. A user mode deleted
    while it was active therefore does not break the Builder.
    """
    modes = modes if modes is not None else load_all_modes(data_dir)
    if active_mode_id:
        found = find_mode(modes, active_mode_id)
        if found is not None:
            return found
    return get_builtin_mode(LLM_BUILTIN_MODE_IDS[0])


# ------------------------------------------------------------------
# CRUD
# ------------------------------------------------------------------
def new_user_mode(name, *, mode_id=None, existing_ids=()):
    """A blank mode record: no prompt, default limit, cleaning per D45,
    no sampling overrides and no markers."""
    return {
        LLM_MODE_ID: mode_id or _new_mode_id(set(existing_ids)),
        LLM_MODE_NAME: _text(name)[:LLM_MODE_NAME_MAX_LENGTH],
        LLM_MODE_SYSTEM_PROMPT: "",
        LLM_MODE_MAX_TOKENS: LLM_MAX_TOKENS_DEFAULT,
        LLM_MODE_SAMPLING: {},
        LLM_MODE_CLEANING: dict(LLM_CLEANING_DEFAULTS),
        LLM_MODE_MARKERS: [],
        LLM_MODE_BUILTIN: False,
    }


def _path_for(data_dir, mode_id):
    return os.path.join(modes_dir(data_dir), f"{mode_id}{LLM_MODE_FILE_EXT}")


def save_user_mode(data_dir, mode):
    """Writes one user mode and returns the normalized record.

    Refuses built-in ids and duplicate names; the editor can change a
    mode's content and name through this, but a rename should go
    through `rename_user_mode` so the error is the same everywhere.
    """
    normalized = normalize_mode(mode)
    if normalized is None:
        raise ModeError("bad_file")
    modes = load_user_modes(data_dir)
    ident = normalized[LLM_MODE_ID]
    problem = name_problem(normalized[LLM_MODE_NAME],
                           builtin_modes() + modes, exclude_id=ident)
    if problem:
        raise ModeError(problem)
    try:
        os.makedirs(modes_dir(data_dir), exist_ok=True)
        save_json(_path_for(data_dir, ident), normalized)
    except (OSError, FileManagerError) as exc:
        raise ModeError("write_failed", f"{MODE_ERROR_TEXT['write_failed']} {exc}")
    return normalized


def create_user_mode(data_dir, name="New mode"):
    modes = load_all_modes(data_dir)
    if len(_user_modes(modes)) >= LLM_MODE_LIMIT:
        raise ModeError("too_many")
    problem = name_problem(name, modes)
    if problem:
        raise ModeError(problem)
    record = new_user_mode(
        name, existing_ids={mode[LLM_MODE_ID] for mode in modes})
    return save_user_mode(data_dir, record)


def rename_user_mode(data_dir, mode_id, new_name):
    modes = load_all_modes(data_dir)
    target = find_mode(modes, mode_id)
    if target is None:
        raise ModeError("not_found")
    if target.get(LLM_MODE_BUILTIN):
        raise ModeError("builtin")
    problem = name_problem(new_name, modes, exclude_id=mode_id)
    if problem:
        raise ModeError(problem)
    updated = deepcopy(target)
    updated[LLM_MODE_NAME] = _text(new_name)
    return save_user_mode(data_dir, updated)


def delete_user_mode(data_dir, mode_id):
    """Removes one user mode's file. `False` when it was already gone."""
    modes = load_all_modes(data_dir)
    target = find_mode(modes, mode_id)
    if target is None:
        raise ModeError("not_found")
    if target.get(LLM_MODE_BUILTIN):
        raise ModeError("builtin")
    path = _path_for(data_dir, mode_id)
    if not os.path.exists(path):
        return False
    try:
        os.remove(path)
    except OSError as exc:
        raise ModeError("write_failed", f"{MODE_ERROR_TEXT['write_failed']} {exc}")
    return True


def duplicate_mode(data_dir, mode_id):
    """A copy of any mode (built-in or user) as a new user mode (D41)."""
    modes = load_all_modes(data_dir)
    source = find_mode(modes, mode_id)
    if source is None:
        raise ModeError("not_found")
    if len(_user_modes(modes)) >= LLM_MODE_LIMIT:
        raise ModeError("too_many")
    name = _unique_copy_name(source[LLM_MODE_NAME], _taken_names(modes))
    copy = deepcopy(source)
    copy[LLM_MODE_ID] = _new_mode_id({mode[LLM_MODE_ID] for mode in modes})
    copy[LLM_MODE_NAME] = name
    copy[LLM_MODE_BUILTIN] = False
    return save_user_mode(data_dir, copy)


# ------------------------------------------------------------------
# Export / import / load a prompt from .txt
# ------------------------------------------------------------------
def export_mode(mode, path):
    """Writes a shareable `.json`: the mode's content, no id, no role.

    A built-in can be exported too (its prompt is meant to be shared);
    importing it always creates a user mode.
    """
    if not isinstance(mode, dict):
        raise ModeError("bad_file")
    record = {
        LLM_MODE_NAME: _text(mode.get(LLM_MODE_NAME)),
        LLM_MODE_SYSTEM_PROMPT: (mode.get(LLM_MODE_SYSTEM_PROMPT)
                                 if isinstance(mode.get(LLM_MODE_SYSTEM_PROMPT), str)
                                 else ""),
        LLM_MODE_MAX_TOKENS: mode.get(LLM_MODE_MAX_TOKENS),
        LLM_MODE_SAMPLING: mode.get(LLM_MODE_SAMPLING),
        LLM_MODE_CLEANING: mode.get(LLM_MODE_CLEANING),
        LLM_MODE_MARKERS: mode.get(LLM_MODE_MARKERS),
    }
    payload = {
        "format": LLM_MODE_EXPORT_FORMAT,
        "version": LLM_MODE_EXPORT_VERSION,
        "mode": record,
    }
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    except OSError as exc:
        raise ModeError("write_failed", f"{MODE_ERROR_TEXT['write_failed']} {exc}")
    return path


def _read_json_file(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        raise ModeError("bad_file", f"{MODE_ERROR_TEXT['bad_file']} {exc}")


def import_mode(data_dir, path):
    """Adds a mode from an exported `.json` (or a plain mode dict).

    The id is always new and the name gets a suffix on collision; the
    caller decides whether to activate it, and by D42 nothing here does.
    """
    raw = _read_json_file(path)
    if not isinstance(raw, dict):
        raise ModeError("bad_file")
    inner = raw.get("mode")
    record = inner if isinstance(inner, dict) else raw
    normalized = normalize_mode(record, mode_id="imported")
    if normalized is None:
        # A file that still carries a built-in id is still importable:
        # only its content matters.
        scratch = dict(record)
        scratch.pop(LLM_MODE_ID, None)
        normalized = normalize_mode(scratch, mode_id="imported")
    if normalized is None:
        raise ModeError("bad_file")
    modes = load_all_modes(data_dir)
    if len(_user_modes(modes)) >= LLM_MODE_LIMIT:
        raise ModeError("too_many")
    normalized[LLM_MODE_ID] = _new_mode_id({mode[LLM_MODE_ID] for mode in modes})
    normalized[LLM_MODE_NAME] = _unique_import_name(
        normalized[LLM_MODE_NAME], _taken_names(modes))
    return save_user_mode(data_dir, normalized)


def read_system_prompt_file(path):
    """The text of a `.txt` file, for "Load system prompt from .txt".

    Line endings become LF and the ends are trimmed; an empty file is an
    error (there is nothing to load). A BOM is tolerated.
    """
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise ModeError("bad_file", f"{MODE_ERROR_TEXT['bad_file']} {exc}")
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise ModeError("empty_prompt")
    return text
