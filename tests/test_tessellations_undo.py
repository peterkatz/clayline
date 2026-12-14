"""Undo, Redo and Reset on the Tessellations wall (requested 2026-12-09).

Undo did not reach everything on the wall: now every change made on its page
is one step, Mesh Mode's Weaves, Images and Printer panels on its rail
included, and Undo and Redo put each back. Reset puts the wall back and the
Weaves and Images back to where Mesh Mode starts them, as one step that Undo
brings back.

These tests run the panel whole in the page rig (tests/weave_page_rig.py)
against the studio app in this process, with the helpers of
tests/test_tessellations_page.py. Nothing here writes a tile.
"""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path
from typing import Any

import pytest
from test_tessellations_api import bump_obj, light_over_dark_png

STATIC = Path(__file__).resolve().parents[1] / "src" / "clayline" / "webui" / "static"


@pytest.fixture(autouse=True)
def scratch_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The potter's home folder, a scratch one: the panel starts with a folder
    inside it, and nothing is saved into it here."""

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    return home


def _page(body: str, **options: Any) -> dict[str, Any]:
    from test_tessellations_page import _run

    return _run(_STEPS + body, **options)


_STEPS = r"""
  const steps = () => wall.state().steps;
  const able = () => {
    const state = wall.historyState();
    return [state.canUndo, state.canRedo];
  };
  const undo = async () => {
    const done = wall.undo();
    await settle(2000);
    return done;
  };
  const redo = async () => {
    const done = wall.redo();
    await settle(2000);
    return done;
  };
  // A number typed a key at a time into a box that has the keys.
  const keys = async (selector, typed) => {
    const box = $(selector);
    box.focus();
    for (let end = 1; end <= typed.length; end += 1) {
      box.value = typed.slice(0, end);
      box.dispatchEvent(new Event("input", { bubbles: true }));
      await settle(700);
    }
  };
  const leave = async (selector) => {
    const box = $(selector);
    box.dispatchEvent(new Event("change", { bubbles: true }));
    box.blur();
    await settle(1000);
  };
  const checked = (name) => $(`input[name="${name}"]:checked`)?.value ?? null;
"""


def test_every_change_on_the_rail_is_one_step_that_undo_and_redo_put_back() -> None:
    out = _page(
        r"""
  await smallWall(2, 2);
  const first = steps();
  // A number typed a key at a time is one step, once its box is left.
  await keys("#tessWallWidth", "170");
  out.typing = steps();
  await leave("#tessWallWidth");
  out.left = [steps(), wall.state().job.wall_width_mm];
  click('input[name="tessDesign"][value="cleat"]');
  await settle(1000);
  click("#tessPrintFiles");
  await settle(1000);
  click('input[name="tessFileType"][value="stl"]');
  await settle(1000);
  out.clicked = [
    steps(), checked("tessDesign"), $("#tessPrintFiles").checked, checked("tessFileType"),
  ];
  const seen = () => [
    wall.state().job.wall_width_mm, $("#tessWallWidth").value, checked("tessDesign"),
    $("#tessPrintFiles").checked, checked("tessFileType"),
  ];
  out.undone = [];
  for (let one = 0; one < 4; one += 1) {
    await undo();
    out.undone.push([steps(), ...seen()]);
  }
  out.redone = [];
  for (let one = 0; one < 2; one += 1) {
    await redo();
    out.redone.push([steps(), ...seen()]);
  }
  // A new change after an undo drops the steps ahead.
  await undo();
  out.beforeNew = [steps(), able()];
  type("#tessColumns", 3);
  await settle(1000);
  out.afterNew = [steps(), able(), wall.state().job.columns];
  out.first = first;
  out.read = sent(RELIEF).length;
"""
    )
    first = out["first"][0]
    assert out["first"] == [first, 0]
    # Each key typed is no step; leaving the box is one.
    assert out["typing"] == [first, 0]
    assert out["left"] == [[first + 1, 0], 170]
    assert out["clicked"] == [[first + 4, 0], "cleat", False, "stl"]
    # Undo walks back one change at a time, the boxes and choices with it.
    assert out["undone"] == [
        [[first + 3, 1], 170, "170", "cleat", False, "obj"],
        [[first + 2, 2], 170, "170", "cleat", True, "obj"],
        [[first + 1, 3], 170, "170", "flat", True, "obj"],
        [[first, 4], 160, "160", "flat", True, "obj"],
    ]
    assert out["redone"] == [
        [[first + 1, 3], 170, "170", "flat", True, "obj"],
        [[first + 2, 2], 170, "170", "cleat", True, "obj"],
    ]
    assert out["beforeNew"] == [[first + 1, 3], [True, True]]
    assert out["afterNew"] == [[first + 2, 0], [True, False], 3]
    # No step read the relief again.
    assert out["read"] == 1


def test_a_quarter_turn_undoes_by_reading_the_relief_again_with_its_rows_kept() -> None:
    out = _page(
        r"""
  await smallWall(2, 1);
  const first = steps();
  out.before = [wall.state().turns, wall.state().job.rows, sent(RELIEF).length];
  click("#tessTurnButton");
  await settle(2000);
  out.turned = [steps(), wall.state().turns, wall.state().job.rows, sent(RELIEF).length];
  // While the relief is read again, nothing more can be undone or redone.
  hold(RELIEF);
  wall.undo();
  await settle(0);
  out.reading = able();
  await release();
  await settle(2000);
  out.undone = [steps(), wall.state().turns, wall.state().job.rows, sent(RELIEF).length];
  await redo();
  out.redone = [steps(), wall.state().turns, wall.state().job.rows, sent(RELIEF).length];
  out.first = first;
"""
    )
    first = out["first"][0]
    turns, rows, read = out["before"]
    assert turns == 0
    turned = out["turned"]
    assert turned[0] == [first + 1, 0] and turned[1] == 1 and turned[3] == read + 1
    assert out["reading"] == [False, False]
    # Read again facing as it did, with the rows it had, and no new step.
    assert out["undone"] == [[first, 1], 0, rows, read + 2]
    assert out["redone"] == [[first + 1, 0], 1, turned[2], read + 3]


def test_undo_and_redo_stand_down_while_the_relief_is_read_again() -> None:
    """The header's Undo and Redo are greyed while a facing is read, whether
    a quarter turn or an Undo asked for it, and come back once it lands."""

    out = _page(
        r"""
  // What the header's buttons were last told, as app.js's sync reads it.
  let buttons = null;
  window.claylineHistoryControls = { sync: () => { buttons = able(); } };
  await smallWall(2, 1);
  type("#tessColumns", 3);
  await settle(1000);
  out.ready = buttons;
  hold(RELIEF);
  click("#tessTurnButton");
  await settle(0);
  out.turning = buttons;
  await release();
  await settle(2000);
  out.turned = buttons;
  hold(RELIEF);
  wall.undo();
  await settle(0);
  out.undoing = buttons;
  await release();
  await settle(2000);
  out.undone = buttons;
"""
    )
    assert out["ready"] == [True, False]
    assert out["turning"] == [False, False]
    assert out["turned"] == [True, False]
    assert out["undoing"] == [False, False]
    assert out["undone"] == [True, True]


_POT_AND_WALL = r"""
  const STORE = "clayline-ui-state.v1";
  const stored = () => JSON.parse(localStorage.getItem(STORE) || "null")?.modes?.weave || null;
  const potSaved = async () => {
    await settle(1000);
    weaveMode.commitPending();
    const snapshot = stored();
    const settings = JSON.parse(snapshot.pattern_json).settings;
    return { bottom: settings.bottom_layers, held: JSON.stringify(page.S.potInside ?? null) };
  };
  // A pot in Mesh Mode with three bottom layers.
  click("#weaveModeButton");
  await settle(1000);
  type("#weaveBottomLayers", 3);
  await settle(1000);
  click("#tessellationsModeButton");
  await smallWall(2, 1);
"""


def test_a_weave_change_undone_on_the_rail_leaves_the_walls_inside_and_the_pots() -> None:
    out = _page(
        _POT_AND_WALL
        + r"""
  out.pot = await potSaved();
  const first = steps();
  const shows = () => [
    $("#weaveBottomLayers").value, wall.state().job.bottom_layers, $("#weaveAmplitude").value,
    wall.state().patternOn,
  ];
  out.rail = shows();
  // The wall's own Inside, then its Weaves and Images on, then a Weave.
  type("#weaveBottomLayers", 2);
  await settle(2000);
  click("#tessPattern");
  await settle(1000);
  type("#weaveAmplitude", 2.5);
  await settle(2000);
  out.changed = [steps(), ...shows()];
  out.changedPot = await potSaved();
  out.undone = [];
  for (let one = 0; one < 3; one += 1) {
    await undo();
    out.undone.push([steps(), ...shows(), await potSaved()]);
  }
  out.redone = [];
  for (let one = 0; one < 3; one += 1) {
    await redo();
    out.redone.push([steps(), ...shows(), await potSaved()]);
  }
  // Back in Mesh Mode the Weave is the one the wall left, and the pot's
  // three bottom layers are there.
  click("#weaveModeButton");
  await settle(1000);
  out.mesh = [$("#weaveBottomLayers").value, $("#weaveAmplitude").value];
  out.first = first;
"""
    )
    first = out["first"][0]
    pot = out["pot"]
    assert pot["bottom"] == 3
    rail_bottom, rail_job, amplitude, pattern_on = out["rail"]
    assert (rail_bottom, rail_job, pattern_on) == ("0", 0, False)
    assert out["changed"] == [[first + 3, 0], "2", 2, "2.5", True]
    assert out["changedPot"] == pot
    # Each undo puts back one change, and the pot's Inside never moves.
    assert out["undone"] == [
        [[first + 2, 1], "2", 2, amplitude, True, pot],
        [[first + 1, 2], "2", 2, amplitude, False, pot],
        [[first, 3], "0", 0, amplitude, False, pot],
    ]
    assert out["redone"] == [
        [[first + 1, 2], "2", 2, amplitude, False, pot],
        [[first + 2, 1], "2", 2, amplitude, True, pot],
        [[first + 3, 0], "2", 2, "2.5", True, pot],
    ]
    assert out["mesh"] == ["3", "2.5"]


def test_the_printer_panel_on_the_rail_is_stepped_too() -> None:
    out = _page(
        r"""
  await smallWall(2, 1);
  const first = steps();
  const printer = () => [$("#weaveLayerHeight").value, $("#weaveFlow").value];
  out.before = printer();
  type("#weaveLayerHeight", 1.2);
  await settle(2000);
  type("#weaveFlow", 1.2);
  await settle(2000);
  out.changed = [steps(), ...printer()];
  await undo();
  out.once = [steps(), ...printer()];
  await undo();
  out.twice = [steps(), ...printer()];
  await redo();
  out.redone = [steps(), ...printer()];
  out.first = first;
