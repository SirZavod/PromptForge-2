"""Session 80: the "LLM" tab (D54, renamed in S84/D63).

The tab is the only place the LLM feature is enabled and configured. It
owns `_llm_settings.json` (D39) and the `llm_modes/` folder (D42); the
Builder still owns the Enhance button, so nothing here talks to the chat
endpoint. No network request is made while the feature is off (D33):
Enable, the model list/test button and the whole Modes card stay
disabled until the user turns the feature on.

Layout follows the Settings page: a scrollable page of titled cards.
Three cards cover Connection, Model (with the per-model sampling
profile and, on Ollama, the thinking switch) and Modes (built-in
read-only modes first, user modes with an expand-to-edit editor). The
editor reuses `PromptPairRow` from S79 for markers (D55), with `Verify`
instead of `Apply`.

Backend access goes through `get_backend` and the capabilities object
only (D59): the TTL field, the thinking checkbox and the lifecycle note
read `supports_ttl` / `supports_think_switch` / `can_unload`. S84 shows
the backend selector (D63); connection defaults come from
`LLM_BACKEND_DEFAULT_PORTS`. Blocking calls run on a small QThread;
tests and the cards never block on the network.
"""
import os

from PyQt6.QtCore import QThread, Qt, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from backend.constants import (
    LLM_BACKEND_DEFAULT_PORTS,
    LLM_BACKEND_LABELS,
    LLM_CLEANING_DEFAULTS,
    LLM_CLEANING_STRIP_FENCES,
    LLM_CLEANING_STRIP_QUOTES,
    LLM_CLEANING_STRIP_THINK,
    LLM_CLEANING_UNDERSCORES,
    LLM_DEFAULT_BACKEND,
    LLM_DEFAULT_HOST,
    LLM_DEFAULT_TIMEOUT,
    LLM_DEFAULT_TTL,
    LLM_MAX_TOKENS_LIMIT,
    LLM_MODE_BUILTIN,
    LLM_MODE_CLEANING,
    LLM_MODE_ID,
    LLM_MODE_MARKERS,
    LLM_MODE_MAX_TOKENS,
    LLM_MODE_NAME,
    LLM_MODE_SAMPLING,
    LLM_MODE_SYSTEM_PROMPT,
    LLM_PROFILE_FIELDS,
    LLM_PROFILE_MAX_TOKENS,
    LLM_SAMPLING_FIELDS,
    LLM_SCOPES,
    LLM_SETTING_ACTIVE_MODE,
    LLM_SETTING_BACKEND,
    LLM_SETTING_ENABLED,
    LLM_SETTING_HOST,
    LLM_SETTING_MODEL,
    LLM_SETTING_PORT,
    LLM_SETTING_TIMEOUT,
    LLM_SETTING_TOKEN,
    LLM_SETTING_TTL,
    LLM_SETTINGS_FILE_NAME,
)
from backend.llm_client import LLMCapabilities, LLMError, get_backend
from backend.llm_modes import (
    ModeError,
    create_user_mode,
    delete_user_mode,
    duplicate_mode,
    export_mode,
    find_mode,
    import_mode,
    load_all_modes,
    name_problem,
    read_system_prompt_file,
    resolve_active_mode,
    save_user_mode,
)
from backend.llm_settings import (
    ensure_sampling_profile,
    load_llm_settings,
    max_tokens_limit,
    sampling_profile,
    save_llm_settings,
    save_sampling_profile,
    save_think_disabled,
    think_disabled,
)
from backend.llm_text import normalize_markers
from ui.dialogs import themed_message_box
from ui.widgets.no_scroll_combobox import NoScrollComboBox
from ui.widgets.prompt_pair_row import PromptPairRow

TAB_TITLE = "🤖  LLM"
TAB_HINT = (
    "Enhance prompts with a local LLM served by LM Studio, Ollama or an "
    "OpenAI-compatible server. Optional and off by default: nothing is "
    "sent anywhere and no file is created until you enable it below.")
OFF_NOTE = (
    "Enhance is off. Turn it on in the Connection card to use the model "
    "list, the modes and the Builder's Enhance button.")
MODEL_OFF_NOTE = "Enable Enhance in the Connection card to load models."
SAMPLING_NOTE = (
    "A blank field is not sent; blank Max tokens uses the mode's limit. "
    "New models start from the family defaults.")
MARKERS_HINT = (
    "Markers are sent to the LLM only and stripped from the answer. "
    "Verify compares the text between a pair with the original block.")

SAMPLING_LABELS = {
    "temperature": "Temperature",
    "top_p": "Top P",
    "top_k": "Top K",
    "min_p": "Min P",
    "repeat_penalty": "Repeat penalty",
    "presence_penalty": "Presence penalty",
    LLM_PROFILE_MAX_TOKENS: "Max tokens",
}
CLEANING_LABELS = {
    LLM_CLEANING_STRIP_THINK: "Strip <think> blocks",
    LLM_CLEANING_STRIP_FENCES: "Strip code fences",
    LLM_CLEANING_STRIP_QUOTES: "Strip wrapping quotes",
    LLM_CLEANING_UNDERSCORES: "Replace underscores with spaces",
}
MODE_TOOLTIP = (
    "Built-in modes are read-only. Duplicate one to make an editable copy.")


def _format_number(value):
    """A profile value for a line edit: `""` stays blank, numbers lose
    a pointless trailing `.0` (`0.7`, `20`, `1`)."""
    if value is None or value == "":
        return ""
    try:
        return f"{float(value):g}"
    except (TypeError, ValueError):
        return ""


def _parse_number(text, *, integer=False):
    """A line edit back to a number, or `""` for blank/garbage."""
    text = (text or "").strip()
    if not text:
        return ""
    try:
        return int(float(text)) if integer else float(text)
    except (TypeError, ValueError):
        return ""


class _NoScrollSpinBox(QSpinBox):
    """Integer spin box that ignores the wheel, same rule as the other
    no-scroll widgets: the page scrolls instead of silently changing a
    saved value."""

    def wheelEvent(self, event):
        event.ignore()


class _CallThread(QThread):
    """Runs one blocking backend call; the GUI thread only reads the
    result from the `done` signal (D38's rule, reused early for the
    Test/Refresh buttons)."""

    done = pyqtSignal(object)

    def __init__(self, call, parent=None):
        super().__init__(parent)
        self._call = call

    def run(self):
        self.done.emit(self._call())


