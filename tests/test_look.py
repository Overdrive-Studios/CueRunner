"""The look: one scheme everywhere, and a cue list that stays quiet when nothing runs.

Every window used to carry its own colours, so a dialog looked like a different app. They
all build on one shared sheet now, and these guard the parts of the look that are easy to
undo by accident.
"""

from __future__ import annotations

import os
import re
from unittest import mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from cuerunner import theme  # noqa: E402
from cuerunner.main import MAIN_QSS, MainWindow  # noqa: E402
from cuerunner.model import Cue  # noqa: E402
from cuerunner.patch_editor import EDITOR_QSS  # noqa: E402
from cuerunner.settings_ui import SETTINGS_QSS  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def window(app):
    with mock.patch.object(MainWindow, "_open_default_output", lambda self: None):
        w = MainWindow()
    for number in ("1", "2", "3"):
        cue = Cue(number=number, name=f"cue {number}", kind="memo")
        w.show_model.cues.append(cue)
    w._refresh_table()
    w.show()
    app.processEvents()
    yield w
    w._mark_saved()
    w.close()


# --- one scheme -------------------------------------------------------
@pytest.mark.parametrize("sheet", [MAIN_QSS, SETTINGS_QSS, EDITOR_QSS])
def test_every_window_builds_on_the_shared_sheet(sheet):
    assert sheet.startswith(theme.BASE_QSS)


def test_the_shared_sheet_covers_the_everyday_widgets():
    for rule in ("QPushButton", "QLineEdit", "QComboBox", "QCheckBox::indicator",
                 "QTabBar::tab", "QScrollBar", "QMenu", "QToolTip"):
        assert rule in theme.BASE_QSS, rule


def test_nothing_is_left_on_the_old_light_grey():
    """The scheme was one flat grey; the old values must not creep back in."""
    for gone in ("#3b3b3f", "#4a4a50", "#6a6a70", "#c9c3ef"):
        assert gone not in MAIN_QSS, gone


def test_the_palette_matches_the_sheet(app):
    """Checked on a stand-in: restyling a live app with every widget in it is slow."""
    from PySide6.QtGui import QPalette

    class Stub:
        def __init__(self) -> None:
            self.sheet = ""
            self.palette_set = None

        def setStyle(self, _name) -> None: ...

        def setPalette(self, palette) -> None:
            self.palette_set = palette

        def setStyleSheet(self, sheet) -> None:
            self.sheet = sheet

    stub = Stub()
    theme.apply_dark_theme(stub)
    assert stub.sheet == theme.BASE_QSS
    window = stub.palette_set.color(QPalette.ColorRole.Window)
    assert (window.red(), window.green(), window.blue()) == (0x16, 0x16, 0x1a)
    text = stub.palette_set.color(QPalette.ColorRole.WindowText)
    assert (text.red(), text.green(), text.blue()) == (0xec, 0xee, 0xf2)


# --- the cue list -----------------------------------------------------
def test_a_cue_that_is_not_running_shows_no_progress(window):
    for bar in window._row_bars:
        assert bar.property("running") is False


def test_the_running_cue_is_the_only_one_showing_progress(window):
    first, second = window._row_bars[0], window._row_bars[1]
    window._show_progress(first, True)
    assert first.property("running") is True
    assert second.property("running") is False


def test_a_progress_bar_is_wound_back_when_its_cue_stops(window):
    bar = window._row_bars[0]
    window._show_progress(bar, True)
    bar.setValue(70)
    window._show_progress(bar, False)
    assert bar.value() == 0


# --- the transport ----------------------------------------------------
def test_the_clock_uses_digits_of_one_width(window):
    """A clock whose digits differ in width shuffles sideways as the seconds tick.

    Measured rather than asked: QFontInfo's fixed-pitch answer is about the face Qt
    resolved to and has come back false on both macOS and Windows for fonts whose digits
    are perfectly even.
    """
    from cuerunner.main import _even_digits

    for label in (window.trt_label, window.track_label, window.remaining_label,
                  window.wall_label):
        assert _even_digits(label.font()), label.objectName()


def test_the_cue_on_standby_is_the_largest_thing_in_the_bar(window):
    name = re.search(r"QLabel#standbyName\s*\{([^}]*)\}", MAIN_QSS).group(1)
    tag = re.search(r"QLabel#standbyTag\s*\{([^}]*)\}", MAIN_QSS).group(1)
    size = lambda block: int(re.search(r"font-size:\s*(\d+)px", block).group(1))  # noqa: E731
    assert size(name) > size(tag)


def test_the_tag_says_what_is_happening(window):
    window._set_standby("STANDBY", "cue 1", "")
    assert window.standby_tag.text() == "STANDBY"
    assert window.now_label.text() == "cue 1"
    window._set_standby("NOW", "cue 2", "running")
    assert window.standby_tag.text() == "NOW"
    assert window.standby_tag.property("state") == "running"


def test_go_is_green_and_not_the_old_lavender():
    block = re.search(r"QPushButton#bigGo\s*\{([^}]*)\}", MAIN_QSS).group(1)
    colour = re.search(r"background:\s*(#[0-9a-fA-F]{6})", block).group(1)
    red, green, blue = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    assert green > red and green > blue


def test_the_cue_bar_is_a_row_of_its_own_under_the_transport(window):
    """The add buttons used to sit beside the transport with an ADD label.

    Every kind of cue is on its own bar now, so the label went with them.
    """
    labels = [w.text() for w in window.findChildren(QtWidgets.QLabel)
              if w.objectName() == "sectionLabel"]
    assert "TRANSPORT" in labels
    assert "ADD" not in labels
    bar = window.findChild(QtWidgets.QScrollArea, "cueBar")
    assert bar is not None
    assert bar.y() > window.stop_button.y(), "the cue bar sits under the transport"


def test_the_clock_still_gets_a_face_when_none_of_the_named_ones_are_there(app):
    """A Windows runner had none of the named faces, and there was no fallback."""
    import cuerunner.main as main_module

    with mock.patch.object(main_module, "_even_digits", return_value=False):
        font = main_module._figures(19)
    assert font.pointSize() > 0
    assert font.fixedPitch()  # asked for, even where nothing could be measured


def test_the_digit_measure_notices_when_widths_differ(app):
    """The measure has to be able to say no, or it guards nothing."""
    from PySide6.QtGui import QFont, QFontMetrics

    import cuerunner.main as main_module

    class Uneven(QFontMetrics):
        def horizontalAdvance(self, text, *args):  # noqa: N802 - Qt naming
            return 7 if text == "1" else 10

    with mock.patch.object(main_module, "QFontMetrics", Uneven):
        assert main_module._even_digits(QFont()) is False