"""
    )
    first = out["first"][0]
    layer, flow = out["before"]
    assert out["changed"] == [[first + 2, 0], "1.2", "1.2"]
    assert out["once"] == [[first + 1, 1], "1.2", flow]
    assert out["twice"] == [[first, 2], layer, flow]
    assert out["redone"] == [[first + 1, 1], "1.2", flow]


def test_a_change_made_in_mesh_mode_while_the_wall_is_away_stays_through_undo_and_redo() -> None:
    """A Weave and a printer setting changed on the wall, then another of each
    changed in Mesh Mode while the wall is away: back on the wall, Undo and
    Redo step only the wall's own changes, and Mesh Mode's stay."""

    out = _page(
        r"""
  const slide = (selector, value) => {
    const slider = $(selector);
    slider.value = String(value);
    slider.dispatchEvent(new Event("input", { bubbles: true }));
    slider.dispatchEvent(new Event("change", { bubbles: true }));
  };
  const seen = () => [
    steps(), $("#weaveAmplitude").value, $("#weaveTwist").value,
    $("#weaveLayerHeight").value, $("#weaveFlow").value,
  ];
  await smallWall(2, 1);
  click("#tessPattern");
  await settle(1000);
  out.before = seen();
  slide("#weaveAmplitude", 4);
  await settle(2000);
  type("#weaveLayerHeight", 1.2);
  await settle(2000);
  out.onWall = seen();
  click("#weaveModeButton");
  await settle(1000);
  slide("#weaveTwist", 0.5);
  await settle(2000);
  slide("#weaveFlow", 1.2);
  await settle(2000);
  out.away = steps();
  click("#tessellationsModeButton");
  await settle(2000);
  out.back = seen();
  out.undone = [];
  for (let one = 0; one < 2; one += 1) {
    await undo();
    out.undone.push(seen());
  }
  out.redone = [];
  for (let one = 0; one < 2; one += 1) {
    await redo();
    out.redone.push(seen());
  }
"""
    )
    first, amplitude, twist, layer, flow = out["before"]
    done = first[0]
    assert out["onWall"] == [[done + 2, 0], "4", twist, "1.2", flow]
    # Mesh Mode's own changes are not steps of the wall's, while it is away
    # or once it is back.
    assert out["away"] == [done + 2, 0]
    assert out["back"] == [[done + 2, 0], "4", "0.5", "1.2", "1.2"]
    assert out["undone"] == [
        [[done + 1, 1], "4", "0.5", layer, "1.2"],
        [[done, 2], amplitude, "0.5", layer, "1.2"],
    ]
    assert out["redone"] == [
        [[done + 1, 1], "4", "0.5", layer, "1.2"],
        [[done + 2, 0], "4", "0.5", "1.2", "1.2"],
    ]


def _blank_wall_page(body: str) -> dict[str, Any]:
    """The page on a blank wall of 6 by 3 tiles, with the helpers of
    tests/test_tessellations_same_pattern.py to give a tile its own settings
    in Mesh Mode."""

    from test_tessellations_page import _WEAVE, _run
    from test_tessellations_same_pattern import WALL_PAGE

    return _run(_WEAVE + WALL_PAGE + _STEPS + body, studio_controls=True)


def test_a_wall_undo_keeps_the_choices_and_tiles_own_mesh_mode_changed_while_it_was_away() -> None:
    """A Weave taken off in Mesh Mode takes its choice off the wall, and a
    tile given its own settings in Mesh Mode brings them back to the wall.
    Neither is a step of the wall's, and a wall Undo of the change made
    before them leaves them as Mesh Mode left them (requested 2026-12-09):
    no choice lands on another Weave, and no tile loses its own."""

    lays = _blank_wall_page(
        r"""
  await weave(2);
  click("#weaveAddWeave");
  await settle(300);
  type("#weaveAmplitude", 1.2);
  await settle(1000);
  click("#weaveAddWeave");
  await settle(300);
  type("#weaveAmplitude", 0.8);
  await settle(1000);
  // Weave 2 laid the same on every tile; Weave 3 across the wall.
  click('[data-weave-tab="1"]');
  await settle(300);
  click('input[name="tessWeaveLay"][value="same"]');
  await settle(1000);
  const seen = () => [
    steps(), wall.state().job.wall_width_mm, wall.state().job.weave_lays ?? null,
    (JSON.parse(weaveMode.wallWeaves()).extra_weaves || []).map((one) => one.settings.amplitude),
  ];
  out.three = seen();
  type("#tessWallWidth", 350);
  await settle(1000);
  out.wider = seen();
  // Weave 2 taken off in Mesh Mode: Weave 3 is Weave 2 now, still across.
  click("#weaveModeButton");
  await settle(1000);
  click('[data-weave-tab="1"]');
  await settle(300);
  click("#weaveRemoveWeave");
  await settle(1500);
  weaveMode.commitPending();
  await settle(500);
  click("#tessellationsModeButton");
  await settle(2000);
  out.back = seen();
  await undo();
  out.undone = seen();
  await redo();
  out.redone = seen();
"""
    )
    first = lays["three"][0][0]
    assert lays["three"] == [[first, 0], 360, ["across", "same"], [1.2, 0.8]]
    assert lays["wider"] == [[first + 1, 0], 350, ["across", "same"], [1.2, 0.8]]
    assert lays["back"] == [[first + 1, 0], 350, None, [0.8]]
    assert lays["undone"] == [[first, 1], 360, None, [0.8]]
    assert lays["redone"] == [[first + 1, 0], 350, None, [0.8]]

    own = _blank_wall_page(
        r"""
  await weave(2);
  const seen = () => [
    steps(), wall.state().job.wall_width_mm, wall.state().job.tile_settings ?? null,
  ];
  type("#tessWallWidth", 350);
  await settle(1000);
  out.wider = seen();
  // The first tile given an Amplitude of its own in Mesh Mode.
  point("click", 25, 125);
  await settle(300);
  await openTile();
  type("#weaveAmplitude", 1);
  await settle(1000);
  weaveMode.commitPending();
  await settle(300);
  click("#tessellationsModeButton");
  await settle(2000);
  out.back = seen();
  await undo();
  out.undone = seen();
  await redo();
  out.redone = seen();
"""
    )
    done = own["wider"][0][0]
    assert own["wider"] == [[done, 0], 350, None]
    back = own["back"]
    assert back[:2] == [[done, 0], 350]
    (name,) = back[2]
    assert back[2] == {name: {"weaves": [{"amplitude": 1}]}}
    assert own["undone"] == [[done - 1, 1], 360, back[2]]
    assert own["redone"] == [[done, 0], 350, back[2]]

    # A step that gave one tile its own on the wall, then another tile given
    # its own in Mesh Mode: Undo takes the first tile's away and keeps the
    # other's.
    two = _blank_wall_page(
        r"""
  await weave(2);
  const seen = () => [steps(), wall.state().job.tile_settings ?? null];
  point("click", 25, 125);
  await settle(300);
  toggle('#tessTileTermList input[data-term-kind="weaves"]', false);
  await settle(1000);
  out.first = seen();
  point("click", 75, 125);
  await settle(300);
  await openTile();
  type("#weaveAmplitude", 1);
  await settle(1000);
  weaveMode.commitPending();
  await settle(300);
  click("#tessellationsModeButton");
  await settle(2000);
  out.back = seen();
  await undo();
  out.undone = seen();
  await redo();
  out.redone = seen();
"""
    )
    done, (first,) = two["first"][0][0], two["first"][1].items()
    assert first[1] == {"weaves": [{"wave_on": False}]}
    other = {name: own for name, own in two["back"][1].items() if name != first[0]}
    assert list(other.values()) == [{"weaves": [{"amplitude": 1}]}]
    assert two["back"] == [[done, 0], {first[0]: first[1], **other}]
    assert two["undone"] == [[done - 1, 1], other]
    assert two["redone"] == [[done, 0], {first[0]: first[1], **other}]


def test_how_each_weave_counts_its_skip_layers_stays_with_it_through_taking_off_and_undo() -> None:
    """Skip layers and fades, Along the wall or On each tile (requested
    2026-12-10), stay with their own Weave: a Weave taken off on the wall
    takes its choice with it, Undo brings both back, and a Weave taken off
    in Mesh Mode while the wall is away does the same."""

    out = _blank_wall_page(
        r"""
  await weave(2);
  toggle("#weaveLayerSkipEnabled", true);
  await settle(1000);
  click('input[name="tessWeaveSkip"][value="wall"]');
  await settle(1000);
  for (const amplitude of [1.2, 0.8]) {
    click("#weaveAddWeave");
    await settle(300);
    type("#weaveAmplitude", amplitude);
    toggle("#weaveLayerSkipEnabled", true);
    await settle(1000);
  }
  // Weaves 1 and 3 counted along the wall; Weave 2 on each tile.
  click('input[name="tessWeaveSkip"][value="wall"]');
  await settle(1000);
  const seen = () => [steps(), wall.state().job.weave_skips ?? null,
    (JSON.parse(weaveMode.wallWeaves()).extra_weaves || []).map((one) => one.settings.amplitude)];
  out.three = seen();
  click('[data-weave-tab="1"]');
  await settle(300);
  out.secondShown = checked("tessWeaveSkip");
  click("#weaveRemoveWeave");
  await settle(1500);
  out.removed = seen();
  click('[data-weave-tab="1"]');
  await settle(300);
  out.thirdShown = checked("tessWeaveSkip");
  await undo();
  out.undone = seen();
  await redo();
  out.redone = seen();
  await undo();
  // Weave 2 taken off in Mesh Mode while the wall is away.
  click("#weaveModeButton");
  await settle(1000);
  click('[data-weave-tab="1"]');
  await settle(300);
  click("#weaveRemoveWeave");
  await settle(1500);
  weaveMode.commitPending();
  await settle(500);
  click("#tessellationsModeButton");
  await settle(2000);
  out.away = seen();
"""
    )
    done = out["three"][0][0]
    assert out["three"] == [[done, 0], ["wall", "tile", "wall"], [1.2, 0.8]]
    assert out["secondShown"] == "tile"
    assert out["removed"] == [[done + 1, 0], ["wall", "wall"], [0.8]]
    assert out["thirdShown"] == "wall"
    assert out["undone"] == [[done, 1], ["wall", "tile", "wall"], [1.2, 0.8]]
    assert out["redone"] == out["removed"]
    assert out["away"][1:] == [["wall", "wall"], [0.8]]


def test_a_wall_undo_on_one_weave_or_image_keeps_another_mesh_mode_changed_meanwhile() -> None:
    """Three Weaves: the second changed on the wall, the third in Mesh Mode
    while the wall was away. Undo and Redo on the wall step the second only:
    the third keeps what Mesh Mode gave it. The same for two Images."""

    weaves = _blank_wall_page(
        r"""
  await weave(2);
  click("#weaveAddWeave");
  await settle(300);
  type("#weaveAmplitude", 1.2);
  await settle(1000);
  click("#weaveAddWeave");
  await settle(300);
  type("#weaveAmplitude", 0.8);
  await settle(1000);
  const extra = () => JSON.parse(weaveMode.wallWeaves()).extra_weaves || [];
  const seen = () => [steps(), extra().map((one) => one.settings.amplitude)];
  click('[data-weave-tab="1"]');
  await settle(300);
  type("#weaveAmplitude", 3);
  await settle(1500);
  out.wall = seen();
  click("#weaveModeButton");
  await settle(1000);
  click('[data-weave-tab="2"]');
  await settle(300);
  type("#weaveAmplitude", 4);
  await settle(1500);
  weaveMode.commitPending();
  await settle(300);
  click("#tessellationsModeButton");
  await settle(2000);
  out.back = seen();
  await undo();
  out.undone = seen();
  await redo();
  out.redone = seen();
