"""Triangles with the flat side alternating (requested 2026-12-07).

Step 3 of docs/plan-shaped-tiles.md, triangles first: rows of triangles
pointing up, then down, their tips cut flat so each is a trapezoid, spaced so
the cut leaves no holes; the slivers at the wall's sides joined to their end
tiles, squared off upright; every tile standing on its long side, with a flat
back; every flat and cut tip at least four coils; and every tile an inch
clear of the bed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest
import shapely
from fastapi.testclient import TestClient
from shapely.ops import unary_union
from test_tessellations_api import PLAN, SURFACE, loaded
from test_tessellations_page import _run
from test_tessellations_patterns import weave
from test_tessellations_pins import leaning_relief
from test_wall_clay import asked_with, print_of, saved, wall_payload
from test_wall_pattern import sliced_tile

from clayline import relief_tiles as rt
from clayline import shaped_tiles as st
from clayline import triangle_tiles as tt
from clayline.webui import tessellations_work as tw
from clayline.webui.app import create_app


def triangles(columns: int = 3, rows: int = 3, width: float = 300.0, **job: Any) -> rt.WallPlan:
    """The pins' 300 x 180 mm wall cut into triangles, three across and three up."""

    asked: dict[str, Any] = {
        "wall_width_mm": width,
        "columns": columns,
        "rows": rows,
        "design": "flat",
    }
    asked.update(job)
    return rt.plan_wall(leaning_relief(), rt.TileJob(shape="triangle", **asked))


def _sides(tile: rt.Tile) -> tuple[float, float]:
    """A tile's bottom and top, along the wall."""

    (x0, _), (x1, _), (x2, _), (x3, _) = tile.outline
    return x1 - x0, x2 - x3


# ------------------------------------------------------------------- layout


def test_triangles_point_up_then_down_with_flat_tips_and_leave_no_holes() -> None:
    plan = triangles()
    assert plan.ok, plan.problems
    coil = plan.job.coil_mm
    rows = [[tile for tile in plan.tiles if tile.row == row] for row in range(3)]
    # Across one way and one fewer the other, in every row.
    assert [len(row) for row in rows] == [5, 5, 5]
    assert [tile.name for tile in rows[1]] == ["r02c01", "r02c02", "r02c03", "r02c04", "r02c05"]
    # Each tile stands on its long side: pointing up on its bottom edge,
    # pointing down on its top edge; the next row turns the other way.
    assert [tile.edge for tile in rows[0]] == ["bottom", "top", "bottom", "top", "bottom"]
    assert [tile.edge for tile in rows[1]] == ["top", "bottom", "top", "bottom", "top"]
    assert [tile.part for tile in rows[2]] == [True, False, False, False, True]
    long_side, height = plan.whole
    flat = 4.0 * coil
    for tile in plan.tiles:
        bottom, top = _sides(tile)
        assert tile.box[3] == pytest.approx(plan.tile_h) == pytest.approx(height)
        # Every flat a tile stands on and every cut tip: at least four coils.
        assert min(bottom, top) >= flat - 1e-9
        if not tile.part:
            assert sorted((bottom, top)) == pytest.approx([flat, long_side])
            assert (bottom > top) == (tile.edge == "bottom")
    # The sliver at each side joins the end tile, squared off upright at the wall's edge.
    for row in rows:
        first, last = row[0].outline, row[-1].outline
        assert first[0][0] == first[3][0] == 0.0
        assert last[1][0] == pytest.approx(plan.wall_w) and last[2][0] == pytest.approx(plan.wall_w)
        # An end tile's short side is about half its long side and the flat.
        assert min(_sides(row[0])) == pytest.approx((long_side + flat) / 2.0, abs=0.6 * plan.joint)
    # Above each tile pointing up sits a tile pointing down: flat over flat.
    for below, above in zip(rows[0], rows[1], strict=True):
        assert below.outline[3][0] == pytest.approx(above.outline[0][0])
        assert below.outline[2][0] == pytest.approx(above.outline[1][0])
    # No holes and no overlaps: the tiles, each grown by half a gap, cover the wall.
    shapes = [shapely.Polygon(tile.outline) for tile in plan.tiles]
    assert all(shape.is_valid and shape.exterior.is_ccw for shape in shapes)
    assert sum(shape.area for shape in shapes) == pytest.approx(unary_union(shapes).area)
    grown = unary_union([shape.buffer(plan.joint / 2.0, join_style="mitre") for shape in shapes])
    assert shapely.box(0.0, 0.0, plan.wall_w, plan.wall_h).difference(grown).area < 1e-6
    # The gap is the same straight across a slanted joint as between rows.
    assert shapes[0].distance(shapes[1]) == pytest.approx(plan.joint)
    assert shapes[1].distance(shapes[6]) == pytest.approx(plan.joint)
    assert plan.wall_h == pytest.approx(3 * plan.tile_h + 2 * plan.joint)
    # On this wall the sides stand near the 30 degrees they start from.
    assert 25.0 < tt.side_degrees(plan) < 32.0
    facts = rt.wall_facts(plan)
    assert facts["tiles"] == 15 and facts["parts"] == 6 and facts["shape"] == "triangle"
    assert facts["stand_on"] == "bottom" and facts["point_flat_fired"] == pytest.approx(20.0)
    assert facts["layers"] == round(plan.tile_h / plan.job.layer_mm)
    assert facts["tile_printed"] == pytest.approx([long_side, height])


