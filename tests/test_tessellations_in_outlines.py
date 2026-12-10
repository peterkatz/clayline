"""Sizes inside outlines (requested 2026-12-08;
docs/plan-size-fields-and-outline-shapes.md, section 6).

Every shape comes In steps inside every outline, and every shape Smoothly
takes changes size smoothly inside one too.  Rectangles and level bricks are
split first and cut by the outline after, as before; hexagons, triangles and
leaning bricks are cut to the outline as each size is laid, the outline being
the wall's own edge; tiles that change size smoothly are pushed and cut by the
outline instead of the wall's rectangle.  Each is tried inside an oval, a
drawn outline with a notch, and a wall in two parts: its tiles cover the
outline exactly with the gap, every piece stands and fits the bed, and a real
save makes a print file for every tile with no layer over air.  Rectangles in
steps inside an outline are built exactly as before.
"""

from __future__ import annotations

import dataclasses
import functools
import hashlib
import json
import math
import re
import types
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import shapely
from test_tessellations_pins import leaning_relief

from clayline import graded_shapes as gs
from clayline import relief_tiles as rt
from clayline import shaped_tiles as st
from clayline import size_fields, tile_sag
from clayline import smooth_tiles as sm
from clayline import wall_outlines as wo

# A drawn outline with a notch from the top, in wall millimetres of a wall
# 600 wide; and a wall in two parts, an oval and a turned box with round
# corners, as shares of the wall.
DRAWN = (
    (40.0, 20.0),
    (560.0, 20.0),
    (560.0, 340.0),
    (330.0, 340.0),
    (300.0, 150.0),
    (270.0, 340.0),
    (40.0, 340.0),
)
TWO = (
    {"kind": "oval", "x": 0.25, "y": 0.5, "w": 0.42, "h": 0.8, "turn": 0.0},
    {"kind": "box", "x": 0.76, "y": 0.5, "w": 0.4, "h": 0.7, "turn": 10.0, "round": 0.3},
)
OUTLINES: dict[str, dict[str, Any]] = {
    "oval": {"outline": "oval"},
    "drawn": {"outline": "drawn", "outline_points": DRAWN},
    "two parts": {"outline": "drawn", "outline_shapes": TWO},
}
# Each shape cut to fit where sizes meet, as the page's starting wall lays it.
SHAPES: dict[str, dict[str, Any]] = {
    "hexagons": {"shape": "hexagon", "rows": 4, "stand_on": "left"},
    "triangles": {"shape": "triangle", "rows": 6, "stand_on": "bottom"},
    "leaning bricks": {"shape": "brick", "brick_kind": "leaning", "rows": 3, "stand_on": "bottom"},
}
POINT = (0.4, 0.55, 0.3)


@functools.cache
def stepped(shape: str, outline: str) -> rt.WallPlan:
    """A wall 600 wide and 360 tall, 6 across, in steps about a dot, cut to an outline."""

    job = rt.TileJob(
        wall_width_mm=600.0,
        columns=6,
        design="flat",
        tile_sizes="steps",
        grow_point=POINT,
        **SHAPES[shape],
        **OUTLINES[outline],
    )
    return rt.plan_wall(rt.blank_relief(0.6), job)


def region(plan: rt.WallPlan) -> Any:
    return wo.outline_region(plan.outline_parts or (plan.outline,))


def thin(piece: Any, coil: float) -> bool:
    """Thinner than half a coil: a tip cut flat, or the corner where joints meet."""

    return bool(piece.buffer(-coil / 4.0).is_empty)


