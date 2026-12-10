"""The one-line tile on every tile shape (requested 2026-12-07).

Step 6 of docs/plan-shaped-tiles.md: leaning bricks, triangles, hexagons,
diamonds and fish scales take the one-line tile.  Each level of a piece is
one open line along that level's own chord through the outline, and each
wire-off bracket stands at that level's end, so it leans with the piece's
side and steps from layer to layer exactly as the chord's end does.  Every
relief here is made in the test, and every wall is a handful of tiles.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import shapely
from test_tess_view3d_shapes import (
    _DRAW,
    DEPTH,
    _area,
    _diamonds,
    _fish_scales,
    _hexagons,
    _node,
    _trapezoids,
)
from test_tessellations_page import _run
from test_tessellations_patterns import weave as asked_weave
from test_tessellations_pins import leaning_relief
from test_wall_clay import asked_with, print_of, saved, wall_payload
from test_wall_pattern import sliced_tile
from test_wall_pattern import weave as wall_weave
from weave_page_rig import STATIC

from clayline import relief_tiles as rt
from clayline import shaped_tiles as st
from clayline.webui import tessellations_work as tw

# Each shape on its own edge, on the pins' 300 x 180 mm wall, three across.
SHAPES: dict[str, dict[str, Any]] = {
    "leaning bricks": {"shape": "brick", "brick_kind": "leaning", "stand_on": "bottom"},
    "triangles": {"shape": "triangle"},
    "hexagons": {"shape": "hexagon", "stand_on": "left"},
    "diamonds": {"shape": "diamond", "stand_on": "bottom"},
    "fish scales": {"shape": "fish_scale", "stand_on": "left"},
}


def line_wall(shape: str, **job: Any) -> rt.WallPlan:
    asked: dict[str, Any] = {
        "wall_width_mm": 300.0,
        "columns": 3,
        "rows": 3,
        "design": "line",
        **SHAPES[shape],
    }
    asked.update(job)
    return rt.plan_wall(leaning_relief(), rt.TileJob(**asked))


def levels_of(tile: rt.TileMesh) -> tuple[np.ndarray, np.ndarray]:
    """A one-line piece's levels and its points, indexed [level, point, axis]."""

    levels = np.unique(tile.vertices[:, 2])
    return levels, tile.vertices.reshape(len(levels), -1, 3)


# ------------------------------------------------------------------ the mesh


@pytest.mark.parametrize("brackets", [True, False], ids=["brackets", "no-brackets"])
@pytest.mark.parametrize("shape", list(SHAPES))
def test_every_level_is_one_line_along_its_own_chord_with_brackets_that_lean_with_the_side(
    shape: str, brackets: bool
) -> None:
    plan = line_wall(shape, brackets=brackets)
    assert plan.ok and plan.one_line, plan.problems
    job = plan.job
    half = job.coil_mm / 2.0
    reach = st.lean_reach(job)
    leaned = 0.0
    for tile in plan.tiles:
        built = rt.build_tile(plan, tile.row, tile.column)
        levels, points = levels_of(built)
        # An open sheet: one line a level, nothing across its top or bottom.
        rings = points.shape[1]
        assert built.faces.shape[0] == 2 * (len(levels) - 1) * (rings - 1)
        face = points[:, 1:-1] if brackets else points
        low, high = st.chords(st._outline_in_print(tile), levels)
        # Both ends of every level's line on the outline, half a coil in: the
        # coil's own round end reaches the outline.
        assert np.abs(face[:, 0, 0] - (high - half)).max() < 0.05, tile.name
        assert np.abs(face[:, -1, 0] - (low + half)).max() < 0.05, tile.name
        # The line runs from the far end to the near one on every level.
        assert np.all(np.diff(face[:, :, 0], axis=1) < 0.0)
        # The first and last layers stand on, and end with, at least four coils.
        assert min(high[0] - low[0], high[-1] - low[-1]) >= 4.0 * job.coil_mm - 1e-9
        if brackets:
            # Each bracket stands at its level's own end and runs straight back
            # to one plane behind the face.
            assert np.array_equal(points[:, 0, 0], face[:, 0, 0])
            assert np.array_equal(points[:, -1, 0], face[:, -1, 0])
            back = points[:, [0, -1], 1]
            assert np.all(back == back[0, 0])
            assert back[0, 0] == pytest.approx(
                face[:, :, 1].min() - max(0.0, job.swing_in_mm) - plan.bracket_printed
            )
        # From layer to layer each end, and its bracket, steps with the side:
        # within the lean the shapes hold their sides to.
        for end in (0, -1):
            step = np.abs(np.diff(points[:, end, 0])) / np.diff(levels) * job.layer_mm
            assert step.max() <= reach + 1e-9, tile.name
            leaned = max(leaned, float(step.max()))
    # Every one of these shapes has a slanted side somewhere.
    assert leaned > 0.3


