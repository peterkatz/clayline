"""Fish scales (requested 2026-12-07).

Step 4 of docs/plan-shaped-tiles.md: scales with a shallow rounded bottom
held to the free slant, short straight sides and a pointed top, each row
nesting into the one below, half scales at the wall's sides and the top and
bottom rows cut straight.  Every scale prints standing on its left or right
edge with a flat back.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import shapely
from fastapi.testclient import TestClient
from test_tessellations_api import PLAN, SURFACE, loaded, woven
from test_tessellations_page import _run
from test_tessellations_patterns import weave
from test_tessellations_pins import leaning_relief
from test_wall_clay import asked_with, print_of, saved, wall_payload
from test_wall_pattern import sliced_tile

from clayline import fish_scales as fs
from clayline import relief_tiles as rt
from clayline import shaped_tiles as st
from clayline.webui import tessellations_work as tw
from clayline.webui.app import create_app

SCALES = {"wall_width_mm": 160, "columns": 2, "rows": 2, "shape": "fish_scale", "design": "flat"}


def scales(edge: str = "left", **job: object) -> rt.WallPlan:
    """The pins' 300 x 180 mm wall, 3 across and 3 up, cut into fish scales."""

    asked = {"wall_width_mm": 300.0, "columns": 3, "rows": 3, "design": "flat"}
    asked.update(job)
    return rt.plan_wall(
        leaning_relief(),
        rt.TileJob(stand_on=edge, shape="fish_scale", **asked),  # type: ignore[arg-type]
    )


def _rings(tile: rt.TileMesh) -> np.ndarray:
    levels = len(np.unique(tile.vertices[:, 2]))
    return tile.vertices.reshape(levels, -1, 3)


# ------------------------------------------------------------------ layout


def test_fish_scales_nest_row_on_row_with_half_scales_and_straight_wall_edges() -> None:
    plan = scales()
    assert plan.ok, plan.problems
    rows = [[tile for tile in plan.tiles if tile.row == row] for row in range(3)]
    # The moved middle row holds a half scale more at each side.
    assert [len(row) for row in rows] == [3, 4, 3]
    assert [tile.name for tile in rows[1]] == ["r02c01", "r02c02", "r02c03", "r02c04"]
    # The bottom and top rows are cut straight, and the middle row's ends are halves.
    assert all(tile.part for tile in rows[0] + rows[2])
    assert [tile.part for tile in rows[1]] == [True, False, False, True]
    facts = rt.wall_facts(plan)
    assert facts["tiles"] == 10 and facts["parts"] == 8 and facts["shape"] == "fish_scale"
    # Straight wall edges: the pieces fill the wall's box exactly.
    us = [u for tile in plan.tiles for u, _ in tile.outline]
    vs = [v for tile in plan.tiles for _, v in tile.outline]
    assert min(us) == pytest.approx(0.0, abs=1e-9) and max(us) == pytest.approx(plan.wall_w)
    assert min(vs) == pytest.approx(0.0, abs=1e-9) and max(vs) == pytest.approx(plan.wall_h)
    # A half scale is half a scale less half a gap, as a part brick is.
    first, whole = rows[1][0].box, rows[1][1].box
    assert first[2] == pytest.approx(plan.pitch_u / 2.0 - plan.joint)
    assert whole[2] == pytest.approx(plan.pitch_u - plan.joint)
    # A whole scale is a scale: a point on top and a round below its straight sides.
    outline = np.asarray(rows[1][1].outline)
    middle = whole[0] + whole[2] / 2.0
    top = outline[np.argmax(outline[:, 1])]
    bottom = outline[np.argmin(outline[:, 1])]
    assert top[0] == pytest.approx(middle) and bottom[0] == pytest.approx(middle, abs=3.0)
    assert len(outline) > 20 and shapely.Polygon(outline).exterior.is_ccw
    assert plan.whole == (pytest.approx(whole[2]), pytest.approx(whole[3]))