"""
    )
    done = weaves["wall"][0][0]
    assert weaves["wall"] == [[done, 0], [3, 0.8]]
    assert weaves["back"] == [[done, 0], [3, 4]]
    assert weaves["undone"] == [[done - 1, 1], [1.2, 4]]
    assert weaves["redone"] == [[done, 0], [3, 4]]

    images = _blank_wall_page(
        r"""
  await weave(2);
  click("#weaveAddImage");
  await settle(1000);
  click("#weaveAddImage");
  await settle(1000);
  const depth = 'input[data-image-key="amplitude"]';
  const seen = () => [
    steps(), (JSON.parse(weaveMode.wallWeaves()).images || []).map((one) => one.amplitude),
  ];
  out.two = seen();
  click('[data-image-tab="0"]');
  await settle(300);
  type(depth, 1.5);
  await settle(1500);
  out.wall = seen();
  click("#weaveModeButton");
  await settle(1000);
  click('[data-image-tab="1"]');
  await settle(300);
  type(depth, 2.5);
  await settle(1500);
  weaveMode.commitPending();
  await settle(300);
  click("#tessellationsModeButton");
  await settle(2000);
  out.back = seen();
  await undo();
  out.undone = seen();
  await redo();
  out.redone = seen();
"""
    )
    first, second = images["two"][1]
    done = images["wall"][0][0]
    assert images["wall"] == [[done, 0], [1.5, second]]
    assert images["back"] == [[done, 0], [1.5, 2.5]]
    assert images["undone"] == [[done - 1, 1], [first, 2.5]]
    assert images["redone"] == [[done, 0], [1.5, 2.5]]


def test_a_wall_undo_of_a_tiles_own_for_one_weave_keeps_its_own_for_another() -> None:
    """One tile with Weave 1 switched off for it on the wall, then given its
    own for Weave 2 in Mesh Mode while the wall was away: Undo on the wall
    switches Weave 1 back on for it and keeps its own for Weave 2."""

    out = _blank_wall_page(
        r"""
  await weave(2);
  click("#weaveAddWeave");
  await settle(300);
  type("#weaveAmplitude", 1.2);
  await settle(1000);
  const seen = () => [steps(), wall.state().job.tile_settings ?? null];
  point("click", 25, 125);
  await settle(300);
  toggle('#tessTileTermList input[data-term-kind="weaves"]', false);
  await settle(1000);
  out.off = seen();
  await openTile();
  click('[data-weave-tab="1"]');
  await settle(300);
  type("#weaveAmplitude", 2);
  await settle(1000);
  weaveMode.commitPending();
  await settle(300);
  click("#tessellationsModeButton");
  await settle(2000);
  out.back = seen();
  await undo();
  out.undone = seen();
  await redo();
  out.redone = seen();
"""
    )
    done, ((name, off),) = out["off"][0][0], out["off"][1].items()
    assert off == {"weaves": [{"wave_on": False}]}
    assert out["back"] == [[done, 0], {name: {"weaves": [{"wave_on": False}, {"amplitude": 2}]}}]
    assert out["undone"] == [[done - 1, 1], {name: {"weaves": [None, {"amplitude": 2}]}}]
    assert out["redone"] == out["back"]


def test_a_wall_undo_adding_or_taking_off_a_weave_keeps_mesh_modes_changes_on_the_others() -> None:
    """Two Weaves, a third added on the wall, then the second changed in Mesh
    Mode while the wall was away: Undo takes the third off and keeps the
    second as Mesh Mode left it, and Redo brings the third back beside it.
    Then the second taken off on the wall and a tile given its own for the
    third in Mesh Mode: Undo brings the second back, and the tile's own stays
    with the third, Redo too."""

    out = _blank_wall_page(
        r"""
  await weave(2);
  click("#weaveAddWeave");
  await settle(300);
  type("#weaveAmplitude", 1.2);
  await settle(1000);
  const extra = () => JSON.parse(weaveMode.wallWeaves()).extra_weaves || [];
  const seen = () => [steps(), extra().map((one) => one.settings.amplitude)];
  click("#weaveAddWeave");
  await settle(300);
  type("#weaveAmplitude", 0.8);
  await settle(1000);
  out.added = seen();
  click("#weaveModeButton");
  await settle(1000);
  click('[data-weave-tab="1"]');
  await settle(300);
  type("#weaveAmplitude", 4);
  await settle(1500);
  weaveMode.commitPending();
  await settle(300);
  click("#tessellationsModeButton");
  await settle(2000);
  out.back = seen();
  // Undo twice: the third's Amplitude, then the third itself.
  await undo();
  await undo();
  out.undone = seen();
  await redo();
  await redo();
  out.redone = seen();

  // The second taken off on the wall, then a tile's own for the third.
  const own = () => [steps(), extra().map((one) => one.settings.amplitude),
    wall.state().job.tile_settings ?? null];
  click('[data-weave-tab="1"]');
  await settle(300);
  click("#weaveRemoveWeave");
  await settle(1500);
  out.removed = own();
  point("click", 25, 125);
  await settle(300);
  await openTile();
  click('[data-weave-tab="1"]');
  await settle(300);
  type("#weaveAmplitude", 0.5);
  await settle(1000);
  weaveMode.commitPending();
  await settle(300);
  click("#tessellationsModeButton");
  await settle(2000);
  out.tileBack = own();
  await undo();
  out.removeUndone = own();
  await redo();
  out.removeRedone = own();
"""
    )
    done = out["added"][0][0]
    assert out["added"] == [[done, 0], [1.2, 0.8]]
    assert out["back"] == [[done, 0], [4, 0.8]]
    assert out["undone"] == [[done - 2, 2], [4]]
    assert out["redone"] == [[done, 0], [4, 0.8]]
    removed = out["removed"]
    assert removed[1:] == [[0.8], None]
    ((name, mine),) = out["tileBack"][2].items()
    assert out["tileBack"][:2] == [removed[0], [0.8]]
    assert mine == {"weaves": [None, {"amplitude": 0.5}]}
    assert out["removeUndone"] == [
        [removed[0][0] - 1, 1],
        [4, 0.8],
        {name: {"weaves": [None, None, {"amplitude": 0.5}]}},
    ]
    assert out["removeRedone"] == out["tileBack"]


def test_a_wall_undo_bringing_back_an_image_keeps_mesh_modes_change_on_the_other() -> None:
    """Two Images, the second laid the same on every tile, the first taken off
    on the wall, then the second changed in Mesh Mode while the wall was
    away: Undo brings the first back before it, the second keeps Mesh
    Mode's depth and its choice, and Redo takes the first off again."""

    out = _blank_wall_page(
        r"""
  const depth = 'input[data-image-key="amplitude"]';
  const seen = () => [
    steps(), (JSON.parse(weaveMode.wallWeaves()).images || []).map((one) => one.amplitude),
    wall.state().job.image_lays ?? null,
  ];
  await weave(2);
  click("#weaveAddImage");
  await settle(1000);
  click("#weaveAddImage");
  await settle(1000);
  click('[data-image-tab="0"]');
  await settle(300);
  type(depth, 0.5);
  await settle(1500);
  click('[data-image-tab="1"]');
  await settle(300);
  click('input[name="tessImageLay"][value="same"]');
  await settle(1000);
  out.two = seen();
  click('[data-image-tab="0"]');
  await settle(300);
  click("#weaveRemoveImage");
  await settle(1500);
  out.removed = seen();
  click("#weaveModeButton");
  await settle(1000);
  type(depth, 2.5);
  await settle(1500);
  weaveMode.commitPending();
  await settle(300);
  click("#tessellationsModeButton");
  await settle(2000);
  out.back = seen();
  await undo();
  out.undone = seen();
  await redo();
  out.redone = seen();
"""
    )
    (done, _), (first, second), lays = out["two"]
    assert (first, lays) == (0.5, ["across", "same"])
    assert out["removed"] == [[done + 1, 0], [second], ["same"]]
    assert out["back"] == [[done + 1, 0], [2.5], ["same"]]
    assert out["undone"] == [[done, 1], [0.5, 2.5], ["across", "same"]]
    assert out["redone"] == [[done + 1, 0], [2.5], ["same"]]


_AWAY = r"""
  const amplitudes = () => (JSON.parse(weaveMode.wallWeaves()).extra_weaves || [])
    .map((one) => one.settings.amplitude);
  const depths = () => (JSON.parse(weaveMode.wallWeaves()).images || [])
    .map((one) => one.amplitude);
  const away = async (inMeshMode) => {
    click("#weaveModeButton");
    await settle(1000);
    await inMeshMode();
    weaveMode.commitPending();
    await settle(300);
    click("#tessellationsModeButton");
    await settle(2000);
  };
  const steppedBack = async () => {
    out.back = seen();
    await undo();
    out.undone = seen();
    await redo();
    out.redone = seen();
  };
"""


