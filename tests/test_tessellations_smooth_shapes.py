"""Smoothly on more tile shapes, and level tops (requested 2026-12-08;
docs/plan-size-fields-and-outline-shapes.md, section 5).

Level tops: a tile that changes size smoothly and whose top edge is not
parallel to the bed leaves out every layer that top edge cuts, so its top is
level at the edge's lower end and nothing is printed over the hollow of the
layer below.  The top rule still bounds how far a top may slope, and the wall
and the sheet say how much wider the gap gets at one corner.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import shapely

from clayline import relief_tiles as rt
from clayline import shaped_tiles as st
from clayline import smooth_tiles as sm
from clayline.webui import tessellations_work as tw

# The page's starting wall, 600 x 300 in 6 x 3, with the point in the middle
# and the ring a third of the wall's width out, as the page places them.
START = {
    "wall_width_mm": 600.0,
    "columns": 6,
    "rows": 3,
    "design": "cleat",
    "tile_sizes": "smooth",
    "grow_point": (0.5, 0.5, 1.0 / 3.0),
}


def start_wall(**job: object) -> rt.WallPlan:
    asked = {**START, **job}
    return rt.plan_wall(rt.blank_relief(0.5), rt.TileJob(**asked))  # type: ignore[arg-type]


def printed_outline(tile: rt.Tile) -> np.ndarray:
    points = np.asarray(tile.outline, dtype=np.float64)
    printed, _start, _bed = sm.in_print(points, float(tile.angle))
    return printed


def facing_up(printed: np.ndarray) -> list[tuple[np.ndarray, np.ndarray]]:
    """The edges of an outline as it prints that are nearer level than upright
    and face up, other than the bed."""

    area = float(np.dot(printed[:, 0], np.roll(printed[:, 1], -1)))
    area -= float(np.dot(np.roll(printed[:, 0], -1), printed[:, 1]))
    sense = 1.0 if area > 0.0 else -1.0
    found = []
    for a, b in zip(printed, np.roll(printed, -1, axis=0), strict=True):
        span = math.hypot(*(b - a))
        if span < 1e-9 or max(a[1], b[1]) < 1e-6:
            continue
        if sense * -(b[0] - a[0]) / span >= math.cos(math.radians(45.0)):
            found.append((a, b))
    return found


# ------------------------------------------------------------- level tops


@pytest.mark.parametrize("edge", ["left", "bottom"])
@pytest.mark.parametrize("point", [(0.5, 0.5, 1.0 / 3.0), (0.5, 0.3, 0.4), (0.3, 0.6, 0.15)])
def test_every_layer_a_sloping_top_cuts_is_left_out(edge: str, point: tuple) -> None:
    plan = start_wall(stand_on=edge, design="flat", grow_point=point)
    assert plan.ok, plan.problems
    job = plan.job
    reach = st.lean_reach(job)
    sloped = 0
    for tile in plan.tiles:
        printed = printed_outline(tile)
        kept = st.printed_rise(plan, tile)
        whole = float(printed[:, 1].max())
        # No edge facing up starts below the top that prints.
        tops = facing_up(printed)
        assert all(min(a[1], b[1]) >= kept - 1e-9 for a, b in tops), tile.name
        if whole - kept > 0.05:
            sloped += 1
        # Below it, each layer is bounded by the tile's sides alone, so its
        # ends step from the layer below by no more than a layer can lean.
        levels = np.arange(job.layer_mm, kept + 1e-9, job.layer_mm)
        low, high = st.chords(printed, levels)
        assert np.all(np.abs(np.diff(low)) <= reach + 1e-6), tile.name
        assert np.all(np.abs(np.diff(high)) <= reach + 1e-6), tile.name
        # The top rule still bounds how far a whole tile's top slopes, and so
        # how much a level top leaves out: at most the tile's length times
        # the rule's room over four coils.  Only a part tile the wall's
        # straight edge cuts at a slant may leave out more, and the wall says
        # how much.
        room = max(plan.joint / 2.0, job.coil_mm / 4.0)
        if not tile.part:
            assert whole - sm.top_cut(printed, 4.0 * job.coil_mm) <= room + 1e-9
        convex = shapely.Polygon(tile.outline).convex_hull.area == pytest.approx(
            shapely.Polygon(tile.outline).area, rel=1e-9
        )
        standing = sm.stand(np.asarray(tile.outline), job, plan.joint, bent=not convex)
        if isinstance(standing, sm.Standing):
            assert whole - kept <= float(printed[:, 0].max()) * room / (4.0 * job.coil_mm) + 1e-9
        else:
            assert tile.part, tile.name
            said = next(w for w in plan.warnings if w.startswith("The wall's straight edge"))
            most = float(said.split("each is up to ")[1].split(" mm")[0])
            assert (whole - kept) / plan.grow <= most + 0.05
    assert sloped > len(plan.tiles) // 3


def test_the_wall_and_the_sheet_say_how_much_wider_the_gap_gets() -> None:
    plan = start_wall()
    assert plan.ok, plan.problems
    lost = []
    for tile in plan.tiles:
        printed = printed_outline(tile)
        tops = facing_up(printed)
        whole = float(printed[:, 1].max())
        lowest = min([whole, *(min(a[1], b[1]) for a, b in tops)])
        lowest = min(lowest, sm.top_cut(printed, 4.0 * plan.job.coil_mm))
        lost.append(whole - lowest)
    found = [value for value in lost if value > 0.05]
    said = (
        "Smoothly leaves the layers a sloping top would cut out, so the gap above "
        f"{len(found)} tiles is up to {max(found) / plan.grow:.1f} mm wider at one corner."
    )
    assert said in plan.warnings
    assert sm.level_tops(plan) == pytest.approx(lost)
    look = rt.wall_look(plan, max_cells=20_000)
    picture = rt.png_bytes(rt.shaded(look["surface"], look["cell"], look["lines"]))
    assert f"<li>{said}</li>" in rt.tile_sheet_html(plan, look, picture)
    # Fired, the figure is smaller by the clay's shrinkage.
    shrunk = start_wall(shrinkage_percent=12.0)
    assert any(
        f"is up to {max(sm.level_tops(shrunk)) * 0.88:.1f} mm wider" in warning
        for warning in shrunk.warnings
    )


def test_a_wall_of_rectangles_all_the_same_or_in_steps_keeps_its_tops() -> None:
    for asked in ({"tile_sizes": "same"}, {"tile_sizes": "steps"}):
        plan = start_wall(**asked)
        assert plan.ok and not any("sloping top" in w for w in plan.warnings)


@pytest.fixture(scope="module", params=[1.0 / 3.0, 0.25], ids=["ring-third", "ring-quarter"])
def saved_start(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> dict:
    from test_wall_clay import asked_with, print_of, saved, wall_payload

    from clayline.webui.app import wall_tile_print_file

    asked = asked_with(None)
    studio = tw.Tessellations(print_file=wall_tile_print_file)
    job = {**START, "grow_point": [0.5, 0.5, request.param]}
    payload = wall_payload(job, None, height=300.0)
    planned = studio.plan({**payload, "print": print_of(asked)})
    status = saved(studio, payload, asked, tmp_path_factory.mktemp("start"))
    return {"planned": planned, "status": status}


def test_no_print_file_of_the_starting_smooth_wall_prints_over_air(saved_start: dict) -> None:
    # Before 2026-12-08, 24 of this wall's 45 print files carried Mesh Mode's
    # warning that a layer loses bead-on-bead support (weave_analysis
    # analyze_overhang), and 36 of 55 with the ring a quarter of the width
    # out: a sloping top's last layers ended inside the layer below, their
    # end coil over the hollow.  With level tops none does.
    planned, status = saved_start["planned"], saved_start["status"]
    assert planned["ok"] is True, planned["problems"]
    assert status["state"] == "finished", status
    made = status["print_files"]
    assert made["made"] == len(planned["tiles"]) and made["without"] == []
    assert made["warned"] == []
    sheet = (Path(status["folder"]) / status["sheet"]).read_text(encoding="utf-8")
    assert "Smoothly leaves the layers a sloping top would cut out" in sheet


# ------------------------------------------------- Smoothly on more shapes


def keeps_every_rule(plan: rt.WallPlan) -> None:
    """A smooth wall of any shape: its tiles cover the wall exactly with the gap
    between them, each whole tile at least the smallest, each standing on one
    of its own straight edges within the bed, each leaving out no more at its
    top than the rules allow."""

    assert plan.ok, plan.problems
    job = plan.job
    coil, layer = job.coil_mm, job.layer_mm
    shapes = [shapely.Polygon(tile.outline) for tile in plan.tiles]
    wall = shapely.box(0.0, 0.0, plan.wall_w, plan.wall_h)
    every = shapely.union_all(shapes)
    assert sum(shape.area for shape in shapes) == pytest.approx(every.area, rel=1e-9)
    assert every.difference(wall.buffer(1e-6, join_style="mitre")).area < 1e-6
    # A side bent by less than a tenth of a layer where the grid's line kinks
    # is made straight (smooth_tiles._BEND_LAYERS), widening the gap there by
    # at most that: grown by half a gap and half of that, no hole is left.
    bend = 0.1 * layer / 2.0 + 0.01
    grown = shapely.union_all(
        [
            shape.buffer(plan.joint / 2.0 + bend, join_style="mitre", mitre_limit=1e3)
            for shape in shapes
        ]
    )
    assert wall.difference(grown).area < 1e-3
    tree = shapely.STRtree(shapes)
    for index, shape in enumerate(shapes):
        for other in tree.query(shape.buffer(plan.joint)):
            if other != index:
                assert shape.distance(shapes[other]) >= plan.joint - 0.16
    names = [tile.name for tile in plan.tiles]
    assert len(set(names)) == len(names)
    f = sm.field(
        job,
        wall_w=plan.wall_w,
        wall_h=plan.wall_h,
        pitch_u=plan.pitch_u,
        pitch_v=plan.pitch_v,
        joint=plan.joint,
        grow=plan.grow,
    )
    smallest = smallest_area(plan, f)
    room = max(plan.joint / 2.0, coil / 4.0)
    bed = 381.0 - 25.4
    for tile, shape in zip(plan.tiles, shapes, strict=True):
        assert shape.is_valid and shape.exterior.is_ccw, tile.name
        if not tile.part:
            # The push never makes a tile smaller than the smallest.
            assert shape.area >= smallest * (1.0 - 1e-6), tile.name
        printed = printed_outline(tile)
        on_bed = np.flatnonzero(printed[:, 1] < 1e-6)
        assert len(on_bed) == 2, tile.name
        assert np.ptp(printed[on_bed, 0]) >= 4.0 * coil - 1e-9, tile.name
        kept = st.printed_rise(plan, tile)
        whole = float(printed[:, 1].max())
        length = float(printed[:, 0].max())
        assert kept >= 4.0 * layer - 1e-9, tile.name
        assert length <= bed and kept <= bed, tile.name
        convex = shape.convex_hull.area == pytest.approx(shape.area, rel=1e-9)
        standing = sm.stand(np.asarray(tile.outline), job, plan.joint, bent=not convex)
        if isinstance(standing, sm.Standing):
            assert whole - kept <= length * room / (4.0 * coil) + 1e-9, tile.name
        else:
            loose = sm.stand(np.asarray(tile.outline), job, plan.joint, bent=not convex, loose=True)
            assert tile.part and isinstance(loose, sm.Standing), (tile.name, standing)
            assert whole - sm.top_cut(printed, 4.0 * coil) <= 4.0 * coil + 1e-9, tile.name
        assert len(rt.build_tile(plan, tile.row, tile.column).vertices), tile.name


def smallest_area(plan: rt.WallPlan, f: sm.Field) -> float:
    """The smallest tile's area on a wall that changes size smoothly: the grid
    of the smallest tiles' cell less half a gap all round."""

    if plan.job.shape not in sm.LATTICE_SHAPES:
        return (f.pitch_u - plan.joint) * (f.pitch_v - plan.joint)
    grid = sm.lattice(
        plan.job,
        f,
        wall_w=plan.wall_w,
        wall_h=plan.wall_h,
        pitch_v=plan.pitch_v,
        joint=plan.joint,
        grow=plan.grow,
    )
    assert isinstance(grid, sm.Lattice), grid
    return min(
        shapely.Polygon(cell).buffer(-plan.joint / 2.0, join_style="mitre").area
        for cell in grid.corners
    )


