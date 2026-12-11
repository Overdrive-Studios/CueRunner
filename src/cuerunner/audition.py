"""Auditioning: hearing or seeing a cue without the house hearing or seeing it.

QLab lets each kind of output be left alone, silenced, or sent somewhere else while a cue
is auditioned, so an operator can check the next track in headphones mid-show without the
audience knowing. This holds the settings and answers the one question playback asks:
"this cue is being auditioned, what do I do with its sound / picture / data?"

Nothing in here touches Qt or audio, so the rules can be tested on their own.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# --- what each output type can be told to do ---------------------------

UNCHANGED = "unchanged"   # behave exactly as a normal playback would
SILENT = "none"           # produce nothing at all
OUTPUTS = "outputs"       # audio only: play out of a different set of outputs
WINDOW = "window"         # video, camera and text: show in a window, not on the stage
TAB = "tab"               # light: show the levels in the dashboard, send no DMX

MODE_LABELS = {
    UNCHANGED: "Leave output unchanged",
    SILENT: "No output",
    OUTPUTS: "Alternate outputs",
    WINDOW: "Audition window",
    TAB: "Audition tab",
}

#: Each kind of output a cue can produce, what it is called, and what it can be set to.
#: The order is the order the page lists them in.
OUTPUT_TYPES: list[tuple[str, str, tuple[str, ...]]] = [
    ("audio", "Audio", (UNCHANGED, SILENT, OUTPUTS)),
    ("mic", "Mic", (UNCHANGED, SILENT, OUTPUTS)),
    ("video", "Video", (UNCHANGED, SILENT, WINDOW)),
    ("camera", "Camera", (UNCHANGED, SILENT, WINDOW)),
    ("text", "Text", (UNCHANGED, SILENT, WINDOW)),
    ("light", "Light", (UNCHANGED, SILENT, TAB)),
    ("midi", "MIDI", (UNCHANGED, SILENT)),
    ("network", "Network", (UNCHANGED, SILENT)),
    ("timecode", "Timecode", (UNCHANGED, SILENT)),
]

OUTPUT_NAMES = [name for name, _, _ in OUTPUT_TYPES]
OUTPUT_LABELS = {name: label for name, label, _ in OUTPUT_TYPES}
OUTPUT_MODES = {name: modes for name, _, modes in OUTPUT_TYPES}

#: Which kind of output each cue type produces. A cue type that is not in here produces
#: nothing an audition can redirect, so auditioning it is the same as playing it.
CUE_OUTPUTS = {
    "audio": "audio",
    "spotify": "audio",
    "mic": "mic",
    "video": "video",
    "camera": "camera",
    "text": "text",
    "light": "light",
    "midi": "midi",
    "midifile": "midi",
    "network": "network",
    "osc": "network",
    "console": "network",
    "timecode": "timecode",
}

#: What a show starts with: sound into the audition outputs, picture in a window.
#: Those are what an audition is for, so they are on rather than waiting to be found.
DEFAULT_MODES = {
    "audio": OUTPUTS,
    "mic": SILENT,
    "video": WINDOW,
    "camera": WINDOW,
    "text": WINDOW,
    "light": TAB,
    "midi": SILENT,
    "network": SILENT,
    "timecode": SILENT,
}


def parse_outputs(text: str, limit: int = 128) -> list[int]:
    """"7, 8" or "7-8" -> [7, 8]. Anything that makes no sense is left out.

    These are 1-based output numbers, as they are written on the patch page.
    """
    found: list[int] = []
    for part in str(text or "").replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part[1:]:
            low, _, high = part.partition("-")
            try:
                first, last = int(low), int(high)
            except ValueError:
                continue
            if first > last:
                first, last = last, first
            found.extend(range(first, last + 1))
            continue
        try:
            found.append(int(part))
        except ValueError:
            continue
    seen: list[int] = []
    for number in found:
        if 1 <= number <= limit and number not in seen:
            seen.append(number)
    return seen


def format_outputs(outputs: list[int]) -> str:
    return ", ".join(str(n) for n in outputs)


@dataclass
class Audition:
    """Everything on the Audition page of Settings."""

    #: When on, GO and Preview audition instead of playing. Workspace MIDI, MSC and OSC
    #: controls are not affected, which is what QLab does: a desk means what it says.
    always: bool = False
    modes: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_MODES))
    #: Audio and mic: the 1-based outputs an audition plays out of.
    outputs: list[int] = field(default_factory=lambda: [1, 2])
    #: How loud an audition is, in dB, so headphones can sit above or below the house.
    level_db: float = 0.0

    def mode_for(self, output: str) -> str:
        """What this kind of output does while auditioning."""
        mode = self.modes.get(output, DEFAULT_MODES.get(output, UNCHANGED))
        return mode if mode in OUTPUT_MODES.get(output, (UNCHANGED,)) else UNCHANGED

    def set_mode(self, output: str, mode: str) -> None:
        if output in OUTPUT_MODES and mode in OUTPUT_MODES[output]:
            self.modes[output] = mode

    def mode_for_cue(self, kind: str) -> str:
        """What happens to this kind of cue while auditioning.

        A cue type with no redirectable output - a wait, a group, a memo - plays as
        normal, because there is nothing about it to send somewhere else.
        """
        output = CUE_OUTPUTS.get(kind)
        return UNCHANGED if output is None else self.mode_for(output)

    def plays(self, kind: str) -> bool:
        """Does this cue make any output at all while being auditioned?"""
        return self.mode_for_cue(kind) != SILENT

    def to_dict(self) -> dict:
        return {
            "always": bool(self.always),
            "modes": dict(self.modes),
            "outputs": list(self.outputs),
            "level_db": float(self.level_db),
        }

    @classmethod
    def from_dict(cls, data) -> "Audition":
        """Build from a show file, keeping only what makes sense."""
        if not isinstance(data, dict):
            return cls()
        modes = dict(DEFAULT_MODES)
        saved = data.get("modes")
        if isinstance(saved, dict):
            for output, mode in saved.items():
                if output in OUTPUT_MODES and mode in OUTPUT_MODES[output]:
                    modes[output] = mode
        outputs = data.get("outputs")
        if isinstance(outputs, (list, tuple)):
            outputs = parse_outputs(format_outputs(
                [n for n in outputs if isinstance(n, (int, float))]))
        else:
            outputs = parse_outputs(str(outputs or ""))
        try:
            level = max(-60.0, min(12.0, float(data.get("level_db", 0.0))))
        except (TypeError, ValueError):
            level = 0.0
        return cls(
            always=bool(data.get("always", False)),
            modes=modes,
            outputs=outputs or [1, 2],
            level_db=level,
        )
