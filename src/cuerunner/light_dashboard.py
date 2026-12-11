"""The Light Dashboard: what is on every DMX channel, live and auditioned.

A light cue sends numbers into the dark. Without somewhere to look, the only way to know
what a cue did was to look at the stage, which is no use when the stage is not there yet.

The Audition tab is why this exists: a light cue being auditioned puts its levels here
instead of sending them, so a cue can be checked during a show without touching the rig.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from cuerunner import theme

UNIVERSE_SIZE = 512
COLUMNS = 16  # channels across, so a universe is 32 rows of 16

DASHBOARD_QSS = theme.BASE_QSS + """
QTableWidget#levels { background: #16161a; border: 1px solid #2e2e36; border-radius: 8px; }
QTableWidget#levels::item { padding: 0; }
QLabel#dashNote { color: #8d8d99; }
QLabel#universeLabel { color: #c9c9d4; }
"""


def level_colour(level: int) -> QColor:
    """Dark where a channel is out, bright amber where it is full.

    Reading a grid of numbers is slow; reading a grid of brightness is not, which is the
    whole point of a dashboard during a show.
    """
    level = max(0, min(255, int(level)))
    if level == 0:
        return QColor("#15151a")
    fraction = level / 255
    return QColor(
        int(26 + fraction * 200),
        int(20 + fraction * 150),
        int(14 + fraction * 40),
    )


@dataclass
class Universe:
    """One node and universe, and what was last put on it."""

    protocol: str
    node: str
    number: int
    levels: dict[int, int] = field(default_factory=dict)

    @property
    def key(self) -> tuple[str, str, int]:
        return (self.protocol, self.node, self.number)

    @property
    def label(self) -> str:
        where = self.node or "broadcast"
        return f"{self.protocol.upper()} {where} — universe {self.number}"

    @property
    def lit(self) -> int:
        return sum(1 for level in self.levels.values() if level > 0)


class LightState:
    """What has been put on each universe, live and auditioned, kept apart.

    No Qt in here: the rules of what is lit can be tested without a window.
    """

    def __init__(self) -> None:
        self.live: dict[tuple, Universe] = {}
        self.auditioned: dict[tuple, Universe] = {}

    def _store(self, where: dict, protocol: str, node: str, number: int) -> Universe:
        key = (protocol, node, int(number))
        found = where.get(key)
        if found is None:
            found = Universe(protocol, node, int(number))
            where[key] = found
        return found

    def record(self, protocol: str, node: str, number: int, levels: dict,
               auditioned: bool = False) -> Universe:
        """Remember levels that went out, or that would have gone out in an audition."""
        where = self.auditioned if auditioned else self.live
        universe = self._store(where, protocol, node, number)
        for channel, level in levels.items():
            try:
                channel = int(channel)
                level = max(0, min(255, int(level)))
            except (TypeError, ValueError):
                continue
            if 1 <= channel <= UNIVERSE_SIZE:
                universe.levels[channel] = level
        return universe

    def universes(self, auditioned: bool = False) -> list[Universe]:
        where = self.auditioned if auditioned else self.live
        return sorted(where.values(), key=lambda u: (u.protocol, u.node, u.number))

    def clear(self, auditioned: bool | None = None) -> None:
        """Blank the levels. None clears both, which is what Panic means."""
        if auditioned is not True:
            self.live.clear()
        if auditioned is not False:
            self.auditioned.clear()


class _LevelGrid(QWidget):
    """One universe, 512 channels, 16 across."""

    def __init__(self) -> None:
        super().__init__()
        self.chooser = QComboBox()
        self.chooser.setMinimumWidth(300)
        self.chooser.currentIndexChanged.connect(self._redraw)
        self.summary = QLabel("Nothing yet")
        self.summary.setObjectName("universeLabel")

        self.grid = QTableWidget(UNIVERSE_SIZE // COLUMNS, COLUMNS)
        self.grid.setObjectName("levels")
        self.grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.grid.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.grid.setHorizontalHeaderLabels([str(n + 1) for n in range(COLUMNS)])
        self.grid.setVerticalHeaderLabels(
            [str(row * COLUMNS + 1) for row in range(UNIVERSE_SIZE // COLUMNS)])
        self.grid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.grid.horizontalHeader().setMinimumSectionSize(34)
        self.grid.horizontalHeader().setDefaultSectionSize(34)
        self.grid.verticalHeader().setDefaultSectionSize(22)
        for row in range(UNIVERSE_SIZE // COLUMNS):
            for column in range(COLUMNS):
                item = QTableWidgetItem("")
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.grid.setItem(row, column, item)

        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(QLabel("Universe"))
        top.addWidget(self.chooser)
        top.addWidget(self.summary, 1)
        header = QWidget()
        header.setLayout(top)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)
        layout.addWidget(header)
        layout.addWidget(self.grid, 1)
        self.universes: list[Universe] = []

    def show_universes(self, universes: list[Universe]) -> None:
        """Keep the chooser in step, holding on to whichever universe is being looked at."""
        self.universes = universes
        wanted = self.chooser.currentData()
        self.chooser.blockSignals(True)
        self.chooser.clear()
        for universe in universes:
            self.chooser.addItem(universe.label, universe.key)
        index = self.chooser.findData(wanted)
        self.chooser.setCurrentIndex(index if index >= 0 else 0)
        self.chooser.blockSignals(False)
        self._redraw()

    def _redraw(self) -> None:
        key = self.chooser.currentData()
        universe = next((u for u in self.universes if u.key == key), None)
        levels = universe.levels if universe is not None else {}
        for channel in range(1, UNIVERSE_SIZE + 1):
            row, column = divmod(channel - 1, COLUMNS)
            item = self.grid.item(row, column)
            level = int(levels.get(channel, 0))
            item.setText(str(level) if level else "")
            item.setBackground(level_colour(level))
            item.setForeground(QColor("#1a1205" if level > 150 else "#9a9aa6"))
        if universe is None:
            self.summary.setText("No light cues have run yet")
        else:
            lit = universe.lit
            self.summary.setText(
                f"{lit} channel{'' if lit == 1 else 's'} above zero"
                if lit else "All channels at zero")


class LightDashboard(QDialog):
    """Live on one tab, auditioned on the other."""

    def __init__(self, state: LightState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Light Dashboard")
        self.setStyleSheet(DASHBOARD_QSS)
        self.setMinimumSize(700, 460)
        self.resize(820, 640)
        self.state = state

        self.live = _LevelGrid()
        self.audition = _LevelGrid()
        self.tabs = QTabWidget()
        self.tabs.addTab(self.live, "Live")
        self.tabs.addTab(self.audition, "Audition")

        note = QLabel(
            "Live shows what has gone out to the rig. Audition shows what a light cue "
            "would have sent while being auditioned, with nothing leaving the machine.")
        note.setObjectName("dashNote")
        note.setWordWrap(True)

        clear = QPushButton("Clear Audition")
        clear.setObjectName("pageButton")
        clear.clicked.connect(self.clear_audition)
        close = QPushButton("Close")
        close.setObjectName("doneButton")
        close.setDefault(True)
        close.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        buttons.addWidget(clear)
        buttons.addStretch(1)
        buttons.addWidget(close)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)
        layout.addWidget(self.tabs, 1)
        layout.addWidget(note)
        layout.addLayout(buttons)
        self.refresh()

    def refresh(self) -> None:
        self.live.show_universes(self.state.universes(auditioned=False))
        self.audition.show_universes(self.state.universes(auditioned=True))

    def clear_audition(self) -> None:
        self.state.clear(auditioned=True)
        self.refresh()
        self.tabs.setCurrentWidget(self.audition)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt naming
        """Escape closes the window rather than panicking the show behind it."""
        if event.key() == Qt.Key.Key_Escape:
            self.accept()
            return
        super().keyPressEvent(event)