def test_a_rectangle_wall_level_tops_would_stop_joins_a_part_tile_with_two_neighbours() -> None:
    # The worked wall with the point at (0.3, 0.6) and the page's reach planned
    # at the branch point; with level tops one part tile at the wall's edge
    # stood neither alone, nor joined to one neighbour, nor left level, and
    # the wall was refused.  Joined with two neighbours, as the other shapes'
    # part tiles are, it plans and keeps every rule.
    plan = rt.plan_wall(
        rt.blank_relief(400.0 / 600.0),
        rt.TileJob(
            wall_width_mm=600.0,
            columns=6,
            rows=4,
            design="flat",
            tile_sizes="smooth",
            grow_point=(0.3, 0.6, 1.0 / 3.0),
        ),
    )
    keeps_every_rule(plan)
    assert any(len(shapely.Polygon(tile.outline).exterior.coords) > 6 for tile in plan.tiles)


def bricks_wall(**job: object) -> rt.WallPlan:
    return start_wall(shape="brick", design="flat", **job)


@pytest.mark.parametrize("edge", rt.EDGES)
def test_level_bricks_smoothly_plan_at_the_pages_reach_on_every_edge(edge: str) -> None:
    plan = bricks_wall(stand_on=edge)
    assert rt.is_smooth(plan.job)
    keeps_every_rule(plan)
    assert len(plan.tiles) > 40


@pytest.mark.parametrize(
    "point", [(0.5, 0.5, 0.25), (0.3, 0.6, 0.25), (0.5, 0.3, 0.4), (0.2, 0.5, 0.6)]
)
def test_level_bricks_smoothly_keep_every_rule_wherever_the_point_is(point: tuple) -> None:
    keeps_every_rule(bricks_wall(grow_point=point))


