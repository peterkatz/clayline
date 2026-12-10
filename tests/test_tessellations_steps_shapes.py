"""In steps on every tile shape (requested 2026-12-08;
docs/plan-size-fields-and-outline-shapes.md, sections 3 and 11).

Hexagons, triangles and leaning bricks don't split into four of themselves,
so the wall is laid at the biggest size, each big tile is given the step
asked at its middle, and each smaller step's region is laid with the same
shape smaller, lined up with the big tiles, and cut to fit.  Diamonds and
fish scales stay one size, with the clay's reason where In steps is greyed.
These tests follow section 10: each shape in steps covers the wall exactly
with the gap, every piece stands within the bed and prints whole, joints meet,
places of every kind work, a real save prints with no layer over air, and the
page offers In steps and draws what the planner works out.
"""

from __future__ import annotations

import dataclasses
import functools
import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
import shapely
from test_tessellations_page import _run

from clayline import graded_shapes as gs
from clayline import relief_tiles as rt
from clayline import shaped_tiles as st
from clayline import size_fields
from clayline import smooth_tiles as sm
from clayline import wall_outlines as wo

# Each shape as the page's starting wall lays it, standing on its own edge.
SHAPES = {
    "hexagons": {"shape": "hexagon", "rows": 4, "stand_on": "left"},
    "triangles": {"shape": "triangle", "rows": 6, "stand_on": "bottom"},
    "leaning bricks": {"shape": "brick", "brick_kind": "leaning", "rows": 3, "stand_on": "bottom"},
}
# The dot, as shares of the wall across and up and its Reach as a share of
# the wall's width: the page's middle, two off the middle, and a corner.
POINTS = ((0.5, 0.5, 1.0 / 3.0), (0.3, 0.6, 0.5), (0.1, 0.2, 0.3), (0.8, 0.7, 0.25))


@functools.cache
def stepped(name: str, point: tuple[float, float, float], sizes: int | None = None) -> rt.WallPlan:
    """The starting wall, 600 wide and 300 tall, 6 across, in steps about a dot."""

    job = rt.TileJob(
        wall_width_mm=600.0,
        columns=6,
        design="flat",
        tile_sizes="steps",
        grow_point=point,
        sizes=sizes,
        **SHAPES[name],  # type: ignore[arg-type]
    )
    return rt.plan_wall(rt.blank_relief(0.5), job)


def same_size(plan: rt.WallPlan) -> rt.WallPlan:
    """The same wall with every tile the biggest."""

    job = dataclasses.replace(
        plan.job, tile_sizes="same", grow_point=None, grow_fields=None, sizes=None
    )
    return rt.plan_wall(rt.blank_relief(plan.wall_h / plan.wall_w), job)


def grown(plan: rt.WallPlan) -> list[shapely.Polygon]:
    """Each tile grown by half a gap, round its corners."""

    return [shapely.Polygon(tile.outline).buffer(plan.joint / 2.0) for tile in plan.tiles]


def thin(piece: shapely.Polygon, coil: float) -> bool:
    """Thinner than half a coil: a tip cut flat, or the corner where joints meet."""

    return bool(piece.buffer(-coil / 4.0).is_empty)


def cap_tip(plan: rt.WallPlan, hole: shapely.Polygon) -> str | None:
    """The hexagon cap whose tip, cut back, leaves ``hole`` mid-wall, or None.

    Where the wall's top or bottom edge cuts a small hexagon near its point,
    the cap stands on that edge and its tip thinner than half a coil is cut
    back (wall_outlines.standing): a coil can't lay a point finer than
    itself, the tip sits where three joints meet, and grout fills it as it
    fills the joints (decided for the owner as the default, 2026-12-09;
    docs/plan-size-fields-and-outline-shapes.md, section 3).  So the hole
    lies in the cap's own cell, its whole hexagon with half a gap round it,
    but for corners where the joints meet thinner than half a coil, and the
    clay left out of it is thinner than half a coil."""

    if plan.job.shape != "hexagon":
        return None
    coil = plan.job.coil_mm
    for tile in plan.tiles:
        if not tile.part or tile.cut_from is None:
            continue
        rises = [v for _u, v in tile.outline]
        on_bottom, on_top = min(rises) < 1e-6, max(rises) > plan.wall_h - 1e-6
        # The cap stands on the wall's edge it touches, its tip pointing in.
        if not ((on_bottom and tile.edge == "bottom") or (on_top and tile.edge == "top")):
            continue
        whole = shapely.Polygon(tile.cut_from)
        if not thin(hole.difference(whole.buffer(plan.joint / 2.0 + 1e-6)), coil):
            continue
        tip = hole.intersection(whole).difference(shapely.Polygon(tile.outline))
        if not tip.is_empty and thin(tip, coil):
            return tile.name
    return None


