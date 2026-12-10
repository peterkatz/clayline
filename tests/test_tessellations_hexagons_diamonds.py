"""Hexagons and blunt diamonds (requested 2026-12-07).

Step 3 of docs/plan-shaped-tiles.md: hexagons whose rows nest, standing on an
upright side, and diamonds with their top and bottom points cut flat ("diamond
shaped (with flatish ends so that they could print)"), standing on a flat,
their walls zigzagging at the sides.  Flat backs only for now.
"""

from __future__ import annotations

import itertools
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import shapely
from fastapi.testclient import TestClient
from test_tessellations_api import PLAN, SURFACE, loaded
from test_tessellations_page import _run
from test_tessellations_patterns import weave
from test_wall_clay import asked_with, print_of, saved, wall_payload
from test_wall_pattern import at_the_cut, sliced_tile

from clayline import relief_tiles as rt
from clayline import shaped_tiles as st
from clayline.webui import tessellations_work as tw
from clayline.webui.app import create_app


def wall(shape: str, edge: str, columns: int, rows: int, width: float = 300.0, **job: Any):
    """A flat wall half as tall as it is wide, unless an aspect is given."""

    aspect = job.pop("aspect", 0.5)
    return rt.plan_wall(
        rt.blank_relief(aspect),
        rt.TileJob(
            wall_width_mm=width,
            columns=columns,
            rows=rows,
            design=job.pop("design", "flat"),
            stand_on=edge,
            shape=shape,
            **job,
        ),
    )


def _gaps_and_cover(plan: rt.WallPlan) -> shapely.Geometry:
    """Every two neighbours sit a gap apart, measured straight across their
    joint, and the tiles grown by half a gap leave no hole in the wall."""

    polygons = [shapely.Polygon(tile.outline) for tile in plan.tiles]
    for one, two in itertools.combinations(polygons, 2):
        apart = one.distance(two)
        if apart < 2.0 * plan.joint:
            assert apart == pytest.approx(plan.joint, abs=1e-6)
    grown = shapely.union_all(
        # A hair over half a gap, so cells that share a side merge despite rounding.
        [polygon.buffer(plan.joint / 2.0 + 1e-6, join_style="mitre") for polygon in polygons]
    )
    covered = grown.intersection(shapely.box(0.0, 0.0, plan.wall_w, plan.wall_h))
    assert covered.geom_type == "Polygon" and len(covered.interiors) == 0
    return covered


def _flats(plan: rt.WallPlan) -> list[float]:
    """Each piece's chord on the bed and at the top of its print."""

    found = []
    for tile in plan.tiles:
        outline = st._outline_in_print(tile)
        low, high = st.chords(outline, np.array([0.0, float(outline[:, 1].max())]))
        found.extend((high - low).tolist())
    return found


# ------------------------------------------------------------------ hexagons


def test_hexagon_rows_nest_with_part_tiles_cut_along_the_straight_edges() -> None:
    plan = wall("hexagon", "left", 3, 3)
    assert plan.ok, plan.problems
    rows = [[tile for tile in plan.tiles if tile.row == row] for row in range(3)]
    assert [len(row) for row in rows] == [3, 4, 3]
    assert [tile.name for tile in rows[1]] == ["r02c01", "r02c02", "r02c03", "r02c04"]
    # The bottom and top rows are cut level with their upright sides' ends, and
    # the moved row's end tiles through their points: two whole hexagons.
    assert [tile.part for tile in rows[1]] == [True, False, False, True]
    assert all(tile.part for tile in rows[0] + rows[2])
    whole = rows[1][1]
    assert len(whole.outline) == 6 and len(rows[0][0].outline) == 5
    assert len(rows[1][0].outline) == 4
    w, h = plan.whole
    _left, bottom, width, height = whole.box
    assert (width, height) == (pytest.approx(w), pytest.approx(h))
    # The row climbs three quarters of a tile and, across the slanted joint,
    # g(1/cos a - tan(a)/2): 0.87 g for a regular hexagon.
    above = plan.tiles[0]
    cy_whole = bottom + height / 2.0
    cy_first = above.box[1] + h / 4.0
    angle = math.atan(h / (2.0 * w))
    assert cy_whole - cy_first == pytest.approx(
        0.75 * h + plan.joint * (1.0 / math.cos(angle) - 0.5 * math.tan(angle))
    )
    assert 1.0 / math.cos(math.radians(30)) - 0.5 * math.tan(math.radians(30)) == pytest.approx(
        0.866, abs=1e-3
    )
    covered = _gaps_and_cover(plan)
    # Straight wall edges: the tiles and their gaps fill the whole wall.
    assert covered.area == pytest.approx(plan.wall_w * plan.wall_h, rel=1e-6)
    assert min(_flats(plan)) >= 20.0 - 1e-9
    assert all(tile.edge == "left" for tile in plan.tiles)
    facts = rt.wall_facts(plan)
    assert facts["tiles"] == 10 and facts["parts"] == 8 and facts["shape"] == "hexagon"