def test_a_wider_flat_makes_narrower_triangles_and_a_narrow_one_is_refused() -> None:
    start = triangles()
    wider = triangles(point_flat_mm=30.0)
    assert wider.ok, wider.problems
    assert wider.whole[0] < start.whole[0]
    assert rt.wall_facts(wider)["point_flat_fired"] == 30.0
    # Fired: with shrinkage the flat is printed that much larger.
    shrunk = triangles(point_flat_mm=30.0, shrinkage_percent=10.0)
    assert min(_sides(shrunk.tiles[1])) == pytest.approx(30.0 / 0.9)
    # A flat narrower than four coils is made as typed: clay rounds the tips,
    # and the potter is never told off for it (requested 2026-12-07).
    narrow = triangles(point_flat_mm=12.0)
    assert narrow.ok, narrow.problems
    assert min(_sides(narrow.tiles[1])) == pytest.approx(12.0)
    crowded = triangles(columns=8)
    assert crowded.problems == (
        "These triangles are too narrow for the flat at their points. "
        "Use fewer tiles across, or make Flat at the points narrower.",
    )
    assert triangles(columns=1).problems[0] == (
        "A wall of triangles needs at least 2 across. Use more tiles across."
    )


def test_low_triangles_warn_and_are_refused_past_the_lean() -> None:
    free = 0.75 * st.lean_reach(triangles().job)
    warned = triangles(rows=5)
    step = warned.job.layer_mm * (warned.whole[0] - 20.0) / (2.0 * warned.tile_h)
    assert free < step <= st.lean_reach(warned.job)
    assert warned.ok and warned.warnings == (
        "These triangles' sides slant far enough that the relief near them is softened "
        "as they print. Fewer rows keep more of it.",
    )
    refused = triangles(rows=7)
    assert refused.problems == (
        "These triangles are too low for their sides to stand. Use fewer rows.",
    )


def test_triangles_are_flat_and_each_stands_on_its_own_long_side() -> None:
    assert triangles(design="cleat").problems == (
        "Triangles have flat backs: their slanted sides leave no room for a cleat. "
        "Choose the flat tile.",
    )
    # Since 2026-12-07 they take the one-line tile.
    assert triangles(design="line").ok
    # The edge asked for is not theirs to take: every wall of triangles reads
    # as standing on its bottom edge, each tile on its own long side.
    for edge in rt.EDGES:
        plan = triangles(stand_on=edge)
        assert plan.ok and plan.job.stand_on == "bottom"
        assert [tile.edge for tile in plan.tiles] == [tile.edge for tile in triangles().tiles]


def test_every_triangle_keeps_an_inch_clear_of_the_bed() -> None:
    # Two across a 1000 mm wall: each long side is near 480 mm, on a 381 mm bed.
    long = triangles(columns=2, rows=2, width=1000.0)
    problem = next(problem for problem in long.problems if "long on the bed" in problem)
    assert problem.startswith("A tile is ")
    assert problem.endswith(
        "Keep every tile at least an inch (25.4 mm) shorter than this printer's 381 mm bed. "
        "Use more tiles across."
    )
    fits = triangles(columns=2, rows=2, width=700.0)
    assert fits.ok, fits.problems
    assert max(tile.box[2] for tile in fits.tiles) <= 381.0 - 25.4