def keeps_the_outline(plan: rt.WallPlan, *, cut_after: bool = False) -> None:
    """A wall inside an outline: every tile inside it and the gap apart, its
    tiles and the joints between them covering the outline but for notches at
    the outline (a tip cut back, a piece left out and named) and tips thinner
    than half a coil, never a hole mid-wall; each piece stands and fits the
    bed; names are all different.  ``cut_after`` is a wall split first and
    cut by the outline after (rectangles and level bricks in steps): its part
    tiles stand by the outline's own cut, which prefers against a layer's
    turn crossing the hollow but takes one where no edge does without, as it
    does on a wall of tiles all the same (docs/plan-wall-outlines.md)."""

    assert plan.ok, plan.problems
    job = plan.job
    inside = region(plan)
    grown_outline = inside.buffer(1e-6)
    shapes = [shapely.Polygon(tile.outline) for tile in plan.tiles]
    for tile, shape in zip(plan.tiles, shapes, strict=True):
        assert shape.is_valid and not shape.interiors, tile.name
        assert grown_outline.contains(shape), tile.name
    # Changing size smoothly, a corner bent by less than a tenth of a layer
    # where the grid's line kinks is taken off (smooth_tiles._BEND_LAYERS), and
    # corners a hair apart are one: the gap moves by no more than a whole
    # wall's test allows (test_tessellations_smooth_shapes.keeps_every_rule).
    slack = 0.1 * job.layer_mm + 0.01 if rt.is_smooth(job) else 0.0
    tree = shapely.STRtree(shapes)
    near = tree.query(shapes, predicate="dwithin", distance=plan.joint * (1.0 - 1e-6))
    close = [
        (plan.tiles[a].name, plan.tiles[b].name)
        for a, b in zip(*near, strict=True)
        if a < b and shapes[a].distance(shapes[b]) < plan.joint * (1.0 - 1e-6) - 1e-6 - slack
    ]
    assert close == [], close
    every = shapely.union_all(
        [
            shape.buffer(plan.joint / 2.0 + slack / 2.0 + 1e-6, join_style="mitre")
            for shape in shapes
        ]
    )
    edge = inside.boundary
    missing = inside.difference(every)
    for piece in getattr(missing, "geoms", [missing]):
        if piece.area > 1e-3:
            assert piece.distance(edge) < 1e-6 or thin(piece, job.coil_mm), piece.bounds
    held = every.intersection(inside)
    holes = [
        shapely.Polygon(ring)
        for part in getattr(held, "geoms", [held])
        if part.geom_type == "Polygon"
        for ring in part.interiors
    ]
    assert all(thin(hole, job.coil_mm) for hole in holes), [
        hole.bounds for hole in holes if not thin(hole, job.coil_mm)
    ]
    names = [tile.name for tile in plan.tiles]
    assert len(set(names)) == len(names)
    if plan.left_out:
        # Named as an outline's cut names them, the first few by name.
        said = [line for line in plan.warnings if "at the outline" in line and "left out" in line]
        assert said and plan.left_out[0] in said[0], plan.warnings
    bed = gs.bed_of(job)
    held = tile_sag.sag_limit(job.coil_mm, None)
    for tile, shape in zip(plan.tiles, shapes, strict=True):
        if tile.angle is None:
            found = wo.standing(np.asarray(tile.outline), tile.edge, job, bed)
            assert found is not None, tile.name
            assert wo.prints_whole(found, shape), tile.name
            # No layer's turn crosses a piece's hollow from front to back, over
            # air, nor steps in past the clay below it.
            if not cut_after:
                assert not (tile.part and found.crossing), tile.name
                assert not tile.part or found.inward <= held + 1e-9, tile.name
        else:
            # At its own angle, its top level; a piece the outline cuts at a
            # slant its layers can't follow with its top left level however
            # far the slant runs, as a part tile the wall's edge cuts.
            bent = shape.convex_hull.area > shape.area * (1.0 + 1e-9) + 1e-9
            points = np.asarray(tile.outline)
            cut = held if tile.part else None
            own = sm.stand(points, job, plan.joint, bent=bent, held=cut)
            if not isinstance(own, sm.Standing):
                own = sm.stand(points, job, plan.joint, bent=bent, loose=True, held=cut)
                assert isinstance(own, sm.Standing), tile.name
                assert shape.distance(edge) < 1e-6, tile.name
            # As it prints at its angle: on the bed along four coils or more,
            # four layers tall or more, never stepping in past the clay below.
            printed, _start, _bed = sm.in_print(points, float(tile.angle))
            on_bed = np.flatnonzero(printed[:, 1] < 1e-6)
            assert len(on_bed) == 2, tile.name
            assert np.ptp(printed[on_bed, 0]) >= 4.0 * job.coil_mm - 1e-9, tile.name
            kept = st.printed_rise(plan, tile)
            assert kept >= 4.0 * job.layer_mm - 1e-9, tile.name
            as_laid = types.SimpleNamespace(angle=tile.angle, rise=kept)
            assert gs._steps_in(tile.outline, as_laid, job) <= held + 1e-9, tile.name
        length, rise = st.tile_print_size(tile)
        assert length <= bed[0] and rise <= bed[1], tile.name


# ------------------------------------------------------------ in steps


def missing(plan: rt.WallPlan) -> float:
    """How much of the outline neither a tile nor the joints between them cover."""

    grown = shapely.union_all(
        [
            shapely.Polygon(tile.outline).buffer(plan.joint / 2.0 + 1e-6, join_style="mitre")
            for tile in plan.tiles
        ]
    )
    return float(region(plan).difference(grown).area)


@pytest.mark.parametrize("outline", list(OUTLINES))
@pytest.mark.parametrize("shape", list(SHAPES))
def test_each_shape_in_steps_fills_each_outline(shape: str, outline: str) -> None:
    plan = stepped(shape, outline)
    assert rt.is_graded(plan.job)
    keeps_the_outline(plan)
    # It leaves out of the outline little more than the same wall all one
    # size does: a piece the outline cuts at a slant stands with its top
    # level rather than being left out.
    same = rt.plan_wall(
        rt.blank_relief(0.6),
        dataclasses.replace(plan.job, tile_sizes="same", grow_point=None),
    )
    assert same.ok, same.problems
    assert missing(plan) <= missing(same) + 0.01 * region(plan).area
    assert len({tile.size for tile in plan.tiles}) >= 2
    assert any(tile.cut_from is not None for tile in plan.tiles)
    facts = rt.wall_facts(plan)
    assert facts["sizes_most"] == len({tile.size for tile in plan.tiles})
    words = rt._layout_words(plan)
    assert "where sizes meet or at the outline" in words
    assert ("cut to an oval" if outline == "oval" else "cut to a drawn outline") in words
    if outline == "two parts":
        assert plan.outline_parts and "in 2 parts" in words
    # Every tile is made: a piece pinched narrower than a coil where two
    # slivers meet could not be (found 2026-12-09, triangles changing size
    # smoothly in the drawn outline).
    for tile in plan.tiles:
        mesh = rt.build_tile(plan, tile.row, tile.column)
        assert len(mesh.faces) > 0, tile.name


def test_a_big_tile_the_outline_cuts_in_two_names_its_second_piece() -> None:
    # The drawn outline's notch cuts a big triangle in two from above.
    plan = stepped("triangles", "drawn")
    second = [tile for tile in plan.tiles if tile.name.endswith("-2")]
    assert second
    names = {tile.name for tile in plan.tiles}
    for tile in second:
        stem = tile.name.removesuffix("-2")
        assert stem in names and tile.size == 0, tile.name
        assert tile.cut_from is not None


@pytest.mark.parametrize("design", ["flat", "cleat"])
@pytest.mark.parametrize("outline", list(OUTLINES))
def test_level_bricks_in_steps_fill_each_outline(outline: str, design: str) -> None:
    # Level bricks in steps are split as on the whole wall and cut by the
    # outline after, as rectangles in steps are (plan, section 6).  With a
    # cleat a piece the outline cut stands on its other upright edge where it
    # keeps the groove there; one whose tip, cut back, left a sliver on top
    # no wider than a coil could not be made (found 2026-12-09).
    job = rt.TileJob(
        wall_width_mm=600.0,
        columns=6,
        rows=3,
        design=design,
        shape="brick",
        stand_on="bottom" if design == "flat" else "left",
        tile_sizes="steps",
        grow_point=POINT,
        **OUTLINES[outline],
    )
    plan = rt.plan_wall(rt.blank_relief(0.6), job)
    assert rt.is_graded(plan.job)
    keeps_the_outline(plan, cut_after=True)
    assert len({tile.size for tile in plan.tiles}) >= 2
    same = rt.plan_wall(
        rt.blank_relief(0.6), dataclasses.replace(job, tile_sizes="same", grow_point=None)
    )
    assert same.ok, same.problems
    assert missing(plan) <= missing(same) + 0.01 * region(plan).area
    words = rt._layout_words(plan)
    assert "split into two courses of smaller bricks" in words
    for tile in plan.tiles:
        mesh = rt.build_tile(plan, tile.row, tile.column)
        assert len(mesh.faces) > 0, tile.name