def test_hexagons_stand_on_an_upright_side_with_flat_backs() -> None:
    assert "Stand them on their left or right edge." in wall("hexagon", "bottom", 3, 3).problems[0]
    # Too small for a cleat (tests/test_tessellations_shaped_hangers.py): made flat.
    assert wall("hexagon", "left", 3, 3, design="cleat").job.design == "flat"
    # Since 2026-12-07 they take the one-line tile.
    assert wall("hexagon", "right", 3, 3, design="line").ok
    # Tall hexagons warn, then are refused, by how far a side steps each layer.
    assert wall("hexagon", "left", 6, 1, width=300.0, aspect=0.35).warnings == ()
    # Past the free lean a blank wall has no relief to soften, so nothing is
    # said (requested 2026-12-09: no false warnings).
    warned = wall("hexagon", "left", 2, 2, width=200.0, aspect=1.1)
    assert warned.ok and not any("softened" in said for said in warned.warnings)
    refused = wall("hexagon", "left", 3, 2, width=200.0, aspect=1.3)
    assert "too tall for their sides to stand" in refused.problems[0]
    # Short upright sides are never refused for being short (requested
    # 2026-12-07); only a tile that would fall over is.
    short = wall("hexagon", "left", 2, 6, width=120.0, aspect=0.5)
    assert not any("too short" in problem for problem in short.problems)


# ------------------------------------------------------------------ diamonds


def test_blunt_diamonds_zigzag_at_the_sides_and_cut_flat_at_top_and_bottom() -> None:
    plan = wall("diamond", "bottom", 3, 4)
    assert plan.ok, plan.problems
    rows = [[tile for tile in plan.tiles if tile.row == row] for row in range(4)]
    assert [len(row) for row in rows] == [3, 2, 3, 2]
    # The bottom and top bands are trapezoids cut through their side points.
    assert all(tile.part and len(tile.outline) == 4 for tile in rows[0] + rows[3])
    whole = [tile for tile in plan.tiles if not tile.part]
    assert len(whole) == 5 and all(len(tile.outline) == 6 for tile in whole)
    w, h = plan.whole
    flat = 20.0
    for tile in whole:
        xs = sorted({round(u - tile.box[0], 6) for u, _v in tile.outline})
        assert xs == pytest.approx([0.0, (w - flat) / 2.0, (w + flat) / 2.0, w])
        assert tile.box[3] == pytest.approx(h)
    covered = _gaps_and_cover(plan)
    # The sides follow the tiles: the bands moved half a cell along stop short
    # of the wall's sides, so the wall is the tiles' box with notches.
    assert covered.area < plan.wall_w * plan.wall_h - 100.0
    for tile in rows[1] + rows[3]:
        assert tile.box[0] > 1.0 and tile.box[0] + tile.box[2] < plan.wall_w - 1.0
    assert rows[0][0].box[0] == 0.0 and rows[2][-1].box[0] + rows[2][-1].box[2] == pytest.approx(
        plan.wall_w
    )
    assert min(_flats(plan)) == pytest.approx(flat)
    assert all(tile.edge == "bottom" for tile in plan.tiles)
    sheet = rt._layout_words(plan)
    assert sheet.startswith("4 rows of diamonds, with 5 part tiles cut at the wall's edges.")


def test_a_wider_flat_makes_each_diamond_narrower() -> None:
    narrow = wall("diamond", "top", 3, 3)
    wide = wall("diamond", "top", 3, 3, point_flat_mm=30.0)
    assert narrow.ok and wide.ok
    assert wide.whole[0] < narrow.whole[0] and wide.whole[1] == narrow.whole[1]
    assert min(_flats(wide)) == pytest.approx(30.0)