def test_one_failing_brick_never_stops_the_wall() -> None:
    # On the starting wall the page's reach left two whole bricks beside the
    # point and two part bricks failing the top rule, and the thin bricks of
    # the top and bottom courses reaching under two bricks each: the wall was
    # refused (docs/plan-shaped-tiles.md, section 9.3).  Now such a brick is
    # built as its two halves, and a thin course is laid brick under brick.
    plan = bricks_wall()
    halves = [tile for tile in plan.tiles if tile.name.endswith(("-1", "-2"))]
    assert halves and all(tile.part for tile in halves)
    names = {tile.name for tile in plan.tiles}
    # A half that joined a neighbour leaves its other half named alone.
    assert any({f"{t.name[:-2]}-1", f"{t.name[:-2]}-2"} <= names for t in halves)
    assert all(t.name[:-2] not in names for t in halves)
    words = rt._layout_words(plan)
    assert words.startswith(f"{len(plan.tiles)} bricks that change size smoothly")
    assert "the left or right half of the brick named before it" in words


@pytest.fixture(scope="module")
def saved_bricks(tmp_path_factory: pytest.TempPathFactory) -> dict:
    from test_wall_clay import asked_with, print_of, saved, wall_payload

    from clayline.webui.app import wall_tile_print_file

    asked = asked_with(None)
    studio = tw.Tessellations(print_file=wall_tile_print_file)
    job = {**START, "grow_point": [0.5, 0.5, 1.0 / 3.0], "shape": "brick", "design": "flat"}
    payload = wall_payload(job, None, height=300.0)
    planned = studio.plan({**payload, "print": print_of(asked)})
    status = saved(studio, payload, asked, tmp_path_factory.mktemp("bricks"))
    return {"planned": planned, "status": status}


def test_a_smooth_brick_wall_saves_a_print_file_for_every_brick(saved_bricks: dict) -> None:
    planned, status = saved_bricks["planned"], saved_bricks["status"]
    assert planned["ok"] is True, planned["problems"]
    facts = planned["facts"]
    assert facts["tile_sizes"] == "smooth" and facts["shape"] == "brick"
    assert status["state"] == "finished", status
    made = status["print_files"]
    assert made["made"] == len(planned["tiles"]) and made["without"] == []
    assert made["warned"] == []
    folder = Path(status["folder"])
    assert len(list(folder.glob("*.gcode"))) == len(planned["tiles"])
    sheet = (folder / status["sheet"]).read_text(encoding="utf-8")
    assert f"{len(planned['tiles'])} bricks that change size smoothly" in sheet


# ---------------------------------------------------- the page, level bricks Smoothly


def test_the_pages_live_bricks_are_the_planners_own() -> None:
    """While the point or the ring moves, the page draws the planner's own
    bricks: the pushed half-brick grid paired course by course and cut to the
    wall, before any brick is built as halves or joined."""

    from test_tessellations_page import _run

    cases = []
    for kind, lean, wide, tall, columns, rows, point, joint, smallest in (
        ("level", None, 600.0, 300.0, 6, 3, (0.5, 0.5, 1.0 / 3.0), 3.0, None),
        ("level", None, 600.0, 300.0, 6, 6, (0.3, 0.6, 0.4), 3.0, None),
        ("level", None, 600.0, 400.0, 6, 4, (0.0, 1.0, 0.3), 0.0, 40.0),
        ("level", None, 900.0, 300.0, 5, 4, (0.73, 0.21, 0.5), 4.0, None),
        # Leaning bricks, at the page's starting lean and at leans typed.
        ("leaning", None, 600.0, 300.0, 6, 3, (0.5, 0.5, 1.0 / 3.0), 3.0, None),
        ("leaning", 15.0, 600.0, 400.0, 6, 4, (0.2, 0.7, 0.4), 3.0, None),
        ("leaning", -40.0, 900.0, 300.0, 5, 4, (0.73, 0.21, 0.5), 4.0, 50.0),
    ):
        cases.append(
            {
                "job": {
                    "shape": "brick",
                    "brick_kind": kind,
                    "brick_angle_deg": lean,
                    "stand_on": "bottom",
                    "tile_sizes": "smooth",
                    "grow_point": list(point),
                    "columns": columns,
                    "rows": rows,
                    "joint_mm": joint,
                    "smallest_mm": smallest,
                },
                "wall": [wide, tall],
            }
        )
    out = _run(
        "out.cases = CASES.map((each) => wall.liveTiles(each.job, each.wall, 1));\n", CASES=cases
    )
    for case, live in zip(cases, out["cases"], strict=True):
        job = case["job"]
        wide, tall = case["wall"]
        asked = rt.TileJob(
            wall_width_mm=wide,
            columns=job["columns"],
            rows=job["rows"],
            joint_mm=job["joint_mm"],
            design="flat",
            shape="brick",
            brick_kind=job["brick_kind"],
            brick_angle_deg=job["brick_angle_deg"],
            stand_on="bottom",
            tile_sizes="smooth",
            grow_point=tuple(job["grow_point"]),
            smallest_mm=job["smallest_mm"],
        )
        theirs = planner_cells(asked, wide, tall)
        mine = [shapely.make_valid(shapely.Polygon(outline)) for outline in live["tiles"]]
        assert live["over"] is False and len(mine) == len(theirs) > 10, job
        # Each of the page's bricks is one of the planner's, corner for corner.
        for shape in mine:
            assert any(
                shape.symmetric_difference(other).area < 1e-6
                for other in theirs
                if other.centroid.distance(shape.centroid) < 1.0
            ), job
        assert live["words"].startswith("Biggest "), live["words"]


_PAGE_BRICKS = r"""
  await smallWall(6, 3, 600);
  click('input[name="tessShape"][value="brick"]');
  await settle(1000);
  const choices = () => $$('input[name="tessTileSizes"]')
    .map((radio) => [radio.value, radio.checked, radio.disabled]);
  out.level = choices();
  click('input[name="tessTileSizes"][value="smooth"]');
  await settle(1000);
  press("pointerdown", 150, 75);
  letGo(150, 75);
  await settle(3000);
  const plan = wall.state().plan;
  out.placed = {
    ok: plan.ok, facts: plan.facts, readout: words("#tessGridReadout"), job: jobs().at(-1),
  };
  // While the ring moves the bricks are worked out on the page.
  const [across, up, reach] = wall.state().job.grow_point;
  press("pointerdown", (across + reach) * 300, (1 - up) * 150);
  press("pointermove", (across + reach) * 300 + 5, (1 - up) * 150);
  press("pointermove", (across + reach) * 300 + 10, (1 - up) * 150);
  out.live = {
    readout: words("#tessGridReadout"),
    outlines: $$("#tessWallGrid .tess-grow-live").length,
  };
  letGo((across + reach) * 300 + 10, (1 - up) * 150);
  await settle(3000);
  out.after = { ok: wall.state().plan.ok, job: jobs().at(-1) };
  // Leaning bricks keep Smoothly and the point; a ring the potter dragged
  // stays where it was put.
  click('input[name="tessBrickKind"][value="leaning"]');
  await settle(3000);
  out.kept = { choices: choices(), job: jobs().at(-1) };
  // A point placed afresh on level bricks starts at their ring, and moves to
  // leaning bricks' own start with the kind (requested 2026-12-08).
  click('input[name="tessBrickKind"][value="level"]');
  await settle(1000);
  click('input[name="tessTileSizes"][value="same"]');
  await settle(1000);
  click('input[name="tessTileSizes"][value="smooth"]');
  await settle(1000);
  press("pointerdown", 150, 75);
  letGo(150, 75);
  await settle(3000);
  out.fresh = jobs().at(-1);
  click('input[name="tessBrickKind"][value="leaning"]');
  await settle(3000);
  out.leaning = { choices: choices(), job: jobs().at(-1), ok: wall.state().plan.ok };
"""