def keeps_every_rule(plan: rt.WallPlan) -> None:
    """A wall in steps of a shape cut to fit: its tiles fill the same wall as
    the biggest tiles do, the gap between every two and no hole mid-wall;
    each piece stands on a straight edge of its own, prints whole and fits
    the bed; names are all different."""

    assert plan.ok, plan.problems
    job = plan.job
    # Every two tiles are at least the gap apart.
    shapes = [shapely.Polygon(tile.outline) for tile in plan.tiles]
    tree = shapely.STRtree(shapes)
    near = tree.query(shapes, predicate="dwithin", distance=plan.joint * (1.0 - 1e-6))
    close = [
        (plan.tiles[a].name, plan.tiles[b].name)
        for a, b in zip(*near, strict=True)
        if a < b and shapes[a].distance(shapes[b]) < plan.joint * (1.0 - 1e-6) - 1e-6
    ]
    assert close == [], close
    cells = grown(plan)
    every = shapely.union_all(cells)
    # The biggest tiles and the joints between them, grown by half a gap.
    big = list(same_size(plan).tiles)
    reach = shapely.union_all([shapely.Polygon(tile.outline) for tile in big]).envelope
    footprint = gs.region(big, plan.joint, reach).buffer(plan.joint / 2.0)
    # It holds every biggest tile with half a gap round it, and no more but
    # the joints between them.
    big_cells = shapely.union_all(grown(same_size(plan)))
    assert big_cells.difference(footprint.buffer(1e-6)).area < 1e-3
    assert footprint.area - big_cells.area < plan.joint * sum(
        shapely.Polygon(tile.outline).length for tile in big
    )
    # The same wall as the biggest tiles fill: nothing missing but where a
    # piece's tip is cut back on the wall's own edge, as an outline cuts it,
    # or a tip cut flat thinner than half a coil.
    edge = shapely.MultiLineString(
        [part.exterior for part in getattr(footprint, "geoms", [footprint])]
    )
    missing = footprint.difference(every)
    for piece in getattr(missing, "geoms", [missing]):
        if piece.area > 1e-3:
            assert (
                piece.distance(edge) < 1e-6 or thin(piece, job.coil_mm) or cap_tip(plan, piece)
            ), piece.bounds
    # No sliver is left out on these walls: at the edge only a tip is cut back.
    assert not any("at the wall's edge, where the" in said for said in plan.warnings), plan.warnings
    # No hole mid-wall but a corner where joints meet, thinner than half a
    # coil, or a hexagon cap's tip cut back (cap_tip), and no other hole.
    holes = [
        shapely.Polygon(ring)
        for part in getattr(every, "geoms", [every])
        for ring in part.interiors
    ]
    assert all(thin(hole, job.coil_mm) or cap_tip(plan, hole) for hole in holes), [
        hole.bounds for hole in holes if not (thin(hole, job.coil_mm) or cap_tip(plan, hole))
    ]
    assert every.difference(footprint.buffer(1e-6)).area < 1e-3
    names = [tile.name for tile in plan.tiles]
    assert len(set(names)) == len(names)
    bed = gs.bed_of(job)
    for tile in plan.tiles:
        shape = shapely.Polygon(tile.outline)
        assert shape.is_valid and not shape.interiors, tile.name
        if tile.angle is None:
            found = wo.standing(np.asarray(tile.outline), tile.edge, job, bed)
            assert found is not None, tile.name
            assert wo.prints_whole(found, shape), tile.name
            # No layer's turn crosses a piece's hollow from front to back, over air.
            assert not (tile.part and found.crossing), tile.name
        else:
            # A piece that stands on a slanted side of its own, at its angle,
            # as a tile that changes size smoothly does, its top level.
            bent = shape.convex_hull.area > shape.area * (1.0 + 1e-9) + 1e-9
            own = sm.stand(np.asarray(tile.outline), job, plan.joint, bent=bent)
            assert isinstance(own, sm.Standing), tile.name
            assert own.angle == pytest.approx(tile.angle), tile.name
        length, rise = st.tile_print_size(tile)
        assert length <= bed[0] and rise <= bed[1], tile.name


# ------------------------------------------------------------ the planner


@pytest.mark.parametrize("point", POINTS)
@pytest.mark.parametrize("name", list(SHAPES))
def test_each_shape_in_steps_covers_the_wall_exactly_with_the_gap(name: str, point) -> None:
    plan = stepped(name, point)
    keeps_every_rule(plan)
    sizes = {tile.size for tile in plan.tiles}
    assert sizes == set(range(len(sizes))) and len(sizes) >= 2
    # Every big tile asked to stay biggest is the big wall's own, untouched.
    big = {tile.outline for tile in same_size(plan).tiles}
    kept = [tile for tile in plan.tiles if tile.size == 0 and tile.cut_from is None]
    assert kept and all(tile.outline in big for tile in kept)


@pytest.mark.parametrize("name", list(SHAPES))
def test_joints_meet_every_big_tile_lined_up_with_the_smaller_ones(name: str) -> None:
    """The lattice of each smaller step is the big one's, lined up: a whole
    small tile's middle sits where the big lattice puts one, and where a
    smaller step meets a bigger one the gap runs on unbroken."""

    plan = stepped(name, POINTS[0])
    job = plan.job
    wall = gs.wall_of(job, plan.pitch_u, plan.pitch_v, plan.joint)
    for step in sorted({tile.size for tile in plan.tiles} - {0}):
        small = gs.lattice_at(job, step, (0.0, 0.0, plan.wall_w, plan.wall_h), **wall)
        assert not isinstance(small, str)
        middles = {tuple(np.round(gs.middle_of(each.outline), 6)) for each in small}
        whole = [t for t in plan.tiles if t.size == step and t.cut_from is None and not t.part]
        assert whole, step
        for tile in whole:
            assert tuple(np.round(gs.middle_of(tile.outline), 6)) in middles, tile.name
    # Each smaller tile's name is the big tile's its middle is in, with a letter.
    big = {tile.name for tile in same_size(plan).tiles}
    for tile in plan.tiles:
        if tile.size:
            stem = tile.name.rstrip("abcdefghijklmnopqrstuvwxyz")
            assert stem in big and tile.name != stem, tile.name