def test_diamonds_are_refused_where_they_would_not_stand() -> None:
    assert "bottom or top edge" in wall("diamond", "left", 3, 3).problems[0]
    # A flat narrower than four coils is made as typed: clay rounds it, and
    # the potter is never told off for it (requested 2026-12-07).
    small = wall("diamond", "bottom", 3, 3, point_flat_mm=15.0)
    assert small.ok, small.problems
    assert min(_flats(small)) == pytest.approx(15.0)
    assert "at least two rows" in wall("diamond", "bottom", 3, 1).problems[0]
    squat = wall("diamond", "bottom", 2, 4, width=300.0, aspect=0.4)
    assert "too wide for their sides to stand" in squat.problems[0]
    crowded = wall("diamond", "bottom", 12, 3, width=300.0, point_flat_mm=24.0)
    assert "too narrow for the flat at their points" in crowded.problems[0]
    assert wall("diamond", "top", 3, 3, design="ledge").problems == (
        "Tall diamonds print in layers that run across the wall, so a groove along the back "
        "would have no clay under it. Wide diamonds can hang on a rail; choose Wide for a "
        "ledge, or the flat tile.",
    )


# ------------------------------------------------------------- the pieces


@pytest.mark.parametrize(
    ("shape", "edge", "columns", "rows"),
    [
        ("hexagon", "left", 3, 3),
        ("hexagon", "right", 2, 2),
        ("diamond", "bottom", 2, 3),
        ("diamond", "top", 3, 4),
    ],
)
def test_every_piece_steps_its_ends_within_the_lean_each_layer(
    shape: str, edge: str, columns: int, rows: int
) -> None:
    plan = wall(shape, edge, columns, rows)
    assert plan.ok, plan.problems
    free = 0.75 * st.lean_reach(plan.job)
    for tile in plan.tiles:
        mesh = rt.build_tile(plan, tile.row, tile.column)
        levels = len(np.unique(mesh.vertices[:, 2]))
        points = mesh.vertices.reshape(levels, -1, 3)
        z = points[:, 0, 2]
        for ends in (points[:, :, 0].min(axis=1), points[:, :, 0].max(axis=1)):
            per_layer = np.abs(np.diff(ends) / np.diff(z)) * plan.job.layer_mm
            assert per_layer.max() <= free + 1e-9, tile.name
        # The mesh is the piece's box: the coil's middle runs half a coil in.
        length, rise = st.print_size(tile.edge, tile.box)
        span = mesh.vertices.max(axis=0) - mesh.vertices.min(axis=0)
        assert span[0] + plan.job.coil_mm == pytest.approx(length, abs=1e-6)
        assert span[2] == pytest.approx(rise, abs=1e-6)


@pytest.mark.parametrize(
    ("shape", "edge", "columns", "rows", "pieces"),
    [
        ("hexagon", "left", 2, 2, ((1, 1), (0, 0))),
        ("diamond", "bottom", 2, 3, ((1, 0), (0, 1))),
    ],
)
def test_ends_land_on_the_outline_when_sliced(
    shape: str, edge: str, columns: int, rows: int, pieces: tuple
) -> None:
    # A missed corner half way up a hexagon or a diamond would put a ring's ends
    # off its outline, and its Weave out of line with its neighbours'.
    plan = wall(shape, edge, columns, rows, width=160.0, aspect=0.5)
    assert plan.ok, plan.problems
    half = plan.job.coil_mm / 2.0
    for row, column in pieces:
        tile = plan.tile_at(row, column)
        outline = shapely.Polygon(tile.outline).exterior
        left, bottom, width, height = tile.box
        checked = 0
        for layer in plan_layers(plan, row, column):
            face = layer
            upright = face.across_each_mm is not None
            across = face.across_each_mm if upright else np.full_like(face.along_mm, face.across_mm)
            us, vs = at_the_cut(tile, plan.job.layer_mm, across, face.along_mm)
            if upright:
                inside = bottom <= float(vs.mean()) <= bottom + height
            else:
                inside = left <= float(us[0]) <= left + width
            if not inside:
                # The slicer lays the last layer up to one layer past the top.
                continue
            order = us if upright else vs
            for end in (int(np.argmin(order)), int(np.argmax(order))):
                u, v = float(us[end]), float(vs[end])
                ends = ((u - half, v), (u + half, v)) if upright else ((u, v - half), (u, v + half))
                near = min(outline.distance(shapely.Point(*point)) for point in ends)
                assert near < 0.05, (tile.name, u, v, near)
                checked += 1
        assert checked > 20, tile.name


