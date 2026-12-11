"""The OSC dictionary: the messages CueRunner answers to from the network.

A desk sends these in a show, so a message that nearly matches must not fire, and a
message that should fire must not be blocked by a passcode typed in wrong.
"""

from __future__ import annotations

import os
from unittest import mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from cuerunner import osc, osc_dict  # noqa: E402
from cuerunner.osc_dict import OscAccess  # noqa: E402

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from cuerunner.model import Cue, Show  # noqa: E402
from cuerunner.osc_window import OscDictionary  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


# --- reading a message ------------------------------------------------
@pytest.mark.parametrize("address,command", [
    ("/go", "go"), ("/panic", "panic_all"), ("/stop", "stop"), ("/reset", "reset_all"),
    ("/pause", "pause_all"), ("/resume", "resume_all"), ("/hardStop", "hard_stop"),
    ("/playhead/next", "playhead_next"),
    ("/playhead/previousSequence", "playhead_previous_sequence"),
])
def test_a_workspace_message_runs_its_command(address, command):
    action = osc_dict.resolve(address)
    assert action is not None and action.command == command
    assert action.is_cue is False


def test_a_trailing_slash_is_forgiven():
    assert osc_dict.resolve("/go/").command == "go"


def test_a_message_that_nearly_matches_does_not_fire():
    """Half a match is worse than none: a show must not start on a typo."""
    for address in ("/GO", "/goo", "go", "/cue/1/", "/cue//start", "", "/", "nonsense"):
        assert osc_dict.resolve(address) is None, address


def test_a_cue_message_names_its_cue():
    action = osc_dict.resolve("/cue/3.5/start")
    assert action.command == "start"
    assert action.target == "3.5"
    assert action.is_cue is True


@pytest.mark.parametrize("identifier", ["selected", "playhead", "*"])
def test_a_cue_message_can_be_aimed_without_a_number(identifier):
    assert osc_dict.resolve(f"/cue/{identifier}/panic").target == identifier


def test_a_cue_command_nobody_knows_is_ignored():
    assert osc_dict.resolve("/cue/1/explode") is None


def test_a_pad_message_carries_its_number():
    action = osc_dict.resolve("/pad/7")
    assert action.command == "pad" and action.value == 7


def test_an_argument_comes_through():
    assert osc_dict.resolve("/go", ["pass"]).value == "pass"
    assert osc_dict.resolve("/go", [0.5]).value == 0.5
    assert osc_dict.resolve("/go").value is None


def test_the_dictionary_lists_every_message_it_answers_to():
    rows = dict(osc_dict.entries())
    assert "/go" in rows
    assert "/cue/{number}/start" in rows
    assert all(what.strip() for what in rows.values())


# --- who is allowed in ------------------------------------------------
def test_nothing_gets_in_until_it_is_turned_on():
    access = OscAccess()
    assert access.listen is False
    assert access.allows("/go") is False


def test_with_no_passcode_anything_in_the_dictionary_gets_in():
    assert OscAccess(listen=True).allows("/go") is True


def test_a_passcode_is_sent_as_the_first_argument():
    access = OscAccess(listen=True, passcode="pit")
    assert access.allows("/go", ["pit"]) is True
    assert access.allows("/go", ["wrong"]) is False
    assert access.allows("/go") is False


def test_panic_always_gets_through():
    """An emergency is the wrong moment to find out the passcode was typed in wrong."""
    access = OscAccess(listen=True, passcode="pit")
    for address in ("/panic", "/hardStop", "/stop"):
        assert access.allows(address) is True, address


def test_access_settings_survive_being_saved_and_loaded(tmp_path):
    show = Show()
    show.osc_access.listen = True
    show.osc_access.port = 53001
    show.osc_access.passcode = "pit"
    path = tmp_path / "show.cuerunner"
    show.save(path)
    back = Show.load(path)
    assert (back.osc_access.listen, back.osc_access.port, back.osc_access.passcode) \
        == (True, 53001, "pit")


def test_a_damaged_show_file_does_not_bring_anything_down():
    for rubbish in ("nope", [], {"port": "high"}, {"port": 0}, {"port": 99999}):
        access = OscAccess.from_dict(rubbish)
        assert 1 <= access.port <= 65535


# --- a real packet ----------------------------------------------------
def test_arguments_are_read_off_a_real_packet():
    packet = osc.encode("/cue/3/start", ["pit", 1])
    assert osc.decode_message(packet) == ("/cue/3/start", ["pit", 1])


def test_a_message_with_no_arguments_reads_as_none():
    assert osc.decode_message(osc.encode("/go", [])) == ("/go", [])


def test_a_float_argument_survives_the_trip():
    address, args = osc.decode_message(osc.encode("/go", [0.5]))
    assert address == "/go"
    assert args[0] == pytest.approx(0.5, abs=1e-6)


def test_rubbish_off_the_network_is_not_mistaken_for_a_message():
    for packet in (b"", b"hello", b"\x00\x00"):
        assert osc.decode_message(packet) is None


# --- the window answers --------------------------------------------
@pytest.fixture
def window(app):
    from cuerunner.main import MainWindow

    with mock.patch.object(MainWindow, "_open_default_output", lambda self: None), \
         mock.patch.object(QtWidgets.QDialog, "exec", lambda self: 0):
        w = MainWindow()
    w._editing = True
    w.show()
    w.show_model.osc_access.listen = True
    w.show_model.current.cues = [
        Cue(number=str(i + 1), name=f"Cue {i + 1}", kind="memo") for i in range(4)
    ]
    w._refresh_table()
    app.processEvents()
    yield w
    w._mark_saved()
    w.close()