def test_leaning_bricks_split_exactly_but_where_sizes_change() -> None:
    plan = stepped("leaning bricks", POINTS[0])
    # Only half bricks where a size changes are cut, beside the wall's own ends
    # (cut as a wall of them all the same cuts them): none of them is a sliver.
    ends = shapely.MultiLineString(
        [[(0.0, 0.0), (0.0, plan.wall_h)], [(plan.wall_w, 0.0), (plan.wall_w, plan.wall_h)]]
    )
    cut = [
        tile
        for tile in plan.tiles
        if tile.cut_from is not None and shapely.Polygon(tile.outline).distance(ends) > 1e-6
    ]
    assert cut
    whole = max(
        shapely.Polygon(t.outline).area for t in plan.tiles if t.size == 1 and t.cut_from is None
    )
    for tile in cut:
        assert shapely.Polygon(tile.outline).area >= 0.4 * whole, tile.name


def test_a_wall_in_steps_that_stops_says_the_clays_reason() -> None:
    """Triangles and leaning bricks with a cleat, and hexagons standing on their
    bottom edge, stop before any tile is laid.  In steps, the server answered
    "Clayline couldn't finish that" for them (found on review, 2026-12-09); it
    gives the clay's reason, as the same wall all the same does."""

    from fastapi.testclient import TestClient

    from clayline.webui.app import create_app

    client = TestClient(create_app())
    for shape, said in (
        ({"shape": "triangle", "stand_on": "bottom", "rows": 6}, "Triangles have flat backs"),
        (
            {"shape": "brick", "brick_kind": "leaning", "stand_on": "bottom", "rows": 3},
            "Leaning bricks have flat backs",
        ),
        ({"shape": "hexagon", "stand_on": "bottom", "rows": 4}, "Hexagons print standing on"),
    ):
        job = {
            "wall_width_mm": 600.0,
            "columns": 6,
            "design": "cleat",
            "tile_sizes": "steps",
            "grow_point": [0.5, 0.5, 0.3],
            **shape,
        }
        answer = client.post(
            "/api/tessellations/plan", json={"blank": {"height_mm": 300.0}, "job": job}
        )
        assert answer.status_code == 200, answer.text
        body = answer.json()
        assert body["ok"] is False and body["problems"][0].startswith(said), body["problems"]


def test_sizes_on_auto_are_the_most_that_print() -> None:
    """Two rows of hexagons on a tall wall: their whole tiles allow three
    sizes, but in three sizes some pieces where the sizes meet stand on no
    edge even joined, so Sizes on auto gives two, which print, and the facts
    say two so the page draws the same steps (found on review, 2026-12-09)."""

    job = rt.TileJob(
        wall_width_mm=360.0,
        columns=3,
        rows=2,
        design="flat",
        tile_sizes="steps",
        grow_point=(0.15, 0.5, 0.35),
        shape="hexagon",
        stand_on="left",
    )
    relief = rt.blank_relief(300.0 / 360.0)
    typed = rt.plan_wall(relief, dataclasses.replace(job, sizes=3))
    assert not typed.ok and "can't stand to print on any edge" in typed.problems[0]
    auto = rt.plan_wall(relief, job)
    assert auto.ok, auto.problems
    assert {tile.size for tile in auto.tiles} == {0, 1}
    assert rt.wall_facts(auto)["sizes_most"] == 2
    two = rt.plan_wall(relief, dataclasses.replace(job, sizes=2))
    assert two.tiles == auto.tiles


@pytest.mark.parametrize("point", ((0.5, 0.5, 0.4), (0.2, 0.25, 0.25)))
def test_a_hexagon_caps_tip_cut_back_is_the_one_hole_mid_wall(point) -> None:
    """Four rows of hexagons on a wall three quarters as tall as it is wide:
    where the wall's top or bottom edge cuts a small hexagon near its point,
    the cap's tip thinner than half a coil is cut back, and with the joints
    round it leaves a hole wider than half a coil where three joints meet
    (measured 2026-12-09: 11.4 mm2 each on these walls).  The tips stay as
    built (decided for the owner as the default, 2026-12-09): every such hole
    is a cap's, and the wall keeps every other rule."""

    job = rt.TileJob(
        wall_width_mm=600.0,
        columns=6,
        rows=4,
        design="flat",
        tile_sizes="steps",
        grow_point=point,
        shape="hexagon",
        stand_on="left",
    )
    plan = rt.plan_wall(rt.blank_relief(0.75), job)
    keeps_every_rule(plan)
    every = shapely.union_all(grown(plan))
    wide = [
        shapely.Polygon(ring)
        for part in getattr(every, "geoms", [every])
        for ring in part.interiors
        if not thin(shapely.Polygon(ring), job.coil_mm)
    ]
    assert wide, "no cap's tip is cut back on this wall"
    caps = {cap_tip(plan, hole) for hole in wide}
    assert None not in caps
    assert not any("tip" in said and "cut back" in said for said in plan.warnings), plan.warnings


def test_a_typed_size_too_small_to_stand_is_the_clays_reason() -> None:
    plan = stepped("hexagons", POINTS[0], sizes=4)
    if plan.ok:
        pytest.skip("four sizes of hexagons print on this wall")
    assert "would be too small to stand and print with a" in plan.problems[0]
    assert "Use fewer sizes, or fewer tiles across or up." in plan.problems[0]