def test_a_level_brick_one_line_tile_is_built_as_it_was() -> None:
    plan = rt.plan_wall(
        leaning_relief(),
        rt.TileJob(
            wall_width_mm=300.0, columns=2, rows=2, design="line", shape="brick", stand_on="right"
        ),
    )
    assert plan.ok, plan.problems
    for tile in plan.tiles:
        built = rt.build_tile(plan, tile.row, tile.column)
        levels, points = levels_of(built)
        face = points[:, 1:-1]
        # The same chord on every level, and so exactly what the rectangle's
        # sheet makes from one row of places.
        vertices, faces = rt._line_sheet(
            plan, face[0, ::-1, 0], face[:, ::-1, 1], float(levels[1] - levels[0])
        )
        assert np.array_equal(vertices.reshape(-1, 3), built.vertices)
        assert np.array_equal(faces, built.faces)


def test_line_numbers_are_read_on_each_levels_own_chord() -> None:
    from clayline.shaped_line_tiles import chord_line_breaks, held_ends

    along = np.linspace(0.0, 10.0, 11)
    line = np.zeros((3, 1, 11))
    line[1, 0, :] = np.arange(11.0)
    low = np.array([0.0, 2.0, 0.0])
    high = np.array([10.0, 8.0, 10.0])
    held = held_ends(line, along, low, high)
    # Past its chord a level holds its ends' values; inside it, its own.
    assert held[1, 0].tolist() == [2, 2, 2, 3, 4, 5, 6, 7, 8, 8, 8]
    assert np.array_equal(held[[0, 2]], line[[0, 2]])
    # The second layer starts at its chord's first end, 2 mm on from the
    # first's; the third ends at 0, 8 mm back from the second's end.
    assert chord_line_breaks(held, along, low, high, 5.0) == 1
    assert chord_line_breaks(held, along, low, high, 10.0) == 0


@pytest.mark.parametrize("shape", list(SHAPES))
def test_a_patterned_one_line_wall_says_its_lean_and_breaks(shape: str) -> None:
    plan = line_wall(shape, brackets=False)
    numbers = rt.wall_numbers(plan, wall_weave(2.0, wavelength=30.0))
    # Read on each level's own chord, a gentle Weave neither steps the line
    # past the lean nor breaks it, on any shape.
    assert 0.0 <= numbers["lean_overstep"] <= rt._LEAN_SLACK_MM
    assert numbers["line_breaks"] == 0
    look = rt.wall_look(plan, max_cells=20_000, pattern=wall_weave(2.0, wavelength=30.0))
    assert look["surface"].max() > 0.0 and look["lines"].ndim == 2


# ----------------------------------------------------------- what stops them


@pytest.mark.parametrize(
    ("shape", "job", "said"),
    [
        ("leaning bricks", {"columns": 20}, "too short to print"),
        # Six rows of scales: the bottom piece would really tip.
        ("fish scales", {"rows": 6}, "would tip over while it prints"),
    ],
)
def test_a_one_line_piece_too_short_along_its_layers_is_named(
    shape: str, job: dict[str, Any], said: str
) -> None:
    plan = line_wall(shape, **job)
    assert not plan.ok
    assert any(said in problem for problem in plan.problems), plan.problems
    assert not any("one-line" in problem for problem in plan.problems)
    # The flat tile is stopped for the very same reason.
    flat = line_wall(shape, design="flat", **job)
    assert any(said in problem for problem in flat.problems)