def test_a_weave_or_image_mesh_mode_adds_or_takes_off_meanwhile_stays_through_a_wall_undo() -> None:
    """A Weave or an Image added or taken off in Mesh Mode while the wall was
    away stays added or taken off through a wall Undo and Redo of a change
    made before it, and the step's choice lands on the Weave it was made
    for (requested 2026-12-09)."""

    added = _blank_wall_page(
        _AWAY
        + r"""
  const seen = () => [steps(), amplitudes()];
  await weave(2);
  click("#weaveAddWeave");
  await settle(300);
  type("#weaveAmplitude", 1.2);
  await settle(1000);
  type("#weaveAmplitude", 2);
  await settle(1000);
  out.wall = seen();
  await away(async () => {
    click("#weaveAddWeave");
    await settle(300);
    type("#weaveAmplitude", 0.8);
    await settle(1500);
  });
  await steppedBack();
"""
    )
    done = added["wall"][0][0]
    assert added["wall"] == [[done, 0], [2]]
    assert added["back"] == [[done, 0], [2, 0.8]]
    assert added["undone"] == [[done - 1, 1], [1.2, 0.8]]
    assert added["redone"] == [[done, 0], [2, 0.8]]

    taken = _blank_wall_page(
        _AWAY
        + r"""
  const seen = () => [steps(), amplitudes(), wall.state().job.weave_lays ?? null];
  await weave(2);
  click("#weaveAddWeave");
  await settle(300);
  type("#weaveAmplitude", 1.2);
  await settle(1000);
  click("#weaveAddWeave");
  await settle(300);
  type("#weaveAmplitude", 0.8);
  await settle(1000);
  type("#weaveAmplitude", 3);
  await settle(1000);
  click('input[name="tessWeaveLay"][value="same"]');
  await settle(1000);
  out.wall = seen();
  // Weave 2 taken off in Mesh Mode: Weave 3 is Weave 2 now.
  await away(async () => {
    click('[data-weave-tab="1"]');
    await settle(300);
    click("#weaveRemoveWeave");
    await settle(1500);
  });
  out.back = seen();
  await undo();
  out.undone = seen();
  await undo();
  out.undone2 = seen();
  await redo();
  await redo();
  out.redone = seen();
"""
    )
    done = taken["wall"][0][0]
    assert taken["wall"] == [[done, 0], [1.2, 3], ["across", "across", "same"]]
    assert taken["back"] == [[done, 0], [3], ["across", "same"]]
    # Weave 3's choice, then its Amplitude, step back on it as Weave 2.
    assert taken["undone"] == [[done - 1, 1], [3], None]
    assert taken["undone2"] == [[done - 2, 2], [0.8], None]
    assert taken["redone"] == [[done, 0], [3], ["across", "same"]]

    images = _blank_wall_page(
        _AWAY
        + r"""
  const seen = () => [steps(), depths(), wall.state().job.image_lays ?? null];
  const depth = 'input[data-image-key="amplitude"]';
  await weave(2);
  click("#weaveAddImage");
  await settle(1000);
  click("#weaveAddImage");
  await settle(1000);
  // Two Images alike in every setting cannot be told apart once one is
  // taken off: the first is made another depth.
  click('[data-image-tab="0"]');
  await settle(300);
  type(depth, 0.5);
  await settle(1500);
  out.two = seen();
  click('[data-image-tab="1"]');
  await settle(300);
  type(depth, 1.5);
  await settle(1500);
  click('input[name="tessImageLay"][value="same"]');
  await settle(1000);
  out.wall = seen();
  // The first Image taken off in Mesh Mode: the second is the first now.
  await away(async () => {
    click('[data-image-tab="0"]');
    await settle(300);
    click("#weaveRemoveImage");
    await settle(1500);
  });
  out.back = seen();
  await undo();
  out.undone = seen();
  await undo();
  out.undone2 = seen();
  await redo();
  await redo();
  out.redone = seen();
"""
    )
    first, second = images["two"][1]
    assert first == 0.5
    done = images["wall"][0][0]
    assert images["wall"] == [[done, 0], [first, 1.5], ["across", "same"]]
    assert images["back"] == [[done, 0], [1.5], ["same"]]
    assert images["undone"] == [[done - 1, 1], [1.5], None]
    assert images["undone2"] == [[done - 2, 2], [second], None]
    assert images["redone"] == [[done, 0], [1.5], ["same"]]


def test_a_wall_step_adding_a_weave_or_image_keeps_what_mesh_mode_added_or_took_off() -> None:
    """A Weave or an Image added or taken off on the wall, by a button, a
    Reset or a picture, then Weaves or Images added or taken off in Mesh Mode
    while the wall was away. Ones Mesh Mode only added come after the rest:
    a wall Undo or Redo of that step adds or takes off the step's own and
    leaves Mesh Mode's. Where Mesh Mode took one off and changed another,
    nothing tells the wall's from Mesh Mode's any more, so Undo never lays
    that step: it and the steps before it go, as steps on a relief no longer
    kept do, and every Weave stays as Mesh Mode left it. Before, that step's
    Weaves and Images came back whole: the one Mesh Mode added went, or the
    one it took off came back and the one it changed went, Redo leaving its
    change out (requested 2026-12-09)."""

    added = _blank_wall_page(
        _AWAY
        + r"""
  const seen = () => [steps(), amplitudes()];
  await weave(2);
  click("#weaveAddWeave");
  await settle(300);
  type("#weaveAmplitude", 1.2);
  await settle(1000);
  out.wall = seen();
  await away(async () => {
    click("#weaveAddWeave");
    await settle(300);
    type("#weaveAmplitude", 0.8);
    await settle(1500);
  });
  out.back = seen();
  out.undone = [await undo(), ...seen()];
  out.undone2 = [await undo(), ...seen(), able()];
  out.redone = [await redo(), ...seen()];
"""
    )
    done = added["wall"][0][0]
    assert added["wall"] == [[done, 0], [1.2]]
    assert added["back"] == [[done, 0], [1.2, 0.8]]
    # Weave 2's Amplitude steps back, then Weave 2 goes; Mesh Mode's stays.
    assert added["undone"] == [True, [done - 1, 1], [1, 0.8]]
    assert added["undone2"] == [True, [done - 2, 2], [0.8], [True, True]]
    assert added["redone"] == [True, [done - 1, 1], [1, 0.8]]

    reset = _blank_wall_page(
        _AWAY
        + r"""
  const seen = () => [steps(), wall.state().job.columns, amplitudes()];
  await weave(2);
  click("#weaveAddWeave");
  await settle(300);
  type("#weaveAmplitude", 1.2);
  await settle(1000);
  type("#tessColumns", 4);
  await settle(1000);
  click("#tessResetButton");
  await settle(2000);
  out.reset = seen();
  await away(async () => {
    click("#weaveAddWeave");
    await settle(300);
    type("#weaveAmplitude", 0.8);
    await settle(1500);
  });
  out.back = seen();
  out.undone = [await undo(), ...seen()];
  out.redone = [await redo(), ...seen()];
"""
    )
    (done, _), columns, kept = reset["reset"]
    assert (columns, kept) == (6, [])
    assert reset["back"] == [[done, 0], 6, [0.8]]
    # Undo brings back what Reset took, and Mesh Mode's Weave stays after it.
    assert reset["undone"] == [True, [done - 1, 1], 4, [1.2, 0.8]]
    assert reset["redone"] == [True, [done, 0], 6, [0.8]]

    picture = _page(
        _AWAY
        + _WHERE
        + _PICTURE
        + r"""
  const seen = () => [steps(), where(), depths()];
  await smallWall(2, 1);
  await choose("light.png", PNG);
  await settle(1000);
  out.picture = seen();
  await away(async () => {
    click("#weaveAddImage");
    await settle(1500);
    type('input[data-image-key="amplitude"]', 2.5);
    await settle(1500);
  });
  out.back = seen();
  out.undone = [await undo(), ...seen()];
  out.redone = [await redo(), ...seen()];
""",
        PNG=base64.b64encode(light_over_dark_png()).decode("ascii"),
    )
    (done, _), where, (first,) = picture["picture"]
    assert where == "blank"
    assert picture["back"] == [[done, 0], "blank", [first, 2.5]]
    # Undo puts the relief back and takes the picture's Image off; the Image
    # Mesh Mode added stays, and Redo puts the picture's back before it.
    assert picture["undone"] == [True, [done - 1, 1], "bump.obj", [2.5]]
    assert picture["redone"] == [True, [done, 0], "blank", [first, 2.5]]

    changed = _blank_wall_page(
        _AWAY
        + r"""
  const twists = () => (JSON.parse(weaveMode.wallWeaves()).extra_weaves || [])
    .map((one) => [one.settings.amplitude, one.settings.twist ?? 0]);
  const seen = () => [steps(), twists()];
  await weave(2);
  click("#weaveAddWeave");
  await settle(300);
  type("#weaveAmplitude", 1.2);
  await settle(1000);
  click("#weaveAddWeave");
  await settle(300);
  type("#weaveAmplitude", 0.8);
  await settle(1000);
  type("#weaveAmplitude", 3);
  await settle(1500);
  out.wall = seen();
  // One visit to Mesh Mode twists Weave 3 and takes Weave 2 off.
  await away(async () => {
    click('[data-weave-tab="2"]');
    await settle(300);
    type("#weaveTwist", 0.25);
    await settle(1500);
    click('[data-weave-tab="1"]');
    await settle(300);
    click("#weaveRemoveWeave");
    await settle(1500);
  });
  out.back = seen();
  out.undone = [];
  for (let press = 0; press < 5 && able()[0]; press += 1) {
    out.undone.push([await undo(), ...seen()]);
  }
  out.redone = [];
  for (let press = 0; press < 5 && able()[1]; press += 1) {
    out.redone.push([await redo(), ...seen()]);
  }
"""
    )
    done = changed["wall"][0][0]
    assert changed["wall"] == [[done, 0], [[1.2, 0], [3, 0]]]
    assert changed["back"] == [[done, 0], [[3, 0.25]]]
    # Nothing on the wall can be undone or redone without taking back what
    # Mesh Mode did: Weave 3 keeps its twist, and Weave 2 stays off.
    assert [press[2] for press in changed["undone"]] == [[[3, 0.25]]]
    assert [press[0] for press in changed["undone"]] == [False]
    assert changed["undone"][-1][1][0] == 0
    assert all(press[2] == [[3, 0.25]] for press in changed["redone"])
    assert all(press[0] is False for press in changed["redone"])


def test_a_slider_held_still_partway_through_a_drag_is_still_one_step() -> None:
    """A slider in the Printer, Weaves and Images panels on the rail, dragged
    with the pointer held still for seconds on the way: one step of the
    wall's once it is let go, and one Undo puts it back where it started."""

    out = _blank_wall_page(
        r"""
  const drag = async (slider, values) => {
    slider.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true }));
    for (const value of values) {
      slider.value = String(value);
      slider.dispatchEvent(new Event("input", { bubbles: true }));
      // Held still, far past the moment a change settles.
      await settle(3000);
    }
    slider.dispatchEvent(new PointerEvent("pointerup", { bubbles: true }));
    slider.dispatchEvent(new Event("change", { bubbles: true }));
    slider.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    await settle(3000);
  };
  await weave(2);
  click("#weaveAddImage");
  await settle(1500);
  out.dragged = [];
  for (const selector of ["#weaveFlow", "#weaveAmplitude", 'input[data-image-key="amplitude"]']) {
    const slider = $(selector);
    const [done, was] = [steps()[0], slider.value];
    await drag(slider, selector === "#weaveFlow" ? [1.1, 1.2, 1.3] : [3, 4, 5]);
    const dragged = slider.value;
    await undo();
    out.dragged.push([steps()[0] - done, slider.value === was, dragged]);
    await redo();
  }
"""
    )
    assert out["dragged"] == [[0, True, "1.3"], [0, True, "5"], [0, True, "5"]]


def test_undo_across_another_pattern_version_puts_the_steps_weaves_back_whole() -> None:
    """A pattern's version says which settings it carries. A wall step that
    raised it, then a Mesh Mode change that raised it further while the wall
    was away: Undo puts the step's own Weaves and Images back whole, never a
    pattern of one version holding another's settings."""

    out = _page(
        r"""
  const slide = (selector, value) => {
    const slider = $(selector);
    slider.value = String(value);
    slider.dispatchEvent(new Event("input", { bubbles: true }));
    slider.dispatchEvent(new Event("change", { bubbles: true }));
  };
  const look = () => {
    const pattern = JSON.parse(weaveMode.wallWeaves());
    const lobes = Object.keys(pattern.settings).filter((key) => /lobes|coves/.test(key)).sort();
    return [pattern.version, lobes];
  };
  await smallWall(2, 1);
  click("#tessPattern");
  await settle(1000);
  out.start = look();
  slide("#weaveFollowLobes", 1);
  await settle(2000);
  out.wall = look();
  click("#weaveModeButton");
  await settle(1000);
  slide("#weaveFlowLobes", 1);
  await settle(2000);
  click("#tessellationsModeButton");
  await settle(2000);
  out.back = look();
  await undo();
  out.undone = look();
  await redo();
  out.redone = look();
"""
    )
    follow = ["follow_coves", "follow_lobes"]
    every = ["flow_coves", "flow_lobes", "follow_coves", "follow_lobes"]
    assert out["start"] == [1, []]
    assert out["wall"] == [2, follow]
    assert out["back"] == [3, every]
    assert out["undone"] == [1, []]
    assert out["redone"] == [2, follow]