# On the last, a tip cut back mid-wall once passed for one at the wall's edge,
# a hole beside a joined piece (measured 2026-12-09).
@pytest.mark.parametrize("rows, aspect", ((3, 0.5), (4, 0.75), (3, 0.75)))
@pytest.mark.parametrize(
    "point", ((0.1, 0.15, 0.25), (0.5, 0.5, 1.0 / 3.0), (0.1, 0.2, 0.3), (0.1, 0.5, 0.25))
)
def test_tall_triangles_come_in_steps_too(rows: int, aspect: float, point) -> None:
    """Smaller triangles, their points cut flat as typed, lean more steeply
    than big ones, so beside a big one's slanted side they are cut to a long
    thin point.  Such a sliver joins the small triangle beside it, the pair's
    side running on straight along the big one's gap, so triangles 100 mm tall
    and more come in steps as shorter ones do (on 2026-12-09 these walls
    stopped, the pieces taken for too long to print)."""

    job = rt.TileJob(
        wall_width_mm=600.0,
        columns=6,
        rows=rows,
        design="flat",
        tile_sizes="steps",
        grow_point=point,
        shape="triangle",
        stand_on="bottom",
    )
    plan = rt.plan_wall(rt.blank_relief(aspect), job)
    # Rows a hundred millimetres or more apart, fired.
    assert plan.fired(plan.pitch_v) >= 100.0 - 1e-6
    keeps_every_rule(plan)
    assert {tile.size for tile in plan.tiles} == {0, 1}


THREE_SIZES = {
    "hexagons": ({"shape": "hexagon", "stand_on": "left"}, 3, 0.75, (0.1, 0.5, 0.25)),
    "triangles": ({"shape": "triangle", "stand_on": "bottom"}, 3, 0.5, (0.3, 0.6, 0.4)),
    "leaning bricks": (
        {"shape": "brick", "brick_kind": "leaning", "stand_on": "bottom"},
        3,
        0.75,
        (0.5, 0.5, 0.4),
    ),
}


@pytest.mark.parametrize("name", list(THREE_SIZES))
def test_three_sizes_keep_every_rule_and_every_tile_is_drawn(name: str) -> None:
    """A wall 900 wide and 4 across, in three sizes: every rule holds and every
    tile is drawn.  On the hexagons a cut met the wall's top edge in a bevel a
    thousandth of a millimetre long, and that tile could not be drawn
    (measured 2026-12-09)."""

    shape, rows, aspect, point = THREE_SIZES[name]
    job = rt.TileJob(
        wall_width_mm=900.0,
        columns=4,
        rows=rows,
        design="flat",
        tile_sizes="steps",
        grow_point=point,
        sizes=3,
        **shape,  # type: ignore[arg-type]
    )
    plan = rt.plan_wall(rt.blank_relief(aspect), job)
    keeps_every_rule(plan)
    assert {tile.size for tile in plan.tiles} == {0, 1, 2}
    for tile in plan.tiles:
        rt.build_tile(plan, tile.row, tile.column)


def test_corners_a_hair_apart_are_one_and_no_real_corner_is_lost() -> None:
    """A joined piece whose cuts left two pairs of corners a few millionths of
    a millimetre apart keeps all seven of its real corners."""

    joined = shapely.Polygon(
        [
            (223.842997571518, 148.500003),
            (234.6408748443054, 148.500003),
            (237.88618526365022, 198.49998607917172),
            (237.88618917350763, 198.5),
            (257.88618917350766, 198.5),
            (261.03414134559125, 150.0),
            (257.8861891735076, 101.5),
            (237.88618917350763, 101.5),
            (223.84299672892647, 148.5),
        ]
    )
    corners = wo._clean(gs._tidy(joined, 600.0), 600.0)
    assert corners is not None and len(corners) == 7
    assert shapely.Polygon(corners).symmetric_difference(joined).area < 1e-3


def test_cut_wall_takes_a_region_with_a_hole() -> None:
    """Section 9: ``cut_wall`` takes a region with holes, as around a place a
    size's tiles fill a ring.  A tile inside the hole is left out with no
    word, tiles across the hole's edge are cut and stand, and a region in two
    parts cuts each tile by both with no word about parts."""

    job = rt.TileJob(wall_width_mm=600.0, columns=6, rows=3, design="flat")
    pitch, size = 100.0, 97.0
    tiles = wo.grid_tiles(job, pitch, pitch, size, size)
    wall = shapely.box(0.0, 0.0, 6 * pitch - 3.0, 3 * pitch - 3.0)
    # The hole holds r02c03 whole with its joints, and runs halfway into the
    # tile to its right.
    hole = shapely.box(198.5, 98.5, 350.0, 198.5)
    cut = wo.cut_wall(job, tiles, wall.difference(hole), joint=3.0, grow=1.0, bed=(330.0, 710.0))
    assert cut.problems == () and cut.warnings == () and cut.left_out == ()
    names = {tile.name for tile in cut.tiles}
    assert "r02c03" not in names and len(names) == 17
    (half,) = [tile for tile in cut.tiles if tile.name == "r02c04"]
    assert half.part and half.cut_from is not None
    assert shapely.Polygon(half.outline).area == pytest.approx(47.0 * 97.0)
    assert all(not tile.part for tile in cut.tiles if tile.name != "r02c04")
    # Every piece is clear of the hole.
    assert all(shapely.Polygon(tile.outline).intersection(hole).area < 1e-6 for tile in cut.tiles)
    # A piece that would keep a hole of its own stands on no edge, and is named
    # (splitting such a piece is section 13.6's).
    inner = shapely.box(240.0, 140.0, 260.0, 160.0)
    cut = wo.cut_wall(job, tiles, wall.difference(inner), joint=3.0, grow=1.0, bed=(330.0, 710.0))
    assert cut.left_out == ("r02c03",) and len(cut.tiles) == 17
    # In two parts, each tile is cut by both, and nothing names the parts.
    # The second part starts past r0Nc04, so it holds none of it.
    parts = shapely.MultiPolygon(
        [shapely.box(-1, -1, 248.5, 300), shapely.box(398.5, -1, 600, 300)]
    )
    cut = wo.cut_wall(job, tiles, parts, joint=3.0, grow=1.0, bed=(330.0, 710.0))
    assert cut.problems == () and cut.warnings == ()
    assert sorted({tile.name[-2:] for tile in cut.tiles}) == ["01", "02", "03", "05", "06"]
    assert sum(1 for tile in cut.tiles if tile.part) == 3


