"""The cue bar: every kind of cue in one row, each with a picture.

Five named buttons and a menu holding the other sixteen meant knowing what was in the
menu before you could use it. They are all on the bar now, grouped by family.
"""

from __future__ import annotations

import os
from unittest import mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from cuerunner import cue_icons  # noqa: E402
from cuerunner.main import CUE_BAR, SPECIAL_KINDS, MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def quiet(app):
    """A special cue opens its editor as it is added. Answer it with Cancel."""
    with mock.patch.object(QtWidgets.QDialog, "exec", lambda self: 0):
        yield


@pytest.fixture
def window(app, quiet):
    with mock.patch.object(MainWindow, "_open_default_output", lambda self: None):
        w = MainWindow()
    w._editing = True
    w.show()
    app.processEvents()
    yield w
    w._mark_saved()
    w.close()


# --- what is on the bar -----------------------------------------------
def test_every_kind_of_cue_is_on_the_bar(window):
    on_bar = set(window.cue_buttons)
    for kind in SPECIAL_KINDS:
        assert kind in on_bar, kind
    for kind in ("audio", "video", "camera", "spotify", "console"):
        assert kind in on_bar, kind


def test_nothing_is_hidden_behind_a_menu_any_more(window):
    assert not hasattr(window, "more_cues_button")
    for kind, button in window.cue_buttons.items():
        assert button.menu() is None, kind


def test_each_button_carries_a_picture_and_a_name(window):
    for kind, button in window.cue_buttons.items():
        assert not button.icon().isNull(), kind
        assert button.text(), kind
        assert button.toolTip(), kind


def test_the_bar_is_in_the_order_the_table_says(window):
    assert list(window.cue_buttons) == [kind for kind, _, _ in CUE_BAR]


def test_no_kind_is_on_the_bar_twice():
    kinds = [kind for kind, _, _ in CUE_BAR]
    assert len(set(kinds)) == len(kinds)


# --- what pressing one does -------------------------------------------
@pytest.mark.parametrize("kind", [k for k, _, _ in CUE_BAR])
def test_a_button_adds_a_cue_of_its_kind(app, window, kind):
    window.cue_buttons[kind].click()
    app.processEvents()
    assert [c.kind for c in window.show_model.cues] == [kind]


@pytest.mark.parametrize("kind", [k for k, _, _ in CUE_BAR])
def test_adding_a_cue_never_opens_a_window(app, window, kind):
    """Tony: "I just want it to add like what qlab does. I don't want a separate window."

    Not a file picker, not a cue editor, not a question about which input to use.
    """
    opened = []
    with mock.patch.object(QtWidgets.QDialog, "exec", lambda self: opened.append(self) or 0),          mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                           staticmethod(lambda *a, **k: opened.append("file") or ("", ""))),          mock.patch.object(QtWidgets.QInputDialog, "getItem",
                           staticmethod(lambda *a, **k: opened.append("item") or ("", False))),          mock.patch.object(QtWidgets.QMessageBox, "information",
                           staticmethod(lambda *a, **k: opened.append("box"))):
        window.cue_buttons[kind].click()
        app.processEvents()
    assert not opened, f"adding a {kind} cue opened something"
    assert len(window.show_model.cues) == 1


def test_a_new_cue_is_selected_and_ready_to_be_named(app, window):
    window.cue_buttons["memo"].click()
    app.processEvents()
    assert window._selected_row() == 0
    assert window.insp_name.hasFocus(), "the cursor should be in the name, ready to type"


def test_a_new_cue_lands_under_the_one_that_was_selected(app, window):
    for kind in ("memo", "wait", "fade"):
        window.cue_buttons[kind].click()
        app.processEvents()
    assert [c.kind for c in window.show_model.cues] == ["memo", "wait", "fade"]
    window.table.selectRow(0)
    window.cue_buttons["osc"].click()
    app.processEvents()
    assert [c.kind for c in window.show_model.cues] == ["memo", "osc", "wait", "fade"]


def test_a_new_video_cue_already_knows_where_it_goes(app, window):
    window.cue_buttons["video"].click()
    app.processEvents()
    cue = window.show_model.cues[0]
    assert cue.kind == "video"
    assert cue.file == "", "a new cue starts empty; the file is set in the inspector"


def test_the_bar_still_works_from_an_empty_show(app, window):
    window.cue_buttons["memo"].click()
    window.cue_buttons["group"].click()
    app.processEvents()
    assert len(window.show_model.cues) == 2


# --- the pictures -----------------------------------------------------
@pytest.mark.parametrize("kind", [k for k, _, _ in CUE_BAR])
def test_every_kind_draws_a_picture_of_its_own(kind, app):
    icon = cue_icons.icon_for(kind, 24)
    assert not icon.isNull()
    assert not icon.pixmap(24, 24).toImage().isNull()


def test_two_kinds_do_not_draw_the_same_picture(app):
    seen = {}
    for kind, _, _ in CUE_BAR:
        data = cue_icons.icon_for(kind, 32).pixmap(32, 32).toImage().bits().tobytes()
        assert data not in seen, f"{kind} looks exactly like {seen.get(data)}"
        seen[data] = kind


def test_the_families_are_told_apart_by_colour():
    sound = cue_icons.colour_for("audio")
    picture = cue_icons.colour_for("video")
    light = cue_icons.colour_for("light")
    assert len({sound.name(), picture.name(), light.name()}) == 3
    assert cue_icons.colour_for("mic") == sound  # a mic is a sound cue


def test_a_kind_nobody_has_drawn_still_gets_something(app):
    icon = cue_icons.icon_for("no such kind", 24)
    assert not icon.isNull()
    assert cue_icons.colour_for("no such kind").name() == cue_icons.DEFAULT_COLOUR


def test_the_pictures_are_drawn_once_and_kept(app):
    cue_icons.clear_cache()
    first = cue_icons.icon_for("audio", 24)
    assert cue_icons.icon_for("audio", 24) is first
    assert cue_icons.icon_for("audio", 48) is not first
