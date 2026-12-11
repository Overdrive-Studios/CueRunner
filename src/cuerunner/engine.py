"""Audio engine: loads clips, mixes voices with fades, loops, ducking and channel routing.

Pure numpy, no audio device, so it can be tested without hardware. audio_io.py connects
the mixer to a sound card.
"""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np


@dataclass
class Clip:
    data: np.ndarray  # shape (frames, channels), float32, at the mixer's sample rate

    @property
    def frames(self) -> int:
        return int(self.data.shape[0])

    @property
    def channels(self) -> int:
        return int(self.data.shape[1])


def resample(data: np.ndarray, source_rate: int, target_rate: int) -> np.ndarray:
    """Linear resampling. Good enough for playback; not a studio-grade resampler."""
    if source_rate == target_rate or len(data) == 0:
        return data.astype(np.float32)
    count = max(1, round(len(data) * target_rate / source_rate))
    old_x = np.arange(len(data))
    new_x = np.linspace(0, len(data) - 1, count)
    channels = [np.interp(new_x, old_x, data[:, c]) for c in range(data.shape[1])]
    return np.stack(channels, axis=1).astype(np.float32)


def load_clip(path: str | Path, rate: int) -> Clip:
    """Decode a whole file into memory at the mixer's sample rate."""
    import soundfile as sf

    data, source_rate = sf.read(str(path), dtype="float32", always_2d=True)
    return Clip(np.ascontiguousarray(resample(data, int(source_rate), rate)))


def probe_duration_ms(path: str | Path) -> int:
    """Length of a file in milliseconds, read from its header without decoding it."""
    import soundfile as sf

    info = sf.info(str(path))
    return round(info.frames * 1000 / info.samplerate)


def output_gains(levels: list[float], mutes: list[bool], solos: list[bool],
                 out_channels: int) -> np.ndarray:
    """Per output gain from the Levels tab: dB faders, with mute and solo applied.

    Any solo silences every output that is not soloed, which is what a solo button is for.
    Mute wins over solo on the same output.
    """
    gains = np.ones(out_channels, dtype=np.float32)
    for index in range(out_channels):
        db = levels[index] if index < len(levels) else 0.0
        gains[index] = 0.0 if db <= -60 else float(10 ** (db / 20))
    if any(solos[:out_channels]):
        for index in range(out_channels):
            if not (index < len(solos) and solos[index]):
                gains[index] = 0.0
    for index in range(out_channels):
        if index < len(mutes) and mutes[index]:
            gains[index] = 0.0
    return gains


def route_matrix(route: list[list[int]], clip_channels: int, out_channels: int) -> np.ndarray:
    """Matrix from a cue's route: route[i] is the list of 1-based outputs that clip channel i goes to.

    An empty route uses the default. Outputs beyond the device's count are ignored. Clip channels
    with no entry in route stay silent.
    """
    if not route:
        return default_matrix(clip_channels, out_channels)
    matrix = np.zeros((clip_channels, out_channels), dtype=np.float32)
    for i in range(min(clip_channels, len(route))):
        for out in route[i]:
            if 1 <= out <= out_channels:
                matrix[i, out - 1] = 1.0
    return matrix


def parse_route(text: str, out_channels: int) -> list[list[int]]:
    """Parse "1 2" (clip 1 to output 1, clip 2 to output 2) or "1+2 3" (clip 1 to outputs 1 and 2).

    Empty text means the default routing. Raises ValueError with a readable message on bad input.
    """
    text = text.strip()
    if not text:
        return []
    route: list[list[int]] = []
    for group in text.split():
        outputs = []
        for part in group.split("+"):
            if not part.isdigit() or not 1 <= int(part) <= out_channels:
                raise ValueError(f"Output '{part}' must be a number from 1 to {out_channels}.")
            outputs.append(int(part))
        route.append(outputs)
    return route


def format_route(route: list[list[int]]) -> str:
    return " ".join("+".join(str(o) for o in group) for group in route)


