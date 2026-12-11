"""Show data model: cues, soundboard pads, venue radio settings, and show files saved as JSON."""

from __future__ import annotations

import json
import shutil
from datetime import datetime
import dataclasses
from dataclasses import asdict, dataclass, field

from cuerunner.audition import Audition
from cuerunner.controls import Controls
from cuerunner.osc_dict import OscAccess
from pathlib import Path

FORMAT_VERSION = 3
BANK_SIZE = 16
BANK_COUNT = 4
PAD_COUNT = BANK_SIZE * BANK_COUNT

# MIDI key to command. Keys are "note:<n>" or "cc:<n>"; commands are described in midi.py.
DEFAULT_MIDI_MAP = {
    "note:36": "go",
    "note:37": "stop",
    "note:38": "pause",
    "note:39": "panic",
}
DEFAULT_DUCK_LEVEL = 0.3
DEFAULT_REMOTE_PORT = 8080


@dataclass
class Cue:
    number: str
    name: str
    kind: str = "audio"  # audio, video, camera, text, fade, control, wait, group, memo, osc, midi, timecode, light, network, mic, console, spotify
    file: str = ""
    fade_in: float = 0.0  # seconds
    fade_out: float = 0.0
    hotkey: str = ""
    duration_ms: int = 0  # filled in from the audio file when it is first probed
    loop: bool = False
    then: str = "none"  # "none", "follow" (start next when this ends), or "continue" (start next now)
    route: list = field(default_factory=list)  # per clip channel, the 1-based outputs it goes to; empty = default
    video_output: str = ""  # video and camera cues: a display ("screen:1") or route ("route:Stage"); see video_out.py
    video_input: str = ""  # camera cues: the name of a video input patch
    target: str = ""  # control and fade cues: the number of the cue they act on
    action: str = "start"  # control cues: "start" or "stop"
    level: float = 1.0  # fade cues: the level to fade to, 0 to 1
    seconds: float = 0.0  # fade cues: how long the fade takes
    text: str = ""  # text cues: what to show; memo cues: notes
    font_size: int = 96  # text cues: point size on the display
    parent: str = ""  # the number of the group cue this cue belongs to
    protocol: str = "artnet"  # light cues: "artnet" or "sacn"; network cues: "udp" or "tcp"
    target_type: str = "cue"  # fade and control cues: what target names - "cue", "list" or "output"
    group_mode: str = "timeline"  # see GROUP_MODES; "all" from older shows means "timeline"
    universe: int = 0  # light cues: the Art-Net universe
    opacity: float = 1.0  # video cues: 0 to 1, applied to the output window while the cue plays
    loop_in: float = 0.0  # seconds: where a loop starts (0 for the start of the file)
    loop_out: float = 0.0  # seconds: where a loop wraps back to loop_in (0 for the end of the file)
    armed: bool = True  # disarmed cues are skipped by GO and cannot be started
    new_target: str = ""  # target cues: what the cue named in target now points at
    trigger_tc: str = ""  # HH:MM:SS:FF; fires when incoming timecode passes it (empty for none)
    fps: int = 30  # timecode cues: MIDI Timecode frame rate (24, 25 or 30)
    volume: float = 1.0  # Levels tab: the cue's own level, 0 to about 4 (0 dB = 1.0)
    effects: list = field(default_factory=list)  # Audio FX: the chain, in order
    rate: float = 1.0  # Time & Loops: playback speed; 1.0 is normal
    preserve_pitch: bool = False  # Time & Loops: hold the pitch when the rate is changed
    integrated_fade: bool = False  # Time & Loops: shape the cue's fades with the curve below
    fade_curve: str = "linear"  # "linear" or "smooth"
    slices: list = field(default_factory=list)  # Time & Loops: slice points in seconds
    patch: str = ""  # I/O tab: the audio patch this cue plays out of (empty = the first one)
    output_levels: list = field(default_factory=list)  # Levels tab: per output level in dB
    output_mutes: list = field(default_factory=list)  # Levels tab: per output mute
    output_solos: list = field(default_factory=list)  # Levels tab: per output solo
    midi_trigger_on: bool = False  # Triggers: fire this cue from an incoming MIDI message
    midi_trigger_kind: str = "note_on"  # "note_on", "note_off" or "control_change"
    midi_trigger_number: int = 0  # the note or controller number
    midi_trigger_channel: int = 0  # 1 to 16; 0 means any channel
    wall_clock: str = ""  # Triggers: HH:MM:SS local time to fire at each day (empty for none)
    fade_stop_others: bool = False  # Triggers: fade and stop other cues when this one starts
    fade_stop_time: float = 1.0  # seconds
    duck_others: bool = False  # Triggers: duck other cues while this one runs
    duck_by_db: float = 0.0
    duck_time: float = 1.0
    second_trigger: str = "nothing"  # "nothing", "restart", "stop" or "pause" if already running
    flagged: bool = False  # Basics: marks a cue to come back to; shown on its row
    auto_load: bool = False  # Basics: load the cue as soon as the playhead reaches it
    skip_if_disarmed: bool = False  # Basics: GO carries on to the next cue instead of stopping here
    trim_db: float = 0.0  # Trim tab: an overall volume trim in dB, which Fade cues cannot change
    play_count: int = 1  # Time & Loops: how many times through (ignored when loop is on)
    trim_in: float = 0.0  # Time & Loops "Start time", seconds: where the file starts playing
    trim_out: float = 0.0  # Time & Loops "End time", seconds: where it stops (0 = the end)
    eq_low: float = 0.0  # Audio FX tab: low shelf gain in dB
    eq_mid: float = 0.0  # Audio FX tab: mid peak gain in dB
    eq_high: float = 0.0  # Audio FX tab: high shelf gain in dB
    notes: str = ""  # free text shown in the inspector's Notes box
    colour: str = ""  # a hex colour shown on the cue's row, e.g. "#2980b9"; empty for none
    pre_wait_ms: int = 0  # wait this long after GO before the cue starts
    post_wait_ms: int = 0  # follow cues: wait this long after the cue ends before the next one starts


