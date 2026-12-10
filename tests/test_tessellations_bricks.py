"""Bricks, and the inch every tile keeps clear of the bed (requested 2026-12-07).

Steps 1 and 2 of docs/plan-shaped-tiles.md: level bricks in running bond with
part bricks at the wall's sides, leaning bricks whose end joints slant, and
every tile at least an inch shorter than the printer's bed both ways.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest
import shapely
from fastapi.testclient import TestClient
from test_tessellations_api import EXPORT, MESH_MODE_ASKS, PLAN, SURFACE, follow, loaded, woven
from test_tessellations_page import _run
from test_tessellations_pins import leaning_relief
from test_wall_pattern import sliced_tile

from clayline import relief_tiles as rt
from clayline import shaped_tiles as st
from clayline.webui.app import create_app


def bricks(edge: str = "left", design: str = "flat", **job: object) -> rt.WallPlan:
    """The pins' 300 x 180 mm wall in 2 x 2, cut into level bricks."""

    asked = {"wall_width_mm": 300.0, "columns": 2, "rows": 2, "design": design}
    asked.update(job)
    return rt.plan_wall(
        leaning_relief(),
        rt.TileJob(stand_on=edge, shape="brick", **asked),  # type: ignore[arg-type]
    )


def leaning(edge: str = "bottom", lean: float | None = None, **job: object) -> rt.WallPlan:
    asked = {"wall_width_mm": 300.0, "columns": 3, "rows": 3, "design": "flat"}
    asked.update(job)
    return rt.plan_wall(
        leaning_relief(),
        rt.TileJob(  # type: ignore[arg-type]
            stand_on=edge, shape="brick", brick_kind="leaning", brick_angle_deg=lean, **asked
        ),
    )


# ------------------------------------------------------------- level bricks


def test_level_bricks_move_every_other_row_half_a_tile_with_part_bricks_at_the_sides() -> None:
    plan = bricks()
    assert plan.ok, plan.problems
    rows = [[tile for tile in plan.tiles if tile.row == row] for row in range(2)]
    assert [len(row) for row in rows] == [2, 3]
    assert [tile.name for tile in plan.tiles] == ["r01c01", "r01c02", "r02c01", "r02c02", "r02c03"]
    assert [tile.part for tile in rows[1]] == [True, False, True]
    # Each part brick is half a brick less half a gap; together with the gap
    # they leave, they make one whole brick.
    first, middle, last = (tile.box for tile in rows[1])
    assert first[2] == pytest.approx(plan.pitch_u / 2.0 - plan.joint)
    assert last[2] == pytest.approx(first[2])
    assert middle[2] == pytest.approx(plan.tile_w)
    # The moved row's joint sits at the middle of the brick below it.
    below = rows[0][0].box
    assert first[0] + first[2] + plan.joint / 2.0 == pytest.approx(below[0] + below[2] / 2.0)
    # Straight wall edges: the part bricks reach the wall's sides.
    assert first[0] == 0.0 and last[0] + last[2] == pytest.approx(plan.wall_w)
    facts = rt.wall_facts(plan)
    assert facts["tiles"] == 5 and facts["parts"] == 2 and facts["shape"] == "brick"


def test_a_long_row_of_bricks_pads_every_name_from_the_longest_row() -> None:
    # Nine across: the moved rows hold ten, so every name takes two digits.
    plan = bricks(columns=9, rows=3, wall_width_mm=1000.0)
    assert plan.ok, plan.problems
    assert [tile.name for tile in plan.tiles if tile.row == 1][-1] == "r02c10"
    assert plan.tile_name(1, 9) == "r02c10"
    with pytest.raises(ValueError, match="not on this wall"):
        plan.tile_at(0, 9)


