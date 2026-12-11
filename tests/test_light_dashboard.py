"""The Light Dashboard, and what a Fade cue can be pointed at.

The Audition tab is the part that matters: a light cue being auditioned must put its
levels on the screen and not one single channel on the rig.
"""

from __future__ import annotations

import os
from unittest import mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from cuerunner import audition as audition_model  # noqa: E402
from cuerunner.light_dashboard import (  # noqa: E402
    UNIVERSE_SIZE, LightDashboard, LightState, level_colour,
)
from cuerunner.model import Cue  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


# --- what is on each universe -----------------------------------------
def test_levels_are_remembered_per_node_and_universe():
    state = LightState()
    state.record("artnet", "10.0.0.5", 1, {1: 255})
    state.record("artnet", "10.0.0.5", 2, {1: 128})
    state.record("sacn", "", 1, {1: 64})
    assert len(state.universes()) == 3


def test_the_same_universe_is_updated_not_duplicated():
    state = LightState()
    state.record("artnet", "n", 1, {1: 255})
    state.record("artnet", "n", 1, {2: 128})
    assert len(state.universes()) == 1
    assert state.universes()[0].levels == {1: 255, 2: 128}


def test_a_later_cue_moves_a_channel_it_touches():
    state = LightState()
    state.record("artnet", "n", 1, {1: 255})
    state.record("artnet", "n", 1, {1: 0})
    assert state.universes()[0].levels[1] == 0
    assert state.universes()[0].lit == 0


@pytest.mark.parametrize("channel", [0, -1, UNIVERSE_SIZE + 1, 9999])
def test_a_channel_outside_a_universe_is_left_out(channel):
    state = LightState()
    state.record("artnet", "n", 1, {channel: 255})
    assert state.universes()[0].levels == {}


def test_a_level_outside_the_range_is_brought_back_in():
    state = LightState()
    state.record("artnet", "n", 1, {1: 500, 2: -10})
    assert state.universes()[0].levels == {1: 255, 2: 0}


def test_rubbish_levels_do_not_bring_anything_down():
    state = LightState()
    state.record("artnet", "n", 1, {"x": 5, 1: "bright", 2: None, 3: 100})
    assert state.universes()[0].levels == {3: 100}


def test_live_and_auditioned_levels_are_kept_apart():
    state = LightState()
    state.record("artnet", "n", 1, {1: 255})
    state.record("artnet", "n", 1, {1: 10}, auditioned=True)
    assert state.universes(auditioned=False)[0].levels == {1: 255}
    assert state.universes(auditioned=True)[0].levels == {1: 10}


def test_clearing_the_audition_leaves_the_rig_alone():
    state = LightState()
    state.record("artnet", "n", 1, {1: 255})
    state.record("artnet", "n", 1, {1: 10}, auditioned=True)
    state.clear(auditioned=True)
    assert state.universes(auditioned=True) == []
    assert state.universes()[0].levels == {1: 255}


def test_a_universe_says_where_it_is():
    state = LightState()
    universe = state.record("artnet", "10.0.0.5", 3, {})
    assert "10.0.0.5" in universe.label and "3" in universe.label
    broadcast = state.record("sacn", "", 1, {})
    assert "broadcast" in broadcast.label


def test_brightness_is_readable_at_a_glance():
    """A grid of numbers is slow to read; a grid of brightness is not."""
    out = level_colour(0)
    half = level_colour(128)
    full = level_colour(255)
    assert out.lightness() < half.lightness() < full.lightness()
    assert level_colour(999).lightness() == full.lightness()


# --- the window -------------------------------------------------------
@pytest.fixture
def dashboard(app):
    state = LightState()
    state.record("artnet", "10.0.0.5", 1, {1: 255, 17: 128})
    state.record("artnet", "10.0.0.5", 1, {100: 90}, auditioned=True)
    window = LightDashboard(state)
    window.show()
    app.processEvents()
    yield window
    window.close()


def test_the_window_has_a_live_tab_and_an_audition_tab(dashboard):
    assert [dashboard.tabs.tabText(i) for i in range(2)] == ["Live", "Audition"]


def test_the_grid_holds_a_whole_universe(dashboard):
    cells = dashboard.live.grid.rowCount() * dashboard.live.grid.columnCount()
    assert cells == UNIVERSE_SIZE


def test_a_channel_shows_its_level_where_it_belongs(dashboard):
    assert dashboard.live.grid.item(0, 0).text() == "255"   # channel 1
    assert dashboard.live.grid.item(1, 0).text() == "128"   # channel 17
    assert dashboard.live.grid.item(0, 1).text() == ""      # channel 2, untouched


def test_the_audition_tab_shows_the_audition_levels(dashboard):
    row, column = divmod(100 - 1, dashboard.audition.grid.columnCount())
    assert dashboard.audition.grid.item(row, column).text() == "90"
    assert dashboard.live.grid.item(row, column).text() == ""


def test_the_window_says_how_much_is_lit(dashboard):
    assert "2" in dashboard.live.summary.text()


def test_clearing_the_audition_empties_only_that_tab(app, dashboard):
    dashboard.clear_audition()
    app.processEvents()
    assert dashboard.audition.chooser.count() == 0
    assert dashboard.live.grid.item(0, 0).text() == "255"


def test_a_new_universe_appears_without_losing_the_one_being_looked_at(app, dashboard):
    dashboard.state.record("sacn", "", 9, {1: 60})
    dashboard.refresh()
    app.processEvents()
    assert dashboard.live.chooser.count() == 2
    assert dashboard.live.grid.item(0, 0).text() == "255", "it jumped to the new universe"


def test_a_dashboard_with_nothing_in_it_says_so(app):
    window = LightDashboard(LightState())
    assert window.live.chooser.count() == 0
    assert "no light cues" in window.live.summary.text().lower()
    window.close()