def patch_stage(patch, rate: int, chain_for=None) -> PatchStage:
    """Build the running form of an audio output patch.

    chain_for turns a list of saved effects into something with a process() method; it is
    left out when effects are not wanted, such as in a quick test of the routing.
    """
    from cuerunner.model import routing_grid  # here, so the engine stays importable alone

    grid = routing_grid(patch)
    matrix = np.array(grid, dtype=np.float32) if grid else np.zeros((1, 1), dtype=np.float32)
    outs = patch.device_outputs()
    gains = output_gains(
        [0.0] * outs,  # dB, so zero is unity
        list(patch.device_mutes) + [False] * outs,
        list(patch.device_solos) + [False] * outs,
        outs,
    )
    return PatchStage(
        matrix=matrix,
        level=max(0.0, float(patch.level)),
        gains=gains,
        cue_chains=_chains(patch.cue_effects, patch.cue_groups, patch.outputs(), rate, chain_for),
        device_chains=_chains(patch.device_effects, patch.device_groups, outs, rate, chain_for),
    )


def _chains(effects: list, groups: list, count: int, rate: int, chain_for) -> list:
    """Work out which columns each output's effects run over, skipping the empty ones."""
    if chain_for is None:
        return []
    out = []
    index = 0
    while index < count:
        width = 2 if index < len(groups) and int(groups[index] or 1) == 2 else 1
        width = min(width, count - index)
        saved = effects[index] if index < len(effects) else None
        if saved:
            chain = chain_for(saved, rate, width)
            if chain is not None:
                out.append((index, width, chain))
        index += width
    return out


def default_matrix(clip_channels: int, out_channels: int) -> np.ndarray:
    """Routing from clip channels to output channels.

    Stereo clips map left and right to outputs 1 and 2. A mono clip goes to both of them.
    Anything beyond that can be routed by changing voice.matrix.
    """
    matrix = np.zeros((clip_channels, out_channels), dtype=np.float32)
    if clip_channels == 1:
        matrix[0, : min(2, out_channels)] = 1.0
    else:
        for i in range(min(clip_channels, out_channels)):
            matrix[i, i] = 1.0
    return matrix


@dataclass(eq=False)
class Voice:
    """One playing sound: a clip plus its position, gain, fades and routing."""

    clip: Clip
    matrix: np.ndarray
    loop: bool = False
    loop_start: int = 0  # frames; the loop wraps between loop_start and loop_end (0 end = clip end)
    loop_end: int = 0
    start: int = 0  # frames; where playback begins, and where a repeat goes back to
    end: int = 0  # frames; playback stops here (0 = the end of the clip). Set by a cue's end time.
    plays: int = 1  # how many times through; loop=True overrides this and plays forever
    rate: float = 1.0  # playback speed; 2.0 is twice as fast. Pitch rises with it.
    curve: str = "linear"  # fade shape: "linear", or "smooth" to ease in and out
    _plays_done: int = 0
    fx: Any = None  # an fx.EqChain applied to this voice, or None for no processing
    bed: bool = False  # bed voices are lowered while ducking is active
    gain: float = 1.0
    tag: Any = None  # for the UI, e.g. the Cue this voice is playing
    # Where this voice goes, as a cue route: route[i] is the 1-based outputs clip channel
    # i feeds. Empty means the cue's own route. An audition sets this so that moving a
    # fader rebuilds the matrix from where the voice is actually going, not from the cue.
    route: list = field(default_factory=list)
    position: float = 0.0  # in frames; fractional once the rate is not 1.0
    env: float = 1.0
    done: bool = False
    natural_end: bool = False  # reached the end of the clip without being stopped
    followed: bool = False
    stop_when_done: bool = False
    paused: bool = False  # a paused voice keeps its place and makes no sound until resumed
    preloaded: bool = False  # loaded by a Load cue: ready at its start, silent until its cue is run
    _fade_start: float = 1.0
    _fade_target: float = 1.0
    _fade_total: int = 0
    _fade_done: int = 0
    _fade_complete: bool = False

    def fade(self, target: float, seconds: float, rate: int, stop_when_done: bool = False) -> None:
        self._fade_start = self.env
        self._fade_target = target
        self._fade_total = max(0, round(seconds * rate))
        self._fade_done = 0
        self._fade_complete = False
        self.stop_when_done = stop_when_done
        if self._fade_total == 0:
            self.env = target
            self._fade_complete = True

    def envelope(self, n: int) -> np.ndarray:
        if self._fade_complete or self._fade_total == 0:
            return np.full(n, self.env, dtype=np.float32)
        steps = np.minimum(np.arange(1, n + 1) + self._fade_done, self._fade_total) / self._fade_total
        if self.curve == "smooth":
            steps = steps * steps * (3.0 - 2.0 * steps)  # ease in and out
        env = self._fade_start + (self._fade_target - self._fade_start) * steps
        self._fade_done = min(self._fade_total, self._fade_done + n)
        self.env = float(env[-1])
        if self._fade_done >= self._fade_total:
            self._fade_complete = True
            self.env = self._fade_target
        return env.astype(np.float32)

    def _end_frame(self) -> int:
        """Where this voice stops: its trim out, or the end of the clip."""
        if 0 < self.end <= self.clip.frames:
            return self.end
        return self.clip.frames

    def read(self, n: int) -> np.ndarray | None:
        length = self._end_frame()
        if length == 0 or (not self.loop and self.position >= length):
            return None
        step = max(float(self.rate), 0.01)
        index = self.position + np.arange(n) * step
        if self.loop:
            start, end = self._loop_bounds(length)
            span = end - start
            index = np.where(index >= end, start + (index - start) % span, index)
            nxt = self.position + n * step
            if nxt >= end:
                nxt = start + (nxt - start) % span
            self.position = nxt
        else:
            index = index[index < length]
            self.position += len(index) * step
            if self.position >= length:
                self.natural_end = True
        if step == 1.0:
            return self.clip.data[index.astype(np.int64)]
        return self._interpolate(index, length)

    def _interpolate(self, index: np.ndarray, length: int) -> np.ndarray:
        """Read between samples, so a changed rate does not sound grainy."""
        base = np.floor(index).astype(np.int64)
        nxt = np.minimum(base + 1, length - 1)
        frac = (index - base).astype(np.float32)[:, None]
        data = self.clip.data
        return (data[base] * (1.0 - frac) + data[nxt] * frac).astype(np.float32)

    def _loop_bounds(self, length: int) -> tuple[int, int]:
        end = self.loop_end if 0 < self.loop_end <= length else length
        start = min(max(self.loop_start, 0), end - 1)
        return start, end

    def should_end(self) -> bool:
        if self.stop_when_done and self._fade_complete:
            return True
        if self.loop or self.position < self._end_frame():
            return False
        if self._plays_done + 1 < max(self.plays, 1):
            # Another time through: go back to the start point rather than finishing.
            self._plays_done += 1
            self.position = self.start
            self.natural_end = False
            return False
        return True