def _counted_page(body: str) -> dict[str, Any]:
    """The page with Mesh Mode counting each time the wall's steps read its
    pattern, as the panel runs it otherwise."""

    from test_tessellations_page import _PAGE, FOLDER, SHEET
    from weave_page_rig import run_page

    source = (STATIC / "weave.js").read_text(encoding="utf-8")
    marker = "  function patternObject() {\n"
    assert source.count(marker) == 1
    counter = (
        "    Error.stackTraceLimit = Math.max(Error.stackTraceLimit, 50);\n"
        "    if (/readWallStep|wallWeaves/.test(new Error().stack)) "
        "window.__stepReads = (window.__stepReads || 0) + 1;\n"
    )
    bump = base64.b64encode(bump_obj()).decode("ascii")
    constants = {"BUMP": bump, "FOLDER": FOLDER, "SHEET": SHEET}
    head = "".join(f"const {name} = {json.dumps(value)};\n" for name, value in constants.items())
    return run_page(
        head + _PAGE + _STEPS + body,
        tessellations=True,
        weave_source=source.replace(marker, marker + counter),
    )


def test_the_wall_reads_mesh_modes_pattern_once_for_a_change_there_and_never_for_its_own() -> None:
    """A step of the wall's reads Mesh Mode's Weaves and Images at most once
    per change (requested 2026-12-09): a change on the wall's own rail, or a
    click that changes nothing, reads them not at all, and a change in a
    lent panel, or an Undo that puts one back, reads them once."""

    out = _counted_page(
        r"""
  await smallWall(2, 1);
  click("#tessPattern");
  await settle(1000);
  const reads = () => window.__stepReads || 0;
  const change = async (what) => {
    const [read, done] = [reads(), steps()[0]];
    await what();
    return [steps()[0] - done, reads() - read];
  };
  out.wall = await change(async () => {
    click('input[name="tessDesign"][value="cleat"]');
    await settle(1000);
  });
  out.nothing = await change(async () => {
    click("#tessellationsWorkspace");
    await settle(1000);
  });
  out.weave = await change(async () => {
    type("#weaveAmplitude", 3);
    await settle(2000);
  });
  out.files = await change(async () => {
    click("#tessPrintFiles");
    await settle(1000);
  });
  out.undoFiles = await change(undo);
  out.undoWeave = await change(undo);
  out.amplitude = $("#weaveAmplitude").value;
"""
    )
    assert out["wall"] == [1, 0]
    assert out["nothing"] == [0, 0]
    assert out["weave"] == [1, 1]
    assert out["files"] == [1, 0]
    assert out["undoFiles"] == [-1, 0]
    assert out["undoWeave"] == [-1, 1]
    assert out["amplitude"] != "3"


def test_undo_then_redo_gives_back_the_very_same_weaves_and_images() -> None:
    out = _page(
        r"""
  await smallWall(2, 1);
  click("#tessPattern");
  await settle(1000);
  const weaves = () => weaveMode.wallWeaves();
  const kept = [weaves()];
  type("#weaveAmplitude", 3);
  await settle(2000);
  kept.push(weaves());
  const slug = $$("[data-texture-preset]")[0].dataset.texturePreset;
  click(`[data-texture-preset="${slug}"]`);
  await settle(1500);
  kept.push(weaves());
  click("#weaveAddImage");
  await settle(1500);
  kept.push(weaves());
  out.distinct = new Set(kept).size;
  out.undone = [];
  for (let back = 2; back >= 0; back -= 1) {
    await undo();
    out.undone.push(weaves() === kept[back]);
  }
  out.redone = [];
  for (let ahead = 1; ahead <= 3; ahead += 1) {
    await redo();
    out.redone.push(weaves() === kept[ahead]);
  }
"""
    )
    assert out["distinct"] == 4
    assert out["undone"] == [True, True, True]
    assert out["redone"] == [True, True, True]


def test_undo_never_leaves_a_pattern_holding_settings_its_version_does_not_carry() -> None:
    """Steps made at one pattern version, then Mesh Mode's own Reset while the
    wall is away, which takes the version lower: every Undo and Redo after
    leaves Mesh Mode a pattern whose version carries exactly its settings."""

    out = _page(
        r"""
  const slide = (selector, value) => {
    const slider = $(selector);
    slider.value = String(value);
    slider.dispatchEvent(new Event("input", { bubbles: true }));
    slider.dispatchEvent(new Event("change", { bubbles: true }));
  };
  const look = () => {
    const pattern = JSON.parse(weaveMode.wallWeaves());
    const lobes = Object.keys(pattern.settings).filter((key) => /lobes|coves/.test(key)).sort();
    return [pattern.version, lobes];
  };
  await smallWall(2, 1);
  click("#tessPattern");
  await settle(1000);
  out.start = look();
  slide("#weaveFollowLobes", 1);
  await settle(2000);
  type("#weaveAmplitude", 4);
  await settle(2000);
  out.wall = look();
  click("#weaveModeButton");
  await settle(1000);
  click("#weaveResetButton");
  await settle(2000);
  out.reset = look();
  click("#tessellationsModeButton");
  await settle(2000);
  out.looks = [];
  for (const step of [undo, undo, redo, redo]) {
    await step();
    out.looks.push(look());
  }
"""
    )
    follow = ["follow_coves", "follow_lobes"]
    assert out["start"] == [1, []]
    assert out["wall"] == [2, follow]
    assert out["reset"] == [1, []]
    carries = {1: [], 2: follow, 3: ["flow_coves", "flow_lobes", *follow]}
    for version, lobes in out["looks"]:
        assert sorted(lobes) == sorted(carries[version])
    assert out["looks"][-1] == [2, follow]


def test_mesh_mode_coming_up_is_where_the_next_step_starts_not_a_step() -> None:
    """What Mesh Mode sets by itself as it comes up is no step of the wall's,
    and no later Undo takes it back."""

    out = _page(
        r"""
  await smallWall(2, 1);
  click("#tessPattern");
  await settle(1000);
  const twist = $("#weaveTwist").value;
  // Mesh Mode sets a Weave by itself, as its starting settings do as they
  // land, and says it has come up.
  $("#weaveAmplitude").value = "3";
  const first = steps();
  window.claylineTessellations.meshReady();
  out.ready = [steps(), first];
  type("#weaveTwist", 0.25);
  await settle(2000);
  out.twisted = [steps()[0] - first[0], $("#weaveAmplitude").value, $("#weaveTwist").value];
  await undo();
  out.undone = [$("#weaveAmplitude").value, $("#weaveTwist").value === twist];
"""
    )
    assert out["ready"][0] == out["ready"][1]
    assert out["twisted"] == [1, "3", "0.25"]
    assert out["undone"] == ["3", True]


def test_mesh_mode_coming_up_after_the_wall_tells_it_where_its_steps_start() -> None:
    """Mesh Mode reads its starting settings after the wall's history has
    started: once they are in, it tells the wall, so a wall Undo later never
    takes them back (requested 2026-12-09). Mesh Mode is held back here
    until the wall has started, as a slow start would hold it."""

    import weave_page_rig
    from test_tessellations_page import _PAGE, FOLDER, SHEET

    source = (weave_page_rig.STATIC / "weave.js").read_text(encoding="utf-8")
    coming_up = "Promise.all([loadDefaults(),"
    assert source.count(coming_up) == 1
    held = source.replace(
        coming_up, "Promise.all([new Promise((go) => { window.meshUp = go; }), loadDefaults(),"
    )
    bump = base64.b64encode(bump_obj()).decode("ascii")
    constants = {"BUMP": bump, "FOLDER": FOLDER, "SHEET": SHEET}
    head = "".join(f"const {name} = {json.dumps(value)};\n" for name, value in constants.items())
    out = weave_page_rig.run_page(
        head
        + _PAGE
        + _STEPS
        + r"""
  out.held = [steps(), weaveMode.historyState().length];
  const twist = $("#weaveTwist").value;
  // Mesh Mode's starting settings land, a Weave among them, and it comes up.
  $("#weaveAmplitude").value = "3";
  window.meshUp();
  await settle(1000);
  out.up = [steps(), weaveMode.historyState().length];
  type("#weaveTwist", 0.25);
  await settle(2000);
  out.twisted = [steps(), $("#weaveAmplitude").value, $("#weaveTwist").value];
  await undo();
  out.undone = [steps(), $("#weaveAmplitude").value, $("#weaveTwist").value === twist];
""",
        weave_source=held,
        tessellations=True,
    )
    # The wall has started; Mesh Mode has not.
    assert out["held"] == [[0, 0], 0]
    assert out["up"] == [[0, 0], 1]
    assert out["twisted"] == [[1, 0], "3", "0.25"]
    assert out["undone"] == [[0, 1], "3", True]


def test_reset_is_one_step_that_puts_the_weaves_and_images_back_to_mesh_modes_start() -> None:
    out = _page(
        r"""
  const start = $("#weaveAmplitude").value;
  await smallWall(2, 1);
  click("#tessPattern");
  await settle(1000);
  type("#weaveAmplitude", 3);
  await settle(2000);
  type("#weaveLayerHeight", 1.2);
  await settle(2000);
  type("#tessColumns", 4);
  await settle(1000);
  const seen = () => [
    steps(), wall.state().job.columns, wall.state().job.design, $("#weaveAmplitude").value,
    $("#weaveLayerHeight").value, wall.state().relief?.filename ?? null,
  ];
  out.changed = seen();
  click("#tessResetButton");
  await settle(2000);
  out.reset = seen();
  await undo();
  out.undone = seen();
  await redo();
  out.redone = seen();
  out.start = start;
  out.read = sent(RELIEF).length;
"""
    )
    steps, columns, design, amplitude, layer, relief = out["changed"]
    assert (columns, design, amplitude, layer, relief) == (4, "flat", "3", "1.2", "bump.obj")
    done = steps[0]
    # The wall and the Weaves go back in one step; the printer and the relief stay.
    assert out["reset"] == [[done + 1, 0], 6, "cleat", out["start"], "1.2", "bump.obj"]
    assert out["undone"] == [[done, 1], 4, "flat", "3", "1.2", "bump.obj"]
    assert out["redone"] == out["reset"]
    assert out["read"] == 1