# ------------------------------------------------------------ smoothly

# Every shape Smoothly takes, as the page starts it: the rows and the Reach.
SMOOTH: dict[str, tuple[dict[str, Any], float]] = {
    "rectangles": ({"shape": "rectangle", "rows": 3, "stand_on": "bottom"}, 1.0 / 3.0),
    "level bricks": ({"shape": "brick", "rows": 3, "stand_on": "bottom"}, 1.0 / 3.0),
    "leaning bricks": (
        {"shape": "brick", "brick_kind": "leaning", "rows": 3, "stand_on": "bottom"},
        0.5,
    ),
    "hexagons": ({"shape": "hexagon", "rows": 4, "stand_on": "left"}, 1.0 / 3.0),
    "triangles": ({"shape": "triangle", "rows": 6, "stand_on": "bottom"}, 0.5),
    "tall diamonds": (
        {"shape": "diamond", "diamond_kind": "tall", "rows": 6, "stand_on": "bottom"},
        0.5,
    ),
}


@functools.cache
def smoothly(shape: str, outline: str) -> rt.WallPlan:
    """A wall 600 wide and 360 tall, 6 across, changing size smoothly about a
    dot, cut to an outline."""

    asked, reach = SMOOTH[shape]
    job = rt.TileJob(
        wall_width_mm=600.0,
        columns=6,
        design="flat",
        tile_sizes="smooth",
        grow_point=(POINT[0], POINT[1], reach),
        **asked,
        **OUTLINES[outline],
    )
    return rt.plan_wall(rt.blank_relief(0.6), job)


@pytest.mark.parametrize("outline", list(OUTLINES))
@pytest.mark.parametrize("shape", list(SMOOTH))
def test_each_shape_smoothly_fills_each_outline(shape: str, outline: str) -> None:
    plan = smoothly(shape, outline)
    assert rt.is_smooth(plan.job)
    keeps_the_outline(plan)
    assert all(tile.angle is not None for tile in plan.tiles)
    # The tiles change size: the biggest whole tile a fifth bigger or more
    # than the smallest.
    areas = sorted(shapely.Polygon(tile.outline).area for tile in plan.tiles if not tile.part)
    assert areas and areas[-1] > 1.2 * areas[0]
    # What the outline loses is only pieces at it, each named.
    lost = region(plan).difference(
        shapely.union_all([shapely.Polygon(tile.outline).buffer(plan.joint) for tile in plan.tiles])
    )
    if lost.area > 1.0:
        assert plan.left_out, lost.area
    words = rt._layout_words(plan)
    assert ("cut to an oval" if outline == "oval" else "cut to a drawn outline") in words
    # Every tile is made: a piece pinched narrower than a coil where two
    # slivers meet could not be (found 2026-12-09, triangles changing size
    # smoothly in the drawn outline).
    for tile in plan.tiles:
        mesh = rt.build_tile(plan, tile.row, tile.column)
        assert len(mesh.faces) > 0, tile.name


# ------------------------------------------------------------- hangers

# The page starts a wall on the Cleat tile: each way inside each outline with
# a cleat, for the shapes that take one.
CLEATED = [("steps", "hexagons", outline) for outline in OUTLINES] + [
    ("smooth", shape, outline)
    for shape in ("rectangles", "level bricks", "hexagons")
    for outline in OUTLINES
]


@pytest.mark.parametrize(("way", "shape", "outline"), CLEATED)
def test_each_way_inside_an_outline_hangs_with_a_cleat(way: str, shape: str, outline: str) -> None:
    plan = smoothly(shape, outline) if way == "smooth" else stepped(shape, outline)
    asked = dataclasses.replace(plan.job, design="cleat", stand_on="left")
    cleated = rt.plan_wall(rt.blank_relief(0.6), asked)
    keeps_the_outline(cleated)
    facts = rt.wall_facts(cleated)
    # Each tile the sheet hangs on a rail is built with its hanger, and the
    # rest are flat, said by name or by count.
    hung = {piece["tile"] for piece in facts.get("rail", {}).get("pieces", [])}
    by_name = {tile.name: tile for tile in cleated.tiles}
    assert hung <= set(by_name)
    for name in hung:
        assert rt.back_for(cleated, by_name[name]) is not None, name
        assert by_name[name].angle is None or rt.is_smooth(asked), name
    if "flat_tiles" in facts.get("rail", {}):
        assert facts["rail"]["flat_tiles"] == len(cleated.tiles) - len(hung)
    for tile in cleated.tiles:
        mesh = rt.build_tile(cleated, tile.row, tile.column)
        assert len(mesh.faces) > 0, tile.name


# ------------------------------------------------------- as they were


def _digest(data: str | bytes) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()[:20]


def _rectangles(name: str) -> dict[str, Any]:
    outline, design = name.split()
    if outline == "places":
        return {
            "wall_width_mm": 600.0,
            "columns": 6,
            "rows": 3,
            "design": "flat",
            "tile_sizes": "steps",
            "outline": "oval",
            "grow_fields": size_fields.read(
                (
                    {"kind": "point", "x": 0.3, "y": 0.5, "reach": 0.2},
                    {
                        "kind": "oval",
                        "x": 0.7,
                        "y": 0.4,
                        "w": 0.15,
                        "h": 0.2,
                        "turn": 0.0,
                        "reach": 0.25,
                    },
                )
            ),
        }
    return {
        "wall_width_mm": 600.0,
        "columns": 6,
        "rows": 3,
        "design": design,
        "stand_on": "bottom" if design == "flat" else "left",
        "tile_sizes": "steps",
        "grow_point": POINT,
        **OUTLINES["two parts" if outline == "parts" else outline],
    }


