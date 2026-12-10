"""Audio output patches: the model, the routing the mixer does, and the editor.

A patch carries audio from a cue's outputs to the outputs of a sound card. Before this it
was only a name, a device and a channel count; now it is where the routing, the levels and
the output effects live, so these check that what the editor shows is what is heard.
"""

from __future__ import annotations

import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from cuerunner import fx  # noqa: E402
from cuerunner.engine import Clip, Mixer, Voice, default_matrix, patch_stage  # noqa: E402
from cuerunner.model import MAX_PATCH_OUTPUTS, AudioPatch, Show, routing_grid  # noqa: E402
from cuerunner.patch_editor import (  # noqa: E402
    CELL, EDIT_WIDTH, SYSTEM_OUTPUT, AudioOutputsDialog, PatchEditor,
)


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def tone(frames: int = 2048, channels: int = 2, level: float = 0.5) -> np.ndarray:
    return np.full((frames, channels), level, dtype=np.float32)


def rendered(patch: AudioPatch, channels: int = 2, blocks: int = 24) -> np.ndarray:
    """Play a steady level through a patch and report what settles on each device output.

    The last block, not the loudest: a filter takes a moment to settle, and the peak of
    its first few samples says nothing about what is heard.
    """
    mixer = Mixer(rate=48000, out_channels=patch.device_outputs(),
                  cue_outputs=patch.outputs())
    mixer.patch = patch_stage(patch, 48000, chain_for=_chain)
    mixer.add(Voice(clip=Clip(tone(1 << 16, channels)),
                    matrix=default_matrix(channels, patch.outputs())))
    block = np.zeros((1024, patch.device_outputs()), dtype=np.float32)
    for _ in range(blocks):
        block = mixer.render(1024)
    return np.abs(block).max(axis=0)


def _chain(effects, rate, channels):
    chain = fx.Chain(effects=list(effects), rate=rate, channels=max(1, channels))
    return None if chain.flat() else chain


# --- the model --------------------------------------------------------
def test_a_patch_nobody_has_edited_gives_one_cue_output_per_device_output():
    assert AudioPatch(channels=8).outputs() == 8
    assert AudioPatch(channels=8).device_outputs() == 8


def test_cue_outputs_can_be_set_apart_from_the_device():
    patch = AudioPatch(channels=16, cue_outputs=4)
    assert patch.outputs() == 4
    assert patch.device_outputs() == 16


def test_the_output_count_is_kept_inside_what_the_app_allows():
    assert AudioPatch(cue_outputs=9999).outputs() == MAX_PATCH_OUTPUTS
    assert AudioPatch(cue_outputs=-5, channels=4).outputs() == 4
    assert AudioPatch(channels=0).device_outputs() == 2  # no count set means stereo


def test_routing_starts_one_to_one():
    grid = routing_grid(AudioPatch(channels=4))
    assert grid == [[1.0, 0, 0, 0], [0, 1.0, 0, 0], [0, 0, 1.0, 0], [0, 0, 0, 1.0]]


def test_a_crossing_can_be_set_and_read_back():
    patch = AudioPatch(channels=4, cue_outputs=2)
    patch.set_crosspoint(0, 3, 0.25)
    assert patch.crosspoint(0, 3) == 0.25
    assert patch.crosspoint(0, 0) == 1.0  # the rest keeps the default


def test_a_damaged_routing_table_falls_back_to_the_default():
    patch = AudioPatch(channels=2, cue_outputs=2)
    patch.routing = [["not a level"], None]
    assert patch.crosspoint(0, 0) == 1.0
    assert patch.crosspoint(1, 0) == 0.0


def test_cue_outputs_are_named_by_number_until_they_are_named():
    patch = AudioPatch(channels=4)
    assert patch.cue_label(2) == "3"
    patch.cue_names = ["Mains L", "", "Sub"]
    assert patch.cue_label(0) == "Mains L"
    assert patch.cue_label(1) == "2"  # left blank, so it keeps its number
    assert patch.cue_label(2) == "Sub"


def test_a_patch_says_what_is_wrong_with_it():
    assert AudioPatch(device="Scarlett").warning(["Scarlett"]) == ""
    assert AudioPatch(device="Scarlett").warning(["MOTU"]) == "Audio output device missing."
    assert AudioPatch(device="").warning(["MOTU"]) == ""  # the system output is fine


