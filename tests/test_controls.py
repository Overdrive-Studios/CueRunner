"""Workspace controls: the keyboard, MIDI and OSC messages that drive the show.

Tony asked for QLab's Controls settings page. The matching is the part that has to be
right: a footswitch that sends the wrong thing in a show is worse than one that sends
nothing, so every rule in the byte columns is checked here.
"""

from __future__ import annotations

import os
from types import SimpleNamespace
from unittest import mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from cuerunner import controls as c  # noqa: E402
from cuerunner.controls import Controls  # noqa: E402

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from cuerunner import controls_ui  # noqa: E402
from cuerunner.model import Show  # noqa: E402


def note(kind="note_on", note=60, velocity=100, channel=0):
    return SimpleNamespace(type=kind, note=note, velocity=velocity, channel=channel)


def cc(control=7, value=127, channel=0):
    return SimpleNamespace(type="control_change", control=control, value=value, channel=channel)


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


# --- what the page covers ---------------------------------------------
def test_the_fifteen_workspace_commands_are_all_there():
    labels = [label for _, label in c.COMMANDS]
    assert labels[0] == "GO"
    for expected in ("Panic Selected", "Playhead Next Sequence", "Reset All"):
        assert expected in labels
    assert len(c.COMMANDS) == 15


def test_escape_is_not_something_a_show_can_change():
    assert "panic_all" not in c.DEFAULT_KEYS
    assert "hard_stop" not in c.DEFAULT_KEYS


def test_the_defaults_are_qlabs_own():
    assert c.DEFAULT_KEYS["go"] == "Space"
    assert c.DEFAULT_KEYS["panic_selected"] == "S"
    assert c.DEFAULT_KEYS["pause_all"] == "["
    assert c.DEFAULT_KEYS["edit_cue_name"] == "Q"
    assert c.DEFAULT_KEYS["cycle_target_type"] == "Alt+T"


def test_a_key_can_be_changed_and_taken_away():
    controls = Controls()
    controls.set_key("go", "Return")
    assert controls.key_for("go") == "Return"
    controls.set_key("go", "")
    assert controls.key_for("go") == ""


def test_two_commands_on_one_key_are_reported_but_not_stopped():
    """QLab lets you do it deliberately, so this is something to show, not to refuse."""
    controls = Controls()
    controls.set_key("go", "S")
    assert controls.clashes() == {"S": ["go", "panic_selected"]}


# --- the byte columns -------------------------------------------------
@pytest.mark.parametrize("rule,value,expected", [
    ("", 64, True), ("any", 64, True), ("ANY", 0, True),
    ("64", 64, True), ("64", 65, False),
    (">64", 65, True), (">64", 64, False), (">64", 127, True),
    ("<32", 31, True), ("<32", 32, False),
    (" > 10 ", 11, True),
    ("rubbish", 64, False),
])
def test_a_byte_rule_matches_what_it_should(rule, value, expected):
    assert c.byte_matches(rule, value) is expected


@pytest.mark.parametrize("rule,ok", [
    ("", True), ("any", True), ("0", True), ("127", True),
    ("128", False), ("-1", False), (">200", False), ("hello", False),
])
def test_only_sensible_rules_are_accepted(rule, ok):
    assert c.valid_byte(rule) is ok


# --- matching a MIDI message ------------------------------------------
def test_nothing_happens_until_voice_messages_are_switched_on():
    controls = Controls()
    controls.set_voice("go", "note_on", "60", "any")
    assert c.command_for_message(controls, note()) is None
    controls.use_voice = True
    assert c.command_for_message(controls, note()) == "go"


def test_a_message_on_another_channel_is_ignored():
    controls = Controls(use_voice=True, midi_channel=3)
    controls.set_voice("go", "note_on", "60", "any")
    assert c.command_for_message(controls, note(channel=2)) == "go"   # channel 3, 1-based
    assert c.command_for_message(controls, note(channel=5)) is None


