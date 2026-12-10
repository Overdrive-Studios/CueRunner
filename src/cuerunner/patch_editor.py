"""The audio output patch editor.

A patch is what carries audio from a cue's outputs to the outputs of a sound card. This is
where that journey is laid out: how many cue outputs there are and what they are called,
what effects sit on each one, how they are routed to the device's outputs, and what
happens on the way out.

Laid out as QLab lays it out: name, cue output count and device across the top, then three
tabs - Cue Outputs, Patch Routing, Device Outputs - with a way to copy settings from
another patch at the bottom left and Done at the bottom right.
"""

from __future__ import annotations

import copy

from PySide6.QtCore import QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFontMetrics, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMenu, QPushButton, QScrollArea, QSpinBox, QTabWidget,
    QStyledItemDelegate, QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout,
    QWidget,
)

from cuerunner import fx, theme
from cuerunner.model import MAX_PATCH_OUTPUTS, AudioPatch, routing_grid

SYSTEM_OUTPUT = "System output"  # what QLab calls using whatever the machine is set to

# Mute and solo have to read at a glance across 128 outputs, so they get their own colours
# rather than the faint checked state a plain tool button has.
EDITOR_QSS = theme.BASE_QSS + """
QToolButton#patchMute, QToolButton#patchSolo {
    background: #3a3a40; color: #c8c8d0; border: 1px solid #4a4a50; border-radius: 3px;
    padding: 2px 0; font-size: 11px; font-weight: 600;
}
QToolButton#patchMute:hover, QToolButton#patchSolo:hover { background: #4a4a52; }
QToolButton#patchMute:checked { background: #b03a3a; border-color: #c24a4a; color: #ffffff; }
QToolButton#patchSolo:checked { background: #c8a02a; border-color: #d8b03a; color: #1a1a1a; }
QTableWidget#patchList::item:selected {
    background: #1e3358; color: #ffffff;
}
QPushButton#effectChip {
    background: #35506b; border: 1px solid #456a8d; border-radius: 10px;
    padding: 2px 10px; font-size: 11px; color: #e8f0f8;
}
QPushButton#effectChip:hover { background: #4a3030; border-color: #7a4040; }
"""
MIN_DB = -60.0  # below this a crosspoint is off, as in the Levels tab
UNDO_DEPTH = 50
GROUPS = [("1 channel", 1), ("2 channels", 2)]
CELL = 30  # one crossing in the routing grid, square
HEADER_DEPTH = 92  # room for the device output names written up the page
ROW_HEADER = 130  # the cue output names down the side
EDIT_WIDTH = 96  # the Edit button's column in the patch list
MAX_GRID_WIDTH = 940  # past this the grid scrolls rather than growing
MAX_GRID_HEIGHT = 420


def db_text(gain: float) -> str:
    """A crosspoint's level written the way it is shown: a number of dB, or a dash for off."""
    if gain <= 0:
        return "—"
    db = fx.gain_to_db(gain)
    if db <= MIN_DB:
        return "—"
    return f"{db:+.1f}"


def read_db(text: str) -> float | None:
    """Turn what was typed into a crosspoint into a gain, or None if it made no sense."""
    text = text.strip()
    if not text or text in ("—", "-", "off", "Off", "OFF"):
        return 0.0
    try:
        db = float(text.replace("dB", "").replace("db", "").strip())
    except ValueError:
        return None
    if db <= MIN_DB:
        return 0.0
    return fx.db_to_gain(min(db, 12.0))