def test_fish_scales_tile_with_no_holes_and_a_gap_straight_across_every_joint() -> None:
    plan = scales()
    pieces = [shapely.Polygon(tile.outline) for tile in plan.tiles]
    # No two pieces touch: every joint is the gap wide, measured straight across.
    for index, one in enumerate(pieces):
        for other in pieces[index + 1 :]:
            if one.distance(other) < plan.joint + 1.0:
                assert one.distance(other) == pytest.approx(plan.joint, abs=0.15)
    # Grown by half a gap (and the rounds' drawing error) they cover the whole wall.
    grown = shapely.union_all(
        [piece.buffer(plan.joint / 2.0 + 0.15, join_style="mitre") for piece in pieces]
    )
    wall = shapely.box(0.0, 0.0, plan.wall_w, plan.wall_h)
    assert wall.difference(grown).area < 1e-6
    # And the scale above sits down in the valley between two below it.
    below = [tile for tile in plan.tiles if tile.row == 0]
    above = plan.tile_at(1, 1)
    lowest = min(v for _, v in above.outline)
    assert lowest < max(v for tile in below for _, v in tile.outline) - 10.0


def test_every_flat_and_cut_end_is_at_least_four_coils_and_one_chord_each_layer() -> None:
    plan = scales()
    for tile in plan.tiles:
        outline = st._outline_in_print(tile)
        _length, rise = st.print_size(tile.edge, tile.box)
        low, high = st.chords(outline, np.array([0.0, rise]))
        # The flat it stands on and its last layer: 20 mm at the 5 mm coil.
        assert (high - low).min() >= 20.0, tile.name
        assert fs.one_chord(outline), tile.name
        assert tile.edge == "left"


def test_the_rounds_slant_no_more_than_a_layer_may_step_free() -> None:
    plan = scales()
    free = 0.75 * st.lean_reach(plan.job)
    assert free == pytest.approx(1.2)
    assert math.degrees(fs.scale_round(plan.job)) == pytest.approx(38.66, abs=0.01)
    for tile in plan.tiles:
        assert fs.side_step(st._outline_in_print(tile), plan.job.layer_mm) <= free + 1e-9
    # Built, each layer's ends step no further than that from the layer below.
    for row, column in ((1, 1), (1, 0), (0, 0), (2, 2)):
        tile = rt.build_tile(plan, row, column)
        rings = _rings(tile)
        z = rings[:, 0, 2]
        for end in (rings[:, :, 0].min(axis=1), rings[:, :, 0].max(axis=1)):
            per_layer = np.abs(np.diff(end)) / np.diff(z) * plan.job.layer_mm
            assert per_layer.max() <= free + 1e-6, (row, column, per_layer.max())


def test_each_piece_is_its_box_and_its_ring_ends_land_on_its_outline() -> None:
    plan = scales("right")
    half = plan.job.coil_mm / 2.0
    for row, column in ((1, 1), (1, 0), (2, 1)):
        tile = plan.tile_at(row, column)
        mesh = rt.build_tile(plan, row, column)
        length, rise = st.print_size(tile.edge, tile.box)
        span = mesh.vertices.max(axis=0) - mesh.vertices.min(axis=0)
        assert span[0] + plan.job.coil_mm == pytest.approx(length, abs=1e-6)
        assert span[2] == pytest.approx(rise, abs=1e-6)
        outline = shapely.Polygon(tile.outline).exterior
        left, _bottom, width, _height = tile.box
        checked = 0
        for layer in sliced_tile(plan, row, column).layers:
            for ring in layer.rings:
                face = ring.wall
                assert face is not None
                if not left <= face.across_mm <= left + width:
                    # The slicer lays the last layer up to one layer past the top.
                    continue
                for end, inward in (
                    (int(np.argmin(face.along_mm)), -half),
                    (
                        int(np.argmax(face.along_mm)),
                        half,
                    ),
                ):
                    point = shapely.Point(face.across_mm, face.along_mm[end] + inward)
                    assert outline.distance(point) < 0.05, (tile.name, end)
                    checked += 1
        assert checked > 20


def test_a_weave_runs_on_across_the_joint_between_two_scales() -> None:
    plan = scales("left")
    seen = []
    for column in (1, 2):
        sliced = sliced_tile(plan, 1, column)
        tile = plan.tile_at(1, column)
        left, _bottom, width, _height = tile.box
        for index, layer in enumerate(sliced.layers):
            for ring in layer.rings:
                face = ring.wall
                assert face is not None
                assert left <= face.across_mm <= left + width + plan.job.layer_mm
                seen.append(face.across_mm / plan.job.layer_mm - face.layer_offset - index)
    assert max(seen) - min(seen) < 1e-6