class PatchStage:
    """What an audio output patch does on the way from the cue outputs to the sound card.

    In order: effects on each cue output, the routing matrix, effects on each device
    output, then the device mutes and solos and the patch's own level. Built once when
    the patch changes and then left alone, because this runs in the audio callback.
    """

    def __init__(self, matrix: np.ndarray, level: float = 1.0,
                 gains: np.ndarray | None = None,
                 cue_chains: list | None = None,
                 device_chains: list | None = None) -> None:
        self.matrix = matrix.astype(np.float32)
        self.level = float(level)
        self.gains = None if gains is None else gains.astype(np.float32)
        self.cue_chains = cue_chains or []  # (first column, how many, chain)
        self.device_chains = device_chains or []
        rows, columns = self.matrix.shape
        straight = rows == columns and np.array_equal(self.matrix, np.eye(rows, dtype=np.float32))
        self.pass_through = (straight and self.level == 1.0 and not self.cue_chains
                             and not self.device_chains
                             and (self.gains is None or bool(np.all(self.gains == 1.0))))

    def apply(self, block: np.ndarray) -> np.ndarray:
        """Carry a block of cue outputs through to device outputs."""
        if self.pass_through:
            return block
        block = _run_chains(block, self.cue_chains)
        out = block @ self.matrix
        out = _run_chains(out, self.device_chains)
        if self.gains is not None:
            out *= self.gains[None, :]
        if self.level != 1.0:
            out *= self.level
        return out


def _run_chains(block: np.ndarray, chains: list) -> np.ndarray:
    """Run each output's effects over its own column, or its pair of columns when grouped."""
    if not chains:
        return block
    out = block
    for start, width, chain in chains:
        stop = min(start + width, out.shape[1])
        if start >= out.shape[1] or chain is None:
            continue
        if out is block:
            out = block.copy()
        try:
            out[:, start:stop] = chain.process(out[:, start:stop])
        except Exception:
            pass  # a bad effect must never stop the show
    return out