def test_reset_takes_openings_left_out_tiles_tiles_own_and_choices_and_undo_brings_them() -> None:
    """Reset with an opening, a tile left out, a tile's own setting and a
    Weave laid the same on every tile: one step that takes them all away,
    and one Undo brings them all back as they were."""

    from test_tessellations_outline_shapes import _SHAPES_PAGE
    from test_tessellations_outlines import _OUTLINE_PAGE
    from test_tessellations_page import _run

    out = _run(
        _OUTLINE_PAGE
        + _SHAPES_PAGE
        + _STEPS
        + r"""
  const look = () => {
    const job = wall.state().job;
    return [outline().openings.length, job.gaps ?? null, job.weave_lays ?? null,
      job.tile_settings ?? null, (JSON.parse(weaveMode.wallWeaves()).extra_weaves || []).length];
  };
  await smallWall(4, 2, 200);
  click("#tessPattern");
  await settle(1000);
  click("#weaveAddWeave");
  await settle(1500);
  click('input[name="tessWeaveLay"][value="same"]');
  await settle(1000);
  click("#tessOutlineTab");
  await settle(1000);
  click(tool("box"));
  await drag(px([60, 30]), px([100, 70]));
  click("#tessWallTab");
  await settle(1000);
  point("click", 20, 140);
  click("#tessLeaveTileButton");
  await settle(1000);
  point("click", 120, 140);
  await settle(300);
  toggle('#tessTileTermList input[data-term-kind="weaves"]', false);
  await settle(1000);
  out.before = [steps(), look()];
  click("#tessResetButton");
  await settle(2000);
  out.reset = [steps(), look()];
  await undo();
  out.undone = [steps(), look()];
  await redo();
  out.redone = [steps(), look()];
""",
        studio_controls=True,
    )
    (done, _), kept = out["before"]
    openings, gaps, lays, own, weaves = kept
    assert (openings, len(gaps), lays, weaves) == (1, 1, ["across", "same"], 1)
    assert list(own.values()) == [{"weaves": [{"wave_on": False}]}]
    assert out["reset"] == [[done + 1, 0], [0, None, None, None, 0]]
    assert out["undone"] == [[done, 1], kept]
    assert out["redone"] == out["reset"]


# A wall's Weaves and Images left in a state far from where Mesh Mode starts
# them: a texture on Weave 1, a second Weave, an Image, and Amplitude set by a
# slider that only says it moved (no change event), as a drag does.
_DIRTY = r"""
  const weaves = () => weaveMode.wallWeaves();
  const dirty = async () => {
    click("#tessPattern");
    await settle(1000);
    const counts = [steps()[0]];
    const slug = $$("[data-texture-preset]")[0].dataset.texturePreset;
    click(`[data-texture-preset="${slug}"]`);
    await settle(1500);
    counts.push(steps()[0]);
    click("#weaveAddWeave");
    await settle(1500);
    counts.push(steps()[0]);
    click("#weaveAddImage");
    await settle(1500);
    counts.push(steps()[0]);
    const slider = $("#weaveAmplitude");
    slider.value = "4";
    slider.dispatchEvent(new Event("input", { bubbles: true }));
    await settle(1500);
    counts.push(steps()[0]);
    return counts;
  };
  const brief = (json) => {
    const pattern = JSON.parse(json);
    return [(pattern.extra_weaves || []).length, (pattern.images || []).length];
  };
"""


def test_reset_puts_the_weaves_and_images_back_as_mesh_modes_own_reset_does() -> None:
    out = _page(
        _DIRTY
        + r"""
  await smallWall(2, 1);
  out.counts = await dirty();
  const before = weaves();
  click("#tessResetButton");
  await settle(2000);
  const reset = weaves();
  out.reset = [steps(), brief(before), brief(reset)];
  await redo();
  out.nothingAhead = weaves() === reset;
  await undo();
  out.undone = weaves() === before;
  await redo();
  out.redone = weaves() === reset;
  await undo();
  // Mesh Mode's own Reset, in Mesh Mode, from the same Weaves and Images,
  // lands where the wall's did.
  click("#weaveModeButton");
  await settle(1000);
  out.meshDirty = brief(page.weaveSettingsSnapshot().pattern_json);
  click("#weaveResetButton");
  await settle(2000);
  out.same = page.weaveSettingsSnapshot().pattern_json === reset;
  // And the wall's Reset after Mesh Mode's lands there again.
  click("#tessellationsModeButton");
  await settle(2000);
  await dirty();
  out.dirtyAgain = brief(weaves());
  click("#tessResetButton");
  await settle(2000);
  out.again = weaves() === reset;
"""
    )
    first, *counts = out["counts"]
    # The texture, the Weave, the Image and the slider were a step each.
    assert counts == [first + 1, first + 2, first + 3, first + 4]
    steps, dirty, reset = out["reset"]
    assert steps == [first + 5, 0]
    assert dirty == [1, 1] and reset == [0, 0]
    assert out["nothingAhead"] is True
    assert out["undone"] is True and out["redone"] is True
    assert out["meshDirty"] == [1, 1]
    assert out["same"] is True
    assert out["dirtyAgain"] == [1, 1]
    assert out["again"] is True


def test_a_tile_opened_in_mesh_mode_is_no_step_of_the_walls() -> None:
    out = _page(
        r"""
  await smallWall(2, 1);
  type("#tessColumns", 3);
  await settle(1000);
  const first = steps();
  point("click", 50, 50);
  await settle(1000);
  click("#tessOpenTileButton");
  await settle(4000);
  out.away = document.body.dataset.claylineMode;
  click("#tessellationsModeButton");
  await settle(2000);
  out.back = [steps(), wall.state().job.columns];
  await undo();
  out.undone = [steps(), wall.state().job.columns];
  out.first = first;
"""
    )
    first = out["first"][0]
    assert out["away"] == "weave"
    # Choosing the tile and opening it in Mesh Mode changed nothing on the
    # wall, and what the tile did to Mesh Mode is Mesh Mode's own.
    assert out["back"] == [[first, 0], 3]
    assert out["undone"] == [[first - 1, 1], 2]


def test_nothing_heard_while_the_wall_is_away_is_a_step_of_the_walls() -> None:
    """Mesh Mode tells the wall of its changes only while the wall shows.
    Told while the wall is away all the same, after a Weave laid the same on
    every tile was taken off there, the wall makes no step of it, and a wall
    Undo never brings the Weave's choice back."""

    out = _blank_wall_page(
        r"""
  const seen = () => [
    steps(), wall.state().job.wall_width_mm, wall.state().job.weave_lays ?? null,
    (JSON.parse(weaveMode.wallWeaves()).extra_weaves || []).length,
  ];
  await weave(2);
  click("#weaveAddWeave");
  await settle(300);
  click('input[name="tessWeaveLay"][value="same"]');
  await settle(1000);
  type("#tessWallWidth", 350);
  await settle(1000);
  out.wall = seen();
  click("#weaveModeButton");
  await settle(1000);
  click('[data-weave-tab="1"]');
  await settle(300);
  click("#weaveRemoveWeave");
  await settle(1500);
  document.activeElement.blur();
  window.claylineTessellations.meshSettled();
  await settle(1000);
  out.away = seen();
  click("#tessellationsModeButton");
  await settle(2000);
  out.back = seen();
  await undo();
  out.undone = seen();
"""
    )
    done = out["wall"][0][0]
    assert out["wall"] == [[done, 0], 350, ["across", "same"], 1]
    assert out["away"] == [[done, 0], 350, None, 0]
    assert out["back"] == [[done, 0], 350, None, 0]
    assert out["undone"] == [[done - 1, 1], 360, None, 0]


def test_the_test_bar_and_a_blank_walls_height_are_stepped_too() -> None:
    out = _page(
        r"""
  click("#tessBlankButton");
  await settle(1000);
  const first = steps();
  const height = () => [wall.state().blankHeight, $("#tessWallHeight").value];
  out.before = height();
  type("#tessWallHeight", 90);
  await settle(1000);
  out.typed = [steps(), ...height()];
  type("#tessBarFiredLength", 105.2);
  await settle(1000);
  out.bar = [steps(), wall.state().bar.fired[0], $("#tessBarFiredLength").value];
  await undo();
  out.barBack = [steps(), wall.state().bar.fired[0], $("#tessBarFiredLength").value];
  await undo();
  out.heightBack = [steps(), ...height()];
  out.first = first;
"""
    )
    first = out["first"][0]
    assert out["first"] == [first, 0]
    assert out["typed"] == [[first + 1, 0], 90, "90"]
    assert out["bar"] == [[first + 2, 0], 105.2, "105.2"]
    assert out["barBack"] == [[first + 1, 1], None, ""]
    assert out["heightBack"][0] == [first, 2]
    assert out["heightBack"][1:] == out["before"]


def test_opening_a_wall_file_starts_the_steps_afresh() -> None:
    from test_tessellations_wall_file import _page as wall_file_page

    out = wall_file_page(
        r"""
  click("#tessellationsModeButton");
  await settle(1000);
  click("#tessBlankButton");
  await settle(1000);
  type("#tessColumns", 2);
  await settle(1000);
  await until(ready, "the wall");
  const file = await keep();
  type("#tessColumns", 3);
  await settle(1000);
  out.before = wall.state().steps;
  out.opened = await openFile(file, "blank.clayline");
  await settle(1000);
  out.after = [wall.state().steps, wall.state().job.columns, wall.historyState().canUndo];
"""
    )
    assert out["before"][0] >= 2
    assert "opened" in out["opened"]
    assert out["after"] == [[0, 0], 2, False]


# Where the wall stands: the relief's file, a blank wall, or none.
_WHERE = r"""
  const where = () => {
    const relief = wall.state().relief;
    if (!relief) return null;
    return relief.blank ? "blank" : relief.filename;
  };
"""


def test_loading_a_relief_or_a_blank_wall_is_one_step_and_undo_puts_the_wall_before_back() -> None:
    """Loading a relief or starting a blank wall is one step, as loading a
    model is in Mesh Mode (requested 2026-12-09): the steps before it stay,
    and Undo puts back the wall before it, the relief read again from the
    file kept for it, and before the first relief, no wall at all."""

    out = _page(
        _WHERE
        + r"""
  out.start = [steps(), able(), where()];
  out.width = wall.state().job.wall_width_mm;
  type("#tessWallWidth", 170);
  await settle(1000);
  out.typed = steps();
  await choose("bump.obj", BUMP);
  out.relief = [steps(), where(), wall.state().job.wall_width_mm];
  const columns = wall.state().job.columns;
  type("#tessColumns", columns + 1);
  await settle(1000);
  click("#tessBlankButton");
  await settle(1000);
  const height = wall.state().blankHeight;
  out.blank = [steps(), where(), wall.state().job.columns];
  // What the blank wall shows, its plan or why it can't be made, comes back with Redo.
  out.blankStage = view().stage;
  const read = sent(RELIEF).length;
  const seen = () => [
    steps(), where(), wall.state().blankHeight, wall.state().job.columns === columns,
    wall.state().job.wall_width_mm, sent(RELIEF).length - read, view().stage,
  ];
  out.undone = [];
  for (let one = 0; one < 4; one += 1) {
    out.undone.push([await undo(), ...seen()]);
  }
  out.redone = [];
  for (let one = 0; one < 4; one += 1) {
    out.redone.push([await redo(), ...seen()]);
  }
  out.height = height;
"""
    )
    assert out["start"] == [[0, 0], [False, False], None]
    width = out["width"]
    assert width != 170
    assert out["typed"] == [1, 0]
    assert out["relief"] == [[2, 0], "bump.obj", 170]
    assert out["blank"][:2] == [[4, 0], "blank"]
    height = out["height"]
    # A new blank wall keeps the entered width and starts at a 3:2 aspect ratio.
    assert height == pytest.approx(170 * 2 / 3)
    assert out["undone"] == [
        # Back on the relief, read again once, with the columns typed on it.
        [True, [3, 1], "bump.obj", None, False, 170, 1, ["Wall"]],
        [True, [2, 2], "bump.obj", None, True, 170, 1, ["Wall"]],
        # Before the relief there was no wall.
        [True, [1, 3], None, None, True, 170, 1, ["Empty"]],
        [True, [0, 4], None, None, True, width, 1, ["Empty"]],
    ]
    assert out["redone"] == [
        [True, [1, 3], None, None, True, 170, 1, ["Empty"]],
        [True, [2, 2], "bump.obj", None, True, 170, 2, ["Wall"]],
        [True, [3, 1], "bump.obj", None, False, 170, 2, ["Wall"]],
        [True, [4, 0], "blank", height, False, 170, 2, out["blankStage"]],
    ]


