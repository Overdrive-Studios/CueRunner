"""The OSC dictionary: the messages CueRunner answers to.

A desk, a tablet or another copy of CueRunner can drive a show over OSC. Workspace
messages do what the matching button does; cue messages aim at one cue, at the selection,
or at the playhead, the way QLab addresses them.

Nothing in here touches Qt or the show: it turns an address into a decision, and the
window carries it out. That means the whole dictionary can be tested without a window.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# --- workspace messages -----------------------------------------------

#: address -> the window command it runs, with what it does, for the dictionary window.
WORKSPACE: dict[str, tuple[str, str]] = {
    "/go": ("go", "Start the cue at the playhead"),
    "/preview": ("preview_selected", "Start the selected cue without using up a GO"),
    "/auditionGo": ("audition_go", "GO on the audition outputs"),
    "/auditionPreview": ("audition_preview", "Preview on the audition outputs"),
    "/load": ("load_selected", "Load the selected cue, ready to start instantly"),
    "/stop": ("stop", "Fade out everything that is playing"),
    "/pause": ("pause_all", "Pause everything"),
    "/resume": ("resume_all", "Resume everything"),
    "/panic": ("panic_all", "Fade everything out"),
    "/panicInTime": ("panic_all", "Fade everything out"),
    "/hardStop": ("hard_stop", "Cut everything dead"),
    "/reset": ("reset_all", "Stop everything and go back to the top of the list"),
    "/playhead/next": ("playhead_next", "Move the playhead down one cue"),
    "/playhead/previous": ("playhead_previous", "Move the playhead up one cue"),
    "/playhead/nextSequence": ("playhead_next_sequence", "Move down one sequence"),
    "/playhead/previousSequence": ("playhead_previous_sequence", "Move up one sequence"),
    "/select/next": ("playhead_next", "Select the next cue"),
    "/select/previous": ("playhead_previous", "Select the previous cue"),
    "/save": ("save_show", "Save the show"),
    "/alwaysAudition": ("toggle_always_audition", "Turn always audition on or off"),
}

# --- cue messages -----------------------------------------------------

#: the command part of /cue/{identifier}/{command} -> what it does to that cue.
CUE_COMMANDS: dict[str, str] = {
    "start": "Start the cue",
    "go": "Start the cue",
    "stop": "Fade the cue out",
    "pause": "Pause the cue",
    "resume": "Resume the cue",
    "togglePause": "Pause the cue, or resume it if it is already paused",
    "panic": "Fade the cue out",
    "hardStop": "Cut the cue dead",
    "load": "Load the cue, ready to start instantly",
    "preview": "Start the cue without using up a GO",
    "audition": "Start the cue on the audition outputs",
    "flag": "Flag the cue",
    "unflag": "Unflag the cue",
    "arm": "Arm the cue",
    "disarm": "Disarm the cue",
}

#: Identifiers a cue message can be aimed at.
IDENTIFIERS = {
    "selected": "The selected cues",
    "playhead": "The cue standing by",
    "*": "Every cue in the list",
}

#: Pads, for a desk with buttons on it.
PAD = re.compile(r"^/pad/(\d{1,3})$")
CUE = re.compile(r"^/cue/([^/]+)/([A-Za-z]+)$")


@dataclass
class Action:
    """What an incoming message asks for.

    target is "" for a workspace message; otherwise it is the cue identifier, which may be
    a cue number, "selected", "playhead" or "*".
    """

    command: str
    target: str = ""
    value: float | str | None = None

    @property
    def is_cue(self) -> bool:
        return self.target != ""


def _number(args) -> float | str | None:
    if not args:
        return None
    first = args[0]
    return first if isinstance(first, (int, float, str)) else None


def resolve(address: str, args=None) -> Action | None:
    """What an incoming OSC message asks for, or None if it is not in the dictionary.

    Addresses are matched exactly, without case folding, because that is how a desk is
    programmed and a message that nearly matches is worse than one that plainly does not.
    """
    address = str(address or "").strip()
    if not address.startswith("/"):
        return None
    address = address.rstrip("/") or "/"
    args = list(args or [])

    if address in WORKSPACE:
        return Action(WORKSPACE[address][0], value=_number(args))

    pad = PAD.match(address)
    if pad is not None:
        return Action("pad", value=int(pad.group(1)))

    cue = CUE.match(address)
    if cue is not None:
        identifier, command = cue.group(1), cue.group(2)
        if command in CUE_COMMANDS:
            return Action(command, target=identifier, value=_number(args))
    return None


def entries() -> list[tuple[str, str]]:
    """Every message in the dictionary, with what it does, for the dictionary window."""
    rows = [(address, what) for address, (_, what) in WORKSPACE.items()]
    rows.append(("/pad/{number}", "Press a pad, numbered from 1"))
    for command, what in CUE_COMMANDS.items():
        rows.append((f"/cue/{{number}}/{command}", what))
    for identifier, what in IDENTIFIERS.items():
        rows.append((f"/cue/{identifier}/start", f"Start: {what.lower()}"))
    return rows


# --- who is allowed to send ------------------------------------------

@dataclass
class OscAccess:
    """Whether incoming OSC is listened to at all, on which port, and by whom."""

    listen: bool = False
    port: int = 53000  # QLab's own port, so a desk already set up for it works
    passcode: str = ""
    #: Addresses that are allowed in without a passcode, so a show can always be stopped.
    always_allowed: tuple = ("/panic", "/hardStop", "/stop")

    def allows(self, address: str, args=None) -> bool:
        """Is this message allowed in?

        A passcode is sent as the first argument. Panic and stop are always allowed: an
        emergency is the wrong moment to find out the passcode was typed in wrong.
        """
        if not self.listen:
            return False
        if not self.passcode:
            return True
        if str(address or "").rstrip("/") in self.always_allowed:
            return True
        return bool(args) and str(args[0]) == self.passcode

    def to_dict(self) -> dict:
        return {"listen": bool(self.listen), "port": int(self.port),
                "passcode": str(self.passcode)}

    @classmethod
    def from_dict(cls, data) -> "OscAccess":
        if not isinstance(data, dict):
            return cls()
        try:
            port = int(data.get("port", 53000))
        except (TypeError, ValueError):
            port = 53000
        return cls(
            listen=bool(data.get("listen", False)),
            port=port if 1 <= port <= 65535 else 53000,
            passcode=str(data.get("passcode", "")),
        )