@dataclass
class Pad:
    name: str = ""
    file: str = ""
    route: list = field(default_factory=list)  # per clip channel, the 1-based outputs; empty = default


@dataclass
class RadioSettings:
    music_folder: str = ""
    ident_folder: str = ""
    ident_every: int = 4
    route: list = field(default_factory=list)  # per clip channel, the 1-based outputs; empty = default


BACKUP_FOLDER = "backups"


def _backup(path: Path, keep: int) -> Path | None:
    """Copy the show file into a backups folder beside it before it is overwritten.

    Keeps the newest `keep` backups for that show. A failed backup never blocks the save.
    """
    target = _backup_target(path)
    try:
        target.parent.mkdir(exist_ok=True)
        shutil.copy2(path, target)
        _prune(path, keep)
        return target
    except OSError:
        return None


def _backup_target(path: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    return path.parent / BACKUP_FOLDER / f"{path.stem}-{stamp}{path.suffix}"


def _prune(path: Path, keep: int) -> None:
    """Delete the oldest backups for this show so only the newest `keep` remain."""
    folder = path.parent / BACKUP_FOLDER
    backups = sorted(folder.glob(f"{path.stem}-*{path.suffix}"))
    for stale in backups[:-keep] if keep > 0 else backups:
        stale.unlink()


MAX_PATCH_OUTPUTS = 128  # what QLab allows, for cue outputs and for device outputs alike


@dataclass
class AudioPatch:
    """An audio output patch: a device, and everything that happens on the way to it.

    Audio leaves a cue on its *cue outputs*, which are the columns of the matrix in the
    Levels tab. The patch is what carries those to the *device outputs*, the physical
    outputs of the sound card. In between it can be routed any way round, levelled, and
    run through effects, which is what the patch editor is for.
    """

    name: str = "Patch 1"
    device: str = ""  # empty means the system default output
    channels: int = 2  # device outputs
    cue_outputs: int = 0  # 1 to 128; 0 means as many as the device has
    level: float = 1.0  # the whole patch's level, the control top left of the routing matrix
    cue_names: list[str] = field(default_factory=list)  # per cue output; empty means its number
    cue_groups: list[int] = field(default_factory=list)  # 1 or 2, for effects that need a pair
    cue_effects: list[list] = field(default_factory=list)  # per cue output
    device_groups: list[int] = field(default_factory=list)
    device_effects: list[list] = field(default_factory=list)
    device_mutes: list[bool] = field(default_factory=list)
    device_solos: list[bool] = field(default_factory=list)
    routing: list[list[float]] = field(default_factory=list)  # [cue output][device output] gain

    def outputs(self) -> int:
        """How many cue outputs this patch carries, kept inside what the app allows.

        Zero means it has never been set, so it follows the device: a patch nobody has
        edited gives cues one output per output the sound card has, which is what the app
        did before patches could be edited at all.
        """
        wanted = int(self.cue_outputs or 0)
        if wanted <= 0:
            wanted = int(self.channels or 2)
        return max(1, min(wanted, MAX_PATCH_OUTPUTS))

    def device_outputs(self) -> int:
        return max(1, min(int(self.channels or 2), MAX_PATCH_OUTPUTS))

    def cue_label(self, index: int) -> str:
        """What this cue output is called under the faders in the Levels tab."""
        if 0 <= index < len(self.cue_names) and str(self.cue_names[index]).strip():
            return str(self.cue_names[index])
        return str(index + 1)

    def crosspoint(self, cue_output: int, device_output: int) -> float:
        """The level at one crossing of the routing matrix.

        With nothing set, cue output 1 goes to device output 1 and so on down, which is
        what QLab starts a patch with.
        """
        try:
            return float(self.routing[cue_output][device_output])
        except (IndexError, TypeError, ValueError):
            return 1.0 if cue_output == device_output else 0.0

    def set_crosspoint(self, cue_output: int, device_output: int, gain: float) -> None:
        self.routing = routing_grid(self)
        self.routing[cue_output][device_output] = max(0.0, float(gain))

    def warning(self, available: list[str] | None = None) -> str:
        """What is wrong with this patch, in the words QLab uses, or "" when it is fine."""
        if available is not None and self.device and self.device not in available:
            return "Audio output device missing."
        if self.device_outputs() < 1:
            return "Audio device has no outputs."
        return ""


def routing_grid(patch: AudioPatch) -> list[list[float]]:
    """The patch's routing as a full grid, filled in from the defaults where it is not set."""
    return [[patch.crosspoint(row, column) for column in range(patch.device_outputs())]
            for row in range(patch.outputs())]


def _default_patches() -> list[AudioPatch]:
    return [AudioPatch()]


def _entries(data: dict, key: str) -> list:
    """The list stored under this key, or nothing when the file holds something else."""
    value = data.get(key, [])
    return value if isinstance(value, list) else []


def _coerce(value, default):
    """Bring a value from a show file to the type the field expects.

    Show files are edited by hand, written by older versions, and occasionally damaged. A
    number stored as text, or a whole number stored as 2.0, used to travel all the way to
    a spin box or a format string and take the app down there. Anything that cannot be
    made to fit falls back to the field's own default.
    """
    if isinstance(default, bool):
        return value if isinstance(value, bool) else bool(value)
    if isinstance(default, int):
        try:
            return int(round(float(value)))
        except (TypeError, ValueError):
            return default
    if isinstance(default, float):
        try:
            return float(value)
        except (TypeError, ValueError):
            return default
    if isinstance(default, str):
        return value if isinstance(value, str) else ("" if value is None else str(value))
    if isinstance(default, list):
        return value if isinstance(value, list) else list(default)
    if isinstance(default, dict):
        return value if isinstance(value, dict) else dict(default)
    return value


_BY_NAME = {"str": "", "int": 0, "float": 0.0, "bool": False, "list": [], "dict": {}}


def _defaults(kind) -> dict:
    """A stand-in value of the right type for each field, which is what coercion needs.

    Usually the field's own default. A field with no default, such as a cue's number, has
    its declared type read instead, so those are coerced too.
    """
    out = {}
    for spec in dataclasses.fields(kind):
        if spec.default is not dataclasses.MISSING:
            out[spec.name] = spec.default
        elif spec.default_factory is not dataclasses.MISSING:  # type: ignore[misc]
            try:
                out[spec.name] = spec.default_factory()  # type: ignore[misc]
            except Exception:
                pass
        else:
            name = spec.type if isinstance(spec.type, str) else getattr(spec.type, "__name__", "")
            sample = _BY_NAME.get(name.split("|")[0].strip())
            if sample is not None:
                out[spec.name] = sample
    return out


def _build(kind, raw, allowed):
    """Make one record from a show file, or None when it cannot be made sense of."""
    if not isinstance(raw, dict):
        return None
    defaults = _defaults(kind)
    fields = {}
    for key, value in raw.items():
        if key not in allowed:
            continue
        fields[key] = _coerce(value, defaults[key]) if key in defaults else value
    try:
        return kind(**fields)
    except (TypeError, ValueError):
        return None


def _empty_pads() -> list[Pad]:
    return [Pad() for _ in range(PAD_COUNT)]


# A cart is a grid of cues with no playhead and no order, meant for firing things as
# and when you want them. A list is the ordinary ordered cue list.
# How a group cue behaves when it is started, following QLab's five modes.
GROUP_MODES = ("timeline", "playlist", "start_first_enter", "start_first", "start_random")


def group_mode_of(cue) -> str:
    """A group's mode, treating the older "all" as the timeline mode it was."""
    mode = getattr(cue, "group_mode", "timeline")
    if mode == "all":
        return "timeline"
    return mode if mode in GROUP_MODES else "timeline"


LIST_KINDS = ("list", "cart")
CART_COLUMNS = 8
CART_ROWS = 4


@dataclass
class CueList:
    """One cue list or cue cart in a show."""

    name: str = "Main Cue List"
    kind: str = "list"
    cues: list[Cue] = field(default_factory=list)
    columns: int = CART_COLUMNS  # carts only
    rows: int = CART_ROWS  # carts only

    def is_cart(self) -> bool:
        return self.kind == "cart"


def _default_lists() -> list[CueList]:
    return [CueList()]


@dataclass
class Show:
    name: str = "Untitled Show"
    cue_lists: list[CueList] = field(default_factory=_default_lists)
    active_list: int = 0
    pads: list[Pad] = field(default_factory=_empty_pads)
    radio: RadioSettings = field(default_factory=RadioSettings)
    audio_patches: list[AudioPatch] = field(default_factory=_default_patches)
    midi_map: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_MIDI_MAP))
    controls: Controls = field(default_factory=Controls)  # keyboard, workspace MIDI and OSC
    audition: Audition = field(default_factory=Audition)  # what an audition does to each output
    osc_access: OscAccess = field(default_factory=OscAccess)  # who may drive the show over OSC
    panic_duration: float = 1.0  # seconds that Panic takes to fade everything out
    duck_level: float = DEFAULT_DUCK_LEVEL  # music level while the talkback mic is open, 0 to 1
    remote_port: int = DEFAULT_REMOTE_PORT
    spotify_client_id: str = ""  # from the Spotify developer app; not a secret when using PKCE
    console_host: str = ""  # Allen & Heath console IP address
    console_family: str = "sq"  # "sq" or "dlive"
    video_default_output: str = "screen:0"  # display or route used for new video cues, e.g. "screen:1"
    video_routes: list = field(default_factory=list)  # [{"name", "output" (a display), "fit" ("full" or "fit")}]
    video_inputs: list = field(default_factory=list)  # [{"name", "device" (a camera's name)}]

    def next_number(self) -> str:
        numbers = []
        for cue in self.cues:
            try:
                numbers.append(int(float(cue.number)))
            except ValueError:
                continue
        return str(max(numbers, default=0) + 1)

    def save(self, path: Path, keep_backups: int = 20) -> None:
        if path.exists():
            _backup(path, keep_backups)
        path.write_text(self.to_json(), encoding="utf-8")

    def snapshot(self, path: Path, keep: int = 20) -> Path | None:
        """Write the current state into the backups folder without touching the show file."""
        folder = path.parent / BACKUP_FOLDER
        target = _backup_target(path)
        try:
            folder.mkdir(exist_ok=True)
            target.write_text(self.to_json(), encoding="utf-8")
            _prune(path, keep)
            return target
        except OSError:
            return None

    @property
    def lists(self) -> list[CueList]:
        """Never empty: a show always has somewhere to put cues."""
        if not self.cue_lists:
            self.cue_lists = _default_lists()
        return self.cue_lists

    @property
    def current(self) -> CueList:
        lists = self.lists
        if not 0 <= self.active_list < len(lists):
            self.active_list = 0
        return lists[self.active_list]

    @property
    def cues(self) -> list[Cue]:
        """The cues of whichever list or cart is showing."""
        return self.current.cues

    @cues.setter
    def cues(self, value: list) -> None:
        self.current.cues = list(value)

    def all_cues(self):
        """Every cue in the show, whichever list or cart it sits in."""
        return [cue for entry in self.lists for cue in entry.cues]

    def to_json(self) -> str:
        data = {
            "format_version": FORMAT_VERSION,
            "name": self.name,
            "cue_lists": [{"name": e.name, "kind": e.kind, "columns": e.columns,
                           "rows": e.rows, "cues": [asdict(c) for c in e.cues]}
                          for e in self.lists],
            "active_list": self.active_list,
            # Older builds only know this key, so the first list is written there too.
            "cues": [asdict(c) for c in self.lists[0].cues],
            "pads": [asdict(p) for p in self.pads],
            "radio": asdict(self.radio),
            "audio_patches": [asdict(p) for p in self.audio_patches],
            "midi_map": dict(self.midi_map),
            "controls": self.controls.to_dict(),
            "audition": self.audition.to_dict(),
            "osc_access": self.osc_access.to_dict(),
            "panic_duration": self.panic_duration,
            "duck_level": self.duck_level,
            "remote_port": self.remote_port,
            "spotify_client_id": self.spotify_client_id,
            "console_host": self.console_host,
            "console_family": self.console_family,
            "video_default_output": self.video_default_output,
            "video_routes": [dict(r) for r in self.video_routes],
            "video_inputs": [dict(p) for p in self.video_inputs],
        }
        return json.dumps(data, indent=2)

    @classmethod
    def load(cls, path: Path) -> "Show":
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("This is not a CueRunner show file.")
        cue_fields = set(Cue.__dataclass_fields__)
        pad_fields = set(Pad.__dataclass_fields__)
        radio_fields = set(RadioSettings.__dataclass_fields__)
        # A show written by another version, or edited by hand, may hold entries that do
        # not fit. Those are passed over so the rest of the show still opens.
        def cues_from(raw) -> list:
            return [cue for cue in (_build(Cue, c, cue_fields) for c in _entries(raw, "cues"))
                    if cue is not None]

        cue_lists = []
        for raw in _entries(data, "cue_lists"):
            kind = raw.get("kind") if raw.get("kind") in LIST_KINDS else "list"
            cue_lists.append(CueList(
                name=str(raw.get("name") or "Cue List"),
                kind=kind,
                cues=cues_from(raw),
                columns=max(1, int(raw.get("columns", CART_COLUMNS) or CART_COLUMNS)),
                rows=max(1, int(raw.get("rows", CART_ROWS) or CART_ROWS)),
            ))
        if not cue_lists:
            # A show from before lists existed: everything goes in one list.
            cue_lists = [CueList(cues=cues_from(data))]
        active = data.get("active_list", 0)
        active = active if isinstance(active, int) and 0 <= active < len(cue_lists) else 0
        pads = [pad for pad in (_build(Pad, p, pad_fields) for p in _entries(data, "pads"))
                if pad is not None]
        pads = (pads + _empty_pads())[:PAD_COUNT]
        radio_data = data.get("radio") if isinstance(data.get("radio"), dict) else {}
        radio = (_build(RadioSettings, radio_data, radio_fields) or RadioSettings())
        patch_fields = set(AudioPatch.__dataclass_fields__)
        patches = [patch for patch in
                   (_build(AudioPatch, p, patch_fields) for p in _entries(data, "audio_patches"))
                   if patch is not None]
        midi_map = data.get("midi_map") if isinstance(data.get("midi_map"), dict) else DEFAULT_MIDI_MAP
        try:
            duck_level = min(1.0, max(0.0, float(data.get("duck_level", DEFAULT_DUCK_LEVEL))))
        except (TypeError, ValueError):
            duck_level = DEFAULT_DUCK_LEVEL
        try:
            panic_duration = max(0.0, min(60.0, float(data.get("panic_duration", 1.0))))
        except (TypeError, ValueError):
            panic_duration = 1.0
        return cls(
            panic_duration=panic_duration,
            name=data.get("name", "Untitled Show"),
            cue_lists=cue_lists,
            active_list=active,
            pads=pads,
            radio=radio,
            audio_patches=patches or _default_patches(),
            midi_map=dict(midi_map),
            controls=Controls.from_dict(data.get("controls")),
            audition=Audition.from_dict(data.get("audition")),
            osc_access=OscAccess.from_dict(data.get("osc_access")),
            duck_level=duck_level,
            remote_port=int(data.get("remote_port", DEFAULT_REMOTE_PORT)),
            spotify_client_id=str(data.get("spotify_client_id", "")),
            console_host=str(data.get("console_host", "")),
            console_family=str(data.get("console_family", "sq")),
            video_default_output=str(data.get("video_default_output", "screen:0")),
            video_routes=[dict(r) for r in data.get("video_routes", []) if isinstance(r, dict)],
            video_inputs=[dict(p) for p in data.get("video_inputs", []) if isinstance(p, dict)],
        )