def test_go_over_the_network_starts_the_cue_at_the_playhead(app, window):
    with mock.patch.object(type(window), "go") as went:
        window._on_osc_message("/go", [])
    assert went.called


def test_nothing_happens_while_osc_access_is_off(app, window):
    window.show_model.osc_access.listen = False
    with mock.patch.object(type(window), "go") as went:
        window._on_osc_message("/go", [])
    assert not went.called


def test_a_wrong_passcode_is_turned_away(app, window):
    window.show_model.osc_access.passcode = "pit"
    with mock.patch.object(type(window), "go") as went:
        window._on_osc_message("/go", ["nope"])
    assert not went.called
    with mock.patch.object(type(window), "go") as went:
        window._on_osc_message("/go", ["pit"])
    assert went.called


def test_panic_gets_through_without_the_passcode(app, window):
    window.show_model.osc_access.passcode = "pit"
    with mock.patch.object(type(window), "panic") as panicked:
        window._on_osc_message("/panic", [])
    assert panicked.called


def test_a_cue_can_be_started_by_its_number(app, window):
    with mock.patch.object(type(window), "go_row") as went:
        window._on_osc_message("/cue/3/start", [])
    assert went.call_args.args[0] == 2


def test_a_cue_number_nobody_has_starts_nothing(app, window):
    with mock.patch.object(type(window), "go_row") as went:
        window._on_osc_message("/cue/99/start", [])
    assert not went.called


def test_a_message_can_be_aimed_at_the_playhead(app, window):
    window.table.selectRow(2)
    with mock.patch.object(type(window), "go_row") as went:
        window._on_osc_message("/cue/playhead/start", [])
    assert went.call_args.args[0] == 2


def test_a_message_can_be_aimed_at_every_cue(app, window):
    with mock.patch.object(type(window), "go_row") as went:
        window._on_osc_message("/cue/*/start", [])
    assert went.call_count == 4


def test_a_cue_can_be_flagged_and_armed_from_the_network(app, window):
    window._on_osc_message("/cue/2/flag", [])
    assert window.show_model.cues[1].flagged is True
    window._on_osc_message("/cue/2/unflag", [])
    assert window.show_model.cues[1].flagged is False
    window._on_osc_message("/cue/2/disarm", [])
    assert window.show_model.cues[1].armed is False


def test_a_cue_can_be_auditioned_from_the_network(app, window):
    with mock.patch.object(type(window), "go_row") as went:
        window._on_osc_message("/cue/1/audition", [])
    assert went.call_args.kwargs["audition"] is True


def test_the_shows_own_message_wins_over_the_dictionary(app, window):
    """A desk mapped on the Controls page keeps working, whatever else /go means."""
    window.show_model.controls.set_osc("panic_all", "/go")
    with mock.patch.object(type(window), "panic") as panicked, \
         mock.patch.object(type(window), "go") as went:
        window._on_osc_message("/go", [])
    assert panicked.called
    assert not went.called


def test_capturing_still_comes_first(app, window):
    caught = []
    window._capture_next_osc(caught.append)
    with mock.patch.object(type(window), "go") as went:
        window._on_osc_message("/go", [])
    assert caught == ["/go"]
    assert not went.called


def test_starting_the_listener_turns_access_on(app, window):
    window.show_model.osc_access.listen = False
    window.show_model.osc_access.port = 0  # any free port
    window.start_osc_listen()
    try:
        assert window.show_model.osc_access.listen is True
        assert window._osc_server is not None
    finally:
        window.stop_osc_listen()


def test_the_listener_stops_cleanly(app, window):
    window.show_model.osc_access.port = 0
    window.start_osc_listen()
    window.stop_osc_listen()
    assert window._osc_server is None


# --- the dictionary window --------------------------------------------
def test_the_window_lists_everything(app):
    window = OscDictionary(53000)
    assert window.table.rowCount() == len(osc_dict.entries())
    window.close()


def test_searching_narrows_the_list(app):
    window = OscDictionary(53000)
    window.search.setText("playhead")
    app.processEvents()
    assert 0 < window.table.rowCount() < len(osc_dict.entries())
    for row in range(window.table.rowCount()):
        text = window.table.item(row, 0).text() + window.table.item(row, 1).text()
        assert "playhead" in text.lower()
    window.search.setText("")
    app.processEvents()
    assert window.table.rowCount() == len(osc_dict.entries())


def test_a_search_that_finds_nothing_shows_nothing(app):
    window = OscDictionary(53000)
    window.search.setText("zzzz")
    app.processEvents()
    assert window.table.rowCount() == 0
    window.close()


def test_the_port_is_named_so_it_can_be_typed_into_the_desk(app):
    window = OscDictionary(53999)
    labels = [w.text() for w in window.findChildren(QtWidgets.QLabel)]
    assert any("53999" in text for text in labels)
    window.close()


def test_a_message_can_be_copied(app):
    window = OscDictionary(53000)
    window.table.setCurrentCell(0, 0)
    window.copy_selected()
    from PySide6.QtGui import QGuiApplication

    assert QGuiApplication.clipboard().text() == window.table.item(0, 0).text()
    window.close()