class Mixer:
    def __init__(self, rate: int = 48000, out_channels: int = 2,
                 cue_outputs: int | None = None) -> None:
        self.rate = rate
        self.out_channels = out_channels
        # Cues play out of these; the patch carries them to the device's own outputs. With
        # no patch set up the two are the same thing and nothing extra happens.
        self.cue_outputs = int(cue_outputs or out_channels)
        self.patch: PatchStage | None = None
        self.paused = False
        self._voices: list[Voice] = []
        self._lock = threading.Lock()
        self._duck_target = 1.0
        self._duck_current = 1.0

    def add(self, voice: Voice) -> None:
        with self._lock:
            self._voices.append(voice)

    def voices(self) -> list[Voice]:
        with self._lock:
            return list(self._voices)

    def devamp(self, voice: Voice) -> None:
        """End the loop: the voice plays on from where it is to the end of its clip."""
        with self._lock:
            voice.loop = False

    def fade_out(self, voice: Voice, seconds: float) -> None:
        with self._lock:
            voice.fade(0.0, seconds, self.rate, stop_when_done=True)

    def kill(self, tag) -> None:
        """Stop every voice belonging to one cue immediately, with no fade (the Reset action)."""
        with self._lock:
            for voice in self._voices:
                if voice.tag is tag:
                    voice.done = True
            self._voices = [v for v in self._voices if not v.done]

    def clear(self) -> None:
        """Stop every voice immediately, with no fade."""
        with self._lock:
            for voice in self._voices:
                voice.done = True
            self._voices = []

    def set_ducked(self, ducked: bool, level: float = 0.3) -> None:
        """Lower bed voices to `level` (linear gain) while ducked, and restore them afterwards."""
        self._duck_target = level if ducked else 1.0

    def render(self, frames: int) -> np.ndarray:
        out = np.zeros((frames, self.cue_outputs), dtype=np.float32)
        with self._lock:
            if self.paused:
                return np.zeros((frames, self.out_channels), dtype=np.float32)
            self._duck_current += (self._duck_target - self._duck_current) * 0.2
            for voice in self._voices:
                if voice.done or voice.paused:
                    continue
                chunk = voice.read(frames)
                if chunk is not None:
                    if voice.fx is not None:
                        chunk = voice.fx.process(chunk)
                    env = voice.envelope(len(chunk))
                    gain = voice.gain * (self._duck_current if voice.bed else 1.0)
                    out[: len(chunk)] += (chunk * (env * gain)[:, None]) @ voice.matrix
                if voice.should_end():
                    voice.done = True
            self._voices = [v for v in self._voices if not v.done]
            patch = self.patch
        if patch is not None:
            out = patch.apply(out)
        if out.shape[1] != self.out_channels:  # a patch was changed mid-block
            fixed = np.zeros((frames, self.out_channels), dtype=np.float32)
            width = min(out.shape[1], self.out_channels)
            fixed[:, :width] = out[:, :width]
            out = fixed
        out = np.ascontiguousarray(out, dtype=np.float32)
        np.clip(out, -1.0, 1.0, out=out)
        return out


class LiveVoice(Voice):
    """A voice fed by live audio (talkback mic) instead of a decoded clip.

    Blocks are pushed in from the input thread and read out by the mixer. If the output falls
    behind, the oldest audio is dropped so latency cannot grow without limit.
    """

    MAX_BACKLOG_S = 0.2

    def __init__(self, channels: int, matrix: np.ndarray, rate: int, tag=None) -> None:
        super().__init__(clip=Clip(np.zeros((0, channels), dtype=np.float32)), matrix=matrix, tag=tag)
        self._rate = rate
        self._blocks: deque[np.ndarray] = deque()
        self._pending = np.zeros((0, channels), dtype=np.float32)
        self._lock = threading.Lock()

    def push(self, block: np.ndarray) -> None:
        with self._lock:
            self._blocks.append(np.asarray(block, dtype=np.float32).reshape(len(block), -1))

    def read(self, n: int) -> np.ndarray:
        with self._lock:
            while self._blocks:
                self._pending = np.concatenate([self._pending, self._blocks.popleft()])
            limit = int(self.MAX_BACKLOG_S * self._rate)
            if len(self._pending) > limit + n:
                self._pending = self._pending[-limit:]
            take = self._pending[:n]
            self._pending = self._pending[n:]
        if len(take) < n:
            take = np.concatenate([take, np.zeros((n - len(take), self.clip.channels), dtype=np.float32)])
        return take

    def should_end(self) -> bool:
        return self.done
