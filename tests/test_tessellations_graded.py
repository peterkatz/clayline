"""Tile sizes in steps (requested 2026-12-07; docs/plan-shaped-tiles.md, step 5).

The potter places a point on the wall and a ring: the tile the point is on
stays whole, and tiles further out split into four smaller tiles, then four
again.  These tests follow section 9.4 of the plan: a wall with no point is
the wall it always was, the worked case comes out at 150 tiles, a sweep of
points, rings and sizes keeps every rule, and the names stay short enough
for Mesh Mode to open.
"""

from __future__ import annotations

import itertools
import json
import math
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from test_tessellations_api import EXPORT, PLAN, SURFACE, follow, loaded
from test_tessellations_page import _SOLIDS, _run
from test_tessellations_pins import leaning_relief

from clayline import graded_tiles as gt
from clayline import relief_tiles as rt
from clayline.webui import tessellations_work as tw
from clayline.webui.app import create_app


def starting_wall(**job: object) -> rt.WallPlan:
    """The starting wall, 600 wide and 300 tall in 6 x 3, a flat tile on its left edge."""

    asked = {"wall_width_mm": 600.0, "columns": 6, "rows": 3, "design": "flat"}
    asked.update(job)
    return rt.plan_wall(rt.blank_relief(0.5), rt.TileJob(**asked))  # type: ignore[arg-type]


def in_steps(point: tuple[float, float, float] = (0.5, 0.5, 200.0 / 600.0), **job: object):
    return starting_wall(tile_sizes="steps", grow_point=point, **job)


# ---------------------------------------------------- 1: no point, no change


def test_in_steps_with_no_point_is_the_wall_it_always_was() -> None:
    plain = rt.plan_wall(leaning_relief(), rt.TileJob(wall_width_mm=300.0, columns=2, rows=2))
    chosen = rt.plan_wall(
        leaning_relief(),
        rt.TileJob(wall_width_mm=300.0, columns=2, rows=2, tile_sizes="steps", sizes=3),
    )
    assert not rt.is_graded(chosen.job)
    assert chosen.tiles == ()
    assert json.dumps(rt.wall_facts(chosen), sort_keys=True) == json.dumps(
        rt.wall_facts(plain), sort_keys=True
    )
    tile, again = rt.build_tile(plain, 1, 0), rt.build_tile(chosen, 1, 0)
    assert rt.obj_text(tile, title="pin") == rt.obj_text(again, title="pin")
    look = rt.wall_look(plain)
    picture = rt.png_bytes(rt.shaded(look["surface"], look["cell"], look["lines"]))
    assert rt.tile_sheet_html(plain, look, picture) == rt.tile_sheet_html(chosen, look, picture)
    assert rt.file_stem(chosen) == rt.file_stem(plain)


def test_the_page_job_with_all_the_same_carries_no_point() -> None:
    job, problems = tw._job(
        {"tile_sizes": "same", "grow_point": [0.5, 0.5, 0.3], "sizes": 3, "design": "flat"}
    )
    assert problems == [] and job is not None
    assert job.grow_point is None and job.sizes is None
    # Every shape comes in steps (requested 2026-12-08).
    job, problems = tw._job({"shape": "hexagon", "tile_sizes": "steps", "grow_point": [0.5] * 3})
    assert problems == [] and job is not None
    assert job.tile_sizes == "steps" and job.grow_point == (0.5, 0.5, 0.5)


# ---------------------------------------------------- 2: the worked case


def test_the_worked_case_gives_150_tiles_in_three_sizes() -> None:
    plan = in_steps()
    assert plan.ok, plan.problems
    counts = {size: sum(1 for tile in plan.tiles if tile.size == size) for size in range(3)}
    assert counts == {0: 2, 1: 36, 2: 112}
    assert len(plan.tiles) == 150
    facts = rt.wall_facts(plan)
    assert facts["tiles"] == 150
    assert [each["count"] for each in facts["sizes"]] == [2, 36, 112]
    assert [each["tile_fired"] for each in facts["sizes"]] == [
        pytest.approx([97.5, 98.0]),
        pytest.approx([47.25, 47.5]),
        pytest.approx([22.125, 22.25]),
    ]
    # The next size, 9.6 mm tall, is too small for the 20 mm a layer needs.
    assert facts["sizes_most"] == 3
    assert gt._sizes_at(plan.job, plan.pitch_u, plan.pitch_v, plan.joint, 3)[1] < 20.0
    # The point is in the gap between r02c03 and r02c04: both are whole.
    whole = sorted(tile.name for tile in plan.tiles if tile.size == 0)
    assert whole == ["r02c03", "r02c04"]
    # Row 2: c02 and c05 in quarters, c01 and c06 in sixteenths.
    row = [tile for tile in plan.tiles if tile.row == 1]
    assert {tile.size for tile in row if tile.name.startswith("r02c02")} == {1}
    assert {tile.size for tile in row if tile.name.startswith("r02c01")} == {2}
    # Rows 1 and 3: c02 as three quarters and the far quarter in sixteenths.
    bottom = [tile.name for tile in plan.tiles if tile.name.startswith("r01c02")]
    assert bottom == [
        "r01c02-1-1",
        "r01c02-1-2",
        "r01c02-1-3",
        "r01c02-1-4",
        "r01c02-2",
        "r01c02-3",
        "r01c02-4",
    ]
    # Layers: the biggest tile, standing on its left edge, 97.5 mm up the print.
    assert facts["layers"] == 65
    assert facts["tile_sizes"] == "steps" and facts["grow_point"] == [0.5, 0.5, 1.0 / 3.0]


def test_the_point_tile_on_a_tie_is_the_lower_then_the_left() -> None:
    # Between r01c03, r01c04, r02c03 and r02c04, exactly at the corner they share.
    plan = in_steps(point=((2 * 100.5 + 99.0) / 600.0, (101.0 - 1.5) / 300.0, 0.05))
    assert plan.ok, plan.problems
    assert gt._point_tile(plan.job, 300.0, 99.5, plan.pitch_u, plan.pitch_v, plan.joint) == (0, 2)
    assert next(tile for tile in plan.tiles if tile.name == "r01c03").size == 0


# ---------------------------------------------------- 3: every rule, swept


def _lattice(plan: rt.WallPlan) -> tuple[np.ndarray, int]:
    """Each smallest cell of the wall, holding how many times its tile was split;
    every cell covered once, by a tile that is its cell shrunk by half a gap."""

    deepest = max(tile.size for tile in plan.tiles)
    fine = 2**deepest
    unit_u, unit_v = plan.pitch_u / fine, plan.pitch_v / fine
    covered = np.zeros((plan.job.rows * fine, plan.job.columns * fine), dtype=np.int32)
    depth = np.full_like(covered, -1)
    for tile in plan.tiles:
        left, bottom, width, height = tile.box
        span = fine >> tile.size
        x, y = left / unit_u, bottom / unit_v
        assert abs(x - round(x)) < 1e-6 and abs(y - round(y)) < 1e-6, tile.name
        # The tile is its cell, a whole number of smallest cells, less one gap.
        assert width + plan.joint == pytest.approx(span * unit_u)
        assert height + plan.joint == pytest.approx(span * unit_v)
        x, y = round(x), round(y)
        covered[y : y + span, x : x + span] += 1
        depth[y : y + span, x : x + span] = tile.size
    assert (covered == 1).all()
    return depth, fine


POINTS = [(0.5, 0.5), (0.0, 0.0), (1.0, 0.3), (0.13, 0.91), (0.497, 0.66)]
REACHES = [0.04, 0.2, 0.55, 2.0]
SIZES = [None, 1, 2, 3, 4]


@pytest.mark.parametrize(
    ("edge", "point", "reach", "sizes"),
    [
        (edge, point, reach, sizes)
        for edge, (point, reach, sizes) in zip(
            itertools.cycle(["left", "bottom", "top", "right"]),
            itertools.product(POINTS, REACHES, SIZES),
            strict=False,
        )
    ],
)
def test_every_wall_in_steps_keeps_every_rule(edge, point, reach, sizes) -> None:
    # A wall wide enough for four sizes along either edge: 1.2 m by 0.6 m in 4 x 2.
    job = rt.TileJob(
        wall_width_mm=1200.0,
        columns=4,
        rows=2,
        design="flat",
        stand_on=edge,
        tile_sizes="steps",
        grow_point=(*point, reach),
        sizes=sizes,
    )
    plan = rt.plan_wall(rt.blank_relief(0.5), job)
    if not plan.ok:
        # Only a size too small to print may stop a wall in steps.
        assert all("smallest tiles" in problem for problem in plan.problems), plan.problems
        assert sizes is not None
        return
    depth, fine = _lattice(plan)
    # No tile shares a side with one two sizes smaller.
    assert np.abs(np.diff(depth, axis=0)).max(initial=0) <= 1
    assert np.abs(np.diff(depth, axis=1)).max(initial=0) <= 1
    # The tile the point is on is whole.
    row, column = gt._point_tile(
        plan.job,
        point[0] * plan.wall_w,
        point[1] * plan.wall_h,
        plan.pitch_u,
        plan.pitch_v,
        plan.joint,
    )
    assert (depth[row * fine : (row + 1) * fine, column * fine : (column + 1) * fine] == 0).all()
    # Never more sizes than asked, or than print.
    most = gt.most_sizes(plan.job, plan.pitch_u, plan.pitch_v, plan.joint)
    assert depth.max() < (most if sizes is None else sizes)
    # Every tile prints: four coils along its layers, four layers up.
    for tile in plan.tiles:
        _left, _bottom, width, height = tile.box
        along, rise = (width, height) if edge in ("bottom", "top") else (height, width)
        assert along >= 4.0 * plan.job.coil_mm - 1e-9 and rise >= 4.0 * plan.job.layer_mm - 1e-9
    # Names are unique, carry their big tile, and sort beside it.
    names = [tile.name for tile in plan.tiles]
    assert len(set(names)) == len(names)
    for row_index in range(plan.job.rows):
        in_row = [tile for tile in plan.tiles if tile.row == row_index]
        assert [tile.column for tile in in_row] == list(range(len(in_row)))
        assert [tile.name for tile in in_row] == sorted(tile.name for tile in in_row)
        for tile in in_row:
            big, *splits = tile.name.split("-")
            left, bottom, _w, _h = tile.box
            assert big == f"r{row_index + 1:02d}c{math.floor(left / plan.pitch_u + 1e-9) + 1:02d}"
            assert math.floor(bottom / plan.pitch_v + 1e-9) == row_index
            assert len(splits) == tile.size and all(part in "1234" for part in splits)
    # A tile of this wall is built, standing on the wall's edge.
    smallest = min(plan.tiles, key=lambda tile: (tile.box[2], tile.name))
    mesh = rt.build_tile(plan, smallest.row, smallest.column)
    assert mesh.name == smallest.name and mesh.edge == edge


def test_a_typed_size_too_small_to_print_is_a_problem_in_plain_words() -> None:
    plan = in_steps(sizes=4)
    assert plan.problems == (
        "The smallest tiles would be 9.5 mm tall, too small to print with a 5 mm coil. "
        "Use fewer sizes or fewer rows.",
    )
    assert plan.tiles == ()


def test_more_than_ten_thousand_tiles_is_a_problem() -> None:
    plan = rt.plan_wall(
        rt.blank_relief(1.0),
        rt.TileJob(
            wall_width_mm=6000.0,
            columns=30,
            rows=30,
            design="flat",
            tile_sizes="steps",
            grow_point=(0.5, 0.5, 0.01),
            sizes=4,
        ),
    )
    assert plan.problems == (
        "This wall would have 57,333 tiles, at most 10,000. "
        "Use fewer sizes, or fewer tiles across or up.",
    )
    assert gt.MOST_TILES == tw.MOST_TILES


# ---------------------------------------------------- hangers


RAILS = [
    # The starting rail: only the biggest tiles are tall enough to hang.
    {"design": "cleat"},
    # A shorter rail, so both sizes hang, on either edge and on a ledge too.
    {"design": "cleat", "sizes": 2, "rail_height_mm": 20.0},
    {"design": "cleat", "sizes": 2, "rail_height_mm": 20.0, "stand_on": "right"},
    {"design": "ledge", "sizes": 2, "rail_height_mm": 20.0},
    # Shrinking clay: the rails are placed as fired, the tiles printed bigger.
    {"design": "cleat", "sizes": 2, "rail_height_mm": 20.0, "shrinkage_percent": 10.0},
]


@pytest.mark.parametrize("asked", RAILS)
def test_each_size_hangs_as_a_wall_of_only_that_size_would(asked: dict) -> None:
    """Requested 2026-12-07: each tile hangs on a short rail of its own, as
    wide as the tile and at its own height, and a tile too short for the
    hanger keeps the rule the rest of the wall uses.  A tile split k times is
    the same tile as on a wall all the same of 2^k times the rows and columns,
    so its back, its rail and whether it hangs at all must be that wall's."""

    from clayline import shaped_tiles as st
    from clayline import wall_clay

    plan = in_steps(**asked)
    assert plan.ok, plan.problems
    design = asked["design"]
    assert plan.job.design == design and plan.design_asked == design
    facts = rt.wall_facts(plan)
    rail = facts["rail"]
    assert "top_edges_fired" not in rail
    by_name = {tile.name: tile for tile in plan.tiles}
    assert len(plan.backs) == len(plan.rail_seats) == len(facts["sizes"])
    half = plan.job.coil_mm / 2.0
    alone_job = {key: value for key, value in asked.items() if key != "sizes"}
    for size, (back, seat) in enumerate(zip(plan.backs, plan.rail_seats, strict=True)):
        alone = starting_wall(columns=6 * 2**size, rows=3 * 2**size, **alone_job)
        assert (back is not None) == (alone.job.design == design), size
        assert facts["sizes"][size]["hung"] is (back is not None)
        tiles = [tile for tile in plan.tiles if tile.size == size]
        if back is None:
            assert seat is None and facts["sizes"][size]["rail_up_fired"] is None
            # A flat back, straight up the tile half a coil from the wall.
            mesh = st.build_piece(plan, tiles[0])
            np.testing.assert_allclose(mesh.vertices[:2, 1], half)
            continue
        np.testing.assert_allclose(back, alone.back, atol=1e-9)
        assert seat == pytest.approx(alone.rail_seat)
        assert facts["sizes"][size]["rail_up_fired"] == pytest.approx(alone.fired(seat))
        np.testing.assert_allclose(rt.hung_back(plan, size), rt.hung_back(alone), atol=1e-9)
        edges = rt.wall_facts(alone)["rail"]["top_edges_fired"]
        share = plan.pitch_v / 2**size
        for piece in rail["pieces"]:
            tile = by_name[piece["tile"]]
            if tile.size != size:
                continue
            left, bottom, width, _height = tile.box
            assert piece["top_edge_fired"] == pytest.approx(edges[round(bottom / share)])
            assert piece["left_fired"] == pytest.approx(plan.fired(left))
            assert piece["width_fired"] == pytest.approx(plan.fired(width))
        # The tile's file is built on its own size's back.
        mesh = st.build_piece(plan, tiles[0])
        np.testing.assert_allclose(mesh.vertices[: len(back), :2], back)
    hung = sorted(tile.name for tile in plan.tiles if plan.backs[tile.size] is not None)
    assert sorted(piece["tile"] for piece in rail["pieces"]) == hung
    # The clay is counted for every tile, each on its own back.
    counter = wall_clay.ClayCounter(plan, None, wall_clay.ClaySettings())
    rt.wall_numbers(plan, None, clay=counter)
    totals = counter.totals()
    assert totals is not None and totals["tiles"] == len(plan.tiles)


