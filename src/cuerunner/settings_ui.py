"""Settings window laid out like QLab: categories down the left, one page of rows on the right.

Each row is a label, its control, and a short grey note. Device and routing pages hold shortcuts
that open the existing dialogs, so nothing is duplicated. The Video page has four tabs, named and
ordered like QLab's: outputs, routing, devices and inputs.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QDoubleSpinBox,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from cuerunner import video_out
from cuerunner.controls_ui import ControlsPage
from cuerunner import audition as audition_model
from cuerunner.osc_dict import OscAccess as _OscAccess

OSC_DEFAULT_PORT = _OscAccess().port
from cuerunner.console_ui import FAMILIES
from cuerunner import theme
from cuerunner.model import Show

REMOTE_PORT_RANGE = (1024, 65535)
LABEL_WIDTH = 230
NOTE_MIN_WIDTH = 220  # what a note asks for; it wraps smaller rather than being cut off
NOTE_FLOOR = 140  # and never narrower than this
# A control never gets wider than this. A long label on a checkbox used to push the note
# beside it off the right-hand edge of the window - invisible on a Mac, plain on Windows,
# where the same words measure wider. The row label says what the setting is, so the
# control does not have to.
#
# A checkbox will not go narrower than its own text, so this is a limit on how long that
# text may be rather than something the layout can enforce. It is set with room for the
# same words to measure wider elsewhere: the label that caused the trouble wanted 279.
CONTROL_MAX = 260

# Shortcut rows: (row label, button text, key the main window passes in).
DEVICE_ACTIONS = [
    ("Audio outputs", "Edit...", "audio_patches"),
    ("Output device", "Choose...", "output"),
    ("Talkback mic input", "Choose...", "mic"),
    ("Recording input", "Choose...", "record_input"),
]
RADIO_ACTIONS = [
    ("Radio settings", "Open...", "radio_settings"),
    ("Radio routing", "Open...", "radio_routing"),
]
MIDI_ACTIONS = [
    ("MIDI mapping", "Edit...", "midi_mapping"),
]

# Everything the app shares, then what Settings adds on top of it.
SETTINGS_QSS = theme.BASE_QSS + """
QDialog#settings { background: #0e0e11; }
QListWidget#sidebar {
    background: #0e0e11; border: none; outline: 0;
    color: #b8bac4; font-size: 14px; padding: 12px 8px;
}
QListWidget#sidebar::item { padding: 9px 14px; border-radius: 6px; margin-bottom: 2px; }
QListWidget#sidebar::item:selected { background: #26262d; color: #ffffff; font-weight: 600; }
QListWidget#sidebar::item:hover:!selected { background: #1a1a20; color: #dfe1e8; }
QLabel#rowLabel { color: #dfe1e8; font-size: 13px; }
QLabel#rowNote { color: #7e808b; font-size: 12px; }
QLabel#pageTitle { color: #ffffff; font-size: 22px; font-weight: 600; }
QLabel#columnHead {
    color: #6b6d78; font-size: 10px; font-weight: 700; letter-spacing: 1px;
}
QFrame#rowRule { background: #1d1d22; max-height: 1px; }
QPushButton#pageButton { text-align: left; padding: 8px 14px; }
QPushButton#removeButton { padding: 6px 12px; }
QPushButton#removeButton:hover { background: #4a1f1f; color: #ffb8b4; }
QFrame#footer { background: #0e0e11; border-top: 1px solid #1d1d22; }
QPushButton#doneButton {
    background: #4c8dff; color: #ffffff; border: none; border-radius: 6px;
    padding: 8px 22px; font-size: 13px; font-weight: 600;
}
QPushButton#doneButton:hover { background: #5f9bff; }
QPushButton#cancelButton { padding: 8px 18px; font-size: 13px; }
QTabWidget#videoTabs::pane { border: none; border-top: 1px solid #1d1d22; background: transparent; }
QTableWidget#videoTable {
    background: #0f0f13; color: #dfe1e8; border: 1px solid #1d1d22; border-radius: 6px;
    gridline-color: transparent; font-size: 13px; selection-background-color: #1e3358;
}
QTableWidget#videoTable QHeaderView::section {
    background: #16161a; color: #7e808b; border: none; border-bottom: 1px solid #22222a;
    padding: 7px 8px; font-size: 11px; font-weight: 600;
}
QTableWidget#videoTable QHeaderView { background: #16161a; border: none; }
QTableWidget#videoTable QHeaderView::section:vertical {
    background: #16161a; color: #7e808b; border: none; padding: 6px 8px;
}
QTableWidget#videoTable QTableCornerButton::section { background: #16161a; border: none; }
QScrollArea#settingsPage { background: transparent; border: none; }
QScrollArea#settingsPage > QWidget > QWidget { background: transparent; }
QScrollArea#editList { background: #0f0f13; border: 1px solid #1d1d22; border-radius: 6px; }
QScrollArea#editList > QWidget > QWidget { background: #0f0f13; }
"""


def settings_from(show: Show) -> dict:
    return {
        "remote_port": show.remote_port,
        "duck_percent": round(show.duck_level * 100),
        "panic_duration": show.panic_duration,
        "console_host": show.console_host,
        "console_family": show.console_family,
        "spotify_client_id": show.spotify_client_id,
        "video_default_output": show.video_default_output,
        "video_routes": [dict(r) for r in show.video_routes],
        "video_inputs": [dict(p) for p in show.video_inputs],
    }


def apply_settings(show: Show, values: dict) -> None:
    low, high = REMOTE_PORT_RANGE
    show.remote_port = min(high, max(low, int(values["remote_port"])))
    show.duck_level = min(100, max(0, int(values["duck_percent"]))) / 100
    show.panic_duration = min(60.0, max(0.0, float(values.get("panic_duration", show.panic_duration))))
    show.console_host = str(values["console_host"]).strip()
    show.console_family = values["console_family"]
    show.spotify_client_id = str(values["spotify_client_id"]).strip()
    show.video_default_output = str(values.get("video_default_output", show.video_default_output))
    show.video_routes = list(values.get("video_routes", show.video_routes))
    show.video_inputs = list(values.get("video_inputs", show.video_inputs))
    controls = values.get("controls")
    if controls is not None:
        show.controls = controls
    access = values.get("osc_access")
    if access is not None:
        show.osc_access.listen = bool(access["listen"])
        show.osc_access.port = int(access["port"])
        show.osc_access.passcode = str(access["passcode"])
    audition = values.get("audition")
    if audition is not None:
        show.audition.always = bool(audition["always"])
        for name, mode in audition["modes"].items():
            show.audition.set_mode(name, mode)
        show.audition.outputs = audition["outputs"] or [1, 2]
        show.audition.level_db = max(-60.0, min(12.0, float(audition["level_db"])))


def _rule() -> QFrame:
    line = QFrame()
    line.setObjectName("rowRule")
    line.setFixedHeight(1)
    return line


def _row(label: str, control: QWidget, note: str = "") -> QWidget:
    """One setting: label, control, then a grey note on the right."""
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 12, 0, 12)
    layout.setSpacing(16)
    name = QLabel(label)
    name.setObjectName("rowLabel")
    name.setFixedWidth(LABEL_WIDTH)
    name.setWordWrap(True)
    layout.addWidget(name, 0, Qt.AlignmentFlag.AlignTop)
    if control.maximumWidth() > CONTROL_MAX and control.sizeHint().width() > CONTROL_MAX:
        control.setMaximumWidth(CONTROL_MAX)
    layout.addWidget(control, 0, Qt.AlignmentFlag.AlignTop)
    if note:
        text = QLabel(note)
        text.setObjectName("rowNote")
        text.setWordWrap(True)
        # It asks for enough room to read a few words per line, but it never insists: a
        # note that cannot have its width wraps to more lines rather than being cut off,
        # which is what used to happen to the longer notes in a narrow window.
        policy = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
        policy.setHeightForWidth(True)
        text.setSizePolicy(policy)
        text.setMinimumWidth(NOTE_FLOOR)  # below this a note is unreadable, so scroll instead
        layout.addWidget(text, 1, Qt.AlignmentFlag.AlignTop)
    else:
        layout.addStretch(1)
    return row


def _page(title: str, rows: list[QWidget]) -> QWidget:
    """One settings page, in a scroller so a long page is never cut off at the bottom."""
    body = QWidget()
    layout = QVBoxLayout(body)
    layout.setContentsMargins(24, 20, 24, 20)
    layout.setSpacing(0)
    heading = QLabel(title)
    heading.setObjectName("pageTitle")
    layout.addWidget(heading)
    layout.addSpacing(10)
    for i, row in enumerate(rows):
        if i:
            layout.addWidget(_rule())
        layout.addWidget(row)
    layout.addStretch(1)

    page = QScrollArea()
    page.setObjectName("settingsPage")
    page.setWidgetResizable(True)
    page.setFrameShape(QFrame.Shape.NoFrame)
    page.setWidget(body)
    return page


def _button_column(actions: dict, specs: list[tuple[str, str, str]]) -> list[QWidget]:
    rows = []
    for label, button_text, key in specs:
        if key not in actions:
            continue
        button = QPushButton(button_text)
        button.setObjectName("pageButton")
        button.clicked.connect(actions[key])
        rows.append(_row(label, button))
    return rows


def _note(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("rowNote")
    label.setWordWrap(True)
    return label


def _remove_button(on_click: Callable[[], None]) -> QPushButton:
    button = QPushButton("Remove")
    button.setObjectName("removeButton")
    button.clicked.connect(on_click)
    return button


class _EditableRows(QWidget):
    """A list of editable rows with an add button. make_row(item, remove) returns (row, read)."""

    def __init__(self, add_text: str, make_row: Callable, items: list[dict], empty_text: str) -> None:
        super().__init__()
        self._make_row = make_row
        self._rows: list[tuple[QWidget, Callable[[], dict]]] = []
        self._empty_text = empty_text

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        add = QPushButton(add_text)
        add.setObjectName("pageButton")
        add.clicked.connect(lambda: self.add_row({}))
        add_row = QHBoxLayout()
        add_row.addWidget(add)
        add_row.addStretch(1)
        layout.addLayout(add_row)

        self._empty = _note(empty_text)
        self._body = QVBoxLayout()
        self._body.setSpacing(6)
        self._body.addWidget(self._empty)
        self._body.addStretch(1)
        scroll_body = QWidget()
        scroll_body.setLayout(self._body)
        scroll = QScrollArea()
        scroll.setObjectName("editList")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(scroll_body)
        layout.addWidget(scroll, 1)

        for item in items:
            self.add_row(item)
        self._update_empty()

    def add_row(self, item: dict) -> None:
        holder: dict[str, QWidget] = {}

        def remove() -> None:
            row = holder["row"]
            self._rows = [entry for entry in self._rows if entry[0] is not row]
            self._body.removeWidget(row)
            row.hide()
            row.deleteLater()
            self._update_empty()

        row, read = self._make_row(item, remove)
        holder["row"] = row
        self._rows.append((row, read))
        self._body.insertWidget(self._body.count() - 1, row)
        self._update_empty()

    def _update_empty(self) -> None:
        self._empty.setText(self._empty_text)
        self._empty.setVisible(not self._rows)

    def values(self) -> list[dict]:
        return [read() for _, read in self._rows]


def _keep_missing(combo: QComboBox, saved: str, note: str) -> None:
    """A saved value whose device is unplugged stays selectable, so opening Settings never changes it."""
    if saved and combo.findData(saved) < 0:
        combo.addItem(f"{saved} ({note})", saved)


def _route_row(displays: list[tuple[str, str]]) -> Callable:
    def make(route: dict, remove: Callable[[], None]):
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(8)
        name = QLineEdit(str(route.get("name", "")))
        name.setPlaceholderText("Route name")
        name.setFixedWidth(140)
        display = QComboBox()
        for label, output in displays:
            display.addItem(label, output)
        if not displays:
            display.addItem("No displays found", "")
        _keep_missing(display, route.get("output", ""), "Display not connected")
        display.setCurrentIndex(max(0, display.findData(route.get("output", ""))))
        display.setMinimumWidth(230)
        fit = QComboBox()
        fit.addItem("Full screen", "full")
        fit.addItem("Keep shape", "fit")
        fit.setCurrentIndex(max(0, fit.findData(route.get("fit", "full"))))
        layout.addWidget(name)
        layout.addWidget(display, 1)
        layout.addWidget(fit)
        layout.addWidget(_remove_button(remove))

        def read() -> dict:
            return {
                "name": name.text().strip() or "Route",
                "output": display.currentData() or "",
                "fit": fit.currentData() or "full",
            }

        return row, read

    return make


def _input_row(cameras: list[str]) -> Callable:
    def make(patch: dict, remove: Callable[[], None]):
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(8)
        name = QLineEdit(str(patch.get("name", "")))
        name.setPlaceholderText("Input name")
        name.setFixedWidth(170)
        camera = QComboBox()
        for camera_name in cameras:
            camera.addItem(camera_name, camera_name)
        if not cameras:
            camera.addItem("No cameras found", "")
        _keep_missing(camera, patch.get("device", ""), "Camera not connected")
        camera.setCurrentIndex(max(0, camera.findData(patch.get("device", ""))))
        camera.setMinimumWidth(260)
        layout.addWidget(name)
        layout.addWidget(camera, 1)
        layout.addWidget(_remove_button(remove))

        def read() -> dict:
            return {"name": name.text().strip() or "Input", "device": camera.currentData() or ""}

        return row, read

    return make


def _video_page(
    default_combo: QComboBox,
    devices: list[tuple[str, str, str]],
    routes: _EditableRows,
    inputs: _EditableRows,
) -> QWidget:
    """The Video page, laid out like QLab's: four tabs, with the same names and order."""
    tabs = QTabWidget()
    tabs.setObjectName("videoTabs")

    # Video Outputs: where every video and camera cue goes unless it picks its own.
    outputs = QWidget()
    out_layout = QVBoxLayout(outputs)
    out_layout.setContentsMargins(16, 16, 16, 16)
    out_layout.setSpacing(10)
    row = QHBoxLayout()
    label = QLabel("Video output for all cues:")
    label.setObjectName("rowLabel")
    row.addWidget(label)
    row.addWidget(default_combo)
    row.addStretch(1)
    out_layout.addLayout(row)
    out_layout.addWidget(_note("Each cue can pick a different display or route in its own settings."))
    out_layout.addStretch(1)

    # Output Routing: named routes to a display, full screen or keeping the picture's shape.
    routing = QWidget()
    route_layout = QVBoxLayout(routing)
    route_layout.setContentsMargins(0, 0, 0, 0)
    route_layout.setSpacing(0)
    route_layout.addWidget(routes)

    # Output Devices: the displays this computer can see right now.
    devices_page = QWidget()
    dev_layout = QVBoxLayout(devices_page)
    dev_layout.setContentsMargins(16, 16, 16, 16)
    dev_layout.setSpacing(10)
    table = _table(["Device Name", "Device Resolution", "Info"], devices)
    dev_layout.addWidget(table)
    dev_layout.addWidget(_note("Displays are the physical video outputs your computer can see."))

    # Video Inputs: cameras, saved under a name so a camera cue can use them.
    input_page = QWidget()
    in_layout = QVBoxLayout(input_page)
    in_layout.setContentsMargins(0, 0, 0, 0)
    in_layout.setSpacing(0)
    in_layout.addWidget(inputs)

    tabs.addTab(outputs, "Video Outputs")
    tabs.addTab(routing, "Output Routing")
    tabs.addTab(devices_page, "Output Devices")
    tabs.addTab(input_page, "Video Inputs")
    return tabs