# ======================================================================
#                          One mode row
# ======================================================================
class _ModeRow(QFrame):
    """A collapsible mode: a header line and (when expanded) the editor.

    Read-only for built-ins (`btn_save`, Delete and Load are hidden, the
    fields are disabled/read-only); Duplicate and Export stay available
    so the shipped prompts can be copied and shared (D41/D42)."""

    save_requested = pyqtSignal(str)
    duplicate_requested = pyqtSignal(str)
    delete_requested = pyqtSignal(str)
    export_requested = pyqtSignal(str)
    load_prompt_requested = pyqtSignal(str)
    height_changed = pyqtSignal()

    def __init__(self, mode, active=False, parent=None):
        super().__init__(parent)
        self.mode = dict(mode)
        self.mode_id = mode.get(LLM_MODE_ID, "")
        self.is_builtin = bool(mode.get(LLM_MODE_BUILTIN))
        self.marker_rows = []
        self._build_ui(active)

    # ------------------------------------------------------------ UI --
    def _build_ui(self, active):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        header = QHBoxLayout()
        header.setSpacing(6)
        self.btn_expand = QToolButton()
        self.btn_expand.setObjectName("ghost")
        self.btn_expand.setText("▸")
        self.btn_expand.setCheckable(True)
        self.btn_expand.setAutoRaise(True)
        self.btn_expand.setToolTip("Show or hide this mode's editor.")
        self.btn_expand.toggled.connect(self._on_toggled)
        header.addWidget(self.btn_expand)

        self.lbl_name = QLabel(self.mode.get(LLM_MODE_NAME, self.mode_id))
        self.lbl_name.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        header.addWidget(self.lbl_name)
        if self.is_builtin:
            badge = QLabel("Built-in")
            badge.setObjectName("dim")
            header.addWidget(badge)
        self.active_badge = QLabel("● Active")
        self.active_badge.setObjectName("dim")
        self.active_badge.setVisible(bool(active))
        header.addWidget(self.active_badge)
        header.addStretch(1)
        layout.addLayout(header)

        self.editor = QWidget()
        editor_layout = QVBoxLayout(self.editor)
        editor_layout.setContentsMargins(30, 2, 0, 0)
        editor_layout.setSpacing(8)
        layout.addWidget(self.editor)

        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("Name:"))
        self.edit_name = QLineEdit(self.mode.get(LLM_MODE_NAME, ""))
        self.edit_name.setMaxLength(60)
        self.edit_name.setEnabled(not self.is_builtin)
        name_row.addWidget(self.edit_name, 1)
        editor_layout.addLayout(name_row)

        editor_layout.addWidget(QLabel("System prompt:"))
        self.txt_prompt = QPlainTextEdit(
            self.mode.get(LLM_MODE_SYSTEM_PROMPT, ""))
        self.txt_prompt.setMinimumHeight(150)
        self.txt_prompt.setReadOnly(self.is_builtin)
        self.txt_prompt.setPlaceholderText(
            "The instructions sent as the system message. Markers can be "
            "described here, but the app only checks those marked Verify.")
        editor_layout.addWidget(self.txt_prompt)

        tokens_row = QHBoxLayout()
        tokens_row.addWidget(QLabel("Max tokens:"))
        self.spin_max_tokens = _NoScrollSpinBox()
        self.spin_max_tokens.setRange(1, LLM_MAX_TOKENS_LIMIT)
        self.spin_max_tokens.setValue(
            int(self.mode.get(LLM_MODE_MAX_TOKENS) or 500))
        self.spin_max_tokens.setFixedWidth(100)
        self.spin_max_tokens.setEnabled(not self.is_builtin)
        tokens_row.addWidget(self.spin_max_tokens)
        tokens_row.addStretch(1)
        editor_layout.addLayout(tokens_row)

        editor_layout.addWidget(QLabel("Sampling overrides:"))
        self.sampling_edits = {}
        editor_layout.addLayout(self._sampling_grid(
            self.mode.get(LLM_MODE_SAMPLING) or {},
            enabled=not self.is_builtin))

        editor_layout.addWidget(QLabel("Answer cleaning:"))
        cleaning = self.mode.get(LLM_MODE_CLEANING) or LLM_CLEANING_DEFAULTS
        cleaning_grid = QGridLayout()
        cleaning_grid.setHorizontalSpacing(12)
        cleaning_grid.setVerticalSpacing(4)
        self.cleaning_checks = {}
        for index, (key, text) in enumerate(CLEANING_LABELS.items()):
            check = QCheckBox(text)
            check.setChecked(bool(cleaning.get(key, False)))
            check.setEnabled(not self.is_builtin)
            cleaning_grid.addWidget(check, index // 2, index % 2)
            self.cleaning_checks[key] = check
        editor_layout.addLayout(cleaning_grid)

        markers_header = QHBoxLayout()
        markers_header.addWidget(QLabel("Markers:"))
        markers_header.addStretch(1)
        self.btn_add_marker = QPushButton("Add marker")
        self.btn_add_marker.setObjectName("ghost")
        self.btn_add_marker.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_marker.clicked.connect(
            lambda _checked=False: self.add_marker())
        self.btn_add_marker.setVisible(not self.is_builtin)
        markers_header.addWidget(self.btn_add_marker)
        editor_layout.addLayout(markers_header)

        markers_hint = QLabel(MARKERS_HINT)
        markers_hint.setObjectName("dim")
        markers_hint.setWordWrap(True)
        editor_layout.addWidget(markers_hint)

        self.markers_container = QWidget()
        self.markers_layout = QVBoxLayout(self.markers_container)
        self.markers_layout.setContentsMargins(0, 0, 0, 0)
        self.markers_layout.setSpacing(6)
        self.markers_container.setEnabled(not self.is_builtin)
        editor_layout.addWidget(self.markers_container)

        self.lbl_markers_empty = QLabel(
            "No markers — the prompt is sent as the mode's message only.")
        self.lbl_markers_empty.setObjectName("dim")
        self.lbl_markers_empty.setWordWrap(True)
        editor_layout.addWidget(self.lbl_markers_empty)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.btn_save = QPushButton("Save mode")
        self.btn_save.clicked.connect(
            lambda _checked=False: self.save_requested.emit(self.mode_id))
        buttons.addWidget(self.btn_save)
        self.btn_load_txt = QPushButton("Load prompt from .txt…")
        self.btn_load_txt.setObjectName("ghost")
        self.btn_load_txt.clicked.connect(
            lambda _checked=False: self.load_prompt_requested.emit(
                self.mode_id))
        buttons.addWidget(self.btn_load_txt)
        self.btn_duplicate = QPushButton("Duplicate")
        self.btn_duplicate.setObjectName("ghost")
        self.btn_duplicate.clicked.connect(
            lambda _checked=False: self.duplicate_requested.emit(
                self.mode_id))
        buttons.addWidget(self.btn_duplicate)
        self.btn_export = QPushButton("Export…")
        self.btn_export.setObjectName("ghost")
        self.btn_export.clicked.connect(
            lambda _checked=False: self.export_requested.emit(self.mode_id))
        buttons.addWidget(self.btn_export)
        self.btn_delete = QPushButton("Delete")
        self.btn_delete.setObjectName("ghost")
        self.btn_delete.clicked.connect(
            lambda _checked=False: self.delete_requested.emit(self.mode_id))
        buttons.addWidget(self.btn_delete)
        buttons.addStretch(1)
        editor_layout.addLayout(buttons)

        self.lbl_builtin_note = QLabel(MODE_TOOLTIP)
        self.lbl_builtin_note.setObjectName("dim")
        self.lbl_builtin_note.setWordWrap(True)
        self.lbl_builtin_note.setVisible(self.is_builtin)
        editor_layout.addWidget(self.lbl_builtin_note)

        if self.is_builtin:
            self.btn_save.setVisible(False)
            self.btn_delete.setVisible(False)
            self.btn_load_txt.setVisible(False)
            self.btn_add_marker.setVisible(False)

        for marker in self.mode.get(LLM_MODE_MARKERS) or []:
            self.add_marker(marker)
        self._refresh_marker_state()
        self.editor.setVisible(False)
        self._sync_height()

    def _sampling_grid(self, values, *, enabled):
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(4)
        for index, name in enumerate(LLM_SAMPLING_FIELDS):
            cell = QHBoxLayout()
            cell.setSpacing(6)
            label = QLabel(SAMPLING_LABELS[name])
            label.setObjectName("dim")
            cell.addWidget(label)
            edit = QLineEdit(_format_number(values.get(name)))
            edit.setPlaceholderText("not sent")
            edit.setFixedWidth(80)
            edit.setEnabled(enabled)
            self.sampling_edits[name] = edit
            cell.addWidget(edit)
            cell.addStretch(1)
            holder = QWidget()
            holder.setLayout(cell)
            cell.setContentsMargins(0, 0, 0, 0)
            grid.addWidget(holder, index // 2, index % 2)
        return grid

    # -------------------------------------------------------- markers --
    def add_marker(self, marker=None):
        if self.is_builtin and marker is None:
            return None
        used = {row.scope() for row in self.marker_rows}
        available = [scope for scope in LLM_SCOPES if scope not in used]
        if not available:
            return None
        marker = marker if isinstance(marker, dict) else {"scope": available[0]}
        scope = marker.get("scope")
        if scope not in LLM_SCOPES:
            scope = available[0]
        row = PromptPairRow(
            scope,
            marker.get("prefix", ""),
            marker.get("suffix", ""),
            "",
            scopes=LLM_SCOPES,
            allow_apply=False,
            allow_verify=True,
            verify=bool(marker.get("verify")),
        )
        row.changed.connect(self._sync_height)
        row.remove_requested.connect(
            lambda r=row: self._remove_marker_row(r))
        self.marker_rows.append(row)
        self.markers_layout.addWidget(row)
        self._rebuild_marker_scopes()
        self._refresh_marker_state()
        self._sync_height()
        return row

    def _remove_marker_row(self, row):
        if row not in self.marker_rows:
            return
        self.marker_rows.remove(row)
        self.markers_layout.removeWidget(row)
        row.setParent(None)
        row.deleteLater()
        self._rebuild_marker_scopes()
        self._refresh_marker_state()
        self._sync_height()

    def _rebuild_marker_scopes(self):
        for row in self.marker_rows:
            used_elsewhere = {other.scope() for other in self.marker_rows
                              if other is not row}
            row.set_available_scopes(
                [scope for scope in LLM_SCOPES
                 if scope not in used_elsewhere])

    def _refresh_marker_state(self):
        self.lbl_markers_empty.setVisible(not self.marker_rows)
        self.btn_add_marker.setEnabled(
            len(self.marker_rows) < len(LLM_SCOPES))

    def collect_markers(self):
        return normalize_markers(
            [row.values() for row in self.marker_rows])

    # ------------------------------------------------------- editor --
    def _on_toggled(self, checked):
        self.editor.setVisible(bool(checked))
        self.btn_expand.setText("▾" if checked else "▸")
        self._sync_height()

    def set_expanded(self, expanded):
        if self.btn_expand.isChecked() == bool(expanded):
            self._on_toggled(bool(expanded))
        else:
            self.btn_expand.setChecked(bool(expanded))

    def is_expanded(self):
        return self.btn_expand.isChecked()

    def _sync_height(self):
        """The same QScrollArea workaround as S79: pin the editor and
        the row to the height their layout needs, so the page grows and
        shrinks instead of squeezing the expanded editor.

        The expand button's state, not `editor.isVisible()`, decides:
        a widget inside a page that is not shown yet reports itself as
        invisible even when it is meant to be open."""
        if self.btn_expand.isChecked():
            self.editor.layout().activate()
            self.editor.setMinimumHeight(
                self.editor.layout().minimumSize().height())
        else:
            self.editor.setMinimumHeight(0)
        self.layout().activate()
        self.setMinimumHeight(self.layout().minimumSize().height())
        self.height_changed.emit()

    # --------------------------------------------------------- data --
    def collect(self):
        sampling = {}
        for name, edit in self.sampling_edits.items():
            value = _parse_number(edit.text(), integer=(name == "top_k"))
            if value != "":
                sampling[name] = value
        cleaning = {key: check.isChecked()
                    for key, check in self.cleaning_checks.items()}
        return {
            LLM_MODE_ID: self.mode_id,
            LLM_MODE_NAME: self.edit_name.text().strip(),
            LLM_MODE_SYSTEM_PROMPT: self.txt_prompt.toPlainText(),
            LLM_MODE_MAX_TOKENS: self.spin_max_tokens.value(),
            LLM_MODE_SAMPLING: sampling,
            LLM_MODE_CLEANING: cleaning,
            LLM_MODE_MARKERS: self.collect_markers(),
            LLM_MODE_BUILTIN: False,
        }


# ======================================================================
#                            The tab
# ======================================================================
class LLMTab(QWidget):
    """Connection + Model + Modes, all backed by `_llm_settings.json`."""

    enabled_changed = pyqtSignal(bool)
    # Session 81: emitted after any change to the mode catalog or the
    # active mode, so the Builder's selector reloads without a restart.
    modes_changed = pyqtSignal()

    def __init__(self, data_dir, colors=None, backend_factory=None,
                 parent=None):
        super().__init__(parent)
        self.data_dir = data_dir
        self.settings_path = os.path.join(data_dir, LLM_SETTINGS_FILE_NAME)
        self.colors = colors or {}
        self.llm_settings = load_llm_settings(self.settings_path)
        self._backend_factory = backend_factory or get_backend
        self._api_v1_available = None
        self._supports_ttl = True
        self._supports_think_switch = False
        self._test_running = False
        self._models_running = False
        self._threads = set()
        self.modes = []
        self.rows = []
        self._expanded_mode_id = None
        self._build_ui()
        self._load_initial_values()
        self._apply_enabled_state()
        try:
            self._apply_capabilities(self._make_backend().capabilities)
        except Exception:
            # A broken settings file must never make the tab unopenable
            # (D39); the real call will report the problem in the status.
            pass
        self.refresh_modes()

    # ------------------------------------------------------------ UI --
    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        page = QWidget()
        self._page = page
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(24, 24, 24, 24)
        page_layout.setSpacing(18)

        title = QLabel(TAB_TITLE)
        title.setFont(QFont("Segoe UI", 18, QFont.Weight.Bold))
        page_layout.addWidget(title)

        hint = QLabel(TAB_HINT)
        hint.setObjectName("dim")
        hint.setWordWrap(True)
        page_layout.addWidget(hint)

        self.lbl_off_note = QLabel(OFF_NOTE)
        self.lbl_off_note.setObjectName("dim")
        self.lbl_off_note.setWordWrap(True)
        page_layout.addWidget(self.lbl_off_note)

        page_layout.addWidget(self._build_connection_card())
        page_layout.addWidget(self._build_model_card())
        page_layout.addWidget(self._build_modes_card())
        page_layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(page)
        outer.addWidget(scroll)

    def _new_card(self, heading):
        card = QFrame()
        card.setObjectName("Card")
        card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)
        label = QLabel(heading)
        label.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        layout.addWidget(label)
        return card, layout

    def _build_connection_card(self):
        card, layout = self._new_card("Connection")
        self.connection_card = card

        self.check_enabled = QCheckBox("Enable Enhance")
        self.check_enabled.setToolTip(
            "Off by default. While off no request is made and no LLM file "
            "is created.")
        layout.addWidget(self.check_enabled)

        backend_row = QHBoxLayout()
        self.lbl_backend = QLabel("Backend:")
        backend_row.addWidget(self.lbl_backend)
        self.combo_backend = NoScrollComboBox()
        for backend, label in LLM_BACKEND_LABELS.items():
            self.combo_backend.addItem(label, backend)
        self.combo_backend.setToolTip(
            "LM Studio, Ollama or any server with an OpenAI-compatible "
            "chat API.")
        backend_row.addWidget(self.combo_backend)
        backend_row.addStretch(1)
        layout.addLayout(backend_row)

        host_row = QHBoxLayout()
        host_row.addWidget(QLabel("Host:"))
        self.edit_host = QLineEdit()
        self.edit_host.setPlaceholderText(LLM_DEFAULT_HOST)
        host_row.addWidget(self.edit_host, 1)
        host_row.addWidget(QLabel("Port:"))
        self.spin_port = _NoScrollSpinBox()
        # 0 is shown as an empty field: the generic backend has no
        # default port, and the user must type one (D63). A single
        # space is the smallest special value that Qt will display;
        # an empty string disables the special text entirely.
        self.spin_port.setRange(0, 65535)
        self.spin_port.setSpecialValueText(" ")
        self.spin_port.setFixedWidth(90)
        host_row.addWidget(self.spin_port)
        layout.addLayout(host_row)

        token_row = QHBoxLayout()
        token_row.addWidget(QLabel("API token:"))
        self.edit_token = QLineEdit()
        self.edit_token.setEchoMode(QLineEdit.EchoMode.Password)
        self.edit_token.setPlaceholderText("(optional)")
        token_row.addWidget(self.edit_token, 1)
        layout.addLayout(token_row)

        limits_row = QHBoxLayout()
        limits_row.addWidget(QLabel("Timeout:"))
        self.spin_timeout = _NoScrollSpinBox()
        self.spin_timeout.setRange(1, 900)
        self.spin_timeout.setSuffix(" s")
        self.spin_timeout.setFixedWidth(90)
        limits_row.addWidget(self.spin_timeout)
        limits_row.addWidget(QLabel("Model TTL:"))
        self.spin_ttl = _NoScrollSpinBox()
        self.spin_ttl.setRange(0, 86400)
        self.spin_ttl.setSuffix(" s")
        self.spin_ttl.setFixedWidth(100)
        limits_row.addWidget(self.spin_ttl)
        limits_row.addStretch(1)
        layout.addLayout(limits_row)

        test_row = QHBoxLayout()
        self.btn_test = QPushButton("Test connection")
        self.btn_test.clicked.connect(
            lambda _checked=False: self.start_test_connection())
        test_row.addWidget(self.btn_test)
        self.lbl_test_status = QLabel("")
        self.lbl_test_status.setObjectName("dim")
        self.lbl_test_status.setWordWrap(True)
        test_row.addWidget(self.lbl_test_status, 1)
        layout.addLayout(test_row)

        self.lbl_lifecycle = QLabel("")
        self.lbl_lifecycle.setObjectName("dim")
        self.lbl_lifecycle.setWordWrap(True)
        layout.addWidget(self.lbl_lifecycle)

        return card

    def _build_model_card(self):
        card, layout = self._new_card("Model")
        self.model_card = card

        self.lbl_model_off_note = QLabel(MODEL_OFF_NOTE)
        self.lbl_model_off_note.setObjectName("dim")
        self.lbl_model_off_note.setWordWrap(True)
        layout.addWidget(self.lbl_model_off_note)

        model_row = QHBoxLayout()
        self.combo_model = NoScrollComboBox()
        self.combo_model.setMinimumWidth(240)
        self.combo_model.setToolTip(
            "The model id sent with every request. The list comes from the "
            "server; a stored id is kept when the server is offline.")
        model_row.addWidget(self.combo_model, 1)
        self.btn_refresh = QPushButton("Refresh")
        self.btn_refresh.clicked.connect(
            lambda _checked=False: self.start_refresh_models())
        model_row.addWidget(self.btn_refresh)
        layout.addLayout(model_row)

        self.lbl_model_status = QLabel("")
        self.lbl_model_status.setObjectName("dim")
        self.lbl_model_status.setWordWrap(True)
        layout.addWidget(self.lbl_model_status)

        self.check_think = QCheckBox("Disable thinking (send think: false)")
        self.check_think.setToolTip(
            "Sends think: false with every request for this model. Use it "
            "for a reasoning model whose answers are slow or noisy.")
        self.check_think.setVisible(False)
        layout.addWidget(self.check_think)

        sampling_heading = QLabel("Sampling profile")
        sampling_heading.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        layout.addWidget(sampling_heading)

        self.sampling_edits = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(4)
        for index, name in enumerate(LLM_PROFILE_FIELDS):
            cell = QHBoxLayout()
            cell.setSpacing(6)
            label = QLabel(SAMPLING_LABELS[name])
            label.setObjectName("dim")
            cell.addWidget(label)
            edit = QLineEdit()
            if name == LLM_PROFILE_MAX_TOKENS:
                edit.setPlaceholderText("mode default")
                edit.setToolTip(
                    "Maximum tokens per answer for this model. Ollama is "
                    "capped at 4096; a larger value is replaced by 4096.")
                # Wide enough for the full placeholder on Windows fonts
                # and at higher DPI scaling; 80 px clipped it to "mode d...".
                edit.setFixedWidth(max(
                    80, edit.fontMetrics().horizontalAdvance("mode default")
                    + 32))
            else:
                edit.setPlaceholderText("not sent")
                edit.setFixedWidth(80)
            edit.editingFinished.connect(self._save_sampling)
            self.sampling_edits[name] = edit
            cell.addWidget(edit)
            cell.addStretch(1)
            holder = QWidget()
            holder.setLayout(cell)
            cell.setContentsMargins(0, 0, 0, 0)
            grid.addWidget(holder, index // 2, index % 2)
        layout.addLayout(grid)

        note = QLabel(SAMPLING_NOTE)
        note.setObjectName("dim")
        note.setWordWrap(True)
        layout.addWidget(note)
        return card

    def _build_modes_card(self):
        card, layout = self._new_card("Modes")
        self.modes_card = card

        header = QHBoxLayout()
        hint = QLabel(
            "Built-in modes are read-only; duplicate one to change it. "
            "Markers and wrappers never reach ComfyUI.")
        hint.setObjectName("dim")
        hint.setWordWrap(True)
        header.addWidget(hint, 1)
        self.btn_new_mode = QPushButton("New mode")
        self.btn_new_mode.clicked.connect(
            lambda _checked=False: self.new_mode())
        header.addWidget(self.btn_new_mode)
        self.btn_import = QPushButton("Import…")
        self.btn_import.setObjectName("ghost")
        self.btn_import.clicked.connect(
            lambda _checked=False: self._on_import_clicked())
        header.addWidget(self.btn_import)
        layout.addLayout(header)

        self.modes_container = QWidget()
        self.modes_layout = QVBoxLayout(self.modes_container)
        self.modes_layout.setContentsMargins(0, 0, 0, 0)
        self.modes_layout.setSpacing(6)
        layout.addWidget(self.modes_container)

        self.lbl_modes_status = QLabel("")
        self.lbl_modes_status.setObjectName("dim")
        self.lbl_modes_status.setWordWrap(True)
        layout.addWidget(self.lbl_modes_status)
        return card

    # ------------------------------------------------------- startup --
    def _load_initial_values(self):
        data = self.llm_settings
        backend = data.get(LLM_SETTING_BACKEND) or LLM_DEFAULT_BACKEND
        index = self.combo_backend.findData(backend)
        self.combo_backend.setCurrentIndex(max(index, 0))

        self.check_enabled.setChecked(bool(data.get(LLM_SETTING_ENABLED)))
        self.edit_host.setText(data.get(LLM_SETTING_HOST) or "")
        default_port = LLM_BACKEND_DEFAULT_PORTS.get(backend)
        stored_port = data.get(LLM_SETTING_PORT)
        self.spin_port.setValue(
            int(stored_port) if stored_port is not None
            else int(default_port or 0))
        self.edit_token.setText(data.get(LLM_SETTING_TOKEN) or "")
        self.spin_timeout.setValue(
            int(data.get(LLM_SETTING_TIMEOUT) or LLM_DEFAULT_TIMEOUT))
        self.spin_ttl.setValue(
            int(data.get(LLM_SETTING_TTL)
                if data.get(LLM_SETTING_TTL) is not None
                else LLM_DEFAULT_TTL))

        stored_model = data.get(LLM_SETTING_MODEL) or ""
        if stored_model:
            self.combo_model.addItem(stored_model, stored_model)
        self._fill_sampling(
            sampling_profile(data, backend, stored_model,
                             mode_id=self._active_mode_id())
            if stored_model else {})

        self.check_enabled.toggled.connect(self._on_enabled_toggled)
        self.combo_backend.currentIndexChanged.connect(
            self._on_backend_changed)
        self.edit_host.editingFinished.connect(self._save_host)
        self.spin_port.valueChanged.connect(self._save_port)
        self.edit_token.editingFinished.connect(self._save_token)
        self.spin_timeout.valueChanged.connect(self._save_timeout)
        self.spin_ttl.valueChanged.connect(self._save_ttl)
        self.combo_model.currentIndexChanged.connect(self._on_model_changed)
        self.check_think.toggled.connect(self._on_think_toggled)

    def _active_mode_id(self):
        return self.llm_settings.get(LLM_SETTING_ACTIVE_MODE) or ""

    # ---------------------------------------------------- persistence --
    def _persist(self, changes):
        self.llm_settings = save_llm_settings(self.settings_path, changes)

    def _on_enabled_toggled(self, checked):
        self._persist({LLM_SETTING_ENABLED: bool(checked)})
        self._apply_enabled_state()
        self.enabled_changed.emit(bool(checked))

    def _on_backend_changed(self, _index):
        backend = self.combo_backend.currentData() or LLM_DEFAULT_BACKEND
        default_port = LLM_BACKEND_DEFAULT_PORTS.get(backend)
        # A model id is server-specific; clear it when the backend
        # changes instead of sending an LM Studio id to Ollama.
        self._persist({
            LLM_SETTING_BACKEND: backend,
            LLM_SETTING_PORT: (int(default_port)
                               if default_port is not None else None),
            LLM_SETTING_MODEL: "",
        })
        self.spin_port.setValue(int(default_port or 0))
        self.combo_model.blockSignals(True)
        self.combo_model.clear()
        self.combo_model.blockSignals(False)
        self._fill_sampling({})
        self._update_think_state()
        try:
            self._apply_capabilities(self._make_backend().capabilities)
        except Exception:
            self._apply_capabilities(LLMCapabilities())
        self._apply_enabled_state()
        self.lbl_test_status.setText(
            "Backend changed. Test the connection and choose a model.")
        self.lbl_model_status.setText("")

    def _save_host(self):
        self._persist({LLM_SETTING_HOST: self.edit_host.text().strip()})

    def _save_port(self, value):
        self._persist({LLM_SETTING_PORT: int(value) if int(value) else None})

    def _save_token(self):
        self._persist({LLM_SETTING_TOKEN: self.edit_token.text().strip()})

    def _save_timeout(self, value):
        self._persist({LLM_SETTING_TIMEOUT: int(value)})

    def _save_ttl(self, value):
        self._persist({LLM_SETTING_TTL: int(value)})

    def _connection_settings(self):
        return {
            LLM_SETTING_BACKEND: (self.combo_backend.currentData()
                                  or LLM_DEFAULT_BACKEND),
            LLM_SETTING_HOST: self.edit_host.text().strip() or LLM_DEFAULT_HOST,
            LLM_SETTING_PORT: self.spin_port.value() or None,
            LLM_SETTING_TOKEN: self.edit_token.text().strip(),
            LLM_SETTING_TIMEOUT: self.spin_timeout.value(),
            LLM_SETTING_TTL: self.spin_ttl.value(),
        }

    def _make_backend(self):
        return self._backend_factory(self._connection_settings())

    def _enabled(self):
        return self.check_enabled.isChecked()

    # ------------------------------------------------------ enabled --
    def _apply_enabled_state(self):
        on = self._enabled()
        self.lbl_off_note.setVisible(not on)
        self.lbl_model_off_note.setVisible(not on)
        self.model_card.setEnabled(on)
        self.modes_card.setEnabled(on)
        self.btn_test.setEnabled(on and not self._test_running)
        self.btn_refresh.setEnabled(on and not self._models_running)
        self.spin_ttl.setEnabled(on and self._supports_ttl)
        self.check_think.setEnabled(
            on and self._supports_think_switch and bool(self._selected_model()))
        self.btn_new_mode.setEnabled(on)
        self.btn_import.setEnabled(on)
        self._sync_page_height()

    def _apply_capabilities(self, capabilities):
        self._supports_ttl = bool(capabilities.supports_ttl)
        self._supports_think_switch = bool(capabilities.supports_think_switch)
        self.spin_ttl.setEnabled(self._enabled() and self._supports_ttl)
        if not self._supports_ttl:
            self.spin_ttl.setToolTip(
                "This server does not support a model TTL.")
        else:
            self.spin_ttl.setToolTip(
                "How long the model may stay loaded after a request.")
        self.check_think.setVisible(self._supports_think_switch)
        self.check_think.setEnabled(
            self._enabled() and self._supports_think_switch
            and bool(self._selected_model()))
        self._update_think_state()
        parts = []
        note = (capabilities.note or "").strip()
        if note:
            parts.append(note)
        if capabilities.can_unload:
            if capabilities.supports_ttl:
                parts.append(
                    "Generate in ComfyUI unloads the model first. Otherwise "
                    "it unloads itself after the TTL.")
            else:
                parts.append(
                    "Generate in ComfyUI unloads the model first.")
        elif capabilities.supports_ttl:
            parts.append(
                "This server cannot unload explicitly; only the TTL frees "
                "the model.")
        elif not note:
            parts.append(
                "This server cannot unload and has no TTL; it manages its "
                "own memory.")
        self.lbl_lifecycle.setText(" ".join(parts))

    # ------------------------------------------------------ sampling --
    def _fill_sampling(self, profile):
        for name, edit in self.sampling_edits.items():
            edit.setText(_format_number((profile or {}).get(name)))

    def _current_profile(self):
        return {name: _parse_number(edit.text(),
                                    integer=(name in ("top_k",
                                                      LLM_PROFILE_MAX_TOKENS)))
                for name, edit in self.sampling_edits.items()}

    def _selected_model(self):
        return self.combo_model.currentData() or ""

    def _save_sampling(self):
        model = self._selected_model()
        if not model:
            return
        backend = self.combo_backend.currentData() or LLM_DEFAULT_BACKEND
        profile = self._current_profile()
        requested = profile.get(LLM_PROFILE_MAX_TOKENS)
        limit = max_tokens_limit(backend)
        saved = save_sampling_profile(self.settings_path, backend, model,
                                      profile)
        self.llm_settings = load_llm_settings(self.settings_path)
        if LLM_PROFILE_MAX_TOKENS in self.sampling_edits:
            self.sampling_edits[LLM_PROFILE_MAX_TOKENS].setText(
                _format_number(saved.get(LLM_PROFILE_MAX_TOKENS)))
        if requested not in ("", None) and int(requested) > limit:
            self.lbl_model_status.setText(
                f"Max tokens for this backend is {limit}; saved {limit}.")

    def _on_model_changed(self, _index):
        model = self._selected_model()
        backend = self.combo_backend.currentData() or LLM_DEFAULT_BACKEND
        self._persist({LLM_SETTING_MODEL: model})
        if not model:
            self._fill_sampling({})
            self._update_think_state()
            return
        profile = ensure_sampling_profile(
            self.settings_path, backend, model,
            mode_id=self._active_mode_id(), settings=self.llm_settings)
        self.llm_settings = load_llm_settings(self.settings_path)
        self._fill_sampling(profile)
        self._update_think_state()

    def _update_think_state(self):
        """Shows the thinking switch for the current backend/model."""
        model = self._selected_model()
        backend = self.combo_backend.currentData() or LLM_DEFAULT_BACKEND
        visible = bool(self._supports_think_switch)
        self.check_think.setVisible(visible)
        enabled = visible and bool(model) and self._enabled()
        self.check_think.setEnabled(enabled)
        self.check_think.blockSignals(True)
        self.check_think.setChecked(
            bool(model) and think_disabled(
                self.llm_settings, backend, model))
        self.check_think.blockSignals(False)

    def _on_think_toggled(self, checked):
        model = self._selected_model()
        if not model or not self._supports_think_switch:
            return
        backend = self.combo_backend.currentData() or LLM_DEFAULT_BACKEND
        self.llm_settings = save_think_disabled(
            self.settings_path, backend, model, bool(checked))
        self.lbl_model_status.setText(
            "Thinking is off for this model." if checked
            else "Thinking follows the model's own default.")

    # ------------------------------------------------------ network --
    def _start_call(self, call, handler, done=None):
        thread = _CallThread(call, self)
        thread.done.connect(handler)
        if done is not None:
            thread.finished.connect(done)
        thread.finished.connect(lambda t=thread: self._threads.discard(t))
        thread.finished.connect(thread.deleteLater)
        self._threads.add(thread)
        thread.start()
        return thread

    # Test connection ---------------------------------------------------
    def _fetch_test(self):
        try:
            backend = self._make_backend()
            backend.timeout = min(int(getattr(backend, "timeout",
                                              LLM_DEFAULT_TIMEOUT) or
                                      LLM_DEFAULT_TIMEOUT), 10)
            result = backend.test_connection()
            caps = backend.capabilities
            return {"ok": True, "result": result,
                    "can_unload": bool(caps.can_unload),
                    "supports_ttl": bool(caps.supports_ttl),
                    "supports_think_switch":
                        bool(caps.supports_think_switch),
                    "note": caps.note}
        except LLMError as exc:
            return {"ok": False, "error": exc}
        except Exception as exc:  # noqa: BLE001 - never a traceback in UI
            return {"ok": False,
                    "error": LLMError("bad_response", detail=str(exc))}

    def start_test_connection(self):
        if not self._enabled() or self._test_running:
            return
        self._test_running = True
        self.btn_test.setEnabled(False)
        self.lbl_test_status.setText("Testing…")
        self._start_call(self._fetch_test, self._on_test_done,
                         self._on_test_finished)

    def _on_test_finished(self):
        self._test_running = False
        self.btn_test.setEnabled(self._enabled())

    def _on_test_done(self, result):
        self._apply_test_result(result)

    def _apply_test_result(self, result):
        if not result.get("ok"):
            exc = result.get("error")
            message = getattr(exc, "message", "The connection test failed.")
            hint = getattr(exc, "hint", "")
            self.lbl_test_status.setText(
                f"{message} {hint}".strip())
            return
        payload = result.get("result") or {}
        models = payload.get("models") if isinstance(payload, dict) else []
        models = models if isinstance(models, list) else []
        count = payload.get("count", len(models)) if isinstance(payload,
                                                                dict) else 0
        loaded = payload.get("loaded") if isinstance(payload, dict) else []
        loaded = loaded if isinstance(loaded, list) else []
        self._api_v1_available = (
            payload.get("api_v1")
            if isinstance(payload, dict) else None)
        capabilities = LLMCapabilities(
            can_list=True,
            can_unload=bool(result.get("can_unload", True)),
            supports_ttl=bool(result.get("supports_ttl", True)),
            supports_think_switch=bool(
                result.get("supports_think_switch", False)),
            sampling_fields=tuple(LLM_SAMPLING_FIELDS),
            note=str(result.get("note") or ""),
        )
        self._apply_capabilities(capabilities)
        text = f"Connected — {count} model(s) available."
        if loaded:
            text += f" {len(loaded)} loaded."
        self.lbl_test_status.setText(text)
        if models:
            self._apply_models_payload(models)

    # Model list --------------------------------------------------------
    def _fetch_models(self):
        try:
            backend = self._make_backend()
            models = backend.list_models()
            caps = backend.capabilities
            return {"ok": True, "models": models,
                    "can_unload": bool(caps.can_unload),
                    "supports_ttl": bool(caps.supports_ttl),
                    "supports_think_switch":
                        bool(caps.supports_think_switch),
                    "note": caps.note}
        except LLMError as exc:
            return {"ok": False, "error": exc}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False,
                    "error": LLMError("bad_response", detail=str(exc))}

    def start_refresh_models(self):
        if not self._enabled() or self._models_running:
            return
        self._models_running = True
        self.btn_refresh.setEnabled(False)
        self.lbl_model_status.setText("Loading models…")
        self._start_call(self._fetch_models, self._on_models_done,
                         self._on_models_finished)

    def _on_models_finished(self):
        self._models_running = False
        self.btn_refresh.setEnabled(self._enabled())

    def _on_models_done(self, result):
        self._apply_models_result(result)

    def _apply_models_result(self, result):
        if not result.get("ok"):
            exc = result.get("error")
            message = getattr(exc, "message", "The model list failed.")
            hint = getattr(exc, "hint", "")
            self.lbl_model_status.setText(
                f"{message} {hint}".strip()
                + (" The stored model is kept." if self._selected_model()
                   else ""))
            return
        models = result.get("models") or []
        self._apply_capabilities(LLMCapabilities(
            can_list=True,
            can_unload=bool(result.get("can_unload", True)),
            supports_ttl=bool(result.get("supports_ttl", True)),
            supports_think_switch=bool(
                result.get("supports_think_switch", False)),
            sampling_fields=tuple(LLM_SAMPLING_FIELDS),
            note=str(result.get("note") or ""),
        ))
        self._apply_models_payload(models)

    def _apply_models_payload(self, models):
        models = [str(model) for model in models if str(model).strip()]
        current = self._selected_model()
        self.combo_model.blockSignals(True)
        self.combo_model.clear()
        for model in models:
            self.combo_model.addItem(model, model)
        if current and current not in models:
            self.combo_model.insertItem(0, f"{current} (not listed)", current)
            self.combo_model.setCurrentIndex(0)
        elif current:
            self.combo_model.setCurrentIndex(self.combo_model.findData(current))
        else:
            self.combo_model.setCurrentIndex(-1)
        self.combo_model.blockSignals(False)
        self._update_think_state()
        self._apply_enabled_state()
        self.lbl_model_status.setText(
            f"{len(models)} model(s) available." if models
            else "The server reported no models.")

    # ---------------------------------------------------------- modes --
    def _clear_mode_rows(self):
        while self.modes_layout.count():
            item = self.modes_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self.rows = []

    def refresh_modes(self):
        problems = []
        self.modes = load_all_modes(self.data_dir, problems=problems)
        self._clear_mode_rows()
        active = resolve_active_mode(
            self.data_dir, self._active_mode_id(), modes=self.modes)
        active_id = active.get(LLM_MODE_ID) if active else ""
        for mode in self.modes:
            row = _ModeRow(mode, active=(mode.get(LLM_MODE_ID) == active_id))
            row.save_requested.connect(self._on_row_save)
            row.duplicate_requested.connect(self._on_row_duplicate)
            row.delete_requested.connect(self._on_row_delete)
            row.export_requested.connect(self._on_row_export)
            row.load_prompt_requested.connect(self._on_row_load_prompt)
            row.height_changed.connect(self._sync_modes_height)
            self.rows.append(row)
            self.modes_layout.addWidget(row)
        if self._expanded_mode_id:
            for row in self.rows:
                if row.mode_id == self._expanded_mode_id:
                    row.set_expanded(True)
                    break
        if problems:
            self.lbl_modes_status.setText(
                "Skipped: " + "; ".join(reason for _name, reason in problems))
        self._sync_modes_height()
        self.modes_changed.emit()

    def _sync_modes_height(self):
        if self.rows:
            self.modes_layout.activate()
            self.modes_container.setMinimumHeight(
                self.modes_layout.minimumSize().height())
        else:
            self.modes_container.setMinimumHeight(0)
        self.modes_card.layout().activate()
        self.modes_card.setMinimumHeight(
            self.modes_card.layout().minimumSize().height())
        self._sync_page_height()

    def _sync_page_height(self):
        """Same reason as S79: `QScrollArea(widgetResizable=True)` does
        not re-run its page sizing when a child's size hint changes, so
        the page is pinned to the height its layout needs."""
        layout = self._page.layout()
        if layout is None:
            return
        layout.activate()
        self._page.setMinimumHeight(layout.minimumSize().height())

    def _row_for(self, mode_id):
        for row in self.rows:
            if row.mode_id == mode_id:
                return row
        return None

    def _on_row_save(self, mode_id):
        row = self._row_for(mode_id)
        if row is not None:
            self.save_mode(row)

    def _on_row_duplicate(self, mode_id):
        self.duplicate_mode(mode_id)

    def _on_row_delete(self, mode_id):
        self.delete_mode(mode_id, ask=True)

    def _on_row_export(self, mode_id):
        mode = find_mode(self.modes, mode_id)
        if mode is None:
            return
        safe = "".join(c for c in mode.get(LLM_MODE_NAME, "mode")
                       if c not in '\\/:*?"<>|').strip() or "mode"
        path, _filter = QFileDialog.getSaveFileName(
            self, "Export mode", f"{safe}.json", "JSON files (*.json)")
        if path:
            self.export_mode_to(mode_id, path)

    def _on_row_load_prompt(self, mode_id):
        row = self._row_for(mode_id)
        if row is None or row.is_builtin:
            return
        path, _filter = QFileDialog.getOpenFileName(
            self, "Load system prompt", "", "Text files (*.txt);;All files (*)")
        if path:
            self.load_prompt_from(row, path)

    def _on_import_clicked(self):
        path, _filter = QFileDialog.getOpenFileName(
            self, "Import mode", "", "JSON files (*.json);;All files (*)")
        if path:
            self.import_mode_from(path)

    def save_mode(self, row, notify=True):
        try:
            saved = save_user_mode(self.data_dir, row.collect())
        except ModeError as exc:
            self._mode_error(exc, "Mode not saved", notify)
            return False
        self._expanded_mode_id = saved.get(LLM_MODE_ID)
        self.refresh_modes()
        self.lbl_modes_status.setText(
            f"Saved “{saved.get(LLM_MODE_NAME)}”.")
        return True

    def _mode_error(self, exc, title, notify):
        self.lbl_modes_status.setText(exc.message)
        if notify:
            themed_message_box.warning(self, title, exc.message)

    def _next_new_name(self):
        for index in range(1, 100):
            name = "New mode" if index == 1 else f"New mode {index}"
            if not name_problem(name, self.modes):
                return name
        return "New mode"

    def new_mode(self, notify=True):
        name = self._next_new_name()
        try:
            created = create_user_mode(self.data_dir, name)
        except ModeError as exc:
            self._mode_error(exc, "Mode not created", notify)
            return None
        self._expanded_mode_id = created.get(LLM_MODE_ID)
        self.refresh_modes()
        self.lbl_modes_status.setText(f"Created “{name}”.")
        return created

    def duplicate_mode(self, mode_id, notify=True):
        try:
            copy = duplicate_mode(self.data_dir, mode_id)
        except ModeError as exc:
            self._mode_error(exc, "Mode not duplicated", notify)
            return None
        self._expanded_mode_id = copy.get(LLM_MODE_ID)
        self.refresh_modes()
        self.lbl_modes_status.setText(
            f"Duplicated as “{copy.get(LLM_MODE_NAME)}”.")
        return copy

    def delete_mode(self, mode_id, ask=True, notify=True):
        row = self._row_for(mode_id)
        if row is None:
            return False
        if row.is_builtin:
            self._mode_error(ModeError("builtin"), "Mode not deleted", notify)
            return False
        if ask:
            answer = themed_message_box.question(
                self, "Delete mode",
                f"Delete “{row.mode.get(LLM_MODE_NAME)}”? This cannot be "
                "undone.")
            if answer != themed_message_box.QMessageBox.StandardButton.Yes:
                return False
        try:
            delete_user_mode(self.data_dir, mode_id)
        except ModeError as exc:
            self._mode_error(exc, "Mode not deleted", notify)
            return False
        was_active = (self._active_mode_id() == mode_id)
        if was_active:
            self._persist({LLM_SETTING_ACTIVE_MODE: ""})
        self._expanded_mode_id = None
        self.refresh_modes()
        self.lbl_modes_status.setText(
            "Mode deleted. The active mode fell back to the first built-in."
            if was_active else "Mode deleted.")
        return True

    def export_mode_to(self, mode_id, path, notify=True):
        mode = find_mode(self.modes, mode_id)
        if mode is None:
            self._mode_error(ModeError("not_found"), "Mode not exported", notify)
            return False
        try:
            export_mode(mode, path)
        except ModeError as exc:
            self._mode_error(exc, "Mode not exported", notify)
            return False
        self.lbl_modes_status.setText(f"Exported to {path}.")
        return True

    def import_mode_from(self, path, notify=True):
        active_before = self._active_mode_id()
        try:
            imported = import_mode(self.data_dir, path)
        except ModeError as exc:
            self._mode_error(exc, "Mode not imported", notify)
            return None
        # D42: an import is never activated automatically.
        if self._active_mode_id() != active_before:
            self._persist({LLM_SETTING_ACTIVE_MODE: active_before})
        self._expanded_mode_id = imported.get(LLM_MODE_ID)
        self.refresh_modes()
        self.lbl_modes_status.setText(
            f"Imported “{imported.get(LLM_MODE_NAME)}” (not activated).")
        return imported

    def load_prompt_from(self, row, path, notify=True):
        try:
            text = read_system_prompt_file(path)
        except ModeError as exc:
            self._mode_error(exc, "Prompt not loaded", notify)
            return False
        row.txt_prompt.setPlainText(text)
        row.set_expanded(True)
        self.lbl_modes_status.setText(
            f"Loaded the prompt from {os.path.basename(path)}. "
            "Save the mode to keep it.")
        return True

    # ---------------------------------------------------------- theme --
    def set_colors(self, colors):
        self.colors = colors or {}