def test_a_patch_survives_being_saved_and_loaded(tmp_path):
    show = Show()
    patch = show.audio_patches[0]
    patch.name = "Main PA"
    patch.channels = 8
    patch.cue_outputs = 3
    patch.cue_names = ["L", "R", "Sub"]
    patch.level = 0.5
    patch.device_mutes = [False, True] + [False] * 6
    patch.cue_effects = [[fx.new_effect("highpass")], [], []]
    patch.set_crosspoint(2, 6, 0.25)
    path = tmp_path / "show.cuerunner.json"
    show.save(path)
    again = Show.load(path).audio_patches[0]
    assert again.name == "Main PA"
    assert again.outputs() == 3
    assert again.cue_label(2) == "Sub"
    assert again.level == 0.5
    assert again.device_mutes[1] is True
    assert again.crosspoint(2, 6) == 0.25
    assert again.cue_effects[0][0]["kind"] == "highpass"


# --- what the mixer does with it --------------------------------------
def test_with_no_routing_set_each_cue_output_goes_straight_out():
    peaks = rendered(AudioPatch(channels=2))
    assert peaks[0] > 0.4 and peaks[1] > 0.4


def test_a_crossing_sends_a_cue_output_wherever_it_is_pointed():
    patch = AudioPatch(channels=4, cue_outputs=2)
    patch.set_crosspoint(0, 0, 0.0)
    patch.set_crosspoint(0, 3, 1.0)
    peaks = rendered(patch)
    assert peaks[0] < 0.01
    assert peaks[3] > 0.4
    assert peaks[1] > 0.4  # the other cue output is untouched


def test_one_cue_output_can_feed_two_device_outputs():
    patch = AudioPatch(channels=4, cue_outputs=1)
    patch.set_crosspoint(0, 1, 1.0)
    patch.set_crosspoint(0, 2, 0.5)
    peaks = rendered(patch, channels=1)
    assert peaks[0] > 0.4 and peaks[1] > 0.4
    assert 0.2 < peaks[2] < peaks[1]


def test_a_crossing_level_is_heard():
    patch = AudioPatch(channels=2, cue_outputs=2)
    patch.set_crosspoint(0, 0, 0.25)
    peaks = rendered(patch)
    assert peaks[0] == pytest.approx(peaks[1] * 0.25, rel=0.1)


def test_the_patch_level_moves_everything_together():
    patch = AudioPatch(channels=2)
    loud = rendered(patch)
    patch.level = 0.5
    quiet = rendered(patch)
    assert quiet[0] == pytest.approx(loud[0] * 0.5, rel=0.05)
    assert quiet[1] == pytest.approx(loud[1] * 0.5, rel=0.05)


def test_muting_a_device_output_silences_only_that_one():
    patch = AudioPatch(channels=2)
    patch.device_mutes = [False, True]
    peaks = rendered(patch)
    assert peaks[0] > 0.4
    assert peaks[1] < 0.01


def test_soloing_a_device_output_silences_the_others():
    patch = AudioPatch(channels=4)
    patch.device_solos = [False, True, False, False]
    peaks = rendered(patch, channels=4)
    assert peaks[1] > 0.4
    assert peaks[0] < 0.01 and peaks[2] < 0.01 and peaks[3] < 0.01


def test_an_effect_on_a_cue_output_is_heard_on_that_output_only():
    patch = AudioPatch(channels=2, cue_outputs=2)
    # A high pass takes a steady level down to nothing, which is easy to measure.
    silence = fx.new_effect("highpass")
    silence["freq"] = 2000.0
    patch.cue_effects = [[silence], []]
    peaks = rendered(patch)
    assert peaks[0] < 0.05
    assert peaks[1] > 0.4


def test_an_effect_on_a_device_output_is_heard_on_that_output_only():
    patch = AudioPatch(channels=2)
    silence = fx.new_effect("highpass")
    silence["freq"] = 2000.0
    patch.device_effects = [[], [silence]]
    peaks = rendered(patch)
    assert peaks[0] > 0.4
    assert peaks[1] < 0.05