def test_the_page_offers_smoothly_for_level_and_leaning_bricks() -> None:
    from test_tessellations_graded import _PRESS
    from test_tessellations_page import _run

    out = _run(_PRESS + _PAGE_BRICKS)
    assert out["level"] == [
        ["same", True, False],
        ["steps", False, False],
        ["smooth", False, False],
    ]
    placed = out["placed"]
    assert placed["ok"] is True
    facts = placed["facts"]
    assert facts["tile_sizes"] == "smooth" and facts["shape"] == "brick"
    assert placed["job"]["shape"] == "brick" and placed["job"]["tile_sizes"] == "smooth"
    assert placed["readout"].startswith("Biggest ")
    assert placed["readout"].endswith(f" · {facts['tiles']} tiles")
    live = out["live"]
    assert live["outlines"] >= 1 and live["readout"].startswith("Biggest ")
    after = out["after"]
    assert after["ok"] is True and after["job"]["tile_sizes"] == "smooth"
    kept = out["kept"]
    assert kept["job"]["tile_sizes"] == "smooth"
    assert kept["job"]["grow_point"] == pytest.approx(after["job"]["grow_point"])
    assert after["job"]["grow_point"][2] != pytest.approx(1.0 / 3.0, abs=1e-3)
    assert out["fresh"]["grow_point"][2] == pytest.approx(1.0 / 3.0)
    leaning = out["leaning"]
    assert leaning["choices"] == [
        ["same", False, False],
        ["steps", False, False],
        ["smooth", True, False],
    ]
    assert leaning["job"]["tile_sizes"] == "smooth" and leaning["ok"] is True
    assert leaning["job"]["grow_point"][2] == pytest.approx(SHAPE_STARTS["leaning bricks"][1])


# ------------------------------- hexagons, triangles, diamonds and leaning bricks


def lattice_job(shape: str, kind: str, wide: float, tall: float, **job: object) -> rt.TileJob:
    edge = {"hexagon": "left", "triangle": "bottom", "tall": "bottom", "wide": "left"}
    asked: dict = {
        "wall_width_mm": wide,
        "design": "flat",
        "shape": shape,
        "diamond_kind": kind,
        "tile_sizes": "smooth",
        "stand_on": edge[kind if shape == "diamond" else shape],
        **job,
    }
    return rt.TileJob(**asked)


def planner_cells(job: rt.TileJob, wide: float, tall: float) -> list[shapely.Polygon]:
    """The planner's own cells, pushed and cut to the wall, before any part
    tile is joined: what the page draws while the ring moves."""

    pitch_u = (wide + job.joint_mm) / job.columns
    pitch_v = (tall + job.joint_mm) / job.rows
    f = sm.field(
        job,
        wall_w=wide,
        wall_h=tall,
        pitch_u=pitch_u,
        pitch_v=pitch_v,
        joint=job.joint_mm,
        grow=1.0,
    )
    shape = None
    lean = 0.0
    if job.shape in sm.LATTICE_SHAPES:
        shape = sm.lattice(
            job, f, wall_w=wide, wall_h=tall, pitch_v=pitch_v, joint=job.joint_mm, grow=1.0
        )
        assert isinstance(shape, sm.Lattice), shape
    if job.shape == "brick" and job.brick_kind == "leaning":
        lean = math.tan(math.radians(st.lean_of(job)))
    grid = sm._Grid(
        f, wide, tall, job, job.joint_mm, bricks=job.shape == "brick", shape=shape, lean=lean
    )
    return [
        shapely.union_all([shapely.Polygon(grid._on_wall(grid.quad(*c))) for c in cells])
        for cells in grid.cells.values()
    ]


_LIVE = [
    ("hexagon", "tall", 600.0, 300.0, 6, 4, (0.5, 0.5, 0.5), 3.0, None),
    ("hexagon", "tall", 600.0, 400.0, 6, 5, (0.3, 0.6, 0.4), 0.0, 60.0),
    ("triangle", "tall", 600.0, 300.0, 6, 6, (0.5, 0.5, 0.5), 3.0, None),
    ("triangle", "tall", 900.0, 300.0, 5, 4, (0.73, 0.21, 0.6), 4.0, None),
    ("diamond", "tall", 600.0, 300.0, 6, 6, (0.5, 0.5, 0.5), 3.0, None),
    ("diamond", "tall", 600.0, 400.0, 6, 8, (0.2, 0.8, 0.7), 3.0, 70.0),
]


def test_the_pages_live_hexagons_triangles_and_diamonds_are_the_planners_own() -> None:
    """While the point or the ring moves, the page lays the grid the plan came
    with about the point and pushes it with its copy of the warp: each cell
    cut to the wall is one of the planner's, corner for corner."""

    from test_tessellations_page import _run

    cases = []
    for shape, kind, wide, tall, columns, rows, point, joint, smallest in _LIVE:
        job = lattice_job(
            shape,
            kind,
            wide,
            tall,
            columns=columns,
            rows=rows,
            joint_mm=joint,
            grow_point=point,
            smallest_mm=smallest,
        )
        pitch_u = (wide + joint) / columns
        pitch_v = (tall + joint) / rows
        f = sm.field(
            job, wall_w=wide, wall_h=tall, pitch_u=pitch_u, pitch_v=pitch_v, joint=joint, grow=1.0
        )
        grid = sm.lattice(job, f, wall_w=wide, wall_h=tall, pitch_v=pitch_v, joint=joint, grow=1.0)
        assert isinstance(grid, sm.Lattice), grid
        cases.append(
            {
                "job": {
                    "shape": shape,
                    "diamond_kind": kind,
                    "tile_sizes": "smooth",
                    "grow_point": list(point),
                    "columns": columns,
                    "rows": rows,
                    "joint_mm": joint,
                    "smallest_mm": smallest,
                },
                "wall": [wide, tall],
                # As the wall's facts carry it (smooth_facts' smooth_grid).
                "grid": {
                    "across": grid.across,
                    "up": grid.up,
                    "shifted": grid.shifted,
                    "corners": [corners.tolist() for corners in grid.corners],
                },
                "asked": job,
            }
        )
    out = _run(
        "out.cases = CASES.map((each) => wall.liveTiles(each.job, each.wall, 1, each.grid));\n",
        CASES=[{key: each[key] for key in ("job", "wall", "grid")} for each in cases],
    )
    for case, live in zip(cases, out["cases"], strict=True):
        wide, tall = case["wall"]
        theirs = planner_cells(case["asked"], wide, tall)
        mine = [shapely.make_valid(shapely.Polygon(outline)) for outline in live["tiles"]]
        assert live["over"] is False and len(mine) == len(theirs) > 10, case["job"]
        for shape in mine:
            assert any(
                shape.symmetric_difference(other).area < 1e-6
                for other in theirs
                if other.centroid.distance(shape.centroid) < 1.0
            ), case["job"]
        assert live["words"].startswith("Biggest "), live["words"]
    # Without the grid the plan came with, the page draws nothing live.
    out = _run(
        "out.none = wall.liveTiles(CASE.job, CASE.wall, 1, null);\n",
        CASE={key: cases[0][key] for key in ("job", "wall")},
    )
    assert out["none"] is None