def test_any_channel_takes_everything():
    controls = Controls(use_voice=True, midi_channel=0)
    controls.set_voice("go", "note_on", "60", "any")
    assert c.command_for_message(controls, note(channel=9)) == "go"


def test_a_note_off_is_told_apart_from_a_note_on():
    controls = Controls(use_voice=True)
    controls.set_voice("go", "note_on", "60", "any")
    controls.set_voice("panic_all", "note_off", "60", "any")
    assert c.command_for_message(controls, note()) == "go"
    assert c.command_for_message(controls, note(kind="note_off", velocity=0)) == "panic_all"


def test_a_note_on_with_no_velocity_is_a_note_off():
    """Most keyboards release a note that way, so a show that did not know would hang."""
    controls = Controls(use_voice=True)
    controls.set_voice("panic_all", "note_off", "60", "any")
    assert c.command_for_message(controls, note(velocity=0)) == "panic_all"


def test_a_velocity_range_keeps_a_soft_press_from_firing():
    controls = Controls(use_voice=True)
    controls.set_voice("go", "note_on", "60", ">100")
    assert c.command_for_message(controls, note(velocity=127)) == "go"
    assert c.command_for_message(controls, note(velocity=40)) is None


def test_a_program_change_ignores_its_second_byte():
    controls = Controls(use_voice=True)
    controls.set_voice("go", "program_change", "5", "99")
    message = SimpleNamespace(type="program_change", program=5, channel=0)
    assert c.command_for_message(controls, message) == "go"


def test_a_control_change_matches_on_number_and_value():
    controls = Controls(use_voice=True)
    controls.set_voice("pause_all", "control_change", "7", ">64")
    assert c.command_for_message(controls, cc(7, 127)) == "pause_all"
    assert c.command_for_message(controls, cc(7, 10)) is None
    assert c.command_for_message(controls, cc(8, 127)) is None


def test_a_message_nobody_asked_for_runs_nothing():
    controls = Controls(use_voice=True)
    assert c.command_for_message(controls, note()) is None
    assert c.command_for_message(controls, SimpleNamespace(type="clock")) is None


# --- MIDI Show Control ------------------------------------------------
def msc(command, device=0, category=0x01, number=b""):
    return bytes([0xF0, 0x7F, device, 0x02, category, command]) + number + b"\xf7"


def test_msc_is_off_until_it_is_switched_on():
    controls = Controls()
    assert c.msc_command(controls, msc(0x01)) is None
    controls.use_msc = True
    assert c.msc_command(controls, msc(0x01)) == ("go", "")


@pytest.mark.parametrize("code,command", [
    (0x01, "go"), (0x02, "pause_all"), (0x03, "resume_all"), (0x05, "load_selected"),
    (0x08, "panic_all"), (0x0A, "reset_all"), (0x11, "playhead_next"),
    (0x12, "playhead_previous"), (0x13, "playhead_next_sequence"),
    (0x14, "playhead_previous_sequence"),
])
def test_every_msc_command_lands_where_the_manual_says(code, command):
    controls = Controls(use_msc=True)
    assert c.msc_command(controls, msc(code)) == (command, "")


def test_msc_go_can_aim_at_one_cue_by_number():
    controls = Controls(use_msc=True)
    assert c.msc_command(controls, msc(0x01, number=b"3.5")) == ("go", "3.5")


def test_a_message_for_another_device_is_ignored():
    controls = Controls(use_msc=True, msc_device_id=4)
    assert c.msc_command(controls, msc(0x01, device=4)) == ("go", "")
    assert c.msc_command(controls, msc(0x01, device=5)) is None


def test_the_all_call_reaches_every_device():
    controls = Controls(use_msc=True, msc_device_id=4)
    assert c.msc_command(controls, msc(0x01, device=0x7F)) == ("go", "")