def _table(headers: list[str], devices: list[tuple[str, str, str]]) -> QWidget:
    """Read-only device table in the QLab style, with 'Device 1:' row labels."""
    from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidget, QTableWidgetItem

    table = QTableWidget(len(devices), len(headers))
    table.setObjectName("videoTable")
    table.setHorizontalHeaderLabels(headers)
    for r, values in enumerate(devices):
        for c, text in enumerate(values):
            item = QTableWidgetItem(text)
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            table.setItem(r, c, item)
    if devices:
        table.setVerticalHeaderLabels([f"Device {i + 1}:" for i in range(len(devices))])
    else:
        table.verticalHeader().setVisible(False)
    table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
    table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    table.setShowGrid(False)
    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    header.setStretchLastSection(True)
    table.setMinimumHeight(200)
    return table



class _AuditionRows(QWidget):
    """One row per kind of output: what it does while a cue is being auditioned."""

    def __init__(self, settings, on_open_windows=None) -> None:
        super().__init__()
        self.settings = settings
        self.choices: dict[str, QComboBox] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        for name, label, modes in audition_model.OUTPUT_TYPES:
            combo = QComboBox()
            combo.setFixedWidth(220)
            for mode in modes:
                combo.addItem(audition_model.MODE_LABELS[mode], mode)
            combo.setCurrentIndex(max(0, combo.findData(settings.mode_for(name))))
            self.choices[name] = combo
            layout.addWidget(_row(label, combo, _AUDITION_NOTES.get(name, "")))
            layout.addWidget(_rule())

        self.outputs = QLineEdit(audition_model.format_outputs(settings.outputs))
        self.outputs.setFixedWidth(220)
        self.outputs.setPlaceholderText("7, 8")
        layout.addWidget(_row(
            "Audition outputs", self.outputs,
            "Which outputs an audition plays out of, by number, when a row above is set "
            "to alternate outputs. A pair of headphones or a cue wedge."))
        layout.addWidget(_rule())

        self.level = QDoubleSpinBox()
        self.level.setRange(-60.0, 12.0)
        self.level.setDecimals(1)
        self.level.setSingleStep(1.0)
        self.level.setSuffix(" dB")
        self.level.setValue(float(settings.level_db))
        self.level.setFixedWidth(220)
        layout.addWidget(_row("Audition level", self.level,
                              "How loud an audition is, relative to the cue's own level."))
        if on_open_windows is not None:
            layout.addWidget(_rule())
            button = QPushButton("Open Audition Windows")
            button.setObjectName("pageButton")
            button.clicked.connect(on_open_windows)
            layout.addWidget(_row(
                "Audition windows", button,
                "Put the monitor windows up now, to see where they land. A cue that "
                "needs one opens it by itself."))

    def values(self) -> dict:
        return {
            "modes": {name: combo.currentData() for name, combo in self.choices.items()},
            "outputs": audition_model.parse_outputs(self.outputs.text()),
            "level_db": float(self.level.value()),
        }