class _EffectsRow(QWidget):
    """One output's row: its effects, and the menus for adding one and for grouping."""

    changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._effects: list = []
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)

        self.add = QComboBox()
        self.add.setFixedWidth(150)
        self.add.addItem("Add effect...", "")
        for spec in fx.EFFECT_LIST:
            self.add.addItem(spec.label, spec.kind)
        self.add.currentIndexChanged.connect(self._add_chosen)
        row.addWidget(self.add)

        self.group = QComboBox()
        self.group.setFixedWidth(110)
        for label, value in GROUPS:
            self.group.addItem(label, value)
        self.group.currentIndexChanged.connect(lambda _: self.changed.emit())
        self.group.setToolTip(
            "Some effects only work on a pair of channels. Grouping an output with the one "
            "below gives them a pair. It changes nothing else about the patch."
        )
        row.addWidget(self.group)

        self.chips = QHBoxLayout()
        self.chips.setSpacing(4)
        row.addLayout(self.chips, 1)
        row.addStretch(0)

    def set_effects(self, effects: list, group: int) -> None:
        self._effects = [dict(e) for e in (effects or [])]
        self.group.blockSignals(True)
        self.group.setCurrentIndex(1 if int(group or 1) == 2 else 0)
        self.group.blockSignals(False)
        self._draw_chips()

    def effects(self) -> list:
        return [dict(e) for e in self._effects]

    def group_width(self) -> int:
        return int(self.group.currentData() or 1)

    def _add_chosen(self, index: int) -> None:
        kind = self.add.currentData()
        self.add.blockSignals(True)
        self.add.setCurrentIndex(0)
        self.add.blockSignals(False)
        if not kind:
            return
        self._effects.append(fx.new_effect(kind))
        self._draw_chips()
        self.changed.emit()

    def _draw_chips(self) -> None:
        while self.chips.count():
            item = self.chips.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()  # not setParent(None): that makes it a window of its own
                widget.deleteLater()
        for index, effect in enumerate(self._effects):
            chip = QPushButton(fx.effect_label(str(effect.get("kind", ""))))
            chip.setObjectName("effectChip")
            chip.setToolTip(fx.describe(effect) + "\nClick to take it off this output.")
            chip.clicked.connect(lambda _=False, i=index: self._drop(i))
            self.chips.addWidget(chip)
        self.chips.addStretch(1)

    def _drop(self, index: int) -> None:
        if 0 <= index < len(self._effects):
            del self._effects[index]
            self._draw_chips()
            self.changed.emit()


class _OutputList(QScrollArea):
    """The Cue Outputs and Device Outputs tabs: a row per output, each with its effects.

    The two tabs are the same thing but for the name field, which only cue outputs have:
    QLab takes the device's own names for the device outputs and does not let you change
    them, so neither do we.
    """

    changed = Signal()

    def __init__(self, named: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.named = named
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._body = QWidget()
        self._grid = QGridLayout(self._body)
        self._grid.setContentsMargins(12, 10, 12, 10)
        self._grid.setHorizontalSpacing(10)
        self._grid.setVerticalSpacing(6)
        self.setWidget(self._body)
        self._names: list[QLineEdit] = []
        self._rows: list[_EffectsRow] = []

    def build(self, count: int, names: list, effects: list, groups: list) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self._names = []
        self._rows = []
        for index in range(count):
            number = QLabel(str(index + 1))
            number.setFixedWidth(28)
            number.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._grid.addWidget(number, index, 0)

            column = 1
            if self.named:
                field = QLineEdit(str(names[index]) if index < len(names) else "")
                field.setPlaceholderText(str(index + 1))
                field.setFixedWidth(160)
                field.setToolTip("What this output is called under the faders in the Levels tab.")
                field.editingFinished.connect(self.changed.emit)
                self._names.append(field)
                self._grid.addWidget(field, index, column)
                column += 1

            row = _EffectsRow()
            row.set_effects(effects[index] if index < len(effects) else [],
                            groups[index] if index < len(groups) else 1)
            row.changed.connect(self.changed.emit)
            self._rows.append(row)
            self._grid.addWidget(row, index, column)
        self._grid.setRowStretch(count, 1)
        self._grid.setColumnStretch(2 if self.named else 1, 1)

    def names(self) -> list[str]:
        return [field.text() for field in self._names]

    def effects(self) -> list:
        return [row.effects() for row in self._rows]

    def groups(self) -> list[int]:
        return [row.group_width() for row in self._rows]


class _RotatedHeader(QHeaderView):
    """Device output labels written up the page, the way a routing grid shows them."""

    def __init__(self, parent=None) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        # The minimum comes first: a header with text sets its own floor from the style,
        # and asking for narrower columns than that was quietly ignored. The grid was then
        # measured at the size it asked for while being drawn wider, so the last few device
        # outputs fell off the right-hand edge.
        self.setMinimumSectionSize(CELL)
        self.setDefaultSectionSize(CELL)
        self.setHighlightSections(False)
        self.setSectionsClickable(False)
        self.hovered = -1

    def sizeHint(self):  # noqa: N802 - Qt naming
        """As deep as the longest output name needs, and no deeper.

        A fixed depth left a big empty block in the corner where the two headers meet.
        """
        size = super().sizeHint()
        model = self.model()
        longest = 0
        if model is not None:
            metrics = QFontMetrics(self.font())
            for index in range(model.columnCount()):
                text = str(model.headerData(index, Qt.Orientation.Horizontal) or "")
                longest = max(longest, metrics.horizontalAdvance(text))
        size.setHeight(max(44, min(longest + 16, HEADER_DEPTH)))
        return size

    def paintSection(self, painter, rect, index) -> None:  # noqa: N802 - Qt naming
        painter.save()
        lit = index == self.hovered
        painter.fillRect(rect, QColor("#34343a") if lit else QColor("#26262b"))
        painter.setPen(QColor("#3d3d44"))
        painter.drawLine(rect.topRight(), rect.bottomRight())
        painter.setPen(QColor("#e8e8ee") if lit else QColor("#a8a8b2"))
        font = painter.font()
        font.setPointSize(9)
        painter.setFont(font)
        painter.translate(rect.center())
        painter.rotate(-90)
        text = self.model().headerData(index, Qt.Orientation.Horizontal) or ""
        painter.drawText(QRect(-rect.height() // 2, -rect.width() // 2,
                               rect.height() - 6, rect.width()),
                         int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                         str(text))
        painter.restore()


class _CrosspointDelegate(QStyledItemDelegate):
    """One crossing of the grid: a dot when it is connected, nothing when it is not.

    Routing apps show a connection as a mark you can take in at a glance rather than a
    number, so that is what a crossing looks like here. A level other than 0 dB is written
    inside the dot, because a patch can do more than connect and disconnect.
    """

    def __init__(self, grid, parent=None) -> None:
        super().__init__(parent)
        self._grid = grid

    def paint(self, painter, option, index) -> None:
        painter.save()
        painter.setRenderHint(painter.RenderHint.Antialiasing, True)
        row, column = index.row(), index.column()
        lit = row == self._grid.hover_row or column == self._grid.hover_column
        banded = (row // 4 + column // 4) % 2 == 1
        if lit:
            colour = QColor("#2f2f36")
        else:
            colour = QColor("#232329") if banded else QColor("#1e1e22")
        painter.fillRect(option.rect, colour)
        painter.setPen(QColor("#33333a"))
        painter.drawLine(option.rect.topRight(), option.rect.bottomRight())
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())
        if (column + 1) % 4 == 0:  # a heavier line every four, to count across by
            painter.setPen(QColor("#4a4a54"))
            painter.drawLine(option.rect.topRight(), option.rect.bottomRight())
        if (row + 1) % 4 == 0:
            painter.setPen(QColor("#4a4a54"))
            painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())

        gain = self._grid.gain_at(row, column)
        if gain > 0:
            db = fx.gain_to_db(gain)
            centre = option.rect.center()
            radius = min(option.rect.width(), option.rect.height()) / 2 - 3
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#3bb34a") if abs(db) < 0.05 else QColor("#2f7fd0"))
            painter.drawEllipse(centre, radius, radius)
            if abs(db) >= 0.05:
                painter.setPen(QColor("#ffffff"))
                font = painter.font()
                font.setPointSize(7)
                painter.setFont(font)
                painter.drawText(option.rect, int(Qt.AlignmentFlag.AlignCenter),
                                 f"{db:+.0f}")
        painter.restore()

    def sizeHint(self, option, index):  # noqa: N802 - Qt naming
        return QSize(CELL, CELL)