def plan_layers(plan: rt.WallPlan, row: int, column: int) -> list[Any]:
    faces = []
    for layer in sliced_tile(plan, row, column).layers:
        for ring in layer.rings:
            assert ring.wall is not None
            faces.append(ring.wall)
    return faces


def test_a_weave_runs_on_across_a_joint_between_hexagons() -> None:
    # Standing on their left edges, each ring's layer counted from the wall's
    # left edge runs on from one hexagon into the next.
    plan = wall("hexagon", "left", 2, 2, width=160.0)
    seen = []
    for column in (1, 2):
        for index, layer in enumerate(sliced_tile(plan, 1, column).layers):
            for ring in layer.rings:
                face = ring.wall
                seen.append(face.across_mm / plan.job.layer_mm - face.layer_offset - index)
    assert max(seen) - min(seen) < 1e-6


def test_every_hexagon_and_diamond_keeps_an_inch_clear_of_the_bed() -> None:
    # Standing on an upright side, a hexagon's longest layer is its height.
    long_hexagons = wall("hexagon", "left", 2, 3, width=600.0, aspect=1.275)
    assert any("an inch (25.4 mm)" in problem for problem in long_hexagons.problems)
    assert wall("hexagon", "left", 2, 3, width=600.0, aspect=1.1).ok
    wide_diamonds = wall("diamond", "bottom", 1, 3, width=370.0, aspect=1.0)
    assert any("370 mm long on the bed" in problem for problem in wide_diamonds.problems)


# --------------------------------------------------------- saved for real


REAL_WALLS = {
    "hexagons with a weave": (
        {
            "wall_width_mm": 160,
            "columns": 2,
            "rows": 2,
            "design": "flat",
            "shape": "hexagon",
            "stand_on": "left",
        },
        weave(2.0),
        "wall-hexagons-5-flat",
    ),
    "diamonds with a weave": (
        {
            "wall_width_mm": 160,
            "columns": 2,
            "rows": 3,
            "design": "flat",
            "shape": "diamond",
            "stand_on": "bottom",
        },
        weave(2.0),
        "wall-diamonds-5-flat",
    ),
}


@pytest.fixture(scope="module", params=list(REAL_WALLS))
def real_wall(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory):
    from clayline.webui.app import wall_tile_print_file

    job, pattern, folder = REAL_WALLS[request.param]
    asked = asked_with(pattern)
    studio = tw.Tessellations(print_file=wall_tile_print_file)
    payload = wall_payload(job, pattern, height=80.0)
    planned = studio.plan({**payload, "print": print_of(asked)})
    status = saved(studio, payload, asked, tmp_path_factory.mktemp("six"))
    return {"planned": planned, "status": status, "folder": folder}


def test_a_wall_saves_a_print_file_for_every_piece_and_its_clay_is_close(
    real_wall: dict[str, Any],
) -> None:
    planned, status = real_wall["planned"], real_wall["status"]
    assert planned["ok"] is True, planned["problems"]
    assert status["state"] == "finished", status
    assert planned["folder_name"] == real_wall["folder"]
    names = [name for row in planned["names"] for name in row]
    assert len(names) == len(planned["tiles"]) == 5
    assert status["print_files"]["made"] == 5 and status["print_files"]["without"] == []
    folder = Path(status["folder"])
    assert folder.name == real_wall["folder"]
    assert len(list(folder.glob("*.gcode"))) == 5 and len(list(folder.glob("*.obj"))) == 5
    sheet = (folder / status["sheet"]).read_text(encoding="utf-8")
    assert all(name in sheet for name in names) and "part tiles" in sheet
    clay, exact = planned["clay"], status["print_files"]["clay"]
    assert clay is not None and clay["tiles"] == exact["tiles"] == 5
    for key in ("volume_mm3", "wet_weight_g", "print_seconds"):
        assert clay[key] == pytest.approx(exact[key], rel=0.05), key
    for name in (name for row in planned["names"] for name in row):
        (gcode,) = folder.glob(f"*-{name}.gcode")
        stats = rt.print_stats(gcode.read_bytes())
        assert stats is not None
        tile = clay["per_tile"][name]
        for key in ("volume_mm3", "print_seconds"):
            assert tile[key] == pytest.approx(stats[key], rel=0.05), (name, key)


# --------------------------------------------------------------- the server


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