# ------------------------------------------------------------ places


PLACES = {
    "dot": {"kind": "point", "x": 0.25, "y": 0.5, "reach": 0.25},
    "oval": {"kind": "oval", "x": 0.6, "y": 0.5, "w": 0.15, "h": 0.4, "turn": 15, "reach": 0.2},
    "box": {
        "kind": "box",
        "x": 0.3,
        "y": 0.4,
        "w": 0.2,
        "h": 0.3,
        "round": 0.2,
        "turn": 0,
        "reach": 0.2,
    },
    "polygon": {
        "kind": "polygon",
        "x": 0.7,
        "y": 0.6,
        "w": 0.15,
        "h": 0.25,
        "sides": 5,
        "round": 0.0,
        "turn": 0,
        "reach": 0.2,
    },
    "drawn": {
        "kind": "shape",
        "x": 0.45,
        "y": 0.5,
        "points": [[0.35, 0.3], [0.55, 0.35], [0.5, 0.7]],
        "smooth": False,
        "turn": 0,
        "reach": 0.2,
    },
}


@pytest.mark.parametrize("name", list(SHAPES))
def test_places_of_every_kind_keep_their_tiles_biggest(name: str) -> None:
    for kind, place in PLACES.items():
        job = rt.TileJob(
            wall_width_mm=600.0,
            columns=6,
            design="flat",
            tile_sizes="steps",
            grow_fields=size_fields.read([place, PLACES["dot"]] if kind != "dot" else [place]),
            **SHAPES[name],  # type: ignore[arg-type]
        )
        plan = rt.plan_wall(rt.blank_relief(0.5), job)
        keeps_every_rule(plan)
        big = same_size(plan).tiles
        sizer = size_fields.Sizer.of(job, plan.wall_w, plan.wall_h)
        middles = np.array([gs.middle_of(tile.outline) for tile in big])
        held = sizer.inside(middles[:, 0], middles[:, 1])
        kept = {tile.outline for tile in plan.tiles if tile.size == 0}
        for tile, inside in zip(big, held, strict=True):
            if inside:
                # A big tile whose middle a place holds stays the biggest:
                # whole, or with a small piece joined on.
                assert tile.outline in kept or any(
                    t.size == 0 and t.name == tile.name for t in plan.tiles
                ), (kind, tile.name)


# ------------------------------------------------------------ the page


_LIVE = r"""
  out.cases = CASES.map((each) => wall.liveTiles(each.job, each.wall, each.sizes, each.big));
"""


def test_the_page_works_out_the_same_steps_as_the_planner() -> None:
    cases, plans = [], []
    for name in SHAPES:
        for point in POINTS:
            plan = stepped(name, point)
            assert plan.ok, (name, point, plan.problems)
            facts = rt.wall_facts(plan)
            sizes = len(facts["sizes"])
            job = {
                **{key: value for key, value in SHAPES[name].items()},
                "tile_sizes": "steps",
                "grow_point": list(point),
                "columns": 6,
                "joint_mm": plan.job.joint_mm,
                "outline": "rectangle",
            }
            cases.append(
                {"job": job, "wall": facts["wall_fired"], "sizes": sizes, "big": facts["steps_big"]}
            )
            plans.append(plan)
    out = _run(_LIVE, CASES=cases)
    for plan, case, live in zip(plans, cases, out["cases"], strict=True):
        big = same_size(plan).tiles
        steps = gs.big_steps(plan.job, big, case["sizes"] - 1, plan.wall_w, plan.wall_h, plan.joint)
        assert live["steps"] == steps, case["job"]
        kept = sorted(
            tuple(round(v, 6) for corner in outline for v in corner) for outline in live["tiles"]
        )
        theirs = sorted(
            tuple(round(plan.fired(v), 6) for corner in tile.outline for v in corner)
            for tile, step in zip(big, steps, strict=True)
            if step == 0
        )
        assert kept == theirs, case["job"]
        assert len(live["cut"]) == sum(1 for step in steps if step)


def test_the_page_works_out_the_same_steps_as_the_planner_for_places_of_every_kind() -> None:
    """Ovals, boxes, polygons and drawn places, each with a dot, as well as the
    one dot: the page's live drawing keeps the same big tiles whole and lays
    the same ones smaller as the planner does."""

    cases, plans = [], []
    for name in SHAPES:
        for kind, place in PLACES.items():
            places = [place, PLACES["dot"]] if kind != "dot" else [place]
            job = rt.TileJob(
                wall_width_mm=600.0,
                columns=6,
                design="flat",
                tile_sizes="steps",
                grow_fields=size_fields.read(places),
                **SHAPES[name],  # type: ignore[arg-type]
            )
            plan = rt.plan_wall(rt.blank_relief(0.5), job)
            assert plan.ok, (name, kind, plan.problems)
            facts = rt.wall_facts(plan)
            sent = {
                **SHAPES[name],
                "tile_sizes": "steps",
                "grow_fields": places,
                "columns": 6,
                "joint_mm": plan.job.joint_mm,
                "outline": "rectangle",
            }
            sizes = len(facts["sizes"])
            big = facts["steps_big"]
            cases.append({"job": sent, "wall": facts["wall_fired"], "sizes": sizes, "big": big})
            plans.append(plan)
    out = _run(_LIVE, CASES=cases)
    for plan, case, live in zip(plans, cases, out["cases"], strict=True):
        assert live is not None, case["job"]
        big = same_size(plan).tiles
        steps = gs.big_steps(plan.job, big, case["sizes"] - 1, plan.wall_w, plan.wall_h, plan.joint)
        assert live["steps"] == steps, case["job"]
        # The planner lays a big tile smaller exactly where the page does.
        laid = {tile.name for tile in plan.tiles if tile.size == 0}
        assert {tile.name for tile, step in zip(big, steps, strict=True) if step == 0} == laid


