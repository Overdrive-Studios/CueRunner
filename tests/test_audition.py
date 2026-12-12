"""Auditioning: hearing or seeing a cue without the house hearing or seeing it.

The whole point is that the audience gets nothing, so the tests that matter are the ones
that check the house output stays silent and off the stage.
"""

from __future__ import annotations

import os
from unittest import mock

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from cuerunner import audition as a  # noqa: E402
from cuerunner.audition import Audition  # noqa: E402

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from cuerunner.model import Cue, Show  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


# --- the settings themselves ------------------------------------------
def test_every_kind_of_output_can_be_left_alone_or_switched_off():
    for name, _, modes in a.OUTPUT_TYPES:
        assert a.UNCHANGED in modes, name
        assert a.SILENT in modes, name


def test_only_sound_gets_alternate_outputs_and_only_pictures_get_a_window():
    assert a.OUTPUTS in a.OUTPUT_MODES["audio"]
    assert a.OUTPUTS not in a.OUTPUT_MODES["video"]
    assert a.WINDOW in a.OUTPUT_MODES["video"]
    assert a.WINDOW not in a.OUTPUT_MODES["audio"]
    assert a.OUTPUT_MODES["midi"] == (a.UNCHANGED, a.SILENT)


def test_a_show_starts_with_sound_in_the_headphones_and_picture_in_a_window():
    settings = Audition()
    assert settings.mode_for("audio") == a.OUTPUTS
    assert settings.mode_for("video") == a.WINDOW
    assert settings.mode_for("midi") == a.SILENT
    assert settings.always is False


def test_a_mode_a_kind_of_output_cannot_do_is_refused():
    settings = Audition()
    settings.set_mode("midi", a.WINDOW)
    assert settings.mode_for("midi") == a.SILENT, "a MIDI cue has no window to show"
    settings.set_mode("midi", a.UNCHANGED)
    assert settings.mode_for("midi") == a.UNCHANGED


@pytest.mark.parametrize("kind,output", [
    ("audio", "audio"), ("spotify", "audio"), ("video", "video"),
    ("camera", "camera"), ("osc", "network"), ("console", "network"),
    ("midifile", "midi"),
])
def test_each_cue_type_is_matched_to_the_output_it_makes(kind, output):
    settings = Audition()
    settings.set_mode(output, a.SILENT)
    assert settings.mode_for_cue(kind) == a.SILENT


def test_a_cue_with_nothing_to_redirect_plays_as_normal():
    """A wait, a group or a memo makes no output, so auditioning one is just playing it."""
    settings = Audition()
    for kind in ("wait", "group", "memo", "fade", "control"):
        assert settings.mode_for_cue(kind) == a.UNCHANGED
        assert settings.plays(kind) is True


# --- which outputs ----------------------------------------------------
@pytest.mark.parametrize("text,expected", [
    ("7,8", [7, 8]), ("7, 8", [7, 8]), ("7-8", [7, 8]), ("1-4", [1, 2, 3, 4]),
    ("8-7", [7, 8]), ("", []), ("3;4", [3, 4]), ("7,7,8", [7, 8]),
    ("0,7", [7]), ("500", []), ("rubbish", []), ("7,rubbish,8", [7, 8]),
])
def test_output_numbers_are_read_the_way_people_write_them(text, expected):
    assert a.parse_outputs(text) == expected


def test_outputs_come_back_out_the_way_they_went_in():
    assert a.format_outputs([7, 8]) == "7, 8"
    assert a.parse_outputs(a.format_outputs([1, 2, 5])) == [1, 2, 5]


# --- saving -----------------------------------------------------------
def test_audition_settings_survive_being_saved_and_loaded(tmp_path):
    show = Show()
    show.audition.always = True
    show.audition.set_mode("video", a.SILENT)
    show.audition.outputs = [7, 8]
    show.audition.level_db = -6.0
    path = tmp_path / "show.cuerunner"
    show.save(path)
    back = Show.load(path)
    assert back.audition.always is True
    assert back.audition.mode_for("video") == a.SILENT
    assert back.audition.outputs == [7, 8]
    assert back.audition.level_db == -6.0


def test_a_damaged_show_file_does_not_bring_anything_down():
    for rubbish in ("nope", [], {"modes": "nope"}, {"modes": {"midi": "window"}},
                    {"outputs": "junk"}, {"outputs": []}, {"level_db": "loud"},
                    {"level_db": 9999}):
        settings = Audition.from_dict(rubbish)
        assert settings.outputs, "a show always has somewhere to audition to"
        assert -60.0 <= settings.level_db <= 12.0
        assert settings.mode_for("midi") in a.OUTPUT_MODES["midi"]