@pytest.mark.parametrize(
    ("shape", "job"),
    [
        ("triangles", {"point_flat_mm": 12.0}),
        ("hexagons", {"rows": 6}),
        ("diamonds", {"point_flat_mm": 12.0}),
    ],
)
def test_narrow_points_and_short_ends_are_the_potters_to_choose(
    shape: str, job: dict[str, Any]
) -> None:
    # Clay rounds a narrow flat or a short end; it is no mistake of the
    # potter's (requested 2026-12-07), for the one-line tile and the flat.
    assert line_wall(shape, **job).ok
    assert line_wall(shape, design="flat", **job).ok


# ------------------------------------------------------- sliced by Mesh Mode


def _rise_place(tile: rt.Tile, across: np.ndarray, up: np.ndarray) -> np.ndarray:
    """How far up its print each place on the wall lies, for a piece on its edge."""

    left, bottom, width, height = tile.box
    if tile.edge == "left":
        return across - left
    if tile.edge == "right":
        return left + width - across
    if tile.edge == "bottom":
        return up - bottom
    return bottom + height - up


@pytest.mark.parametrize("brackets", [True, False], ids=["brackets", "no-brackets"])
@pytest.mark.parametrize("shape", list(SHAPES))
def test_mesh_mode_slices_a_whole_and_a_part_piece_into_one_line_a_layer(
    shape: str, brackets: bool
) -> None:
    plan = line_wall(shape, brackets=brackets)
    half = plan.job.coil_mm / 2.0
    whole = next(tile for tile in plan.tiles if not tile.part)
    part = next(tile for tile in plan.tiles if tile.part)
    for tile in (whole, part):
        outline = shapely.Polygon(tile.outline).exterior
        rise = st.print_size(tile.edge, tile.box)[1]
        upright = tile.edge in ("bottom", "top")
        sliced = sliced_tile(plan, tile.row, tile.column)
        assert len(sliced.layers) >= round(rise / plan.job.layer_mm) - 1
        checked = 0
        for layer in sliced.layers:
            (ring,) = layer.rings
            assert not ring.closed and ring.wall is not None and ring.wall.one_line
            face = ring.wall
            weight = np.asarray(face.weight)
            # The brackets carry no pattern; the line along the face carries it all.
            if brackets:
                assert weight[0] == 0.0 and weight[-1] == 0.0
            assert weight.max() == 1.0
            across = (
                np.full(len(ring.points), face.across_mm)
                if face.across_each_mm is None
                else np.asarray(face.across_each_mm)
            )
            up = np.asarray(face.along_mm)
            # The face is read at the coil's middle (found 2026-12-10); the
            # slicer cuts the layer half a layer further up the print.
            climb = {"left": (1, 0), "right": (-1, 0), "bottom": (0, 1), "top": (0, -1)}
            step_u, step_v = climb[tile.edge]
            across = across + step_u * plan.job.layer_mm / 2.0
            up = up + step_v * plan.job.layer_mm / 2.0
            height = _rise_place(tile, across, up)
            if height.min() < -1e-6 or height.max() > rise + 1e-6:
                # The slicer lays the last layer up to one layer past the top.
                continue
            # Both ends of the line on the outline, half a coil in along the
            # layer; a bracket stands on the same place.
            along = across if upright else up
            for end in (int(np.argmin(along)), int(np.argmax(along))):
                u, v = across[end], up[end]
                shifts = ((half, 0.0), (-half, 0.0)) if upright else ((0.0, half), (0.0, -half))
                near = min(outline.distance(shapely.Point(u + du, v + dv)) for du, dv in shifts)
                assert near < 0.05, (shape, tile.name, u, v, near)
                checked += 1
        assert checked > 20


# --------------------------------------------------------- saved for real

SMALL: dict[str, dict[str, Any]] = {
    shape: {"wall_width_mm": 160, "columns": 2, "rows": 2, "design": "line", **asked}
    for shape, asked in SHAPES.items()
}


