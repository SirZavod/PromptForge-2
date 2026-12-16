"""Session 79 (D55): one compact `[Category ▾] [Prefix] [Suffix]` row.

The row is deliberately UI-only: it edits its own values in place and
reports `changed`; owning a list of rows, keeping categories unique and
writing them into settings stays with the card. The same widget is meant
to be reused by the mode editor's marker list in Session 80, which adds
the `Verify` checkbox (D49) and drops the `Apply` combo.

`Apply` exists only for the two character scopes (D46): `Multiple
characters` keeps the old S55 rule ("wrap only when 2+ characters are
selected"), `Always` wraps even a single character.
"""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QFrame, QHBoxLayout, QLineEdit, QPushButton,
)

from backend.constants import (
    LLM_APPLY_ALWAYS, LLM_APPLY_MULTIPLE, LLM_APPLY_SCOPES,
    LLM_DEFAULT_APPLY, LLM_SCOPE_LABELS, LLM_SCOPES,
)

APPLY_CHOICES = (
    (LLM_APPLY_MULTIPLE, "Multiple characters"),
    (LLM_APPLY_ALWAYS, "Always"),
)
APPLY_TOOLTIP = (
    "Multiple characters: wrap only when two or more characters are "
    "selected (the old behaviour). Always: wrap even a single character.")
VERIFY_TOOLTIP = (
    "Check that the text between this pair came back unchanged.")


class PromptPairRow(QFrame):
    """One category / prefix / suffix row, with optional Apply and Verify."""

    changed = pyqtSignal()
    remove_requested = pyqtSignal()

    def __init__(self, scope, prefix="", suffix="", apply="",
                 scopes=None, allow_apply=True, allow_verify=False,
                 verify=False, parent=None):
        super().__init__(parent)
        scope = scope if scope in LLM_SCOPES else LLM_SCOPES[0]

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.combo_scope = QComboBox()
        self.combo_scope.setMinimumWidth(150)
        self.combo_scope.setToolTip("Which part of the prompt this pair wraps.")
        self._fill_scopes(scopes or LLM_SCOPES, scope)
        layout.addWidget(self.combo_scope)

        self.edit_prefix = QLineEdit(prefix or "")
        self.edit_prefix.setPlaceholderText("Prefix")
        layout.addWidget(self.edit_prefix, 1)

        self.edit_suffix = QLineEdit(suffix or "")
        self.edit_suffix.setPlaceholderText("Suffix")
        layout.addWidget(self.edit_suffix, 1)

        self.combo_apply = None
        if allow_apply:
            self.combo_apply = QComboBox()
            self.combo_apply.setMinimumWidth(150)
            self.combo_apply.setToolTip(APPLY_TOOLTIP)
            for value, label in APPLY_CHOICES:
                self.combo_apply.addItem(label, value)
            wanted = (apply if apply in (LLM_APPLY_ALWAYS, LLM_APPLY_MULTIPLE)
                      else LLM_DEFAULT_APPLY)
            index = self.combo_apply.findData(wanted)
            self.combo_apply.setCurrentIndex(index if index >= 0 else 0)
            layout.addWidget(self.combo_apply)

        self.check_verify = None
        if allow_verify:
            self.check_verify = QCheckBox("Verify")
            self.check_verify.setToolTip(VERIFY_TOOLTIP)
            self.check_verify.setChecked(bool(verify))
            layout.addWidget(self.check_verify)

        self.btn_remove = QPushButton("✕")
        self.btn_remove.setObjectName("ghost")
        self.btn_remove.setFixedWidth(34)
        self.btn_remove.setToolTip("Remove this row.")
        self.btn_remove.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self.btn_remove)

        # Connected only after the initial population, so construction
        # never looks like a user edit.
        self.combo_scope.currentIndexChanged.connect(self._on_scope_changed)
        self.edit_prefix.editingFinished.connect(self.changed)
        self.edit_suffix.editingFinished.connect(self.changed)
        if self.combo_apply is not None:
            self.combo_apply.currentIndexChanged.connect(self._on_apply_changed)
        if self.check_verify is not None:
            self.check_verify.toggled.connect(self._on_verify_toggled)
        self.btn_remove.clicked.connect(
            lambda _checked=False: self.remove_requested.emit())

        self._update_apply_visibility()

    # ------------------------------------------------------------ data --
    def scope(self):
        return self.combo_scope.currentData() or LLM_SCOPES[0]

    def apply_value(self):
        """`always` / `multiple` on the two character scopes, else `""`."""
        if self.combo_apply is None or self.scope() not in LLM_APPLY_SCOPES:
            return ""
        return self.combo_apply.currentData()

    def verify_value(self):
        if self.check_verify is None:
            return False
        return self.check_verify.isChecked()

    def values(self):
        """This row as a settings record (`verify` only when the checkbox
        exists, so a wrapper row never grows a marker-only key)."""
        row = {"scope": self.scope(),
               "prefix": self.edit_prefix.text(),
               "suffix": self.edit_suffix.text()}
        apply_value = self.apply_value()
        if apply_value:
            row["apply"] = apply_value
        if self.check_verify is not None:
            row["verify"] = self.check_verify.isChecked()
        return row

    # ----------------------------------------------------- categories --
    def available_scopes(self):
        return [self.combo_scope.itemData(i)
                for i in range(self.combo_scope.count())]

    def set_available_scopes(self, scopes):
        """Rebuilds the category list, keeping the current selection even
        when the caller's list does not mention it (that would only mean
        two rows already share a scope, which the card prevents)."""
        current = self.scope()
        values = [scope for scope in scopes if scope in LLM_SCOPES]
        if current not in values:
            values.insert(0, current)
        self.combo_scope.blockSignals(True)
        self.combo_scope.clear()
        for scope in values:
            self.combo_scope.addItem(LLM_SCOPE_LABELS.get(scope, scope), scope)
        index = self.combo_scope.findData(current)
        self.combo_scope.setCurrentIndex(index if index >= 0 else 0)
        self.combo_scope.blockSignals(False)

    def _fill_scopes(self, scopes, selected):
        values = [scope for scope in scopes if scope in LLM_SCOPES]
        if selected not in values:
            values.insert(0, selected)
        for scope in values:
            self.combo_scope.addItem(LLM_SCOPE_LABELS.get(scope, scope), scope)
        index = self.combo_scope.findData(selected)
        self.combo_scope.setCurrentIndex(index if index >= 0 else 0)

    # ---------------------------------------------------------- slots --
    def _on_scope_changed(self, _index):
        self._update_apply_visibility()
        self.changed.emit()

    def _on_apply_changed(self, _index):
        self.changed.emit()

    def _on_verify_toggled(self, _checked):
        self.changed.emit()

    def _update_apply_visibility(self):
        if self.combo_apply is not None:
            self.combo_apply.setVisible(self.scope() in LLM_APPLY_SCOPES)
