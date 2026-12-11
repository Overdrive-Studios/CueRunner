"""The Controls page of Settings: Keyboard, Workspace MIDI and OSC.

Three tabs, three ways of saying the same fifteen things. The page edits a copy and hands
it back when Settings is closed with Done, so Cancel really does cancel.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QKeySequenceEdit,
    QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea, QSpinBox, QTabWidget,
    QVBoxLayout, QWidget,
)

from cuerunner import controls as model
from cuerunner.controls import Controls

FIELD_WIDTH = 150
BYTE_WIDTH = 72
LABEL_WIDTH = 210
NOTE_WIDTH = 170

CONTROLS_QSS = """
QLabel#controlNote { color: #8d8d99; font-size: 11px; }
QLabel#controlLabel { color: #c9c9d4; }
QLabel#fixedKey { color: #8d8d99; }
QPushButton#clearKey {
    background: transparent; border: none; color: #7a7a86;
    font-size: 15px; padding: 0; margin: 0;
}
QPushButton#clearKey:hover { color: #e06c6c; }
QPushButton#captureButton { padding: 3px 12px; }
QPushButton#captureButton[listening="true"] { background: #4c8dff; color: #ffffff; }
QFrame#groupRule { background: #2e2e36; }
"""


def _label(text: str, width: int = LABEL_WIDTH) -> QLabel:
    label = QLabel(text)
    label.setObjectName("controlLabel")
    label.setFixedWidth(width)
    label.setWordWrap(True)
    label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return label


def _note(text: str, width: int = NOTE_WIDTH) -> QLabel:
    label = QLabel(text)
    label.setObjectName("controlNote")
    label.setWordWrap(True)
    label.setFixedWidth(width)
    label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
    # A wrapped label in a grid is given the height of one line unless it asks for more,
    # which cut the last line off every note on the page.
    label.setMinimumHeight(label.heightForWidth(width))
    return label


def _scroller(body: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setWidget(body)
    return area


# --- Keyboard ---------------------------------------------------------

class _KeyRow(QWidget):
    """One editable shortcut: the key, a button to clear it, and what it does."""

    def __init__(self, command: str, label: str, key: str,
                 on_change: Callable[[str, str], None]) -> None:
        super().__init__()
        self.command = command
        self._on_change = on_change
        self.edit = QKeySequenceEdit(QKeySequence(key))
        self.edit.setFixedWidth(FIELD_WIDTH)
        self.edit.setMaximumSequenceLength(1)
        self.edit.keySequenceChanged.connect(self._changed)
        self.clear = QPushButton("⊗")
        self.clear.setObjectName("clearKey")
        self.clear.setFixedWidth(20)
        self.clear.setToolTip(f"Remove the shortcut for {label}")
        self.clear.clicked.connect(self.edit.clear)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 3, 0, 3)
        row.setSpacing(8)
        row.addWidget(self.edit)
        row.addWidget(self.clear)
        name = QLabel(label)
        name.setObjectName("controlLabel")
        row.addWidget(name, 1)

    def _changed(self, sequence: QKeySequence) -> None:
        self._on_change(self.command, sequence.toString(QKeySequence.SequenceFormat.PortableText))


class KeyboardTab(QWidget):
    """QLab's editable shortcuts, playback on the left and editing on the right."""

    def __init__(self, controls: Controls) -> None:
        super().__init__()
        self.controls = controls
        self.rows: dict[str, _KeyRow] = {}

        body = QWidget()
        grid = QGridLayout(body)
        grid.setContentsMargins(20, 18, 20, 18)
        grid.setHorizontalSpacing(30)
        grid.setVerticalSpacing(2)
        for index, (command, label, _) in enumerate(model.PLAYBACK_SHORTCUTS):
            grid.addWidget(self._row(command, label), index, 0)
        for index, (command, label, _) in enumerate(model.EDITING_SHORTCUTS):
            grid.addWidget(self._row(command, label), index, 1)

        star = _note(
            "When the workspace is set to always audition, GO and Preview Selected "
            "behave the same way as the Audition shortcuts beside them.", 320)
        grid.addWidget(star, len(model.PLAYBACK_SHORTCUTS), 0)

        fixed = QWidget()
        fixed_rows = QVBoxLayout(fixed)
        fixed_rows.setContentsMargins(0, 14, 0, 0)
        fixed_rows.setSpacing(4)
        for key, what in (("Single Escape", "Panic All"), ("Double Escape", "Hard Stop All")):
            line = QHBoxLayout()
            line.setSpacing(10)
            name = QLabel(key)
            name.setObjectName("fixedKey")
            name.setFixedWidth(FIELD_WIDTH)
            name.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            line.addWidget(name)
            line.addWidget(QLabel("—"))
            value = QLabel(what)
            value.setObjectName("fixedKey")
            line.addWidget(value, 1)
            holder = QWidget()
            holder.setLayout(line)
            fixed_rows.addWidget(holder)
        fixed_rows.addWidget(_note(
            "Escape cannot be changed. In an emergency anyone who knows QLab can stop "
            "the show from this machine.", 420))
        grid.addWidget(fixed, len(model.PLAYBACK_SHORTCUTS) + 1, 0, 1, 2)
        grid.setRowStretch(len(model.PLAYBACK_SHORTCUTS) + 2, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(_scroller(body))

    def _row(self, command: str, label: str) -> _KeyRow:
        row = _KeyRow(command, label, self.controls.key_for(command), self._set)
        self.rows[command] = row
        return row

    def _set(self, command: str, key: str) -> None:
        self.controls.set_key(command, key)


# --- Workspace MIDI ---------------------------------------------------

class MidiTab(QWidget):
    """The MIDI channel, Show Control, and a voice message per command."""

    def __init__(self, controls: Controls, capture: Callable | None = None) -> None:
        super().__init__()
        self.controls = controls
        self._capture = capture
        self._listening: QPushButton | None = None
        self.types: dict[str, QComboBox] = {}
        self.byte1: dict[str, QLineEdit] = {}
        self.byte2: dict[str, QLineEdit] = {}

        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        self.channel = QComboBox()
        self.channel.addItem("Any", 0)
        for number in range(1, 17):
            self.channel.addItem(str(number), number)
        self.channel.setCurrentIndex(max(0, self.channel.findData(controls.midi_channel)))
        self.channel.setFixedWidth(120)
        self.channel.currentIndexChanged.connect(
            lambda: setattr(self.controls, "midi_channel", self.channel.currentData()))
        layout.addWidget(self._top_row(
            "Workspace MIDI Channel:", self.channel,
            "The workspace listens on this channel for the controls below. A cue's own "
            "MIDI trigger can follow this channel or use one of its own."))

        self.use_msc = QCheckBox("Use MIDI Show Control")
        self.use_msc.setChecked(controls.use_msc)
        self.use_msc.toggled.connect(lambda on: setattr(self.controls, "use_msc", bool(on)))
        self.device_id = QSpinBox()
        self.device_id.setRange(0, 127)
        self.device_id.setValue(controls.msc_device_id)
        self.device_id.setFixedWidth(80)
        self.device_id.valueChanged.connect(
            lambda value: setattr(self.controls, "msc_device_id", int(value)))
        msc = QHBoxLayout()
        msc.setSpacing(10)
        msc.addWidget(self.use_msc)
        msc.addWidget(QLabel("Device ID:"))
        msc.addWidget(self.device_id)
        msc.addWidget(_note(
            "MSC messages sent to this device ID, and to 127, the all-call. Commands: "
            "GO, STOP, RESUME, LOAD, ALL_OFF, STANDBY ±, SEQUENCE ± and RESET.", 420), 1)
        holder = QWidget()
        holder.setLayout(msc)
        layout.addWidget(holder)

        self.use_voice = QCheckBox('Use "Musical" MIDI Voice Messages')
        self.use_voice.setChecked(controls.use_voice)
        self.use_voice.toggled.connect(self._voice_toggled)
        layout.addWidget(self.use_voice)

        self.table = QWidget()
        grid = QGridLayout(self.table)
        grid.setContentsMargins(0, 6, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(3)
        for column, title in ((1, "Message Type"), (2, "Byte 1"), (3, "Byte 2")):
            head = QLabel(title)
            head.setObjectName("controlNote")
            head.setAlignment(Qt.AlignmentFlag.AlignCenter)
            grid.addWidget(head, 0, column)
        for index, (command, label) in enumerate(model.COMMANDS):
            self._command_row(grid, index + 1, command, label)
        grid.addWidget(_note(
            "These messages will be received by the main workspace window."),
            1, 5, model.WORKSPACE_COMMANDS, 1)
        grid.addWidget(_note(
            "These messages will be received by every cue, list and cart in the workspace."),
            model.WORKSPACE_COMMANDS + 1, 5,
            len(model.COMMANDS) - model.WORKSPACE_COMMANDS, 1)
        grid.setColumnStretch(5, 1)
        layout.addWidget(self.table)
        layout.addStretch(1)

        self._voice_toggled(controls.use_voice)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(_scroller(body))

    def _top_row(self, title: str, control: QWidget, note: str) -> QWidget:
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(QLabel(title))
        row.addWidget(control)
        row.addWidget(_note(note, 420), 1)
        holder = QWidget()
        holder.setLayout(row)
        return holder

    def _command_row(self, grid: QGridLayout, row: int, command: str, label: str) -> None:
        grid.addWidget(_label(label), row, 0)
        kind = QComboBox()
        for value, text in model.MIDI_TYPES:
            kind.addItem(text, value)
        spec = self.controls.voice_for(command)
        kind.setCurrentIndex(max(0, kind.findData(spec[0])))
        kind.setFixedWidth(FIELD_WIDTH)
        byte1 = QLineEdit(spec[1])
        byte1.setFixedWidth(BYTE_WIDTH)
        byte1.setAlignment(Qt.AlignmentFlag.AlignCenter)
        byte2 = QLineEdit(spec[2])
        byte2.setFixedWidth(BYTE_WIDTH)
        byte2.setAlignment(Qt.AlignmentFlag.AlignCenter)
        byte2.setPlaceholderText("any")
        for widget in (kind, byte1, byte2):
            widget.setToolTip(
                "Byte 1 is the note, program or control number. Byte 2 is the velocity or "
                "value: a number, a range such as >64, or any.")
        kind.currentIndexChanged.connect(lambda _, c=command: self._store(c))
        byte1.editingFinished.connect(lambda c=command: self._store(c))
        byte2.editingFinished.connect(lambda c=command: self._store(c))
        capture = QPushButton("Capture")
        capture.setObjectName("captureButton")
        capture.clicked.connect(lambda _, c=command: self._start_capture(c))
        grid.addWidget(kind, row, 1)
        grid.addWidget(byte1, row, 2)
        grid.addWidget(byte2, row, 3)
        grid.addWidget(capture, row, 4)
        self.types[command] = kind
        self.byte1[command] = byte1
        self.byte2[command] = byte2

    def _voice_toggled(self, on: bool) -> None:
        self.controls.use_voice = bool(on)
        self.table.setEnabled(bool(on))

    def _store(self, command: str) -> None:
        kind = self.types[command].currentData() or ""
        byte1 = self.byte1[command].text().strip()
        byte2 = self.byte2[command].text().strip()
        for field, value in ((self.byte1[command], byte1), (self.byte2[command], byte2)):
            if value and not model.valid_byte(value):
                field.setText("")
                QMessageBox.information(
                    self, "MIDI control",
                    "A byte is a number from 0 to 127, a range such as >64 or <32, or the "
                    "word any.")
                return
        self.controls.set_voice(command, kind, byte1, byte2)

    def _start_capture(self, command: str) -> None:
        """Listen for the next message on the workspace channel and use it for this command."""
        if self._capture is None:
            QMessageBox.information(
                self, "Capture",
                "Open a MIDI input first, from Control › Listen for MIDI, and then "
                "press Capture again.")
            return
        self.show_captured(command, None)  # arm the button
        self._capture(lambda parts, c=command: self.show_captured(c, parts))

    def show_captured(self, command: str, parts) -> None:
        """Fill a row in from a captured message. parts is (type, byte 1, byte 2), or None to arm."""
        # A message captured into a row is a message meant to be used, so the switch
        # goes on either way: arming the row, and filling it in.
        self.use_voice.setChecked(True)
        if parts is None:
            return
        kind, byte1, byte2 = parts
        self.types[command].setCurrentIndex(max(0, self.types[command].findData(kind)))
        self.byte1[command].setText(str(byte1))
        self.byte2[command].setText("" if kind == "program_change" else str(byte2))
        self._store(command)


# --- OSC --------------------------------------------------------------

class OscTab(QWidget):
    """An OSC address per command, for a device that cannot send from QLab's dictionary."""

    def __init__(self, controls: Controls, capture: Callable | None = None,
                 actions: dict | None = None) -> None:
        super().__init__()
        self.controls = controls
        self._capture = capture
        self.fields: dict[str, QLineEdit] = {}
        actions = actions or {}

        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)
        layout.addWidget(_note(
            "CueRunner answers to its own OSC dictionary as well as the custom messages "
            "below. The messages below are only needed for a device that cannot send "
            "messages from that dictionary.", 620))

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        for title, key in (("OSC Access →", "osc_access"),
                           ("OSC dictionary →", "osc_dictionary")):
            button = QPushButton(title)
            button.setObjectName("pageButton")
            if key in actions:
                button.clicked.connect(actions[key])
            else:
                button.setEnabled(False)
            buttons.addWidget(button)
        buttons.addStretch(1)
        holder = QWidget()
        holder.setLayout(buttons)
        layout.addWidget(holder)

        table = QWidget()
        grid = QGridLayout(table)
        grid.setContentsMargins(0, 6, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(3)
        for index, (command, label) in enumerate(model.COMMANDS):
            grid.addWidget(_label(label), index, 0)
            field = QLineEdit(controls.osc_for(command))
            field.setMinimumWidth(320)
            field.editingFinished.connect(lambda c=command: self._store(c))
            capture = QPushButton("Capture")
            capture.setObjectName("captureButton")
            capture.clicked.connect(lambda _, c=command: self._start_capture(c))
            grid.addWidget(field, index, 1)
            grid.addWidget(capture, index, 2)
            self.fields[command] = field
        grid.addWidget(_note(
            "These messages will be received by the main workspace window."),
            0, 3, model.WORKSPACE_COMMANDS, 1)
        grid.addWidget(_note(
            "These messages will be received by every cue, list and cart in the workspace."),
            model.WORKSPACE_COMMANDS, 3,
            len(model.COMMANDS) - model.WORKSPACE_COMMANDS, 1)
        grid.setColumnStretch(1, 1)
        layout.addWidget(table)
        layout.addStretch(1)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(_scroller(body))

    def _store(self, command: str) -> None:
        self.controls.set_osc(command, self.fields[command].text())

    def _start_capture(self, command: str) -> None:
        if self._capture is None:
            QMessageBox.information(
                self, "Capture",
                "Incoming OSC is switched off. Turn it on in Network settings and then "
                "press Capture again.")
            return
        self._capture(lambda address, c=command: self.show_captured(c, address))

    def show_captured(self, command: str, address: str) -> None:
        self.fields[command].setText(str(address))
        self._store(command)


# --- the page ---------------------------------------------------------

class ControlsPage(QWidget):
    """The three tabs, with Import and Export underneath."""

    def __init__(self, controls: Controls, parent: QWidget | None = None,
                 capture_midi: Callable | None = None, capture_osc: Callable | None = None,
                 actions: dict | None = None) -> None:
        super().__init__(parent)
        self.controls = copy.deepcopy(controls)
        self.setStyleSheet(CONTROLS_QSS)

        self.keyboard = KeyboardTab(self.controls)
        self.midi = MidiTab(self.controls, capture_midi)
        self.osc = OscTab(self.controls, capture_osc, actions)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.keyboard, "Keyboard")
        self.tabs.addTab(self.midi, "Workspace MIDI")
        self.tabs.addTab(self.osc, "OSC")

        footer = QHBoxLayout()
        footer.setContentsMargins(20, 0, 20, 12)
        footer.setSpacing(10)
        for title, handler in (("Import…", self.import_from_file),
                               ("Export…", self.export_to_file)):
            button = QPushButton(title)
            button.setObjectName("pageButton")
            button.clicked.connect(handler)
            footer.addWidget(button)
        footer.addStretch(1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(self.tabs, 1)
        layout.addLayout(footer)

    def values(self) -> Controls:
        """What the page has been edited to. Settings copies this back on Done."""
        return self.controls

    # --- import and export ---
    def export_to_file(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export controls", "controls.json", "Controls (*.json)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(self.controls.to_dict(), handle, indent=2)
        except OSError as exc:
            QMessageBox.critical(self, "Export controls", f"Could not write that file:\n{exc}")

    def import_from_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import controls", "", "Controls (*.json)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "Import controls", f"Could not read that file:\n{exc}")
            return
        self.apply(Controls.from_dict(data))

    def apply(self, controls: Controls) -> None:
        """Show a different set of controls without rebuilding the page."""
        self.controls.keys = dict(controls.keys)
        self.controls.midi_channel = controls.midi_channel
        self.controls.use_msc = controls.use_msc
        self.controls.msc_device_id = controls.msc_device_id
        self.controls.use_voice = controls.use_voice
        self.controls.voice = {name: list(spec) for name, spec in controls.voice.items()}
        self.controls.osc = dict(controls.osc)
        for command, row in self.keyboard.rows.items():
            row.edit.setKeySequence(QKeySequence(self.controls.key_for(command)))
        self.midi.channel.setCurrentIndex(
            max(0, self.midi.channel.findData(self.controls.midi_channel)))
        self.midi.use_msc.setChecked(self.controls.use_msc)
        self.midi.device_id.setValue(self.controls.msc_device_id)
        self.midi.use_voice.setChecked(self.controls.use_voice)
        for command, _ in model.COMMANDS:
            kind, byte1, byte2 = self.controls.voice_for(command)
            combo = self.midi.types[command]
            combo.setCurrentIndex(max(0, combo.findData(kind)))
            self.midi.byte1[command].setText(byte1)
            self.midi.byte2[command].setText(byte2)
            self.osc.fields[command].setText(self.controls.osc_for(command))
