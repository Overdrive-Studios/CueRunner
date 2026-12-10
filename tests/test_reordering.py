"""Reordering cues: dragging, moving, duplicating and renumbering.

None of this existed. A show could only be built in the order the cues happened to be
added, which is not how anyone works: cues get moved constantly while a show is put
together, and a group has to take its children with it wherever it goes.
"""

from __future__ import annotations

import os
from unittest import mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtGui import QKeySequence  # noqa: E402

from cuerunner.main import MainWindow  # noqa: E402
from cuerunner.model import Cue  # noqa: E402

LAYOUT = [("1", "memo", ""), ("2", "group", ""), ("2.1", "memo", "2"),
          ("2.2", "memo", "2"), ("3", "memo", ""), ("4", "memo", "")]


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def window(app):
    with mock.patch.object(MainWindow, "_open_default_output", lambda self: None):
        w = MainWindow()
    for number, kind, parent in LAYOUT:
        cue = Cue(number=number, name=f"cue {number}", kind=kind)
        cue.parent = parent
        w.show_model.cues.append(cue)
    w._editing = True
    w._refresh_table()
    yield w
    w._mark_saved()
    w.close()


def numbers(window) -> list[str]:
    return [cue.number for cue in window.show_model.cues]


# --- moving -----------------------------------------------------------
def test_a_cue_moves_down_past_the_next_one(window):
    window.table.selectRow(0)
    window.move_cues(1)
    assert numbers(window)[:4] == ["2", "2.1", "2.2", "1"]


def test_a_cue_moves_back_up_again(window):
    window.table.selectRow(0)
    window.move_cues(1)
    window.move_cues(-1)
    assert numbers(window) == [n for n, _, _ in LAYOUT]


def test_a_group_takes_its_children_with_it(window):
    window.table.selectRow(1)
    window.move_cues(1)
    assert numbers(window) == ["1", "3", "2", "2.1", "2.2", "4"]


def test_a_cue_is_never_dropped_into_the_middle_of_a_group(window):
    window.table.selectRow(0)
    window.move_cues(1)
    order = numbers(window)
    assert order.index("2.1") == order.index("2") + 1  # the group stayed whole


def test_the_top_cue_cannot_move_up_and_the_last_cannot_move_down(window):
    window.table.selectRow(0)
    window.move_cues(-1)
    assert numbers(window) == [n for n, _, _ in LAYOUT]
    window.table.selectRow(len(window.show_model.cues) - 1)
    window.move_cues(1)
    assert numbers(window) == [n for n, _, _ in LAYOUT]


def test_moving_can_be_undone(window):
    window.table.selectRow(0)
    window.move_cues(1)
    assert numbers(window)[0] == "2"
    window.undo()
    assert numbers(window) == [n for n, _, _ in LAYOUT]


def test_nothing_moves_in_show_mode(window):
    window._set_mode(editing=False)
    window.table.selectRow(0)
    window.move_cues(1)
    assert numbers(window) == [n for n, _, _ in LAYOUT]


# --- dragging ---------------------------------------------------------
def test_a_cue_can_be_dragged_down_the_list(window):
    window.drop_cues([0], 5)
    assert numbers(window) == ["2", "2.1", "2.2", "3", "1", "4"]


def test_a_cue_can_be_dragged_to_the_top(window):
    window.drop_cues([5], 0)
    assert numbers(window)[0] == "4"


def test_dragging_a_group_brings_its_children(window):
    window.drop_cues([1], 0)
    assert numbers(window)[:3] == ["2", "2.1", "2.2"]


def test_dropping_a_cue_on_itself_changes_nothing(window):
    window.drop_cues([0], 0)
    assert numbers(window) == [n for n, _, _ in LAYOUT]


def test_a_drag_can_be_undone(window):
    window.drop_cues([0], 5)
    window.undo()
    assert numbers(window) == [n for n, _, _ in LAYOUT]


def test_nothing_is_dragged_in_show_mode(window):
    window._set_mode(editing=False)
    window.drop_cues([0], 5)
    assert numbers(window) == [n for n, _, _ in LAYOUT]