def test_the_server_lists_each_pieces_outline_and_keeps_the_flat_for_diamonds_only(
    client: TestClient,
) -> None:
    relief = loaded(client)
    for shape, edge, count in (("hexagon", "right", 5), ("diamond", "top", 5)):
        job = {
            "wall_width_mm": 160,
            "columns": 2,
            "rows": 2 if shape == "hexagon" else 3,
            "design": "flat",
            "shape": shape,
            "stand_on": edge,
        }
        surface = client.post(SURFACE, json={"relief_id": relief["relief_id"], "job": job}).json()
        assert surface["ok"] is True, surface
        assert len(surface["tiles"]) == count
        for tile in surface["tiles"]:
            outline = tile["outline_mm"]
            assert shapely.Polygon(outline).exterior.is_ccw
            assert tile["x_mm"] == pytest.approx(min(point[0] for point in outline))
    hexagons = {"shape": "hexagon", "stand_on": "left", "design": "flat", "point_flat_mm": 2}
    assert client.post(PLAN, json={"relief_id": relief["relief_id"], "job": hexagons}).json()["ok"]
    diamonds = {**hexagons, "shape": "diamond", "stand_on": "bottom", "rows": 4}
    planned = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": diamonds}).json()
    # The diamond's flat is the one sent, not put back: a 2 mm foot is refused
    # only because the tile would fall over on it.
    assert planned["problems"] == [
        "The tile r02c01 would tip over while it prints. Use fewer tiles across, or fewer rows."
    ]
    assert set(tw.defaults()["shapes"]) >= {"hexagon", "diamond"}


# ----------------------------------------------------------------- the page


def test_the_page_offers_hexagons_and_diamonds() -> None:
    out = _run(
        r"""
  await smallWall(2, 2);
  click('input[name="tessDesign"][value="cleat"]');
  await settle(1000);
  click('input[name="tessShape"][value="hexagon"]');
  await settle(1000);
  out.hexagon = {
    flat: shown("#tessPointFlatGroup"),
    asked: jobs().at(-1),
    rows: $("#tessRows").value,
    edges: $$('input[name="tessStandOn"]').map((radio) => [radio.value, radio.disabled]),
    designs: $$('input[name="tessDesign"]').map((radio) => [radio.value, radio.disabled]),
    edgeTitle: $('input[name="tessStandOn"][value="bottom"]').closest("label").title,
    outlines: $$("#tessWallGrid .tess-tile-name").map((name) => name.textContent),
  };
  click('input[name="tessShape"][value="diamond"]');
  await settle(1000);
  out.diamond = {
    flat: shown("#tessPointFlatGroup"),
    asked: jobs().at(-1),
    edges: $$('input[name="tessStandOn"]').map((radio) => [radio.value, radio.disabled]),
    outlines: $$("#tessWallGrid .tess-tile-name").map((name) => name.textContent),
  };
  type("#tessPointFlat", 22);
  await settle(1000);
  out.typed = jobs().at(-1).point_flat_mm;
  point("click", 53, 127);
  out.picked = $("#tessTilePlace").textContent;
"""
    )
    hexagon = out["hexagon"]
    assert hexagon["flat"] is False
    asked = hexagon["asked"]
    # A cleat chosen before stays (requested 2026-12-07); the left edge stays.
    assert asked["shape"] == "hexagon" and asked["design"] == "cleat"
    assert asked["stand_on"] == "left" and asked["rows"] == 2 and hexagon["rows"] == "2"
    assert hexagon["edges"] == [["left", False], ["bottom", True], ["right", False], ["top", True]]
    assert [disabled for _design, disabled in hexagon["designs"]] == [False, False, False, False]
    assert hexagon["edgeTitle"].startswith("Hexagons print standing on an upright side")
    assert hexagon["outlines"] == ["r01c01", "r01c02", "r02c01", "r02c02", "r02c03"]
    diamond = out["diamond"]
    assert diamond["flat"] is True
    asked = diamond["asked"]
    # Diamonds start about 1.4 times as tall as wide: three rows here.
    assert asked["shape"] == "diamond" and asked["stand_on"] == "bottom" and asked["rows"] == 3
    # The flat starts on auto: the narrowest that prints, four coils.
    assert asked["point_flat_mm"] is None
    assert diamond["edges"] == [["left", True], ["bottom", False], ["right", True], ["top", False]]
    assert diamond["outlines"] == ["r01c01", "r01c02", "r02c01", "r03c01", "r03c02"]
    assert out["typed"] == 22
    assert out["picked"].endswith("· part tile")