@pytest.mark.parametrize("edge", rt.EDGES)
def test_a_whole_brick_is_the_rectangle_tile_at_its_place_on_every_edge(edge: str) -> None:
    # The per-piece turn and sampler, checked against the rectangle path on a
    # relief with no symmetry: a mirrored or misplaced turn shows at once.
    rectangle = rt.plan_wall(
        leaning_relief(),
        rt.TileJob(wall_width_mm=300.0, columns=2, rows=2, design="flat", stand_on=edge),
    )
    brick = bricks(edge)
    for column in (0, 1):
        theirs = rt.build_tile(rectangle, 0, column)
        ours = rt.build_tile(brick, 0, column)
        assert ours.vertices.shape == theirs.vertices.shape
        assert np.abs(ours.vertices - theirs.vertices).max() < 0.01
        assert ours.note == theirs.note and ours.edge == edge


def test_a_part_brick_says_its_own_corner_and_its_mesh_is_its_box() -> None:
    plan = bricks("bottom")
    part = plan.tile_at(1, 2)
    tile = rt.build_tile(plan, 1, 2)
    left, bottom, width, height = part.box
    words = tile.note.split()
    assert words[0] == "clayline-wall-tile/2" and words[1] == "b"
    assert float(words[3]) == pytest.approx(left, abs=1e-3)
    assert float(words[4]) == pytest.approx(bottom, abs=1e-3)
    span = tile.vertices.max(axis=0) - tile.vertices.min(axis=0)
    # Mesh Mode reads the tile's size off its mesh: the coil's middle runs half
    # a coil inside both ends of every layer.
    assert span[0] + plan.job.coil_mm == pytest.approx(width, abs=1e-6)
    assert span[2] == pytest.approx(height, abs=1e-6)


def test_level_bricks_keep_the_cleat_and_the_one_line_tile() -> None:
    cleat = bricks("left", "cleat")
    assert cleat.ok and cleat.job.design == "cleat" and not cleat.warnings
    part = rt.build_tile(cleat, 1, 0)
    flat = rt.build_tile(bricks("left"), 1, 0)
    # The cleat's groove is in the back of the part brick too.
    assert len(part.vertices) > len(flat.vertices)
    assert rt.wall_facts(cleat)["rail"]["top_edges_fired"][1] > 0.0
    line = bricks("right", "line")
    assert line.ok
    sheet = rt.build_tile(line, 1, 0)
    assert "uline" in sheet.note


def test_level_bricks_are_refused_when_the_part_bricks_are_too_narrow() -> None:
    plan = bricks("bottom", columns=7, wall_width_mm=300.0)
    assert not plan.ok
    assert plan.problems[0].startswith("The part bricks at the wall's sides are 18.5 mm wide")
    assert plan.problems[0].endswith("Use fewer tiles across.")


def test_a_weave_runs_on_across_a_joint_of_a_moved_row() -> None:
    # Two neighbours of a moved row, standing on their left edges: each ring
    # knows where it sits on the wall, and the layers counted from the wall's
    # left edge run on from one tile into the next, so a Weave's twist is one
    # field over both.
    plan = bricks("left")
    seen = []
    for column in (0, 1):
        sliced = sliced_tile(plan, 1, column)
        tile = plan.tile_at(1, column)
        left, bottom, width, height = tile.box
        for index, layer in enumerate(sliced.layers):
            for ring in layer.rings:
                face = ring.wall
                assert face is not None
                on = face.weight >= 1.0
                assert face.along_mm[on].min() >= bottom - 1e-6
                assert face.along_mm[on].max() <= bottom + height + 1e-6
                # The slicer lays the last layer up to one layer past the top.
                assert left <= face.across_mm <= left + width + plan.job.layer_mm
                seen.append(face.across_mm / plan.job.layer_mm - face.layer_offset - index)
    assert max(seen) - min(seen) < 1e-6


# ----------------------------------------------------------- leaning bricks