_OFFERED = r"""
  await smallWall(6, 3, 600);
  const choices = () => $$('input[name="tessTileSizes"]')
    .map((radio) => [radio.value, radio.checked, radio.disabled, radio.closest("label").title]);
  out.shapes = {};
  for (const [shape, extra] of SHAPES) {
    click(`input[name="tessShape"][value="${shape}"]`);
    await settle(800);
    if (extra) {
      click(`input[name="${extra[0]}"][value="${extra[1]}"]`);
      await settle(800);
    }
    const seen = { choices: choices() };
    click('input[name="tessTileSizes"][value="steps"]');
    await settle(800);
    press("pointerdown", 150, 75);
    letGo(150, 75);
    await settle(4000);
    const plan = wall.state().plan;
    seen.hint = words("#tessStepsHint");
    seen.ok = plan.ok;
    seen.problems = plan.problems;
    seen.cut = plan.tiles.filter((tile) => tile.cut).length;
    seen.drawn = $$("#tessWallGrid .tess-tile-cut").length;
    seen.job = jobs().at(-1);
    // While the dot's Reach moves, the regions are drawn on the page.
    const [across, up, reach] = wall.state().job.grow_point;
    press("pointerdown", (across + reach) * 300, (1 - up) * 150);
    // Drawn in, so more of the big tiles are laid smaller.
    press("pointermove", (across + reach) * 300 - 10, (1 - up) * 150);
    press("pointermove", (across + reach) * 300 - 20, (1 - up) * 150);
    seen.live = {
      readout: words("#tessGridReadout"),
      whole: Boolean($("#tessWallGrid .tess-grow-live")),
      smaller: Boolean($("#tessWallGrid .tess-grow-live-cut")),
    };
    letGo((across + reach) * 300 - 20, (1 - up) * 150);
    await settle(4000);
    click('input[name="tessTileSizes"][value="same"]');
    await settle(800);
    out.shapes[shape + (extra ? `-${extra[1]}` : "")] = seen;
  }
"""


def test_the_page_offers_in_steps_for_every_shape_and_draws_the_cut_pieces_lighter() -> None:
    from test_tessellations_graded import _PRESS

    shapes = [
        ["hexagon", None],
        ["triangle", None],
        ["brick", ["tessBrickKind", "leaning"]],
    ]
    out = _run(_PRESS + _OFFERED, SHAPES=shapes)
    nouns = {"hexagon": "hexagons", "triangle": "triangles"}
    nouns["brick"] = "bricks"
    for key, seen in out["shapes"].items():
        shape = key.split("-")[0]
        steps = next(choice for choice in seen["choices"] if choice[0] == "steps")
        assert steps[2] is False and steps[3] == "", key
        assert seen["job"]["tile_sizes"] == "steps", key
        assert seen["ok"] is True, (key, seen["problems"])
        assert seen["hint"].endswith(f"Where sizes meet, {nouns[shape]} are cut to fit."), key
        assert seen["cut"] > 0 and seen["drawn"] == 1, key
        live = seen["live"]
        assert live["smaller"] is True and " sizes · " in live["readout"], key


_GREYED = r"""
  await smallWall(6, 3, 600);
  out.greyed = {};
  for (const [shape, extra] of SHAPES) {
    click(`input[name="tessShape"][value="${shape}"]`);
    await settle(800);
    if (extra) {
      click(`input[name="${extra[0]}"][value="${extra[1]}"]`);
      await settle(800);
    }
    const radio = $('input[name="tessTileSizes"][value="steps"]');
    const named = shape + (extra ? `-${extra[1]}` : "");
    out.greyed[named] = [radio.disabled, radio.closest("label").title];
  }
"""


def test_diamonds_and_fish_scales_stay_one_size_with_the_clays_reason() -> None:
    """Where the sizes meet, some of the pieces of diamonds (beside their flat
    points) and of fish scales (whose small rounds never lie along a big
    one's) stand on no edge even joined (plan, section 3, as built): In steps
    is greyed with that reason and what brings it back, and a job asking for
    it is all the same."""

    from clayline.webui import tessellations_work as tw

    for shape in ({"shape": "diamond", "diamond_kind": "tall"}, {"shape": "fish_scale"}):
        job, problems = tw._job({**shape, "tile_sizes": "steps", "grow_point": [0.5] * 3})
        assert problems == [] and job is not None
        assert job.tile_sizes == "same" and job.grow_point is None
    shapes = [
        ["diamond", ["tessDiamondKind", "tall"]],
        ["diamond", ["tessDiamondKind", "wide"]],
        ["fish_scale", None],
    ]
    out = _run(_GREYED, SHAPES=shapes)
    back = " Choose rectangles, bricks, triangles or hexagons to use In steps."
    for key, (disabled, title) in out["greyed"].items():
        assert disabled is True, key
        start = "Fish scales don't" if key == "fish_scale" else "Diamonds don't"
        assert title.startswith(start + " come in steps: "), (key, title)
        assert "can't stand to print on any edge, even joined" in title, (key, title)
        assert title.endswith(back), (key, title)