def test_a_patch_that_changes_nothing_passes_audio_straight_through():
    stage = patch_stage(AudioPatch(channels=4), 48000)
    assert stage.pass_through
    block = tone(64, 4)
    assert stage.apply(block) is block


def test_a_patch_that_does_something_is_not_a_pass_through():
    patch = AudioPatch(channels=2)
    patch.level = 0.5
    assert not patch_stage(patch, 48000).pass_through


def test_an_effect_that_will_not_build_does_not_stop_the_audio():
    patch = AudioPatch(channels=2)
    patch.cue_effects = [[{"kind": "no such effect"}], []]
    peaks = rendered(patch)
    assert peaks[0] > 0.4 and peaks[1] > 0.4


def test_fewer_cue_outputs_than_device_outputs_still_fills_the_block():
    patch = AudioPatch(channels=8, cue_outputs=2)
    peaks = rendered(patch)
    assert len(peaks) == 8
    assert peaks[0] > 0.4 and peaks[1] > 0.4
    assert peaks[4:].max() < 0.01


# --- the editor -------------------------------------------------------
@pytest.fixture
def editor(app):
    patch = AudioPatch(name="Main PA", channels=8, cue_outputs=4)
    patch.cue_names = ["Mains L", "Mains R", "Sub", "Fill"]
    dialog = PatchEditor(patch, [("Scarlett 18i20", "scarlett"), ("MOTU 828", "motu")])
    dialog.show()
    app.processEvents()
    yield dialog
    dialog.close()


def test_the_editor_opens_on_what_the_patch_says(editor):
    assert editor.name.text() == "Main PA"
    assert editor.outputs.value() == 4
    assert editor.device.currentText() == SYSTEM_OUTPUT
    assert editor.routing_tab.grid.rowCount() == 4
    assert editor.routing_tab.grid.columnCount() == 8


def test_the_rows_are_the_cue_outputs_by_name(editor):
    labels = [editor.routing_tab.grid.verticalHeaderItem(i).text() for i in range(4)]
    assert labels == ["Mains L", "Mains R", "Sub", "Fill"]


def test_clicking_a_crossing_connects_it_and_clicking_again_disconnects(app, editor):
    grid = editor.routing_tab.grid
    assert grid.gain_at(0, 5) == 0.0
    grid.cellClicked.emit(0, 5)
    app.processEvents()
    assert grid.gain_at(0, 5) == 1.0
    assert editor.patch().crosspoint(0, 5) == 1.0
    grid.cellClicked.emit(0, 5)
    app.processEvents()
    assert editor.patch().crosspoint(0, 5) == 0.0


def test_a_crossing_can_be_given_a_level(app, editor):
    editor.routing_tab._chose(1, 1)
    editor.routing_tab.crosspoint.setValue(-6.0)
    app.processEvents()
    assert editor.patch().crosspoint(1, 1) == pytest.approx(fx.db_to_gain(-6.0), rel=0.01)


def test_taking_a_crossing_all_the_way_down_turns_it_off(app, editor):
    editor.routing_tab._chose(0, 0)
    editor.routing_tab.crosspoint.setValue(editor.routing_tab.crosspoint.minimum())
    app.processEvents()
    assert editor.patch().crosspoint(0, 0) == 0.0


def test_changing_the_cue_output_count_reshapes_the_grid(app, editor):
    editor.outputs.setValue(6)
    app.processEvents()
    assert editor.routing_tab.grid.rowCount() == 6
    assert editor.patch().outputs() == 6
    assert len(editor.cue_tab.names()) == 6


def test_naming_a_cue_output_shows_up_in_the_routing_rows(app, editor):
    editor.cue_tab._names[3].setText("Balcony")
    editor.cue_tab._names[3].editingFinished.emit()
    app.processEvents()
    editor._load()
    assert editor.routing_tab.grid.verticalHeaderItem(3).text() == "Balcony"


def test_the_patch_level_and_the_mutes_are_kept(app, editor):
    editor.routing_tab.level.setValue(-6.0)
    editor.routing_tab._mute_buttons[2].setChecked(True)
    editor.routing_tab._solo_buttons[0].setChecked(True)
    app.processEvents()
    patch = editor.patch()
    assert patch.level == pytest.approx(fx.db_to_gain(-6.0), rel=0.01)
    assert patch.device_mutes[2] is True
    assert patch.device_solos[0] is True


