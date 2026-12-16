"""Session 79 (D55): the Settings page's "Prompt assembly" card.

The old Session 55 single combo is gone: the card is a live list of
wrapper rows (`PromptPairRow`), one per part of the Standard-template
prompt. Categories used by one row are not offered by the others. The
list writes itself into `settings[PROMPT_WRAPPERS_SETTING]` on every
edit and calls `on_change` (MainWindow's `_save_settings`), so the
Builder sees a new wrapper on its next Generate without a restart —
both use the same settings dict.

The legacy `multi_char_wrapper*` keys are only *displayed* through
`resolve_prompt_wrappers` (D48): opening the card writes nothing. The
first edit stores a `prompt_wrappers` list, which then wins over the
legacy keys exactly as the backend already does.
"""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from backend.constants import (
    LLM_SCOPES, PROMPT_WRAPPERS_SETTING,
)
from backend.file_manager import normalize_prompt_wrappers
from backend.prompt_builder import resolve_prompt_wrappers
from ui.widgets.prompt_pair_row import PromptPairRow

CARD_HINT = (
    "Optional pairs placed around one part of the Standard-template "
    "prompt. Each part can have one wrapper, and only non-empty text is "
    "wrapped. Custom templates are never affected.")
EMPTY_TEXT = "No wrappers — prompts are assembled exactly as before."


class PromptWrappersCard(QFrame):
    """One card listing every wrapper row, plus its empty state."""

    def __init__(self, settings, on_change=None, parent=None):
        super().__init__(parent)
        self.settings = settings if isinstance(settings, dict) else {}
        self._on_change = on_change
        self.rows = []
        self.setObjectName("Card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)

        heading = QLabel("Prompt assembly")
        heading.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        layout.addWidget(heading)

        hint = QLabel(CARD_HINT)
        hint.setObjectName("dim")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.rows_container = QWidget()
        self.rows_layout = QVBoxLayout(self.rows_container)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(6)
        layout.addWidget(self.rows_container)

        self.lbl_empty = QLabel(EMPTY_TEXT)
        self.lbl_empty.setObjectName("dim")
        self.lbl_empty.setWordWrap(True)
        layout.addWidget(self.lbl_empty)

        self.btn_add = QPushButton("Add wrapper")
        self.btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add.clicked.connect(lambda _checked=False: self.add_wrapper())
        add_row = QHBoxLayout()
        add_row.addWidget(self.btn_add)
        add_row.addStretch(1)
        layout.addLayout(add_row)

        for row_data in resolve_prompt_wrappers(self.settings):
            self._add_row(row_data)
        self._rebuild_scope_choices()
        self._refresh_state()

    # ------------------------------------------------------------ API --
    def add_wrapper(self):
        """Appends a row for the first unused category, or `None` when all
        six already have one. Blank rows are not persisted (S77 reader),
        so this only stores what is already filled in."""
        used = {row.scope() for row in self.rows}
        available = [scope for scope in LLM_SCOPES if scope not in used]
        if not available:
            return None
        row = self._add_row({"scope": available[0]})
        self._rebuild_scope_choices()
        self._refresh_state()
        self._save()
        return row

    def remove_row(self, row):
        if row not in self.rows:
            return
        self.rows.remove(row)
        self.rows_layout.removeWidget(row)
        row.setParent(None)
        row.deleteLater()
        self._rebuild_scope_choices()
        self._refresh_state()
        self._save()

    def collect_rows(self):
        """The normalized row list that goes into settings. Blank rows are
        dropped by the shared S77 reader, never by the card, so a row the
        user is still filling in stays visible."""
        return normalize_prompt_wrappers([row.values() for row in self.rows])

    # --------------------------------------------------------- layout --
    def _add_row(self, row_data):
        row = PromptPairRow(
            row_data.get("scope", LLM_SCOPES[0]),
            row_data.get("prefix", ""),
            row_data.get("suffix", ""),
            row_data.get("apply", ""),
            scopes=LLM_SCOPES,
        )
        row.changed.connect(lambda r=row: self._on_row_changed(r))
        row.remove_requested.connect(lambda r=row: self.remove_row(r))
        self.rows.append(row)
        self.rows_layout.addWidget(row)
        return row

    def _on_row_changed(self, _row):
        # A category change frees the old one for the other rows and
        # takes the new one away from them.
        self._rebuild_scope_choices()
        self._save()

    def _rebuild_scope_choices(self):
        for row in self.rows:
            used_elsewhere = {other.scope() for other in self.rows
                              if other is not row}
            row.set_available_scopes(
                [scope for scope in LLM_SCOPES if scope not in used_elsewhere])

    def _refresh_state(self):
        self.lbl_empty.setVisible(not self.rows)
        can_add = len(self.rows) < len(LLM_SCOPES)
        self.btn_add.setEnabled(can_add)
        self.btn_add.setToolTip(
            "" if can_add else
            "Every part of the prompt already has a wrapper.")
        self._update_height()

    def _update_height(self):
        """Pin the row area and the card to the height the current count
        needs.

        Qt's `QScrollArea(widgetResizable=True)` sizes its page once and
        does *not* re-run that sizing when a child's size hint changes,
        so the Settings page would keep its old height and squeeze the
        new rows into half-height lines (the Builder's dynamic slots have
        the same pre-existing quirk). An explicit minimum on the rows
        area and on the card makes the page's layout request carry the
        real height, which the scroll area then follows — growing *and*
        shrinking when rows are added or removed.
        """
        if self.rows:
            row_height = self.rows[0].sizeHint().height()
            spacing = self.rows_layout.spacing()
            needed = (len(self.rows) * row_height
                      + (len(self.rows) - 1) * spacing)
            self.rows_container.setMinimumHeight(needed)
        else:
            self.rows_container.setMinimumHeight(0)
        self.setMinimumHeight(self.layout().minimumSize().height())

    def _save(self):
        self.settings[PROMPT_WRAPPERS_SETTING] = self.collect_rows()
        if self._on_change is not None:
            self._on_change()

    def showEvent(self, event):
        """Recompute the pinned height once the current theme's fonts and
        paddings are in effect (the card is built before `apply_theme`)."""
        super().showEvent(event)
        self._update_height()
