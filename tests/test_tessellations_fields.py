"""Places for the biggest tiles, any number and any kind (requested 2026-12-08;
docs/plan-size-fields-and-outline-shapes.md, sections 1, 2, 4 and 11).

A wall In steps or Smoothly may have any number of places: dots, ovals,
boxes, even-sided shapes and shapes drawn point by point.  These tests check
that one dot is the point it always was, byte for byte; that two dots, places
that touch, a place half off the wall and a place too small to hold a tile
are worked out as the plan says; that every kind covers the wall exactly In
steps and Smoothly; and that a wall of places saves with print files.
"""

# The words for the potter give sizes with a multiplication sign.
# ruff: noqa: RUF001

from __future__ import annotations

import math
import re
import time
from pathlib import Path

import numpy as np
import pytest
import shapely
from fastapi.testclient import TestClient
from test_tessellations_graded import _covers_the_wall, _lattice

from clayline import graded_tiles as gt
from clayline import relief_tiles as rt
from clayline import shaped_tiles as st
from clayline import size_fields as sf
from clayline import smooth_tiles as sm
from clayline.webui import tessellations_work as tw
from clayline.webui.app import create_app

G = sf.GrowField


def starting_wall(**job: object) -> rt.WallPlan:
    """The starting wall, 600 wide and 300 tall in 6 x 3, a flat tile on its left edge."""

    asked = {"wall_width_mm": 600.0, "columns": 6, "rows": 3, "design": "flat"}
    asked.update(job)
    return rt.plan_wall(rt.blank_relief(0.5), rt.TileJob(**asked))  # type: ignore[arg-type]


def places(sizes: str, *fields: G, **job: object) -> rt.WallPlan:
    return starting_wall(tile_sizes=sizes, grow_fields=tuple(fields), **job)


# ---------------------------------------------------------------- the data


def test_places_are_read_and_checked_in_plain_words() -> None:
    sent = [
        {"kind": "point", "x": 0.2, "y": 0.5, "reach": 0.2},
        {"kind": "oval", "x": 0.7, "y": 0.5, "w": 0.2, "h": 0.4, "turn": 15, "reach": 0.1},
        {
            "kind": "polygon",
            "x": 0.5,
            "y": 0.2,
            "w": 0.1,
            "h": 0.1,
            "sides": 5,
            "round": 0.5,
            "turn": 0,
            "reach": 0.1,
        },
        {
            "kind": "shape",
            "x": 0.4,
            "y": 0.6,
            "points": [[0.3, 0.5], [0.5, 0.5], [0.4, 0.7]],
            "smooth": True,
            "turn": 0,
            "reach": 0.1,
        },
    ]
    fields = sf.read(sent)
    assert [field.kind for field in fields] == ["point", "oval", "polygon", "shape"]
    # Each place says back only what its kind reads.
    assert [field.as_dict() for field in fields] == [
        {"kind": "point", "x": 0.2, "y": 0.5, "reach": 0.2},
        {"kind": "oval", "x": 0.7, "y": 0.5, "w": 0.2, "h": 0.4, "turn": 15.0, "reach": 0.1},
        {
            "kind": "polygon",
            "x": 0.5,
            "y": 0.2,
            "w": 0.1,
            "h": 0.1,
            "turn": 0.0,
            "sides": 5,
            "round": 0.5,
            "reach": 0.1,
        },
        {
            "kind": "shape",
            "x": 0.4,
            "y": 0.6,
            "turn": 0.0,
            "points": [[0.3, 0.5], [0.5, 0.5], [0.4, 0.7]],
            "smooth": True,
            "reach": 0.1,
        },
    ]
    for broken in (
        {"kind": "star", "x": 0.5, "y": 0.5, "reach": 0.1},
        {"kind": "point", "x": "middle", "y": 0.5, "reach": 0.1},
        {"kind": "polygon", "x": 0.5, "y": 0.5, "w": 0.1, "h": 0.1, "sides": 2, "reach": 0.1},
        {"kind": "box", "x": 0.5, "y": 0.5, "w": 0.1, "h": 0.1, "round": 2, "reach": 0.1},
        {"kind": "point", "x": 0.5, "y": 0.5, "reach": 0.1, "colour": "red"},
    ):
        with pytest.raises(ValueError):
            sf.read([broken])
    assert sf.problems(
        sf.read([{"kind": "oval", "x": 0.5, "y": 0.5, "w": 0, "h": 0.2, "reach": 0}])
    ) == [
        "Give every place a Reach of more than zero.",
        "Give every oval, box and polygon place a width and a height.",
    ]


def test_the_server_reads_places_beside_the_point() -> None:
    # A broken place is refused outright, as a broken point is.
    with pytest.raises(tw.UiRequestError) as refused:
        tw._job({"tile_sizes": "steps", "grow_fields": [{"kind": "star", "x": 0, "y": 0}]})
    assert refused.value.status_code == 400
    # What the potter can fix is a problem the page lists.  One dot is told
    # what the point is told, sent either way.
    dot = {"kind": "point", "x": 0.5, "y": 0.5, "reach": 0}
    for sent in (
        {"grow_fields": [dot]},
        {"grow_fields": [dot], "grow_point": [0.5, 0.5, 0]},
        {"grow_point": [0.5, 0.5, 0]},
    ):
        job, problems = tw._job({"tile_sizes": "steps", **sent})
        assert job is None and problems == ["Give the dot a Reach of more than zero."], sent
    job, problems = tw._job(
        {"tile_sizes": "steps", "grow_fields": [dot, {**dot, "x": 0.8, "reach": 0.2}]}
    )
    assert job is None and problems == ["Give every place a Reach of more than zero."]
    # One dot is the point; a dot dropped past the wall's edge lands on it,
    # and a grow_point sent beside places is not read.
    job, problems = tw._job(
        {
            "tile_sizes": "smooth",
            "grow_point": [0.1, 0.1, 0.1],
            "grow_fields": [{"kind": "point", "x": 1.3, "y": 0.4, "reach": 0.3}],
        }
    )
    assert problems == [] and job.grow_point == (1.0, 0.4, 0.3) and job.grow_fields is None
    # The page sends one dot as a place and as its point: the job is the
    # point's own.
    dot = {"kind": "point", "x": 0.4, "y": 0.6, "reach": 0.3}
    both = {"tile_sizes": "steps", "grow_point": [0.4, 0.6, 0.3], "grow_fields": [dot]}
    assert tw._job(both) == tw._job({"tile_sizes": "steps", "grow_point": [0.4, 0.6, 0.3]})
    # Other places may hang off the wall; with All the same none is read.
    sent = [
        {"kind": "oval", "x": -0.1, "y": 0.5, "w": 0.4, "h": 0.4, "reach": 0.2},
        {"kind": "point", "x": 0.7, "y": 0.5, "reach": 0.2},
    ]
    job, problems = tw._job({"tile_sizes": "steps", "grow_fields": sent})
    assert problems == [] and job.grow_point is None and job.grow_fields[0].x == -0.1
    job, _problems = tw._job({"tile_sizes": "same", "grow_fields": sent})
    assert job.grow_fields is None and job.grow_point is None


# ---------------------------------------------------- one dot, byte for byte


def _save(job: dict, folder: Path) -> Path:
    studio = tw.Tessellations()
    payload = {"blank": {"height_mm": 120.0}, "job": job}
    answer = studio.start_export({**payload, "folder": str(folder), "file_type": "obj"})
    while (status := studio.export_status(answer["export_id"]))["state"] == "running":
        time.sleep(0.05)
    assert status["state"] == "finished", status
    return Path(status["folder"])