def test_tiles_too_short_for_the_cleat_are_flat_with_the_reason() -> None:
    plan = in_steps(design="cleat")
    assert plan.job.design == "cleat"
    assert plan.warnings == (
        "A cleat on this rail needs tiles at least 61 mm tall, so the 148 smaller tiles, "
        "47.5 and 22 mm tall, are flat for now. Fewer sizes, fewer rows or a shorter rail "
        "brings the cleat back on them.",
    )
    facts = rt.wall_facts(plan)
    assert [each["hung"] for each in facts["sizes"]] == [True, False, False]
    assert [piece["tile"] for piece in facts["rail"]["pieces"]] == ["r02c03", "r02c04"]
    look = rt.wall_look(plan)
    picture = rt.png_bytes(rt.shaded(look["surface"], look["cell"], look["lines"]))
    sheet = rt.tile_sheet_html(plan, look, picture)
    assert "Each tile hangs on a short rail of its own, as long as the tile is wide." in sheet
    assert "The 148 smaller tiles, 47.5 and 22 mm tall, have flat backs" in sheet
    assert "<tr><th>r02c03</th>" in sheet and "One rail carries a whole row" not in sheet
    # Too short even for the biggest tiles, the whole wall is flat, as a wall
    # all the same is.
    tall = in_steps(design="cleat", rail_height_mm=90.0)
    assert tall.job.design == "flat" and tall.design_asked == "cleat"
    assert tall.backs == () and "rail" not in rt.wall_facts(tall)
    assert tall.warnings[0].startswith("A cleat on this rail needs tiles at least 113 mm tall")


# ---------------------------------------------------- 6: names


def test_names_of_a_wall_in_steps_stay_within_120_bytes() -> None:
    long_name = "ä" * 200
    relief = rt.Relief(
        heights=np.zeros((4, 400)),
        aspect=0.01,  # 20 m wide and 200 mm tall
        depth_per_width=None,
        source="test",
        name=long_name,
    )
    plan = rt.plan_wall(
        relief,
        rt.TileJob(
            wall_width_mm=20_000.0,
            columns=100,
            rows=1,
            design="flat",
            stand_on="bottom",
            tile_sizes="steps",
            grow_point=(0.5, 0.5, 0.004),
            sizes=4,
        ),
    )
    assert plan.ok, plan.problems
    assert max(tile.size for tile in plan.tiles) == 3
    stem = rt.file_stem(plan)
    longest = max(len(f"{stem}-{tile.name}.gcode".encode()) for tile in plan.tiles)
    assert longest <= 120
    # A wall of rectangles keeps its stem as it was.
    plain = rt.plan_wall(relief, rt.TileJob(wall_width_mm=20_000.0, columns=100, rows=1))
    assert len(rt.file_stem(plain).encode()) == 104
    assert len(stem.encode()) == 98


# ---------------------------------------------------- the server and the save


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


def test_a_plan_in_steps_lists_every_tile_and_each_size(client: TestClient) -> None:
    relief = loaded(client)
    job = {
        "wall_width_mm": 600,
        "columns": 6,
        "rows": 3,
        "design": "cleat",
        "tile_sizes": "steps",
        "grow_point": [0.5, 0.5, 0.25],
    }
    answer = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": job}).json()
    assert answer["ok"] is True, answer["problems"]
    facts = answer["facts"]
    assert facts["design"] == facts["design_asked"] == "cleat"
    assert facts["tiles"] == len(answer["tiles"]) == sum(len(row) for row in answer["names"])
    assert sum(each["count"] for each in facts["sizes"]) == facts["tiles"]
    assert {tile["size"] for tile in answer["tiles"]} == set(range(len(facts["sizes"])))
    assert answer["folder_name"] == f"bump-rectangles-{facts['tiles']}-cleat"
    hung = sum(each["count"] for each in facts["sizes"] if each["hung"])
    assert 0 < hung < facts["tiles"]
    assert len(facts["rail"]["pieces"]) == hung
    assert any(" flat for now" in warning for warning in answer["warnings"])
    surface = client.post(SURFACE, json={"relief_id": relief["relief_id"], "job": job}).json()
    assert surface["ok"] is True and len(surface["tiles"]) == facts["tiles"]
    # Each size's own back, and a short rail behind each tile that hangs.
    assert len(surface["backs"]) == len(facts["sizes"])
    assert surface["back"] == surface["backs"][0]
    assert surface["rail"]["tops_mm"] == []
    assert len(surface["rail"]["pieces"]) == hung
    # A ring of no size is a problem; a broken point is refused.
    job["grow_point"] = [0.5, 0.5, 0]
    answer = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": job}).json()
    assert answer["problems"] == ["Give the dot a Reach of more than zero."]
    job["grow_point"] = [0.5, "middle"]
    refused = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": job})
    assert refused.status_code == 400


def test_a_wall_in_steps_saves_every_tile_with_its_sizes_on_the_sheet(
    client: TestClient, tmp_path: Path
) -> None:
    relief = loaded(client)
    job = {
        "wall_width_mm": 300,
        "columns": 2,
        "rows": 1,
        "design": "flat",
        "tile_sizes": "steps",
        "grow_point": [0.1, 0.5, 0.3],
        "sizes": 2,
    }
    planned = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": job}).json()
    assert planned["ok"] is True, planned["problems"]
    started = client.post(
        EXPORT, json={"relief_id": relief["relief_id"], "job": job, "folder": str(tmp_path)}
    ).json()
    status = follow(client, started["export_id"])
    assert status["state"] == "finished", status
    assert status["total"] == planned["facts"]["tiles"] == 5
    folder = Path(started["folder"])
    assert folder.name == "bump-rectangles-5-flat"
    names = sorted(path.name for path in folder.glob("*.obj"))
    assert names == [
        "bump-r01c01.obj",
        "bump-r01c02-1.obj",
        "bump-r01c02-2.obj",
        "bump-r01c02-3.obj",
        "bump-r01c02-4.obj",
    ]
    sheet = (folder / status["sheet"]).read_text()
    assert "1 tile, each fired" in sheet and "4 tiles, each fired" in sheet
    assert "is a quarter of the tile named before it" in sheet


def test_a_cleat_wall_in_steps_saves_with_a_rail_for_every_tile(
    client: TestClient, tmp_path: Path
) -> None:
    relief = loaded(client)
    job = {
        "wall_width_mm": 300,
        "columns": 2,
        "rows": 1,
        "design": "cleat",
        "rail_height_mm": 20,
        "shrinkage_percent": 10,
        "tile_sizes": "steps",
        "grow_point": [0.1, 0.5, 0.3],
        "sizes": 2,
    }
    planned = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": job}).json()
    assert planned["ok"] is True, planned["problems"]
    facts = planned["facts"]
    assert facts["design"] == "cleat" and [each["hung"] for each in facts["sizes"]] == [True, True]
    started = client.post(
        EXPORT, json={"relief_id": relief["relief_id"], "job": job, "folder": str(tmp_path)}
    ).json()
    status = follow(client, started["export_id"])
    assert status["state"] == "finished", status
    assert status["total"] == facts["tiles"] == 5
    folder = Path(started["folder"])
    assert folder.name == "bump-rectangles-5-cleat"
    assert len(list(folder.glob("*.obj"))) == 5
    sheet = (folder / status["sheet"]).read_text()
    assert "Each tile hangs on a short rail of its own, as long as the tile is wide." in sheet
    for piece in facts["rail"]["pieces"]:
        assert f"<tr><th>{piece['tile']}</th>" in sheet
    assert "One rail carries a whole row" not in sheet


_STEPS_SOLIDS = (
    r"""
const fs = require("node:fs");
const vm = require("node:vm");
globalThis.window = globalThis;
vm.runInThisContext(fs.readFileSync(process.argv[1], "utf8"), { filename: "tess-view3d.js" });
const view = window.claylineTessView3d;
const answers = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
"""
    + _SOLIDS[_SOLIDS.index("function weigh") : _SOLIDS.index("const seen = {};")]
    + r"""
const seen = {};
for (const [name, sent] of Object.entries(answers)) {
  const raw = Buffer.from(sent.heights, "base64");
  const grid = {
    columns: sent.columns, rows: sent.rows, width_mm: sent.width_mm, height_mm: sent.height_mm,
    depth_mm: sent.depth_mm,
    heights: new Float32Array(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.length)),
    joint: Uint8Array.from(Buffer.from(sent.joint, "base64")),
    tiles: sent.tiles, design: sent.design, back: sent.back, backs: sent.backs,
    coil_mm: sent.coil_mm, rail: sent.rail,
  };
  const whole = view.wallSolids(grid);
  seen[name] = {
    clay: weigh(whole.clay),
    wood: weigh(whole.wood),
    tiles: sent.tiles.map((tile) => (
      weigh(view.wallSolids({ ...grid, tiles: [tile], rail: null }).clay)
    )),
  };
}
process.stdout.write(JSON.stringify(seen));
"""
)