def body_moves(text: str) -> list[dict[str, Any]]:
    """Every move of a print file's body, with its layer."""

    moves = []
    inside = False
    for line in text.splitlines():
        if line.startswith("; CLAYLINE_BODY_BEGIN"):
            inside = True
            continue
        if line.startswith("; CLAYLINE_BODY_END"):
            break
        if not inside or not line.startswith(("G0 ", "G1 ")):
            continue
        command, _, said = line.partition(";")
        words = {word[0]: float(word[1:]) for word in command.split()[1:]}
        found = re.search(r"layer=(\d+)", said)
        moves.append({"code": command.split()[0], **words, "layer": int(found.group(1))})
    return moves


@pytest.fixture(scope="module")
def real_lines(tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict[str, Any]]:
    from clayline.webui.app import wall_tile_print_file

    asked = asked_with(asked_weave(2.0))
    studio = tw.Tessellations(print_file=wall_tile_print_file)
    found = {}
    for shape, job in SMALL.items():
        payload = wall_payload(job, asked_weave(2.0), height=80.0)
        planned = studio.plan({**payload, "print": print_of(asked)})
        status = saved(studio, payload, asked, tmp_path_factory.mktemp("lines"))
        found[shape] = {"planned": planned, "status": status}
    return found


@pytest.mark.parametrize("shape", list(SHAPES))
def test_a_one_line_wall_of_every_shape_saves_one_unbroken_line_per_piece(
    real_lines: dict[str, dict[str, Any]], shape: str
) -> None:
    planned, status = real_lines[shape]["planned"], real_lines[shape]["status"]
    assert planned["ok"] is True, planned["problems"]
    assert planned["folder_name"].endswith("-line")
    count = sum(len(row) for row in planned["names"])
    assert status["state"] == "finished", status
    printed = status["print_files"]
    assert printed["made"] == count and printed["without"] == [], printed
    assert printed["warned"] == [], printed
    # A gentle Weave and brackets: the plan has nothing to say about the line.
    assert not {"lean", "breaks"} & set(planned["warning_kinds"])
    folder = Path(status["folder"])
    for name in (name for row in planned["names"] for name in row):
        (gcode,) = folder.glob(f"*-{name}.gcode")
        text = gcode.read_text(encoding="utf-8")
        assert "; parameter.bottom_layers=0\n" in text and "; parameter.z_blend=false\n" in text
        # One stroke: the only move without clay is the one to its start, and
        # every layer carries on from the one below.
        assert text.count("; CLAYLINE_STROKE_BEGIN") == 1, name
        moves = body_moves(text)
        assert [move["code"] for move in moves].count("G0") == 1 and moves[0]["code"] == "G0"
        layers = sorted({move["layer"] for move in moves[1:]})
        assert layers == list(range(len(layers))) and len(layers) > 10
    # The clay counts every line tile, near what the print files say.
    clay, exact = planned["clay"], printed["clay"]
    assert clay is not None and clay["tiles"] == exact["tiles"] == count
    for key in ("volume_mm3", "print_seconds"):
        assert clay[key] == pytest.approx(exact[key], rel=0.05), key
    # The sheet tells how a one-line tile prints and comes off its brackets.
    sheet = (folder / status["sheet"]).read_text(encoding="utf-8")
    assert "wire both brackets off" in sheet


@pytest.mark.parametrize("brackets", [False, True], ids=["no-brackets", "brackets"])
def test_a_line_broken_between_layers_is_warned_before_and_at_the_save(
    tmp_path: Path, brackets: bool
) -> None:
    """A deep, twisted Weave moves the end of a hexagon's line farther than a
    coil from one layer to the next, as on a rectangle: the plan says so, and
    so does every piece's print file.  Brackets hold the ends still."""

    from clayline.webui.app import wall_tile_print_file

    pattern = asked_weave(6.0, twist=0.45)
    asked = asked_with(pattern)
    studio = tw.Tessellations(print_file=wall_tile_print_file)
    job = {**SMALL["hexagons"], "brackets": brackets}
    payload = wall_payload(job, pattern, height=80.0)
    planned = studio.plan({**payload, "print": print_of(asked)})
    assert planned["ok"] is True, planned["problems"]
    if brackets:
        assert "breaks" not in planned["warning_kinds"]
        return
    said = dict(zip(planned["warning_kinds"], planned["warnings"], strict=True))
    assert said["breaks"].startswith("In places the line's end moves too far")
    status = saved(studio, payload, asked, tmp_path)
    assert status["state"] == "finished", status
    names = [name for row in planned["names"] for name in row]
    assert status["print_files"]["made"] == len(names)
    assert status["print_files"]["warned"], status["print_files"]