def test_the_cue_list_offers_dragging_at_all(window):
    assert window.table.dragEnabled()
    assert window.table.acceptDrops()


# --- duplicating ------------------------------------------------------
def test_a_cue_is_copied_in_below_itself_with_a_new_number(window):
    window.table.selectRow(0)
    window.duplicate_cues()
    assert numbers(window)[:2] == ["1", "1a"]
    assert window.show_model.cues[1].name == "cue 1"


def test_a_second_copy_takes_the_next_letter(window):
    window.table.selectRow(0)
    window.duplicate_cues()
    window.table.selectRow(0)
    window.duplicate_cues()
    assert numbers(window)[:3] == ["1", "1b", "1a"]


def test_copying_a_group_copies_what_is_inside_it(window):
    window.table.selectRow(1)
    window.duplicate_cues()
    order = numbers(window)
    assert order == ["1", "2", "2.1", "2.2", "2a", "2.1a", "2.2a", "3", "4"]
    copied = {c.number: c.parent for c in window.show_model.cues}
    assert copied["2.1a"] == "2a"  # the copied children belong to the copied group


def test_a_copy_does_not_change_the_cue_it_came_from(window):
    window.table.selectRow(0)
    original = window.show_model.cues[0]
    window.duplicate_cues()
    window.show_model.cues[1].name = "changed"
    assert original.name == "cue 1"


def test_duplicating_can_be_undone(window):
    window.table.selectRow(0)
    window.duplicate_cues()
    window.undo()
    assert numbers(window) == [n for n, _, _ in LAYOUT]


def test_nothing_is_duplicated_in_show_mode(window):
    window._set_mode(editing=False)
    window.table.selectRow(0)
    window.duplicate_cues()
    assert numbers(window) == [n for n, _, _ in LAYOUT]


# --- renumbering ------------------------------------------------------
def test_the_selected_cues_are_renumbered_from_where_you_say(app, window):
    window.table.selectRow(0)
    window.table.selectRow(4)
    with mock.patch.object(QtWidgets.QInputDialog, "getDouble",
                           side_effect=[(10.0, True), (5.0, True)]):
        window.renumber_cues()
    assert window.show_model.cues[4].number == "10"


def test_renumbering_a_group_keeps_its_children_pointing_at_it(app, window):
    window.table.selectRow(1)
    with mock.patch.object(QtWidgets.QInputDialog, "getDouble",
                           side_effect=[(50.0, True), (1.0, True)]):
        window.renumber_cues()
    assert window.show_model.cues[1].number == "50"
    assert window.show_model.cues[2].parent == "50"


def test_backing_out_of_renumbering_changes_nothing(app, window):
    window.table.selectRow(0)
    with mock.patch.object(QtWidgets.QInputDialog, "getDouble",
                           side_effect=[(10.0, False)]):
        window.renumber_cues()
    assert numbers(window) == [n for n, _, _ in LAYOUT]


def test_renumbering_can_be_undone(app, window):
    window.table.selectRow(0)
    with mock.patch.object(QtWidgets.QInputDialog, "getDouble",
                           side_effect=[(99.0, True), (1.0, True)]):
        window.renumber_cues()
    assert window.show_model.cues[0].number == "99"
    window.undo()
    assert numbers(window) == [n for n, _, _ in LAYOUT]


# --- the menu ---------------------------------------------------------
def test_the_menu_offers_all_of_it_with_shortcuts(window):
    found = {}

    def walk(menu, path):
        for action in menu.actions():
            if action.isSeparator():
                continue
            if action.menu():
                walk(action.menu(), path + action.text() + " > ")
                continue
            found[path + action.text()] = action.shortcut()

    for action in window.menuBar().actions():
        if action.menu():
            walk(action.menu(), action.text() + " > ")
    assert found.get("Cues > Duplicate Cue") == QKeySequence("Ctrl+D")
    assert found.get("Cues > Move Cue Up") == QKeySequence("Ctrl+Shift+Up")
    assert found.get("Cues > Move Cue Down") == QKeySequence("Ctrl+Shift+Down")
    assert found.get("Cues > Renumber Cues...") == QKeySequence("Ctrl+R")