def test_a_category_the_show_does_not_answer_to_is_ignored():
    controls = Controls(use_msc=True)
    assert c.msc_command(controls, msc(0x01, category=0x60)) is None   # pyrotechnics
    assert c.msc_command(controls, msc(0x01, category=0x10)) == ("go", "")  # sound


def test_a_message_without_its_framing_still_reads():
    """A MIDI library hands over the inside of a sysex without the F0 and F7."""
    controls = Controls(use_msc=True)
    assert c.msc_command(controls, bytes([0x7F, 0x00, 0x02, 0x01, 0x01])) == ("go", "")


def test_rubbish_is_not_mistaken_for_a_message():
    controls = Controls(use_msc=True)
    for raw in (b"", b"\xf0\xf7", bytes([0x7F, 0x00, 0x03, 0x01, 0x01]), bytes(range(5))):
        assert c.msc_command(controls, raw) is None


# --- OSC --------------------------------------------------------------
def test_an_osc_address_runs_the_command_it_was_given_to():
    controls = Controls()
    controls.set_osc("go", "/desk/go")
    assert c.command_for_osc(controls, "/desk/go") == "go"
    assert c.command_for_osc(controls, "/desk/stop") is None
    assert c.command_for_osc(controls, "") is None


def test_clearing_an_address_removes_it():
    controls = Controls()
    controls.set_osc("go", "/desk/go")
    controls.set_osc("go", "  ")
    assert controls.osc_for("go") == ""
    assert c.command_for_osc(controls, "/desk/go") is None


def test_an_address_is_read_out_of_a_real_packet():
    from cuerunner import osc

    assert osc.decode_address(osc.encode("/desk/go", [])) == "/desk/go"
    assert osc.decode_address(b"not osc") is None
    assert osc.decode_address(b"") is None


def test_the_listener_hears_a_message(app):
    import queue
    import socket

    from cuerunner import osc

    heard: queue.Queue[str] = queue.Queue()
    server = osc.OscServer(0, heard.put)
    port = server._sock.getsockname()[1]
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
            sender.sendto(osc.encode("/desk/go", []), ("127.0.0.1", port))
        assert heard.get(timeout=3) == "/desk/go"
    finally:
        server.close()


# --- saving -----------------------------------------------------------
def test_controls_survive_being_saved_and_loaded(tmp_path):
    show = Show()
    show.controls.set_key("go", "Return")
    show.controls.set_voice("panic_all", "control_change", "7", ">64")
    show.controls.set_osc("reset_all", "/desk/reset")
    show.controls.use_msc = True
    show.controls.msc_device_id = 12
    show.controls.use_voice = True
    show.controls.midi_channel = 5
    path = tmp_path / "show.cuerunner"
    show.save(path)
    back = Show.load(path)
    assert back.controls.key_for("go") == "Return"
    assert back.controls.voice_for("panic_all") == ["control_change", "7", ">64"]
    assert back.controls.osc_for("reset_all") == "/desk/reset"
    assert back.controls.use_msc is True
    assert back.controls.msc_device_id == 12
    assert back.controls.midi_channel == 5


def test_an_older_show_gets_the_default_keys(tmp_path):
    """A show saved before this page existed opens with QLab's own defaults."""
    import json

    path = tmp_path / "old.cuerunner"
    path.write_text(json.dumps({"name": "Old", "cues": []}))
    show = Show.load(path)
    assert show.controls.key_for("go") == "Space"
    assert show.controls.use_msc is False


def test_a_damaged_show_file_does_not_bring_anything_down():
    for rubbish in ("not a dict", [], {"keys": "nope"}, {"voice": {"go": "nope"}},
                    {"osc": {"nothing": "/x"}}, {"midi_channel": "twelve"},
                    {"msc_device_id": 9999}, {"keys": {"made_up": "X"}}):
        controls = Controls.from_dict(rubbish)
        assert controls.key_for("go") == "Space"
        assert 0 <= controls.msc_device_id <= 127
        assert 0 <= controls.midi_channel <= 16
        assert "made_up" not in controls.keys