_AUDITION_NOTES = {
    "audio": "Audio and Spotify cues.",
    "mic": "Talkback and Mic cues.",
    "video": "A window instead of the stage, so the audience sees nothing.",
    "light": "Light cues send no DMX while auditioned.",
    "midi": "MIDI and MIDI File cues.",
    "network": "Network, OSC and console cues.",
}


class SettingsDialog(QDialog):
    def __init__(self, show: Show, parent=None, actions: dict | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("settings")
        self.setWindowTitle("Settings")
        self.setStyleSheet(SETTINGS_QSS)
        # Wide enough for the longest note beside the widest field, and resizable, so a
        # smaller window wraps the notes instead of clipping them.
        self.setMinimumSize(900, 460)
        self.resize(980, 560)
        current = settings_from(show)
        actions = actions or {}

        # General
        self.remote_port = QSpinBox()
        self.remote_port.setRange(*REMOTE_PORT_RANGE)
        self.remote_port.setValue(current["remote_port"])
        self.duck = QSpinBox()
        self.duck.setRange(0, 100)
        self.duck.setSuffix(" %")
        self.duck.setValue(current["duck_percent"])
        self.panic_duration = QDoubleSpinBox()
        self.panic_duration.setRange(0.0, 60.0)
        self.panic_duration.setDecimals(1)
        self.panic_duration.setSingleStep(0.5)
        self.panic_duration.setSuffix(" s")
        self.panic_duration.setValue(float(current["panic_duration"]))
        general = _page("General", [
            _row("Phone remote port", self.remote_port,
                 "Takes effect the next time the phone remote starts."),
            _row("Panic duration", self.panic_duration,
                 "How long Escape takes to fade everything out. Press Escape twice to cut."),
        ])

        # Devices
        audio = _page("Audio", _button_column(actions, DEVICE_ACTIONS) + [
            _row("Music level while talkback is open", self.duck,
                 "Music drops to this level while the talkback mic is open."),
        ])

        # Venue radio
        radio = _page("Venue Radio", _button_column(actions, RADIO_ACTIONS))

        # Console
        self.console_host = QLineEdit(current["console_host"])
        self.console_host.setPlaceholderText("192.168.1.70")
        self.console_host.setFixedWidth(200)
        self.console_family = QComboBox()
        for label, value in FAMILIES:
            self.console_family.addItem(label, value)
        index = next((i for i, (_, value) in enumerate(FAMILIES) if value == current["console_family"]), 0)
        self.console_family.setCurrentIndex(index)
        self.console_family.setFixedWidth(200)
        console = _page("Console", [
            _row("Console address", self.console_host, "IP address of the mixing console on the network."),
            _row("Console type", self.console_family, "The Allen & Heath family this console belongs to."),
        ])

        # Video
        displays = video_out.display_names()
        self.video_default = QComboBox()
        self.video_default.setFixedWidth(260)
        for label, value in video_out.output_choices(current["video_routes"]):
            self.video_default.addItem(label, value)
        if not displays and not current["video_routes"]:
            self.video_default.addItem("No displays found", "")
        index = self.video_default.findData(current["video_default_output"])
        self.video_default.setCurrentIndex(max(0, index))

        self.routes = _EditableRows(
            "New Output Route", _route_row(list(zip(displays, [video_out.screen_output(i) for i in range(len(displays))]))),
            current["video_routes"],
            "No routes yet. Add one to send cues to a display with a fixed fit.",
        )
        self.inputs = _EditableRows(
            "New Input Patch", _input_row(video_out.camera_names()),
            current["video_inputs"],
            "No inputs yet. Add one to use a camera in a Camera cue.",
        )
        video = _video_page(self.video_default, video_out.display_details(), self.routes, self.inputs)

        # Spotify
        self.spotify_client_id = QLineEdit(current["spotify_client_id"])
        self.spotify_client_id.setFixedWidth(260)
        spotify = _page("Spotify", [
            _row("Spotify client ID", self.spotify_client_id,
                 "Sign in from Audio > Spotify after saving."),
        ])

        # MIDI
        midi = _page("MIDI", _button_column(actions, MIDI_ACTIONS))

        # Audition: what each kind of output does while a cue is auditioned.
        self.always_audition = QCheckBox("Audition every GO")
        self.always_audition.setChecked(bool(show.audition.always))
        self.audition_rows = _AuditionRows(show.audition, actions.get("open_audition_windows"))
        audition_page = _page("Audition", [
            _row("Always audition", self.always_audition,
                 "Previewing auditions too. Workspace MIDI, MSC and OSC controls are not "
                 "affected: a desk means what it says."),
            self.audition_rows,
        ])

        # Network: who may drive the show over OSC.
        self.osc_listen = QCheckBox("Listen on the network")
        self.osc_listen.setChecked(bool(show.osc_access.listen))
        self.osc_port = QSpinBox()
        self.osc_port.setRange(1, 65535)
        self.osc_port.setValue(int(show.osc_access.port))
        self.osc_port.setFixedWidth(140)
        self.osc_passcode = QLineEdit(show.osc_access.passcode)
        self.osc_passcode.setFixedWidth(200)
        self.osc_passcode.setPlaceholderText("none")
        network_rows = [
            _row("OSC access", self.osc_listen,
                 "Off until you turn it on, so nothing on the network can start a cue "
                 "by accident."),
            _row("OSC port", self.osc_port,
                 f"Takes effect the next time the listener starts. {OSC_DEFAULT_PORT} is "
                 "the usual one, so a desk already set up for QLab works unchanged."),
            _row("OSC passcode", self.osc_passcode,
                 "Sent as the first argument of a message. Panic and Stop are let "
                 "through without it: an emergency is the wrong moment for a typo."),
        ]
        if "osc_dictionary" in actions:
            dictionary = QPushButton("OSC Dictionary\u2026")
            dictionary.setObjectName("pageButton")
            dictionary.clicked.connect(actions["osc_dictionary"])
            network_rows.append(_row("Dictionary", dictionary,
                                     "Every message this show answers to."))
        if "start_osc" in actions:
            listen_now = QPushButton("Start Listening")
            listen_now.setObjectName("pageButton")
            listen_now.clicked.connect(actions["start_osc"])
            network_rows.append(_row("Listener", listen_now,
                                     "Start it now, without closing Settings."))
        network = _page("Network", network_rows)

        # Controls: the keyboard, MIDI and OSC messages that drive the show.
        self.controls = ControlsPage(
            show.controls, self,
            capture_midi=actions.get("capture_midi"),
            capture_osc=actions.get("capture_osc"),
            actions=actions,
        )

        pages = [
            ("General", general),
            ("Controls", self.controls),
            ("Audition", audition_page),
            ("Network", network),
            ("Audio", audio),
            ("Video", video),
            ("Venue Radio", radio),
            ("Console", console),
            ("Spotify", spotify),
            ("MIDI", midi),
        ]
        self.stack = QStackedWidget()
        self.sidebar = QListWidget()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(180)
        for name, page in pages:
            self.stack.addWidget(page)
            self.sidebar.addItem(QListWidgetItem(name))
        self.sidebar.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.sidebar.setCurrentRow(0)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self.sidebar)
        body.addWidget(self.stack, 1)

        cancel = QPushButton("Cancel")
        cancel.setObjectName("cancelButton")
        cancel.clicked.connect(self.reject)
        done = QPushButton("Done")
        done.setObjectName("doneButton")
        done.setDefault(True)
        done.clicked.connect(self.accept)
        footer_row = QHBoxLayout()
        footer_row.setContentsMargins(16, 12, 16, 12)
        footer_row.addStretch(1)
        footer_row.addWidget(cancel)
        footer_row.addWidget(done)
        footer = QFrame()
        footer.setObjectName("footer")
        footer.setLayout(footer_row)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addLayout(body, 1)
        root.addWidget(footer)

    def show_page(self, name: str) -> None:
        """Open on a named page, for a menu item that points straight at one."""
        for row in range(self.sidebar.count()):
            if self.sidebar.item(row).text() == name:
                self.sidebar.setCurrentRow(row)
                return

    def values(self) -> dict:
        return {
            "remote_port": self.remote_port.value(),
            "duck_percent": self.duck.value(),
            "panic_duration": self.panic_duration.value(),
            "console_host": self.console_host.text(),
            "console_family": self.console_family.currentData(),
            "spotify_client_id": self.spotify_client_id.text(),
            "video_default_output": self.video_default.currentData() or "",
            "video_routes": self.routes.values(),
            "video_inputs": self.inputs.values(),
            "controls": self.controls.values(),
            "osc_access": {"listen": self.osc_listen.isChecked(),
                           "port": self.osc_port.value(),
                           "passcode": self.osc_passcode.text().strip()},
            "audition": dict(self.audition_rows.values(),
                             always=self.always_audition.isChecked()),
        }