# --------------------------------------------------------------- the 3D tab


def test_the_3d_tab_draws_a_one_line_piece_of_any_outline_as_its_shape(
    tmp_path: Path,
) -> None:
    answers = {}
    for name, make in {
        "hexagons": _hexagons,
        "trapezoids": _trapezoids,
        "diamonds": _diamonds,
        "fish_scales": _fish_scales,
    }.items():
        answer = make()
        # A one-line wall is sent with no back.
        answers[name] = {**answer, "design": "line", "back": None}
    (tmp_path / "answers.json").write_text(json.dumps(answers))
    seen = _node(_DRAW, str(STATIC / "tess-view3d.js"), str(tmp_path / "answers.json"))
    for name, answer in answers.items():
        coil = answer["coil_mm"]
        for tile, solid in zip(answer["tiles"], seen[name]["tiles"], strict=True):
            label = (name, tile["name"])
            # Each piece drawn closed, none of it flat, facing out of the clay.
            assert solid["open"] == 0 and solid["flat"] == 0 and solid["volume"] > 0.0, label
            # As its outline, one coil thick behind its face, as a rectangle's
            # one-line tile is (requested 2026-12-07): its back is its face one
            # coil nearer the wall, never down into a gap.
            assert solid["volume"] == pytest.approx(_area(tile["outline_mm"]) * coil, rel=1e-3)
            assert solid["lowest"] == pytest.approx(DEPTH - coil, abs=1e-4), label
        whole = seen[name]["clay"]
        assert whole["open"] == 0 and whole["flat"] == 0


# ---------------------------------------------------------------- the page


def test_the_page_offers_the_one_line_tile_on_every_shape_and_keeps_the_hangers_greyed() -> None:
    out = _run(
        r"""
  await smallWall(2, 2);
  click('input[name="tessDesign"][value="line"]');
  await settle(1000);
  out.shapes = {};
  const title = (design) => $(`input[name="tessDesign"][value="${design}"]`)
    .closest("label").getAttribute("title");
  for (const [shape, kind] of [["brick", "leaning"], ["triangle", null], ["hexagon", null],
                               ["diamond", null], ["fish_scale", null]]) {
    click(`input[name="tessShape"][value="${shape}"]`);
    if (kind) click(`input[name="tessBrickKind"][value="${kind}"]`);
    await settle(1000);
    out.shapes[kind ? `${shape}-${kind}` : shape] = {
      asked: jobs().at(-1).design,
      brackets: jobs().at(-1).brackets,
      designs: $$('input[name="tessDesign"]').map((radio) => [radio.value, radio.disabled]),
      lineTitle: title("line"),
      cleatTitle: title("cleat"),
      bracketsShown: shown("#tessBracketsGroup"),
      lengthShown: shown("#tessBracketLengthField"),
      ok: wall.state().plan.ok,
    };
  }
"""
    )
    shapes = out["shapes"]
    assert list(shapes) == ["brick-leaning", "triangle", "hexagon", "diamond", "fish_scale"]
    for name, seen in shapes.items():
        # The one-line tile chosen before stays chosen, with its brackets.
        assert seen["asked"] == "line" and seen["brackets"] is True, name
        designs = dict(seen["designs"])
        assert designs["line"] is False and designs["flat"] is False, name
        if name in ("brick-leaning", "triangle", "diamond"):
            # Their layers leave no clay for a hanger's groove.
            assert designs["cleat"] is True and designs["ledge"] is True, name
        else:
            # A reason the cleat was greyed for the shape before never stays
            # on it once it can be chosen.
            assert designs["cleat"] is False and seen["cleatTitle"] is None, name
        assert seen["bracketsShown"] is True and seen["lengthShown"] is True, name
        assert seen["lineTitle"].startswith("An experiment"), name
        assert "one-line" not in (seen["cleatTitle"] or ""), name
        assert seen["ok"] is True, name