def test_leaning_bricks_are_parallelograms_with_pieces_cut_upright_at_the_sides() -> None:
    plan = leaning()
    assert plan.ok, plan.problems
    lean = math.tan(math.radians(30.0))
    shift = plan.tile_h * lean
    gap = plan.joint / math.cos(math.radians(30.0))
    pitch = (plan.wall_w + gap) / 3
    whole = [tile for tile in plan.tiles if not tile.part]
    for tile in whole:
        (x0, y0), (x1, _), (x2, y2), (x3, _) = tile.outline
        assert x1 - x0 == pytest.approx(pitch - gap)
        assert x2 - x3 == pytest.approx(pitch - gap)
        # Leaning right: the top edge sits the lean's shift along from the bottom.
        assert x3 - x0 == pytest.approx(shift)
        assert y2 - y0 == pytest.approx(plan.tile_h) and tile.edge == "bottom"
    for tile in plan.tiles:
        if not tile.part:
            continue
        (x0, _), (x1, _), (x2, _), (x3, _) = tile.outline
        low, high = x1 - x0, x2 - x3
        # Each piece stands on its longer level side, never shorter than four coils.
        assert tile.edge == ("bottom" if low > high else "top")
        assert min(low, high) >= 4.0 * plan.job.coil_mm - 1e-9
    # Neighbours meet across a gap measured straight across the joint.
    row = [tile for tile in plan.tiles if tile.row == 0]
    between = row[1].outline[0][0] - row[0].outline[1][0]
    assert between * math.cos(math.radians(30.0)) == pytest.approx(plan.joint)
    assert rt.wall_facts(plan)["lean_degrees_asked"] == 30.0