# --- a light cue being auditioned -------------------------------------
@pytest.fixture
def window(app):
    from cuerunner.main import MainWindow

    with mock.patch.object(MainWindow, "_open_default_output", lambda self: None), \
         mock.patch.object(QtWidgets.QDialog, "exec", lambda self: 0):
        w = MainWindow()
    w._editing = True
    w.show()
    w.show_model.current.cues = [
        Cue(number="1", name="House lights", kind="light", protocol="artnet",
            target="10.0.0.5", universe=1, text="1=255, 2=128"),
    ]
    w._refresh_table()
    app.processEvents()
    yield w
    w._mark_saved()
    w.close()


def test_a_light_cue_sends_dmx_and_shows_up_live(app, window):
    with mock.patch("cuerunner.artnet.send") as sent:
        window.go_row(0, audition=False)
    assert sent.called
    assert window._light.universes()[0].levels == {1: 255, 2: 128}


def test_an_auditioned_light_cue_sends_nothing_at_all(app, window):
    """Not one channel moves on the rig. That is the whole point."""
    with mock.patch("cuerunner.artnet.send") as sent, \
         mock.patch("cuerunner.sacn.send") as sent_sacn:
        window.go_row(0, audition=True)
    assert not sent.called
    assert not sent_sacn.called


def test_an_auditioned_light_cue_shows_up_on_the_audition_tab(app, window):
    with mock.patch("cuerunner.artnet.send"):
        window.go_row(0, audition=True)
    assert window._light.universes(auditioned=True)[0].levels == {1: 255, 2: 128}
    assert window._light.universes(auditioned=False) == []


def test_an_audition_does_not_change_where_the_next_real_cue_ramps_from(app, window):
    """Otherwise the next live cue would ramp from a level the rig has never been at."""
    with mock.patch("cuerunner.artnet.send"):
        window.go_row(0, audition=True)
    assert window._dmx_last == {}


def test_light_set_to_no_output_shows_nothing_either(app, window):
    window.show_model.audition.set_mode("light", audition_model.SILENT)
    with mock.patch("cuerunner.artnet.send") as sent:
        window.go_row(0, audition=True)
    assert not sent.called
    assert window._light.universes(auditioned=True) == []


def test_light_left_unchanged_still_goes_to_the_rig(app, window):
    window.show_model.audition.set_mode("light", audition_model.UNCHANGED)
    with mock.patch("cuerunner.artnet.send") as sent:
        window.go_row(0, audition=True)
    assert sent.called


def test_the_dashboard_opens_from_the_window(app, window):
    with mock.patch.object(QtWidgets.QDialog, "show"):
        window.show_light_dashboard()
    assert window._light_window is not None
    window._light_window.close()


# --- what a Fade cue points at ----------------------------------------
def _fade_show(window, app):
    from cuerunner.model import Cue as C

    window.show_model.current.cues = [
        C(number="1", name="Track", kind="audio", file="/x/a.wav"),
        C(number="2", name="Fader", kind="fade", target="1", level=0.0, seconds=0.0),
    ]
    window._refresh_table()
    app.processEvents()
    return window.show_model.cues


def test_a_fade_cue_starts_out_pointing_at_a_cue(app, window):
    cues = _fade_show(window, app)
    assert cues[1].target_type == "cue"


def test_option_t_cycles_what_a_fade_cue_points_at(app, window):
    cues = _fade_show(window, app)
    window.table.selectRow(1)
    seen = []
    for _ in range(4):
        window.cycle_target_type()
        seen.append(cues[1].target_type)
    assert seen == ["list", "output", "cue", "list"], "it should come back round"


def test_cycling_does_nothing_to_a_cue_that_has_no_target_type(app, window):
    cues = _fade_show(window, app)
    window.table.selectRow(0)
    window.cycle_target_type()
    assert cues[0].target_type == "cue", "an audio cue has nothing to cycle"


def test_the_cue_list_says_what_a_fade_is_pointed_at(app, window):
    cues = _fade_show(window, app)
    cues[1].target_type = "output"
    cues[1].target = "7"
    assert "output 7" in window._target_text(cues[1])
    cues[1].target_type = "list"
    cues[1].target = ""
    assert "cue list" in window._target_text(cues[1])


def test_a_fade_pointed_at_a_list_fades_everything_in_it(app, window):
    _fade_show(window, app)
    window.show_model.cues[1].target_type = "list"
    with mock.patch.object(type(window), "_fade_list") as faded:
        window._fade_cue(window.show_model.cues[1])
    assert faded.called


def test_a_fade_pointed_at_an_output_moves_that_output(app, window):
    from cuerunner.engine import Mixer

    window.mixer = Mixer(48000, 8, cue_outputs=8)
    _fade_show(window, app)
    cue = window.show_model.cues[1]
    cue.target_type = "output"
    cue.target = "1"
    with mock.patch.object(type(window), "_fade_patch_output") as faded:
        window._fade_cue(cue)
    assert faded.called
    assert faded.call_args.args[1] == 1


def test_a_fade_pointed_at_an_output_that_is_not_a_number_says_so(app, window):
    _fade_show(window, app)
    cue = window.show_model.cues[1]
    cue.target_type = "output"
    cue.target = "the left one"
    with mock.patch.object(type(window), "_cue_problem") as complained:
        window._fade_cue(cue)
    assert complained.called


def test_a_target_type_survives_being_saved_and_loaded(app, window, tmp_path):
    _fade_show(window, app)
    window.show_model.cues[1].target_type = "output"
    path = tmp_path / "show.cuerunner"
    window.show_model.save(path)
    from cuerunner.model import Show

    back = Show.load(path)
    assert back.cues[1].target_type == "output"