def _square_bump() -> str:
    """The bump's slab drawn 100 tall instead of 60: another relief, square."""

    lines = []
    for line in bump_obj().decode("ascii").splitlines():
        if line.startswith("v "):
            _, x, y, z = line.split()
            line = f"v {x} {float(y) * 100.0 / 60.0:.4f} {z}"
        lines.append(line)
    return base64.b64encode("\n".join(lines).encode("ascii") + b"\n").decode("ascii")


def test_undo_after_another_relief_puts_back_the_relief_before_as_it_was() -> None:
    """A bump with two faces, flipped, with an outline drawn on it, then a
    square relief: Undo reads the bump again facing as it was, and its
    outline and width come back exactly, never stretched onto the square."""

    out = _page(
        _WHERE
        + r"""
  const seen = () => [
    steps(), where(), wall.state().flip, wall.state().job.wall_width_mm, wall.state().outline.kind,
    JSON.stringify(wall.state().outline.points), wall.state().plan?.ok ?? null,
  ];
  await smallWall(2, 1, 160);
  click("#tessFlipButton");
  await settle(1000);
  click('input[name="tessOutline"][value="drawn"]');
  await settle(1000);
  type("#tessWallWidth", 200);
  await settle(1000);
  out.bump = seen();
  await choose("square.obj", SQUARE);
  out.square = seen();
  const read = sent(RELIEF).length;
  out.undone = [await undo(), ...seen()];
  out.readAs = sent(RELIEF).at(-1).url.split("?")[1];
  out.redone = [await redo(), ...seen()];
  out.read = sent(RELIEF).length - read;
""",
        BUMP=base64.b64encode(bump_obj(back=3.0)).decode("ascii"),
        SQUARE=_square_bump(),
    )
    steps, where, flip, width, kind, _points, ok = out["bump"]
    assert (where, flip, width, kind, ok) == ("bump.obj", True, 200, "drawn", True)
    done = steps[0]
    assert out["square"][:3] == [[done + 1, 0], "square.obj", False]
    assert out["undone"] == [True, [done, 1], *out["bump"][1:]]
    assert out["readAs"] == "filename=bump.obj&flip=1&turns=0"
    assert out["redone"] == [True, *out["square"]]
    assert out["read"] == 2


def test_a_relief_that_lands_while_the_wall_is_away_is_still_one_step() -> None:
    """A relief chosen on the wall, then Mesh Mode opened before it is read
    and a Weave changed there: the relief is still one step of the wall's,
    Undo puts the relief before it back, and Mesh Mode's change stays."""

    out = _page(
        r"""
  const seen = () => [
    steps(), wall.state().relief?.filename ?? null, wall.state().job.wall_width_mm,
    $("#weaveTwist").value,
  ];
  await smallWall(2, 1);
  type("#tessWallWidth", 170);
  await settle(1000);
  out.start = seen();
  hold(RELIEF);
  await choose("square.obj", SQUARE);
  click("#weaveModeButton");
  await settle(1000);
  type("#weaveTwist", 0.5);
  await settle(2000);
  await release();
  await settle(3000);
  out.landed = seen();
  click("#tessellationsModeButton");
  await settle(2000);
  out.back = seen();
  out.undone = [await undo(), ...seen()];
  out.redone = [await redo(), ...seen()];
""",
        SQUARE=_square_bump(),
    )
    (done, _), relief, width, twist = out["start"]
    assert (relief, width, twist) == ("bump.obj", 170, "0")
    landed = [[done + 1, 0], "square.obj", 170, "0.5"]
    # Read while Mesh Mode showed, the relief is a step as it lands.
    assert out["landed"] == landed
    assert out["back"] == landed
    # Undo puts the bump back as it was, and the twist Mesh Mode gave stays.
    assert out["undone"] == [True, [done, 1], "bump.obj", 170, "0.5"]
    assert out["redone"] == [True, *landed]


def test_a_quarter_turn_or_a_flip_that_lands_while_the_wall_is_away_is_still_one_step() -> None:
    """A quarter turn or a flip pressed on the wall, then Mesh Mode opened
    before the relief is read again facing its new way: the new facing is
    still one step of the wall's, as a relief that lands meanwhile is. Undo
    faces the relief as it was, Redo as it was turned, and what Mesh Mode
    changed meanwhile stays. Before, the facing made no step, and Undo took
    back the change before it instead."""

    out = _page(
        r"""
  const seen = () => [
    steps(), wall.state().turns, wall.state().flip, wall.state().job.columns,
    $("#weaveTwist").value,
  ];
  // The button pressed, Mesh Mode opened while the relief is read again and
  // a Weave changed there, then back to the wall.
  const away = async (button, twist) => {
    hold(RELIEF);
    click(button);
    await settle(0);
    click("#weaveModeButton");
    await settle(1000);
    type("#weaveTwist", twist);
    await settle(2000);
    await release();
    await settle(2000);
    click("#tessellationsModeButton");
    await settle(2000);
  };
  await smallWall(2, 1);
  type("#tessColumns", 3);
  await settle(1000);
  out.start = seen();
  await away("#tessTurnButton", 0.25);
  out.turned = seen();
  out.unturned = [await undo(), ...seen()];
  out.returned = [await redo(), ...seen()];
  await away("#tessFlipButton", 0.5);
  out.flipped = seen();
  out.unflipped = [await undo(), ...seen()];
  out.reflipped = [await redo(), ...seen()];
""",
        # A relief with something on its back, so that it can be flipped.
        BUMP=base64.b64encode(bump_obj(back=3.0)).decode("ascii"),
    )
    (done, _), *start = out["start"]
    assert start == [0, False, 3, "0"]
    assert out["turned"] == [[done + 1, 0], 1, False, 3, "0.25"]
    assert out["unturned"] == [True, [done, 1], 0, False, 3, "0.25"]
    assert out["returned"] == [True, [done + 1, 0], 1, False, 3, "0.25"]
    assert out["flipped"] == [[done + 2, 0], 1, True, 3, "0.5"]
    assert out["unflipped"] == [True, [done + 1, 1], 1, False, 3, "0.5"]
    assert out["reflipped"] == [True, [done + 2, 0], 1, True, 3, "0.5"]


def test_a_relief_no_longer_kept_takes_the_steps_that_need_it_with_it() -> None:
    """The last three reliefs are kept for Undo, as Mesh Mode keeps its last
    three models. A fourth lets the first go, and every step made on it:
    Undo stops at the oldest relief still kept and never shows the first."""

    out = _page(
        _WHERE
        + r"""
  await choose("first.obj", BUMP);
  type("#tessColumns", 5);
  await settle(1000);
  await choose("second.obj", BUMP);
  type("#tessColumns", 6);
  await settle(1000);
  await choose("third.obj", BUMP);
  await choose("fourth.obj", BUMP);
  out.loaded = steps();
  out.undone = [];
  while (wall.historyState().canUndo) {
    out.undone.push([await undo(), where(), wall.state().job.columns]);
  }
  out.left = [steps(), able()];
  out.firstRead = sent(RELIEF).filter((request) => request.url.includes("first.obj")).length;
"""
    )
    assert out["loaded"] == [3, 0]
    assert out["undone"] == [
        [True, "third.obj", 6],
        [True, "second.obj", 6],
        [True, "second.obj", 5],
    ]
    assert out["left"] == [[0, 3], [False, True]]
    assert out["firstRead"] == 1


def test_a_relief_that_cannot_be_read_again_leaves_the_wall_and_the_step() -> None:
    """Undo back onto a relief that cannot be read again leaves the wall on
    screen as it is and the step still there to take, and puts it back once
    it reads."""

    out = _page(
        _WHERE
        + r"""
  const answering = window.fetch;
  let refuse = false;
  window.fetch = (url, init) => (refuse && String(url).startsWith(RELIEF)
    ? Promise.resolve(new Response(JSON.stringify({ detail: "no" }), {
      status: 500, headers: { "Content-Type": "application/json" },
    }))
    : answering(url, init));
  await smallWall(2, 1);
  type("#tessColumns", 3);
  await settle(1000);
  await choose("square.obj", SQUARE);
  const seen = () => [
    steps(), able(), where(), wall.state().job.columns, wall.state().plan?.ok ?? null,
  ];
  out.square = seen();
  refuse = true;
  out.refused = [await undo(), ...seen()];
  refuse = false;
  out.undone = [await undo(), ...seen()];
""",
        SQUARE=_square_bump(),
    )
    steps, buttons, where, _columns, ok = out["square"]
    assert (buttons, where, ok) == ([True, False], "square.obj", True)
    assert out["refused"] == [True, *out["square"]]
    assert out["undone"] == [True, [steps[0] - 1, 1], [True, True], "bump.obj", 3, True]


# A picture read and sent as Clayline's own window does, its upload answered
# here: `letPictureIn` lets a held upload through.
_PICTURE = r"""
  const picture = () => page.S.images[0]?.data_base64 ?? null;
  window.FileReader = class {
    readAsDataURL() {
      this.result = `data:image/png;base64,${PNG}`;
      queueMicrotask(() => this.onload?.());
    }
  };
  let holdPicture = false;
  let refusePicture = false;
  let letPictureIn = () => {};
  const uploading = window.fetch;
  window.fetch = (url, init) => {
    if (!String(url).includes("/api/images/upload")) return uploading(url, init);
    const json = { "Content-Type": "application/json" };
    const answer = () => (refusePicture
      ? new Response(JSON.stringify({ detail: "no" }), { status: 500, headers: json })
      : new Response(JSON.stringify({
        image: { name: "light.png", data_base64: PNG }, info: { width: 24, height: 16 },
      }), { headers: json }));
    if (!holdPicture) return Promise.resolve(answer());
    return new Promise((resolve) => { letPictureIn = () => resolve(answer()); });
  };
"""