def test_the_pages_live_lattice_takes_the_fired_grid_a_plan_sends() -> None:
    """The page lays its live tiles from the grid the plan sends, fired: with
    the clay shrinking, every cell it draws is the planner's own, shrunk."""

    from test_tessellations_page import _run
    from test_wall_clay import wall_payload

    job = {
        "wall_width_mm": 600.0,
        "columns": 6,
        "rows": 4,
        "shape": "hexagon",
        "design": "flat",
        "stand_on": "left",
        "tile_sizes": "smooth",
        "grow_point": [0.35, 0.5, 1.0 / 3.0],
        "shrinkage_percent": 12.0,
        "joint_mm": 3.0,
        "smallest_mm": None,
    }
    planned = tw.Tessellations().plan(wall_payload(job, None, height=300.0))
    assert planned["ok"] is True, planned["problems"]
    facts = planned["facts"]
    out = _run(
        "out.live = wall.liveTiles(CASE.job, CASE.wall, 1, CASE.grid);\n",
        CASE={"job": job, "wall": facts["wall_fired"], "grid": facts["smooth_grid"]},
    )
    plan = rt.plan_wall(
        rt.blank_relief(0.5), rt.TileJob(**{**job, "grow_point": (0.35, 0.5, 1 / 3)})
    )
    f = sm.field(
        plan.job,
        wall_w=plan.wall_w,
        wall_h=plan.wall_h,
        pitch_u=plan.pitch_u,
        pitch_v=plan.pitch_v,
        joint=plan.joint,
        grow=plan.grow,
    )
    cells = sm.lattice(
        plan.job,
        f,
        wall_w=plan.wall_w,
        wall_h=plan.wall_h,
        pitch_v=plan.pitch_v,
        joint=plan.joint,
        grow=plan.grow,
    )
    assert isinstance(cells, sm.Lattice) and plan.grow > 1.1
    grid = sm._Grid(f, plan.wall_w, plan.wall_h, plan.job, plan.joint, shape=cells)
    theirs = [
        shapely.affinity.scale(
            shapely.union_all([shapely.Polygon(grid._on_wall(grid.quad(*c))) for c in members]),
            1.0 / plan.grow,
            1.0 / plan.grow,
            origin=(0.0, 0.0),
        )
        for members in grid.cells.values()
    ]
    mine = [shapely.make_valid(shapely.Polygon(outline)) for outline in out["live"]["tiles"]]
    assert len(mine) == len(theirs) > 10
    for shape in mine:
        assert any(
            shape.symmetric_difference(other).area < 1e-4
            for other in theirs
            if other.centroid.distance(shape.centroid) < 1.0
        )


# Each shape's start on the page (tessellations.js ringStart and
# smallestShare, smooth_tiles.smallest_share): the job with the rows the page
# gives the shape on the starting wall and the design it keeps, the ring, and
# the edges the shape stands on.  The smallest is left to follow: four
# fifths of the biggest for hexagons, triangles and diamonds, half for bricks.
SHAPE_STARTS = {
    "hexagons": ({"shape": "hexagon", "rows": 4}, 1.0 / 3.0, ("left", "right")),
    "triangles": ({"shape": "triangle", "rows": 6, "design": "flat"}, 0.5, ("bottom",)),
    "tall diamonds": (
        {"shape": "diamond", "diamond_kind": "tall", "rows": 6, "design": "flat"},
        0.5,
        ("bottom", "top"),
    ),
    "leaning bricks": (
        {"shape": "brick", "brick_kind": "leaning", "design": "flat"},
        0.5,
        ("bottom", "top"),
    ),
}


def shape_wall(name: str, edge: str, point: tuple | None = None, **job: object) -> rt.WallPlan:
    asked, ring, _edges = SHAPE_STARTS[name]
    return start_wall(**asked, stand_on=edge, grow_point=point or (0.5, 0.5, ring), **job)


@pytest.mark.parametrize(
    ("name", "edge"),
    [(name, edge) for name, (_job, _ring, edges) in SHAPE_STARTS.items() for edge in edges],
)
def test_each_shape_smoothly_plans_at_the_pages_start_on_every_edge(name: str, edge: str) -> None:
    plan = shape_wall(name, edge)
    assert rt.is_smooth(plan.job)
    keeps_every_rule(plan)
    assert len(plan.tiles) > 25
    words = rt._layout_words(plan)
    noun = {"hexagons": "hexagons", "triangles": "triangles", "tall diamonds": "diamonds"}
    assert words.startswith(f"{len(plan.tiles)} {noun.get(name, 'bricks')} that change size")


# Points measured to plan at each shape's start on the starting wall
# (docs/plan-size-fields-and-outline-shapes.md, section 5, as built).
SHAPE_POINTS = [
    ("hexagons", (0.2, 0.25)),
    ("hexagons", (0.8, 0.75)),
    ("hexagons", (0.35, 0.5)),
    ("triangles", (0.35, 0.25)),
    ("triangles", (0.65, 0.75)),
    ("triangles", (0.8, 0.5)),
    ("tall diamonds", (0.5, 0.25)),
    ("tall diamonds", (0.5, 0.75)),
    ("leaning bricks", (0.2, 0.5)),
    ("leaning bricks", (0.8, 0.25)),
    ("leaning bricks", (0.35, 0.75)),
]


@pytest.mark.parametrize(("name", "at"), SHAPE_POINTS)
def test_each_shape_smoothly_keeps_every_rule_away_from_the_middle(name: str, at: tuple) -> None:
    _job, ring, edges = SHAPE_STARTS[name]
    keeps_every_rule(shape_wall(name, edges[0], point=(*at, ring)))


def test_triangles_stand_on_their_long_side() -> None:
    plan = shape_wall("triangles", "bottom")
    long_side = 0
    for tile in plan.tiles:
        if tile.part:
            continue
        # The tile's longest side, and whether its outside faces down.
        shape = shapely.geometry.polygon.orient(shapely.Polygon(tile.outline), 1.0)
        points = np.asarray(shape.exterior.coords)
        sides = np.diff(points, axis=0)
        longest = sides[int(np.argmax(np.hypot(sides[:, 0], sides[:, 1])))]
        long_side += tile.edge == ("bottom" if longest[0] > 0.0 else "top")
    whole = sum(1 for tile in plan.tiles if not tile.part)
    assert long_side >= 0.9 * whole
    look = rt.wall_look(plan, max_cells=20_000)
    picture = rt.png_bytes(rt.shaded(look["surface"], look["cell"], look["lines"]))
    sheet = rt.tile_sheet_html(plan, look, picture)
    assert "Each triangle prints standing on its long side" in sheet


def test_leaning_bricks_smoothly_say_the_lean_when_it_is_the_reason() -> None:
    # A lean past what a layer can step is refused, and a lean past the free
    # lean warned, in the words a wall of leaning bricks all the same uses:
    # the lean is what to change, not the ring or the smallest brick.
    free, most = st.lean_limits(rt.TileJob(wall_width_mm=600.0, columns=6, rows=3))
    for lean in (most + 3.0, -(most + 3.0)):
        plan = shape_wall("leaning bricks", "bottom", brick_angle_deg=lean)
        assert plan.problems == ("These bricks lean too far to print. Make the lean smaller.",)
    plan = shape_wall("leaning bricks", "bottom", brick_angle_deg=(free + most) / 2.0)
    # On a blank wall there is no relief to soften, so the lean's line is not
    # said (requested 2026-12-09: no false warnings); on a steep relief it is
    # (tests/test_tessellations_in_outlines.py).
    assert not any("softened" in said for said in plan.warnings)
    assert not any("Dragging the ring" in warning for warning in plan.warnings)
    start = shape_wall("leaning bricks", "bottom")
    assert start.ok and not any("A smaller lean" in warning for warning in start.warnings)