# --- the page ---------------------------------------------------------
@pytest.fixture
def page(app):
    widget = controls_ui.ControlsPage(Controls())
    widget.show()
    app.processEvents()
    yield widget
    widget.close()


def test_the_page_has_the_three_tabs(page):
    assert [page.tabs.tabText(i) for i in range(3)] == ["Keyboard", "Workspace MIDI", "OSC"]


def test_every_shortcut_has_a_field_and_a_way_to_clear_it(page):
    assert set(page.keyboard.rows) == set(c.SHORTCUT_NAMES)
    for name, row in page.keyboard.rows.items():
        assert row.edit.keySequence().toString() or not c.DEFAULT_KEYS[name]


def test_typing_a_shortcut_changes_it(app, page):
    from PySide6.QtGui import QKeySequence

    page.keyboard.rows["go"].edit.setKeySequence(QKeySequence("Return"))
    app.processEvents()
    assert page.values().key_for("go") == "Return"


def test_the_clear_button_takes_a_shortcut_away(app, page):
    page.keyboard.rows["panic_selected"].clear.click()
    app.processEvents()
    assert page.values().key_for("panic_selected") == ""


def test_the_page_edits_a_copy_so_cancel_really_cancels(app):
    original = Controls()
    widget = controls_ui.ControlsPage(original)
    widget.keyboard.rows["go"].clear.click()
    app.processEvents()
    assert original.key_for("go") == "Space"
    widget.close()


def test_every_command_has_a_midi_row_and_an_osc_row(page):
    for command, _ in c.COMMANDS:
        assert command in page.midi.types
        assert command in page.osc.fields


def test_the_voice_table_is_dead_until_it_is_switched_on(app, page):
    assert page.midi.table.isEnabled() is False
    page.midi.use_voice.setChecked(True)
    app.processEvents()
    assert page.midi.table.isEnabled() is True
    assert page.values().use_voice is True


def test_a_captured_message_fills_its_row_in(app, page):
    page.midi.show_captured("go", ("note_on", 60, 100))
    app.processEvents()
    assert page.values().voice_for("go") == ["note_on", "60", "100"]
    assert page.values().use_voice is True, "capturing switches voice messages on"


def test_a_captured_program_change_leaves_the_second_byte_alone(app, page):
    page.midi.show_captured("go", ("program_change", 5, 0))
    app.processEvents()
    assert page.values().voice_for("go")[:2] == ["program_change", "5"]
    assert page.values().voice_for("go")[2] == ""


def test_a_byte_that_makes_no_sense_is_refused(app, page):
    page.midi.types["go"].setCurrentIndex(1)
    page.midi.byte1["go"].setText("500")
    with mock.patch.object(QtWidgets.QMessageBox, "information") as box:
        page.midi._store("go")
    assert box.called
    assert page.midi.byte1["go"].text() == ""


def test_an_osc_address_typed_in_is_kept(app, page):
    page.osc.fields["reset_all"].setText("/desk/reset")
    page.osc._store("reset_all")
    assert page.values().osc_for("reset_all") == "/desk/reset"


def test_nothing_comes_in_over_osc_until_access_is_turned_on(app, window):
    """A network full of other people's consoles should not be able to start a show."""
    window.show_model.controls.set_osc("panic_all", "/desk/panic")
    assert window.show_model.osc_access.listen is False
    with mock.patch.object(type(window), "panic") as panicked:
        window._on_osc_message("/desk/panic")
    assert not panicked.called


def test_a_captured_osc_message_fills_its_row_in(app, page):
    page.osc.show_captured("panic_all", "/desk/panic")
    assert page.values().osc_for("panic_all") == "/desk/panic"