@pytest.mark.parametrize(
    ("sizes", "shape"), [("steps", "rectangle"), ("steps", "brick"), ("smooth", "rectangle")]
)
def test_one_dot_is_the_point_it_always_was_byte_for_byte(
    sizes: str, shape: str, tmp_path: Path
) -> None:
    point = (0.35, 0.6, 0.35)
    base = {
        "wall_width_mm": 240.0,
        "columns": 2,
        "rows": 2 if shape == "brick" else 1,
        "design": "flat",
        "tile_sizes": sizes,
        "shape": shape,
    }
    one = rt.plan_wall(rt.blank_relief(0.5), rt.TileJob(**base, grow_point=point))
    dot = rt.plan_wall(rt.blank_relief(0.5), rt.TileJob(**base, grow_fields=(G("point", *point),)))
    assert one.ok and dot.ok and dot.job == one.job
    assert dot.tiles == one.tiles
    assert rt.wall_facts(dot) == rt.wall_facts(one)
    # The page's request, and every file a save writes.
    studio = tw.Tessellations()
    asked = {"blank": {"height_mm": 120.0}}
    by_point = studio.plan({**asked, "job": {**base, "grow_point": list(point)}})
    by_place = studio.plan(
        {
            **asked,
            "job": {
                **base,
                "grow_point": None,
                "grow_fields": [{"kind": "point", "x": point[0], "y": point[1], "reach": point[2]}],
            },
        }
    )
    by_point.pop("relief_id", None)
    by_place.pop("relief_id", None)
    assert by_place == by_point
    first = _save({**base, "grow_point": list(point)}, tmp_path / "point")
    second = _save(
        {
            **base,
            "grow_fields": [{"kind": "point", "x": point[0], "y": point[1], "reach": point[2]}],
        },
        tmp_path / "place",
    )
    files = sorted(path.name for path in first.iterdir())
    assert files == sorted(path.name for path in second.iterdir()) and files
    for name in files:
        assert (first / name).read_bytes() == (second / name).read_bytes(), name


# ---------------------------------------------------------------- In steps


def test_two_dots_keep_their_tiles_whole_and_split_between_and_beyond() -> None:
    plan = places("steps", G("point", 0.2, 0.5, 0.15), G("point", 0.8, 0.5, 0.15))
    assert plan.ok, plan.problems
    depth, fine = _lattice(plan)
    assert np.abs(np.diff(depth, axis=0)).max() <= 1
    assert np.abs(np.diff(depth, axis=1)).max() <= 1
    for x in (0.2, 0.8):
        row, column = gt._point_tile(
            plan.job, x * plan.wall_w, 0.5 * plan.wall_h, plan.pitch_u, plan.pitch_v, plan.joint
        )
        assert (
            depth[row * fine : (row + 1) * fine, column * fine : (column + 1) * fine] == 0
        ).all()
    # Between the dots, further than either Reach, the tiles are the smallest.
    assert depth.max() == gt.most_sizes(plan.job, plan.pitch_u, plan.pitch_v, plan.joint) - 1
    facts = rt.wall_facts(plan)
    assert len(facts["places"]) == 2 and facts["places_off"] == []
    assert facts["places_words"] == (
        "Biggest tiles in 2 places: a dot at 120 × 150 mm and a dot at 480 × 150 mm "
        "(across and up from the wall's bottom left)."
    )
    # The step asked is the smallest any place asks: each dot alone asks more.
    middles = gt.big_middles(plan.job, plan.pitch_u, plan.pitch_v, plan.joint)
    both = sf.step_asked(
        plan.job.grow_fields, middles[:, 0], middles[:, 1], 2, plan.wall_w, plan.wall_h
    )
    alone = [
        sf.step_asked(
            plan.job.grow_fields[k : k + 1],
            middles[:, 0],
            middles[:, 1],
            2,
            plan.wall_w,
            plan.wall_h,
        )
        for k in range(2)
    ]
    assert (both == np.minimum(*alone)).all()


def test_level_bricks_take_places_too() -> None:
    plan = places(
        "steps",
        G("point", 0.2, 0.5, 0.15),
        G("oval", 0.75, 0.5, 0.2, w=0.2, h=0.3),
        rows=6,
        shape="brick",
    )
    assert plan.ok, plan.problems
    middles = gt.big_middles(plan.job, plan.pitch_u, plan.pitch_v, plan.joint)
    oval = sf.shape_mm(plan.job.grow_fields[1], plan.wall_w, plan.wall_h)
    held = [m for m in middles if oval.covers(shapely.Point(m))]
    assert held
    # Every whole brick whose middle the oval holds stays the biggest size.
    for u, v in held:
        tile = next(
            t
            for t in plan.tiles
            if shapely.Polygon(t.outline).buffer(plan.joint).covers(shapely.Point(u, v))
        )
        assert tile.size == 0, tile.name
    assert "the bricks further from the places split" in rt._layout_words(plan)
    assert "Biggest tiles in 2 places: a dot at 120 × 150 mm and an oval" in rt._layout_words(plan)


def test_a_wall_cut_by_an_outline_names_its_places_on_the_sheet() -> None:
    plan = places(
        "steps",
        G("point", 0.3, 0.5, 0.2),
        G("point", 0.7, 0.5, 0.2),
        outline="oval",
    )
    assert plan.ok, plan.problems
    words = rt._layout_words(plan)
    assert "further from the places split" in words and "the point" not in words
    assert "Biggest tiles in 2 places: a dot at 180 × 150 mm and a dot at 420 × 150 mm" in words


def test_places_that_touch_join_into_one() -> None:
    fields = (
        G("oval", 0.4, 0.5, 0.2, w=0.2, h=0.3),
        G("box", 0.55, 0.5, 0.2, w=0.2, h=0.2),
        G("point", 0.9, 0.2, 0.1),
    )
    found, off = sf.places(fields, 600.0, 300.0)
    assert [place.members for place in found] == [(0, 1), (2,)] and off == []
    joined = found[0]
    # Joined, an oval and a box dent in where they meet.
    assert joined.reach == pytest.approx(0.2 * 600.0) and joined.dented
    # Smoothly, the joined places push as one, so no tile grows past the
    # biggest between them.
    plan = places("smooth", *fields)
    assert plan.ok, plan.problems
    f = sm.field(
        plan.job,
        wall_w=plan.wall_w,
        wall_h=plan.wall_h,
        pitch_u=plan.pitch_u,
        pitch_v=plan.pitch_v,
        joint=plan.joint,
        grow=plan.grow,
    )
    assert len(f.places) == 2
    facts = rt.wall_facts(plan)
    assert [place["members"] for place in facts["places"]] == [[0, 1], [2]]
    assert facts["places_words"] == (
        "Biggest tiles in 2 places: an oval 120 × 90 mm at 240 × 150 mm with a box "
        "120 × 60 mm at 330 × 150 mm touching it, and a dot at 540 × 60 mm (across and up "
        "from the wall's bottom left)."
    )
    # A dented place is pushed as its rounded-out shape.
    ell = G(
        "shape",
        0.5,
        0.5,
        0.3,
        points=((0.4, 0.3), (0.6, 0.3), (0.6, 0.4), (0.5, 0.4), (0.5, 0.7), (0.4, 0.7)),
    )
    (place,), _off = sf.places((ell,), 600.0, 300.0)
    assert place.dented and len(place.hull) == 5


def test_a_place_half_off_the_wall_counts_only_its_part_on_it() -> None:
    oval = G("oval", 0.0, 0.5, 0.2, w=0.3, h=0.6)
    sizer = sf.Sizer((oval,), 600.0, 300.0)
    part = sizer.parts[0]
    whole = sf.shape_mm(oval, 600.0, 300.0)
    assert part.area == pytest.approx(whole.area / 2.0, rel=1e-3)
    assert part.bounds[0] == pytest.approx(0.0)
    # Measured to its part on the wall: from the wall's bottom left corner
    # the nearest of the oval is on the wall's edge, not off it.
    corner = sizer.distance(0, np.array([1.0]), np.array([1.0]))[0]
    assert corner == pytest.approx(part.distance(shapely.Point(1.0, 1.0)))
    for sizes in ("steps", "smooth"):
        plan = places(sizes, oval, G("point", 0.7, 0.5, 0.2))
        assert plan.ok, (sizes, plan.problems)
        facts = rt.wall_facts(plan)
        middle = facts["places"][0]["middle_fired"]
        assert 0.0 < middle[0] < 0.3 * 600.0 and middle[1] == pytest.approx(150.0)
    # A place wholly off the wall counts for nothing, and is said.
    off = G("box", -0.5, 0.5, 0.2, w=0.2, h=0.2)
    found, gone = sf.places((off, G("point", 0.5, 0.5, 0.2)), 600.0, 300.0)
    assert gone == [0] and [place.members for place in found] == [(1,)]
    plan = places("steps", off, G("point", 0.5, 0.5, 0.2))
    assert plan.ok and rt.wall_facts(plan)["places_off"] == [0]
    with pytest.raises(ValueError, match="No place for the biggest tiles is on the wall"):
        places("steps", off)