def test_tall_diamonds_whose_flat_comes_out_too_narrow_are_told_to_widen_it() -> None:
    # Off the middle column the push leaves some whole tall diamonds' flat at
    # the points a hair under four coils: the words say to widen the flat,
    # and a flat a millimetre wider than the narrowest that prints plans.
    from clayline.triangle_tiles import point_flat

    asked = {
        "shape": "diamond",
        "diamond_kind": "tall",
        "rows": 6,
        "design": "flat",
        "stand_on": "bottom",
        "grow_point": (0.2, 0.5, 0.5),
    }
    refused = start_wall(**asked)
    assert not refused.ok
    assert refused.problems == (
        "Once the tiles change size, the flat at some of their points is narrower than a "
        f"{refused.job.coil_mm:g} mm coil can stand on. Make Flat at the points wider.",
    )
    wider = point_flat(refused.job, 1.0) + 1.0
    keeps_every_rule(start_wall(**asked, point_flat_mm=wider))


def test_wide_diamonds_and_fish_scales_stay_one_size() -> None:
    wide = start_wall(shape="diamond", diamond_kind="wide", rows=6)
    scales = start_wall(shape="fish_scale", rows=5, design="flat")
    for plan in (wide, scales):
        assert not rt.smooths(plan.job) and not rt.is_smooth(plan.job)
    sent = {"shape": "diamond", "diamond_kind": "wide", "tile_sizes": "smooth"}
    job, _problems = tw._job({**sent, "grow_point": [0.5, 0.5, 0.5]})
    assert job is not None and job.tile_sizes == "same" and job.grow_point is None
    job, _problems = tw._job({**sent, "diamond_kind": "tall", "grow_point": [0.5, 0.5, 0.5]})
    assert job is not None and job.tile_sizes == "smooth"