def test_a_leaning_brick_steps_its_ends_by_the_lean_on_every_layer() -> None:
    plan = leaning()
    tile = rt.build_tile(plan, 0, 1)
    points = tile.vertices.reshape(-1, len(tile.vertices) // len(np.unique(tile.vertices[:, 2])), 3)
    low = points[:, :, 0].min(axis=1)
    high = points[:, :, 0].max(axis=1)
    z = points[:, 0, 2]
    per_layer = np.diff(low) / np.diff(z) * plan.job.layer_mm
    assert np.allclose(per_layer, np.diff(high) / np.diff(z) * plan.job.layer_mm)
    # 1.5 mm layers at 30 degrees: 0.87 mm a layer, inside the 1.2 mm free step.
    assert np.abs(per_layer).max() == pytest.approx(1.5 * math.tan(math.radians(30.0)))
    assert np.abs(per_layer).max() <= 0.75 * st.lean_reach(plan.job) + 1e-9
    free, most = st.lean_limits(plan.job)
    assert (round(free, 1), round(most, 1)) == (38.7, 46.8)


def test_leaning_brick_ends_land_on_their_outline_when_sliced() -> None:
    # Mesh Mode reads each ring's place on the wall from the tile's note and
    # its mesh: a whole brick on its bottom edge and a piece on its top edge.
    plan = leaning()
    for row, column in ((0, 1), (0, 0)):
        tile = plan.tile_at(row, column)
        outline = shapely.Polygon(tile.outline).exterior
        half = plan.job.coil_mm / 2.0
        sliced = sliced_tile(plan, row, column)
        checked = 0
        for layer in sliced.layers:
            for ring in layer.rings:
                face = ring.wall
                assert face is not None and face.across_each_mm is not None
                _left, bottom, _width, height = tile.box
                if not bottom <= float(face.along_mm.mean()) <= bottom + height:
                    # The slicer lays the last layer up to one layer past the top.
                    continue
                for end in (
                    int(np.argmin(face.across_each_mm)),
                    int(np.argmax(face.across_each_mm)),
                ):
                    u, v = face.across_each_mm[end], face.along_mm[end]
                    near = min(
                        outline.distance(shapely.Point(u - half, v)),
                        outline.distance(shapely.Point(u + half, v)),
                    )
                    assert near < 0.05, (tile.name, u, v, near)
                    checked += 1
        assert checked > 20


def test_leaning_bricks_warn_past_the_free_lean_and_are_refused_past_the_most() -> None:
    assert leaning(lean=38.0).warnings == ()
    # Past the free lean the slanted ends hold the relief near them back only
    # where it rises steeply there: the pins' gentle relief is not held back,
    # so nothing is said (requested 2026-12-09: no false warnings; the line on
    # a steep relief is tested in tests/test_tessellations_in_outlines.py).
    warned = leaning(lean=-44.0)
    assert warned.ok and not any("softened" in said for said in warned.warnings)
    # Leaning left: the top edge sits to the left of the bottom edge.
    (x0, _), _, _, (x3, _) = next(tile for tile in warned.tiles if not tile.part).outline
    assert x3 < x0
    refused = leaning(lean=48.0)
    assert refused.problems == ("These bricks lean too far to print. Make the lean smaller.",)


def test_leaning_bricks_are_flat_and_stand_on_a_long_side() -> None:
    side = leaning("left")
    assert "Stand them on their bottom or top edge." in side.problems[0]
    cleat = leaning("bottom", design="cleat")
    assert cleat.problems == (
        "Leaning bricks have flat backs: their slanted ends leave no room for a cleat. "
        "Choose the flat tile.",
    )
    # Since 2026-12-07 they take the one-line tile.
    assert leaning("bottom", design="line").ok


def test_a_leaning_wall_draws_its_picture_and_its_joints() -> None:
    plan = leaning("top")
    look = rt.wall_look(plan, max_cells=40_000)
    surface = rt.wall_surface(plan, max_cells=20_000)
    assert look["surface"].max() > plan.body and look["lines"].ndim == 2
    joint = surface["joint"]
    # A slanted joint crosses every row of samples inside a course.
    assert joint.any() and (surface["heights"][joint] == 0.0).all()
    assert 0.02 < joint.mean() < 0.2


# -------------------------------------------------------------- the inch


def test_every_tile_keeps_an_inch_clear_of_the_bed() -> None:
    # One tile 370 mm wide standing on its bottom edge, on a 381 mm bed.
    wide = rt.plan_wall(
        rt.blank_relief(0.25),
        rt.TileJob(wall_width_mm=370.0, columns=1, rows=1, design="flat", stand_on="bottom"),
    )
    assert wide.problems == (
        "A tile is 370 mm long on the bed. Keep every tile at least an inch (25.4 mm) "
        "shorter than this printer's 381 mm bed. Use more tiles across.",
    )
    fits = rt.plan_wall(
        rt.blank_relief(0.25),
        rt.TileJob(wall_width_mm=355.0, columns=1, rows=1, design="flat", stand_on="bottom"),
    )
    assert fits.ok
    # Leaning bricks are measured by their box as they stand: a brick and its lean.
    long_bricks = leaning(columns=2, rows=2, wall_width_mm=600.0)
    assert any("long on the bed" in problem for problem in long_bricks.problems)


# --------------------------------------------------------------- the server


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


@pytest.mark.parametrize(
    ("kind", "count", "folder"),
    [("level", 5, "bump-bricks-5-flat"), ("leaning", 5, "bump-leaning-bricks-5-flat")],
)
def test_a_brick_wall_saves_a_print_file_for_every_brick(
    client: TestClient, tmp_path: Path, kind: str, count: int, folder: str
) -> None:
    relief = loaded(client)
    job = {
        "wall_width_mm": 160,
        "columns": 2,
        "rows": 2,
        "design": "flat",
        "shape": "brick",
        "brick_kind": kind,
        "stand_on": "bottom",
    }
    planned = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": job}).json()
    assert planned["ok"] is True, planned["problems"]
    assert [len(row) for row in planned["names"]] == [2, 3]
    assert planned["folder_name"] == folder
    assert len(planned["tiles"]) == count and all(tile["outline_mm"] for tile in planned["tiles"])
    started = client.post(
        EXPORT,
        json={
            "relief_id": relief["relief_id"],
            "job": job,
            "folder": str(tmp_path),
            "print_files": MESH_MODE_ASKS,
        },
    ).json()
    assert started["total"] == count
    status = follow(client, started["export_id"])
    assert status["state"] == "finished", status
    assert status["print_files"]["made"] == count and status["print_files"]["without"] == []
    saved = Path(started["folder"])
    assert saved.name == folder
    assert len(list(saved.glob("*.gcode"))) == count
    assert (saved / "bump-r02c03.obj").exists()
    sheet = (saved / status["sheet"]).read_text(encoding="utf-8")
    assert "r02c03" in sheet and "part bricks" in sheet
    # One brick on its own, by its row and its column along that row.
    tile = client.post(
        "/api/tessellations/tile",
        json={"relief_id": relief["relief_id"], "job": job, "row": 1, "column": 2},
    )
    assert tile.status_code == 200
    missing = client.post(
        "/api/tessellations/tile",
        json={"relief_id": relief["relief_id"], "job": job, "row": 0, "column": 2},
    )
    assert missing.status_code == 400


def test_the_surface_lists_each_bricks_outline_for_the_3d_view(client: TestClient) -> None:
    relief = loaded(client)
    job = {
        "wall_width_mm": 160,
        "columns": 2,
        "rows": 2,
        "design": "flat",
        "shape": "brick",
        "brick_kind": "leaning",
        "stand_on": "bottom",
    }
    surface = client.post(SURFACE, json={"relief_id": relief["relief_id"], "job": job}).json()
    assert surface["ok"] is True
    tiles = surface["tiles"]
    assert len(tiles) == 5
    for tile in tiles:
        xs = [point[0] for point in tile["outline_mm"]]
        ys = [point[1] for point in tile["outline_mm"]]
        # The box is the outline's, and the outline runs counter-clockwise.
        assert tile["x_mm"] == pytest.approx(min(xs)) and tile["w_mm"] == pytest.approx(
            max(xs) - min(xs)
        )
        assert tile["y_mm"] == pytest.approx(min(ys)) and tile["h_mm"] == pytest.approx(
            max(ys) - min(ys)
        )
        assert shapely.Polygon(tile["outline_mm"]).exterior.is_ccw
    # A rectangle wall lists its outlines too.
    plain = client.post(
        SURFACE, json={"relief_id": relief["relief_id"], "job": {**job, "shape": "rectangle"}}
    ).json()
    assert len(plain["tiles"][0]["outline_mm"]) == 4


def test_a_shape_clayline_does_not_have_is_refused_and_the_lean_is_a_number(
    client: TestClient,
) -> None:
    relief = loaded(client)
    for job in ({"shape": "octagon"}, {"shape": "brick", "brick_kind": "turned"}):
        answer = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": job})
        assert answer.status_code == 400
        assert answer.json()["detail"]["code"] == "tessellations_shape_unknown"
    job = {"shape": "brick", "brick_kind": "leaning", "brick_angle_deg": 95, "stand_on": "bottom"}
    planned = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": job}).json()
    assert planned["problems"] == ["Lean must be between -89 and 89°."]
    # A lean sent for level bricks is put back: they don't read it.
    job = {"shape": "brick", "brick_kind": "level", "brick_angle_deg": 95}
    assert client.post(PLAN, json={"relief_id": relief["relief_id"], "job": job}).json()["ok"]


# ----------------------------------------------------------------- the page


def test_the_page_offers_tile_shapes_and_draws_the_bricks() -> None:
    out = _run(
        r"""
  await smallWall(2, 2);
  click('input[name="tessDesign"][value="cleat"]');
  await settle(1000);
  out.start = {
    shapes: $$('input[name="tessShape"]').map((radio) => [radio.value, radio.checked]),
    label: $("#tessShapeLabel").textContent,
    bricks: shown("#tessBricksGroup"),
  };
  click('input[name="tessShape"][value="brick"]');
  await settle(1000);
  out.level = {
    bricks: shown("#tessBricksGroup"),
    lean: shown("#tessBrickLeanField"),
    asked: jobs().at(-1),
    outlines: $$("#tessWallGrid .tess-tile-name").map((name) => name.textContent),
    paths: $("#tessWallGrid .tess-gap-lines").getAttribute("d").split("Z").length - 1,
  };
  click('input[name="tessBrickKind"][value="leaning"]');
  await settle(1000);
  out.leaning = {
    lean: shown("#tessBrickLeanField"),
    asked: jobs().at(-1),
    edges: $$('input[name="tessStandOn"]').map((radio) => [radio.value, radio.disabled]),
    designs: $$('input[name="tessDesign"]').map((radio) => [radio.value, radio.disabled]),
  };
  type("#tessBrickLean", -35);
  await settle(1000);
  out.typed = jobs().at(-1).brick_angle_deg;
  // The left end of the middle row, near its bottom: a part brick.
  point("click", 4, 70);
  out.picked = {
    name: $("#tessTileName").textContent,
    place: $("#tessTilePlace").textContent,
    edge: $("#tessTileEdge").textContent,
    mark: $("#tessWallGrid .tess-tile-chosen").getAttribute("d"),
    selected: wall.state().selected,
  };
"""
    )
    assert out["start"] == {
        "shapes": [
            ["rectangle", True],
            ["brick", False],
            ["triangle", False],
            ["hexagon", False],
            ["diamond", False],
            ["fish_scale", False],
        ],
        "label": "Tile shape",
        "bricks": False,
    }
    level = out["level"]
    assert level["bricks"] is True and level["lean"] is False
    assert level["asked"]["shape"] == "brick" and level["asked"]["brick_kind"] == "level"
    assert level["outlines"] == ["r01c01", "r01c02", "r02c01", "r02c02", "r02c03"]
    assert level["paths"] == 5
    leaning_page = out["leaning"]
    assert leaning_page["lean"] is True
    asked = leaning_page["asked"]
    # A cleat chosen before goes to the flat tile on its bottom edge.
    assert asked["brick_kind"] == "leaning" and asked["design"] == "flat"
    assert asked["stand_on"] == "bottom" and asked["brick_angle_deg"] == 30
    assert leaning_page["edges"] == [
        ["left", True],
        ["bottom", False],
        ["right", True],
        ["top", False],
    ]
    assert leaning_page["designs"] == [
        ["cleat", True],
        ["ledge", True],
        ["flat", False],
        ["line", False],
    ]
    assert out["typed"] == -35
    picked = out["picked"]
    assert picked["selected"] == {"row": 1, "column": 0, "name": "r02c01"}
    assert picked["name"] == "Tile r02c01"
    assert picked["place"] == "row 2 of 2 · column 1 of 3 · part brick"
    # Leaning left, the piece at the wall's left side is longer at its bottom.
    assert picked["edge"] == "It prints standing on its bottom edge."
    assert picked["mark"].startswith("M0 ") and picked["mark"].endswith("Z")


@pytest.mark.parametrize(
    ("kind", "design", "edge"),
    [("level", "flat", "bottom"), ("leaning", "flat", "top"), ("level", "line", "left")],
)
def test_weaves_show_on_a_brick_walls_picture_and_surface(
    client: TestClient, kind: str, design: str, edge: str
) -> None:
    relief = loaded(client)
    job = {
        "wall_width_mm": 160,
        "columns": 2,
        "rows": 2,
        "design": design,
        "shape": "brick",
        "brick_kind": kind,
        "stand_on": edge,
    }
    body = {"relief_id": relief["relief_id"], "job": job, "picture": True}
    plain = client.post(PLAN, json=body).json()
    woven_plan = client.post(PLAN, json={**body, "pattern": woven()}).json()
    assert plain["ok"] is True and woven_plan["ok"] is True, woven_plan["problems"]
    assert woven_plan["picture"] and woven_plan["picture"] != plain["picture"]
    flat = client.post(SURFACE, json={"relief_id": relief["relief_id"], "job": job}).json()
    surface = client.post(
        SURFACE, json={"relief_id": relief["relief_id"], "job": job, "pattern": woven()}
    ).json()
    assert surface["ok"] is True and surface["heights"] != flat["heights"]
    assert surface["joint"] == flat["joint"]