def test_a_place_too_small_to_hold_a_tile_is_said() -> None:
    tiny = G("oval", 0.25, 0.4, 1 / 3, w=0.01, h=0.01)
    dot = G("point", 0.75, 0.5, 1 / 3)
    for sizes in ("steps", "smooth"):
        plan = places(sizes, dot, tiny)
        assert plan.ok, (sizes, plan.problems)
        facts = rt.wall_facts(plan)
        assert [place["says"] for place in facts["places"]] == ["", sf.TOO_SMALL], sizes
    assert sf.TOO_SMALL == "Too small to hold a tile here. Make it bigger or the tiles smaller."
    # A big enough oval holds its tiles.
    plan = places("steps", G("oval", 0.5, 0.5, 0.2, w=0.4, h=0.5), G("point", 0.1, 0.1, 0.1))
    assert [place["says"] for place in rt.wall_facts(plan)["places"]] == ["", ""]
    # A wall refused for another reason has no tiles to judge by, so no place
    # is called too small on it.
    refused = places("smooth", dot, G("box", 0.3, 0.5, 0.3, w=0.3, h=0.5), smallest_mm=1.0)
    assert not refused.ok and not refused.tiles
    assert [place["says"] for place in rt.wall_facts(refused)["places"]] == ["", ""]


def test_a_dot_s_lean_warning_says_reach() -> None:
    # The fall-off is called Reach on the page, never ring (plan, section 11):
    # a wall of one dot whose tiles lean far enough to soften the relief.  A
    # Reach of 0.35: at 0.3 some whole tiles near the dot slope too far at the
    # top to be left level, and that wall is refused (level tops, 2026-12-08).
    # The relief near the leaning sides is softened only where it rises
    # steeply there, so a blank wall says nothing of it (requested
    # 2026-12-09: no false warnings) and round bumps made in code say it.
    asked = {"tile_sizes": "smooth", "grow_point": (0.5, 0.5, 0.35), "smallest_mm": 25.0}
    blank = starting_wall(**asked)
    assert blank.ok and not any("lean far enough" in words for words in blank.warnings)
    rows, columns = 150, 250
    y, x = np.mgrid[0:rows, 0:columns]
    across = np.sin(2.0 * np.pi * x / 25.0)
    up = np.sin(2.0 * np.pi * y / 25.0 * 0.5 * columns / rows)
    bumps = rt.Relief(
        heights=0.5 + 0.5 * across * up,
        aspect=0.5,
        depth_per_width=0.06,
        source="test",
        name="bumps",
    )
    plan = rt.plan_wall(
        bumps,
        rt.TileJob(wall_width_mm=600.0, columns=6, rows=3, design="flat", **asked),  # type: ignore[arg-type]
    )
    leaning = [words for words in plan.warnings if "lean far enough" in words]
    assert plan.ok and leaning, plan.warnings
    assert leaning[0].endswith("A longer Reach keeps more of it.")
    assert not any(re.search(r"\bring\b", words) for words in plan.warnings)
    assert rt.wall_facts(plan)["warnings"] == list(plan.warnings)


# ------------------------------------------------- every kind covers the wall


# Each plans at these Reaches on both walls; a turned oval or a drawn shape
# at a Reach of 150 mm on the worked wall changes size too quickly
# (docs/plan-size-fields-and-outline-shapes.md, section 4, as measured).
KINDS = {
    "oval": G("oval", 0.45, 0.55, 0.3, w=0.25, h=0.45, turn=20),
    "box": G("box", 0.5, 0.5, 0.3, w=0.2, h=0.35, round=0.3),
    # A polygon place's first corner now sits to the right of its centre (the
    # shape tools' own line, merged 2026-12-09); turned 30 degrees, this
    # hexagon's corners fall where they were when these walls were written.
    "polygon": G("polygon", 0.55, 0.45, 0.3, w=0.25, h=0.4, sides=6, turn=30),
    "shape": G(
        "shape",
        0.5,
        0.5,
        0.35,
        points=((0.4, 0.35), (0.62, 0.38), (0.55, 0.5), (0.63, 0.66), (0.42, 0.62)),
        smooth=True,
    ),
}


def _fits_the_bed(plan: rt.WallPlan) -> None:
    """No tile is bigger than the printer's bed allows: as long on the bed as
    the planner's own margin leaves, and no taller than the printer builds."""

    from clayline.profiles import load_profile
    from clayline.shaped_tiles import tile_print_size

    bounds = load_profile(plan.job.profile).work_bounds
    longest = bounds.max_x - bounds.min_x - rt.BED_MARGIN_MM
    for tile in plan.tiles:
        length, rise = tile_print_size(tile)
        assert length <= longest + 1e-6 and rise <= bounds.max_z + 1e-6, tile.name


def _least_side(outline) -> float:
    rect = shapely.Polygon(outline).minimum_rotated_rectangle
    corners = np.asarray(rect.exterior.coords)[:4]
    return min(math.dist(corners[0], corners[1]), math.dist(corners[1], corners[2]))