def test_importing_a_file_fills_the_whole_page_in(app, page, tmp_path):
    import json

    other = Controls()
    other.set_key("go", "Return")
    other.set_osc("go", "/in/go")
    other.set_voice("go", "note_on", "7", "any")
    other.use_voice = True
    other.midi_channel = 9
    path = tmp_path / "controls.json"
    path.write_text(json.dumps(other.to_dict()))
    with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                           return_value=(str(path), "")):
        page.import_from_file()
    app.processEvents()
    assert page.values().key_for("go") == "Return"
    assert page.osc.fields["go"].text() == "/in/go"
    assert page.midi.types["go"].currentData() == "note_on"
    assert page.midi.channel.currentData() == 9


def test_exporting_and_importing_come_back_the_same(app, page, tmp_path):
    path = tmp_path / "out.json"
    page.keyboard.rows["go"].clear.click()
    page.osc.fields["go"].setText("/x")
    page.osc._store("go")
    app.processEvents()
    with mock.patch.object(QtWidgets.QFileDialog, "getSaveFileName",
                           return_value=(str(path), "")):
        page.export_to_file()
    fresh = controls_ui.ControlsPage(Controls())
    with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileName",
                           return_value=(str(path), "")):
        fresh.import_from_file()
    assert fresh.values().key_for("go") == ""
    assert fresh.values().osc_for("go") == "/x"
    fresh.close()


def test_no_note_on_the_page_is_cut_off(app, page):
    """Tony's photo of the Settings notes running off the window. Not again."""
    from PySide6.QtWidgets import QLabel

    page.resize(980, 640)
    app.processEvents()
    for label in page.findChildren(QLabel):
        if label.objectName() != "controlNote" or not label.isVisible():
            continue
        needed = label.heightForWidth(label.width())
        assert label.height() >= needed, f"cut off: {label.text()[:40]}"


# --- the window answers to them ---------------------------------------
@pytest.fixture
def window(app):
    from cuerunner.main import MainWindow

    with mock.patch.object(MainWindow, "_open_default_output", lambda self: None), \
         mock.patch.object(QtWidgets.QDialog, "exec", lambda self: 0):
        w = MainWindow()
    w._editing = True
    w.show()
    for number in range(1, 5):
        w.add_cue_from_path(f"/x/{number}.wav") if hasattr(w, "add_cue_from_path") else None
    app.processEvents()
    yield w
    w._mark_saved()
    w.close()


def _with_cues(window, app, count=4):
    from cuerunner.model import Cue

    window.show_model.current.cues = [
        Cue(number=str(i + 1), name=f"Cue {i + 1}", kind="memo") for i in range(count)
    ]
    window._refresh_table()
    app.processEvents()
    return window.show_model.cues


def test_a_midi_message_the_show_knows_runs_its_command(app, window):
    window.show_model.controls.use_voice = True
    window.show_model.controls.set_voice("panic_all", "note_on", "60", "any")
    with mock.patch.object(type(window), "panic") as panicked:
        window._on_midi_message(note())
        app.processEvents()
    assert panicked.called


def test_a_midi_message_it_does_not_know_runs_nothing(app, window):
    window.show_model.controls.use_voice = True
    with mock.patch.object(type(window), "panic") as panicked:
        window._on_midi_message(note())
    assert not panicked.called


def test_an_osc_message_runs_its_command(app, window):
    window.show_model.osc_access.listen = True
    window.show_model.controls.set_osc("panic_all", "/desk/panic")
    with mock.patch.object(type(window), "panic") as panicked:
        window._on_osc_message("/desk/panic")
    assert panicked.called


def test_show_control_runs_its_command(app, window):
    window.show_model.controls.use_msc = True
    with mock.patch.object(type(window), "panic") as panicked:
        window._on_midi_message(SimpleNamespace(
            type="sysex", data=bytes([0x7F, 0x00, 0x02, 0x01, 0x08])))
    assert panicked.called


