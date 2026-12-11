"""OSC messages over UDP, so a cue can drive other software or hardware that listens for OSC.

A message is an address such as "/cue/1/start" plus arguments. Whole numbers are sent as int32,
other numbers as float32, and everything else as a string. Only the send side is needed here.
"""

from __future__ import annotations

import re
import socket
import struct

_INT = re.compile(r"^-?\d+$")
_FLOAT = re.compile(r"^-?\d*\.\d+$|^-?\d+\.\d*$")


def _string(text: str) -> bytes:
    raw = text.encode("utf-8") + b"\0"
    return raw + b"\0" * ((4 - len(raw) % 4) % 4)


def encode(address: str, args: list) -> bytes:
    if not address.startswith("/"):
        raise ValueError("An OSC address starts with /, for example /cue/1/start.")
    tags = ","
    payload = b""
    for arg in args:
        if isinstance(arg, bool):
            tags += "T" if arg else "F"
        elif isinstance(arg, int):
            tags += "i"
            payload += struct.pack(">i", arg)
        elif isinstance(arg, float):
            tags += "f"
            payload += struct.pack(">f", arg)
        else:
            tags += "s"
            payload += _string(str(arg))
    return _string(address) + _string(tags) + payload


def parse_message(text: str) -> tuple[str, list]:
    """'/fader/1 0.5 3 hello' -> ('/fader/1', [0.5, 3, 'hello'])."""
    parts = text.split()
    if not parts:
        raise ValueError("The OSC message is empty.")
    args: list = []
    for token in parts[1:]:
        if _INT.match(token):
            args.append(int(token))
        elif _FLOAT.match(token):
            args.append(float(token))
        else:
            args.append(token)
    return parts[0], args


def parse_target(text: str) -> tuple[str, int]:
    """'192.168.1.10:8000' -> ('192.168.1.10', 8000)."""
    host, sep, port = text.strip().rpartition(":")
    if not sep or not host or not port.isdigit():
        raise ValueError("The OSC target must look like 192.168.1.10:8000.")
    number = int(port)
    if not 1 <= number <= 65535:
        raise ValueError("The OSC port must be between 1 and 65535.")
    return host, number


def send(target: str, message: str) -> None:
    host, port = parse_target(target)
    address, args = parse_message(message)
    packet = encode(address, args)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.sendto(packet, (host, port))


# --- listening for OSC ------------------------------------------------

def decode_address(packet: bytes) -> str | None:
    """The address out of an incoming OSC packet, or None if it is not one.

    A bundle carries other messages inside it; the first one is taken, which is what a
    desk sending a single command in a bundle means.
    """
    if not packet:
        return None
    if packet[:8] == b"#bundle\x00":
        # 8 bytes of "#bundle", 8 of timetag, then size-prefixed messages.
        body = packet[16:]
        if len(body) < 4:
            return None
        return decode_address(body[4:])
    if packet[:1] != b"/":
        return None
    end = packet.find(b"\x00")
    address = (packet[:end] if end >= 0 else packet).decode("utf-8", "replace")
    return address or None


def _pad(size: int) -> int:
    """OSC pads every part out to a multiple of four bytes."""
    return (size + 3) // 4 * 4


def decode_message(packet: bytes) -> tuple[str, list] | None:
    """The address and arguments out of an incoming OSC packet.

    A desk sends a passcode or a level as an argument, so the arguments matter as much as
    the address. Types that are not understood are skipped rather than failing the whole
    message, because the part that is understood is usually the part that matters.
    """
    address = decode_address(packet)
    if address is None:
        return None
    if packet[:8] == b"#bundle\x00":
        body = packet[16:]
        return decode_message(body[4:]) if len(body) >= 4 else (address, [])
    end = packet.find(b"\x00")
    if end < 0:
        return (address, [])
    at = _pad(end + 1)
    tags = b""
    if packet[at:at + 1] == b",":
        stop = packet.find(b"\x00", at)
        if stop < 0:
            return (address, [])
        tags = packet[at + 1:stop]
        at = _pad(stop + 1)
    args: list = []
    for tag in tags.decode("ascii", "replace"):
        if tag in ("i", "f") and at + 4 <= len(packet):
            chunk = packet[at:at + 4]
            args.append(struct.unpack(">i" if tag == "i" else ">f", chunk)[0])
            at += 4
        elif tag == "s":
            stop = packet.find(b"\x00", at)
            if stop < 0:
                break
            args.append(packet[at:stop].decode("utf-8", "replace"))
            at = _pad(stop + 1)
        elif tag == "T":
            args.append(True)
        elif tag == "F":
            args.append(False)
        else:
            break  # a type we do not read; the rest cannot be found without its length
    return (address, args)


class OscServer:
    """Listens for OSC on a UDP port and hands each address to a callback.

    The callback is handed the address and its arguments. It runs on the listening
    thread, so it should only put them on a queue; the window drains it on its own thread.
    """

    def __init__(self, port: int, on_message) -> None:
        import threading

        self.port = int(port)
        self._on_message = on_message
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("", self.port))
        self._sock.settimeout(0.3)
        self._running = True
        self._thread = threading.Thread(target=self._run, name="osc-in", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while self._running:
            try:
                packet, _ = self._sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                return
            found = decode_message(packet)
            if found:
                try:
                    self._on_message(found[0], found[1])
                except Exception:
                    pass  # a bad message never stops the listener

    def close(self) -> None:
        self._running = False
        try:
            self._sock.close()
        except OSError:
            pass
        self._thread.join(timeout=1.0)