# --- the window actually does it --------------------------------------
@pytest.fixture
def window(app, tmp_path):
    from cuerunner.main import MainWindow

    with mock.patch.object(MainWindow, "_open_default_output", lambda self: None), \
         mock.patch.object(QtWidgets.QDialog, "exec", lambda self: 0):
        w = MainWindow()
    w._editing = True
    w.show()
    app.processEvents()
    yield w
    w._mark_saved()
    w.close()


def _audio_show(window, app, tmp_path):
    """A real stereo file and a real mixer, so the route can be read off the voice."""
    import soundfile as sf

    from cuerunner.engine import Mixer

    path = tmp_path / "tone.wav"
    tone = np.tile(np.sin(np.linspace(0, 40, 4800, dtype=np.float32))[:, None], (1, 2))
    sf.write(path, tone, 48000)
    window.mixer = Mixer(48000, 8, cue_outputs=8)
    window.show_model.current.cues = [
        Cue(number="1", name="Track", kind="audio", file=str(path)),
    ]
    window._refresh_table()
    app.processEvents()
    return window.show_model.cues[0]


def test_an_audition_plays_out_of_the_audition_outputs_and_not_the_house(window, app, tmp_path):
    _audio_show(window, app, tmp_path)
    window.show_model.audition.outputs = [7, 8]
    window.go_row(0, audition=True)
    app.processEvents()
    voice = window._cue_voices[-1]
    assert voice.matrix[:, 6:8].sum() > 0, "nothing reached the audition outputs"
    assert voice.matrix[:, 0:6].sum() == 0, "the house heard an audition"


def test_a_normal_go_still_goes_to_the_house(window, app, tmp_path):
    _audio_show(window, app, tmp_path)
    window.show_model.audition.outputs = [7, 8]
    window.go_row(0, audition=False)
    app.processEvents()
    voice = window._cue_voices[-1]
    assert voice.matrix[:, 0:2].sum() > 0


def test_both_sides_of_a_stereo_file_reach_both_audition_outputs(window, app, tmp_path):
    """Half a track in one ear is not an audition."""
    _audio_show(window, app, tmp_path)
    window.show_model.audition.outputs = [7, 8]
    window.go_row(0, audition=True)
    app.processEvents()
    matrix = window._cue_voices[-1].matrix
    assert matrix[0, 6] and matrix[0, 7]
    assert matrix[1, 6] and matrix[1, 7]


def test_the_audition_level_is_applied(window, app, tmp_path):
    """Headphones usually want the audition a few dB away from the cue's own level."""
    from cuerunner import fx

    cue = _audio_show(window, app, tmp_path)
    window.show_model.audition.level_db = -6.0
    window.go_row(0, audition=True)
    app.processEvents()
    expected = max(0.0, cue.volume) * fx.db_to_gain(cue.trim_db) * fx.db_to_gain(-6.0)
    assert window._cue_voices[-1].gain == pytest.approx(expected)


def test_a_normal_go_is_not_touched_by_the_audition_level(window, app, tmp_path):
    from cuerunner import fx

    cue = _audio_show(window, app, tmp_path)
    window.show_model.audition.level_db = -6.0
    window.go_row(0, audition=False)
    app.processEvents()
    expected = max(0.0, cue.volume) * fx.db_to_gain(cue.trim_db)
    assert window._cue_voices[-1].gain == pytest.approx(expected)


def test_moving_a_fader_does_not_put_an_audition_back_into_the_house(window, app, tmp_path):
    """The levels code rebuilds the matrix, and it used to rebuild it from the cue."""
    cue = _audio_show(window, app, tmp_path)
    window.show_model.audition.outputs = [7, 8]
    window.go_row(0, audition=True)
    app.processEvents()
    cue.volume = 0.5
    window._live_levels(cue)
    voice = window._cue_voices[-1]
    assert voice.matrix[:, 0:6].sum() == 0, "a fader move sent the audition to the house"
    assert voice.matrix[:, 6:8].sum() > 0


def test_audio_set_to_no_output_makes_no_sound_at_all(window, app, tmp_path):
    _audio_show(window, app, tmp_path)
    window.show_model.audition.set_mode("audio", a.SILENT)
    before = len(window._cue_voices)
    window.go_row(0, audition=True)
    app.processEvents()
    assert len(window._cue_voices) == before, "a silenced audition still made a sound"


def test_audio_left_unchanged_plays_where_the_cue_says(window, app, tmp_path):
    _audio_show(window, app, tmp_path)
    window.show_model.audition.set_mode("audio", a.UNCHANGED)
    window.show_model.audition.outputs = [7, 8]
    window.go_row(0, audition=True)
    app.processEvents()
    assert window._cue_voices[-1].matrix[:, 0:2].sum() > 0