def test_undo_after_a_picture_puts_the_relief_back_and_takes_the_image_away() -> None:
    out = _page(
        _WHERE
        + _PICTURE
        + r"""
  await smallWall(2, 1);
  type("#tessColumns", 3);
  await settle(1000);
  const seen = () => [steps(), where(), wall.state().job.columns, page.S.images.length];
  out.relief = seen();
  await choose("light.png", PNG);
  await settle(1000);
  const bytes = picture();
  out.picture = [...seen(), bytes === PNG];
  out.undone = [await undo(), ...seen()];
  out.redone = [await redo(), ...seen(), picture() === bytes];
""",
        PNG=base64.b64encode(light_over_dark_png()).decode("ascii"),
    )
    steps, where, columns, images = out["relief"]
    assert (where, columns, images) == ("bump.obj", 3, 0)
    done = steps[0]
    assert out["picture"][0] == [done + 1, 0]
    assert out["picture"][1] == "blank" and out["picture"][3:] == [1, True]
    assert out["undone"] == [True, [done, 1], "bump.obj", 3, 0]
    assert out["redone"] == [True, *out["picture"]]


def test_undo_and_redo_stand_down_while_a_picture_is_read() -> None:
    """The header's Undo and Redo are greyed while a picture is read, and come
    back once it lands or cannot be laid on a wall."""

    out = _page(
        _PICTURE
        + r"""
  let buttons = null;
  window.claylineHistoryControls = { sync: () => { buttons = able(); } };
  await smallWall(2, 1);
  type("#tessColumns", 3);
  await settle(1000);
  out.ready = buttons;
  holdPicture = true;
  await choose("light.png", PNG);
  out.reading = buttons;
  letPictureIn();
  await settle(2000);
  out.landed = [buttons, steps()];
  refusePicture = true;
  await choose("light.png", PNG);
  out.refusing = buttons;
  letPictureIn();
  await settle(2000);
  out.refused = [buttons, steps()];
""",
        PNG=base64.b64encode(light_over_dark_png()).decode("ascii"),
    )
    assert out["ready"] == [True, False]
    assert out["reading"] == [False, False]
    buttons, steps = out["landed"]
    assert buttons == [True, False]
    assert out["refusing"] == [False, False]
    assert out["refused"] == [[True, False], steps]


def test_a_picture_that_lands_while_the_wall_is_away_keeps_what_mesh_mode_changed() -> None:
    """A picture chosen on the wall, then Mesh Mode opened before it is read
    and a Weave changed there: the picture is one step of the wall's, Undo
    puts the relief back and takes the Image away, and Mesh Mode's change
    stays through Undo and Redo."""

    out = _page(
        _WHERE
        + _PICTURE
        + r"""
  await smallWall(2, 1);
  type("#tessColumns", 3);
  await settle(1000);
  const seen = () => [steps(), where(), page.S.images.length, $("#weaveTwist").value];
  out.start = seen();
  holdPicture = true;
  await choose("light.png", PNG);
  click("#weaveModeButton");
  await settle(1000);
  type("#weaveTwist", 0.5);
  await settle(2000);
  letPictureIn();
  await settle(3000);
  out.landed = seen();
  click("#tessellationsModeButton");
  await settle(2000);
  out.back = seen();
  out.undone = [await undo(), ...seen()];
  out.redone = [await redo(), ...seen()];
""",
        PNG=base64.b64encode(light_over_dark_png()).decode("ascii"),
    )
    (done, _), where, images, twist = out["start"]
    assert (where, images, twist) == ("bump.obj", 0, "0")
    landed = [[done + 1, 0], "blank", 1, "0.5"]
    assert out["landed"] == landed
    assert out["back"] == landed
    assert out["undone"] == [True, [done, 1], "bump.obj", 0, "0.5"]
    assert out["redone"] == [True, *landed]


def test_an_opened_wall_comes_back_with_the_test_bar_it_was_made_with() -> None:
    """A wall file keeps the test bar it was made with while its shrinkage
    stands. Undo back onto an opened wall from another relief brings that back
    too, however often it is left and come back to, so saving it again keeps
    the bar it was opened with."""

    from test_tessellations_wall_file import _page as wall_file_page

    out = wall_file_page(
        r"""
  click("#tessellationsModeButton");
  await settle(1000);
  await choose("bump.obj", BUMP);
  type("#tessBarFiredLength", 105.2);
  await settle(1000);
  await until(ready, "the wall");
  const file = await keep();
  type("#tessBarFiredLength", 99);
  await settle(1000);
  const barOf = async () => {
    await until(ready, "the wall");
    const project = await codec.read(Buffer.from(await keep(), "base64"));
    return project.settings.test_bar.fired[0];
  };
  out.opened = [(await openFile(file, "barred.clayline")).opened, await barOf()];
  await choose("other.obj", BUMP);
  out.bars = [await barOf()];
  for (const step of ["undo", "redo", "undo"]) {
    wall[step]();
    await settle(2000);
    out.bars.push(await barOf());
  }
  out.steps = wall.state().steps;
""",
        BUMP=base64.b64encode(bump_obj()).decode("ascii"),
    )
    assert out["opened"] == [True, 105.2]
    # The other relief has the studio's bar; the opened one its own, each time.
    assert out["bars"] == [99, 105.2, 99, 105.2]
    assert out["steps"] == [0, 1]


def test_a_picture_is_kept_once_however_many_steps_name_it() -> None:
    """An uploaded picture is held in the wall's steps by a short name, so no
    step copies it and no click copies it to read one. Undo and Redo give
    Mesh Mode the picture itself, as do the plan and a saved wall."""

    out = _page(
        r"""
  const picture = () => page.S.images[0]?.data_base64 ?? null;
  // The picture is read and sent as Clayline's own window does.
  window.FileReader = class {
    readAsDataURL() {
      this.result = `data:image/png;base64,${PNG}`;
      queueMicrotask(() => this.onload?.());
    }
  };
  const upload = window.fetch;
  window.fetch = (url, init) => (String(url).includes("/api/images/upload")
    ? Promise.resolve(new Response(JSON.stringify({
      image: { name: "light.png", data_base64: PNG }, info: { width: 24, height: 16 },
    }), { headers: { "Content-Type": "application/json" } }))
    : upload(url, init));
  await choose("light.png", PNG);
  await settle(1000);
  const bytes = picture();
  const first = steps();
  const named = (json) => [json.includes(bytes), /wall-picture:\d+/.test(json)];
  out.read = [
    bytes === PNG,
    named(weaveMode.wallWeaves()),
    named(weaveMode.readWallStep(() => weaveMode.wallSnapshot()).pattern_json),
    named(weaveMode.wallSnapshot().pattern_json),
  ];
  const twist = () => $("#weaveTwist").value;
  out.twist = twist();
  type("#weaveTwist", 0.25);
  await settle(2000);
  click("#weaveRemoveImage");
  await settle(2000);
  out.removed = [steps(), picture()];
  await undo();
  out.back = [steps(), picture() === bytes, twist()];
  // A change after the Undo drops the step ahead; the picture stays kept
  // for the steps that still name it.
  type("#weaveTwist", 0.5);
  await settle(2000);
  click("#weaveRemoveImage");
  await settle(2000);
  await undo();
  await undo();
  await undo();
  out.again = [steps(), picture() === bytes, twist()];
  const plan = JSON.stringify(bodies(PLAN).at(-1));
  out.plan = plan.includes(bytes) && !plan.includes("wall-picture:");
  out.first = first;
""",
        PNG=base64.b64encode(light_over_dark_png()).decode("ascii"),
    )
    first = out["first"][0]
    assert out["read"] == [True, [False, True], [False, True], [True, False]]
    assert out["removed"] == [[first + 2, 0], None]
    assert out["back"] == [[first + 1, 1], True, "0.25"]
    assert out["again"] == [[first, 3], True, out["twist"]]
    assert out["plan"] is True


def test_undo_and_redo_send_the_very_save_they_step_back_and_forward_to() -> None:
    """What Save all tiles sends is all a print file is made from. Five
    changes of every kind, then Undo through all of them: the save sent is
    the one sent before them, to the byte. Redo through all of them: the one
    sent after them."""

    out = _page(
        r"""
  await smallWall(2, 1);
  click("#tessPattern");
  await settle(1000);
  type("#tessFolder", "/walls");
  const done = {
    state: "finished", done: 2, total: 2, folder: FOLDER, sheet: SHEET, picture: null,
    message: null, print_files: null,
  };
  const saveAll = async () => {
    save = { start: [{ export_id: "export_1", folder: FOLDER, total: 2 }], statuses: [[done]] };
    click("#tessSaveAllButton");
    await settle(600);
    save = null;
    await settle(1000);
  };
  await saveAll();
  const first = steps();
  type("#tessWallWidth", 170);
  await settle(1000);
  type("#weaveAmplitude", 3);
  await settle(2000);
  click('input[name="tessOutline"][value="oval"]');
  await settle(1000);
  type("#weaveLayerHeight", 1.2);
  await settle(2000);
  point("click", 20, 140);
  click("#tessLeaveTileButton");
  await settle(1000);
  out.changed = [first, steps()];
  await saveAll();
  for (let one = 0; one < 5; one += 1) await undo();
  out.undone = steps();
  await saveAll();
  for (let one = 0; one < 5; one += 1) await redo();
  out.redone = steps();
  await saveAll();
  out.posted = posted.map((body) => JSON.stringify(body));
"""
    )
    (first, _), changed = out["changed"]
    assert changed == [first + 5, 0]
    assert out["undone"] == [first, 5]
    assert out["redone"] == [first + 5, 0]
    before, after, undone, redone = out["posted"]
    assert after != before
    assert undone == before
    assert redone == after


def test_undo_puts_back_every_setting_a_wall_file_keeps() -> None:
    """A setting a wall file gains must be put back by Undo too: each one but
    its test bar and Mesh Mode's, which a step holds as its own bar, weaves and
    printer, has its line where a step is put back."""

    source = (STATIC / "tessellations.js").read_text(encoding="utf-8")
    # Mesh Mode's part of a wall file is its whole snapshot, of which a step
    # holds the Weaves and Images and the printer. A wall setting kept inside
    # it would not be put back, so a change here has to be looked at.
    assert source.count("      weave: mesh.wallSnapshot(),\n") == 1
    keys_found = re.search(r"const WALL_SETTINGS_KEYS = \[(.*?)\];", source, re.S)
    assert keys_found
    keys = set(re.findall(r'"([a-z_]+)"', keys_found.group(1)))
    # A step is put back by putStep, which reads its relief again or puts its
    # blank wall back, and layStep, which lays its settings over the wall.
    bodies = [
        re.search(rf"\n  function {name}\(step, parts[^)]*\) \{{\n(.*?)\n  \}}\n", source, re.S)
        for name in ("putStep", "layStep")
    ]
    assert all(bodies)
    named = r'has\("([a-z_]+)"\)|step\.([a-z_]+)'
    found = [pair for body in bodies for pair in re.findall(named, body.group(1))]
    put_back = {name for pair in found for name in pair if name}
    assert keys - {"schema", "test_bar", "weave"} <= put_back
    assert {"bar", "weaves", "printer"} <= put_back