def test_fish_scales_are_flat_and_stand_on_a_straight_side() -> None:
    assert scales("bottom").problems == (
        "Fish scales print standing on a straight side. Stand them on their left or right edge.",
    )
    # Too small for a cleat (tests/test_tessellations_shaped_hangers.py): made flat.
    assert scales("left", design="cleat").job.design == "flat"
    # Since 2026-12-07 they take the one-line tile.
    assert scales("left", design="line").ok
    narrow = scales(columns=4, rows=2, joint_mm=40.0)
    assert narrow.problems == (
        "The part scales at the wall's sides are 2.5 mm wide, too small to print. "
        "Use fewer tiles across.",
    )
    # Short straight sides are made as they are: clay rounds them, and the
    # potter is never told off for it (requested 2026-12-07).
    crowded = scales(rows=6)
    assert not any("too short" in problem for problem in crowded.problems)


def test_fish_scales_keep_an_inch_clear_of_the_bed() -> None:
    # One row 300 mm wide on a 390 mm tall wall: each scale stands 390 mm long.
    def tall(height: float) -> rt.WallPlan:
        return rt.plan_wall(
            rt.blank_relief(height / 300.0),
            rt.TileJob(wall_width_mm=300.0, columns=2, rows=1, design="flat", shape="fish_scale"),
        )

    assert tall(390.0).problems == (
        "A tile is 390 mm long on the bed. Keep every tile at least an inch (25.4 mm) "
        "shorter than this printer's 381 mm bed. Use more rows.",
    )
    assert tall(350.0).ok


def test_a_fish_scale_wall_draws_its_picture_and_its_joints() -> None:
    plan = scales()
    look = rt.wall_look(plan, max_cells=40_000)
    surface = rt.wall_surface(plan, max_cells=20_000)
    assert look["surface"].max() > plan.body and look["lines"].ndim == 2
    joint = surface["joint"]
    assert joint.any() and (surface["heights"][joint] == 0.0).all()
    assert 0.02 < joint.mean() < 0.2
    assert "3 rows of fish scales, with 8 part scales cut at the wall's edges." in (
        rt._layout_words(plan)
    )


# --------------------------------------------------------------- the server


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


def test_the_plan_and_surface_list_each_scales_outline(client: TestClient) -> None:
    relief = loaded(client)
    job = {**SCALES, "stand_on": "left"}
    planned = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": job}).json()
    assert planned["ok"] is True, planned["problems"]
    assert [len(row) for row in planned["names"]] == [2, 3]
    assert planned["folder_name"].endswith("-fish-scales-5-flat")
    surface = client.post(SURFACE, json={"relief_id": relief["relief_id"], "job": job}).json()
    assert surface["ok"] is True and len(surface["tiles"]) == 5
    for tile in surface["tiles"]:
        xs = [point[0] for point in tile["outline_mm"]]
        ys = [point[1] for point in tile["outline_mm"]]
        assert tile["x_mm"] == pytest.approx(min(xs)) and tile["h_mm"] == pytest.approx(
            max(ys) - min(ys)
        )
        assert shapely.Polygon(tile["outline_mm"]).exterior.is_ccw
    # Sent with a hanger too big for these scales, they are made flat with a warning.
    cleat = client.post(
        PLAN, json={"relief_id": relief["relief_id"], "job": {**job, "design": "cleat"}}
    ).json()
    assert cleat["ok"] is True and cleat["facts"]["design"] == "flat"
    assert cleat["warnings"][0].startswith("A cleat on this rail needs fish scales at least ")


def test_a_weave_shows_on_a_fish_scale_walls_picture_and_surface(client: TestClient) -> None:
    relief = loaded(client)
    job = {**SCALES, "stand_on": "right"}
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


# Small fish-scale walls saved for real: plain on their left edges, and with a
# Weave on their right edges, laid as Mesh Mode lays it.
REAL_WALLS = {"plain": ("left", None), "weave": ("right", weave(2.0))}


