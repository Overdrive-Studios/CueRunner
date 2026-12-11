"""The OSC dictionary window: every message CueRunner answers to, in one list.

Printed in the manual is no use at the desk. This is searchable, and every row can be
copied straight into whatever is sending the messages.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from cuerunner import osc_dict, theme

DICTIONARY_QSS = theme.BASE_QSS + """
QTableWidget#dictionary { background: #16161a; border: 1px solid #2e2e36; border-radius: 8px; }
QTableWidget#dictionary::item { padding: 5px 8px; }
QLabel#dictNote { color: #8d8d99; }
"""


class OscDictionary(QDialog):
    """Every message in the dictionary, with a box to search it."""

    def __init__(self, port: int = 53000, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("OSC Dictionary")
        self.setStyleSheet(DICTIONARY_QSS)
        self.setMinimumSize(620, 420)
        self.resize(720, 560)
        self.rows = osc_dict.entries()

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search the dictionary")
        self.search.textChanged.connect(self._filter)

        self.table = QTableWidget(0, 2)
        self.table.setObjectName("dictionary")
        self.table.setHorizontalHeaderLabels(["Message", "What it does"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch)
        self._fill(self.rows)

        note = QLabel(
            f"Send these to this machine on port {port}, over UDP. Replace "
            "{number} with a cue number, or use selected, playhead or * instead."
        )
        note.setObjectName("dictNote")
        note.setWordWrap(True)

        copy = QPushButton("Copy message")
        copy.setObjectName("pageButton")
        copy.clicked.connect(self.copy_selected)
        close = QPushButton("Close")
        close.setObjectName("doneButton")
        close.setDefault(True)
        close.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        buttons.addWidget(copy)
        buttons.addStretch(1)
        buttons.addWidget(close)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        layout.addWidget(self.search)
        layout.addWidget(self.table, 1)
        layout.addWidget(note)
        layout.addLayout(buttons)

    def _fill(self, rows: list[tuple[str, str]]) -> None:
        self.table.setRowCount(len(rows))
        for index, (address, what) in enumerate(rows):
            self.table.setItem(index, 0, QTableWidgetItem(address))
            self.table.setItem(index, 1, QTableWidgetItem(what))

    def _filter(self, text: str) -> None:
        text = text.strip().lower()
        if not text:
            self._fill(self.rows)
            return
        self._fill([row for row in self.rows
                    if text in row[0].lower() or text in row[1].lower()])

    def copy_selected(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            return
        item = self.table.item(row, 0)
        if item is not None:
            QGuiApplication.clipboard().setText(item.text())

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt naming
        """Escape closes the window rather than panicking the show behind it."""
        if event.key() == Qt.Key.Key_Escape:
            self.accept()
            return
        super().keyPressEvent(event)