class _RoutingGrid(QTableWidget):
    """Cue outputs down the side, device outputs across the top, connections in between.

    Click a crossing to connect or disconnect it. The row and column under the pointer
    light up, so it stays clear what is being connected to what across a wide grid.
    """

    changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._gains: list[list[float]] = []
        self.row_header_width = ROW_HEADER
        self.header_depth = HEADER_DEPTH
        self.hover_row = -1
        self.hover_column = -1
        self.setHorizontalHeader(_RotatedHeader(self))
        self.setItemDelegate(_CrosspointDelegate(self, self))
        self.setShowGrid(False)
        self.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.verticalHeader().setDefaultSectionSize(CELL)
        self.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.verticalHeader().setMinimumWidth(40)
        self.verticalHeader().setMaximumWidth(ROW_HEADER)
        self.verticalHeader().setHighlightSections(False)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.cellClicked.connect(self._toggle)

    def fit(self) -> None:
        """Make the grid exactly as big as it needs to be, up to what there is room for.

        A stereo patch is a two by two grid. Stretched across a whole panel it looked lost
        in a sea of empty space, so the grid is sized to its own contents. Measured from
        the headers rather than from the cell size, because a header is as tall as its
        longest name and that is not something to guess at.
        """
        edge = self.frameWidth() * 2 + 4
        wide = self.row_header_width + self.columnCount() * CELL + edge
        tall = self.header_depth + self.rowCount() * CELL + edge
        fits = wide <= MAX_GRID_WIDTH and tall <= MAX_GRID_HEIGHT
        off = Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        needed = Qt.ScrollBarPolicy.ScrollBarAsNeeded
        # With everything in view there is nothing to scroll, and a scrollbar that appears
        # anyway steals the width of the last column and cuts it in half.
        self.setHorizontalScrollBarPolicy(off if fits else needed)
        self.setVerticalScrollBarPolicy(off if fits else needed)
        if not fits:
            wide = min(wide + self.verticalScrollBar().sizeHint().width(), MAX_GRID_WIDTH)
            tall = min(tall + self.horizontalScrollBar().sizeHint().height(), MAX_GRID_HEIGHT)
        self.setFixedSize(wide, tall)

    def set_gains(self, gains: list[list[float]], rows: list[str], columns: list[str]) -> None:
        self._gains = [list(row) for row in gains]
        self.setRowCount(len(rows))
        self.setColumnCount(len(columns))
        self.setVerticalHeaderLabels(rows)
        self.setHorizontalHeaderLabels(columns)
        header = self.verticalHeader()
        widest = max((QFontMetrics(header.font()).horizontalAdvance(name) for name in rows),
                     default=0)
        # Kept rather than read back: a width just set is not reported until Qt lays out,
        # and fitting the grid to a stale width clipped the last columns off.
        self.row_header_width = max(40, min(widest + 18, ROW_HEADER))
        self.header_depth = self.horizontalHeader().sizeHint().height()
        header.setFixedWidth(self.row_header_width)
        self.horizontalHeader().setFixedHeight(self.header_depth)
        for row in range(len(rows)):
            for column in range(len(columns)):
                if self.item(row, column) is None:
                    self.setItem(row, column, QTableWidgetItem())
        self.viewport().update()

    def gains(self) -> list[list[float]]:
        return [list(row) for row in self._gains]

    def gain_at(self, row: int, column: int) -> float:
        try:
            return float(self._gains[row][column])
        except (IndexError, TypeError, ValueError):
            return 0.0

    def set_gain(self, row: int, column: int, gain: float) -> None:
        while len(self._gains) <= row:
            self._gains.append([])
        while len(self._gains[row]) <= column:
            self._gains[row].append(0.0)
        self._gains[row][column] = max(0.0, float(gain))
        self.viewport().update()
        self.changed.emit()

    def _toggle(self, row: int, column: int) -> None:
        self.set_gain(row, column, 0.0 if self.gain_at(row, column) > 0 else 1.0)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt naming
        index = self.indexAt(event.position().toPoint())
        row, column = index.row(), index.column()
        if (row, column) != (self.hover_row, self.hover_column):
            self.hover_row, self.hover_column = row, column
            self.horizontalHeader().hovered = column
            self.horizontalHeader().viewport().update()
            self.viewport().update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt naming
        self.hover_row = self.hover_column = -1
        self.horizontalHeader().hovered = -1
        self.horizontalHeader().viewport().update()
        self.viewport().update()
        super().leaveEvent(event)