# Rectangles in steps inside an outline as dcefbef built them: the facts, the
# tiles' outlines, three tiles' models and the sheet.
AS_THEY_WERE = {
    "drawn cleat": ("40a1d8082e57c09ec761", "5995c5cfdf3c7be3f94a", "e203e53ea543e32959f6"),
    "drawn flat": ("1af21f8550a1c95dd675", "03062b52b3bb0f9fecd4", "84db3eb0a8d9064a1b0a"),
    "oval cleat": ("d85cbf7efb7bf214c100", "206ffc71d0235d160598", "3c47141b09c489399f53"),
    "oval flat": ("d7c20a33df7efcaff338", "af2e8927bf4e1ed2606b", "803dd9b41558cde82d02"),
    "places flat": ("c7b6d5a6a1381fcc91a1", "8fbc6440601bc74e4b39", "1d8748479c89341294ee"),
    "parts cleat": ("d5660fc506fe72db065a", "0cb0ca51cf65715afa7b", "bb828f29e6eff61bb098"),
    "parts flat": ("4637e2c24b1371af707c", "3826d50f160a2dda003f", "1af11f1da99fb910b804"),
}
AS_THEY_WERE_MODELS = {
    "drawn cleat": ("12942a4fec906fd54e6b", "cf5a0a6ce5689646f4da", "2bf0d4f32faa5c29aac4"),
    "drawn flat": ("19a936b2aa6e639992de", "39029c5678f566409783", "f78bd942e47a5d9bf1ac"),
    "oval cleat": ("3b434a18410ce7baf778", "97e9eaf2e3cc8efb8b07", "48f6b2cd069e0bf0f653"),
    "oval flat": ("8357b8989f18d6a7e7fc", "427150059bc9eb5d3b91", "1f883a03de61a8d3b46a"),
    "places flat": ("8357b8989f18d6a7e7fc", "54c962e9683bb88edbe6", "b330fc0bab0b013e0a40"),
    "parts cleat": ("4ce6e634140e89dc0450", "679a6284e286b09f4f00", "931d543e3b1e9e102798"),
    "parts flat": ("de022fb19b8f6cde85aa", "5b4fcb23a057f965460e", "6cf7e56986e5ec5f5e49"),
}