def test_an_effect_can_be_put_on_a_cue_output_and_taken_off(app, editor):
    row = editor.cue_tab._rows[1]
    row.add.setCurrentIndex(row.add.findData("highpass"))
    app.processEvents()
    assert editor.patch().cue_effects[1][0]["kind"] == "highpass"
    row._drop(0)
    app.processEvents()
    assert editor.patch().cue_effects[1] == []


def test_outputs_can_be_grouped_for_effects_that_need_a_pair(app, editor):
    row = editor.cue_tab._rows[0]
    row.group.setCurrentIndex(1)
    app.processEvents()
    assert editor.patch().cue_groups[0] == 2


def test_a_missing_device_is_kept_and_warned_about(app):
    patch = AudioPatch(name="Gone", device="A device that went away", channels=4)
    dialog = PatchEditor(patch, [("Scarlett 18i20", "scarlett")])
    try:
        assert "not connected" in dialog.device.currentText()
        assert dialog.warning.isVisible() is False or dialog.warning.text()
        assert dialog.warning.text() == "Audio output device missing."
    finally:
        dialog.close()


def test_the_editor_can_be_undone_and_redone(app, editor):
    editor.name.setText("Changed")
    editor.name.editingFinished.emit()
    app.processEvents()
    assert editor.patch().name == "Changed"
    editor.undo()
    assert editor.patch().name == "Main PA"
    editor.redo()
    assert editor.patch().name == "Changed"


def test_settings_can_be_copied_from_another_patch(app):
    source = AudioPatch(name="Stage", channels=8, cue_outputs=3)
    source.cue_names = ["A", "B", "C"]
    source.set_crosspoint(0, 7, 0.5)
    source.level = 0.25
    target = AudioPatch(name="Foyer", channels=8)
    dialog = PatchEditor(target, [], [source, target])
    try:
        dialog._copy_from(source, "cue")
        assert dialog.patch().cue_label(1) == "B"
        assert dialog.patch().crosspoint(0, 7) == 0.0  # routing was not asked for
        dialog._copy_from(source, "routing")
        assert dialog.patch().crosspoint(0, 7) == 0.5
        assert dialog.patch().level == 0.25
    finally:
        dialog.close()


def test_resetting_to_defaults_clears_the_routing(app, editor):
    editor.routing_tab.grid.cellClicked.emit(0, 6)
    app.processEvents()
    assert editor.patch().crosspoint(0, 6) == 1.0
    editor._copy_from(None, "all")
    assert editor.patch().crosspoint(0, 6) == 0.0
    assert editor.patch().crosspoint(0, 0) == 1.0


def test_the_editor_only_hands_back_its_patch_and_leaves_the_original_alone(app):
    patch = AudioPatch(name="Original", channels=4)
    dialog = PatchEditor(patch, [])
    try:
        dialog.name.setText("Edited")
        dialog.name.editingFinished.emit()
        assert patch.name == "Original"  # untouched until Done hands the new one back
        assert dialog.patch().name == "Edited"
    finally:
        dialog.close()


# --- the list of patches ----------------------------------------------
@pytest.fixture
def outputs(app):
    patches = [AudioPatch(name="Main PA", channels=8),
               AudioPatch(name="Foyer", device="MOTU 828", channels=2)]
    dialog = AudioOutputsDialog(patches, [("MOTU 828", "MOTU 828")])
    dialog.show()
    app.processEvents()
    yield dialog
    dialog.close()


def test_the_list_shows_every_patch_with_its_device(outputs):
    assert outputs.table.rowCount() == 2
    assert outputs.table.item(0, 0).text() == "Main PA"
    assert outputs.table.item(0, 1).text() == SYSTEM_OUTPUT
    assert outputs.table.item(1, 1).text() == "MOTU 828"


def test_the_list_shows_how_many_outputs_go_in_and_come_out(outputs):
    assert outputs.table.item(0, 2).text() == "8 → 8"