class _RoutingTab(QWidget):
    """The Patch Routing tab: a crossing grid, with the patch level and the device mutes."""

    changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        body = QVBoxLayout(self)
        body.setContentsMargins(12, 10, 12, 10)
        body.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(QLabel("Patch level"))
        self.level = QDoubleSpinBox()
        self.level.setRange(MIN_DB, 12.0)
        self.level.setDecimals(1)
        self.level.setSingleStep(0.5)
        self.level.setSuffix(" dB")
        self.level.setFixedWidth(100)
        self.level.setToolTip("Everything this patch sends out, up or down together.")
        self.level.valueChanged.connect(lambda _: self.changed.emit())
        top.addWidget(self.level)
        top.addSpacing(16)
        top.addWidget(QLabel("Crossing level"))
        self.crosspoint = QDoubleSpinBox()
        self.crosspoint.setRange(MIN_DB, 12.0)
        self.crosspoint.setDecimals(1)
        self.crosspoint.setSingleStep(0.5)
        self.crosspoint.setSuffix(" dB")
        self.crosspoint.setFixedWidth(100)
        self.crosspoint.setEnabled(False)
        self.crosspoint.setSpecialValueText("\u2014")
        self.crosspoint.setToolTip("The level of the crossing you last clicked.")
        self.crosspoint.valueChanged.connect(self._crosspoint_changed)
        top.addWidget(self.crosspoint)
        top.addStretch(1)
        self.hint = QLabel("Cue outputs down the side, device outputs across the top. "
                           "Click a crossing to connect it, right-click to set its level.")
        self.hint.setObjectName("hint")
        self.hint.setWordWrap(True)
        top.addWidget(self.hint, 1)
        body.addLayout(top)

        self.grid = _RoutingGrid()
        self.grid.changed.connect(self.changed.emit)
        self.grid.cellClicked.connect(self._chose)
        self.grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self._right_clicked)
        body.addWidget(self.grid, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

        # Mute and solo per device output, one pair per column and the same width, scrolling
        # with the grid: at 128 outputs a plain row of buttons lines up with nothing.
        self.mutes = QScrollArea()
        self.mutes.setFrameShape(QFrame.Shape.NoFrame)
        self.mutes.setFixedHeight(44)
        self.mutes.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.mutes.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._mute_body = QWidget()
        self._mute_row = QHBoxLayout(self._mute_body)
        self._mute_row.setContentsMargins(0, 1, 0, 1)
        self._mute_row.setSpacing(0)
        self.mutes.setWidget(self._mute_body)
        strip = QHBoxLayout()
        strip.setContentsMargins(0, 0, 0, 0)
        strip.setSpacing(0)
        self._mute_label = QLabel("Mute\nSolo")
        self._mute_label.setObjectName("hint")
        self._mute_label.setFixedWidth(ROW_HEADER)
        strip.addWidget(self._mute_label)
        strip.addWidget(self.mutes)
        strip.addStretch(1)
        body.addLayout(strip)
        body.addStretch(1)
        self.grid.horizontalScrollBar().valueChanged.connect(
            self.mutes.horizontalScrollBar().setValue)

        self._filling = False
        self._chosen = (-1, -1)
        self._mute_buttons: list[QToolButton] = []
        self._solo_buttons: list[QToolButton] = []

    def build(self, patch: AudioPatch) -> None:
        self._filling = True
        rows = [patch.cue_label(i) for i in range(patch.outputs())]
        columns = [f"Output {i + 1}" for i in range(patch.device_outputs())]
        self.grid.set_gains(routing_grid(patch), rows, columns)
        self.grid.fit()
        # Again once Qt has laid the headers out, when their real sizes are known.
        QTimer.singleShot(0, self.grid.fit)
        self.level.blockSignals(True)
        self.level.setValue(fx.gain_to_db(patch.level) if patch.level > 0 else MIN_DB)
        self.level.blockSignals(False)
        self._build_mutes(patch)
        self._mute_label.setFixedWidth(
            self.grid.row_header_width + self.grid.frameWidth() * 2)
        self._chosen = (-1, -1)
        self.crosspoint.setEnabled(False)
        self._filling = False

    def _chose(self, row: int, column: int) -> None:
        self._chosen = (row, column)
        gain = self.grid.gain_at(row, column)
        self._filling = True
        self.crosspoint.setEnabled(True)
        self.crosspoint.setValue(fx.gain_to_db(gain) if gain > 0 else MIN_DB)
        self._filling = False

    def _crosspoint_changed(self, value: float) -> None:
        if self._filling or self._chosen == (-1, -1):
            return
        row, column = self._chosen
        self.grid.set_gain(row, column, 0.0 if value <= MIN_DB else fx.db_to_gain(value))

    def _right_clicked(self, point) -> None:
        index = self.grid.indexAt(point)
        if index.row() < 0:
            return
        self._chose(index.row(), index.column())
        self.crosspoint.setFocus()
        self.crosspoint.selectAll()

    def _build_mutes(self, patch: AudioPatch) -> None:
        while self._mute_row.count():
            item = self._mute_row.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self._mute_buttons = []
        self._solo_buttons = []
        for index in range(patch.device_outputs()):
            cell = QWidget()
            stack = QVBoxLayout(cell)
            stack.setContentsMargins(0, 0, 1, 0)
            stack.setSpacing(1)
            cell.setFixedWidth(CELL)
            for label, store, kept in (("M", self._mute_buttons, patch.device_mutes),
                                       ("S", self._solo_buttons, patch.device_solos)):
                button = QToolButton()
                button.setObjectName("patchMute" if label == "M" else "patchSolo")
                button.setText(label)
                button.setCheckable(True)
                button.setFixedHeight(19)
                button.setChecked(bool(kept[index]) if index < len(kept) else False)
                button.setToolTip(
                    f"{'Mute' if label == 'M' else 'Solo'} device output {index + 1}")
                button.toggled.connect(lambda _=False: self.changed.emit())
                store.append(button)
                stack.addWidget(button)
            self._mute_row.addWidget(cell)
        self._mute_body.adjustSize()
        self.mutes.setFixedWidth(min(patch.device_outputs() * CELL + 2, 900))

    def crosspoints(self) -> list[list[float]]:
        return self.grid.gains()

    def patch_level(self) -> float:
        value = self.level.value()
        return 0.0 if value <= MIN_DB else fx.db_to_gain(value)

    def device_mutes(self) -> list[bool]:
        return [button.isChecked() for button in self._mute_buttons]

    def device_solos(self) -> list[bool]:
        return [button.isChecked() for button in self._solo_buttons]


class PatchEditor(QDialog):
    """Edit one audio output patch. The patch is only changed when Done is pressed."""

    def __init__(self, patch: AudioPatch, devices: list[tuple[str, str]],
                 others: list[AudioPatch] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Audio Output Patch")
        self.setStyleSheet(EDITOR_QSS)
        self.setMinimumSize(900, 560)
        self.resize(1000, 620)
        self._patch = copy.deepcopy(patch)
        self._others = [p for p in (others or []) if p is not patch]
        self._undo: list[AudioPatch] = []
        self._redo: list[AudioPatch] = []
        self._loading = False

        body = QVBoxLayout(self)
        body.setContentsMargins(16, 14, 16, 14)
        body.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(QLabel("Patch name"))
        self.name = QLineEdit(self._patch.name)
        self.name.setFixedWidth(220)
        self.name.editingFinished.connect(self._collect)
        top.addWidget(self.name)
        top.addSpacing(12)
        top.addWidget(QLabel("Cue outputs"))
        self.outputs = QSpinBox()
        self.outputs.setRange(1, MAX_PATCH_OUTPUTS)
        self.outputs.setValue(self._patch.outputs())
        self.outputs.setFixedWidth(80)
        self.outputs.setToolTip(
            "How many outputs cues have through this patch, from 1 to 128.\n"
            "Fewer is less work for the machine, so keep it as low as the design allows."
        )
        self.outputs.valueChanged.connect(self._outputs_changed)
        top.addWidget(self.outputs)
        top.addSpacing(12)
        top.addWidget(QLabel("Audio device"))
        self.device = QComboBox()
        self.device.setFixedWidth(280)
        self.device.addItem(SYSTEM_OUTPUT, "")
        for label, value in devices:
            self.device.addItem(label, value)
        self._keep_missing(self._patch.device)
        self.device.setCurrentIndex(max(0, self.device.findData(self._patch.device)))
        self.device.currentIndexChanged.connect(self._device_changed)
        top.addWidget(self.device)
        top.addStretch(1)
        body.addLayout(top)

        self.warning = QLabel("")
        self.warning.setObjectName("alert")
        self.warning.hide()
        body.addWidget(self.warning)

        self.tabs = QTabWidget()
        self.cue_tab = _OutputList(named=True)
        self.routing_tab = _RoutingTab()
        self.device_tab = _OutputList(named=False)
        for widget, title in ((self.cue_tab, "Cue Outputs"),
                              (self.routing_tab, "Patch Routing"),
                              (self.device_tab, "Device Outputs")):
            widget.changed.connect(self._collect)
            self.tabs.addTab(widget, title)
        body.addWidget(self.tabs, 1)

        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        self.copy_from = QPushButton("Set from other patch or defaults...")
        self.copy_from.setMenu(self._copy_menu())
        bottom.addWidget(self.copy_from)
        bottom.addStretch(1)
        self.cancel = QPushButton("Cancel")
        self.cancel.clicked.connect(self.reject)
        bottom.addWidget(self.cancel)
        done = QPushButton("Done")
        done.setDefault(True)
        done.clicked.connect(self.accept)
        bottom.addWidget(done)
        body.addLayout(bottom)

        QShortcut(QKeySequence(QKeySequence.StandardKey.Undo), self).activated.connect(self.undo)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Redo), self).activated.connect(self.redo)
        self._load()

    # --- the patch ------------------------------------------------------
    def patch(self) -> AudioPatch:
        """The edited patch. Only worth reading once Done has been pressed."""
        return self._patch

    def _keep_missing(self, name: str) -> None:
        """Show a device that is not here, as QLab does, rather than silently dropping it."""
        if name and self.device.findData(name) < 0:
            self.device.addItem(f"{name} (not connected)", name)

    def _load(self) -> None:
        """Draw the whole editor from the patch."""
        self._loading = True
        patch = self._patch
        self.name.setText(patch.name)
        self.outputs.blockSignals(True)
        self.outputs.setValue(patch.outputs())
        self.outputs.blockSignals(False)
        self.cue_tab.build(patch.outputs(), patch.cue_names, patch.cue_effects, patch.cue_groups)
        self.device_tab.build(patch.device_outputs(), [], patch.device_effects,
                              patch.device_groups)
        self.routing_tab.build(patch)
        self._show_warning()
        self._loading = False

    def _collect(self) -> None:
        """Take what the editor shows and put it back on the patch."""
        if self._loading:
            return
        self._remember()
        patch = self._patch
        patch.name = self.name.text().strip() or patch.name
        patch.device = self.device.currentData() or ""
        patch.cue_outputs = self.outputs.value()
        patch.cue_names = self.cue_tab.names()
        patch.cue_effects = self.cue_tab.effects()
        patch.cue_groups = self.cue_tab.groups()
        patch.device_effects = self.device_tab.effects()
        patch.device_groups = self.device_tab.groups()
        patch.routing = self.routing_tab.crosspoints()
        patch.level = self.routing_tab.patch_level()
        patch.device_mutes = self.routing_tab.device_mutes()
        patch.device_solos = self.routing_tab.device_solos()
        self._show_warning()

    def _outputs_changed(self, _value: int) -> None:
        self._collect()
        self._load()  # the routing matrix and the cue output list both change shape

    def _device_changed(self, _index: int) -> None:
        self._collect()
        self._show_warning()

    def set_device_outputs(self, count: int) -> None:
        """How many outputs the chosen device has, told to us from outside."""
        self._patch.channels = max(1, min(int(count), MAX_PATCH_OUTPUTS))
        self._load()

    def _show_warning(self) -> None:
        text = ""
        if not self.device.currentData() and self.device.currentIndex() < 0:
            text = "No audio output device selected."
        elif "(not connected)" in self.device.currentText():
            text = "Audio output device missing."
        elif self._patch.device_outputs() < 1:
            text = "Audio device has no outputs."
        self.warning.setText(text)
        self.warning.setVisible(bool(text))

    # --- copying --------------------------------------------------------
    def _copy_menu(self) -> QMenu:
        """Set a tab, or the lot, from another patch or from the defaults."""
        menu = QMenu(self)
        for source, label in [(None, "Defaults")] + [(p, p.name) for p in self._others]:
            sub = menu.addMenu(label)
            for part, title in (("cue", "Cue Outputs"), ("routing", "Patch Routing"),
                                ("device", "Device Outputs"), ("all", "Everything")):
                action = QAction(title, sub)
                action.triggered.connect(
                    lambda _=False, s=source, p=part: self._copy_from(s, p))
                sub.addAction(action)
        return menu

    def _copy_from(self, source: AudioPatch | None, part: str) -> None:
        self._remember()
        blank = AudioPatch()
        source = source or blank
        patch = self._patch
        if part in ("cue", "all"):
            patch.cue_names = list(source.cue_names)
            patch.cue_effects = copy.deepcopy(source.cue_effects)
            patch.cue_groups = list(source.cue_groups)
            if source is not blank:
                patch.cue_outputs = source.outputs()
        if part in ("routing", "all"):
            patch.routing = copy.deepcopy(source.routing) if source is not blank else []
            patch.level = source.level
            patch.device_mutes = list(source.device_mutes)
            patch.device_solos = list(source.device_solos)
        if part in ("device", "all"):
            patch.device_effects = copy.deepcopy(source.device_effects)
            patch.device_groups = list(source.device_groups)
        self._load()

    # --- undo -----------------------------------------------------------
    def _remember(self) -> None:
        self._undo.append(copy.deepcopy(self._patch))
        del self._undo[:-UNDO_DEPTH]
        self._redo.clear()

    def undo(self) -> None:
        if not self._undo:
            return
        self._redo.append(copy.deepcopy(self._patch))
        self._patch = self._undo.pop()
        self._load()

    def redo(self) -> None:
        if not self._redo:
            return
        self._undo.append(copy.deepcopy(self._patch))
        self._patch = self._redo.pop()
        self._load()