# ---------------------------------------------------------------- building


def test_each_triangle_steps_its_sides_within_the_free_lean_on_every_layer() -> None:
    plan = triangles()
    slope = (plan.whole[0] - 20.0) / (2.0 * plan.tile_h)
    for row, column in ((0, 0), (0, 1), (0, 2), (1, 0)):
        tile = plan.tile_at(row, column)
        built = rt.build_tile(plan, row, column)
        levels = len(np.unique(np.round(built.vertices[:, 2], 9)))
        points = built.vertices.reshape(levels, -1, 3)
        z = points[:, 0, 2]
        low = np.diff(points[:, :, 0].min(axis=1)) / np.diff(z) * plan.job.layer_mm
        high = np.diff(points[:, :, 0].max(axis=1)) / np.diff(z) * plan.job.layer_mm
        steps = sorted((float(np.abs(low).max()), float(np.abs(high).max())))
        # A slanted side steps in by the same amount on every layer; a part
        # tile's upright side at the wall's edge does not step at all.
        assert steps[1] == pytest.approx(plan.job.layer_mm * slope)
        assert steps[0] == pytest.approx(0.0 if tile.part else steps[1], abs=1e-9)
        assert steps[1] <= 0.75 * st.lean_reach(plan.job) + 1e-9
        # Ends only step inward as the tile rises: its first layer is its longest.
        assert np.all(low >= -1e-9) and np.all(high <= 1e-9)
        # The note names the tile's own edge and corner, and its mesh is its box.
        words = built.note.split()
        left, bottom, width, height = tile.box
        assert words[1] == tile.edge[0] and built.edge == tile.edge
        assert float(words[3]) == pytest.approx(left, abs=1e-3)
        assert float(words[4]) == pytest.approx(bottom, abs=1e-3)
        span = built.vertices.max(axis=0) - built.vertices.min(axis=0)
        assert span[0] + plan.job.coil_mm == pytest.approx(width, abs=1e-6)
        assert span[2] == pytest.approx(height, abs=1e-6)


def test_triangle_ends_land_on_their_outline_and_a_weave_runs_on_across_joints() -> None:
    # Mesh Mode reads each ring's place on the wall from the tile's note and
    # its mesh: a tile pointing down (top edge), one pointing up (bottom edge)
    # and a part tile at the wall's side.
    plan = triangles()
    half = plan.job.coil_mm / 2.0
    seen = []
    for row, column in ((0, 1), (0, 2), (0, 0)):
        tile = plan.tile_at(row, column)
        outline = shapely.Polygon(tile.outline).exterior
        _left, bottom, _width, height = tile.box
        sliced = sliced_tile(plan, row, column)
        checked = 0
        for index, layer in enumerate(sliced.layers):
            for ring in layer.rings:
                face = ring.wall
                assert face is not None and face.across_each_mm is not None
                assert face.layer_offset_each is not None
                # Layers counted from the wall's left edge run on from tile to
                # tile, so a Weave's twist is one field over the whole wall.
                seen.extend(
                    face.across_each_mm / plan.job.layer_mm - face.layer_offset_each - index
                )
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
    assert max(seen) - min(seen) < 1e-6


def test_a_wall_of_triangles_draws_its_picture_and_its_joints() -> None:
    plan = triangles()
    look = rt.wall_look(plan, max_cells=40_000)
    surface = rt.wall_surface(plan, max_cells=20_000)
    assert look["surface"].max() > plan.body and look["lines"].ndim == 2
    joint = surface["joint"]
    assert joint.any() and (surface["heights"][joint] == 0.0).all()
    assert 0.02 < joint.mean() < 0.2


# ----------------------------------------------------- a small wall saved for real

SMALL = {"wall_width_mm": 160, "columns": 2, "rows": 2, "design": "flat", "shape": "triangle"}


