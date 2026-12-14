"""The preview's wall controls work on the printer's existing document."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_tessellations_page import _run
from test_tessellations_places_ui import _WALL


@pytest.fixture(autouse=True)
def scratch_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))


# The page rig runs the original controls. Play the preview confirmation
# through the same interface a click on Use layout takes in the desktop app.
_STUDIO = r"""
  const editor = wall.surface;
  window.claylineWallStudio = {
    notify() {},
    layoutName: (shape) => shape === "hexagon" ? "Hexagons" : "Rectangles",
    requestLayout: (value, key) => editor.layout(value, key),
  };
  const layout = async (value, key = "shape") => {
    const name = {shape:"Shape", brick_kind:"BrickKind", diamond_kind:"DiamondKind"}[key];
    click('input[name="tess'+name+'"][value="'+value+'"]');
    await settle(1600);
  };
  const geometry = () => {
    const s = editor.studio();
    return [s.shape, s.rows, s.design, s.stand, s.sizing, s.held.sort()];
  };
"""


def test_preview_counts_the_staggered_pieces_instead_of_multiplying_rows_and_columns() -> None:
    out = _run(
        _STUDIO
        + r"""
  click("#tessEmptyBlankButton");
  await settle(1200);
  type("#tessWallWidth", 356);
  type("#tessWallHeight", 238);
  type("#tessColumns", 4);
  type("#tessRows", 3);
  click('input[name="tessDesign"][value="flat"]');
  await layout("hexagon");
  await settle(1800);
  const s = editor.studio();
  out.wall = [s.columns, s.rows, s.tiles, words("#tessPreviewTitle"), editor.read().name];
"""
    )
    assert out["wall"] == [4, 3, 13, "Hexagons · 13 tiles", "Hexagons"]


def test_proposal_does_not_mutate_and_undo_redo_recover_the_backing() -> None:
    out = _run(
        _STUDIO
        + r"""
  await smallWall(2, 2, 300);
  click('input[name="tessDesign"][value="cleat"]');
  await settle(1500);
  out.start = geometry();
  const n = wall.state().steps[0];
  const before = JSON.stringify(wall.state().job);
  out.changes = editor.describeLayout("triangle").map(x => x.title);
  out.untouched = before === JSON.stringify(wall.state().job) && wall.state().steps[0] === n;
  await layout("triangle");
  out.triangles = geometry();
  out.one = wall.state().steps[0] === n + 1;
  wall.undo();
  await settle(1600);
  out.undone = geometry();
  wall.redo();
  await settle(1600);
  out.redone = geometry();
  await layout("rectangle");
  out.restored = geometry();
  await layout("triangle");
  type("#tessRows", 3);
  click('input[name="tessDesign"][value="line"]');
  await settle(1500);
  await layout("rectangle");
  out.manual = geometry();
"""
    )
    assert out["untouched"] and out["one"]
    assert {"Backing", "Print edge"} <= set(out["changes"])
    assert out["start"] == ["rectangle", 2, "cleat", "left", "same", []]
    assert out["triangles"][2:4] == ["flat", "bottom"]
    assert out["undone"] == out["restored"] == out["start"]
    assert out["redone"] == out["triangles"]
    assert out["manual"][1:3] == [3, "line"]


def test_size_points_sleep_only_on_incompatible_layouts() -> None:
    out = _run(
        _WALL
        + _STUDIO
        + r"""
  await smallWall(3, 2, 260);
  click('input[name="tessTileSizes"][value="steps"]');
  await settle(1000);
  await tap([86, 63]);
  await settle(1200);
  out.before = wall.state().job.grow_fields;
  out.impact = editor.describeLayout("fish_scale").find(c => c.title === "Tile sizes");
  await layout("fish_scale");
  out.paused = geometry();
  out.planned = jobs().at(-1);
  await layout("diamond");
  await layout("wide", "diamond_kind");
  await layout("brick");
  out.after = wall.state().job.grow_fields;
  out.bricks = geometry();
  await layout("fish_scale");
  click("#tessResetButton");
  await settle(1500);
  out.reset = editor.studio().held;
"""
    )
    assert len(out["before"]) == out["impact"]["places"] == 1
    assert out["paused"][4] == "same" and "sizing" in out["paused"][5]
    assert not out["planned"].get("grow_fields")
    assert not any("held" in key.lower() for key in out["planned"])
    assert out["bricks"][4] == "steps"
    assert out["after"] == out["before"]
    assert out["reset"] == []


def test_conflicting_supports_pause_print_files_and_leave_models_available() -> None:
    out = _run(
        _STUDIO
        + r"""
  await smallWall(2, 1, 180);
  toggle("#tessSupports", true);
  await settle(1000);
  click('[data-wave-preset="sine"]');
  type("#weaveAmplitude", 2);
  toggle("#tessPattern", true);
  await settle(1600);
  const state = () => [
    editor.studio().conflict, usable("#tessSaveAllButton"), usable("#tessSupports"),
  ];
  out.conflict = state();
  toggle("#tessPrintFiles", false);
  await settle(1600);
  out.models = state();
  toggle("#tessPrintFiles", true);
  await settle(1600);
  out.back = state();
  toggle("#tessSupports", false);
  await settle(1600);
  out.weave = state();
  out.pattern = editor.studio().patternOn;
"""
    )
    assert out["conflict"] == out["back"] == [True, False, True]
    assert out["models"][:2] == [False, True]
    assert out["weave"][:2] == [False, True]
    assert out["pattern"]