@pytest.fixture(scope="module", params=list(SHAPE_STARTS))
def saved_shape(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> dict:
    from test_wall_clay import asked_with, print_of, saved, wall_payload

    from clayline.webui.app import wall_tile_print_file

    asked = asked_with(None)
    studio = tw.Tessellations(print_file=wall_tile_print_file)
    shape, ring, edges = SHAPE_STARTS[request.param]
    job = {**START, **shape, "stand_on": edges[0], "grow_point": [0.5, 0.5, ring]}
    payload = wall_payload(job, None, height=300.0)
    planned = studio.plan({**payload, "print": print_of(asked)})
    status = saved(studio, payload, asked, tmp_path_factory.mktemp("shape"))
    return {"name": request.param, "planned": planned, "status": status}


def test_each_shape_smoothly_saves_a_print_file_for_every_tile(saved_shape: dict) -> None:
    name, planned, status = saved_shape["name"], saved_shape["planned"], saved_shape["status"]
    assert planned["ok"] is True, planned["problems"]
    facts = planned["facts"]
    shape = SHAPE_STARTS[name][0]["shape"]
    assert facts["tile_sizes"] == "smooth" and facts["shape"] == shape
    if shape in sm.LATTICE_SHAPES:
        # The page lays its live tiles from the grid the plan comes with.
        grid = facts["smooth_grid"]
        assert grid["shifted"] is (shape != "triangle") and len(grid["corners"]) == 2
    assert status["state"] == "finished", status
    made = status["print_files"]
    assert made["made"] == len(planned["tiles"]) and made["without"] == []
    assert made["warned"] == []
    folder = Path(status["folder"])
    assert len(list(folder.glob("*.gcode"))) == len(planned["tiles"])
    sheet = (folder / status["sheet"]).read_text(encoding="utf-8")
    noun = {"hexagons": "hexagons", "triangles": "triangles", "tall diamonds": "diamonds"}
    assert f"{len(planned['tiles'])} {noun.get(name, 'bricks')} that change size smoothly" in sheet


_PAGE_SHAPES = r"""
  // The original small-wall fixture, now an explicit size.
  type("#tessWallWidth", 600);
  type("#tessColumns", 6);
  wall.newBlank();
  await settle(1000);
  type("#tessWallHeight", 300);
  await settle(1000);
  const choices = () => $$('input[name="tessTileSizes"]')
    .map((radio) => [radio.value, radio.checked, radio.disabled]);
  const smoothTitle = () => $('input[name="tessTileSizes"][value="smooth"]').closest("label").title;
  out.shapes = [];
  for (const [shape, kind] of SHAPES) {
    click(`input[name="tessShape"][value="${shape}"]`);
    await settle(1000);
    if (kind) {
      click(`input[name="tessDiamondKind"][value="${kind}"]`);
      await settle(1000);
    }
    const seen = { shape, kind, offered: choices(), title: smoothTitle() };
    out.shapes.push(seen);
    if (seen.offered[2][2]) continue;
    click('input[name="tessTileSizes"][value="smooth"]');
    await settle(1000);
    press("pointerdown", 150, 75);
    letGo(150, 75);
    await settle(3000);
    const plan = wall.state().plan;
    seen.placed = {
      ok: plan.ok, problems: plan.problems, facts: plan.facts, job: jobs().at(-1),
      readout: words("#tessGridReadout"), chip: $("#tessSmallestFollow").title,
    };
    // While the ring moves the tiles are worked out on the page from the
    // grid the plan came with.
    const [across, up, reach] = wall.state().job.grow_point;
    press("pointerdown", (across + reach) * 300, (1 - up) * 150);
    press("pointermove", (across + reach) * 300 - 5, (1 - up) * 150);
    press("pointermove", (across + reach) * 300 - 10, (1 - up) * 150);
    seen.live = {
      readout: words("#tessGridReadout"),
      outlines: $$("#tessWallGrid .tess-grow-live").length,
    };
    letGo((across + reach) * 300 - 10, (1 - up) * 150);
    await settle(3000);
    click('input[name="tessTileSizes"][value="same"]');
    await settle(1000);
  }
"""


def test_auto_sizes_hexagons_on_the_cut_wall_without_dropping_the_edge() -> None:
    # A 600 x 300 oval with a dot at (288, 150) and 154 mm reach. The old
    # fixed pitch gave almost identical whole tiles and lost a piece.
    args = dict(shape="hexagon", rows=4, outline="oval", grow_point=(0.48, 0.5, 154 / 600))
    old = start_wall(**args)
    assert len(old.tiles) == 25
    assert sm.smooth_facts(old)["smallest_fired"] == pytest.approx(78)
    plan = start_wall(**args, smooth_fit=True)
    assert plan.ok and not plan.left_out
    areas = [shapely.Polygon(tile.outline).area for tile in plan.tiles if not tile.part]
    assert max(areas) > 2.5 * min(areas)
    facts = sm.smooth_facts(plan)
    assert facts["smallest_asked"] is None and plan.job.smallest_mm is None
    assert facts["smallest_fired"] == pytest.approx(plan.smooth_smallest_mm)
    manual = start_wall(**args, smallest_mm=facts["smallest_fired"])
    assert sm.smooth_facts(manual)["smooth_grid"] == facts["smooth_grid"]
    assert [tile.outline for tile in plan.tiles] == [tile.outline for tile in manual.tiles]


def test_off_center_smooth_hexagons_keep_their_range() -> None:
    job = rt.TileJob(
        914.4,
        6,
        5,
        shape="hexagon",
        design="flat",
        outline="oval",
        tile_sizes="smooth",
        grow_point=(384 / 914.4, 0.5, 1 / 3),
        smooth_fit=True,
    )
    plan = rt.plan_wall(rt.blank_relief(2 / 3), job)
    assert plan.ok and not plan.left_out
    areas = [shapely.Polygon(tile.outline).area for tile in plan.tiles if not tile.part]
    assert max(areas) > 1.8 * min(areas)


@pytest.mark.parametrize(
    ("shape", "rows", "edge", "reach"),
    [
        ("rectangle", 4, "left", 1 / 3),
        ("brick", 4, "left", 1 / 3),
        ("hexagon", 5, "left", 1 / 3),
        ("triangle", 6, "bottom", 0.5),
        ("diamond", 7, "bottom", 0.5),
    ],
)
def test_auto_respects_manual_width_and_scales_whole_tiles(
    shape: str, rows: int, edge: str, reach: float
) -> None:
    relief = rt.blank_relief(2 / 3)
    job = rt.TileJob(
        914.4,
        6,
        rows,
        shape=shape,
        stand_on=edge,
        design="flat",
        tile_sizes="smooth",
        grow_point=(0.5, 0.5, reach),
        smooth_fit=True,
    )
    plan = rt.plan_wall(relief, job)
    assert plan.ok and not plan.left_out
    areas = [shapely.Polygon(tile.outline).area for tile in plan.tiles if not tile.part]
    assert max(areas) >= 1.4 * min(areas)
    manual = rt.plan_wall(relief, replace(job, smallest_mm=0.8 * plan.tile_w))
    assert manual.job.smallest_mm == pytest.approx(0.8 * plan.tile_w)
    assert manual.smooth_smallest_mm is None


def test_the_page_offers_smoothly_for_every_shape_that_plans() -> None:
    """Hexagons, triangles and tall diamonds offer Smoothly: a click on the
    starting wall places the point with the shape's own ring and plans, and
    while the ring moves the tiles are drawn live.  Wide diamonds and fish
    scales grey it, each with its reason and what brings it back."""

    from test_tessellations_graded import _PRESS
    from test_tessellations_page import _run

    shapes = [["hexagon", None], ["triangle", None], ["diamond", "tall"], ["diamond", "wide"]]
    shapes.append(["fish_scale", None])
    out = _run(_PRESS + _PAGE_SHAPES, SHAPES=shapes)
    seen = {(each["shape"], each["kind"]): each for each in out["shapes"]}
    names = {
        ("hexagon", None): "hexagons",
        ("triangle", None): "triangles",
        ("diamond", "tall"): "tall diamonds",
    }
    for key, name in names.items():
        each = seen[key]
        asked, ring, _edges = SHAPE_STARTS[name]
        # Hexagons and triangles come in steps too; diamonds don't (requested
        # 2026-12-08; tests/test_tessellations_steps_shapes.py).
        assert each["offered"] == [
            ["same", True, False],
            ["steps", False, key[0] == "diamond"],
            ["smooth", False, False],
        ], key
        placed = each["placed"]
        assert placed["ok"] is True, (key, placed["problems"])
        facts = placed["facts"]
        assert facts["tile_sizes"] == "smooth" and facts["shape"] == key[0]
        assert facts["rows"] == asked["rows"] and facts["columns"] == 6
        job = placed["job"]
        assert job["grow_point"][2] == pytest.approx(ring) and job["smallest_mm"] is None
        assert job["smooth_fit"] is True
        assert placed["chip"].startswith("Auto fits the smallest tiles")
        assert placed["readout"].startswith("Biggest ")
        assert placed["readout"].endswith(f" · {facts['tiles']} tiles")
        live = each["live"]
        assert live["outlines"] >= 1 and live["readout"].startswith("Biggest "), key
    wide = seen[("diamond", "wide")]
    assert wide["offered"][2] == ["smooth", False, True]
    assert wide["title"] == (
        "Wide diamonds stay one size: once they change size, the pieces cut at the wall's top and "
        "bottom edges are mostly too narrow to stand whole on any edge, even joined to a "
        "neighbour. Choose tall diamonds to use Smoothly."
    )
    scales = seen[("fish_scale", None)]
    assert scales["offered"][2] == ["smooth", False, True]
    assert scales["title"].endswith("Choose any other shape to use Smoothly.")


def test_a_hexagons_tip_the_walls_edge_cuts_flat_goes_and_the_wall_plans() -> None:
    """Hexagons changing size smoothly on a blank 600 x 300 wall, 6 across and
    4 up, the point 182.8 mm across and 126.4 mm up at the page's Reach: the
    tip of a hexagon pokes 21 mm above the wall's bottom edge, too flat to
    print, and the wall was refused for it (found 2026-12-09 in the app).
    Its corner moves onto the edge, the hexagons beside it reach the edge,
    and every tile keeps every rule."""

    point = (182.8 / 600.0, 126.4 / 300.0, 1.0 / 3.0)
    plan = rt.plan_wall(
        rt.blank_relief(0.5),
        rt.TileJob(
            wall_width_mm=600.0,
            columns=6,
            rows=4,
            joint_mm=3.0,
            shape="hexagon",
            tile_sizes="smooth",
            grow_point=point,
        ),
    )
    assert plan.problems == ()
    keeps_every_rule(plan)
    # No tile is a sliver along the bottom edge: each one reaching it is at
    # least four coils tall.
    for tile in plan.tiles:
        outline = np.asarray(tile.outline)
        if outline[:, 1].min() < 1.0:
            assert outline[:, 1].max() - outline[:, 1].min() > 4 * 5.0


def blank_smooth_wall(
    wide: float, tall: float, across: int, up: int, point: tuple, **job: object
) -> rt.WallPlan:
    asked = {
        "wall_width_mm": wide,
        "columns": across,
        "rows": up,
        "joint_mm": 3.0,
        "tile_sizes": "smooth",
        "grow_point": point,
        **job,
    }
    return rt.plan_wall(rt.blank_relief(tall / wide), rt.TileJob(**asked))  # type: ignore[arg-type]


_BRICKS = {"shape": "brick", "brick_kind": "level"}
_LEANING = {"shape": "brick", "brick_kind": "leaning", "design": "flat"}
_DIAMONDS = {"shape": "diamond", "diamond_kind": "tall", "design": "flat"}

# Blank walls changing size smoothly that were refused for part tiles at the
# wall's edge alone (found 2026-12-10, checking every shape on a grid of
# places for the point; one part tile never stops the wall, requested
# 2026-12-08): the wall's size, tiles across and up, the point, and the job.
_EDGE_PARTS = {
    # Bricks: half bricks along the wall's top or bottom edge, thinner than a
    # brick can stand, go onto the edge, and the one beside goes in turn.
    "level bricks, slivers along the edge": (
        (900.0, 300.0, 9, 3),
        (0.7667, 0.3667, 0.5),
        {**_BRICKS, "stand_on": "left", "smallest_mm": 22.0},
    ),
    "level bricks, joined before the sliver went": (
        (600.0, 300.0, 6, 4),
        (0.1, 0.2333, 0.5),
        {**_BRICKS, "stand_on": "left"},
    ),
    "level bricks, joined one at a time before the sliver went": (
        (900.0, 300.0, 9, 3),
        (0.9, 0.9, 0.3),
        {**_BRICKS, "stand_on": "right"},
    ),
    "level bricks, smallest 22 mm": (
        (600.0, 300.0, 6, 4),
        (0.6333, 0.2333, 0.5),
        {**_BRICKS, "stand_on": "bottom", "design": "flat", "smallest_mm": 22.0},
    ),
    "leaning bricks": (
        (900.0, 300.0, 9, 3),
        (0.9, 0.9, 1.0 / 3.0),
        {**_LEANING, "stand_on": "top"},
    ),
    # Hexagons: tips along the wall's bottom edge were joined two at a time
    # into strips longer than the printer's bed before any could go.
    "hexagons, joined into a strip": (
        (600.0, 400.0, 6, 4),
        (0.3667, 0.6333, 0.5),
        {"shape": "hexagon", "stand_on": "right"},
    ),
    "hexagons, joined one at a time": (
        (600.0, 400.0, 6, 4),
        (0.7667, 0.9, 0.5),
        {"shape": "hexagon", "stand_on": "left"},
    ),
    "tall diamonds": (
        (600.0, 300.0, 6, 4),
        (0.2333, 0.1, 0.3),
        {**_DIAMONDS, "stand_on": "bottom"},
    ),
}


@pytest.mark.parametrize("name", list(_EDGE_PARTS))
def test_a_part_tile_at_the_walls_edge_never_stops_a_smooth_wall(name: str) -> None:
    (wide, tall, across, up), point, job = _EDGE_PARTS[name]
    plan = blank_smooth_wall(wide, tall, across, up, point, **job)
    assert plan.problems == ()
    keeps_every_rule(plan)


def test_a_half_brick_inside_the_wall_is_not_called_a_part_brick_at_its_edge() -> None:
    # Leaning bricks changing size smoothly on a blank 600 x 300 wall, the
    # point 220 mm across and 70 mm up: a brick in the middle of the wall that
    # can't print whole is built as its halves, and they can't print either.
    # The wall was refused naming a half as a part brick at the wall's edge,
    # and asked for the point to move (found 2026-12-10); it is told what a
    # brick that small is told.
    plan = blank_smooth_wall(
        600.0, 300.0, 6, 4, (0.3667, 0.2333, 1.0 / 3.0), **_LEANING, stand_on="top"
    )
    assert plan.problems == (
        "The smallest bricks would be too small to print with a 5 mm coil. "
        "Make the smallest brick bigger.",
    )


# Bricks changing size smoothly with the point near the wall's side, on a
# blank 600 x 300 wall of 6 x 4: a course laid again brick under brick with
# the next gave a brick the place a brick joined into the course beside still
# held, and the two tiles had one name (found 2026-12-10).  Saving names each
# tile's files after it, so one tile's files were written over the other's.
_SHARED_NAMES = {
    "level bricks": ((0.05, 0.05, 1.0 / 3.0), {**_BRICKS, "stand_on": "left"}),
    "leaning bricks": ((0.05, 0.2, 1.0 / 3.0), {**_LEANING, "stand_on": "bottom"}),
}


@pytest.mark.parametrize("name", list(_SHARED_NAMES))
def test_no_two_smooth_bricks_share_a_name(name: str) -> None:
    point, job = _SHARED_NAMES[name]
    plan = blank_smooth_wall(600.0, 300.0, 6, 4, point, **job)
    assert plan.ok, plan.problems
    names = [tile.name for tile in plan.tiles]
    assert len(set(names)) == len(names), sorted(n for n in names if names.count(n) > 1)
    # The later of the two takes a dash and a number, as a second piece in an
    # outline does, and every other name stays as it was.
    assert sum(name.endswith("-3") for name in names) == 1


def test_a_smooth_brick_wall_held_back_only_by_a_shared_name_plans() -> None:
    # Moving the slivers along the wall's edge made a wall of bricks that
    # keeps every rule, but two of its tiles had one name, so it was refused
    # for a part brick (found 2026-12-10).
    plan = blank_smooth_wall(600.0, 300.0, 6, 4, (0.05, 0.2, 0.3), **_BRICKS, stand_on="left")
    assert plan.problems == ()
    keeps_every_rule(plan)


def test_a_strip_of_part_tiles_too_tall_for_the_printer_never_stops_a_smooth_wall() -> None:
    # Hexagons changing size smoothly on a blank 900 x 300 wall of 9 x 3, the
    # point by the wall's left side: joined two neighbours at a time, the tips
    # along the wall's bottom edge became one strip printing 804 mm tall, and
    # the wall was refused for the printer's height (found 2026-12-10).  Gone
    # back, its slivers moved onto the wall's edge first, it plans and keeps
    # every rule, the printer's bed included.
    plan = blank_smooth_wall(900.0, 300.0, 9, 3, (0.05, 0.2, 0.3), shape="hexagon", stand_on="left")
    assert plan.problems == ()
    keeps_every_rule(plan)


# Bricks that planned before no two shared a name, as they were then: each
# tile's shape, edge and whether it is a part tile.  Judged by the names made
# unique, a change once turned down because two bricks had one brick's place
# was taken, and these walls came out with other bricks (found 2026-12-10).
# Only a wall still refused goes again with the names the potter sees.
_AS_THEY_WERE = {
    (0.1, 0.1, 0.3): "6591ade078e0dd297c9c",
    (0.9, 0.5, 1.0 / 3.0): "9ef7214d1f3218c5f530",
    (0.9, 0.9, 0.3): "242fcf0825ebe73afe1b",
}


@pytest.mark.parametrize("point", list(_AS_THEY_WERE))
def test_bricks_named_apart_leave_every_wall_that_planned_as_it_was(point: tuple) -> None:
    plan = blank_smooth_wall(900.0, 300.0, 9, 3, point, **_BRICKS, stand_on="left")
    assert plan.ok, plan.problems
    shapes = json.dumps([(t.outline, t.edge, t.part) for t in rt.wall_tiles(plan)])
    assert hashlib.sha256(shapes.encode()).hexdigest()[:20] == _AS_THEY_WERE[point]


def test_the_sheet_says_what_a_second_brick_at_one_place_is_named() -> None:
    # A second brick at one place in its course has -3 on its end, and on a
    # wall with no outline the sheet said nothing of it (found 2026-12-10).
    words = "A name with -3 on its end is a second brick at the same place in its course"
    plan = blank_smooth_wall(
        600.0, 300.0, 6, 4, (0.05, 0.05, 1.0 / 3.0), **_BRICKS, stand_on="left"
    )
    assert any(tile.name.endswith("-3") for tile in plan.tiles)
    assert words in rt._layout_words(plan)
    # A wall with no such brick says nothing of it.
    plan = blank_smooth_wall(600.0, 300.0, 6, 4, (0.5, 0.5, 1.0 / 3.0), **_BRICKS, stand_on="left")
    assert plan.ok, plan.problems
    assert not any(tile.name.endswith("-3") for tile in plan.tiles)
    assert words not in rt._layout_words(plan)