def test_a_patch_whose_device_is_gone_is_flagged_in_the_list(app):
    dialog = AudioOutputsDialog([AudioPatch(name="Gone", device="Vanished")],
                                [("MOTU 828", "MOTU 828")])
    try:
        assert dialog.table.item(0, 3).text() == "Audio output device missing."
    finally:
        dialog.close()


def test_patches_can_be_added_duplicated_removed_and_reordered(app, outputs):
    outputs.add_patch()
    assert len(outputs.patches()) == 3
    outputs.table.selectRow(0)
    outputs.duplicate_patch()
    assert outputs.patches()[1].name == "Main PA copy"
    outputs.table.selectRow(1)
    outputs.remove_patch()
    assert [p.name for p in outputs.patches()][:2] == ["Main PA", "Foyer"]
    outputs.table.selectRow(0)
    outputs.move(1)
    assert [p.name for p in outputs.patches()][:2] == ["Foyer", "Main PA"]


def test_the_last_patch_cannot_be_removed(app):
    dialog = AudioOutputsDialog([AudioPatch()], [])
    try:
        dialog.table.selectRow(0)
        dialog.remove_patch()
        assert len(dialog.patches()) == 1
    finally:
        dialog.close()


def test_the_list_works_on_copies_until_it_is_accepted(app):
    original = AudioPatch(name="Original")
    dialog = AudioOutputsDialog([original], [])
    try:
        dialog.patches()[0].name = "Edited"
        assert original.name == "Original"
    finally:
        dialog.close()


# --- the grid fits what is in it ---------------------------------------
# Tony: "You've missed stuff" - the grid stretched into an empty panel and the
# scrollbars ate the last column, so the right-hand outputs could not be reached.
def _grid_of(app, columns, rows=2):
    patch = AudioPatch(name="Wide", channels=columns, cue_outputs=rows)
    dialog = PatchEditor(patch, [("Big interface", "big")])
    dialog.show()
    dialog.tabs.setCurrentIndex(1)  # Patch Routing
    app.processEvents()
    return dialog


def test_a_small_grid_needs_no_scrollbars(app):
    dialog = _grid_of(app, 2)
    grid = dialog.routing_tab.grid
    assert grid.horizontalScrollBar().isVisible() is False
    assert grid.verticalScrollBar().isVisible() is False
    dialog.close()


def test_the_last_device_output_is_reachable_on_a_wide_patch(app):
    dialog = _grid_of(app, 16)
    grid = dialog.routing_tab.grid
    last = grid.columnCount() - 1
    right = grid.columnViewportPosition(last) + grid.columnWidth(last)
    assert right <= grid.viewport().width(), f"column {last + 1} is cut off"
    dialog.close()


def test_the_grid_is_only_as_wide_as_its_columns(app):
    dialog = _grid_of(app, 4)
    grid = dialog.routing_tab.grid
    columns = 4 * CELL
    assert columns < grid.width() < columns + grid.verticalHeader().width() + 20
    dialog.close()


def test_a_very_wide_patch_scrolls_instead_of_running_off_the_window(app):
    dialog = _grid_of(app, 64)
    grid = dialog.routing_tab.grid
    assert grid.width() <= 940
    assert grid.horizontalScrollBar().isVisible() is True
    dialog.close()


def test_the_crossings_are_big_enough_to_hit(app):
    dialog = _grid_of(app, 4)
    grid = dialog.routing_tab.grid
    assert grid.columnWidth(0) >= 28
    assert grid.rowHeight(0) >= 28
    dialog.close()


def test_the_device_output_names_stand_up_the_page(app):
    dialog = _grid_of(app, 8)
    header = dialog.routing_tab.grid.horizontalHeader()
    assert header.height() > CELL * 2, "no room for the names to stand up"
    dialog.close()


def test_the_edit_button_is_not_clipped(app):
    """On the Mac the Edit... button read as 'dit'."""
    dialog = AudioOutputsDialog([AudioPatch(name="Main PA", channels=8)],
                                [("Scarlett 18i20", "scarlett")])
    dialog.show()
    app.processEvents()
    table = dialog.table
    column = table.columnCount() - 1
    assert table.columnWidth(column) >= EDIT_WIDTH
    button = table.cellWidget(0, column)
    assert button is not None
    assert button.width() >= button.sizeHint().width(), "the Edit button is clipped"
    dialog.close()