@pytest.fixture(scope="module", params=list(REAL_WALLS))
def real_scales(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> dict[str, Any]:
    from clayline.webui.app import wall_tile_print_file

    edge, pattern = REAL_WALLS[request.param]
    asked = asked_with(pattern)
    studio = tw.Tessellations(print_file=wall_tile_print_file)
    payload = wall_payload({**SCALES, "stand_on": edge}, pattern, height=80.0)
    planned = studio.plan({**payload, "print": print_of(asked)})
    status = saved(studio, payload, asked, tmp_path_factory.mktemp("scales"))
    return {"planned": planned, "status": status}


def test_a_fish_scale_wall_saves_a_print_file_for_every_piece(real_scales: dict[str, Any]) -> None:
    planned, status = real_scales["planned"], real_scales["status"]
    assert planned["ok"] is True, planned["problems"]
    assert status["state"] == "finished", status
    assert status["print_files"]["made"] == 5 and status["print_files"]["without"] == []
    folder = Path(status["folder"])
    assert folder.name == "wall-fish-scales-5-flat"
    assert len(list(folder.glob("*.gcode"))) == 5 and len(list(folder.glob("*.obj"))) == 5
    sheet = (folder / status["sheet"]).read_text(encoding="utf-8")
    assert "r02c03" in sheet and "fish scales" in sheet and "part scales" in sheet


def test_a_fish_scale_walls_clay_comes_within_5_percent_of_its_print_files(
    real_scales: dict[str, Any],
) -> None:
    planned, status = real_scales["planned"], real_scales["status"]
    exact = status["print_files"]["clay"]
    clay = planned["clay"]
    assert clay is not None
    assert clay["tiles"] == exact["tiles"] == len(planned["tiles"]) == 5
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


# ----------------------------------------------------------------- the page


def test_the_page_offers_fish_scales_flat_on_a_straight_side() -> None:
    out = _run(
        r"""
  await smallWall(2, 4);
  click('input[name="tessDesign"][value="cleat"]');
  click('input[name="tessStandOn"][value="bottom"]');
  await settle(1000);
  click('input[name="tessShape"][value="fish_scale"]');
  await settle(1000);
  out.scales = {
    asked: jobs().at(-1),
    rows: $("#tessRows").value,
    bricks: shown("#tessBricksGroup"),
    edges: $$('input[name="tessStandOn"]').map((radio) => [radio.value, radio.disabled]),
    designs: $$('input[name="tessDesign"]').map((radio) => [radio.value, radio.disabled]),
    why: $('input[name="tessDesign"][value="cleat"]').closest("label").getAttribute("title"),
    edgeWhy: $('input[name="tessStandOn"][value="top"]').closest("label").getAttribute("title"),
    outlines: $$("#tessWallGrid .tess-tile-name").map((name) => name.textContent),
  };
  // The left end of the top row, near its bottom: a half scale.
  point("click", 4, 70);
  out.picked = { name: $("#tessTileName").textContent, place: $("#tessTilePlace").textContent };
"""
    )
    page = out["scales"]
    asked = page["asked"]
    # A cleat on the bottom edge chosen before stays, on the left edge (requested 2026-12-07).
    assert asked["shape"] == "fish_scale" and asked["design"] == "cleat"
    assert asked["stand_on"] == "left"

    # Up goes from 4 to the rows that start the scales nearest to three quarters
    # as tall as they are wide, as the planner makes them on the bump's 160 x 96 wall.
    def tall_for_wide(rows: int) -> float:
        plan = rt.plan_wall(
            rt.blank_relief(0.6),
            rt.TileJob(
                wall_width_mm=160.0, columns=2, rows=rows, design="flat", shape="fish_scale"
            ),
        )
        return plan.whole[1] / plan.whole[0]

    # Four rows leave straight sides too short to stand on.
    nearest = min(range(1, 4), key=lambda rows: abs(math.log(tall_for_wide(rows) / 0.75)))
    assert asked["rows"] == int(page["rows"]) == nearest == 2
    assert page["bricks"] is False
    assert page["edges"] == [["left", False], ["bottom", True], ["right", False], ["top", True]]
    assert page["designs"] == [["cleat", False], ["ledge", False], ["flat", False], ["line", False]]
    assert page["edgeWhy"].startswith("Fish scales print standing on a straight side")
    assert page["outlines"] == ["r01c01", "r01c02", "r02c01", "r02c02", "r02c03"]
    assert out["picked"] == {
        "name": "Tile r02c01",
        "place": "row 2 of 2 · column 1 of 3 · part scale",
    }