@pytest.mark.parametrize("name", list(AS_THEY_WERE))
def test_rectangles_in_steps_inside_an_outline_are_built_as_before(name: str) -> None:
    plan = rt.plan_wall(leaning_relief(), rt.TileJob(**_rectangles(name)))
    assert plan.ok, plan.problems
    tiles = rt.wall_tiles(plan)
    facts = _digest(json.dumps(rt.wall_facts(plan), sort_keys=True))
    outlines = _digest(json.dumps([(t.name, t.outline, t.edge, t.part) for t in tiles]))
    look = rt.wall_look(plan, max_cells=40_000)
    picture = rt.png_bytes(rt.shaded(look["surface"], look["cell"], look["lines"]))
    sheet = _digest(rt.tile_sheet_html(plan, look, picture))
    assert (facts, outlines, sheet) == AS_THEY_WERE[name]
    models = tuple(
        _digest(rt.obj_text(rt.build_tile(plan, tile.row, tile.column), title="pin"))
        for tile in (tiles[0], tiles[len(tiles) // 2], tiles[-1])
    )
    assert models == AS_THEY_WERE_MODELS[name]


# A relief's own outline, a blob, as shares of the wall: made in code.
BLOB = tuple(
    (
        0.5 + (0.46 + 0.04 * math.sin(3.0 * t)) * math.cos(t),
        0.5 + (0.44 + 0.05 * math.cos(2.0 * t)) * math.sin(t),
    )
    for t in np.linspace(0.0, 2.0 * math.pi, 48, endpoint=False)
)


def test_a_wall_all_the_same_cut_to_a_reliefs_outline_is_built_as_before() -> None:
    # Leaning bricks all the same, one line, 12 % shrinkage, cut to the
    # relief's own outline: a speck of r01c06 is joined to the tile above it,
    # which then stands on its top edge with the speck as its tip.  The rule
    # refusing a tip cut back to a sliver no wider than a coil (found
    # 2026-12-09 on a level brick in steps) turned that tile and left the
    # speck out; it holds only on the walls sizes inside outlines brought,
    # so this wall is built as dcefbef built it, every tile made.  Its tiles'
    # places, outlines and edges are held as dcefbef laid them; a digest of
    # the facts or the models would hold the depth too, which is not this
    # test's to hold.
    relief = dataclasses.replace(leaning_relief(), facts={"footprint": [list(p) for p in BLOB]})
    job = rt.TileJob(
        wall_width_mm=600.0,
        columns=6,
        rows=3,
        design="line",
        stand_on="bottom",
        shrinkage_percent=12.0,
        shape="brick",
        brick_kind="leaning",
        outline="relief",
    )
    plan = rt.plan_wall(relief, job)
    assert plan.ok, plan.problems
    assert plan.joined == ("r01c06",) and plan.left_out == ()
    tiles = rt.wall_tiles(plan)
    # The tile the speck joined stands on its top edge, as it did.
    assert next(tile.edge for tile in tiles if tile.name == "r02c05") == "top"
    outlines = _digest(json.dumps([(t.name, t.outline, t.edge, t.part) for t in tiles]))
    assert outlines == "6296c83e897bb1893b59"
    for tile in tiles:
        mesh = rt.build_tile(plan, tile.row, tile.column)
        assert len(mesh.faces) > 0, tile.name


def test_level_bricks_in_steps_inside_an_outline_name_every_piece_once() -> None:
    # A level brick in steps can share its name's start with a smaller brick
    # beside it: r02c02-5 stays whole where r02c02-5-2 was cut from the same
    # brick further on.  The drawn outline cuts r02c02-5 in two, and its
    # second piece took r02c02-5-2 as well, so two print files had one name
    # (found 2026-12-09).  The second piece takes the next free number.
    job = rt.TileJob(
        wall_width_mm=360.0,
        columns=3,
        rows=2,
        design="cleat",
        stand_on="left",
        tile_sizes="steps",
        grow_point=(0.3, 0.5, 0.35),
        shape="brick",
        outline="drawn",
        outline_points=tuple((x * 0.6, y * 0.6) for x, y in DRAWN),
    )
    plan = rt.plan_wall(rt.blank_relief(240.0 / 360.0), job)
    assert plan.ok, plan.problems
    names = [tile.name for tile in plan.tiles]
    assert len(set(names)) == len(names)
    whole = rt.plan_wall(
        rt.blank_relief(240.0 / 360.0), dataclasses.replace(job, outline="rectangle")
    )
    split = {tile.name for tile in whole.tiles}
    assert {"r02c02-5", "r02c02-5-2"} <= split
    # The piece of r02c02-5 the notch cut off is its second piece, a number
    # no brick of the whole wall has.
    second = [name for name in names if name.startswith("r02c02-5-") and name not in split]
    assert second, names
    for tile in plan.tiles:
        mesh = rt.build_tile(plan, tile.row, tile.column)
        assert len(mesh.faces) > 0, tile.name


def test_a_bricks_second_piece_smoothly_is_never_read_as_a_half() -> None:
    # Bricks changing size smoothly name a brick built as its halves -1 and
    # -2, and the sheet says so.  The drawn outline's notch cuts a brick in
    # two, and its second piece was named -2 beside the brick's own name, so
    # the sheet called it a right half (found 2026-12-09).  On a brick wall a
    # second piece starts at -3, and the sheet says so.
    job = rt.TileJob(
        wall_width_mm=600.0,
        columns=6,
        rows=3,
        design="flat",
        stand_on="bottom",
        shape="brick",
        tile_sizes="smooth",
        grow_point=(0.35, 0.3, 1.0 / 3.0),
        **OUTLINES["drawn"],
    )
    plan = rt.plan_wall(rt.blank_relief(0.6), job)
    assert plan.ok, plan.problems
    names = [tile.name for tile in plan.tiles]
    assert len(set(names)) == len(names)
    # A second piece keeps its brick's name with a number on its end.
    seconds = [name for name in names if "-" in name and name.rsplit("-", 1)[0] in names]
    assert seconds, names
    assert all(int(name.rsplit("-", 1)[1]) >= 3 for name in seconds), seconds
    # Every name ending in -1 or -2 is a half: no brick of that name is whole.
    halves = [name for name in names if name.endswith(("-1", "-2"))]
    assert halves and all(name[:-2] not in names for name in halves), halves
    words = rt._layout_words(plan)
    assert "a name ending in a dash and a number, such as -3." in words
    assert "the left or right half of the brick named before it" in words


# Bricks changing size smoothly inside an outline, the point near the wall's
# side: two bricks the grid gave one brick's place had one name, two tiles
# kept or a tile kept and one left out (found 2026-12-10).  The later takes a
# dash and a number, and every tile's shape is as it was: the outline, the
# point, the smallest brick, and the tiles' shapes, edges and parts.
SHARED_PLACE = {
    "leaning bricks, drawn": ("leaning bricks", "drawn", (0.2, 0.6), None, "8fe8fc03c02c375c313f"),
    "level bricks, oval": ("level bricks", "oval", (0.95, 0.4), 22.0, "a3e1c6b46ee4303e16b4"),
}


@pytest.mark.parametrize("name", list(SHARED_PLACE))
def test_no_two_smooth_bricks_in_an_outline_share_a_name(name: str) -> None:
    shape, outline, (x, y), smallest, as_it_was = SHARED_PLACE[name]
    asked, reach = SMOOTH[shape]
    job = rt.TileJob(
        wall_width_mm=600.0,
        columns=6,
        design="flat",
        tile_sizes="smooth",
        grow_point=(x, y, reach),
        smallest_mm=smallest,
        **asked,
        **OUTLINES[outline],
    )
    plan = rt.plan_wall(rt.blank_relief(0.6), job)
    assert plan.ok, plan.problems
    tiles = rt.wall_tiles(plan)
    names = [tile.name for tile in tiles] + list(plan.left_out)
    assert len(set(names)) == len(names), sorted(n for n in names if names.count(n) > 1)
    assert _digest(json.dumps([(t.outline, t.edge, t.part) for t in tiles])) == as_it_was


# ------------------------------------------------------------ a real save


def furthest_in(status: dict) -> dict[str, float]:
    """For each print file a save made, how far at most any coil sits from the
    nearest clay of the layer below it."""

    from test_tessellations_risk import furthest_from_the_coil_below

    folder = Path(status["folder"])
    return {
        path.stem.removeprefix("wall-"): furthest_from_the_coil_below(path.read_bytes())
        for path in sorted(folder.glob("*.gcode"))
    }


# Smaller walls, 360 wide and 240 tall, 3 across, each cut to an outline.
SAVED: dict[str, dict[str, Any]] = {
    "hexagons in steps in an oval": {
        "shape": "hexagon",
        "rows": 2,
        "stand_on": "left",
        "tile_sizes": "steps",
        "outline": "oval",
    },
    "triangles in steps in a drawn outline": {
        "shape": "triangle",
        "rows": 3,
        "stand_on": "bottom",
        "tile_sizes": "steps",
        "outline": "drawn",
        "outline_points": [[x * 0.6, y * 0.6] for x, y in DRAWN],
    },
    "leaning bricks in steps in two parts": {
        "shape": "brick",
        "brick_kind": "leaning",
        "rows": 2,
        "stand_on": "bottom",
        "tile_sizes": "steps",
        "outline": "drawn",
        "outline_shapes": [dict(shape) for shape in TWO],
    },
    "rectangles smoothly in two parts": {
        "shape": "rectangle",
        "rows": 2,
        "stand_on": "bottom",
        "tile_sizes": "smooth",
        "outline": "drawn",
        "outline_shapes": [dict(shape) for shape in TWO],
    },
    "level bricks smoothly in a drawn outline": {
        "shape": "brick",
        "rows": 3,
        "stand_on": "bottom",
        "tile_sizes": "smooth",
        "outline": "drawn",
        "outline_points": [[x * 0.6, y * 0.6] for x, y in DRAWN],
    },
    "hexagons smoothly in an oval": {
        "shape": "hexagon",
        "rows": 2,
        "stand_on": "left",
        "tile_sizes": "smooth",
        "outline": "oval",
    },
    # With the hanger the page starts on: the tiles with room for it hang on
    # short rails of their own, the rest are flat.
    "hexagons in steps with a cleat in an oval": {
        "shape": "hexagon",
        "rows": 2,
        "stand_on": "left",
        "design": "cleat",
        "tile_sizes": "steps",
        "outline": "oval",
    },
    "rectangles smoothly with a cleat in a drawn outline": {
        "shape": "rectangle",
        "rows": 2,
        "stand_on": "left",
        "design": "cleat",
        "tile_sizes": "smooth",
        "outline": "drawn",
        "outline_points": [[x * 0.6, y * 0.6] for x, y in DRAWN],
    },
}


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
            "grow_point": [0.3, 0.5, 0.35],
            **shape,
        }
        payload = wall_payload(job, None, height=240.0)
        planned = studio.plan({**payload, "print": print_of(asked)})
        status = saved(studio, payload, asked, tmp_path_factory.mktemp(name.replace(" ", "-")))
        found[name] = {"planned": planned, "status": status}
    return found


@pytest.mark.parametrize("name", list(SAVED))
def test_a_real_save_inside_an_outline_prints_every_tile_with_no_layer_over_air(
    saved: dict, name: str
) -> None:
    planned, status = saved[name]["planned"], saved[name]["status"]
    assert planned["ok"] is True, planned["problems"]
    assert status["state"] == "finished", status
    assert planned["facts"]["outline"] != "rectangle"
    if SAVED[name]["tile_sizes"] == "steps":
        assert len({tile["size"] for tile in planned["tiles"]}) >= 2
    else:
        sizes = {tuple(round(value) for value in tile["size_fired"]) for tile in planned["tiles"]}
        assert len(sizes) >= 3
    made = status["print_files"]
    count = planned["facts"]["tiles"]
    assert made["made"] == count and made["without"] == []
    folder = Path(status["folder"])
    assert len(list(folder.glob("*.gcode"))) == count
    assert len(list(folder.glob("*.obj"))) == count
    sheet = (folder / status["sheet"]).read_text(encoding="utf-8")
    assert "cut to" in sheet
    limit = tile_sag.sag_limit(5.0, None)
    furthest = furthest_in(status)
    assert len(furthest) == count
    assert 0.0 < max(furthest.values()) <= limit, furthest
    assert made["warned"] == [], made["warned"]


# ------------------------------------------------------------------ the page


@pytest.fixture
def scratch_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The potter's home folder, a scratch one: nothing is saved into it here."""

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    return home


def test_the_page_offers_in_steps_and_smoothly_inside_an_outline(scratch_home: Path) -> None:
    # The page's tips that greyed In steps and Smoothly for a wall an outline
    # cuts are gone (requested 2026-12-08; plan, section 6): inside an oval
    # each shape offers what it takes on a whole wall, and a shape that can't
    # take one keeps its own reason, never the outline's.
    from test_tessellations_page import _run

    out = _run(
        r"""
  await smallWall(4, 2, 600);
  click("#tessOutlineTab");
  await settle(1000);
  click("#tessOutlineOval");
  await settle(3000);
  const offered = () => Object.fromEntries(["steps", "smooth"].map((value) => {
    const input = $(`input[name="tessTileSizes"][value="${value}"]`);
    return [value, [!input.disabled, input.closest("label").getAttribute("title") || ""]];
  }));
  out.shapes = {};
  for (const [shape, kind, value] of [
    ["rectangle", null, null],
    ["brick", "tessBrickKind", "level"],
    ["brick", "tessBrickKind", "leaning"],
    ["hexagon", null, null],
    ["triangle", null, null],
    ["diamond", "tessDiamondKind", "tall"],
    ["diamond", "tessDiamondKind", "wide"],
    ["fish_scale", null, null],
  ]) {
    click(`input[name="tessShape"][value="${shape}"]`);
    await settle(500);
    if (kind) {
      click(`input[name="${kind}"][value="${value}"]`);
      await settle(500);
    }
    out.shapes[value ? `${shape} ${value}` : shape] = offered();
  }
  out.outline = jobs().at(-1).outline;
  // Chosen with the oval already cutting the wall, each way keeps its dot
  // and plans.
  click('input[name="tessShape"][value="hexagon"]');
  await settle(1000);
  out.used = {};
  for (const value of ["steps", "smooth"]) {
    click(`input[name="tessTileSizes"][value="${value}"]`);
    await settle(1000);
    type("#tessPointAcross", 250);
    await settle(5000);
    const job = jobs().at(-1);
    const plan = wall.state().plan;
    out.used[value] = {
      sizes: job.tile_sizes,
      outline: job.outline,
      point: job.grow_point,
      ok: plan.ok,
      problems: plan.problems,
      tiles: (plan.tiles || []).length,
    };
  }
"""
    )
    assert out["outline"] == "drawn"
    for value, used in out["used"].items():
        assert used["sizes"] == value and used["outline"] == "drawn", used
        assert used["point"] is not None and used["ok"] is True, used
        assert used["tiles"] > 0, used
    shapes = out["shapes"]
    for name in ("rectangle", "brick level", "brick leaning", "hexagon", "triangle"):
        assert shapes[name]["steps"][0] is True, name
        assert shapes[name]["smooth"][0] is True, name
    assert shapes["diamond tall"]["smooth"][0] is True
    for name, sizes in shapes.items():
        for value, (usable, why) in sizes.items():
            assert "outline" not in why.lower(), (name, value, why)
            if not usable:
                assert why, (name, value)


# --------------------------------------------------------- no false warnings


def bumps(aspect: float) -> rt.Relief:
    """Round bumps a tenth of the wall's width apart (25 of its 250 cells),
    6 % of its width deep, made in code: steep enough that a slanted side
    stepping out past the layer below holds the relief near it back as it
    prints."""

    rows, columns = 150, 250
    y, x = np.mgrid[0:rows, 0:columns]
    across = np.sin(2.0 * np.pi * x / 25.0)
    up = np.sin(2.0 * np.pi * y / 25.0 * aspect * columns / rows)
    return rt.Relief(
        heights=0.5 + 0.5 * across * up,
        aspect=aspect,
        depth_per_width=0.06,
        source="test",
        name="bumps",
    )


# Walls whose sides lean past the free share of what a layer can step: the
# task's blank wall of hexagons in steps, tall hexagons and wide diamonds all
# the same, and bricks leaning 44 degrees, with each one's lines.
LEANING_SIDES: dict[str, tuple[float, dict[str, Any], tuple[str, ...]]] = {
    "hexagons in steps": (
        300.0 / 360.0,
        {
            "wall_width_mm": 360.0,
            "columns": 3,
            "rows": 2,
            "tile_sizes": "steps",
            "grow_point": (0.15, 0.2, 0.25),
            "shape": "hexagon",
            "stand_on": "left",
        },
        ("These hexagons' slanted sides lean", gs.SOFTENED),
    ),
    "tall hexagons": (
        1.1,
        {"wall_width_mm": 200.0, "columns": 2, "rows": 2, "shape": "hexagon", "stand_on": "left"},
        ("These hexagons' slanted sides lean",),
    ),
    "wide diamonds": (
        0.6,
        {
            "wall_width_mm": 300.0,
            "columns": 3,
            "rows": 2,
            "shape": "diamond",
            "diamond_kind": "wide",
            "stand_on": "left",
        },
        ("These diamonds' slanted sides lean",),
    ),
    "bricks leaning 44 degrees": (
        0.6,
        {
            "wall_width_mm": 300.0,
            "columns": 3,
            "rows": 3,
            "shape": "brick",
            "brick_kind": "leaning",
            "brick_angle_deg": -44.0,
            "stand_on": "bottom",
        },
        ("These bricks lean far enough",),
    ),
}


def softened_lines(plan: rt.WallPlan) -> list[str]:
    return [line for line in plan.warnings if "softened as they print" in line]


@pytest.mark.parametrize("name", list(LEANING_SIDES))
def test_the_relief_is_said_to_be_softened_only_where_it_is(name: str) -> None:
    # Each line saying the relief near slanted sides is softened fired on the
    # lean alone, on a blank wall too (found 2026-12-09: the blank wall of
    # hexagons in steps said two such lines, with nothing on it moved). Now
    # each is said only where the relief near a side is moved by more than
    # half a millimetre as it prints (requested 2026-12-09: no false warnings).
    aspect, asked, said = LEANING_SIDES[name]
    job = rt.TileJob(design="flat", **asked)
    for relief in (rt.blank_relief(aspect), leaning_relief()):
        plan = rt.plan_wall(relief, job)
        assert plan.ok, plan.problems
        moved = max(plan.fired(st.side_softened(plan, tile)) for tile in plan.tiles)
        assert moved <= 0.5, moved
        assert softened_lines(plan) == [], plan.warnings
    steep = rt.plan_wall(bumps(aspect), job)
    assert steep.ok, steep.problems
    moved = max(steep.fired(st.side_softened(steep, tile)) for tile in steep.tiles)
    assert moved > 0.5, moved
    lines = softened_lines(steep)
    assert len(lines) == len(said)
    for start in said:
        assert any(line.startswith(start) for line in lines), (start, lines)


def test_a_blank_wall_with_a_weave_says_nothing_softened() -> None:
    # Mesh Mode lays Weaves and Images on each tile's face as they are asked,
    # never held back by a slanted side (wall_pattern), so a blank wall with
    # a Weave on it says none of these lines either, as the page asks it.
    from test_tessellations_patterns import weave
    from test_wall_clay import asked_with, print_of, wall_payload

    from clayline.webui import tessellations_work as tw

    _aspect, asked, _said = LEANING_SIDES["hexagons in steps"]
    pattern = weave(4.0)
    payload = wall_payload({"design": "flat", **asked}, pattern, height=300.0)
    planned = tw.Tessellations().plan({**payload, "print": print_of(asked_with(pattern))})
    assert planned["ok"] is True, planned["problems"]
    assert not any("softened as they print" in line for line in planned["warnings"])


def test_triangles_never_hold_the_relief_back() -> None:
    # Each layer of a triangle standing on its long side stops short of the
    # layer below at both ends, so no end hangs past the clay below and the
    # relief near its sides is never moved: low triangles say nothing of it,
    # even on steep bumps (2026-12-09).
    job = rt.TileJob(wall_width_mm=300.0, columns=3, rows=5, design="flat", shape="triangle")
    plan = rt.plan_wall(bumps(0.6), job)
    assert plan.ok, plan.problems
    assert all(st.outward_step(plan, tile) == 0.0 for tile in plan.tiles)
    assert softened_lines(plan) == []


@pytest.mark.parametrize(
    ("way", "shape", "outline"),
    [
        ("smoothly", "rectangles", "oval"),
        ("smoothly", "hexagons", "two parts"),
        ("in steps", "hexagons", "oval"),
        ("in steps", "leaning bricks", "two parts"),
    ],
)
def test_part_tiles_short_at_the_outline_say_how_short_and_no_more(
    way: str, shape: str, outline: str
) -> None:
    # Inside an outline its curve cuts part tiles at a slant wherever the
    # point is: moving it kept none whole on these walls, and neither more
    # tiles across, fewer sizes nor All the same did on every one (measured
    # 2026-12-09; All the same leaves whole pieces out at a drawn outline), so
    # the line says how short and promises nothing.
    plan = smoothly(shape, outline) if way == "smoothly" else stepped(shape, outline)
    assert plan.ok, plan.problems
    said = [line for line in plan.warnings if line.startswith("The outline cuts")]
    assert len(said) == 1, plan.warnings
    assert "left level: each is up to " in said[0]
    assert said[0].endswith(" mm short at one corner."), said[0]
    # The figures said are the worst corner as the pieces print: no piece's
    # top stops further short of its outline than the lines say, and the
    # worst is said.
    figures = [
        float(re.search(r"up to ([0-9.,]+) mm", line).group(1).replace(",", ""))
        for line in plan.warnings
        if line.startswith("The outline cuts") or "wider at one corner" in line
    ]
    worst = max(
        plan.fired(st.tile_print_size(tile)[1] - st.printed_rise(plan, tile))
        for tile in plan.tiles
        if tile.angle is not None
    )
    assert max(figures) == pytest.approx(worst, abs=0.051), (figures, worst)
    moved = rt.plan_wall(
        rt.blank_relief(plan.wall_h / plan.wall_w),
        dataclasses.replace(plan.job, grow_point=(0.6, 0.45, plan.job.grow_point[2])),
    )
    assert any(line.startswith("The outline cuts") for line in moved.warnings), moved.warnings


SOFTENED_IN_OUTLINES = {
    # Smoothly's own line inside an oval.
    "hexagons Smoothly in an oval": (
        lambda: smoothly("hexagons", "oval").job,
        "Some tiles' sides lean far enough",
    ),
    # The part tiles an oval cuts from hexagons all the same size.
    "hexagons all the same in an oval": (
        lambda: rt.TileJob(
            wall_width_mm=600.0,
            columns=6,
            rows=3,
            design="flat",
            shape="hexagon",
            stand_on="left",
            **OUTLINES["oval"],
        ),
        "Some part tiles at the outline have sides",
    ),
}


@pytest.mark.parametrize("name", list(SOFTENED_IN_OUTLINES))
def test_inside_an_outline_the_relief_is_said_to_be_softened_only_where_it_is(name: str) -> None:
    # As on a whole wall (requested 2026-12-09: no false warnings): a blank
    # wall says nothing of it, steep bumps say it.
    job, start = SOFTENED_IN_OUTLINES[name]
    blank = rt.plan_wall(rt.blank_relief(0.6), job())
    assert blank.ok, blank.problems
    assert softened_lines(blank) == [], blank.warnings
    steep = rt.plan_wall(bumps(0.6), job())
    assert steep.ok, steep.problems
    assert any(line.startswith(start) for line in softened_lines(steep)), steep.warnings


def test_a_piece_standing_on_a_side_of_its_own_says_the_relief_it_softens() -> None:
    # Leaning bricks in steps in the oval: a piece the oval cuts stands on a
    # slanted side of its own with its top level, steps out past the layer
    # below as a tile changing size smoothly does, and held the relief near
    # its side back by more than half a millimetre on steep bumps while the
    # wall said nothing of it (found 2026-12-09).  It is said now, and still
    # never on a blank wall.
    job = rt.TileJob(
        wall_width_mm=600.0,
        columns=6,
        design="flat",
        tile_sizes="steps",
        grow_point=POINT,
        **SHAPES["leaning bricks"],
        **OUTLINES["oval"],
    )
    blank = rt.plan_wall(rt.blank_relief(0.6), job)
    assert blank.ok, blank.problems
    assert softened_lines(blank) == [], blank.warnings
    steep = rt.plan_wall(bumps(0.6), job)
    assert steep.ok, steep.problems
    free = st._FREE_SHARE * st.lean_reach(job)
    softened = [
        tile
        for tile in steep.tiles
        if tile.angle is not None
        and st.outward_step(steep, tile) > free
        and steep.fired(st.side_softened(steep, tile)) > 0.5
    ]
    assert softened, "no piece on its own side softens the relief here"
    assert any(
        line.startswith("Some pieces where the tile sizes meet or at the outline")
        for line in softened_lines(steep)
    ), steep.warnings


def test_hexagons_in_steps_twelve_across_in_two_parts_can_be_planned() -> None:
    # Joining two pieces closes the joint between them, which folded their
    # outline over itself where two corners met a hair apart, and the cut
    # beside a third piece then failed: the wall could not be planned at all
    # (found 2026-12-09).  The fold is undone first, and every piece keeps
    # the outline's rule and is made.
    job = rt.TileJob(
        wall_width_mm=600.0,
        columns=12,
        rows=6,
        design="flat",
        tile_sizes="steps",
        grow_point=POINT,
        shape="hexagon",
        stand_on="left",
        **OUTLINES["two parts"],
    )
    plan = rt.plan_wall(rt.blank_relief(0.6), job)
    keeps_the_outline(plan)
    for tile in plan.tiles:
        mesh = rt.build_tile(plan, tile.row, tile.column)
        assert len(mesh.faces) > 0, tile.name


def test_one_size_in_steps_never_offers_fewer_sizes() -> None:
    # Hexagons in steps in the outline of two parts, one size asked: no sizes
    # meet and there is none fewer, yet the line named both (found
    # 2026-12-09).  It names the outline's pieces, and what changes where it
    # cuts them; with two sizes it still offers fewer.
    job = rt.TileJob(
        wall_width_mm=600.0,
        columns=6,
        design="flat",
        tile_sizes="steps",
        grow_point=POINT,
        **SHAPES["hexagons"],
        **OUTLINES["two parts"],
    )
    seen = set()
    for sizes in (None, 1):
        plan = rt.plan_wall(bumps(0.6), dataclasses.replace(job, sizes=sizes))
        assert plan.ok, plan.problems
        laid = len({tile.size for tile in plan.tiles})
        seen.add(laid)
        lines = [line for line in softened_lines(plan) if line.startswith("Some pieces")]
        assert lines, plan.warnings
        if laid == 1:
            assert lines == [gs.SOFTENED_AT_OUTLINE], lines
        else:
            assert lines == [gs.SOFTENED_OUTLINED], lines
    assert seen == {1, 2}