@pytest.fixture(scope="module")
def real_triangles(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    from clayline.webui.app import wall_tile_print_file

    asked = asked_with(weave(2.0))
    studio = tw.Tessellations(print_file=wall_tile_print_file)
    payload = wall_payload(SMALL, weave(2.0), height=80.0)
    planned = studio.plan({**payload, "print": print_of(asked)})
    status = saved(studio, payload, asked, tmp_path_factory.mktemp("triangles"))
    return {"planned": planned, "status": status}


def test_a_wall_of_triangles_saves_a_print_file_for_every_piece(
    real_triangles: dict[str, Any],
) -> None:
    planned, status = real_triangles["planned"], real_triangles["status"]
    assert planned["ok"] is True, planned["problems"]
    assert [len(row) for row in planned["names"]] == [3, 3]
    assert planned["folder_name"].endswith("-triangles-6-flat")
    assert status["state"] == "finished", status
    assert status["print_files"]["made"] == 6 and status["print_files"]["without"] == []
    folder = Path(status["folder"])
    assert folder.name == planned["folder_name"]
    names = [name for row in planned["names"] for name in row]
    for name in names:
        assert len(list(folder.glob(f"*-{name}.gcode"))) == 1
        assert len(list(folder.glob(f"*-{name}.obj"))) == 1
    assert len(list(folder.glob("*.gcode"))) == 6
    sheet = (folder / status["sheet"]).read_text(encoding="utf-8")
    assert "2 rows of triangles pointing up and down in turn, with 4 part triangles" in sheet
    assert "These triangles point down and stand on their top edge instead" in sheet


def test_a_wall_of_triangles_clay_comes_within_5_percent_of_its_print_files(
    real_triangles: dict[str, Any],
) -> None:
    planned, status = real_triangles["planned"], real_triangles["status"]
    exact = status["print_files"]["clay"]
    clay = planned["clay"]
    assert clay is not None
    assert clay["tiles"] == exact["tiles"] == len(planned["tiles"]) == 6
    for key in ("volume_mm3", "wet_weight_g", "print_seconds"):
        assert clay[key] == pytest.approx(exact[key], rel=0.05), key
    folder = Path(status["folder"])
    for row, names in enumerate(planned["names"]):
        for column, name in enumerate(names):
            (gcode,) = folder.glob(f"*-{name}.gcode")
            stats = rt.print_stats(gcode.read_bytes())
            assert stats is not None
            tile = clay["per_tile"][row][column]
            for key in ("volume_mm3", "print_seconds"):
                assert tile[key] == pytest.approx(stats[key], rel=0.05), (name, key)


# --------------------------------------------------------------- the server


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


def test_the_server_plans_triangles_and_lists_their_outlines(client: TestClient) -> None:
    relief = loaded(client)
    # The edge sent is put back: each triangle stands on its own long side.
    job = {**SMALL, "stand_on": "left", "point_flat_mm": None}
    planned = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": job}).json()
    assert planned["ok"] is True, planned["problems"]
    assert planned["folder_name"] == "bump-triangles-6-flat"
    assert planned["facts"]["stand_on"] == "bottom"
    assert planned["facts"]["point_flat_fired"] == pytest.approx(20.0)
    edges = [tile["edge"] for tile in planned["tiles"]]
    assert edges == ["bottom", "top", "bottom", "top", "bottom", "top"]
    surface = client.post(SURFACE, json={"relief_id": relief["relief_id"], "job": job}).json()
    assert surface["ok"] is True and len(surface["tiles"]) == 6
    for tile in surface["tiles"]:
        xs = [point[0] for point in tile["outline_mm"]]
        ys = [point[1] for point in tile["outline_mm"]]
        assert len(xs) == 4
        assert tile["x_mm"] == pytest.approx(min(xs))
        assert tile["w_mm"] == pytest.approx(max(xs) - min(xs))
        assert tile["y_mm"] == pytest.approx(min(ys))
        assert tile["h_mm"] == pytest.approx(max(ys) - min(ys))
        assert shapely.Polygon(tile["outline_mm"]).exterior.is_ccw
    # A flat typed for another shape is put back: only triangles read it.
    job, problems = tw._job({"shape": "brick", "point_flat_mm": 5})
    assert job is not None and job.point_flat_mm is None and not problems
    _job, problems = tw._job({"shape": "triangle", "point_flat_mm": 0})
    assert len(problems) == 1 and problems[0].startswith("Flat at the points must be more than 0")
    # Triangles hold Across one way and Across - 1 the other in every row.
    _job, problems = tw._job({"shape": "triangle", "columns": 200, "rows": 30})
    assert problems == ["A wall can have at most 10,000 tiles. This one has 11,970."]


# ----------------------------------------------------------------- the page


def test_the_page_offers_triangles_with_their_flat_and_greys_what_they_cannot_take() -> None:
    out = _run(
        r"""
  await smallWall(3, 2);
  click('input[name="tessDesign"][value="cleat"]');
  await settle(1000);
  out.start = {
    shapes: $$('input[name="tessShape"]').map((radio) => [radio.value, radio.checked]),
    flat: shown("#tessPointFlatGroup"),
  };
  click('input[name="tessShape"][value="triangle"]');
  await settle(1000);
  const facts = () => wall.state().plan.facts;
  const side = () => Math.atan((facts().tile_fired[0] - facts().point_flat_fired)
    / (2 * facts().tile_fired[1])) * 180 / Math.PI;
  const rows = jobs().at(-1).rows;
  out.chosen = {
    flat: shown("#tessPointFlatGroup"),
    bricks: shown("#tessBricksGroup"),
    asked: jobs().at(-1),
    box: $("#tessPointFlat").value,
    chip: $("#tessPointFlatFollow").textContent,
    edges: $$('input[name="tessStandOn"]').map((radio) => [radio.value, radio.disabled]),
    designs: $$('input[name="tessDesign"]').map((radio) => [radio.value, radio.disabled]),
    designTitle: $('input[name="tessDesign"][value="cleat"]')
      .closest("label").getAttribute("title"),
    names: $$("#tessWallGrid .tess-tile-name").map((name) => name.textContent),
    paths: $("#tessWallGrid .tess-gap-lines").getAttribute("d").split("Z").length - 1,
    rows,
    side: side(),
  };
  out.sides = [];
  for (const each of [rows - 1, rows + 1].filter((count) => count >= 1)) {
    type("#tessRows", each);
    await settle(1000);
    out.sides.push(side());
  }
  type("#tessPointFlat", 25);
  await settle(1000);
  out.typed = { asked: jobs().at(-1).point_flat_mm, chip: $("#tessPointFlatFollow").textContent };
  type("#tessRows", 2);
  await settle(1000);
  // Tile width is a whole triangle's long side, before the plan and after.
  out.width = { box: Number($("#tessTileWidth").value), planned: facts().tile_fired[0] };
  type("#tessTileWidth", 60);
  await settle(1000);
  out.width.typed = facts().tile_fired[0];
  type("#tessRows", 2);
  await settle(1000);
  // The left end of the top row: a part triangle pointing down.
  point("click", 4, 70);
  out.picked = {
    selected: wall.state().selected,
    place: $("#tessTilePlace").textContent,
    edge: $("#tessTileEdge").textContent,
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
        "flat": False,
    }
    chosen = out["chosen"]
    assert chosen["flat"] is True and chosen["bricks"] is False
    asked = chosen["asked"]
    # A cleat chosen before goes to the flat tile; the edge is each tile's own.
    assert asked["shape"] == "triangle" and asked["design"] == "flat"
    assert asked["stand_on"] == "bottom" and asked["point_flat_mm"] is None
    assert chosen["box"] == "20" and chosen["chip"] == "auto"
    assert [greyed for _edge, greyed in chosen["edges"]] == [True, True, True, True]
    assert chosen["designs"] == [["cleat", True], ["ledge", True], ["flat", False], ["line", False]]
    assert chosen["designTitle"].startswith("Triangles have flat backs")
    assert len(chosen["names"]) == chosen["rows"] * 5 == chosen["paths"]
    # The rows picked leave the sides nearest the 30 degrees they start from.
    assert all(abs(chosen["side"] - 30.0) <= abs(side - 30.0) for side in out["sides"])
    assert out["typed"] == {"asked": 25, "chip": "custom"}
    width = out["width"]
    assert width["box"] == pytest.approx(width["planned"], abs=0.05)
    assert width["typed"] == pytest.approx(60.0, abs=0.01)
    picked = out["picked"]
    assert picked["selected"] == {"row": 1, "column": 0, "name": "r02c01"}
    assert picked["place"] == "row 2 of 2 · column 1 of 5 · part triangle"
    assert picked["edge"] == "It prints standing on its top edge."