# ------------------------------------------------------------ rectangles and level bricks


def _digest(plan: rt.WallPlan) -> str:
    facts = rt.wall_facts(plan)
    tiles = [
        (t.name, t.row, t.column, [list(p) for p in t.outline], t.edge, t.part, t.size)
        for t in plan.tiles
    ]
    text = json.dumps({"facts": facts, "tiles": tiles}, sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


# Worked on claude/tess-merge at 28221c8, with the shallowest wall (Depth)
# merged and before any other shape came in steps; the walls are the same
# after it (re-taken 2026-12-09: Depth moved the facts, not the tiles).
AS_THEY_WERE = {
    "rectangles 0": "0245e0d5ab8f94ce",
    "rectangles 1": "eccabc2ddf0369e8",
    "rectangles 2": "1fef13719bfe18ef",
    "rectangles 3": "935d2cdf0fe0fce5",
    "rectangles 4": "fff7c9b9c7631a62",
    "rectangles 5": "341dd4d55c372e71",
    "rectangles 6": "7dd03c18504acd4c",
    "rectangles 7": "dc86b28fdb32ff09",
    "level bricks 0": "1c70d8e96966b433",
    "level bricks 1": "c4ee28436807854e",
    "level bricks 2": "3f7eda2b8dfc7299",
    "level bricks 3": "4e18de5aab35542b",
    "level bricks 4": "ee5986d50c5fd322",
    "level bricks 5": "bfcf8ab2f357e777",
    "level bricks 6": "3dd452d7431c29b9",
    "level bricks 7": "e3f083073b26f7f5",
}


@pytest.mark.parametrize("name", list(SHAPES))
def test_the_sheet_says_how_each_piece_stands(name: str) -> None:
    """Each piece standing on another edge is named under that edge, and each
    standing on a slanted side of its own is named as such; hexagon pieces are
    never called part bricks (found on review, 2026-12-09)."""

    import re

    plan = stepped(name, POINTS[0])
    look = rt.wall_look(plan, max_cells=40_000)
    text = re.sub(r"<[^>]+>", "", rt.tile_sheet_html(plan, look, b"x"))
    if plan.job.shape != "brick":
        assert "part bricks" not in text
    edge = plan.job.stand_on
    for tile in plan.tiles:
        if tile.angle is not None:
            line = text[text.find("stand on a slanted side of their own") :]
            assert tile.name in line.split(".")[0], tile.name
        elif tile.cut_from is not None and tile.edge != edge:
            start = text.find(f"sizes meet stand on their {tile.edge} edge instead")
            assert start >= 0 and tile.name in text[start:].split(".")[0], tile.name


def test_walls_with_nothing_new_chosen_say_what_they_said() -> None:
    """Two walls whose words moved while every shape came in steps, found on
    review (2026-12-09): wide diamonds cut by an oval lost their name on the
    sheet, and Smoothly hexagons with a cleat came to say that In steps keeps
    the cleat on every tile, which hexagons in steps don't."""

    job = rt.TileJob(
        wall_width_mm=600.0,
        columns=6,
        rows=4,
        design="flat",
        outline="oval",
        shape="diamond",
        diamond_kind="wide",
    )
    plan = rt.plan_wall(rt.blank_relief(0.5), job)
    assert rt._layout_words(plan).startswith("4 rows of wide diamonds, cut to an oval")
    job = rt.TileJob(
        wall_width_mm=600.0,
        columns=6,
        rows=4,
        design="cleat",
        shape="hexagon",
        stand_on="left",
        tile_sizes="smooth",
        grow_point=(0.4, 0.5, 0.3),
    )
    plan = rt.plan_wall(rt.blank_relief(0.5), job)
    said = [line for line in plan.warnings if "keeps" in line]
    assert said and all("In steps" not in line for line in said), said
    assert any("All the same keeps it on every tile." in line for line in said), said


def test_rectangles_and_level_bricks_in_steps_are_as_they_were() -> None:
    walls = {
        "rectangles": {"columns": 6, "rows": 3},
        "level bricks": {"shape": "brick", "columns": 4, "rows": 6, "wall_width_mm": 1200.0},
    }
    for name, asked in walls.items():
        for k, (point, design) in enumerate((p, d) for d in ("flat", "cleat") for p in POINTS):
            job = rt.TileJob(
                **{"wall_width_mm": 600.0, "design": design, **asked},  # type: ignore[arg-type]
                tile_sizes="steps",
                grow_point=point,
            )
            plan = rt.plan_wall(rt.blank_relief(0.5), job)
            assert _digest(plan) == AS_THEY_WERE[f"{name} {k}"], (name, point, design)


# ------------------------------------------------------------ a real save


@pytest.fixture(scope="module")
def saved(tmp_path_factory: pytest.TempPathFactory) -> dict:
    from test_wall_clay import asked_with, print_of, saved, wall_payload

    from clayline.webui import tessellations_work as tw
    from clayline.webui.app import wall_tile_print_file

    asked = asked_with(None)
    studio = tw.Tessellations(print_file=wall_tile_print_file)
    found = {}
    for name, shape in SAVED.items():
        job = {
            "wall_width_mm": 360.0,
            "columns": 3,
            "design": "flat",
            "tile_sizes": "steps",
            "grow_point": [0.15, 0.5, 0.35],
            "sizes": 2,
            **shape,
        }
        payload = wall_payload(job, None, height=SAVED_HEIGHT[name])
        planned = studio.plan({**payload, "print": print_of(asked)})
        status = saved(studio, payload, asked, tmp_path_factory.mktemp(name.replace(" ", "-")))
        found[name] = {"planned": planned, "status": status}
    return found


# Each shape on a smaller wall, 360 by 180 and 3 across, with rows few enough
# that two sizes print there.
SAVED_ROWS = {"hexagons": 2, "triangles": 3, "leaning bricks": 2}
SAVED = {name: {**shape, "rows": SAVED_ROWS[name]} for name, shape in SHAPES.items()}
SAVED_HEIGHT = {name: 180.0 for name in SHAPES}
# Hexagons tall enough for a cleat: the tiles that keep the biggest size hang
# by their own band, each on a short rail of its own.
SAVED["hung hexagons"] = {"shape": "hexagon", "rows": 2, "stand_on": "left", "design": "cleat"}
SAVED_HEIGHT["hung hexagons"] = 300.0
# Triangles a hundred millimetres tall: slivers beside a big one's slanted
# side join the small triangle beside them, the pair's side drawn taut along
# the big one's gap.
SAVED["tall triangles"] = {"shape": "triangle", "rows": 2, "stand_on": "bottom"}
SAVED_HEIGHT["tall triangles"] = 200.0


def furthest_in(status: dict) -> dict[str, float]:
    """For each print file a save made, how far at most any coil sits from the
    nearest clay of the layer below it."""

    from test_tessellations_risk import furthest_from_the_coil_below

    folder = Path(status["folder"])
    return {
        path.stem.removeprefix("wall-"): furthest_from_the_coil_below(path.read_bytes())
        for path in sorted(folder.glob("*.gcode"))
    }


@pytest.mark.parametrize("name", list(SAVED))
def test_a_real_save_of_each_shape_in_steps_prints_with_no_layer_over_air(
    saved: dict, name: str
) -> None:
    from clayline import tile_sag

    planned, status = saved[name]["planned"], saved[name]["status"]
    assert planned["ok"] is True, planned["problems"]
    assert status["state"] == "finished", status
    made = status["print_files"]
    count = planned["facts"]["tiles"]
    assert made["made"] == count and made["without"] == []
    folder = Path(status["folder"])
    assert len(list(folder.glob("*.gcode"))) == count
    assert len(list(folder.glob("*.obj"))) == count
    sheet = (folder / status["sheet"]).read_text(encoding="utf-8")
    assert "cut to fit where sizes meet" in sheet
    assert "A smaller tile has the name of the big tile its middle is in" in sheet
    assert any(tile.get("cut") for tile in planned["tiles"])
    if SAVED[name].get("design") == "cleat":
        rail = planned["facts"]["rail"]
        assert rail["pieces"] and rail["flat_tiles"] > 0, rail
    # No layer over air: in every file each coil lies within what a coil
    # holds of the nearest clay of the layer below.
    limit = tile_sag.sag_limit(5.0, None)
    furthest = furthest_in(status)
    assert len(furthest) == count
    assert 0.0 < max(furthest.values()) <= limit, furthest
    # Mesh Mode's own last check warns on nothing.  The flat hexagon wall's
    # caps, where the wall's top and bottom edges cut a small hexagon near its
    # point, once warned there though their coils lay on clay; that check now
    # measures from the nearest clay below, as the wall's red does (merged
    # 2026-12-09).  And at the wall's least depth every cut piece keeps its
    # tip: at two coils deep a triangle's and a leaning brick's cut pieces
    # lost their last layers, too small for a ring of clay (2026-12-09).
    assert made["warned"] == [], made["warned"]


def test_pieces_standing_on_a_slanted_side_of_their_own_are_saved(saved: dict) -> None:
    """At least one saved wall has a piece standing at its own angle, and no
    such piece's print file is warned about (its coils are measured above)."""

    angled = [
        (name, tile["name"])
        for name, found in saved.items()
        for tile in found["planned"]["tiles"]
        if tile.get("angle") is not None
    ]
    assert angled
    for name, tile in angled:
        assert tile not in saved[name]["status"]["print_files"]["warned"], (name, tile)


def test_a_wall_in_steps_typed_too_shallow_for_its_cut_pieces_says_why() -> None:
    """Hexagons, triangles and leaning bricks in steps keep two coils' room,
    as a wall cut to an outline does, so the tips of the pieces cut to fit
    where sizes meet print whole (2026-12-09); typed shallower, the wall says
    why, and a wall all the same keeps the shallowest depth."""

    for name in ("hexagons", "triangles", "leaning bricks"):
        asked = {"wall_width_mm": 360.0, "columns": 3, "design": "flat", **SAVED[name]}
        same = rt.plan_wall(rt.blank_relief(0.5), rt.TileJob(**asked))  # type: ignore[arg-type]
        stepped_job = rt.TileJob(
            **asked,  # type: ignore[arg-type]
            tile_sizes="steps",
            grow_point=(0.15, 0.5, 0.35),
            sizes=2,
        )
        steps = rt.plan_wall(rt.blank_relief(0.5), stepped_job)
        assert not steps.problems, steps.problems
        coil = stepped_job.coil_mm
        assert steps.body == pytest.approx(same.body + 2.0 * coil), name
        typed = steps.fired(steps.body) - 1.0
        shallow = rt.plan_wall(
            rt.blank_relief(0.5), dataclasses.replace(stepped_job, body_depth_mm=typed)
        )
        said = [line for line in shallow.problems if "tips of the pieces cut to fit" in line]
        assert said and said[0].startswith("These tiles in steps need a depth of at least"), (
            shallow.problems
        )