def test_show_control_can_aim_go_at_one_cue(app, window):
    cues = _with_cues(window, app)
    window.show_model.controls.use_msc = True
    with mock.patch.object(type(window), "go_row") as went:
        window._on_midi_message(SimpleNamespace(
            type="sysex", data=bytes([0x7F, 0x00, 0x02, 0x01, 0x01]) + b"3"))
    assert went.called and went.call_args.args[0] == 2, cues[2].number


def test_a_captured_message_does_not_also_run_the_show(app, window):
    """While a row is waiting for a message, the next one fills it in and nothing else."""
    window.show_model.controls.use_voice = True
    window.show_model.controls.set_voice("panic_all", "note_on", "60", "any")
    caught = []
    window._capture_next_midi(caught.append)
    with mock.patch.object(type(window), "panic") as panicked:
        window._on_midi_message(note())
    assert caught == [("note_on", 60, 100)]
    assert not panicked.called
    # and the one after it goes back to running the show
    with mock.patch.object(type(window), "panic") as panicked:
        window._on_midi_message(note())
    assert panicked.called


def test_the_playhead_moves_a_cue_at_a_time(app, window):
    _with_cues(window, app)
    window.table.selectRow(1)
    window.playhead_next()
    assert window._playhead_row() == 2
    window.playhead_previous()
    assert window._playhead_row() == 1


def test_the_playhead_stops_at_the_ends(app, window):
    _with_cues(window, app)
    window.table.selectRow(0)
    window.playhead_previous()
    assert window._playhead_row() == 0
    window.table.selectRow(3)
    window.playhead_next()
    assert window._playhead_row() == 3


def test_moving_by_sequence_steps_over_an_auto_follow_run(app, window):
    cues = _with_cues(window, app, 5)
    cues[1].then = "follow"
    cues[2].then = "continue"
    window._refresh_table()
    # Cue 1 stands alone, so one sequence forward from it is simply cue 2.
    window.table.selectRow(0)
    window.playhead_next_sequence()
    assert window._playhead_row() == 1
    # Cues 2, 3 and 4 all run off cue 2's GO, so the next GO after that is cue 5.
    window.playhead_next_sequence()
    assert window._playhead_row() == 4
    # And back again lands on the start of that run, not in the middle of it.
    window.playhead_previous_sequence()
    assert window._playhead_row() == 1


def test_reset_stops_everything_and_goes_back_to_the_top(app, window):
    _with_cues(window, app)
    window.table.selectRow(3)
    with mock.patch.object(type(window), "hard_stop") as stopped:
        window.reset_all()
    assert stopped.called
    assert window._playhead_row() == 0


def test_preview_leaves_the_playhead_where_it_was(app, window):
    _with_cues(window, app)
    window.table.selectRow(2)
    standing = window._playhead_row()
    with mock.patch.object(type(window), "go_row") as went:
        window.preview_selected()
    assert went.called
    assert window._playhead_row() == standing


def test_the_keys_come_from_the_show_not_from_a_fixed_table(app, window):
    from PySide6.QtGui import QKeySequence

    window.show_model.controls.set_key("go", "Return")
    window.show_model.controls.set_key("panic_selected", "")
    window._build_playback_keys()
    app.processEvents()
    keys = {s.key().toString() for s in window._playback_keys}
    assert "Return" in keys
    assert "S" not in keys, "a cleared shortcut should not still be listening"
    assert QKeySequence("Esc").toString() in keys, "Escape is never taken away"


def test_escape_survives_a_show_that_cleared_every_key(app, window):
    for name in c.SHORTCUT_NAMES:
        window.show_model.controls.set_key(name, "")
    window._build_playback_keys()
    app.processEvents()
    assert len(window._playback_keys) == 1
    assert window._playback_keys[0].key().toString() == "Esc"


def test_the_help_window_shows_the_shows_own_keys(app, window):
    window.show_model.controls.set_key("go", "Return")
    with mock.patch.object(QtWidgets.QMessageBox, "information") as box:
        window.show_shortcuts()
    body = box.call_args.args[2]
    assert "Return" in body
    assert "Esc" in body