def test_a_silenced_cue_still_passes_the_go_on(window, app, tmp_path):
    """An audition of a sequence should run at the speed the show will run at."""
    _audio_show(window, app, tmp_path)
    window.show_model.audition.set_mode("audio", a.SILENT)
    with mock.patch.object(type(window), "_finish") as finished:
        window.go_row(0, audition=True)
    assert finished.called


# --- video ------------------------------------------------------------
def test_an_auditioned_video_goes_to_a_window_not_the_stage(window, app):
    window.show_model.current.cues = [
        Cue(number="1", name="Clip", kind="video", file="/x/clip.mp4", video_output="screen:0"),
    ]
    window._refresh_table()
    with mock.patch.object(window._video, "play") as played, \
         mock.patch.object(window._video, "set_opacity"):
        window.go_row(0, audition=True)
    assert played.called
    assert played.call_args.kwargs["audition"], "no audition window was asked for"


def test_a_normal_video_go_uses_the_stage(window, app):
    window.show_model.current.cues = [
        Cue(number="1", name="Clip", kind="video", file="/x/clip.mp4", video_output="screen:0"),
    ]
    window._refresh_table()
    with mock.patch.object(window._video, "play") as played, \
         mock.patch.object(window._video, "set_opacity"):
        window.go_row(0, audition=False)
    assert played.call_args.kwargs["audition"] == ""


def test_a_video_set_to_no_output_shows_nothing(window, app):
    window.show_model.current.cues = [
        Cue(number="1", name="Clip", kind="video", file="/x/clip.mp4", video_output="screen:0"),
    ]
    window._refresh_table()
    window.show_model.audition.set_mode("video", a.SILENT)
    with mock.patch.object(window._video, "play") as played:
        window.go_row(0, audition=True)
    assert not played.called


