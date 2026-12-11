"""Workspace controls: the keyboard, MIDI and OSC messages that drive the show.

QLab keeps these three together in one Settings page because they are three ways of saying
the same fifteen things: GO, panic, move the playhead, and so on. A show can be driven from
the keyboard in rehearsal, from a MIDI footswitch in the pit, and from a lighting desk over
OSC on the night, and all three should mean the same.

Nothing in here touches Qt, so the matching can be tested without a window.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# --- the commands -----------------------------------------------------

#: The workspace commands MIDI and OSC can drive, in the order QLab lists them.
#: The first eleven go to the main window; the last four go to every cue in the show.
COMMANDS: list[tuple[str, str]] = [
    ("go", "GO"),
    ("preview_selected", "Preview Selected"),
    ("audition_go", "Audition GO"),
    ("audition_preview", "Audition Preview Selected"),
    ("load_selected", "Load"),
    ("panic_selected", "Panic Selected"),
    ("pause_selected", "Pause/Resume Selected"),
    ("playhead_previous", "Playhead Previous"),
    ("playhead_next", "Playhead Next"),
    ("playhead_previous_sequence", "Playhead Previous Sequence"),
    ("playhead_next_sequence", "Playhead Next Sequence"),
    ("panic_all", "Panic All"),
    ("pause_all", "Pause All"),
    ("resume_all", "Resume All"),
    ("reset_all", "Reset All"),
]

#: Where the dividing line falls between the two notes beside the table.
WORKSPACE_COMMANDS = 11

COMMAND_NAMES = [name for name, _ in COMMANDS]
COMMAND_LABELS = dict(COMMANDS)

#: The keyboard shortcuts a show can change, with what they start as.
#: Escape is not in here: a single press always panics and a double press always hard stops,
#: so that anyone who knows QLab can stop a show on an unfamiliar machine.
PLAYBACK_SHORTCUTS: list[tuple[str, str, str]] = [
    ("go", "GO", "Space"),
    ("preview_selected", "Preview Selected", "V"),
    ("audition_go", "Audition GO", "Alt+Space"),
    ("audition_preview", "Audition Preview Selected", "Alt+V"),
    ("load_selected", "Load Last Selected", "L"),
    ("panic_selected", "Panic Selected", "S"),
    ("pause_selected", "Pause/Resume Selected", "P"),
    ("pause_all", "Pause All", "["),
    ("resume_all", "Resume All", "]"),
]

EDITING_SHORTCUTS: list[tuple[str, str, str]] = [
    ("edit_cue_number", "Edit cue number", "N"),
    ("edit_cue_name", "Edit cue name", "Q"),
    ("edit_cue_notes", "Edit cue notes", "O"),
    ("edit_cue_target", "Edit cue target", "T"),
    ("cycle_target_type", "Cycle cue target type", "Alt+T"),
    ("edit_cue_pre_wait", "Edit cue pre-wait duration", "E"),
    ("edit_cue_duration", "Edit cue action duration", "D"),
    ("edit_cue_post_wait", "Edit cue post-wait duration", "W"),
    ("cycle_continue", "Cycle cue continue mode", "C"),
    ("toggle_flag", "Flag/unflag", "F"),
]

SHORTCUTS = PLAYBACK_SHORTCUTS + EDITING_SHORTCUTS
SHORTCUT_NAMES = [name for name, _, _ in SHORTCUTS]
DEFAULT_KEYS = {name: key for name, _, key in SHORTCUTS}

#: Shortcuts that work even while the cursor is in a text field. Escape is the emergency
#: stop and is handled by the window itself; everything else would be a character.
ALWAYS = {"panic_all"}

#: Shortcuts that only make sense with a cue selected and the workspace in edit mode.
EDITING_NAMES = {name for name, _, _ in EDITING_SHORTCUTS}

# --- MIDI -------------------------------------------------------------

#: The MIDI voice messages a command can be assigned to.
MIDI_TYPES: list[tuple[str, str]] = [
    ("", "(None)"),
    ("note_on", "Note On"),
    ("note_off", "Note Off"),
    ("program_change", "Program Change"),
    ("control_change", "Control Change"),
]
MIDI_TYPE_NAMES = [name for name, _ in MIDI_TYPES if name]
MIDI_TYPE_LABELS = dict(MIDI_TYPES)

#: MIDI Show Control commands, by their number in the MSC specification, and what each
#: one means here. QLab answers to these ten.
MSC_COMMANDS: dict[int, str] = {
    0x01: "go",
    0x02: "pause_all",            # STOP
    0x03: "resume_all",           # RESUME
    0x05: "load_selected",        # LOAD
    0x08: "panic_all",            # ALL_OFF
    0x0A: "reset_all",            # RESET
    0x11: "playhead_next",        # STANDBY+
    0x12: "playhead_previous",    # STANDBY-
    0x13: "playhead_next_sequence",      # SEQUENCE+
    0x14: "playhead_previous_sequence",  # SEQUENCE-
}

#: The command categories a show answers to: Lighting, Sound and Video, all general,
#: plus the all-types catch-all.
MSC_CATEGORIES = {0x01, 0x10, 0x30, 0x7F}

#: The device id that means everyone on the network.
MSC_ALL_CALL = 0x7F

#: Commands that aim at one cue when the message carries a number.
MSC_TAKES_A_CUE = ("go", "pause_all", "resume_all", "load_selected")

_RANGE = re.compile(r"^\s*([<>])\s*(\d{1,3})\s*$")


def byte_matches(rule: str, value: int) -> bool:
    """Does an incoming byte match what the table asks for?

    A blank or "any" takes anything. A bare number must match. A greater-than or less-than
    takes a range, so a footswitch that sends whatever velocity it feels like still works.
    """
    rule = str(rule or "").strip().lower()
    if not rule or rule == "any":
        return True
    span = _RANGE.match(rule)
    if span is not None:
        limit = int(span.group(2))
        return value > limit if span.group(1) == ">" else value < limit
    try:
        return int(rule) == int(value)
    except (TypeError, ValueError):
        return False


def valid_byte(rule: str) -> bool:
    """Is this something the byte column can hold?"""
    rule = str(rule or "").strip().lower()
    if not rule or rule == "any":
        return True
    span = _RANGE.match(rule)
    if span is not None:
        return int(span.group(2)) <= 127
    try:
        return 0 <= int(rule) <= 127
    except (TypeError, ValueError):
        return False


def message_parts(message) -> tuple[str, int, int] | None:
    """(type, byte 1, byte 2) for an incoming MIDI message, or None if it is not one we use.

    A note-on with no velocity is a note-off, which is how most keyboards release a note.
    """
    kind = getattr(message, "type", "")
    if kind == "note_on" and int(getattr(message, "velocity", 0)) == 0:
        kind = "note_off"
    if kind in ("note_on", "note_off"):
        return (kind, int(message.note), int(message.velocity))
    if kind == "program_change":
        return ("program_change", int(message.program), 0)
    if kind == "control_change":
        return ("control_change", int(message.control), int(message.value))
    return None


def message_channel(message) -> int:
    """The 1-based channel a message arrived on, as it is written on a console."""
    return int(getattr(message, "channel", 0)) + 1


# --- the settings themselves ------------------------------------------

@dataclass
class Controls:
    """Everything on the Controls page of Settings."""

    keys: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_KEYS))
    midi_channel: int = 0  # 0 means any channel
    use_msc: bool = False
    msc_device_id: int = 0
    use_voice: bool = False
    #: command -> [type, byte 1, byte 2]; type "" means nothing is assigned.
    voice: dict[str, list[str]] = field(default_factory=dict)
    #: command -> the OSC address that runs it.
    osc: dict[str, str] = field(default_factory=dict)

    # --- keyboard ---
    def key_for(self, command: str) -> str:
        return str(self.keys.get(command, "") or "")

    def set_key(self, command: str, key: str) -> None:
        self.keys[command] = str(key or "")

    def clashes(self) -> dict[str, list[str]]:
        """Keys that two commands both answer to, so the page can say so.

        QLab lets you do it on purpose, so this is something to show, not something to stop.
        """
        seen: dict[str, list[str]] = {}
        for command in SHORTCUT_NAMES:
            key = self.key_for(command)
            if key:
                seen.setdefault(key, []).append(command)
        return {key: names for key, names in seen.items() if len(names) > 1}

    # --- MIDI ---
    def voice_for(self, command: str) -> list[str]:
        spec = self.voice.get(command) or []
        parts = [str(part) for part in spec][:3]
        while len(parts) < 3:
            parts.append("")
        return parts

    def set_voice(self, command: str, kind: str, byte1: str = "", byte2: str = "") -> None:
        if not kind:
            self.voice.pop(command, None)
            return
        self.voice[command] = [kind, str(byte1), str(byte2)]

    def listens_on(self, channel: int) -> bool:
        return self.midi_channel == 0 or int(channel) == int(self.midi_channel)

    # --- OSC ---
    def osc_for(self, command: str) -> str:
        return str(self.osc.get(command, "") or "")

    def set_osc(self, command: str, address: str) -> None:
        address = str(address or "").strip()
        if address:
            self.osc[command] = address
        else:
            self.osc.pop(command, None)

    # --- saving ---
    def to_dict(self) -> dict:
        return {
            "keys": dict(self.keys),
            "midi_channel": int(self.midi_channel),
            "use_msc": bool(self.use_msc),
            "msc_device_id": int(self.msc_device_id),
            "use_voice": bool(self.use_voice),
            "voice": {name: list(spec) for name, spec in self.voice.items()},
            "osc": dict(self.osc),
        }

    @classmethod
    def from_dict(cls, data) -> "Controls":
        """Build from a show file, taking only what makes sense and defaulting the rest.

        A show file can be hand-edited or come from an older version, so nothing in here
        trusts what it is given.
        """
        if not isinstance(data, dict):
            return cls()
        keys = dict(DEFAULT_KEYS)
        saved = data.get("keys")
        if isinstance(saved, dict):
            for name, key in saved.items():
                if name in DEFAULT_KEYS:
                    keys[name] = str(key or "")
        voice: dict[str, list[str]] = {}
        saved = data.get("voice")
        if isinstance(saved, dict):
            for name, spec in saved.items():
                if name in COMMAND_LABELS and isinstance(spec, (list, tuple)) and spec:
                    kind = str(spec[0])
                    if kind in MIDI_TYPE_NAMES:
                        parts = [str(part) for part in spec[1:3]]
                        while len(parts) < 2:
                            parts.append("")
                        voice[name] = [kind] + parts
        osc: dict[str, str] = {}
        saved = data.get("osc")
        if isinstance(saved, dict):
            for name, address in saved.items():
                if name in COMMAND_LABELS and str(address or "").strip():
                    osc[name] = str(address).strip()
        return cls(
            keys=keys,
            midi_channel=_int(data.get("midi_channel"), 0, 0, 16),
            use_msc=bool(data.get("use_msc", False)),
            msc_device_id=_int(data.get("msc_device_id"), 0, 0, 127),
            use_voice=bool(data.get("use_voice", False)),
            voice=voice,
            osc=osc,
        )


def _int(value, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


# --- matching ---------------------------------------------------------

def command_for_message(controls: Controls, message) -> str | None:
    """The command an incoming MIDI voice message should run, if any.

    Musical messages have to be switched on, and have to arrive on the workspace channel.
    """
    if not controls.use_voice:
        return None
    parts = message_parts(message)
    if parts is None:
        return None
    if not controls.listens_on(message_channel(message)):
        return None
    kind, byte1, byte2 = parts
    for command in COMMAND_NAMES:
        spec = controls.voice.get(command)
        if not spec or spec[0] != kind:
            continue
        if not byte_matches(spec[1] if len(spec) > 1 else "", byte1):
            continue
        # Program Change carries no second byte, so there is nothing to match against.
        if kind != "program_change" and not byte_matches(spec[2] if len(spec) > 2 else "", byte2):
            continue
        return command
    return None


def command_for_osc(controls: Controls, address: str) -> str | None:
    """The command an incoming OSC message should run, if the show has been told about it."""
    address = str(address or "").strip()
    if not address:
        return None
    for command in COMMAND_NAMES:
        if controls.osc_for(command) == address:
            return command
    return None


def msc_command(controls: Controls, data) -> tuple[str, str] | None:
    """(command, cue number) for an incoming MIDI Show Control message, or None.

    An MSC message is a sysex: F0 7F <device> 02 <category> <command> [cue number] F7.
    The framing bytes are optional here because a MIDI library hands over the inside of
    the message without them. A show answers to its own device id and to 127, the
    all-call, which is what a desk sends when it does not care who is listening.

    The cue number, where there is one, is sent as plain ASCII digits and dots.
    """
    raw = bytes(data)
    if raw[:1] == b"\xf0":
        raw = raw[1:]
    if raw[-1:] == b"\xf7":
        raw = raw[:-1]
    if len(raw) < 5 or raw[0] != 0x7F or raw[2] != 0x02:
        return None
    if not controls.use_msc:
        return None
    device = raw[1]
    if device != MSC_ALL_CALL and device != int(controls.msc_device_id):
        return None
    if raw[3] not in MSC_CATEGORIES:
        return None
    command = MSC_COMMANDS.get(raw[4])
    if command is None:
        return None
    number = "".join(chr(b) for b in raw[5:] if 0x20 <= b < 0x7F).strip()
    if number and command in MSC_TAKES_A_CUE:
        return (command, number)
    return (command, "")