@pytest.mark.parametrize("kind", list(KINDS))
def test_every_kind_covers_the_wall_in_steps(kind: str) -> None:
    plan = places("steps", KINDS[kind])
    assert plan.ok, plan.problems
    depth, fine = _lattice(plan)
    assert np.abs(np.diff(depth, axis=0)).max() <= 1
    assert np.abs(np.diff(depth, axis=1)).max() <= 1
    # No tile is smaller than prints or than the smallest size, none bigger
    # than the bed allows, and the big tiles the place holds stay whole.
    deepest = int(depth.max())
    for tile in plan.tiles:
        _left, _bottom, width, height = tile.box
        assert height >= 4.0 * plan.job.coil_mm - 1e-9 and width >= 4.0 * plan.job.layer_mm
        assert 0 <= tile.size <= deepest, tile.name
        assert width >= plan.pitch_u / 2**deepest - plan.joint - 1e-6, tile.name
        assert height >= plan.pitch_v / 2**deepest - plan.joint - 1e-6, tile.name
    _fits_the_bed(plan)
    assert deepest >= 1
    sizer = sf.Sizer.of(plan.job, plan.wall_w, plan.wall_h)
    middles = gt.big_middles(plan.job, plan.pitch_u, plan.pitch_v, plan.joint)
    held = sizer.inside(middles[:, 0], middles[:, 1])
    assert held.any()
    for (u, v), inside in zip(middles, held, strict=True):
        if inside:
            row, column = int(v // plan.pitch_v), int(u // plan.pitch_u)
            assert (
                depth[row * fine : (row + 1) * fine, column * fine : (column + 1) * fine] == 0
            ).all()


@pytest.mark.parametrize("kind", list(KINDS))
def test_every_kind_covers_the_wall_smoothly(kind: str) -> None:
    # The worked wall, 600 x 400 in 6 x 4, its smallest tile 47 mm.
    plan = rt.plan_wall(
        rt.blank_relief(400.0 / 600.0),
        rt.TileJob(
            wall_width_mm=600.0,
            columns=6,
            rows=4,
            design="flat",
            tile_sizes="smooth",
            grow_fields=(KINDS[kind],),
            smallest_mm=47.0,
        ),
    )
    assert plan.ok, plan.problems
    _covers_the_wall(plan)
    smallest = sm.smallest_printed(plan.job, plan.tile_w, plan.grow)
    for tile in plan.tiles:
        if not tile.part:
            assert _least_side(tile.outline) >= smallest - 0.5, tile.name
    _fits_the_bed(plan)
    # Inside the place the tiles are the biggest, square.
    f = sm.field(
        plan.job,
        wall_w=plan.wall_w,
        wall_h=plan.wall_h,
        pitch_u=plan.pitch_u,
        pitch_v=plan.pitch_v,
        joint=plan.joint,
        grow=plan.grow,
    )
    (push,) = f.places
    u, v = sm.warp(f, np.array([push.cx, push.cx + 1.0]), np.array([push.cy, push.cy]))
    assert u[1] - u[0] == pytest.approx(f.big, rel=1e-6) and v[1] == pytest.approx(v[0])


def test_the_push_never_folds_and_each_place_lands_on_its_spot() -> None:
    fields = (
        G("point", 0.3, 0.5, 0.25),
        G("oval", 0.7, 0.4, 0.25, w=0.15, h=0.3),
        G("box", 0.5, 0.85, 0.2, w=0.2, h=0.1, turn=10),
    )
    job = rt.TileJob(
        wall_width_mm=600.0,
        columns=6,
        rows=3,
        design="flat",
        tile_sizes="smooth",
        grow_fields=fields,
    )
    wall_w, wall_h, joint = 600.0, 300.0, 3.0
    pitch_u, pitch_v = (wall_w + joint) / 6, (wall_h + joint) / 3
    f = sm.field(
        job, wall_w=wall_w, wall_h=wall_h, pitch_u=pitch_u, pitch_v=pitch_v, joint=joint, grow=1.0
    )
    found, _off = sf.places(fields, wall_w, wall_h)
    for place, push in zip(found, f.places, strict=True):
        x, y = sm.warp(f, np.array([push.cx]), np.array([push.cy]))
        assert math.dist((x[0], y[0]), place.middle) < 1e-6
    # (W(a) - W(b)) . (a - b) >= |a - b|^2 for any two spots: never folds,
    # never squeezes.
    rng = np.random.default_rng(7)
    a = rng.uniform(-100, 700, (4000, 2))
    b = a + rng.normal(0, 20, a.shape)
    wa = np.column_stack(sm.warp(f, a[:, 0], a[:, 1]))
    wb = np.column_stack(sm.warp(f, b[:, 0], b[:, 1]))
    gap = a - b
    assert (np.sum((wa - wb) * gap, axis=1) >= np.sum(gap * gap, axis=1) - 1e-6).all()


# Sixteen dots on a wall of 14 x 5: each sits in the other fifteen's pushes,
# which add to over 400 mm at a corner dot.  Whole Newton steps threw them a
# metre from their spots, and the wall was planned as if they were on them.
SIXTEEN = tuple(G("point", (k % 4 + 0.5) / 4, (k // 4 + 0.5) / 4, 0.1) for k in range(16))


def test_many_places_each_land_on_its_spot() -> None:
    job = rt.TileJob(
        wall_width_mm=1219.0,
        columns=14,
        rows=5,
        design="flat",
        tile_sizes="smooth",
        grow_fields=SIXTEEN,
    )
    wall_w, wall_h, joint = 1219.0, 610.0, 3.0
    pitch_u, pitch_v = (wall_w + joint) / 14, (wall_h + joint) / 5
    f = sm.field(
        job, wall_w=wall_w, wall_h=wall_h, pitch_u=pitch_u, pitch_v=pitch_v, joint=joint, grow=1.0
    )
    assert f.landed
    found, _off = sf.places(SIXTEEN, wall_w, wall_h)
    for place, push in zip(found, f.places, strict=True):
        x, y = sm.warp(f, np.array([push.cx]), np.array([push.cy]))
        assert math.dist((x[0], y[0]), place.middle) < 1e-6


# Places a Reach or two apart, whose pushes added made every tile on the wall
# bigger than the biggest asked (docs/plan-size-fields-and-outline-shapes.md,
# section 4): a drawn L, a small oval and a box (and an oval off the wall) on
# 600 x 360; a dot, an oval and a box on 1219 x 610; two dots; sixteen dots.
CROWDED = {
    "L, oval and box": (
        (600.0, 360.0, 6, 3),
        (
            G(
                "shape",
                0.3,
                0.5,
                0.4,
                points=((0.15, 0.2), (0.45, 0.2), (0.45, 0.4), (0.3, 0.4), (0.3, 0.8), (0.15, 0.8)),
            ),
            G("oval", 0.5, 0.5, 0.2, w=0.04, h=0.06),
            G("box", 0.8, 0.5, 0.4, w=0.2, h=0.4, turn=10),
            G("oval", 1.4, 0.5, 0.2, w=0.1, h=0.1),
        ),
    ),
    "the same on 4 x 2": ((600.0, 360.0, 4, 2), None),
    "dot, oval and box": (
        (1219.0, 610.0, 14, 5),
        (
            G("point", 0.25, 0.5, 0.3),
            G("oval", 0.55, 0.5, 0.3, w=0.15, h=0.3),
            G("box", 0.8, 0.5, 0.3, w=0.1, h=0.2),
        ),
    ),
    "two dots": ((600.0, 300.0, 6, 3), (G("point", 0.3, 0.5, 0.25), G("point", 0.7, 0.5, 0.25))),
    "an oval and a dot": (
        (600.0, 300.0, 6, 3),
        (G("oval", 0.35, 0.5, 0.2, w=0.2, h=0.3, turn=20), G("point", 0.8, 0.5, 0.2)),
    ),
    "sixteen dots": ((1219.0, 610.0, 14, 5), SIXTEEN),
}


def _crowded(name: str):
    (wide, tall, across, up), fields = CROWDED[name]
    if fields is None:
        fields = CROWDED["L, oval and box"][1]
    job = rt.TileJob(
        wall_width_mm=wide,
        columns=across,
        rows=up,
        design="flat",
        tile_sizes="smooth",
        grow_fields=fields,
    )
    joint = job.joint_mm
    sizing = {
        "wall_w": wide,
        "wall_h": tall,
        "pitch_u": (wide + joint) / across,
        "pitch_v": (tall + joint) / up,
        "joint": joint,
    }
    return job, fields, sizing


def _bigger(whole, pushed) -> float:
    """How much a pushed tile is stretched against a whole one on the grid:
    the most of a line between two corners over the same line of the whole
    tile."""

    most = 0.0
    for a in range(len(whole)):
        for b in range(a + 1, len(whole)):
            most = max(most, math.dist(pushed[a], pushed[b]) / math.dist(whole[a], whole[b]))
    return most


def _most_stretched(grid: sm._Grid, f: sm.Field) -> float:
    """The most any tile of the grid is stretched against a whole tile on
    the grid of the smallest tiles (:func:`_bigger`)."""

    whole = ((0.0, 0.0), (f.pitch_u, 0.0), (f.pitch_u, f.pitch_v), (0.0, f.pitch_v))
    return max(_bigger(whole, grid.quad(i, j)) for i, j in grid.owner)


@pytest.mark.parametrize("name", list(CROWDED))
def test_no_tile_is_bigger_than_the_tile_asked_however_many_places_push(name: str) -> None:
    # Ruled 2026-12-09: their pushes add, and where they push the same tiles
    # every place is eased by the same share, just so far that no tile on the
    # wall is stretched more than the tile asked is.  Each place still lands
    # on its spot and still grows its tiles.
    job, fields, sizing = _crowded(name)
    f = sm.field(job, grow=1.0, **sizing)
    assert f.landed and 1.0 < f.grows < f.big
    grid = sm._Grid(f, sizing["wall_w"], sizing["wall_h"], job, sizing["joint"])
    assert _most_stretched(grid, f) <= f.big * (1.0 + 1e-9)
    found, _off = sf.places(fields, sizing["wall_w"], sizing["wall_h"])
    for place, push in zip(found, f.places, strict=True):
        x, y = sm.warp(f, np.array([push.cx]), np.array([push.cy]))
        assert math.dist((x[0], y[0]), place.middle) < 1e-6
    # Never folds, never squeezes.
    rng = np.random.default_rng(11)
    a = rng.uniform(-300, sizing["wall_w"] + 300, (4000, 2))
    b = a + rng.normal(0, 20, a.shape)
    wa = np.column_stack(sm.warp(f, a[:, 0], a[:, 1]))
    wb = np.column_stack(sm.warp(f, b[:, 0], b[:, 1]))
    gap = a - b
    assert (np.sum((wa - wb) * gap, axis=1) >= np.sum(gap * gap, axis=1) - 1e-6).all()


# Every shape Smoothly lays, with its columns and rows: each is eased for its
# own smallest tile (a brick and a half brick, leaning or level; the cells of
# a hexagon, triangle or diamond wall).
EVERY_SHAPE = {
    "rectangle": ({"shape": "rectangle"}, 6, 3),
    "level brick": ({"shape": "brick"}, 6, 3),
    "leaning brick": ({"shape": "brick", "brick_kind": "leaning"}, 6, 3),
    "hexagon": ({"shape": "hexagon"}, 6, 4),
    "triangle": ({"shape": "triangle"}, 6, 6),
    "tall diamond": ({"shape": "diamond", "diamond_kind": "tall"}, 6, 6),
    "wide diamond": ({"shape": "diamond", "diamond_kind": "wide"}, 6, 6),
}


def _shaped(shape: str, places: str):
    kind, across, up = EVERY_SHAPE[shape]
    (wide, tall, _a, _u), fields = CROWDED[places]
    job = rt.TileJob(
        wall_width_mm=wide,
        columns=across,
        rows=up,
        design="flat",
        tile_sizes="smooth",
        grow_fields=fields,
        **kind,
    )
    joint = job.joint_mm
    sizing = {
        "wall_w": wide,
        "wall_h": tall,
        "pitch_u": (wide + joint) / across,
        "pitch_v": (tall + joint) / up,
        "joint": joint,
    }
    return job, sizing


def _shaped_grid(job: rt.TileJob, f: sm.Field, sizing: dict):
    lattice = None
    if job.shape in sm.LATTICE_SHAPES:
        lattice = sm.lattice(
            job, f, grow=1.0, **{k: sizing[k] for k in ("wall_w", "wall_h", "pitch_v", "joint")}
        )
        assert not isinstance(lattice, str)
    lean = 0.0
    if job.shape == "brick" and job.brick_kind == "leaning":
        lean = math.tan(math.radians(st.lean_of(job)))
    grid = sm._Grid(
        f,
        sizing["wall_w"],
        sizing["wall_h"],
        job,
        sizing["joint"],
        bricks=job.shape == "brick",
        shape=lattice,
        lean=lean,
    )
    return grid, lattice, lean


@pytest.mark.parametrize("places", ["two dots", "an oval and a dot", "L, oval and box"])
@pytest.mark.parametrize("shape", list(EVERY_SHAPE))
def test_no_tile_of_any_shape_is_bigger_than_the_tile_asked(shape: str, places: str) -> None:
    # Ruled 2026-12-09, on every shape Smoothly lays: no tile on the grid (a
    # whole brick, or a half brick against a whole one, a hexagon, a
    # triangle, a diamond) has a line between two corners longer than M times
    # the same line of a whole tile, as one place alone never has.
    job, sizing = _shaped(shape, places)
    f = sm.field(job, grow=1.0, **sizing)
    assert f.landed and 1.0 < f.grows < f.big
    grid, lattice, lean = _shaped_grid(job, f, sizing)
    most = 0.0
    if lattice is not None:
        for i, j in grid.owner:
            pushed = grid.points[grid.corner_of[(i, j)]]
            most = max(most, _bigger(lattice.corners[(i + j) % 2], pushed))
    elif job.shape == "brick":
        bricks: dict = {}
        for key in grid.owner:
            if key in grid.brick_of:
                bricks.setdefault(grid.brick_of[key], []).append(key)
        assert bricks
        wide, up = f.pitch_u, f.pitch_v
        whole = ((0.0, 0.0), (wide, 0.0), (wide + up * lean, up), (up * lean, up))
        for keys in bricks.values():
            assert len(keys) in (1, 2)
            keys.sort()
            first, last = grid.quad(*keys[0]), grid.quad(*keys[-1])
            most = max(most, _bigger(whole, (first[0], last[1], last[2], first[3])))
    else:
        most = _most_stretched(grid, f)
    assert most <= f.big * (1.0 + 1e-9)


def test_places_that_push_no_tile_too_far_and_one_place_alone_are_not_eased(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Two dots far apart stretch no tile past the tile asked: their push is
    # as it was.  One place alone never is looked at.
    far = (G("point", 0.15, 0.5, 0.1), G("point", 0.85, 0.5, 0.1))
    job = rt.TileJob(
        wall_width_mm=600.0, columns=6, rows=3, design="flat", tile_sizes="smooth", grow_fields=far
    )
    sizing = {"wall_w": 600.0, "wall_h": 300.0, "pitch_u": 603.0 / 6, "pitch_v": 303.0 / 3}
    f = sm.field(job, grow=1.0, joint=3.0, **sizing)
    assert f.grows == f.big

    def never(*_args, **_kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("one place alone is never eased")

    monkeypatch.setattr(sm, "_eased", never)
    for fields in PAGE_PLACES.values():
        if len(sf.places(fields, 600.0, 300.0)[0]) == 1:
            one = rt.TileJob(
                wall_width_mm=600.0,
                columns=6,
                rows=3,
                design="flat",
                tile_sizes="smooth",
                grow_fields=fields,
            )
            alone = sm.field(one, grow=1.0, joint=3.0, **sizing)
            assert alone.grows == alone.big


def test_the_page_eases_places_as_the_tile_maker_does() -> None:
    cases = []
    for name in CROWDED:
        job, _fields, sizing = _crowded(name)
        cases.append(
            {
                "job": {
                    "shape": "rectangle",
                    "tile_sizes": "smooth",
                    "grow_fields": _sent(job.grow_fields),
                    "columns": job.columns,
                    "rows": job.rows,
                    "joint_mm": job.joint_mm,
                    "smallest_mm": None,
                },
                "wall": [sizing["wall_w"], sizing["wall_h"]],
            }
        )
    out = _page(
        "  out.cases = CASES.map((each) => wall.smoothField(each.job, each.wall));\n", CASES=cases
    )
    for name, seen in zip(CROWDED, out["cases"], strict=True):
        job, _fields, sizing = _crowded(name)
        f = sm.field(job, grow=1.0, **sizing)
        assert seen["grows"] == pytest.approx(f.grows, rel=1e-9), name
        assert seen["big"] == pytest.approx(f.big, rel=1e-12), name
        for mine, push in zip(seen["places"], f.places, strict=True):
            assert (mine["cx"], mine["cy"]) == (
                pytest.approx(push.cx, abs=1e-6),
                pytest.approx(push.cy, abs=1e-6),
            ), name
            assert mine["reach"] == pytest.approx(push.reach, rel=1e-9), name


def test_the_page_eases_every_shape_as_the_tile_maker_does() -> None:
    # The page eases a hexagon, triangle or diamond wall for the cells of the
    # grid its plan was laid on, sent as the plan's facts send it.
    cases, fields = [], []
    for shape in EVERY_SHAPE:
        job, sizing = _shaped(shape, "an oval and a dot")
        f = sm.field(job, grow=1.0, **sizing)
        fields.append(f)
        grid = None
        if job.shape in sm.LATTICE_SHAPES:
            found = sm.lattice(
                job, f, grow=1.0, **{k: sizing[k] for k in ("wall_w", "wall_h", "pitch_v", "joint")}
            )
            grid = {"corners": [corners.tolist() for corners in found.corners]}
        sent = {
            "shape": job.shape,
            "tile_sizes": "smooth",
            "grow_fields": _sent(job.grow_fields),
            "columns": job.columns,
            "rows": job.rows,
            "joint_mm": job.joint_mm,
            "smallest_mm": None,
        }
        for key in ("brick_kind", "diamond_kind"):
            sent[key] = getattr(job, key)
        cases.append({"job": sent, "wall": [sizing["wall_w"], sizing["wall_h"]], "grid": grid})
    out = _page(
        "  out.cases = CASES.map((each) => wall.smoothField(each.job, each.wall, each.grid));\n",
        CASES=cases,
    )
    for shape, f, seen in zip(EVERY_SHAPE, fields, out["cases"], strict=True):
        assert seen["big"] == pytest.approx(f.big, rel=1e-12), shape
        assert seen["grows"] == pytest.approx(f.grows, rel=1e-9), shape


def test_places_that_cannot_keep_their_spots_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    # Given no rounds to find their middles, two dots in each other's push
    # miss their spots: the wall is refused in the potter's words, not planned
    # with its biggest tiles somewhere else.
    monkeypatch.setattr(sm, "_MOST_ROUNDS", 0)
    plan = places("smooth", G("point", 0.3, 0.5, 0.25), G("point", 0.7, 0.5, 0.25))
    assert not plan.ok and not plan.tiles
    assert plan.problems == (
        "Together these places push the tiles too far for each to stay where it is. "
        "Use fewer places, shorter Reaches or a bigger smallest tile, or In steps.",
    )


# ------------------------------------------------------------ a real save


def test_a_wall_of_places_saves_every_tile_with_its_print_file(tmp_path: Path) -> None:
    from test_wall_clay import asked_with, print_of, saved, wall_payload

    from clayline.webui.app import wall_tile_print_file

    asked = asked_with(None)
    studio = tw.Tessellations(print_file=wall_tile_print_file)
    job = {
        "wall_width_mm": 240.0,
        "columns": 2,
        "rows": 1,
        "design": "flat",
        "tile_sizes": "steps",
        "grow_fields": [
            {"kind": "point", "x": 0.1, "y": 0.5, "reach": 0.3},
            {"kind": "oval", "x": 0.85, "y": 0.6, "w": 0.2, "h": 0.5, "turn": 0, "reach": 0.2},
        ],
    }
    payload = wall_payload(job, None, height=120.0)
    planned = studio.plan({**payload, "print": print_of(asked)})
    assert planned["ok"] is True, planned["problems"]
    facts = planned["facts"]
    assert len(facts["places"]) == 2 and facts["grow_fields"][1]["kind"] == "oval"
    status = saved(studio, payload, asked, tmp_path)
    assert status["state"] == "finished", status
    made = status["print_files"]
    assert made["made"] == facts["tiles"] and made["without"] == []
    folder = Path(status["folder"])
    assert len(list(folder.glob("*.gcode"))) == facts["tiles"]
    sheet = (folder / status["sheet"]).read_text(encoding="utf-8")
    assert "further from the places split into smaller tiles" in sheet
    assert "Biggest tiles in 2 places: a dot at 24 × 60 mm and an oval 48 × 60 mm at " in sheet


def test_a_wall_of_places_comes_back_through_the_page_s_own_routes() -> None:
    # The places' facts go to the page as JSON, and the 3D view is answered
    # for a wall of places with its hanger, as for a wall of one dot.
    client = TestClient(create_app())
    sent = [
        {"kind": "point", "x": 0.25, "y": 0.5, "reach": 1 / 3},
        {"kind": "oval", "x": 0.75, "y": 0.5, "w": 0.15, "h": 0.3, "reach": 0.25},
    ]
    job = {
        "wall_width_mm": 600,
        "columns": 6,
        "rows": 3,
        "design": "cleat",
        "tile_sizes": "smooth",
        "grow_fields": sent,
    }
    body = {"blank": {"height_mm": 300}, "job": job}
    answer = client.post("/api/tessellations/plan", json=body)
    assert answer.status_code == 200, answer.text
    plan = answer.json()
    assert plan["ok"] is True, plan["problems"]
    facts = plan["facts"]
    assert [place["members"] for place in facts["places"]] == [[0], [1]]
    assert facts["places_words"].startswith("Biggest tiles in 2 places: a dot at 150 × 150 mm")
    assert facts["places_off"] == []
    surface = client.post("/api/tessellations/surface", json=body)
    assert surface.status_code == 200, surface.text
    surface = surface.json()
    assert surface["ok"] is True, surface["problems"]
    assert len(surface["tiles"]) == facts["tiles"]
    assert facts["design"] == surface["design"] == "cleat" and surface["rail"] is not None
    # Sent through the steps too, the same places plan.
    steps = client.post(
        "/api/tessellations/plan", json={**body, "job": {**job, "tile_sizes": "steps"}}
    ).json()
    assert steps["ok"] is True and len(steps["facts"]["places"]) == 2


# --------------------------------------------- the page's copies (section 0)
#
# The page keeps its own copies of the places, the In steps split and the
# Smoothly push for the live view, pinned here to the tile maker's own.

# Places of every kind for the page's copies: turned, rounded, curved, half
# off the wall and dented, and touching.
PAGE_PLACES = {
    "two dots": (G("point", 0.3, 0.5, 0.25), G("point", 0.75, 0.4, 0.2)),
    "oval and dot": (
        G("oval", 0.35, 0.5, 0.2, w=0.2, h=0.3, turn=20),
        G("point", 0.8, 0.5, 0.2),
    ),
    "box": (G("box", 0.5, 0.5, 0.3, w=0.25, h=0.35, turn=15),),
    "polygon": (G("polygon", 0.5, 0.55, 0.3, w=0.3, h=0.4, sides=5, round=0.5, turn=10),),
    "L half off": (
        G(
            "shape",
            0.05,
            0.5,
            0.25,
            points=((-0.1, 0.2), (0.25, 0.2), (0.25, 0.45), (0.1, 0.45), (0.1, 0.8), (-0.1, 0.8)),
        ),
    ),
    "curved": (KINDS["shape"],),
    # A drawn place with one point given twice in a row.
    "repeated point": (
        G(
            "shape",
            0.5,
            0.5,
            0.25,
            points=((0.35, 0.3), (0.6, 0.3), (0.6, 0.3), (0.62, 0.65), (0.38, 0.6)),
        ),
    ),
    "touching": (
        G("oval", 0.4, 0.5, 0.25, w=0.2, h=0.3),
        G("box", 0.55, 0.5, 0.2, w=0.15, h=0.15, turn=30),
        G("point", 0.85, 0.2, 0.15),
    ),
}


def _page(body: str, **constants: object) -> dict:
    from test_tessellations_page import _run

    return _run(body, **constants)


def _sent(fields) -> list[dict]:
    return [field.as_dict() for field in fields]


def test_the_page_lays_each_place_as_the_tile_maker_does() -> None:
    wall = (600.0, 300.0)
    cases = [
        {"job": {"grow_fields": _sent(fields)}, "wall": list(wall)}
        for fields in PAGE_PLACES.values()
    ]
    out = _page(
        "  out.cases = CASES.map((each) => wall.placesOn(each.job, each.wall));\n", CASES=cases
    )
    for (name, fields), seen in zip(PAGE_PLACES.items(), out["cases"], strict=True):
        assert seen["broken"] is False, name
        for field, outline in zip(fields, seen["outlines"], strict=True):
            theirs = sf.outline(field, *wall)
            if theirs is None:
                assert outline is None, name
                continue
            assert np.allclose(np.asarray(outline), theirs, rtol=0, atol=1e-9), name
        found, off = sf.places(fields, *wall)
        assert seen["off"] == off, name
        assert [place["members"] for place in seen["places"]] == [
            list(place.members) for place in found
        ], name
        for mine, place in zip(seen["places"], found, strict=True):
            assert mine["reach"] == pytest.approx(place.reach, abs=1e-9), name
            assert mine["middle"] == [
                pytest.approx(place.middle[0], abs=1e-9),
                pytest.approx(place.middle[1], abs=1e-9),
            ], name
            assert mine["dented"] is place.dented, name
            if len(place.hull) >= 3:
                hull = shapely.Polygon(mine["hull"])
                assert hull.symmetric_difference(shapely.Polygon(place.hull)).area < 1e-6, name
            else:
                assert np.allclose(np.asarray(mine["hull"]), place.hull, atol=1e-9), name
    # The L half off the wall dents in, and only its part on the wall counts.
    l_shape = out["cases"][list(PAGE_PLACES).index("L half off")]["places"][0]
    assert l_shape["dented"] is True
    assert min(x for x, _y in l_shape["hull"]) == pytest.approx(0.0)


def _rectangles(leaves, pitch_u, pitch_v, gap) -> list:
    rects = []
    for level, gx, gy in leaves:
        across, up = pitch_u / 2**level, pitch_v / 2**level
        left, bottom = gx * across, gy * up
        rects.append((left, bottom, left + across - gap, bottom + up - gap))
    return rects


def _bricks(found, pitch_u, pitch_v, gap, deepest) -> list:
    across, up = pitch_u / 2 ** (deepest + 1), pitch_v / 2**deepest
    rects = []
    for leaf in found:
        high = 2 ** (deepest - leaf.level)
        left, bottom = leaf.start * across, leaf.course * high * up
        rects.append((left, bottom, leaf.end * across - gap, bottom + high * up - gap))
    return rects


def _boxes(outlines) -> list:
    return sorted(
        tuple(
            round(value, 6)
            for value in (
                min(x for x, _y in outline),
                min(y for _x, y in outline),
                max(x for x, _y in outline),
                max(y for _x, y in outline),
            )
        )
        for outline in outlines
    )


def test_the_page_splits_and_pushes_the_same_tiles_for_places() -> None:
    cases = []
    for fields in PAGE_PLACES.values():
        cases.append(
            {
                "job": {
                    "shape": "rectangle",
                    "tile_sizes": "steps",
                    "grow_fields": _sent(fields),
                    "columns": 6,
                    "rows": 3,
                    "joint_mm": 3.0,
                    "smallest_mm": None,
                },
                "wall": [600.0, 300.0],
                "sizes": 3,
            }
        )
    for name in ("two dots", "oval and dot", "L half off", "touching"):
        cases.append(
            {
                "job": {
                    "shape": "brick",
                    "brick_kind": "level",
                    "tile_sizes": "steps",
                    "grow_fields": _sent(PAGE_PLACES[name]),
                    "columns": 4,
                    "rows": 6,
                    "joint_mm": 3.0,
                    "smallest_mm": None,
                },
                "wall": [1200.0, 600.0],
                "sizes": 3,
            }
        )
    for name in ("two dots", "oval and dot", "box", "polygon", "L half off", "curved", "touching"):
        cases.append(
            {
                "job": {
                    "shape": "rectangle",
                    "tile_sizes": "smooth",
                    "grow_fields": _sent(PAGE_PLACES[name]),
                    "columns": 6,
                    "rows": 4,
                    "joint_mm": 3.0,
                    "smallest_mm": 47.0,
                },
                "wall": [600.0, 400.0],
                "sizes": 1,
            }
        )
    # Sixteen dots, which only land when each round's step is halved as needed.
    cases.append(
        {
            "job": {
                "shape": "rectangle",
                "tile_sizes": "smooth",
                "grow_fields": _sent(SIXTEEN),
                "columns": 14,
                "rows": 5,
                "joint_mm": 3.0,
                "smallest_mm": None,
            },
            "wall": [1219.0, 610.0],
            "sizes": 1,
        }
    )
    out = _page(
        "  out.cases = CASES.map((each) => wall.liveTiles(each.job, each.wall, each.sizes));\n",
        CASES=cases,
    )
    for case, live in zip(cases, out["cases"], strict=True):
        job = case["job"]
        wide, tall = case["wall"]
        joint = job["joint_mm"]
        asked = rt.TileJob(
            wall_width_mm=wide,
            columns=job["columns"],
            rows=job["rows"],
            joint_mm=joint,
            design="flat",
            shape=job["shape"],
            tile_sizes=job["tile_sizes"],
            grow_fields=sf.read(job["grow_fields"]),
            sizes=case["sizes"] if job["tile_sizes"] == "steps" else None,
            smallest_mm=job["smallest_mm"],
        )
        sizing = {
            "wall_w": wide,
            "wall_h": tall,
            "pitch_u": (wide + joint) / job["columns"],
            "pitch_v": (tall + joint) / job["rows"],
            "joint": joint,
        }
        assert live is not None and not live["over"], job
        if job["tile_sizes"] == "steps":
            deepest = case["sizes"] - 1
            if job["shape"] == "brick":
                depth = gt.brick_depths(asked, sizes=case["sizes"], **sizing)
                theirs = _bricks(
                    gt.brick_leaves(depth, deepest),
                    sizing["pitch_u"],
                    sizing["pitch_v"],
                    joint,
                    deepest,
                )
            else:
                depth, _point = gt.split_depths(asked, sizes=case["sizes"], **sizing)
                theirs = _rectangles(
                    gt.leaves(depth, deepest), sizing["pitch_u"], sizing["pitch_v"], joint
                )
            # The places split the wall into more than one size.
            assert depth.max() >= 1, job
            assert _boxes(live["tiles"]) == sorted(
                tuple(round(value, 6) for value in rect) for rect in theirs
            ), job
        else:
            f = sm.field(asked, grow=1.0, **sizing)
            grid = sm._Grid(f, wide, tall, asked, joint)
            theirs = [shapely.Polygon(grid._on_wall(grid.quad(*key))) for key in sorted(grid.owner)]
            mine = [shapely.Polygon(outline) for outline in live["tiles"]]
            assert len(mine) == len(theirs), job
            for shape in mine:
                assert any(
                    shape.symmetric_difference(other).area < 1e-6
                    for other in theirs
                    if other.centroid.distance(shape.centroid) < 1.0
                ), job


_WALL_VIEW = r"""
  await smallWall(4, 2, 600);
  click('input[name="tessTileSizes"][value="steps"]');
  await settle(1000);
  const marks = (kind) => $$(`#tessWallGrid .tess-grow-${kind}`).length;
  const grid = $("#tessWallGrid");
  const press = (kind, x, y) => grid.dispatchEvent(
    new PointerEvent(kind, { bubbles: true, clientX: x, clientY: y, pointerId: 1, button: 0 }),
  );
  const tap = async (x, y) => {
    press("pointerdown", x, y);
    press("pointerup", x, y);
    grid.dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: x, clientY: y }));
    await settle(1000);
  };
  out.reach = { label: words("#tessRingField span"), tip: $("#tessRingField").title };
  // Today's dot: a click places one point place, sent as its point too.
  await tap(150, 75);
  out.dot = {
    sent: jobs().at(-1).grow_fields, point: jobs().at(-1).grow_point,
    reach: marks("reach"), dots: marks("dot"), places: wall.places(),
  };
  const seen = () => ({
    ok: wall.state().plan.ok,
    places: marks("place"), reach: marks("reach"), hull: marks("hull"), dots: marks("dot"),
    notes: $$("#tessPlaceNotes p").map((note) => note.textContent),
    hint: words("#tessStepsHint"),
    boxes: shown("#tessPointAcrossField"),
    sent: jobs().at(-1).grow_fields, point: jobs().at(-1).grow_point,
    // Each Reach line, by the place it is for, and the wall it is drawn on.
    lines: $$("#tessWallGrid .tess-grow-reach[data-place]")
      .map((line) => [Number(line.getAttribute("data-place")), line.getAttribute("d")]),
    hulls: $$("#tessWallGrid .tess-grow-hull")
      .map((line) => [Number(line.getAttribute("data-place")), line.getAttribute("d")]),
    wall: wall.state().plan.facts.wall_fired,
    readout: words("#tessGridReadout"),
    rails: wall.state().plan.facts.rail?.pieces?.length ?? 0,
  });
  out.set = wall.setPlaces(PLACES);
  await settle(1000);
  out.steps = seen();
  // A click inside a place, well clear of its line, picks a tile: the
  // middle of the drawn L's upright arm. (The middle of the wall lies on the
  // small oval, so near its line that a click there chooses the oval: a
  // click on a place's line chooses it, requested 2026-12-08.)
  await tap(66, 60);
  out.picked = { selected: Boolean(wall.state().selected), places: wall.places().length };
  click('input[name="tessTileSizes"][value="smooth"]');
  await settle(1000);
  out.smooth = seen();
  out.refused = wall.setPlaces([{ kind: "nothing", x: 0.5, y: 0.5, reach: 0.2 }]);
  out.kept = wall.places().length;
  // Hung on cleats: the readout counts the short rails, Smoothly and In steps.
  click('input[name="tessDesign"][value="cleat"]');
  await settle(1000);
  out.hung = [seen()];
  click('input[name="tessTileSizes"][value="steps"]');
  await settle(1000);
  out.hung.push(seen());
"""


def test_the_wall_view_draws_every_place_its_reach_and_what_it_says() -> None:
    fields = (
        # A drawn L, which dents in.
        G(
            "shape",
            0.3,
            0.5,
            0.4,
            points=((0.15, 0.2), (0.45, 0.2), (0.45, 0.4), (0.3, 0.4), (0.3, 0.8), (0.15, 0.8)),
        ),
        # An oval holding no tile's middle, and a box holding none In steps.
        G("oval", 0.5, 0.5, 0.2, w=0.04, h=0.06),
        G("box", 0.8, 0.5, 0.4, w=0.2, h=0.4, turn=10),
        # An oval off the wall.
        G("oval", 1.4, 0.5, 0.2, w=0.1, h=0.1),
    )
    out = _page(_WALL_VIEW, PLACES=_sent(fields))
    assert out["reach"]["label"] == "Reach (mm)"
    assert not re.search(r"\bring\b", out["reach"]["tip"], re.IGNORECASE)
    assert "dashed circle" in out["reach"]["tip"]
    dot = out["dot"]
    third = pytest.approx(1 / 3)
    half = pytest.approx(0.5)
    assert dot["sent"] == [{"kind": "point", "x": half, "y": half, "reach": third}]
    assert dot["point"] == [half, half, third]
    assert dot["places"] == dot["sent"] and (dot["reach"], dot["dots"]) == (1, 1)
    assert out["set"] is True
    steps = out["steps"]
    assert steps["ok"] is True
    assert steps["sent"] == _sent(fields) and steps["point"] is None
    # Every place's outline; a Reach for each with a part on the wall.
    assert (steps["places"], steps["reach"], steps["hull"], steps["dots"]) == (4, 3, 0, 0)
    assert sorted(steps["notes"]) == sorted([sf.TOO_SMALL, sf.TOO_SMALL, sf.OFF_WALL])
    assert steps["hint"].startswith("Tiles are biggest in each place")
    assert steps["boxes"] is False
    assert out["picked"] == {"selected": True, "places": 4}
    smooth = out["smooth"]
    assert smooth["ok"] is True
    # The L is pushed as its outline made round-out, drawn dotted, and the
    # L and the box are told that tiles stay long beside a straight side.
    assert (smooth["places"], smooth["reach"], smooth["hull"]) == (4, 3, 1)
    straight = (
        "Tiles stay long beside a straight side. An oval place, or In steps, keeps them even."
    )
    assert sorted(smooth["notes"]) == sorted([straight, sf.TOO_SMALL, straight, sf.OFF_WALL])
    assert (out["refused"], out["kept"]) == (False, 4)
    # A flat wall hangs on no rail; hung on cleats, the readout counts the
    # short rails, one behind each tile that hangs.
    assert steps["rails"] == smooth["rails"] == 0
    assert "rail" not in steps["readout"] and "rail" not in smooth["readout"]
    for hung in out["hung"]:
        assert hung["ok"] is True
        rails = hung["rails"]
        tail = f" · {rails} short rail{'' if rails == 1 else 's'}"
        assert hung["readout"].endswith(tail) if rails else "rail" not in hung["readout"]
    assert out["hung"][1]["rails"] > 0
    # Each Reach line lies its Reach out from the place: In steps from its
    # part on the wall (traced for the L, which dents in, within a square of
    # its tracing), under Smoothly from the outline the push takes.
    wide, tall = steps["wall"]
    for k, d in steps["lines"]:
        corners = _drawn(d, tall)
        assert len(corners) == 1 and len(corners[0]) >= 12, k
        part = sf.on_wall(fields[k], wide, tall)
        reach = fields[k].reach * wide
        span = max(part.bounds[2] - part.bounds[0], part.bounds[3] - part.bounds[1])
        near = (span + 2.1 * reach) / 96 if k == 0 else 2e-3
        far = [part.distance(shapely.Point(x, y)) for x, y in corners[0]]
        assert max(abs(each - reach) for each in far) < near, k
    assert sorted(k for k, _d in steps["lines"]) == [0, 1, 2]
    found, _off = sf.places(fields, wide, tall)
    hulls = {place.members[0]: shapely.Polygon(place.hull) for place in found}
    for k, d in smooth["lines"]:
        (corners,) = _drawn(d, tall)
        reach = next(place.reach for place in found if place.members[0] == k)
        far = [hulls[k].distance(shapely.Point(x, y)) for x, y in corners]
        assert max(abs(each - reach) for each in far) < 2e-3, k
    ((k, d),) = smooth["hulls"]
    assert k == 0
    assert shapely.Polygon(_drawn(d, tall)[0]).symmetric_difference(hulls[0]).area < 1e-2


# Two places too small to hold a tile, side by side: their notes would sit
# on one another.  Each note's box is worked out from where it is put, as a
# browser would lay it, 160 x 40 on a wall drawn 600 x 300.
_SPREAD = r"""
  await smallWall(4, 2, 600);
  click('input[name="tessTileSizes"][value="steps"]');
  await settle(1000);
  const proto = Object.getPrototypeOf($("#tessPlaceNotes"));
  const plain = proto.getBoundingClientRect;
  proto.getBoundingClientRect = function () {
    if (!this.classList.contains("tess-place-note")) return plain.call(this);
    const x = (parseFloat(this.style.left) / 100) * 600 - 80;
    const over = this.classList.contains("is-over");
    const y = (parseFloat(this.style.top) / 100) * 300 - (over ? 40 : 0);
    return { left: x, right: x + 160, top: y, bottom: y + 40, width: 160, height: 40 };
  };
  wall.setPlaces(PLACES);
  await settle(1000);
  out.notes = $$("#tessPlaceNotes p").map((note) => ({
    words: note.textContent, rect: note.getBoundingClientRect(), shift: note.style.translate || "",
  }));
  proto.getBoundingClientRect = plain;
"""


def test_notes_beside_places_never_cover_one_another() -> None:
    fields = (
        G("oval", 0.45, 0.5, 0.2, w=0.01, h=0.01),
        G("oval", 0.5, 0.5, 0.2, w=0.01, h=0.01),
        G("point", 0.1, 0.1, 0.2),
    )
    notes = _page(_SPREAD, PLACES=_sent(fields))["notes"]
    assert [note["words"] for note in notes] == [sf.TOO_SMALL, sf.TOO_SMALL]
    laid = []
    for note in notes:
        rect, shift = note["rect"], note["shift"]
        moved = float(shift.split()[1][: -len("px")]) if shift else 0.0
        laid.append((rect["left"], rect["right"], rect["top"] + moved, rect["bottom"] + moved))
    # The second is moved clear of the first, and they no longer meet.
    assert notes[0]["shift"] == "" and notes[1]["shift"]
    (l1, r1, t1, b1), (l2, r2, t2, b2) = laid
    assert not (l1 < r2 and l2 < r1 and t1 < b2 and t2 < b1)


# Places that can't keep their spots under Smoothly: the page shows the
# tile maker's words with the rest of what to change in place of the wall.
# The page works a wall of places live only through its liveTiles, which
# gives nothing (null) when they can't land; here its search finds them.
_REFUSED = r"""
  await smallWall(4, 2, 600);
  click('input[name="tessTileSizes"][value="smooth"]');
  await settle(1000);
  out.set = wall.setPlaces(PLACES);
  await settle(1000);
  out.ok = wall.state().plan.ok;
  out.sent = jobs().at(-1).grow_fields;
  out.error = shown("#tessErrorState");
  out.wallShown = shown("#tessWallState");
  out.problems = $$("#tessProblemList li").map((item) => item.textContent);
  out.live = wall.liveTiles(
    { shape: "rectangle", tile_sizes: "smooth", grow_fields: PLACES, columns: 4, rows: 2,
      joint_mm: 3, smallest_mm: null },
    [600, 300], 1,
  ) === null ? "none" : "tiles";
"""


def test_a_wall_whose_places_cannot_keep_their_spots_says_so_on_the_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The tile maker's search is given no rounds, so these two dots miss
    # their spots there; the page's own search is left as it is.
    monkeypatch.setattr(sm, "_MOST_ROUNDS", 0)
    fields = (G("point", 0.3, 0.5, 0.25), G("point", 0.7, 0.5, 0.25))
    out = _page(_REFUSED, PLACES=_sent(fields))
    assert out["set"] is True and out["ok"] is False
    assert out["sent"] == _sent(fields)
    assert out["error"] is True and out["wallShown"] is False
    assert out["problems"] == [
        "Together these places push the tiles too far for each to stay where it is. "
        "Use fewer places, shorter Reaches or a bigger smallest tile, or In steps."
    ]
    # Those two dots do keep their spots on the page, which lays their tiles.
    assert out["live"] == "tiles"


def _drawn(d: str, tall: float) -> list[list[tuple[float, float]]]:
    """The closed lines of a path drawn on the wall, in its own millimetres up
    from its bottom left."""

    lines = []
    for piece in d.split("M")[1:]:
        numbers = [float(n) for n in re.findall(r"-?[0-9.]+(?:e-?[0-9]+)?", piece)]
        lines.append([(x, tall - y) for x, y in zip(numbers[::2], numbers[1::2], strict=True)])
    return lines


# The page starts from the job the server gives: its places, or else the one
# dot an older job's point stands for, and Reset brings them back.
_STARTS = r"""
  await settle(1000);
  const before = () => ({ job: wall.state().job, places: wall.places() });
  out.start = before();
  wall.places()[0] && (wall.places()[0].x = 0.99);
  out.copied = wall.places();
  wall.setPlaces([{ kind: "point", x: 0.1, y: 0.1, reach: 0.1 }]);
  out.moved = wall.places();
  click("#tessResetButton");
  out.reset = before();
"""


def _starting(monkeypatch: pytest.MonkeyPatch, **job: object) -> dict:
    plain = tw.job_defaults()
    start = {key: value for key, value in plain.items() if key not in job or job[key] is not ...}
    start.update({key: value for key, value in job.items() if value is not ...})
    monkeypatch.setattr(tw, "job_defaults", lambda: dict(start))
    return _page(_STARTS)


def test_the_page_starts_from_the_server_s_places_or_its_older_dot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # An older job's point, with no places at all: one dot, sent as its point too.
    older = _starting(monkeypatch, grow_fields=..., grow_point=[0.3, 0.6, 0.25])
    dot = [{"kind": "point", "x": 0.3, "y": 0.6, "reach": 0.25}]
    assert older["start"]["places"] == dot
    assert older["start"]["job"]["grow_fields"] == dot
    assert older["start"]["job"]["grow_point"] == [0.3, 0.6, 0.25]
    assert older["copied"] == dot and older["moved"] != dot
    assert older["reset"] == older["start"]
    # Places of two kinds: kept as they came, the point left out.
    two = _sent(PAGE_PLACES["oval and dot"])
    places = _starting(monkeypatch, grow_fields=two, grow_point=None)
    assert places["start"]["places"] == two
    assert places["start"]["job"]["grow_fields"] == two
    assert places["start"]["job"]["grow_point"] is None
    assert places["copied"] == two
    assert places["reset"] == places["start"]
    # Something that is not a place leaves the page's own start: no places.
    broken = _starting(
        monkeypatch,
        grow_fields=[{"kind": "star", "x": 0.5, "y": 0.5, "reach": 0.2}],
        grow_point=None,
    )
    assert broken["start"]["places"] == []
    assert broken["start"]["job"]["grow_fields"] is None
    assert broken["start"]["job"]["grow_point"] is None
    assert broken["reset"] == broken["start"]