def test_an_audition_window_is_an_ordinary_window_not_a_stage(app):
    """A stage window is frameless and on top of everything. An audition must not be."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication

    from cuerunner import video_out

    screens = QGuiApplication.screens()
    if not screens:
        pytest.skip("no screens")
    widget = QtWidgets.QWidget()
    video_out._stage_window(widget, screens[0])
    assert widget.windowFlags() & Qt.WindowType.FramelessWindowHint
    video_out._audition_window(widget, screens[0], "Audition")
    assert not (widget.windowFlags() & Qt.WindowType.FramelessWindowHint)
    assert not (widget.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
    assert widget.windowTitle() == "Audition"
    widget.close()


# --- data cues --------------------------------------------------------
def test_an_auditioned_midi_cue_sends_nothing(window, app):
    window.show_model.current.cues = [
        Cue(number="1", name="Note", kind="midi", target="Port", text="note_on 60 100"),
    ]
    window._refresh_table()
    with mock.patch("cuerunner.midi.send_out") as sent:
        window.go_row(0, audition=True)
    assert not sent.called


def test_a_normal_midi_cue_still_sends(window, app):
    window.show_model.current.cues = [
        Cue(number="1", name="Note", kind="midi", target="Port", text="note_on 60 100"),
    ]
    window._refresh_table()
    with mock.patch("cuerunner.midi.send_out") as sent:
        window.go_row(0, audition=False)
    assert sent.called


def test_a_midi_cue_left_unchanged_sends_while_auditioning(window, app):
    window.show_model.current.cues = [
        Cue(number="1", name="Note", kind="midi", target="Port", text="note_on 60 100"),
    ]
    window._refresh_table()
    window.show_model.audition.set_mode("midi", a.UNCHANGED)
    with mock.patch("cuerunner.midi.send_out") as sent:
        window.go_row(0, audition=False)
    assert sent.called


# --- always audition --------------------------------------------------
def _memo_cues(window, app, count=3):
    window.show_model.current.cues = [
        Cue(number=str(i + 1), name=f"Cue {i + 1}", kind="memo") for i in range(count)
    ]
    window._refresh_table()
    app.processEvents()


def test_always_audition_turns_a_plain_go_into_an_audition(window, app):
    _memo_cues(window, app)
    window.show_model.audition.always = True
    with mock.patch.object(type(window), "go_row") as went:
        window.go()
    assert went.call_args.kwargs.get("audition") is None, "go asks the workspace"
    # and the workspace answers yes
    window.table.selectRow(0)
    window.go_row(0)
    assert window._auditioning is True


def test_without_it_a_go_is_a_go(window, app):
    _memo_cues(window, app)
    window.show_model.audition.always = False
    window.go_row(0)
    assert window._auditioning is False


def test_the_button_says_what_it_will_do(window, app):
    window.show_model.audition.always = False
    window._refresh_go_button()
    assert window.go_button.text() == "GO"
    window.toggle_always_audition()
    app.processEvents()
    assert window.go_button.text() == "AUDITION"
    assert window.go_button.property("mode") == "audition"
    window.toggle_always_audition()
    assert window.go_button.text() == "GO"


def _fitted(button):
    """How big the button's text actually is, as a font that can be measured.

    Not button.font(): a widget styled by a stylesheet takes its font from there, so
    that reports the size the button started with, not the size it is drawn at.
    """
    from PySide6.QtGui import QFont

    font = QFont(button.font())
    font.setPixelSize(int(button.property("fittedSize")))
    return font


def test_the_word_audition_fits_on_the_button(window, app):
    """It said JDITIC: the word is four times as long as GO."""
    from PySide6.QtGui import QFontMetrics

    window.toggle_always_audition()
    app.processEvents()
    needed = QFontMetrics(_fitted(window.go_button)).horizontalAdvance(window.go_button.text())
    assert needed <= window.go_button.width() - 12, "AUDITION does not fit the GO button"


def test_go_is_still_big(window, app):
    """Shrinking AUDITION must not leave GO small: it is the button you hit in the dark."""
    window._refresh_go_button()
    app.processEvents()
    assert window.go_button.text() == "GO"
    assert window.go_button.property("fittedSize") >= 30


def test_the_word_fits_whatever_the_machine_measures(window, app):
    """Stand in for Windows, where the same letters take more room than they do here."""
    from PySide6.QtGui import QFontMetrics

    original = app.font()
    wide = app.font()
    wide.setPointSizeF(original.pointSizeF() * 1.6)
    app.setFont(wide)
    try:
        for _ in range(2):
            window.toggle_always_audition()
            window._refresh_go_button()
            app.processEvents()
            needed = QFontMetrics(_fitted(window.go_button)).horizontalAdvance(
                window.go_button.text())
            assert needed <= window.go_button.width() - 12, window.go_button.text()
    finally:
        app.setFont(original)


def test_the_menu_item_follows_the_setting(window, app):
    window.show_model.audition.always = False
    window._refresh_go_button()
    assert window.always_audition_action.isChecked() is False
    window.toggle_always_audition()
    assert window.always_audition_action.isChecked() is True


def test_an_audition_go_auditions_whatever_the_workspace_says(window, app):
    _memo_cues(window, app)
    window.show_model.audition.always = False
    window.table.selectRow(0)
    with mock.patch.object(type(window), "go_row") as went:
        window.audition_go()
    assert went.call_args.kwargs["audition"] is True


def test_a_preview_leaves_the_playhead_alone_and_can_audition(window, app):
    _memo_cues(window, app)
    window.table.selectRow(2)
    standing = window._playhead_row()
    with mock.patch.object(type(window), "go_row") as went:
        window.audition_preview()
    assert went.call_args.kwargs["audition"] is True
    assert window._playhead_row() == standing


def test_an_audition_stays_an_audition_through_a_pre_wait(window, app, tmp_path):
    """The setting travels with the GO, so a pre-wait does not turn it back into a GO."""
    cue = _audio_show(window, app, tmp_path)
    cue.pre_wait_ms = 10
    window.show_model.audition.outputs = [7, 8]
    calls = []
    real = type(window).go_row
    with mock.patch.object(type(window), "go_row",
                           lambda self, row, _pre_done=False, audition=None:
                           (calls.append(audition),
                            real(self, row, _pre_done=True, audition=audition))[1]):
        window.go_row(0, audition=True)
    assert calls == [True]


def test_an_audition_carries_on_through_an_auto_continue(window, app, tmp_path):
    cue = _audio_show(window, app, tmp_path)
    cue.then = "continue"
    window.show_model.current.cues.append(
        Cue(number="2", name="Next", kind="audio", file=cue.file))
    window._refresh_table()
    window.show_model.audition.outputs = [7, 8]
    window.go_row(0, audition=True)
    app.processEvents()
    assert len(window._cue_voices) == 2, "the second cue did not follow"
    for voice in window._cue_voices:
        assert voice.matrix[:, 0:6].sum() == 0, "the house heard the rest of the sequence"


def test_a_bad_tick_does_not_take_the_whole_application_down(window, app):
    """The clock runs ten times a second for the whole show. It must never raise.

    An exception inside a timer aborts the process, which is the worst possible way to
    find out that one voice had something odd in it.
    """
    broken = mock.Mock()
    broken.natural_end = False
    broken.done = False
    broken.preloaded = False
    broken.clip.frames = mock.Mock()  # multiplying this raises
    window._cue_voices.append(broken)
    window._tick()   # must not raise
    window._tick()   # and must not keep complaining