def test_the_3d_view_draws_each_size_on_its_own_back_and_rail(
    client: TestClient, tmp_path: Path
) -> None:
    """Each tile in steps is a closed solid on its own size's back, and each
    short rail a closed strip as long as its tile is wide (requested
    2026-12-07).  The face is flat, so a tile's clay is its box less its
    groove, the groove of its own size."""

    import itertools
    import subprocess

    from weave_page_rig import STATIC

    asks = {
        "both": {
            "design": "cleat",
            "sizes": 2,
            "rail_height_mm": 20.0,
            "stand_on": "right",
            "shrinkage_percent": 10,
        },
        "mixed": {"design": "ledge"},
    }
    answers = {}
    for name, asked in asks.items():
        job = {
            "wall_width_mm": 600,
            "columns": 6,
            "rows": 3,
            "tile_sizes": "steps",
            "grow_point": [0.5, 0.5, 1 / 3],
            **asked,
        }
        answer = client.post(SURFACE, json={"blank": {"height_mm": 300}, "job": job})
        assert answer.status_code == 200 and answer.json()["ok"] is True, answer.text
        answers[name] = answer.json()
    (tmp_path / "answers.json").write_text(json.dumps(answers))
    done = subprocess.run(
        [
            "node",
            "-e",
            _STEPS_SOLIDS,
            str(STATIC / "tess-view3d.js"),
            str(tmp_path / "answers.json"),
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    seen = json.loads(done.stdout)

    def hollow(points: list[list[float]]) -> float:
        return sum((u1 - u0) * (o0 + o1) / 2 for (u0, o0), (u1, o1) in itertools.pairwise(points))

    for name, answer in answers.items():
        drawn = seen[name]
        assert drawn["clay"]["open"] == 0 and drawn["clay"]["flat"] == 0, name
        cuts = [hollow(back) for back in answer["backs"]]
        for tile, solid in zip(answer["tiles"], drawn["tiles"], strict=True):
            assert solid["open"] == 0 and solid["flat"] == 0, (name, tile)
            box = tile["w_mm"] * tile["h_mm"] * answer["depth_mm"]
            expected = box - tile["w_mm"] * cuts[tile["size"]]
            assert solid["volume"] == pytest.approx(expected, rel=2e-3), (name, tile)
        rail = answer["rail"]
        section = rail["section"]
        corners = zip(section, section[1:] + section[:1], strict=True)
        end = abs(sum(u0 * o1 - u1 * o0 for (u0, o0), (u1, o1) in corners)) / 2
        wood = drawn["wood"]
        assert wood["open"] == 0 and wood["flat"] == 0
        long = sum(piece["width_mm"] for piece in rail["pieces"])
        assert wood["volume"] == pytest.approx(end * long, rel=1e-5)
    # Both sizes hang on the shorter rail; on the starting one only the two
    # biggest tiles do, and the rest have flat backs.
    assert len(answers["both"]["rail"]["pieces"]) == len(answers["both"]["tiles"])
    assert len(answers["mixed"]["rail"]["pieces"]) == 2
    assert [hollow(back) for back in answers["mixed"]["backs"][1:]] == [
        pytest.approx(0.0),
        pytest.approx(0.0),
    ]


# ---------------------------------------------------- the page


def test_the_page_places_the_point_and_drags_the_ring() -> None:
    out = _run(
        r"""
  await smallWall(4, 2, 600);
  const choices = () => $$('input[name="tessTileSizes"]')
    .map((radio) => [radio.value, radio.checked, radio.disabled]);
  out.before = {
    sizes: choices(),
    steps: shown("#tessStepsGroup"),
  };
  click('input[name="tessTileSizes"][value="steps"]');
  await settle(1000);
  out.chosen = {
    steps: shown("#tessStepsGroup"), hint: words("#tessStepsHint"), job: jobs().at(-1),
  };
  // A click on the wall places the point: the wall's box is 300 by 150 here.
  const grid = $("#tessWallGrid");
  const press = (kind, x, y) => grid.dispatchEvent(
    new PointerEvent(kind, { bubbles: true, clientX: x, clientY: y, pointerId: 1, button: 0 }),
  );
  press("pointerdown", 150, 75);
  press("pointerup", 150, 75);
  grid.dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: 150, clientY: 75 }));
  await settle(1000);
  out.placed = {
    point: jobs().at(-1).grow_point,
    selected: wall.state().selected,
    hint: words("#tessStepsHint"),
    tiles: wall.state().plan.facts.tiles,
    ring: Number($("#tessWallGrid .tess-grow-ring")?.getAttribute("r")),
    readout: words("#tessGridReadout"),
  };
  // Drag the ring's edge out from 100 px to 140 px across.
  press("pointerdown", 250, 75);
  press("pointermove", 270, 75);
  press("pointermove", 290, 75);
  press("pointerup", 290, 75);
  await settle(1000);
  out.ring = jobs().at(-1).grow_point;
  // Drag the dot to the left, then a drag put back with Escape.
  press("pointerdown", 150, 75);
  press("pointermove", 60, 40);
  press("pointerup", 60, 40);
  await settle(1000);
  out.moved = jobs().at(-1).grow_point;
  const asked = jobs().length;
  press("pointerdown", 60, 40);
  press("pointermove", 200, 100);
  grid.dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, key: "Escape" }));
  await settle(1000);
  out.escaped = { point: wall.state().job.grow_point, asked: jobs().length - asked };
  // A click away from the dot and the ring picks a tile.
  press("pointerdown", 295, 5);
  press("pointerup", 295, 5);
  point("click", 295, 5);
  out.picked = { selected: wall.state().selected, place: words("#tessTilePlace") };
  // All the same lets go of the point.
  click('input[name="tessTileSizes"][value="same"]');
  await settle(1000);
  out.same = jobs().at(-1);
  // Hexagons do not come in steps yet.
  click('input[name="tessShape"][value="hexagon"]');
  await settle(1000);
  out.hexagon = choices();
"""
    )
    assert out["before"] == {
        "sizes": [["same", True, False], ["steps", False, False], ["smooth", False, False]],
        "steps": False,
    }
    chosen = out["chosen"]
    assert chosen["steps"] is True
    assert chosen["hint"].startswith("Click the wall where the biggest tiles go.")
    assert chosen["job"]["tile_sizes"] == "steps" and chosen["job"]["grow_point"] is None
    placed = out["placed"]
    assert placed["point"] == [pytest.approx(0.5), pytest.approx(0.5), pytest.approx(1 / 3)]
    assert placed["selected"] is None
    assert placed["hint"].startswith("Drag the dot")
    assert placed["tiles"] > 8
    assert placed["ring"] == pytest.approx(200.0, abs=0.01)
    assert " in " in placed["readout"] and " sizes · " in placed["readout"]
    ring = out["ring"]
    assert ring[:2] == [pytest.approx(0.5), pytest.approx(0.5)]
    assert ring[2] == pytest.approx(140 / 300)
    moved = out["moved"]
    assert moved == [pytest.approx(60 / 300), pytest.approx(1 - 40 / 150), pytest.approx(140 / 300)]
    assert out["escaped"] == {"point": moved, "asked": 0}
    picked = out["picked"]
    assert picked["selected"]["name"].startswith("r02c04")
    assert picked["place"].startswith("row 2 of 2 · ")
    assert out["same"]["tile_sizes"] == "same" and out["same"]["grow_point"] is None
    # Hexagons change size smoothly and come in steps (requested 2026-12-08).
    assert out["hexagon"] == [
        ["same", True, False],
        ["steps", False, False],
        ["smooth", False, False],
    ]


def test_the_ring_always_stays_where_it_can_be_taken_hold_of_again() -> None:
    """The ring has no typed box yet, so a drag must never leave it where it
    can't be grabbed: wholly past the wall's corners, or inside the dot's own
    grip.  Moving the dot keeps the ring crossing the wall too.  A drag put
    back with Escape picks no tile when the button comes up."""

    out = _run(
        r"""
  await smallWall(4, 2, 600);
  click('input[name="tessTileSizes"][value="steps"]');
  await settle(1000);
  const grid = $("#tessWallGrid");
  const press = (kind, x, y) => grid.dispatchEvent(
    new PointerEvent(kind, { bubbles: true, clientX: x, clientY: y, pointerId: 1, button: 0 }),
  );
  const letGo = ([x, y]) => {
    press("pointerup", x, y);
    grid.dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: x, clientY: y }));
  };
  const drag = async (from, ...to) => {
    press("pointerdown", ...from);
    to.forEach((at) => press("pointermove", ...at));
    letGo(to.at(-1));
    await settle(1000);
    return wall.state().job.grow_point;
  };
  // The point in the middle: the wall's box is 300 by 150 here.
  press("pointerdown", 150, 75);
  letGo([150, 75]);
  await settle(1000);
  const [wide, tall] = wall.state().plan.facts.wall_fired;
  out.wall = [wide, tall];
  // Where the ring crosses the line from the point toward a place on the
  // wall, in the box's pixels.
  const onRing = (toward) => {
    const [across, up, reach] = wall.state().job.grow_point;
    const [x, y] = [across * wide, up * tall];
    const share = (reach * wide) / Math.hypot(toward[0] - x, toward[1] - y);
    const at = [x + share * (toward[0] - x), y + share * (toward[1] - y)];
    return [(at[0] / wide) * 300, (1 - at[1] / tall) * 150];
  };
  // Far past the wall's top right corner, then right into the dot.
  out.far = await drag(onRing([wide, tall]), [400, 0], [2000, -1500]);
  out.asked = jobs().at(-1).grow_point;
  out.tiny = await drag(onRing([wide, tall]), [152, 75]);
  // Still taken hold of just outside the dot, and dragged out again.
  out.again = await drag([168, 75], [180, 75], [190, 75]);
  // The dot to the bottom left corner, the ring out past the far corner,
  // and the dot back to the middle.
  out.corner = await drag([150, 75], [80, 120], [2, 148]);
  out.cornerFar = await drag(onRing([wide, tall]), [400, 0], [2000, -1500]);
  out.back = await drag([2, 148], [80, 100], [150, 75]);
  // A drag put back with Escape: letting go picks no tile.
  const asked = jobs().length;
  press("pointerdown", 150, 75);
  press("pointermove", 200, 100);
  grid.dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, key: "Escape" }));
  letGo([200, 100]);
  await settle(1000);
  out.escaped = {
    point: wall.state().job.grow_point,
    selected: wall.state().selected,
    asked: jobs().length - asked,
  };
"""
    )
    wide, tall = out["wall"]
    scale = 300 / wide  # the box's pixels for one of the wall's millimetres, across
    grip = 8 / scale  # how near the ring a press must start to take hold of it
    least = (10 + 8) / scale  # outside the dot's grip, and the ring's own
    far = math.hypot(wide / 2, tall / 2)
    assert out["far"][:2] == [pytest.approx(0.5), pytest.approx(0.5)]
    assert out["far"][2] * wide == pytest.approx(far - grip)
    assert out["asked"] == out["far"]
    assert out["tiny"][2] * wide == pytest.approx(least)
    assert out["again"][2] * wide == pytest.approx((190 - 150) / scale)
    corner = (2 / scale, (1 - 148 / 150) * tall)
    assert out["corner"] == [
        pytest.approx(corner[0] / wide),
        pytest.approx(corner[1] / tall),
        pytest.approx(out["again"][2]),
    ]
    reach = math.hypot(wide - corner[0], tall - corner[1]) - grip
    assert out["cornerFar"][2] * wide == pytest.approx(reach)
    # Back in the middle, the ring is pulled in to cross the wall again.
    assert out["back"][:2] == [pytest.approx(0.5), pytest.approx(0.5)]
    assert out["back"][2] * wide == pytest.approx(far - grip)
    assert out["escaped"] == {"point": out["back"], "selected": None, "asked": 0}


def test_the_page_lists_the_rails_a_size_at_a_time_and_says_why_some_are_flat() -> None:
    out = _run(
        r"""
  await smallWall(4, 2, 600);
  click('input[name="tessDesign"][value="cleat"]');
  await settle(1000);
  click('input[name="tessTileSizes"][value="steps"]');
  await settle(1000);
  const grid = $("#tessWallGrid");
  const press = (kind, x, y) => grid.dispatchEvent(
    new PointerEvent(kind, { bubbles: true, clientX: x, clientY: y, pointerId: 1, button: 0 }),
  );
  press("pointerdown", 150, 75);
  press("pointerup", 150, 75);
  grid.dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: 150, clientY: 75 }));
  await settle(1000);
  out.wall = {
    rails: $$("#tessRailList li").map((item) => item.textContent),
    hint: words("#tessRailHint"),
    designHint: words("#tessDesignHint"),
    why: shown("#tessDesignMadeFlat") ? words("#tessDesignMadeFlat") : null,
    facts: wall.state().plan.facts,
  };
  click("#tess3dTab");
  await settle(2000);
  out.grid = wall.state().grid;
"""
    )
    facts = out["wall"]["facts"]
    sizes = facts["sizes"]
    assert facts["design"] == "cleat" and len(sizes) > 1
    flat = [each for each in sizes if not each["hung"]]
    assert flat and len(flat) < len(sizes)
    rails = out["wall"]["rails"]
    assert len(rails) == len(sizes)
    for each, words in zip(sizes, rails, strict=True):
        assert words.startswith(f"{each['count']} tile")
        if each["hung"]:
            assert ": a rail " in words and words.endswith(" up the tile")
        else:
            assert words.endswith(": flat backs")
    assert out["wall"]["hint"].startswith("Each tile hangs on a short rail of its own")
    assert out["wall"]["designHint"].endswith(" Each tile hangs on a short rail of its own.")
    why = out["wall"]["why"]
    assert why == f"{sum(size['count'] for size in flat)} tiles will print without a groove."
    grid = out["grid"]
    assert grid is not None
    assert len(grid["backs"]) == len(sizes)
    assert len(grid["sizes"]) == facts["tiles"]
    assert len(grid["rail"]["pieces"]) == sum(each["count"] for each in sizes if each["hung"])


# ================================================== Smoothly (section 9.3)
#
# Tiles that change size smoothly (requested 2026-12-07): biggest at the
# point, smaller further out, each standing on one of its straight edges at
# its own angle.  The plan's figures were worked by hand; these tests hold
# the planner to them within their own estimates.

import shapely  # noqa: E402

from clayline import shaped_tiles as st  # noqa: E402
from clayline import smooth_tiles as sm  # noqa: E402


def smoothly(point=(0.5, 0.5, 0.25), **job: object) -> rt.WallPlan:
    return starting_wall(tile_sizes="smooth", grow_point=point, **job)


def worked_smooth(big: float, ring: float) -> st.ShapedPlan:
    """The plan's worked wall: 600 by 400 mm, 50 mm the smallest tile and its
    gap, the biggest ``big`` times that, the point in the middle."""

    job = rt.TileJob(
        wall_width_mm=600.0,
        columns=6,
        rows=4,
        design="flat",
        tile_sizes="smooth",
        grow_point=(0.5, 0.5, ring / 600.0),
        smallest_mm=47.0,
    )
    pitch = big * 50.0
    return sm.plan_smooth(
        job, wall_w=600.0, wall_h=400.0, pitch_u=pitch, pitch_v=pitch, joint=3.0, grow=1.0
    )


def test_smoothly_with_no_point_is_the_wall_it_always_was() -> None:
    plain = rt.plan_wall(leaning_relief(), rt.TileJob(wall_width_mm=300.0, columns=2, rows=2))
    chosen = rt.plan_wall(
        leaning_relief(),
        rt.TileJob(wall_width_mm=300.0, columns=2, rows=2, tile_sizes="smooth", smallest_mm=40.0),
    )
    assert not rt.is_smooth(chosen.job) and chosen.tiles == ()
    assert json.dumps(rt.wall_facts(chosen), sort_keys=True) == json.dumps(
        rt.wall_facts(plain), sort_keys=True
    )
    tile, again = rt.build_tile(plain, 1, 0), rt.build_tile(chosen, 1, 0)
    assert rt.obj_text(tile, title="pin") == rt.obj_text(again, title="pin")


def test_the_push_never_squeezes_a_tile_and_the_ring_is_where_it_was_let_go() -> None:
    plan = smoothly(point=(0.4, 0.6, 0.3))
    f = sm.field(
        plan.job,
        wall_w=plan.wall_w,
        wall_h=plan.wall_h,
        pitch_u=plan.pitch_u,
        pitch_v=plan.pitch_v,
        joint=plan.joint,
        grow=plan.grow,
    )
    # Half the biggest tile, with its gap, is the smallest pitch.
    assert f.pitch_u + plan.joint == pytest.approx(0.0 + f.pitch_u + plan.joint)
    assert f.big == pytest.approx(plan.pitch_u / (plan.tile_w / 2.0 + plan.joint))
    r = np.linspace(0.0, 3.0 * f.reach, 301)
    assert (sm.size_at(f, r) >= 1.0 - 1e-12).all()
    assert sm.size_at(f, np.array([0.0]))[0] == pytest.approx(f.big)
    # Pushed, a point on the field's reach lands on the ring as it was let go.
    u, v = sm.warp(f, np.array([f.px + f.reach]), np.array([f.py]))
    assert math.hypot(u[0] - f.px, v[0] - f.py) == pytest.approx(0.3 * plan.wall_w)
    # The point stays where it is, and the size around it is never under 1.
    u, v = sm.warp(f, np.array([f.px]), np.array([f.py]))
    assert (u[0], v[0]) == pytest.approx((f.px, f.py))
    pushed = np.hypot(*(np.array(sm.warp(f, f.px + r, np.full_like(r, f.py))) - [[f.px], [f.py]]))
    assert (pushed[1:] / r[1:] >= 1.0 - 1e-12).all()


def test_each_turn_is_a_quarter_turn_of_today_and_never_a_mirror() -> None:
    outline = np.array(((10.0, 20.0), (70.0, 22.0), (65.0, 100.0), (12.0, 90.0)))
    box = (10.0, 20.0, 60.0, 80.0)
    for edge, angle in (("top", 0.0), ("left", 90.0), ("bottom", 180.0), ("right", 270.0)):
        printed, _start, _bed = sm.in_print(outline, angle)
        along, rise = st.to_print(edge, box, outline[:, 0], outline[:, 1])
        assert np.array_equal(printed, np.column_stack((along, rise))), edge
        assert sm.edge_name(angle) == edge
    # The outward side of each edge turns to the right turn.
    assert sm.turn_angle((-1.0, 0.0)) == 90.0 and sm.turn_angle((0.0, -1.0)) == 180.0
    assert sm.turn_angle((1.0, 0.0)) == 270.0 and sm.turn_angle((0.0, 1.0)) == 0.0
    # Any other turn keeps the outline's area and turns it the other way round,
    # as a tile standing up does: a turn, not a mirror image.
    printed, _s, _b = sm.in_print(outline, 77.0)

    def area(p: np.ndarray) -> float:
        return float(np.dot(p[:, 0], np.roll(p[:, 1], -1)) - np.dot(np.roll(p[:, 0], -1), p[:, 1]))

    assert area(printed) == pytest.approx(-area(outline))


def test_the_worked_case_doubled_gives_77_tiles_from_95_down_to_55_mm() -> None:
    # Section 9.3: x2 with a 150 mm ring, 77 tiles, 95 mm at the point down to
    # 55 mm (1.7:1), every tile printing with no warning.  Sizes are a tile
    # and its gap, averaged both ways, whole tiles only.  Since 2026-12-08 the
    # sloping tops are printed level, and the wall says what that does to the
    # gaps (docs/plan-size-fields-and-outline-shapes.md, section 5).
    plan = worked_smooth(2.0, 150.0)
    assert plan.problems == ()
    assert [warning.split(" so ")[0] for warning in plan.warnings] == [
        "Smoothly leaves the layers a sloping top would cut out,"
    ]
    assert len(plan.tiles) == 77
    sizes = []
    for tile in plan.tiles:
        _left, _bottom, width, height = tile.box
        if not tile.part:
            sizes.append((width + height) / 2.0 + 3.0)
    assert max(sizes) == pytest.approx(95.0, abs=2.0)
    assert min(sizes) == pytest.approx(55.0, abs=3.0)
    assert max(sizes) / min(sizes) == pytest.approx(1.7, abs=0.06)


def test_two_and_a_half_times_prints_with_four_corners_short() -> None:
    # Section 9.3 estimated 77 tiles from 112 down to 56 mm (2:1), all
    # printing.  Run, the wall has 73 tiles from 112 down to 58 mm; four part
    # tiles that the wall's straight edge cuts at a slant are short at a
    # corner, and the wall says so.  Since 2026-12-08 every sloping top is
    # printed level, so they are 6.3 mm short, not 2.0, and the wall says how
    # much wider the gaps get.
    plan = worked_smooth(2.5, 131.0)
    assert plan.problems == ()
    assert len(plan.tiles) == 73
    sizes = [(t.box[2] + t.box[3]) / 2.0 + 3.0 for t in plan.tiles if not t.part]
    assert max(sizes) == pytest.approx(112.0, abs=1.0)
    assert min(sizes) == pytest.approx(58.0, abs=1.0)
    assert plan.warnings == (
        "The wall's straight edge cuts 4 part tiles at a slant their layers can't follow, so "
        "their tops are left level: each is up to 6.3 mm short at one corner. Moving the "
        "point keeps them whole.",
        "Smoothly leaves the layers a sloping top would cut out, so the gap above 52 tiles "
        "is up to 6.3 mm wider at one corner.",
    )


def test_three_times_the_size_near_the_point_changes_too_quickly() -> None:
    # Section 9.3: x3 with a 200 mm ring fails on the tiles just past the point.
    plan = worked_smooth(3.0, 200.0)
    assert plan.tiles == ()
    assert plan.problems == (
        "These tiles change size too quickly near the point. Make the Reach longer, "
        "or make the smallest tile bigger.",
    )


def _covers_the_wall(plan: rt.WallPlan) -> None:
    """Every tile within the wall, none overlapping another, and the tiles
    grown by half a gap leaving no hole: the joint is the only space."""

    shapes = [shapely.Polygon(tile.outline) for tile in plan.tiles]
    wall = shapely.box(0.0, 0.0, plan.wall_w, plan.wall_h)
    every = shapely.union_all(shapes)
    assert sum(shape.area for shape in shapes) == pytest.approx(every.area, rel=1e-9)
    assert every.difference(wall.buffer(1e-6, join_style="mitre")).area < 1e-6
    grown = shapely.union_all(
        [shape.buffer(plan.joint / 2.0 + 0.06, join_style="mitre") for shape in shapes]
    )
    assert wall.difference(grown).area < 1e-3
    # Two tiles never come nearer than the gap, less the hair a joined
    # tile's straightened side may move.
    tree = shapely.STRtree(shapes)
    for index, shape in enumerate(shapes):
        for other in tree.query(shape.buffer(plan.joint)):
            if other != index:
                assert shape.distance(shapes[other]) >= plan.joint - 0.16


SMOOTH_POINTS = [(0.5, 0.5, 0.25), (0.3, 0.6, 0.15), (0.5, 0.3, 0.4), (0.2, 0.5, 0.6)]


@pytest.mark.parametrize(("edge", "point"), list(itertools.product(rt.EDGES, SMOOTH_POINTS)))
def test_every_smooth_wall_keeps_every_rule(edge: str, point) -> None:
    plan = smoothly(point=point, stand_on=edge)
    assert plan.ok, plan.problems
    _covers_the_wall(plan)
    job, coil, layer = plan.job, plan.job.coil_mm, plan.job.layer_mm
    room = max(plan.joint / 2.0, coil / 4.0)
    names = [tile.name for tile in plan.tiles]
    assert len(set(names)) == len(names)
    for tile in plan.tiles:
        outline = np.asarray(tile.outline)
        shape = shapely.Polygon(outline)
        assert shape.is_valid and shape.exterior.is_ccw, tile.name
        convex = shape.convex_hull.area == pytest.approx(shape.area, rel=1e-9)
        if not tile.part:
            # A tile cut from one cell is convex.
            assert convex, tile.name
        standing = sm.stand(outline, job, plan.joint, bent=not convex)
        if tile.part and not isinstance(standing, sm.Standing):
            # A part tile the wall's edge cuts at a slant: its short top
            # layers are left out, and the wall says how much.
            standing = sm.stand(outline, job, plan.joint, bent=not convex, loose=True)
            assert isinstance(standing, sm.Standing), (tile.name, standing)
            assert standing.lost > room
            assert any("short at one corner" in warning for warning in plan.warnings)
        assert isinstance(standing, sm.Standing), (tile.name, standing)
        assert standing.angle == tile.angle and standing.edge == tile.edge
        printed, _start, _bed = sm.in_print(outline, tile.angle)
        # It stands on one of its own straight edges, at least four coils long.
        on_bed = np.flatnonzero(printed[:, 1] < 1e-6)
        assert len(on_bed) == 2
        assert np.ptp(printed[on_bed, 0]) >= 4.0 * coil - 1e-9
        # A whole tile's top slopes no further than the top rule allows:
        # what its layers shorter than four coils would leave out is no
        # taller than half a gap.  Every layer the sloping top cuts is left
        # out, so it prints to its top's lower end (requested 2026-12-08).
        if not tile.part:
            assert float(printed[:, 1].max()) - sm.top_cut(printed, 4.0 * coil) <= room + 1e-9
        assert standing.rise == pytest.approx(sm.level_top(printed, 4.0 * coil))
        assert standing.rise == pytest.approx(st.printed_rise(plan, tile))
        assert standing.rise >= 4.0 * layer - 1e-9
        # Every tile stays inside the printer's bed, less an inch.
        assert standing.length <= 381.0 - 25.4
        # And every tile the wall keeps can be drawn.
        assert len(rt.build_tile(plan, tile.row, tile.column).vertices), tile.name
    # Names: the grid's row and column, counted from the lowest row and the
    # leftmost column on the wall; a part tile joined to its neighbour takes
    # that neighbour's name, so the first row or column may be missing.
    numbers = [(int(name[1:3]), int(name[4:6])) for name in names]
    assert all(len(name) == 6 for name in names)
    assert min(row for row, _c in numbers) <= 2 and min(c for _r, c in numbers) <= 2


def test_a_smooth_wall_whose_bottom_row_all_joins_upward_is_named_from_row_one() -> None:
    # A wall 600 by 360 in 4 x 2: the bottom row of the pushed grid is all
    # thin part tiles, each joined into the tile above.  The rows are counted
    # from the first that holds a tile, so the sheet and the arrow keys find
    # r01 at the bottom.
    plan = rt.plan_wall(
        rt.blank_relief(0.6),
        rt.TileJob(
            wall_width_mm=600.0,
            columns=4,
            rows=2,
            design="flat",
            tile_sizes="smooth",
            grow_point=(0.5, 0.5, 1.0 / 3.0),
        ),
    )
    assert plan.ok, plan.problems
    rows = sorted({tile.row for tile in plan.tiles})
    assert rows == list(range(rt.tile_rows(plan)))
    assert all(tile.name.startswith(f"r{tile.row + 1:02d}c") for tile in plan.tiles)
    assert plan.tile_name(0, 0).startswith("r01c")
    low = min(tile.box[1] for tile in plan.tiles)
    assert min(tile.box[1] for tile in plan.tiles if tile.row == 0) == pytest.approx(low)


def test_the_smooth_planner_lays_level_bricks_and_one_failing_brick_never_stops_them() -> None:
    # Level bricks changing size smoothly (requested 2026-12-07): the planner
    # lays them as pairs of half-brick cells and says them as bricks.  Until
    # 2026-12-08 one failing brick stopped the wall, so on the starting wall
    # as 2:1 bricks only a ring dragged well out planned and the page kept
    # Smoothly to rectangles; now such a brick is built as its halves or its
    # thin course laid brick under brick (plan-size-fields, section 5).
    def planned(ring: float) -> st.ShapedPlan:
        job = rt.TileJob(
            wall_width_mm=600.0,
            columns=6,
            rows=6,
            design="flat",
            shape="brick",
            brick_kind="level",
            tile_sizes="smooth",
            grow_point=(0.5, 0.5, ring / 600.0),
        )
        pitch_u, pitch_v = 603.0 / 6, 303.0 / 6
        return sm.plan_smooth(
            job, wall_w=600.0, wall_h=300.0, pitch_u=pitch_u, pitch_v=pitch_v, joint=3.0, grow=1.0
        )

    out = planned(270.0)
    assert out.problems == () and len(out.tiles) > 40
    names = [tile.name for tile in out.tiles]
    assert len(set(names)) == len(names) and any(name.startswith("r01c") for name in names)
    assert sum(1 for tile in out.tiles if tile.part) < len(out.tiles)
    for ring in (150.0, 240.0, 300.0, 360.0, 420.0):
        assert planned(ring).problems == (), ring
    job = rt.TileJob(
        wall_width_mm=600.0,
        columns=6,
        rows=6,
        shape="brick",
        brick_kind="level",
        tile_sizes="smooth",
        grow_point=(0.5, 0.5, 0.3),
    )
    assert rt.is_smooth(job) and "brick" in rt.SMOOTH_SHAPES
    # Leaning bricks change size smoothly too (requested 2026-12-08).
    assert rt.is_smooth(rt.replace(job, brick_kind="leaning"))


def test_a_note_for_a_tile_at_its_own_angle_reads_back_and_turns_as_the_edges_do() -> None:
    from clayline import wall_pattern as wp

    frame = wp.WallTileFrame(-12.5, 230.25, 600.0, 300.0, 7.5, 5.0, angle=93.059, kind="loop")
    note = wp.frame_note(frame)
    assert note.startswith("clayline-wall-tile/3 loop 93.059 -12.5 230.25 ")
    # On the biggest wall the lengths give up places to fit, the turn never.
    huge = wp.WallTileFrame(
        -9_999.123, 99_999.456, 99_999.789, 99_999.321, 7.25, 5.5, angle=271.237, kind="uline"
    )
    assert " 271.237 " in wp.frame_note(huge) and len(wp.frame_note(huge)) <= 80
    again = wp.read_frame(f"# {note}\n".encode(), "wall-r01c01.obj")
    assert again is not None and again.angle == pytest.approx(93.059)
    assert (again.left, again.bottom, again.edge) == (-12.5, 230.25, "left")
    # At the quarter turns the turn is exactly the edge's own.
    along, rise = np.array([0.0, 40.0, 13.0]), np.array([0.0, 0.0, 22.0])
    box = (100.0, 50.0, 60.0, 80.0)
    for edge, angle in (("top", 0.0), ("left", 90.0), ("bottom", 180.0), ("right", 270.0)):
        tile = rt.Tile("r01c01", 0, 0, st._rectangle(100.0, 50.0, 160.0, 130.0), edge)
        placed = st.tile_wall_places(rt.replace(tile, angle=angle), along, rise)
        edged = wp.wall_places(edge, *box, along, rise)
        assert np.allclose(placed, edged, atol=1e-9), edge


def test_ring_ends_of_tiles_at_their_own_angle_land_on_their_outline_when_sliced() -> None:
    # Section 5's test for Smoothly: Mesh Mode reads each ring's place on the
    # wall from the tile's note, turned by the tile's own angle, so its ends
    # land on its outline within 0.05 mm, a whole tile and a part tile.
    from test_wall_pattern import at_the_cut, sliced_tile

    from clayline import wall_pattern as wp

    plan = smoothly()
    leaning = [t for t in plan.tiles if abs(t.angle - 90.0 * round(t.angle / 90.0)) > 2.0]
    picked = [next(t for t in leaning if not t.part), next(t for t in leaning if t.part)]
    half = plan.job.coil_mm / 2.0
    for tile in picked:
        mesh = rt.build_tile(plan, tile.row, tile.column)
        frame = wp.read_frame(rt.obj_text(mesh, title="blank").encode(), "blank.obj")
        assert frame is not None and frame.angle == pytest.approx(tile.angle, abs=1e-3)
        # An STL's header carries the same note.
        assert wp.read_frame(rt.stl_bytes(mesh, title="blank"), "blank.stl") == frame
        c, s = wp._turn(frame.angle)
        outline = shapely.Polygon(tile.outline).exterior
        top = st.printed_rise(plan, tile) - plan.job.coil_mm
        checked = 0
        for layer in sliced_tile(plan, tile.row, tile.column).layers:
            for ring in layer.rings:
                face = ring.wall
                assert face is not None and face.across_each_mm is not None
                cut_u, cut_v = at_the_cut(
                    tile, plan.job.layer_mm, face.across_each_mm, face.along_mm
                )
                u, v = cut_u - frame.left, cut_v - frame.bottom
                along, rise = u * c + v * s, u * s - v * c
                if float(rise.mean()) > top:
                    continue
                for end, way in ((int(np.argmin(along)), -1.0), (int(np.argmax(along)), 1.0)):
                    tip = shapely.Point(cut_u[end] + way * half * c, cut_v[end] + way * half * s)
                    assert outline.distance(tip) < 0.05, (tile.name, end)
                    checked += 1
        assert checked > 20, tile.name


def test_the_page_job_reads_smoothly_only_on_rectangles_and_its_smallest_only_then() -> None:
    sent = {"tile_sizes": "smooth", "grow_point": [0.5, 0.5, 0.3], "smallest_mm": 40}
    job, problems = tw._job(sent)
    assert problems == [] and job is not None
    assert (job.tile_sizes, job.smallest_mm) == ("smooth", 40.0)
    left, _ = tw._job({**sent, "smallest_mm": None})
    assert left is not None and left.smallest_mm is None
    _none, said = tw._job({**sent, "smallest_mm": 0})
    assert said == ["Smallest tile must be more than 0 mm."]
    same, _ = tw._job({**sent, "tile_sizes": "same"})
    assert same is not None and same.smallest_mm is None and same.grow_point is None
    steps, _ = tw._job({**sent, "tile_sizes": "steps"})
    assert steps is not None and steps.smallest_mm is None and steps.tile_sizes == "steps"
    scales, _ = tw._job({**sent, "shape": "fish_scale"})
    assert scales is not None and scales.tile_sizes == "same" and scales.smallest_mm is None


def test_names_of_a_smooth_wall_stay_within_120_bytes() -> None:
    relief = rt.Relief(
        heights=np.zeros((4, 400)),
        aspect=0.25,
        depth_per_width=None,
        source="test",
        name="ä" * 200,
    )
    job = rt.TileJob(
        wall_width_mm=2_400.0,
        columns=24,
        rows=6,
        design="flat",
        tile_sizes="smooth",
        grow_point=(0.5, 0.5, 0.1),
        smallest_mm=60.0,
    )
    plan = rt.plan_wall(relief, job)
    assert plan.ok, plan.problems
    stem = rt.file_stem(plan)
    assert max(len(f"{stem}-{tile.name}.gcode".encode()) for tile in plan.tiles) <= 120
    assert len(stem.encode()) == 98


@pytest.fixture(scope="module")
def saved_smooth(tmp_path_factory: pytest.TempPathFactory) -> dict:
    from test_wall_clay import asked_with, print_of, saved, wall_payload

    from clayline.webui.app import wall_tile_print_file

    asked = asked_with(None)
    studio = tw.Tessellations(print_file=wall_tile_print_file)
    job = {
        "wall_width_mm": 240.0,
        "columns": 2,
        "rows": 1,
        "design": "cleat",
        "tile_sizes": "smooth",
        "grow_point": [0.35, 0.6, 0.35],
    }
    payload = wall_payload(job, None, height=120.0)
    planned = studio.plan({**payload, "print": print_of(asked)})
    status = saved(studio, payload, asked, tmp_path_factory.mktemp("smooth"))
    return {"planned": planned, "status": status}


def test_a_smooth_wall_plans_every_tile_at_its_own_angle(saved_smooth: dict) -> None:
    planned = saved_smooth["planned"]
    assert planned["ok"] is True, planned["problems"]
    facts = planned["facts"]
    # A wall about one tile tall: every tile meets the wall's edge.
    assert facts["tiles"] == len(planned["tiles"]) == 8 and facts["parts"] == 8
    assert facts["tile_sizes"] == "smooth" and facts["smallest_asked"] is None
    assert facts["smallest_fired"] == pytest.approx(59.25)
    assert facts["smallest_least_fired"] == pytest.approx(20.0)
    assert facts["biggest_on_wall"]["tile"] == "r02c02"
    assert facts["smallest_on_wall"]["tile"] == "r03c04"
    # Each tile leans its own way, and each row of names counts from the lowest.
    angles = [tile["angle"] for tile in planned["tiles"]]
    assert sum(abs(a - 90.0 * round(a / 90.0)) > 1.0 for a in angles) == 2
    assert all(len(tile["size_fired"]) == 2 for tile in planned["tiles"])
    assert planned["names"] == [
        ["r01c02", "r01c03", "r01c04"],
        ["r02c01", "r02c02", "r02c03", "r02c04"],
        ["r03c04"],
    ]
    assert planned["folder_name"] == "wall-rectangles-8-cleat"
    # Only the tiles standing on an upright edge can hold a cleat's groove
    # level, each on a short rail of its own; the rest are flat, and the
    # warning under the tile design names the one and counts the other
    # (requested 2026-12-07).
    assert facts["design"] == facts["design_asked"] == "cleat"
    said = [warning for warning in planned["warnings"] if "upright" in warning]
    assert said == [
        "Only 3 of these tiles print standing on an upright edge with room for a cleat, so "
        "only they hang, each on a short rail of its own: r02c02, r02c03 and r02c04. The "
        "other 5 print standing on an edge that isn't upright on the wall, so their layers "
        "lean and the cleat's groove, laid alike in every layer, would not run level on them: "
        "they are flat for now, for magnets or "
        "adhesive. All the same or In steps keeps the cleat on every tile."
    ]
    rail = facts["rail"]
    assert rail["flat_tiles"] == 5 and "top_edges_fired" not in rail
    assert [piece["tile"] for piece in rail["pieces"]] == ["r02c04", "r02c03", "r02c02"]
    boxes = {tile["name"]: tile for tile in planned["tiles"]}
    for piece in rail["pieces"]:
        # Each rail is as long as its tile is wide, its top edge inside the tile.
        box = boxes[piece["tile"]]
        assert piece["left_fired"] == pytest.approx(box["x_mm"])
        assert piece["width_fired"] == pytest.approx(box["w_mm"])
        assert box["y_mm"] < piece["top_edge_fired"] < box["y_mm"] + box["h_mm"]


def test_a_smooth_wall_saves_a_print_file_for_every_tile_within_its_clay(
    saved_smooth: dict,
) -> None:
    from clayline import wall_pattern as wp

    planned, status = saved_smooth["planned"], saved_smooth["status"]
    assert status["state"] == "finished", status
    made = status["print_files"]
    assert made["made"] == 8 and made["without"] == []
    # Mesh Mode's final check warned on three tiles here until 2026-12-08:
    # their last layers ended well inside the layer below, so the end coil
    # crossed the tile's hollow middle over nothing.  Sloping tops are now
    # printed level, so none does (docs/plan-size-fields-and-outline-shapes.md,
    # section 5).
    assert made["warned"] == []
    folder = Path(status["folder"])
    assert folder.name == "wall-rectangles-8-cleat"
    assert len(list(folder.glob("*.gcode"))) == 8 and len(list(folder.glob("*.obj"))) == 8
    # Every tile file carries the note of a tile at its own angle, and two
    # of them lean off a quarter turn.
    turns = []
    for body in folder.glob("*.obj"):
        frame = wp.read_frame(body.read_bytes(), body.name)
        assert frame is not None and frame.angle is not None, body.name
        turns.append(frame.angle)
    assert sum(abs(a - 90.0 * round(a / 90.0)) > 1.0 for a in turns) == 2
    exact, clay = made["clay"], planned["clay"]
    assert clay is not None and clay["tiles"] == exact["tiles"] == 8
    for key in ("volume_mm3", "wet_weight_g", "print_seconds"):
        assert clay[key] == pytest.approx(exact[key], rel=0.05), key
    sheet = (folder / status["sheet"]).read_text(encoding="utf-8")
    assert "8 tiles that change size smoothly" in sheet and "8 part tiles" in sheet
    assert "Rows bend around the big tiles." in sheet and "r02c02" in sheet
    assert "The smallest tile, fired" in sheet
    # The bottom row starts one tile in from the wall's corner here, and the
    # sheet says so truly; each tile stands on one of its own edges, and none
    # of them is called a brick.
    assert planned["names"][0][0] == "r01c02"
    assert "so <b>r01c02</b> is the leftmost tile of the bottom row." in sheet
    assert "bottom left tile" not in sheet
    assert (
        "Each tile prints standing on one of its own straight edges, the one nearest its left "
        "side on the wall, so its layers lean a little its own way on the wall." in sheet
    )
    assert "brick" not in sheet
    turned = sorted(t["name"] for t in planned["tiles"] if t["edge"] != "left")
    for name in turned:
        assert f"<b>{name}</b>" in sheet.split("These stand on the edge nearest their", 1)[1]
    # Only the tiles that hang have a groove, each on a rail of its own.
    assert "Each tile that hangs has a groove along its back" in sheet
    assert "3 tiles hang, each on a short rail of its own, as long as the tile is wide." in sheet
    assert "The other 5 have flat backs, for magnets or adhesive." in sheet
    hanging = sheet.split("<h2>Hanging</h2>", 1)[1]
    assert hanging.count("<tr><th>r02c0") == 3
    # Every tile is its own size, so the sheet has a row for each, with the
    # edge it stands on and how far that edge leans.
    each = sheet.split("<h2>Each tile</h2>", 1)[1].split("</table>", 1)[0]
    assert each.count("<tr><th>") == len(planned["tiles"]) == 8
    for tile in planned["tiles"]:
        length, _rise = tile["size_fired"]
        assert f"<tr><th>{tile['name']}</th><td>{rt._length(length)} along its layers by " in each
    assert each.count("° off ") == 2


def _smooth_hung(design: str = "cleat", **more: object) -> rt.WallPlan:
    """The worked wall of tiles that change size smoothly (600 x 400, point in
    the middle, ring 150 mm) with a hanger."""

    job = rt.TileJob(
        wall_width_mm=600.0,
        columns=6,
        rows=4,
        design=design,
        tile_sizes="smooth",
        grow_point=(0.5, 0.5, 0.25),
        **more,  # type: ignore[arg-type]
    )
    relief = rt.Relief(
        heights=np.zeros((40, 60)), aspect=400 / 600, depth_per_width=None, source="test", name="w"
    )
    return rt.plan_wall(relief, job)


@pytest.mark.parametrize("edge", ["left", "right"])
def test_a_smooth_wall_hangs_each_upright_tile_on_a_rail_of_its_own(edge: str) -> None:
    """Each tile that stands to print on an upright edge with a band tall enough
    hangs on a short rail of its own; every other tile is flat, and the warning
    counts each kind (requested 2026-12-07)."""

    from clayline import shaped_hangers as sh

    plan = _smooth_hung(stand_on=edge)
    assert plan.ok, plan.problems
    assert plan.job.design == plan.design_asked == "cleat"
    hung = [tile for tile in plan.tiles if sh.groove_on_wall(plan.job, tile, plan.grow) is not None]
    assert [tile.name for tile in hung] == [f"r04c{column:02d}" for column in range(3, 10)]
    assert all(tile.angle in (90.0, 270.0) for tile in hung)
    (said,) = [warning for warning in plan.warnings if "upright" in warning]
    assert said.startswith(
        "Only 7 of these tiles print standing on an upright edge with room for a cleat, so "
        "only they hang, each on a short rail of its own: r04c03, r04c04, r04c05, r04c06 and "
        "3 more. Of the other 70, 60 print standing on an edge that isn't upright on the "
        "wall, so their layers lean and the cleat's groove, laid alike in every layer, would "
        "not run level on them; 10 stand upright but "
        "are too short for it on this rail, which needs at least 61 mm of height all the way "
        "across: they are flat for now"
    )
    facts = rt.wall_facts(plan)
    pieces = facts["rail"]["pieces"]
    assert sorted(piece["tile"] for piece in pieces) == sorted(tile.name for tile in hung)
    assert facts["rail"]["flat_tiles"] == 70
    # The tiles level with the point mirror each other, so their rails pair up.
    tops = sorted(round(piece["top_edge_fired"], 6) for piece in pieces)
    assert tops[0::2][:3] == tops[1::2][:3]
    flat = rt.replace(plan.job, design="flat")
    flat_plan = rt.plan_wall(plan.relief, flat)
    built = set()
    for tile, same in zip(plan.tiles, flat_plan.tiles, strict=True):
        assert tile.outline == same.outline
        if tile.name not in ("r04c03", "r04c06", "r03c06", "r05c06"):
            continue
        # Built with a groove on every layer, or with a flat back.
        grooved = st.build_piece(plan, tile).vertices
        plain = st.build_piece(flat_plan, same).vertices
        assert (len(grooved) > len(plain)) is (tile in hung), tile.name
        built.add(tile.name)
    assert built == {"r04c03", "r04c06", "r03c06", "r05c06"}


def test_a_smooth_wall_says_why_when_no_tile_can_hang() -> None:
    plan = _smooth_hung(rail_height_mm=90.0)
    assert plan.ok and plan.job.design == "flat" and plan.design_asked == "cleat"
    (said,) = [warning for warning in plan.warnings if "upright" in warning]
    assert said.startswith(
        "Only the 17 tiles that print standing on an upright edge can hold a cleat's groove "
        "level, and on this rail it needs at least "
    )
    assert said.endswith(
        "so these tiles are flat for now. Bigger tiles or a shorter rail brings the cleat "
        "back, and All the same or In steps keeps it on every tile."
    )
    assert "flat for now" in said and "rail" not in rt.wall_facts(plan)


def test_the_3d_view_of_a_smooth_wall_draws_each_rail_and_groove(saved_smooth: dict) -> None:
    from test_wall_clay import wall_payload

    studio = tw.Tessellations()
    job = {
        "wall_width_mm": 240.0,
        "columns": 2,
        "rows": 1,
        "design": "cleat",
        "tile_sizes": "smooth",
        "grow_point": [0.35, 0.6, 0.35],
    }
    answer = studio.surface(wall_payload(job, None, height=120.0))
    assert answer["ok"] is True, answer["problems"]
    rail = answer["rail"]
    assert rail["tops_mm"] == [] and len(rail["pieces"]) == 3
    hung = {"r02c02", "r02c03", "r02c04"}
    for tile in answer["tiles"]:
        back = tile["back_mm"]
        assert back[0] == pytest.approx([tile["y_mm"], 0.0], abs=1e-6)
        assert back[-1] == pytest.approx([tile["y_mm"] + tile["h_mm"], 0.0], abs=1e-6)
        assert (max(out for _up, out in back) > 0.0) is (tile["name"] in hung), tile["name"]
    tops = sorted(piece["top_mm"] for piece in rail["pieces"])
    planned = sorted(
        piece["top_edge_fired"] for piece in saved_smooth["planned"]["facts"]["rail"]["pieces"]
    )
    assert tops == pytest.approx(planned)


@pytest.mark.parametrize("edge", ["left", "right"])
def test_the_3d_view_draws_each_smooth_tiles_groove_where_its_print_file_lays_it(
    edge: str, tmp_path: Path
) -> None:
    """Each hung tile's groove is drawn where its print file lays it, round its
    own rail, and every flat tile is flat on the wall (requested 2026-12-07),
    on a tile standing on its left edge and on one standing on its right."""

    from test_tess_view3d_shaped_backs import _DRAW, _area, _groove_area, _groove_spots, _node
    from test_wall_clay import wall_payload
    from weave_page_rig import STATIC

    from clayline import shaped_hangers as sh

    studio = tw.Tessellations()
    job = {
        "wall_width_mm": 240.0,
        "columns": 2,
        "rows": 1,
        "design": "cleat",
        "tile_sizes": "smooth",
        "grow_point": [0.35, 0.6, 0.35],
        "stand_on": edge,
    }
    body = wall_payload(job, None, height=120.0)
    answer = studio.surface(body)
    assert answer["ok"] is True, answer["problems"]
    plan, _pattern = studio._wall(body)
    probes, wanted = _groove_spots(plan)
    for at, tile in enumerate(plan.tiles):
        if tile.angle in (90.0, 270.0):
            continue
        # A leaning tile is looked through up the middle of its outline: those
        # probes are laid for a tile on an upright edge.
        middle = shapely.Polygon(tile.outline).centroid.x
        cut = shapely.Polygon(tile.outline).intersection(
            shapely.LineString([(middle, -1.0), (middle, plan.wall_h + 1.0)])
        )
        low, high = (
            shapely.get_coordinates(cut)[:, 1].min(),
            shapely.get_coordinates(cut)[:, 1].max(),
        )
        inner = np.linspace(low + 0.2 * (high - low), high - 0.2 * (high - low), 9)
        probes[at] = [[plan.fired(middle), plan.fired(up), True] for up in inner]
    (tmp_path / "answers.json").write_text(json.dumps({"smooth": answer}))
    (tmp_path / "probes.json").write_text(json.dumps({"smooth": probes}))
    seen = _node(
        _DRAW,
        str(STATIC / "tess-view3d.js"),
        str(tmp_path / "answers.json"),
        str(tmp_path / "probes.json"),
    )["smooth"]
    depth = answer["depth_mm"]
    groove_depth = plan.job.rail_thickness_mm + plan.job.rail_clearance_mm
    # On a wall of rectangles, how far the rail's top edge is above the hook's tip.
    same, _pattern = studio._wall(wall_payload({**job, "tile_sizes": "same"}, None, height=120.0))
    hook_tip = rt.hung_back(same)[-2, 0]
    behind = rt.wall_facts(same)["rail"]["top_edges_fired"][0] - same.fired(hook_tip)
    tops = {
        piece["tile"]: piece["top_edge_fired"] for piece in rt.wall_facts(plan)["rail"]["pieces"]
    }
    angles = {}
    for at, (tile, solid) in enumerate(zip(answer["tiles"], seen["tiles"], strict=True)):
        label = tile["name"]
        assert wanted[at]["made"], label
        assert solid["open"] == 0 and solid["flat"] == 0 and solid["backward"] == 0, label
        removed = _groove_area(tile["back_mm"]) * tile["w_mm"] if wanted[at]["grooved"] else 0.0
        assert solid["volume"] == pytest.approx(
            _area(tile["outline_mm"]) * depth - removed, rel=1e-4
        ), label
        assert (label in tops) is wanted[at]["grooved"], label
        if plan.tiles[at].angle not in (90.0, 270.0):
            # A leaning tile is flat on the wall wherever the probes meet it
            # (they are laid for a tile on an upright edge).
            hit = [hits[0] for hits in solid["alone"]]
            assert len(hit) == 9 and max(hit) == pytest.approx(0.0, abs=1e-6), label
            assert not wanted[at]["grooved"], label
            continue
        nearest = wanted[at]["nearest"]
        assert [hits[0] for hits in solid["alone"]] == pytest.approx(nearest, abs=0.03), label
        if not wanted[at]["grooved"]:
            assert max(nearest) == pytest.approx(0.0, abs=1e-6), label
            continue
        angles[label] = plan.tiles[at].angle
        assert max(nearest) == pytest.approx(groove_depth, abs=1e-6), label
        # The groove's mouth in the print file ends at its hook's tip, never
        # turned upside down, and its own rail's top edge sits behind the hook
        # as far above that tip as on a wall of rectangles.
        ups = [up for (_x, up, _seen), out in zip(probes[at], nearest, strict=True) if out > 0.0]
        tip = plan.fired(sh.groove_on_wall(plan.job, plan.tiles[at], plan.grow)[-1, 0])
        assert max(ups) <= tip + 1e-6 < max(ups) + 1.5, label
        assert tops[label] - tip == pytest.approx(behind), label
    assert sorted(angles) == ["r02c02", "r02c03", "r02c04"]
    # Standing on its right edge where it can, a tile is built from its top down.
    assert 270.0 in angles.values() if edge == "right" else set(angles.values()) == {90.0}


# ---------------------------------------------------- the page, Smoothly and the point


_PRESS = r"""
  const grid = $("#tessWallGrid");
  const press = (kind, x, y, more = {}) => grid.dispatchEvent(
    new PointerEvent(kind, {
      bubbles: true, clientX: x, clientY: y, pointerId: 1, button: 0, ...more,
    }),
  );
  const letGo = (x, y) => {
    press("pointerup", x, y);
    grid.dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: x, clientY: y }));
  };
  const key = (name, more = {}) => grid.dispatchEvent(
    new KeyboardEvent("keydown", { bubbles: true, cancelable: true, key: name, ...more }),
  );
  const boxes = () => ["#tessPointAcross", "#tessPointUp", "#tessRing"].map((box) => $(box).value);
"""


def test_the_page_offers_smoothly_and_says_its_tiles_while_the_ring_moves() -> None:
    """Smoothly is the third choice beside All the same and In steps
    (requested 2026-12-07): its own hint and Smallest tile box, the ring
    where tiles are small again, the real tiles named on the wall, and while
    the ring moves the tiles worked out on the page with their readout."""

    out = _run(
        _PRESS
        + r"""
  await smallWall(4, 2, 600);
  click('input[name="tessTileSizes"][value="smooth"]');
  await settle(1000);
  out.chosen = {
    group: shown("#tessStepsGroup"),
    sizes: shown("#tessSizesField"),
    smallest: shown("#tessSmallestField"),
    hint: words("#tessStepsHint"),
    job: jobs().at(-1),
  };
  press("pointerdown", 150, 75);
  letGo(150, 75);
  await settle(3000);
  const plan = wall.state().plan;
  out.placed = {
    point: jobs().at(-1).grow_point,
    hint: words("#tessStepsHint"),
    readout: words("#tessGridReadout"),
    title: words("#tessPreviewTitle"),
    facts: plan.facts,
    tiles: plan.tiles.length,
    steps: $$("#tessWallGrid .tess-grow-step").length,
    ring: Number($("#tessWallGrid .tess-grow-ring")?.getAttribute("r")),
    boxes: boxes(),
    smallest: $("#tessSmallest").value,
  };
  // Drag the ring out from 100 px to 120 px: the readout follows the pointer.
  press("pointerdown", 250, 75);
  press("pointermove", 260, 75);
  press("pointermove", 270, 75);
  out.live = {
    readout: words("#tessGridReadout"),
    over: $("#tessGridReadout").classList.contains("is-over"),
    outlines: Boolean($("#tessWallGrid .tess-grow-live")),
    ringBox: $("#tessRing").value,
  };
  letGo(270, 75);
  await settle(3000);
  out.after = {
    point: jobs().at(-1).grow_point,
    readout: words("#tessGridReadout"),
    outlines: Boolean($("#tessWallGrid .tess-grow-live")),
  };
  // The tile card says a tile's own size, and the edge it stands on.
  const leaning = wall.state().plan.tiles.find(
    (tile) => Math.abs(tile.angle - 90 * Math.round(tile.angle / 90)) > 1,
  );
  const [wide, tall] = wall.state().plan.facts.wall_fired;
  point("click", (leaning.label_mm[0] / wide) * 300, (1 - leaning.label_mm[1] / tall) * 150);
  out.card = {
    name: words("#tessTileName"), place: words("#tessTilePlace"), edge: words("#tessTileEdge"),
  };
  // A smallest tile typed, then followed again.
  type("#tessSmallest", 60);
  await settle(3000);
  out.typed = { asked: jobs().at(-1).smallest_mm, fact: wall.state().plan.facts.smallest_fired };
  click("#tessSmallestFollow");
  await settle(3000);
  out.followed = jobs().at(-1).smallest_mm;
  // A shape that can't change size smoothly greys it, with the reason.
  click('input[name="tessShape"][value="fish_scale"]');
  await settle(1000);
  const smooth = $('input[name="tessTileSizes"][value="smooth"]');
  out.scales = {
    greyed: smooth.disabled, title: smooth.closest("label").title, job: jobs().at(-1),
  };
"""
    )
    chosen = out["chosen"]
    assert chosen["group"] is True and chosen["sizes"] is False and chosen["smallest"] is True
    assert chosen["hint"].startswith("Click the wall where the biggest tiles go.")
    assert "smaller little by little" in chosen["hint"]
    assert chosen["job"]["tile_sizes"] == "smooth" and chosen["job"]["smallest_mm"] is None
    placed = out["placed"]
    assert placed["point"] == [pytest.approx(0.5), pytest.approx(0.5), pytest.approx(1 / 3)]
    assert placed["hint"].startswith("Drag the dot") and "small again" in placed["hint"]
    facts = placed["facts"]
    assert facts["tile_sizes"] == "smooth" and placed["tiles"] == facts["tiles"] > 4
    assert placed["readout"].startswith("Biggest ")
    assert " · smallest on this wall " in placed["readout"]
    assert placed["readout"].endswith(f" · {facts['tiles']} tiles")
    assert placed["title"].endswith(f"{facts['tiles']} tiles changing size smoothly")
    # No dashed rings between sizes: the ring is where tiles are small again.
    assert placed["steps"] == 0 and placed["ring"] == pytest.approx(200.0, abs=0.01)
    wide, tall = facts["wall_fired"]
    assert [float(value) for value in placed["boxes"]] == [
        pytest.approx(wide / 2, abs=0.1),
        pytest.approx(tall / 2, abs=0.1),
        pytest.approx(wide / 3, abs=0.1),
    ]
    assert float(placed["smallest"]) == pytest.approx(facts["smallest_fired"], abs=0.1)
    live = out["live"]
    assert live["readout"].startswith("Biggest ") and live["readout"].endswith(" tiles")
    assert live["over"] is False and live["outlines"] is True
    # The ring's box follows the drag.
    assert float(live["ringBox"]) == pytest.approx(120 / 300 * wide, abs=0.1)
    after = out["after"]
    assert after["point"][2] == pytest.approx(120 / 300)
    assert after["readout"].startswith("Biggest ") and after["outlines"] is False
    card = out["card"]
    assert card["name"].startswith("Tile r") and " fired" in card["place"]
    assert card["edge"].endswith(" off upright on the wall.") or card["edge"].endswith(
        " off level on the wall."
    )
    assert out["typed"] == {"asked": 60, "fact": pytest.approx(60)}
    assert out["followed"] is None
    scales = out["scales"]
    assert scales["greyed"] is True
    assert scales["title"].endswith("Choose any other shape to use Smoothly.")
    assert scales["job"]["tile_sizes"] == "same" and scales["job"]["grow_point"] is None


def test_the_arrows_reach_every_row_a_smooth_wall_bends_into() -> None:
    """Rows of tiles that change size smoothly bend around the big tiles, so a
    wall has more rows of names than Up (section 9.3).  The card counts them,
    and the arrow keys step to the tile whose middle is nearest in their
    direction, up to the top row and back (section 9.1)."""

    out = _run(
        _PRESS
        + r"""
  await smallWall(4, 2, 600);
  click('input[name="tessTileSizes"][value="smooth"]');
  await settle(1000);
  press("pointerdown", 150, 75);
  letGo(150, 75);
  await settle(3000);
  const plan = wall.state().plan;
  const [wide, tall] = plan.facts.wall_fired;
  const middle = (tile) => tile.label_mm;
  const lowest = plan.tiles.filter((tile) => tile.row === 0)
    .sort((a, b) => middle(a)[0] - middle(b)[0])[0];
  point("click", (middle(lowest)[0] / wide) * 300, (1 - middle(lowest)[1] / tall) * 150);
  const rows = 1 + Math.max(...plan.tiles.map((tile) => tile.row));
  out.rows = { names: rows, up: plan.facts.rows };
  out.walk = [[wall.state().selected.name, words("#tessTilePlace")]];
  for (let turn = 0; turn < rows + 1; turn += 1) {
    key("ArrowUp");
    out.walk.push([wall.state().selected.name, words("#tessTilePlace")]);
  }
  out.across = [];
  for (let turn = 0; turn < 3; turn += 1) {
    key("ArrowRight");
    out.across.push(wall.state().selected.name);
  }
  out.middles = Object.fromEntries(plan.tiles.map((tile) => [tile.name, middle(tile)]));
"""
    )
    rows = out["rows"]
    assert rows["names"] > rows["up"], rows
    names = [name for name, _place in out["walk"]]
    places = [place for _name, place in out["walk"]]
    # Each card counts the rows of names, never Up.
    assert all(f" of {rows['names']} · " in place for place in places), places
    assert places[0].startswith("row 1 of ")
    # Up the wall, each step higher than the last, to the top row and no further.
    heights = [out["middles"][name][1] for name in names]
    assert all(b > a for a, b in itertools.pairwise(heights) if b != a)
    assert names[-1] == names[-2]
    # Rows past Up are reached, as the top of the wall is.
    reached = max(int(place.split(" ")[1]) for place in places)
    assert reached > rows["up"], places
    lefts = [out["middles"][name][0] for name in [names[-1], *out["across"]]]
    assert all(b >= a for a, b in itertools.pairwise(lefts))
    assert lefts[-1] > lefts[0]


def test_the_page_lists_each_rail_of_a_smooth_wall_and_says_why_the_rest_are_flat() -> None:
    """A cleat on a wall of tiles that change size smoothly: the line under the
    tile design says which tiles hang and why the rest are flat, and the rail
    list names each tile's own rail (requested 2026-12-07)."""

    out = _run(
        _PRESS
        + r"""
  await smallWall(4, 2, 600);
  click('input[name="tessTileSizes"][value="smooth"]');
  await settle(1000);
  press("pointerdown", 150, 75);
  letGo(150, 75);
  await settle(3000);
  click('input[name="tessDesign"][value="cleat"]');
  await settle(3000);
  const facts = wall.state().plan.facts;
  out.facts = { design: facts.design, rail: facts.rail || null, tiles: facts.tiles };
  out.note = { shown: shown("#tessDesignMadeFlat"), words: words("#tessDesignMadeFlat") };
  out.hint = words("#tessDesignHint");
  out.rails = {
    shown: shown("#tessRailSection"),
    hint: words("#tessRailHint"),
    items: $$("#tessRailList li").map((item) => item.textContent),
  };
"""
    )
    facts = out["facts"]
    assert facts["design"] == "cleat", out
    pieces = facts["rail"]["pieces"]
    flat = facts["rail"]["flat_tiles"]
    assert pieces and flat > 0 and len(pieces) + flat == facts["tiles"]
    assert out["hint"].endswith(
        " Only tiles standing on an upright edge hang, each on a short rail of its own."
    )
    assert "whole row" not in out["hint"]
    note = out["note"]
    assert note["shown"] is True
    assert note["words"] == f"{flat} tiles will print without a groove."
    rails = out["rails"]
    assert rails["shown"] is True
    assert rails["hint"].startswith("Each tile that hangs has a short rail of its own")
    assert len(rails["items"]) == len(pieces) + 1
    for item, piece in zip(rails["items"], pieces, strict=False):
        assert item.startswith(f"{piece['tile']}: a rail ") and " up the wall, " in item
    assert rails["items"][-1] == f"{flat} other tiles: flat backs"


def test_the_point_and_ring_can_be_typed_nudged_and_taken_away() -> None:
    """The point's place and the ring's reach have boxes holding what the drag
    holds (section 9.1).  A click on the dot chooses it: the arrow keys move
    it 5 mm, 25 mm with Shift, and Delete takes it away; picking a tile lets
    go of it.  A ring typed past the wall stays as typed."""

    out = _run(
        _PRESS
        + r"""
  await smallWall(4, 2, 600);
  click('input[name="tessTileSizes"][value="steps"]');
  await settle(1000);
  const [wide, tall] = wall.state().plan.facts.wall_fired;
  out.wall = [wide, tall];
  // A place typed with no point yet places one, with the starting ring.
  type("#tessPointAcross", 150);
  await settle(2000);
  out.across = { point: jobs().at(-1).grow_point, hint: words("#tessStepsHint"), boxes: boxes() };
  type("#tessPointUp", 9999);
  await settle(2000);
  out.up = jobs().at(-1).grow_point;
  type("#tessRing", 900);
  await settle(2000);
  out.ring = { point: jobs().at(-1).grow_point, box: $("#tessRing").value };
  type("#tessPointUp", 75);
  await settle(2000);
  // Moving the dot keeps a ring typed past the wall as it was typed.
  const dot = () => {
    const [across, up] = wall.state().job.grow_point;
    return [across * 300, (1 - up) * 150];
  };
  const [x0, y0] = dot();
  press("pointerdown", x0, y0);
  press("pointermove", x0 + 20, y0);
  letGo(x0 + 20, y0);
  await settle(2000);
  out.dragged = jobs().at(-1).grow_point;
  // A click on the dot chooses it; the arrows move it and Shift further.
  press("pointerdown", ...dot());
  letGo(...dot());
  out.chosen = $("#tessWallGrid .tess-grow-dot")?.getAttribute("class");
  const asked = jobs().length;
  key("ArrowRight");
  await settle(2000);
  out.right = {
    point: jobs().at(-1).grow_point, asked: jobs().length - asked, selected: wall.state().selected,
  };
  key("ArrowUp", { shiftKey: true });
  await settle(2000);
  out.up25 = jobs().at(-1).grow_point;
  // Picking a tile lets go of the dot: the arrows pick tiles again.
  point("click", 295, 5);
  out.picked = {
    selected: wall.state().selected,
    chosen: $("#tessWallGrid .tess-grow-dot")?.getAttribute("class"),
  };
  const before = jobs().length;
  key("ArrowLeft");
  await settle(1000);
  out.stepped = { selected: wall.state().selected, asked: jobs().length - before };
  // Chosen again, Delete takes the point away.
  press("pointerdown", ...dot());
  letGo(...dot());
  key("Delete");
  await settle(2000);
  out.deleted = {
    point: jobs().at(-1).grow_point,
    hint: words("#tessStepsHint"),
    boxes: boxes(),
    rings: $$("#tessWallGrid .tess-grow-ring").length,
  };
"""
    )
    wide, tall = out["wall"]
    across = out["across"]
    assert across["point"] == [pytest.approx(150 / wide), pytest.approx(0.5), pytest.approx(1 / 3)]
    assert across["hint"].startswith("Drag the dot")
    assert float(across["boxes"][1]) == pytest.approx(tall / 2, abs=0.1)
    assert float(across["boxes"][2]) == pytest.approx(wide / 3, abs=0.1)
    # A place past the wall's edge lands on the edge.
    assert out["up"][1] == pytest.approx(1.0)
    # A ring may reach past the wall when it is typed.
    assert out["ring"]["point"][2] == pytest.approx(900 / wide)
    assert float(out["ring"]["box"]) == pytest.approx(900)
    dragged = out["dragged"]
    assert dragged[0] == pytest.approx(150 / wide + 20 / 300)
    assert dragged[2] == pytest.approx(900 / wide)
    assert "is-chosen" in out["chosen"]
    right = out["right"]
    assert right["asked"] == 1 and right["selected"] is None
    assert right["point"][0] * wide == pytest.approx(dragged[0] * wide + 5)
    assert right["point"][1:] == [pytest.approx(dragged[1]), pytest.approx(dragged[2])]
    assert out["up25"][1] * tall == pytest.approx(right["point"][1] * tall + 25)
    picked = out["picked"]
    assert picked["selected"] is not None and "is-chosen" not in picked["chosen"]
    stepped = out["stepped"]
    assert stepped["asked"] == 0 and stepped["selected"] != picked["selected"]
    deleted = out["deleted"]
    assert deleted["point"] is None and deleted["hint"].startswith("Click the wall")
    assert deleted["boxes"] == ["", "", ""] and deleted["rings"] == 0


def test_the_ring_stays_where_it_can_be_taken_hold_of_when_the_wall_changes() -> None:
    """A ring dragged to the wall's far corner stays crossing the wall when
    its height is typed smaller, or another relief is loaded; one typed past
    the wall stays as typed (requested 2026-12-07)."""

    out = _run(
        _PRESS
        + r"""
  click("#tessBlankButton");
  await settle(1000);
  type("#tessColumns", 4);
  type("#tessRows", 2);
  click('input[name="tessTileSizes"][value="steps"]');
  await settle(1000);
  press("pointerdown", 150, 75);
  letGo(150, 75);
  await settle(2000);
  const wallNow = () => wall.state().plan.facts.wall_fired;
  const ringAt = () => {
    const [across, up, reach] = wall.state().job.grow_point;
    return [(across + reach) * 300, (1 - up) * 150];
  };
  // The ring dragged far past the top right corner, held at the corner.
  press("pointerdown", ...ringAt());
  press("pointermove", 400, 0);
  press("pointermove", 2000, -1500);
  letGo(2000, -1500);
  await settle(2000);
  out.before = { point: wall.state().job.grow_point, wall: wallNow() };
  type("#tessWallHeight", 120);
  await settle(2000);
  out.lower = {
    point: wall.state().job.grow_point, wall: wallNow(), asked: jobs().at(-1).grow_point,
  };
  // Typed past the wall, the ring stays when the wall changes.
  type("#tessRing", 2000);
  await settle(2000);
  type("#tessWallHeight", 100);
  await settle(2000);
  out.typed = { point: wall.state().job.grow_point, wall: wallNow() };
  // Another relief: a ring that crossed the wall still does.
  type("#tessRing", 100);
  await settle(2000);
  press("pointerdown", ...ringAt());
  press("pointermove", 400, 0);
  press("pointermove", 2000, -1500);
  letGo(2000, -1500);
  await settle(2000);
  out.beforeRelief = { point: wall.state().job.grow_point, wall: wallNow() };
  await choose("bump.obj", BUMP);
  await settle(2000);
  out.relief = { point: wall.state().job.grow_point, wall: wallNow() };
"""
    )

    def far(point: list[float], wall: list[float]) -> float:
        x, y = point[0] * wall[0], point[1] * wall[1]
        return max(math.hypot(x - cx, y - cy) for cx in (0, wall[0]) for cy in (0, wall[1]))

    before = out["before"]
    reach = before["point"][2] * before["wall"][0]
    corner = far(before["point"], before["wall"])
    # The handle stays eight screen pixels inside this 300-pixel-wide view.
    assert corner - reach == pytest.approx(8 * before["wall"][0] / 300)
    lower = out["lower"]
    assert lower["wall"][1] == pytest.approx(120)
    reach = lower["point"][2] * lower["wall"][0]
    assert far(lower["point"], lower["wall"]) - reach == pytest.approx(8 * lower["wall"][0] / 300)
    assert lower["asked"] == lower["point"]
    typed = out["typed"]
    assert typed["point"][2] * typed["wall"][0] == pytest.approx(2000)
    was = out["beforeRelief"]
    assert was["point"][2] * was["wall"][0] <= far(was["point"], was["wall"]) + 1e-6
    relief = out["relief"]
    assert relief["wall"] != was["wall"]
    assert relief["point"][2] * relief["wall"][0] <= far(relief["point"], relief["wall"]) + 1e-6


_LIVE = r"""
  out.cases = CASES.map((each) => wall.liveTiles(each.job, each.wall, each.sizes));
"""


def test_the_page_works_out_the_same_tiles_as_the_tile_maker() -> None:
    """The tiles the page draws while the point or the ring moves are the
    tile maker's own (section 9.4, test 4): in steps the same split, and
    smoothly the same pushed grid cut to the wall, before part tiles at its
    edges are joined and the gaps taken off."""

    cases = []
    for point, sizes, joint in (
        ((0.5, 0.5, 200 / 600), 3, 3.0),
        ((0.1, 0.8, 0.5), 3, 0.0),
        ((0.0, 0.0, 0.2), 2, 4.0),
        ((0.73, 0.31, 0.9), 4, 3.0),
    ):
        cases.append(
            {
                "job": {
                    "shape": "rectangle",
                    "tile_sizes": "steps",
                    "grow_point": list(point),
                    "columns": 6,
                    "rows": 3,
                    "joint_mm": joint,
                    "smallest_mm": None,
                },
                "wall": [600.0, 300.0],
                "sizes": sizes,
            }
        )
    # Level bricks in steps, on bricks long enough for three sizes.
    for point, sizes, joint in (
        ((0.5, 0.5, 0.3), 2, 3.0),
        ((0.1, 0.9, 0.4), 3, 3.0),
        ((1.0, 0.0, 0.15), 3, 0.0),
    ):
        cases.append(
            {
                "job": {
                    "shape": "brick",
                    "brick_kind": "level",
                    "tile_sizes": "steps",
                    "grow_point": list(point),
                    "columns": 4,
                    "rows": 6,
                    "joint_mm": joint,
                    "smallest_mm": None,
                },
                "wall": [1200.0, 600.0],
                "sizes": sizes,
            }
        )
    for point, smallest, joint in (
        ((0.5, 0.5, 0.25), None, 3.0),
        ((0.3, 0.6, 0.4), 40.0, 3.0),
        ((0.0, 1.0, 0.3), 30.0, 0.0),
    ):
        cases.append(
            {
                "job": {
                    "shape": "rectangle",
                    "tile_sizes": "smooth",
                    "grow_point": list(point),
                    "columns": 6,
                    "rows": 4,
                    "joint_mm": joint,
                    "smallest_mm": smallest,
                },
                "wall": [600.0, 400.0],
                "sizes": 1,
            }
        )
    out = _run(_LIVE, CASES=cases)
    for case, live in zip(cases, out["cases"], strict=True):
        job = case["job"]
        wide, tall = case["wall"]
        asked = rt.TileJob(
            wall_width_mm=wide,
            columns=job["columns"],
            rows=job["rows"],
            joint_mm=job["joint_mm"],
            design="flat",
            shape=job["shape"],
            tile_sizes=job["tile_sizes"],
            grow_point=tuple(job["grow_point"]),
            sizes=case["sizes"] if job["tile_sizes"] == "steps" else None,
            smallest_mm=job["smallest_mm"],
        )
        sizing = {
            "wall_w": wide,
            "wall_h": tall,
            "pitch_u": (wide + job["joint_mm"]) / job["columns"],
            "pitch_v": (tall + job["joint_mm"]) / job["rows"],
            "joint": job["joint_mm"],
        }
        if job["tile_sizes"] == "steps":
            if job["shape"] == "brick":
                depth = gt.brick_depths(asked, sizes=case["sizes"], **sizing)
                assert len(live["tiles"]) == len(gt.brick_leaves(depth, case["sizes"] - 1)), job
            else:
                depth, _point = gt.split_depths(asked, sizes=case["sizes"], **sizing)
                assert len(live["tiles"]) == len(gt.leaves(depth, case["sizes"] - 1)), job
            plan = rt.plan_wall(rt.blank_relief(tall / wide), asked)
            assert plan.ok, plan.problems
            mine = sorted(
                tuple(round(value, 6) for corner in outline for value in corner)
                for outline in live["tiles"]
            )
            theirs = sorted(
                tuple(round(value, 6) for corner in tile.outline for value in corner)
                for tile in plan.tiles
            )
            assert mine == theirs, job
        else:
            f = sm.field(asked, grow=1.0, **sizing)
            grid = sm._Grid(f, wide, tall, asked, job["joint_mm"])
            theirs = [shapely.Polygon(grid._on_wall(grid.quad(*key))) for key in sorted(grid.owner)]
            mine = [shapely.Polygon(outline) for outline in live["tiles"]]
            assert len(mine) == len(theirs), job
            # Each of the page's tiles is one of the tile maker's, corner for corner.
            for shape in mine:
                assert any(
                    shape.symmetric_difference(other).area < 1e-6
                    for other in theirs
                    if other.centroid.distance(shape.centroid) < 1.0
                ), job


# ---------------------------------------------------- level bricks in steps (section 9.2)


def bricks_in_steps(point=(0.5, 0.5, 200.0 / 600.0), **job: object) -> rt.WallPlan:
    """The starting wall cut into 2:1 bricks, 6 across and 6 up, in steps."""

    asked = {"rows": 6, "shape": "brick", "tile_sizes": "steps", "grow_point": point}
    asked.update(job)
    return starting_wall(**asked)


def _brick_raster(plan: rt.WallPlan) -> np.ndarray:
    """Each raster cell of a brick wall in steps (half a brick long and a course
    tall at the smallest size), holding how many times its brick was split;
    every cell covered once, by a brick that is its cell less one gap."""

    deepest = max(tile.size for tile in plan.tiles)
    unit_u = plan.pitch_u / 2 ** (deepest + 1)
    unit_v = plan.pitch_v / 2**deepest
    covered = np.zeros((plan.job.rows * 2**deepest, plan.job.columns * 2 ** (deepest + 1)), int)
    depth = np.full_like(covered, -1)
    for tile in plan.tiles:
        left, bottom, width, height = tile.box
        x, y = left / unit_u, bottom / unit_v
        # Its cell is the brick and one gap, at the wall's right side too.
        long = (width + plan.joint) / unit_u
        tall = (height + plan.joint) / unit_v
        for value in (x, y, long, tall):
            assert abs(value - round(value)) < 1e-6, tile.name
        x, y, long, tall = round(x), round(y), round(long), round(tall)
        whole = 2 ** (deepest + 1 - tile.size)
        assert tall == 2 ** (deepest - tile.size), tile.name
        # Whole, or a half brick, and only a half brick is a part tile.
        assert long in (whole, whole // 2), tile.name
        assert tile.part == (long == whole // 2), tile.name
        covered[y : y + tall, x : x + long] += 1
        depth[y : y + tall, x : x + long] = tile.size
    assert (covered == 1).all()
    return depth


def test_level_bricks_in_steps_on_the_starting_wall_come_in_two_sizes() -> None:
    """The plan's worked case: on the left edge the height runs out at the third
    size, and on the bottom edge the half bricks do."""

    for edge in ("left", "bottom"):
        plan = bricks_in_steps(stand_on=edge)
        assert plan.ok, plan.problems
        assert {tile.size for tile in plan.tiles} == {0, 1}
        assert gt.most_sizes(plan.job, plan.pitch_u, plan.pitch_v, plan.joint) == 2
        _brick_raster(plan)
    bottom = bricks_in_steps(stand_on="bottom", sizes=3)
    assert bottom.problems == (
        "The half bricks would be 9.5 mm long, too small to print with a 5 mm coil. "
        "Use fewer sizes or fewer tiles across.",
    )
    left = bricks_in_steps(stand_on="left", sizes=3)
    assert left.problems == (
        "The half bricks would be 9.5 mm tall, too small to print with a 5 mm coil. "
        "Use fewer sizes or fewer rows.",
    )
    # With no point, the wall of level bricks it always was.
    same = starting_wall(rows=6, shape="brick")
    unplaced = starting_wall(rows=6, shape="brick", tile_sizes="steps", grow_point=None)
    assert unplaced.tiles == same.tiles
    # Leaning bricks come in steps too, cut to fit where sizes meet
    # (requested 2026-12-08; tests/test_tessellations_steps_shapes.py).
    leaning = bricks_in_steps(brick_kind="leaning", stand_on="bottom")
    assert rt.is_graded(leaning.job) and leaning.ok, leaning.problems
    assert {0, 1} <= {tile.size for tile in leaning.tiles}


BRICK_POINTS = [(0.5, 0.5), (0.0, 0.0), (1.0, 0.3), (0.13, 0.91)]
BRICK_REACHES = [0.05, 0.2, 0.6, 2.0]


@pytest.mark.parametrize(
    ("edge", "point", "reach", "sizes"),
    [
        (edge, point, reach, sizes)
        for edge, (point, reach, sizes) in zip(
            itertools.cycle(["bottom", "left", "right", "top"]),
            itertools.product(BRICK_POINTS, BRICK_REACHES, [None, 2, 3]),
            strict=False,
        )
    ],
)
def test_every_brick_wall_in_steps_keeps_every_rule(edge, point, reach, sizes) -> None:
    # Bricks long enough for three sizes: 1.2 m by 0.6 m in 4 x 6.
    job = rt.TileJob(
        wall_width_mm=1200.0,
        columns=4,
        rows=6,
        design="flat",
        shape="brick",
        stand_on=edge,
        tile_sizes="steps",
        grow_point=(*point, reach),
        sizes=sizes,
    )
    plan = rt.plan_wall(rt.blank_relief(0.5), job)
    if not plan.ok:
        assert sizes is not None
        assert all(" bricks would be " in problem for problem in plan.problems), plan.problems
        return
    depth = _brick_raster(plan)
    # No brick shares a side with one two sizes smaller.
    assert np.abs(np.diff(depth, axis=0)).max(initial=0) <= 1
    assert np.abs(np.diff(depth, axis=1)).max(initial=0) <= 1
    # The brick the point is on is whole, and never more sizes than print.
    px, py = point[0] * plan.wall_w, point[1] * plan.wall_h
    nearest = min(
        (tile for tile in plan.tiles if tile.size == 0),
        key=lambda tile: math.hypot(
            max(tile.box[0] - px, 0.0, px - tile.box[0] - tile.box[2]),
            max(tile.box[1] - py, 0.0, py - tile.box[1] - tile.box[3]),
        ),
        default=None,
    )
    assert nearest is not None
    most = gt.most_sizes(plan.job, plan.pitch_u, plan.pitch_v, plan.joint)
    assert depth.max() < (most if sizes is None else sizes)
    for tile in plan.tiles:
        _left, _bottom, width, height = tile.box
        along, rise = (width, height) if edge in ("bottom", "top") else (height, width)
        assert along >= 4.0 * plan.job.coil_mm - 1e-9 and rise >= 4.0 * plan.job.layer_mm - 1e-9
    # Names are unique, carry their big brick, and sort beside it.
    names = [tile.name for tile in plan.tiles]
    assert len(set(names)) == len(names)
    for row_index in range(plan.job.rows):
        in_row = [tile for tile in plan.tiles if tile.row == row_index]
        assert [tile.column for tile in in_row] == list(range(len(in_row)))
        assert [tile.name for tile in in_row] == sorted(tile.name for tile in in_row)
        for tile in in_row:
            big, *splits = tile.name.split("-")
            assert big.startswith(f"r{row_index + 1:02d}c")
            assert len(splits) == tile.size and all(part in "12345" for part in splits)
            assert math.floor(tile.box[1] / plan.pitch_v + 1e-9) == row_index
    # A smallest half brick is built, standing on the wall's edge.
    smallest = min(plan.tiles, key=lambda tile: (tile.box[2] * tile.box[3], tile.name))
    mesh = rt.build_tile(plan, smallest.row, smallest.column)
    assert mesh.name == smallest.name and mesh.edge == edge


def test_a_brick_across_an_old_joint_takes_its_left_bricks_name() -> None:
    # Every brick of the bottom row split: its top course runs on across the
    # old joints, and only the wall's sides keep half bricks.
    plan = bricks_in_steps(point=(0.5, 1.0, 0.05), stand_on="bottom")
    assert plan.ok, plan.problems
    bottom = [tile for tile in plan.tiles if tile.row == 0]
    assert all(tile.size == 1 for tile in bottom)
    top_course = sorted(
        (tile for tile in bottom if tile.box[1] > 1.0), key=lambda tile: tile.box[0]
    )
    assert [tile.name for tile in top_course] == [
        "r01c01-3",
        "r01c01-4",
        "r01c01-5",
        "r01c02-4",
        "r01c02-5",
        "r01c03-4",
        "r01c03-5",
        "r01c04-4",
        "r01c04-5",
        "r01c05-4",
        "r01c05-5",
        "r01c06-4",
        "r01c06-5",
    ]
    assert [tile.part for tile in top_course] == [True] + [False] * 11 + [True]


def test_the_page_job_reads_in_steps_for_level_and_leaning_bricks() -> None:
    sent = {"shape": "brick", "tile_sizes": "steps", "grow_point": [0.5, 0.5, 0.3], "sizes": 2}
    level, problems = tw._job(sent)
    assert problems == [] and level is not None
    assert (level.tile_sizes, level.sizes) == ("steps", 2)
    # Leaning bricks come in steps too (requested 2026-12-08).
    leaning, _ = tw._job({**sent, "brick_kind": "leaning"})
    assert leaning is not None
    assert (leaning.tile_sizes, leaning.sizes) == ("steps", 2)


def test_a_brick_wall_in_steps_saves_every_brick_with_its_sizes_on_the_sheet(
    client: TestClient, tmp_path: Path
) -> None:
    relief = loaded(client)
    job = {
        "wall_width_mm": 400,
        "columns": 2,
        "rows": 2,
        "design": "cleat",
        "shape": "brick",
        "tile_sizes": "steps",
        "grow_point": [0.1, 0.5, 0.3],
        "sizes": 2,
    }
    planned = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": job}).json()
    assert planned["ok"] is True, planned["problems"]
    facts = planned["facts"]
    assert facts["tile_sizes"] == "steps" and facts["shape"] == "brick"
    assert [each["splits"] for each in facts["sizes"]] == [0, 1]
    assert facts["tiles"] == len(planned["tiles"]) == sum(len(row) for row in planned["names"])
    started = client.post(
        EXPORT, json={"relief_id": relief["relief_id"], "job": job, "folder": str(tmp_path)}
    ).json()
    status = follow(client, started["export_id"])
    assert status["state"] == "finished", status
    assert status["total"] == facts["tiles"]
    folder = Path(started["folder"])
    assert folder.name == f"bump-bricks-{facts['tiles']}-{facts['design']}"
    names = sorted(path.stem.removeprefix("bump-") for path in folder.glob("*.obj"))
    assert names == sorted(name for row in planned["names"] for name in row)
    assert any(name.endswith("-5") for name in names)
    sheet = (folder / status["sheet"]).read_text()
    assert "split into two courses of smaller bricks, 2 sizes in all" in sheet
    assert "A -5 brick runs on across the brick to its right." in sheet
    # Half bricks are said at their own length, on the sheet too.
    for each in facts["sizes"]:
        halves = [t for t in planned["tiles"] if t["size"] == each["splits"] and t["part"]]
        assert each["halves"] == len(halves)
        assert all(t["w_mm"] == pytest.approx(each["half_fired"][0]) for t in halves)
        assert all(t["h_mm"] == pytest.approx(each["half_fired"][1]) for t in halves)
        if halves:
            many = f"{len(halves)} half brick{'' if len(halves) == 1 else 's'}, each fired"
            assert many in sheet
        # Every size's whole bricks are said as bricks, never as tiles.
        whole = each["count"] - each["halves"]
        if whole:
            assert f"{whole} brick{'' if whole == 1 else 's'}, each fired" in sheet
    assert any(each["halves"] for each in facts["sizes"])
    assert "tiles, each fired" not in sheet and "tile, each fired" not in sheet


def test_the_page_offers_in_steps_for_level_bricks_and_says_what_each_brick_is() -> None:
    out = _run(
        _PRESS
        + r"""
  await smallWall(4, 4, 600);
  click('input[name="tessShape"][value="brick"]');
  await settle(1000);
  const choices = () => $$('input[name="tessTileSizes"]')
    .map((radio) => [radio.value, radio.checked, radio.disabled]);
  out.level = choices();
  click('input[name="tessTileSizes"][value="steps"]');
  await settle(1000);
  press("pointerdown", 150, 75);
  letGo(150, 75);
  await settle(3000);
  const plan = wall.state().plan;
  out.placed = { facts: plan.facts, readout: words("#tessGridReadout"), job: jobs().at(-1) };
  // While the ring moves the bricks are worked out on the page.
  const [across, up, reach] = wall.state().job.grow_point;
  press("pointerdown", (across + reach) * 300, (1 - up) * 150);
  press("pointermove", (across + reach) * 300 + 10, (1 - up) * 150);
  press("pointermove", (across + reach) * 300 + 20, (1 - up) * 150);
  out.live = {
    readout: words("#tessGridReadout"), outlines: Boolean($("#tessWallGrid .tess-grow-live")),
  };
  letGo((across + reach) * 300 + 20, (1 - up) * 150);
  await settle(3000);
  // The card says what each brick is.
  const [wide, tall] = wall.state().plan.facts.wall_fired;
  const cards = {};
  for (const tile of wall.state().plan.tiles) {
    point("click", (tile.label_mm[0] / wide) * 300, (1 - tile.label_mm[1] / tall) * 150);
    cards[tile.name] = words("#tessTilePlace");
  }
  out.cards = cards;
  out.tiles = wall.state().plan.tiles.map((tile) => [tile.name, tile.part]);
  // With a cleat, the rail list says half bricks at their own length.
  click('input[name="tessDesign"][value="cleat"]');
  await settle(3000);
  out.cleat = {
    sizes: wall.state().plan.facts.sizes,
    rails: $$("#tessRailList li").map((item) => item.textContent),
  };
  click('input[name="tessDesign"][value="flat"]');
  await settle(3000);
  // Leaning bricks keep In steps and the point (requested 2026-12-08).
  click('input[name="tessBrickKind"][value="leaning"]');
  await settle(1000);
  const steps = $('input[name="tessTileSizes"][value="steps"]');
  out.leaning = { choices: choices(), title: steps.closest("label").title, job: jobs().at(-1) };
"""
    )
    assert out["level"] == [
        ["same", True, False],
        ["steps", False, False],
        ["smooth", False, False],
    ]
    placed = out["placed"]
    facts = placed["facts"]
    assert facts["tile_sizes"] == "steps" and facts["shape"] == "brick"
    assert placed["job"]["shape"] == "brick" and placed["job"]["tile_sizes"] == "steps"
    assert " in " in placed["readout"] and " sizes · " in placed["readout"]
    live = out["live"]
    assert live["outlines"] is True and " sizes · " in live["readout"]
    for name, part in out["tiles"]:
        card = out["cards"][name]
        if "-" not in name:
            assert (" · a half brick" in card) if part else (" · a whole brick" in card), name
        elif part:
            assert " · a half brick cut from " in card, name
        elif name.endswith("-5"):
            assert " and the brick to its right" in card, name
        else:
            assert " · a brick cut from " in card, name
    cleat = out["cleat"]
    lines = []
    for each in cleat["sizes"]:
        whole = each["count"] - each["halves"]
        lines += [f"{whole} brick"] if whole and each["halves"] else []
        lines += [f"{each['count']} brick"] if not each["halves"] else []
        lines += [f"{each['halves']} half brick"] if each["halves"] else []
    assert [line[: len(start)] for line, start in zip(cleat["rails"], lines, strict=True)] == lines
    halved = [each for each in cleat["sizes"] if each["halves"]]
    assert halved, cleat
    for each in halved:
        wide = math.floor(each["half_fired"][0] + 0.5)
        start = f"{each['halves']} half bricks {wide} \u00d7 "
        assert any(line.startswith(start) for line in cleat["rails"]), cleat["rails"]
    leaning = out["leaning"]
    # Leaning bricks come in steps too, cut to fit where sizes meet, and
    # keep the point (requested 2026-12-08).
    assert leaning["choices"] == [
        ["same", False, False],
        ["steps", True, False],
        ["smooth", False, False],
    ]
    assert leaning["title"] == ""
    assert leaning["job"]["tile_sizes"] == "steps" and leaning["job"]["grow_point"] is not None
