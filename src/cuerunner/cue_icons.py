"""Icons for the cue types, drawn rather than shipped as pictures.

A bar of twenty-odd buttons is only quicker than a menu if each one can be told apart at a
glance, which means a picture. Drawing them in code keeps them sharp at any scale and on
any screen, and keeps the app a single file to build.

Every icon is drawn inside a 100 by 100 box and scaled to whatever size is asked for, so
the shapes below can be read as percentages.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

# Each family of cue gets its own colour, so the bar reads as groups before it reads as
# twenty separate buttons: sound, picture, light, control, timing, structure.
COLOURS = {
    "audio": "#4ca3ff", "mic": "#4ca3ff", "spotify": "#4ca3ff",
    "video": "#b36cff", "camera": "#b36cff", "text": "#b36cff",
    "light": "#ffc24c",
    "fade": "#2fc4a0", "devamp": "#2fc4a0",
    "midi": "#ff8a4c", "midifile": "#ff8a4c", "osc": "#ff8a4c",
    "network": "#ff8a4c", "console": "#ff8a4c", "program": "#ff8a4c",
    "timecode": "#8a93a8", "wait": "#8a93a8",
    "target": "#8a93a8", "control": "#8a93a8",
    "group": "#6f8bff", "memo": "#8a93a8",
}
DEFAULT_COLOUR = "#9aa0ae"
_CACHE: dict[tuple[str, int], QIcon] = {}


def colour_for(kind: str) -> QColor:
    return QColor(COLOURS.get(kind, DEFAULT_COLOUR))


def icon_for(kind: str, size: int = 24) -> QIcon:
    """The icon for a cue kind, drawn once and then kept."""
    key = (kind, size)
    if key not in _CACHE:
        _CACHE[key] = QIcon(_draw(kind, size))
    return _CACHE[key]


def clear_cache() -> None:
    _CACHE.clear()


def _draw(kind: str, size: int) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.scale(size / 100, size / 100)
    colour = colour_for(kind)
    painter.setPen(QPen(colour, 8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    _SHAPES.get(kind, _memo)(painter, colour)
    painter.end()
    return pixmap


# --- the shapes -------------------------------------------------------
def _speaker(painter: QPainter, colour: QColor) -> None:
    painter.setBrush(QBrush(colour))
    painter.setPen(Qt.PenStyle.NoPen)
    cone = QPainterPath()
    cone.moveTo(14, 38)
    cone.lineTo(30, 38)
    cone.lineTo(50, 18)
    cone.lineTo(50, 82)
    cone.lineTo(30, 62)
    cone.lineTo(14, 62)
    cone.closeSubpath()
    painter.drawPath(cone)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(colour, 8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawArc(QRectF(44, 28, 34, 44), -60 * 16, 120 * 16)
    painter.drawArc(QRectF(52, 16, 40, 68), -55 * 16, 110 * 16)


def _mic(painter: QPainter, colour: QColor) -> None:
    painter.setBrush(QBrush(colour))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(QRectF(38, 10, 24, 46), 12, 12)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(colour, 8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawArc(QRectF(26, 34, 48, 44), 180 * 16, 180 * 16)
    painter.drawLine(QPointF(50, 78), QPointF(50, 92))


def _video(painter: QPainter, colour: QColor) -> None:
    painter.drawRoundedRect(QRectF(12, 22, 76, 56), 8, 8)
    painter.setBrush(QBrush(colour))
    painter.setPen(Qt.PenStyle.NoPen)
    play = QPainterPath()
    play.moveTo(42, 38)
    play.lineTo(66, 50)
    play.lineTo(42, 62)
    play.closeSubpath()
    painter.drawPath(play)


def _camera(painter: QPainter, colour: QColor) -> None:
    painter.drawRoundedRect(QRectF(10, 30, 60, 44), 8, 8)
    painter.setBrush(QBrush(colour))
    painter.setPen(Qt.PenStyle.NoPen)
    lens = QPainterPath()
    lens.moveTo(74, 44)
    lens.lineTo(92, 32)
    lens.lineTo(92, 72)
    lens.lineTo(74, 60)
    lens.closeSubpath()
    painter.drawPath(lens)


def _text(painter: QPainter, colour: QColor) -> None:
    painter.drawLine(QPointF(22, 26), QPointF(78, 26))
    painter.drawLine(QPointF(50, 26), QPointF(50, 80))


def _light(painter: QPainter, colour: QColor) -> None:
    painter.drawEllipse(QRectF(30, 14, 40, 40))
    painter.drawLine(QPointF(40, 62), QPointF(60, 62))
    painter.drawLine(QPointF(43, 76), QPointF(57, 76))
    painter.setPen(QPen(colour, 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for x1, y1, x2, y2 in ((12, 34, 2, 30), (88, 34, 98, 30), (20, 10, 12, 2), (80, 10, 88, 2)):
        painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))


def _fade(painter: QPainter, colour: QColor) -> None:
    painter.setBrush(QBrush(colour))
    painter.setPen(Qt.PenStyle.NoPen)
    ramp = QPainterPath()
    ramp.moveTo(12, 80)
    ramp.lineTo(88, 20)
    ramp.lineTo(88, 80)
    ramp.closeSubpath()
    painter.drawPath(ramp)


def _devamp(painter: QPainter, colour: QColor) -> None:
    painter.drawArc(QRectF(16, 24, 68, 52), 30 * 16, 300 * 16)
    painter.setPen(QPen(colour, 9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawLine(QPointF(68, 18), QPointF(90, 40))


def _midi(painter: QPainter, colour: QColor) -> None:
    painter.drawEllipse(QRectF(16, 16, 68, 68))
    painter.setBrush(QBrush(colour))
    painter.setPen(Qt.PenStyle.NoPen)
    for x, y in ((50, 30), (30, 44), (70, 44), (37, 64), (63, 64)):
        painter.drawEllipse(QPointF(x, y), 6, 6)


def _midifile(painter: QPainter, colour: QColor) -> None:
    painter.drawRoundedRect(QRectF(22, 10, 56, 80), 6, 6)
    painter.setBrush(QBrush(colour))
    painter.setPen(Qt.PenStyle.NoPen)
    for x, y in ((50, 34), (36, 48), (64, 48), (41, 66), (59, 66)):
        painter.drawEllipse(QPointF(x, y), 5, 5)


def _osc(painter: QPainter, colour: QColor) -> None:
    path = QPainterPath()
    path.moveTo(10, 50)
    path.cubicTo(28, 6, 44, 94, 60, 50)
    path.cubicTo(72, 18, 82, 70, 92, 50)
    painter.drawPath(path)


def _network(painter: QPainter, colour: QColor) -> None:
    painter.drawEllipse(QRectF(14, 14, 72, 72))
    painter.drawLine(QPointF(14, 50), QPointF(86, 50))
    painter.drawArc(QRectF(32, 14, 36, 72), -90 * 16, 180 * 16)
    painter.drawArc(QRectF(32, 14, 36, 72), 90 * 16, 180 * 16)


def _console(painter: QPainter, colour: QColor) -> None:
    for x in (26, 50, 74):
        painter.drawLine(QPointF(x, 14), QPointF(x, 86))
    painter.setBrush(QBrush(colour))
    painter.setPen(Qt.PenStyle.NoPen)
    for x, y in ((26, 62), (50, 34), (74, 52)):
        painter.drawRoundedRect(QRectF(x - 12, y - 7, 24, 14), 4, 4)


def _program(painter: QPainter, colour: QColor) -> None:
    painter.drawRoundedRect(QRectF(10, 20, 80, 60), 8, 8)
    painter.setPen(QPen(colour, 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin))
    painter.drawPolyline([QPointF(28, 40), QPointF(42, 50), QPointF(28, 60)])
    painter.drawLine(QPointF(52, 62), QPointF(72, 62))


def _timecode(painter: QPainter, colour: QColor) -> None:
    painter.drawEllipse(QRectF(14, 14, 72, 72))
    painter.setPen(QPen(colour, 8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawLine(QPointF(50, 50), QPointF(50, 28))
    painter.drawLine(QPointF(50, 50), QPointF(68, 60))


def _wait(painter: QPainter, colour: QColor) -> None:
    painter.setPen(QPen(colour, 8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin))
    painter.drawPolyline([QPointF(26, 12), QPointF(74, 12), QPointF(38, 50),
                          QPointF(74, 88), QPointF(26, 88), QPointF(62, 50),
                          QPointF(26, 12)])


def _target(painter: QPainter, colour: QColor) -> None:
    painter.drawEllipse(QRectF(18, 18, 64, 64))
    painter.drawEllipse(QRectF(38, 38, 24, 24))
    painter.setPen(QPen(colour, 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawLine(QPointF(50, 4), QPointF(50, 18))
    painter.drawLine(QPointF(50, 82), QPointF(50, 96))
    painter.drawLine(QPointF(4, 50), QPointF(18, 50))
    painter.drawLine(QPointF(82, 50), QPointF(96, 50))


def _control(painter: QPainter, colour: QColor) -> None:
    """A control cue drives other cues, so it is drawn as the transport it drives."""
    painter.setBrush(QBrush(colour))
    painter.setPen(Qt.PenStyle.NoPen)
    play = QPainterPath()
    play.moveTo(16, 26)
    play.lineTo(46, 50)
    play.lineTo(16, 74)
    play.closeSubpath()
    painter.drawPath(play)
    painter.drawRoundedRect(QRectF(58, 28, 28, 44), 5, 5)


def _group(painter: QPainter, colour: QColor) -> None:
    painter.drawRoundedRect(QRectF(10, 30, 58, 58), 8, 8)
    painter.setPen(QPen(colour, 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin))
    painter.drawPolyline([QPointF(32, 14), QPointF(88, 14), QPointF(88, 68)])


def _spotify(painter: QPainter, colour: QColor) -> None:
    painter.drawEllipse(QRectF(10, 10, 80, 80))
    painter.setPen(QPen(colour, 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawArc(QRectF(22, 24, 56, 40), 20 * 16, 140 * 16)
    painter.drawArc(QRectF(28, 42, 44, 32), 20 * 16, 140 * 16)
    painter.drawArc(QRectF(34, 58, 32, 26), 20 * 16, 140 * 16)


def _memo(painter: QPainter, colour: QColor) -> None:
    painter.drawRoundedRect(QRectF(18, 12, 64, 76), 8, 8)
    painter.setPen(QPen(colour, 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for y in (36, 52, 68):
        painter.drawLine(QPointF(32, y), QPointF(68 if y != 68 else 56, y))


_SHAPES = {
    "audio": _speaker, "mic": _mic, "video": _video, "camera": _camera, "text": _text,
    "light": _light, "fade": _fade, "devamp": _devamp, "midi": _midi,
    "midifile": _midifile, "osc": _osc, "network": _network, "console": _console,
    "program": _program, "timecode": _timecode, "wait": _wait, "target": _target,
    "control": _control, "group": _group, "spotify": _spotify, "memo": _memo,
}