class AudioOutputsDialog(QDialog):
    """The list of audio output patches, as Workspace Settings shows it.

    A row per patch with its name, device and cue output count, any warning it carries,
    and an Edit button that opens the patch editor on it.
    """

    COLUMNS = ["Name", "Device", "Cue outputs", "", ""]

    def __init__(self, patches: list[AudioPatch], devices: list[tuple[str, str]],
                 outputs_of=None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Audio Outputs")
        self.setStyleSheet(EDITOR_QSS)
        self.setMinimumSize(760, 360)
        self.resize(860, 420)
        self._patches = [copy.deepcopy(p) for p in patches] or [AudioPatch()]
        self._devices = list(devices)
        self._outputs_of = outputs_of  # how many outputs a device has, asked of the caller

        body = QVBoxLayout(self)
        body.setContentsMargins(16, 14, 16, 14)
        body.setSpacing(10)
        caption = QLabel("Cues choose one of these on their I/O tab.")
        caption.setObjectName("hint")
        body.addWidget(caption)

        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setObjectName("patchList")
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.doubleClicked.connect(lambda index: self.edit_patch(index.row()))
        body.addWidget(self.table, 1)

        row = QHBoxLayout()
        row.setSpacing(8)
        for label, slot in (("Add", self.add_patch), ("Duplicate", self.duplicate_patch),
                            ("Remove", self.remove_patch), ("Move up", lambda: self.move(-1)),
                            ("Move down", lambda: self.move(1))):
            button = QPushButton(label)
            button.clicked.connect(slot)
            row.addWidget(button)
        row.addStretch(1)
        done = QPushButton("Done")
        done.setDefault(True)
        done.clicked.connect(self.accept)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        row.addWidget(done)
        body.addLayout(row)
        self._fill()

    def patches(self) -> list[AudioPatch]:
        return self._patches

    def _device_label(self, patch: AudioPatch) -> str:
        if not patch.device:
            return SYSTEM_OUTPUT
        for label, value in self._devices:
            if value == patch.device:
                return label
        return f"{patch.device} (not connected)"

    def _fill(self) -> None:
        chosen = self.table.currentRow()
        self.table.setRowCount(0)
        names = [value for _, value in self._devices]
        for index, patch in enumerate(self._patches):
            self.table.insertRow(index)
            self.table.setItem(index, 0, QTableWidgetItem(patch.name))
            self.table.setItem(index, 1, QTableWidgetItem(self._device_label(patch)))
            count = QTableWidgetItem(f"{patch.outputs()} → {patch.device_outputs()}")
            count.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            count.setToolTip("Cue outputs into the patch, device outputs out of it.")
            self.table.setItem(index, 2, count)
            warning = QTableWidgetItem(patch.warning(names if names else None))
            warning.setForeground(Qt.GlobalColor.red)
            self.table.setItem(index, 3, warning)
            edit = QPushButton("Edit\u2026")
            edit.setMinimumWidth(EDIT_WIDTH - 12)
            edit.clicked.connect(lambda _=False, i=index: self.edit_patch(i))
            self.table.setCellWidget(index, 4, edit)
        self.table.resizeColumnsToContents()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        # Buttons are wider on a Mac than the measured text, so the column is set rather
        # than measured: the Edit button came out reading "dit" on one.
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(4, EDIT_WIDTH)
        self.table.setColumnWidth(0, max(self.table.columnWidth(0), 150))
        self.table.setColumnWidth(2, max(self.table.columnWidth(2), 110))
        self.table.setColumnWidth(3, max(self.table.columnWidth(3), 180))
        if self._patches:
            self.table.selectRow(min(max(chosen, 0), len(self._patches) - 1))

    def edit_patch(self, index: int) -> None:
        if not 0 <= index < len(self._patches):
            return
        patch = self._patches[index]
        editor = PatchEditor(patch, self._devices, self._patches, self)
        if self._outputs_of is not None:
            try:
                editor.set_device_outputs(self._outputs_of(patch.device))
            except Exception:
                pass
        if editor.exec() == QDialog.DialogCode.Accepted:
            self._patches[index] = editor.patch()
            self._fill()

    def add_patch(self) -> None:
        self._patches.append(AudioPatch(name=f"Patch {len(self._patches) + 1}"))
        self._fill()
        self.table.selectRow(len(self._patches) - 1)

    def duplicate_patch(self) -> None:
        row = self.table.currentRow()
        if not 0 <= row < len(self._patches):
            return
        copied = copy.deepcopy(self._patches[row])
        copied.name = f"{copied.name} copy"
        self._patches.insert(row + 1, copied)
        self._fill()
        self.table.selectRow(row + 1)

    def remove_patch(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self._patches) and len(self._patches) > 1:
            del self._patches[row]  # a show always keeps at least one patch
            self._fill()

    def move(self, step: int) -> None:
        row = self.table.currentRow()
        target = row + step
        if 0 <= row < len(self._patches) and 0 <= target < len(self._patches):
            self._patches[row], self._patches[target] = self._patches[target], self._patches[row]
            self._fill()
            self.table.selectRow(target)
