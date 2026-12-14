"""Tiles only as deep as the wall needs (docs/plan-size-fields-and-outline-shapes.md,
sections 7 and 11; requested 2026-12-08: the shallowest wall covering possible).

The wall's Weaves and Images are measured where they really fall on the wall
(wall_pattern.wall_swing), never short of the face the print files lay, and
every tile is only as deep as that and the least its back needs.
"""

from __future__ import annotations

import time
from dataclasses import replace
from typing import Any

import numpy as np
import pytest
from test_wall_pattern import moved, sliced_tile

from clayline import relief_tiles as rt
from clayline.wall_pattern import (
    SWING_TOLERANCE_MM,
    _measure,
    amplitude_most,
    face_room,
    pattern_swing,
    tile_swing,
    wall_field,
    wall_swing,
)
from clayline.wave import evaluate_curve, preset_pattern
from clayline.weave_models import CurvePoint, ExtraWeave, Pattern

COIL = 5.0
LAYER = 1.5


def weaves(*more: dict[str, Any], **first: Any) -> Pattern:
    """Weave 1 a sine (or ``wave``), and each of ``more`` an extra weave on it."""

    base = preset_pattern(first.pop("wave", "sine"))
    sine = preset_pattern("sine").wave
    return replace(
        base,
        settings=replace(base.settings, **first),
        extra_weaves=tuple(ExtraWeave(**{"wave": sine, **extra}) for extra in more),
    )


def owners_like() -> Pattern:
    """Two weaves like the owner's (section 11): a noise and a deep sine, turned
    opposite ways."""

    return weaves(
        {"amplitude": 51.0, "wavelength": 127.0, "rotate_deg": -61.9},
        wave="noise",
        amplitude=8.5,
        wavelength=30.0,
        rotate_deg=41.4,
    )


def blank_wall(width: float, height: float, columns: int, rows: int, **job: Any) -> rt.WallPlan:
    job.setdefault("design", "flat")
    return rt.plan_wall(
        rt.blank_relief(height / width, name="blank"),
        rt.TileJob(
            wall_width_mm=width, columns=columns, rows=rows, coil_mm=COIL, layer_mm=LAYER, **job
        ),
    )


def swing(pattern: Pattern, plan: rt.WallPlan) -> tuple[float, float]:
    return wall_swing(pattern, wall_w=plan.wall_w, wall_h=plan.wall_h, layer_mm=plan.job.layer_mm)


def laid(pattern: Pattern, plan: rt.WallPlan) -> np.ndarray:
    """How far the pattern moves a plain face on every layer of every tile, as
    the wall's picture and its print files both lay it (wall_field)."""

    layers = max(1, round(plan.tile_w / plan.job.layer_mm))
    levels = (np.arange(layers) + 0.5) * plan.job.layer_mm
    lefts = np.array([plan.tile_left(c) for c in range(plan.job.columns)])
    up = np.linspace(0.0, plan.tile_h, 241)
    rows = [
        wall_field(
            pattern,
            up=up,
            surface=np.zeros((layers, len(lefts), len(up))),
            levels=levels,
            lefts=lefts,
            bottom=plan.tile_bottom(row),
            layer_mm=plan.job.layer_mm,
            wall_w=plan.wall_w,
            wall_h=plan.wall_h,
        )
        for row in range(plan.job.rows)
    ]
    return np.stack(rows)


# --------------------------------------------------------------- the measure


def test_where_two_weaves_troughs_meet_the_measure_is_their_sum() -> None:
    # On a wall this size, two weaves turned opposite ways meet trough to
    # trough somewhere, so the measure saves nothing: what the plan's
    # section 11 found on a wall like the owner's.
    plan = blank_wall(600.0, 300.0, 6, 3)
    pattern = owners_like()
    inward, outward = swing(pattern, plan)
    summed_in, summed_out = pattern_swing(pattern)
    assert summed_in - 0.2 < inward <= summed_in + 1e-9
    assert summed_out - 0.2 < outward <= summed_out + 1e-9
    # And the tiles' faces, as the print lays them, do reach that far.
    real = laid(pattern, plan)
    assert inward - 0.5 < -real.min() <= inward + 1e-9
    assert outward - 0.5 < real.max() <= outward + 1e-9


def test_where_two_weaves_troughs_never_meet_the_measure_is_less_than_their_sum() -> None:
    # Two waves running the same way, one twice as long as the other: their
    # troughs never fall on one spot anywhere on the wall.
    plan = blank_wall(600.0, 300.0, 6, 3)
    pattern = weaves({"amplitude": 4.0, "wavelength": 20.0}, amplitude=4.0, wavelength=40.0)
    inward, outward = swing(pattern, plan)
    real = laid(pattern, plan)
    # Four and four, at their deepest together about 7.0 mm, not 8.
    assert inward < pattern_swing(pattern)[0] - 0.8
    assert outward < pattern_swing(pattern)[1] - 0.8
    assert -real.min() <= inward + 1e-9 and real.max() <= outward + 1e-9
    assert inward <= -real.min() + SWING_TOLERANCE_MM + 0.05
    assert outward <= real.max() + SWING_TOLERANCE_MM + 0.05


def test_a_wall_shorter_than_one_wave_is_measured_on_the_wall_alone() -> None:
    # A wave three times as long as the wall is tall, running up it: the
    # wall holds only part of it, so only that part counts.
    plan = blank_wall(240.0, 160.0, 2, 2)
    pattern = weaves(amplitude=5.0, wavelength=480.0)
    inward, outward = swing(pattern, plan)
    real = laid(pattern, plan)
    assert inward + outward < 0.8 * sum(pattern_swing(pattern))
    assert -real.min() <= inward + 1e-9 and real.max() <= outward + 1e-9
    # Read as far as half a layer past the wall's bottom and top, where a
    # tile standing on either edge may lay its last layer, and no further.
    edges = 5.0 * np.asarray(
        evaluate_curve(pattern.wave, np.array((-0.5 * LAYER, plan.wall_h + 0.5 * LAYER)) / 480.0)
    )
    deepest, highest = max(-real.min(), -edges.min()), max(real.max(), edges.max())
    assert inward <= deepest + 0.05 and outward <= highest + 0.05


def test_a_last_layer_past_the_walls_top_is_measured_too() -> None:
    # A tile standing on its bottom edge is sliced in whole layers, and its
    # last layer goes on when half a layer or more is left, so the top row's
    # last layer can be cut past the top of the wall.  Read at its coil's
    # middle (2026-12-10) it stays within half a layer under the top.  A weave
    # that dips steeply just there dips that layer's face, and the wall's
    # measure holds it.
    plan = blank_wall(240.0, 161.0, 2, 2, stand_on="bottom")
    dip = (CurvePoint(0.0, 0.0), CurvePoint(0.9, 0.0), CurvePoint(0.95, -1.0))
    base = preset_pattern("sine")
    pattern = replace(
        base,
        wave=dip,
        settings=replace(base.settings, amplitude=10.0, wavelength=plan.wall_h / 0.93),
    )
    sliced = sliced_tile(plan, 1, 0)
    top = max(float(np.max(ring.wall.along_mm)) for layer in sliced.layers for ring in layer.rings)
    layer = plan.job.layer_mm
    assert top + layer > plan.wall_h + 0.1
    assert plan.wall_h - layer / 2.0 - 1e-9 <= top <= plan.wall_h
    deepest = 0.0
    for layer in sliced.layers:
        for ring in layer.rings:
            out = moved(ring, pattern) @ np.array((0.0, 1.0))
            deepest = max(deepest, float(-out[ring.wall.weight >= 1.0].min()))
    inward, _outward = swing(pattern, plan)
    assert deepest <= inward + 1e-9
    assert tile_swing(pattern, sliced)[0] <= inward + SWING_TOLERANCE_MM


def test_a_tiles_own_measure_reads_no_further_across_than_its_walls() -> None:
    # A tile standing on its right edge counts a layer a little past the
    # wall's left edge, and its own measure reads a few layers past that.  A
    # weave turned to run across the wall that dips only out there, where no
    # tile lays anything, must not make Mesh Mode find less room in the tile
    # than the wall was planned with.
    plan = blank_wall(240.0, 160.0, 2, 2, stand_on="right")
    dip = (
        CurvePoint(0.0, 0.0),
        CurvePoint(0.9, 0.0),
        CurvePoint(0.901, -1.0),
        CurvePoint(0.902, 0.0),
    )
    base = preset_pattern("sine")
    # Turned a quarter the other way, the phase is (across - 40) / wavelength
    # on this wall, so the dip sits about 5.5 mm left of the wall's edge.
    pattern = replace(
        base,
        wave=dip,
        settings=replace(base.settings, amplitude=10.0, wavelength=459.6, rotate_deg=-90.0),
    )
    inward, _outward = swing(pattern, plan)
    assert inward < 0.1
    for column in range(plan.job.columns):
        assert tile_swing(pattern, sliced_tile(plan, 0, column))[0] <= inward + SWING_TOLERANCE_MM


@pytest.mark.parametrize(
    "pattern",
    [
        owners_like(),
        weaves(
            {"amplitude": 3.0, "wavelength": 26.0, "twist": 0.13, "rotate_deg": 70.0},
            amplitude=2.5,
            wavelength=31.0,
            twist=0.21,
        ),
        weaves(
            {"amplitude": 3.0, "wavelength": 17.0, "layer_skip_enabled": True},
            amplitude=2.0,
            wavelength=23.0,
            rotate_deg=-20.0,
            fade_in_layers=3,
        ),
    ],
    ids=["owners", "twisted", "skipped"],
)
def test_the_measure_is_never_short_of_the_face_the_print_lays(pattern: Pattern) -> None:
    plan = blank_wall(240.0, 160.0, 2, 2)
    inward, outward = swing(pattern, plan)
    real = laid(pattern, plan)
    assert -real.min() <= inward + 1e-9
    assert real.max() <= outward + 1e-9
    assert inward <= pattern_swing(pattern)[0] + 1e-9
    assert outward <= pattern_swing(pattern)[1] + 1e-9


@pytest.mark.parametrize("stand_on", ["left", "bottom", "right"])
def test_a_tiles_own_measure_holds_every_ring_it_prints(stand_on: str) -> None:
    # Read from the sliced tile itself, as Mesh Mode reads a saved tile, with
    # Rotate and Twist both set, on each edge a tile prints standing on.
    plan = blank_wall(240.0, 160.0, 2, 2, stand_on=stand_on)
    pattern = weaves(
        {"amplitude": 3.0, "wavelength": 26.0, "twist": 0.13, "rotate_deg": 70.0},
        amplitude=2.5,
        wavelength=31.0,
        twist=0.21,
        rotate_deg=35.0,
    )
    sliced = sliced_tile(plan, 1, 0)
    inward, outward = tile_swing(pattern, sliced)
    deepest = highest = 0.0
    for layer in sliced.layers:
        for ring in layer.rings:
            push = moved(ring, pattern, layer_coordinate=float(layer.index))
            out = push @ np.array((0.0, 1.0))
            face = ring.wall.weight >= 1.0
            deepest = max(deepest, float(-out[face].min()))
            highest = max(highest, float(out[face].max()))
    assert deepest <= inward + 1e-9 and highest <= outward + 1e-9
    wall_in, wall_out = swing(pattern, plan)
    assert inward <= wall_in + SWING_TOLERANCE_MM and outward <= wall_out + SWING_TOLERANCE_MM


def test_measuring_a_large_wall_takes_a_small_share_of_a_second() -> None:
    # A 1219 x 610 mm wall of 14 x 5 tiles with two weaves and an Image (the
    # plan's section 7), and once more with a steep Twist, which makes the
    # measure start from the most pieces.
    from clayline.image_relief import ImageEffect, image_catalogue

    plan = blank_wall(1219.0, 610.0, 14, 5)
    image = ImageEffect(source_id=image_catalogue()[0]["id"], amplitude=2.5)
    plain = replace(owners_like(), images=(image,))
    steep = replace(plain, settings=replace(plain.settings, twist=0.45))
    sizes = {"wall_w": plan.wall_w, "wall_h": plan.wall_h, "layer_mm": plan.job.layer_mm}
    for pattern in (plain, steep):
        times = []
        for _ in range(3):
            _measure.cache_clear()
            started = time.perf_counter()
            swing(pattern, plan)
            # And every Amplitude's far end, as a plan left to follow asks.
            amplitude_most(pattern, None, None, 300.0, **sizes)
            amplitude_most(pattern, 20.0, 200.0, None, **sizes)
            times.append(time.perf_counter() - started)
        assert min(times) < 0.25, times


# ------------------------------------------------------------- the tile's depth


def as_sent(pattern: Pattern) -> dict[str, Any]:
    """A pattern as the page sends it with a wall."""

    import json

    from clayline.wave import pattern_to_json

    return json.loads(pattern_to_json(pattern))


def small_weaves() -> Pattern:
    """Two weaves turned opposite ways, as deep as a small wall's tiles take."""

    return weaves(
        {"amplitude": 4.0, "wavelength": 60.0, "rotate_deg": -61.9},
        wave="noise",
        amplitude=3.0,
        wavelength=30.0,
        rotate_deg=41.4,
    )


def planned(job: dict[str, Any], pattern: Pattern | None = None) -> dict[str, Any]:
    from clayline.webui.tessellations_work import Tessellations

    payload: dict[str, Any] = {"blank": {"height_mm": 160.0}, "job": job}
    if pattern is not None:
        payload["pattern"] = as_sent(pattern)
    return Tessellations().plan(payload)


WALL = {"wall_width_mm": 240.0, "columns": 2, "rows": 2, "joint_mm": 3.0}


@pytest.mark.parametrize(
    ("design", "stand_on"), [("flat", "left"), ("cleat", "left"), ("ledge", "right")]
)
@pytest.mark.parametrize("woven", [False, True], ids=["plain", "woven"])
def test_a_tile_left_to_follow_is_as_deep_as_the_least_that_prints(
    design: str, stand_on: str, woven: bool
) -> None:
    pattern = small_weaves() if woven else None
    job = {**WALL, "design": design, "stand_on": stand_on}
    answer = planned(job, pattern)
    assert answer["ok"] and answer["facts"]["design"] == design
    depth = answer["facts"]["tile_depth_fired"][0]
    # The least a typed depth may be, and no more.
    assert planned({**job, "body_depth_mm": depth}, pattern)["ok"]
    shallower = planned({**job, "body_depth_mm": depth - 0.01}, pattern)
    assert not shallower["ok"] or shallower["facts"]["design"] != design


def test_a_typed_depth_above_the_least_is_kept() -> None:
    job = {**WALL, "design": "cleat"}
    least = planned(job, small_weaves())["facts"]["tile_depth_fired"][0]
    answer = planned({**job, "body_depth_mm": least + 7.0}, small_weaves())
    assert answer["ok"]
    assert answer["facts"]["tile_depth_fired"][0] == pytest.approx(least + 7.0)


@pytest.mark.parametrize(
    "inside",
    [{"bottom_layers": 1}, {"interior": "infill"}, {"interior": "solid"}],
    ids=["edge closed", "ribs", "solid"],
)
@pytest.mark.parametrize("woven", [False, True], ids=["plain", "woven"])
def test_a_flat_tile_with_something_inside_is_a_coil_deeper(
    inside: dict[str, Any], woven: bool
) -> None:
    # Side by side, the face's coil and the back's leave no room inside a
    # flat tile to close its edge or lay Ribs or Solid, so the least that
    # prints is a coil deeper; a hanger's groove leaves that room beside it.
    from clayline.webui.tessellations_work import job_defaults

    pattern = small_weaves() if woven else None
    coil = job_defaults()["coil_mm"]
    flat = {**WALL, "design": "flat"}
    hollow = planned(flat, pattern)["facts"]["tile_depth_printed"][0]
    answer = planned({**flat, **inside}, pattern)
    assert answer["ok"]
    assert answer["facts"]["tile_depth_printed"][0] == pytest.approx(hollow + coil)
    # Typed at the hollow tile's least, the sheet says the clay's reason.
    typed = hollow / answer["facts"]["tile_depth_printed"][0]
    typed *= answer["facts"]["tile_depth_fired"][0]
    refused = planned({**flat, **inside, "body_depth_mm": typed}, pattern)
    assert not refused["ok"]
    assert any("a coil between its face and its back" in p for p in refused["problems"])
    # A cleat's groove leaves the room: no coil more.
    cleat = {**WALL, "design": "cleat"}
    plain = planned(cleat, pattern)["facts"]["tile_depth_printed"][0]
    filled = planned({**cleat, **inside}, pattern)
    assert filled["ok"] and filled["facts"]["design"] == "cleat"
    assert filled["facts"]["tile_depth_printed"][0] == pytest.approx(plain)


@pytest.mark.parametrize("filled", [False, True], ids=["hollow", "edge closed"])
def test_a_flat_wall_cut_to_an_outline_is_two_coils_deeper_and_says_why(filled: bool) -> None:
    # A cut tile narrows to a tip; too shallow, its last layers are too small
    # for a ring of clay, so a wall cut to an outline starts two coils deeper,
    # with or without something inside (each piece slicing one ring a layer
    # is checked with the outlines).
    from clayline.webui.tessellations_work import job_defaults

    coil = job_defaults()["coil_mm"]
    flat = {**WALL, "design": "flat", **({"bottom_layers": 1} if filled else {})}
    whole = planned({**WALL, "design": "flat"})["facts"]["tile_depth_printed"][0]
    answer = planned({**flat, "outline": "oval"})
    assert answer["ok"]
    assert answer["facts"]["tile_depth_printed"][0] == pytest.approx(whole + 2.0 * coil)
    refused = planned({**flat, "outline": "oval", "body_depth_mm": whole + coil})
    assert not refused["ok"]
    assert any("narrow tips of its cut tiles" in p for p in refused["problems"])


def test_a_one_line_tile_is_its_coil_and_the_measured_press() -> None:
    pattern = weaves({"amplitude": 2.0, "wavelength": 20.0}, amplitude=2.0, wavelength=40.0)
    job = {**WALL, "design": "line", "columns": 4}
    answer = planned(job, pattern)
    plain = planned(job)
    assert answer["ok"]
    plan = blank_wall(240.0, 160.0, 4, 2, design="line", joint_mm=3.0)
    inward, outward = swing(pattern, plan)
    # Two and two, at their deepest together about 3.5 mm, not 4.
    assert inward < pattern_swing(pattern)[0] - 0.4
    body, deepest = answer["facts"]["tile_depth_printed"]
    assert body == pytest.approx(plain["facts"]["tile_depth_printed"][0] + inward)
    assert deepest == pytest.approx(body + outward)


@pytest.mark.parametrize(
    "kept",
    [{}, {"bottom_layers": 1}, {"outline": "oval"}],
    ids=["hollow", "edge closed", "cut to an outline"],
)
def test_an_amplitudes_far_end_is_a_depth_the_plan_takes(kept: dict[str, Any]) -> None:
    # Amplitude's far end fills a typed tile (requested 2026-12-07), measured
    # where the weaves really fall: set there, the wall still plans, and a
    # tile kept a coil deeper keeps that coil out of the far end too.
    job = {**WALL, "design": "flat", **kept}
    least = planned(job, small_weaves())["facts"]["tile_depth_fired"][0]
    typed = {**job, "body_depth_mm": least + 6.0}
    answer = planned(typed, small_weaves())
    far = answer["most_amplitude"]["weaves"]
    assert far[0] is not None and far[1] is not None
    assert far[0] > 3.0 and far[1] > 4.0
    base = small_weaves()
    first = replace(base, settings=replace(base.settings, amplitude=far[0]))
    second = replace(base, extra_weaves=(replace(base.extra_weaves[0], amplitude=far[1]),))
    for pattern in (first, second):
        assert planned(typed, pattern)["ok"]
    # A tenth past the far end is too deep for the tile.
    past = replace(base, settings=replace(base.settings, amplitude=far[0] + 0.2))
    assert not planned(typed, past)["ok"]


def wall_plane(sliced: Any) -> float:
    """Where the wall is behind a sliced tile: half a coil behind its back's coil."""

    lowest = min(float(ring.points[:, 1].min()) for layer in sliced.layers for ring in layer.rings)
    return lowest - COIL / 2.0


@pytest.mark.parametrize("design", ["flat", "cleat"])
def test_no_face_goes_behind_its_floor_and_the_stand_off_is_the_furthest_point(
    design: str,
) -> None:
    # Every tile of a woven wall left to follow, sliced as Mesh Mode slices it
    # and laid as its print file lays it: the face's coil never comes nearer
    # the wall than the floor (beside the back's coil), and the stand-off the
    # page gives is the furthest the face reaches.
    pattern = small_weaves()
    probe = blank_wall(240.0, 160.0, 2, 2, design=design, joint_mm=3.0)
    inward, outward = swing(pattern, probe)
    plan = blank_wall(
        240.0, 160.0, 2, 2, design=design, joint_mm=3.0, swing_in_mm=inward, swing_out_mm=outward
    )
    facts = rt.wall_facts(plan)
    standing = facts["tile_depth_printed"][1]
    nearest, furthest = np.inf, 0.0
    for row in range(2):
        for column in range(2):
            sliced = sliced_tile(plan, row, column)
            wall = wall_plane(sliced)
            for layer in sliced.layers:
                for ring in layer.rings:
                    after = ring.points + moved(ring, pattern, layer_coordinate=float(layer.index))
                    out = after[:, 1] - wall
                    # The face, less the coil's turn down the tile's two edges,
                    # which runs back to the wall by its nature.
                    along = ring.points[:, 0]
                    turning = (along <= along.min() + 1e-6) | (along >= along.max() - 1e-6)
                    face = (ring.wall.weight >= 1.0) & ~turning
                    nearest = min(nearest, float(out[face].min()))
                    furthest = max(furthest, float(out.max()) + COIL / 2.0)
    assert nearest >= plan.floor - 1e-6
    assert furthest <= standing + 1e-6
    assert furthest > standing - 1.0


@pytest.mark.parametrize(("column", "kind"), [(1, "obj"), (4, "stl")])
def test_a_cut_cleat_side_does_not_use_up_the_faces_room(column: int, kind: str) -> None:
    from clayline.webui.app import UiRequestError, _modulate_weave_payload

    # These mirror pieces stand on opposite edges. Where the groove runs
    # out of the oval, the side joining the back to the face slopes slightly.
    plan = blank_wall(
        600,
        300,
        6,
        3,
        outline="oval",
        design="cleat",
        joint_mm=3,
        shrinkage_percent=0,
        swing_in_mm=1.0,
    )
    sliced = sliced_tile(plan, 0, column, kind)
    assert face_room(sliced) == pytest.approx(1.0, abs=1e-3)
    wall = wall_plane(sliced)
    for layer in sliced.layers:
        for ring in layer.rings:
            out = ring.points[:, 1] - wall
            # Only the face gets the full displacement. A turn at either
            # end must taper towards the groove, including across the seam.
            assert np.all(out[ring.wall.weight == 1] >= plan.floor - 1e-6)
            assert ring.wall.weight[0] == ring.wall.weight[-1]
            assert ring.wall.room_mm == pytest.approx(1.0, abs=1e-3)

    # The same piece can take a 1 mm weave, and must still refuse a deeper one.
    _modulate_weave_payload(sliced, {"pattern": as_sent(weaves(amplitude=1.0)), "quality": "drag"})
    with pytest.raises(UiRequestError, match=r"drawn with room for 1\.0 mm"):
        _modulate_weave_payload(
            sliced, {"pattern": as_sent(weaves(amplitude=1.5)), "quality": "drag"}
        )


@pytest.mark.parametrize(("design", "stand_on"), [("flat", "bottom"), ("cleat", "left")])
def test_every_tile_of_a_woven_wall_left_to_follow_gets_its_print_file(
    design: str, stand_on: str, tmp_path: Any
) -> None:
    # Saved as the page saves it: Mesh Mode's own check of each tile measures
    # the tile's own part of the wall and never finds less room than the
    # wall was planned with.
    import copy
    import threading

    from test_tessellations_api import MESH_MODE_ASKS

    from clayline.webui.app import wall_tile_print_file
    from clayline.webui.tessellations_work import Tessellations

    made: list[tuple[str, int]] = []

    def print_file(content: bytes, name: str, **kwargs: Any) -> tuple[bytes, int]:
        gcode, warnings = wall_tile_print_file(content, name, **kwargs)
        made.append((name, warnings))
        return gcode, warnings

    work = Tessellations(print_file=print_file)
    job = {**WALL, "rows": 1, "design": design, "stand_on": stand_on}
    started = work.start_export(
        {
            "blank": {"height_mm": 80.0},
            "job": job,
            "pattern": as_sent(small_weaves()),
            "folder": str(tmp_path),
            "file_type": "obj",
            "print_files": copy.deepcopy(MESH_MODE_ASKS),
        }
    )
    for thread in threading.enumerate():
        if thread.name == "clayline-tessellations-save":
            thread.join(300.0)
    status = work.export_status(started["export_id"])
    assert status["state"] == "finished", status
    assert len(made) == 2 and all(warnings == 0 for _name, warnings in made), made


# ------------------------------------------------- the stand-off (section 11)


@pytest.mark.parametrize("design", ["flat", "cleat", "line"])
@pytest.mark.parametrize("woven", [False, True], ids=["plain", "woven"])
def test_the_stand_off_is_the_back_the_faces_moves_and_the_relief(design: str, woven: bool) -> None:
    pattern = small_weaves() if woven else None
    answer = planned({**WALL, "design": design}, pattern)
    assert answer["ok"]
    facts, depth = answer["facts"], answer["depth"]
    # One figure for how far the wall stands out: the furthest point of the face.
    assert depth["stands_out"] == pytest.approx(facts["tile_depth_fired"][1])
    parts = depth["back"] + depth["trough"] + depth["crest"] + depth["relief"]
    assert parts == pytest.approx(depth["stands_out"])
    swing = answer["pattern"] or {"inward_fired": 0.0, "outward_fired": 0.0}
    assert depth["trough"] == pytest.approx(swing["inward_fired"])
    assert depth["crest"] == pytest.approx(swing["outward_fired"])
    # Left to follow, a tile is the least that prints: its back and the trough.
    assert depth["least"] == pytest.approx(facts["tile_depth_fired"][0])
    assert depth["least"] == pytest.approx(depth["least_back"] + depth["trough"])
    assert depth["back"] == pytest.approx(depth["least_back"])
    coil = facts["coil_mm"]
    assert depth["line_back"] == pytest.approx(coil)
    assert depth["flat_back"] == pytest.approx(2.0 * coil)
    if design == "cleat":
        assert depth["hanger"] > 0.0
        assert depth["least_back"] == pytest.approx(depth["hanger"] + 2.0 * coil)
        assert depth["least"] == pytest.approx(facts["hanger_needs"]["tile_depth_fired"])
    elif design == "flat":
        assert depth["hanger"] == 0.0 and depth["least_back"] == pytest.approx(2.0 * coil)
    else:
        assert depth["hanger"] == 0.0 and depth["least_back"] == pytest.approx(coil)


def test_a_tile_depth_typed_deeper_is_the_backs_share_and_moves_no_least() -> None:
    job = {**WALL, "design": "cleat"}
    least = planned(job, small_weaves())["depth"]
    deeper = planned({**job, "body_depth_mm": least["least"] + 7.0}, small_weaves())["depth"]
    assert deeper["least"] == pytest.approx(least["least"])
    assert deeper["back"] == pytest.approx(least["back"] + 7.0)
    assert deeper["stands_out"] == pytest.approx(least["stands_out"] + 7.0)


# ------------------------------------------------ Stands out at most (section 11)


def test_a_wall_with_no_cap_is_planned_as_before_and_says_nothing_of_a_press() -> None:
    job = {**WALL, "design": "cleat"}
    free = planned(job, small_weaves())
    assert free["pressed"] is None
    assert planned({**job, "stand_out_mm": None}, small_weaves()) == free
    # A cap the wall already fits presses nothing.
    roomy = planned({**job, "stand_out_mm": free["depth"]["stands_out"] + 1.0}, small_weaves())
    assert roomy["pressed"]["share"] == 1.0
    assert roomy["facts"] == free["facts"] and roomy["depth"] == free["depth"]


@pytest.mark.parametrize("typed", [False, True], ids=["left to follow", "depth typed"])
def test_a_cap_presses_the_weaves_and_images_in_proportion_so_the_furthest_point_fits(
    typed: bool,
) -> None:
    job: dict[str, Any] = {**WALL, "design": "cleat"}
    free = planned(job, small_weaves())
    if typed:
        job["body_depth_mm"] = free["depth"]["least"]
        free = planned(job, small_weaves())
    still = free["depth"]["stands_out"] - free["depth"]["crest"]
    if not typed:
        still -= free["depth"]["trough"]
    cap = still + 0.5 * (free["depth"]["stands_out"] - still)
    capped = planned({**job, "stand_out_mm": cap}, small_weaves())
    assert capped["ok"], capped["problems"]
    share = capped["pressed"]["share"]
    assert capped["pressed"]["stand_out_fired"] == cap
    assert 0.0 < share < 1.0
    assert capped["depth"]["stands_out"] <= cap + 1e-6
    # The cap is met, not undercut: within the measure's tolerance each way.
    assert capped["depth"]["stands_out"] >= cap - 4.0 * SWING_TOLERANCE_MM
    # Pressed in proportion: the face moves in and out by the same share.
    for key in ("inward_fired", "outward_fired"):
        assert capped["pattern"][key] == pytest.approx(
            share * free["pattern"][key], abs=2.0 * SWING_TOLERANCE_MM
        )
    # The Amplitude sliders keep their far ends: they hold the numbers as set.
    assert capped["most_amplitude"] == planned(job, small_weaves())["most_amplitude"]


def test_a_cap_the_back_alone_stands_past_presses_the_weaves_flat() -> None:
    job = {**WALL, "design": "cleat"}
    free = planned(job, small_weaves())
    back = free["depth"]["least_back"] + free["depth"]["relief"]
    capped = planned({**job, "stand_out_mm": back - 3.0}, small_weaves())
    assert capped["ok"], capped["problems"]
    assert capped["pressed"]["share"] == 0.0
    assert capped["pattern"] == {"inward_fired": 0.0, "outward_fired": 0.0}
    assert capped["depth"]["stands_out"] == pytest.approx(back)
    # Never refused: the page says what the back needs.
    assert capped["problems"] == []


def test_stands_out_at_most_is_a_number_more_than_0_or_blank() -> None:
    job = {**WALL, "design": "flat"}
    for value in (0, -2, "deep"):
        answer = planned({**job, "stand_out_mm": value}, small_weaves())
        assert not answer["ok"]
        assert any(problem.startswith("Stands out at most") for problem in answer["problems"])
    from clayline.webui.tessellations_work import job_defaults

    assert job_defaults()["stand_out_mm"] is None
    assert "pressed" not in job_defaults()


def test_a_capped_walls_print_files_carry_the_pressed_weaves_and_all_print(
    tmp_path: Any,
) -> None:
    import copy
    import threading

    from test_tessellations_api import MESH_MODE_ASKS

    from clayline.webui.app import wall_tile_print_file
    from clayline.webui.tessellations_work import Tessellations

    job = {**WALL, "rows": 1, "design": "cleat"}
    free = planned(job, small_weaves())
    cap = free["depth"]["stands_out"] - 0.5 * free["depth"]["crest"]
    capped = planned({**job, "stand_out_mm": cap}, small_weaves())
    share = capped["pressed"]["share"]
    assert 0.0 < share < 1.0
    made: list[tuple[str, int]] = []
    sent: list[dict[str, Any]] = []

    def print_file(content: bytes, name: str, **kwargs: Any) -> tuple[bytes, int]:
        sent.append(copy.deepcopy(kwargs["asked"]["path"]["pattern"]))
        gcode, warnings = wall_tile_print_file(content, name, **kwargs)
        made.append((name, warnings))
        return gcode, warnings

    work = Tessellations(print_file=print_file)
    started = work.start_export(
        {
            "blank": {"height_mm": 160.0},
            "job": {**job, "stand_out_mm": cap},
            "pattern": as_sent(small_weaves()),
            "folder": str(tmp_path),
            "file_type": "obj",
            "print_files": copy.deepcopy(MESH_MODE_ASKS),
        }
    )
    for thread in threading.enumerate():
        if thread.name == "clayline-tessellations-save":
            thread.join(300.0)
    status = work.export_status(started["export_id"])
    assert status["state"] == "finished", status
    assert len(made) == 2 and all(warnings == 0 for _name, warnings in made), made
    weave_one, weave_two = small_weaves().settings, small_weaves().extra_weaves[0]
    for pattern in sent:
        assert pattern["settings"]["amplitude"] == pytest.approx(share * weave_one.amplitude)
        extra = pattern["extra_weaves"][0]["settings"]["amplitude"]
        assert extra == pytest.approx(share * weave_two.amplitude)


# ------------------------------------------------------------- on the page


def _length(mm: float, places: int = 0) -> str:
    """A length in a line of words, as the panel writes it in millimetres."""

    words = f"{mm:,.{places}f}"
    return (words.rstrip("0").rstrip(".") if "." in words else words) + " mm"


def test_the_page_says_how_far_the_wall_stands_out_and_presses_to_a_cap() -> None:
    from test_tessellations_page import _WEAVE, _run

    out = _run(
        _WEAVE
        + r"""
  await smallWall(2, 1);
  const seen = () => ({
    label: $("#tessStatDepth").closest(".metric").querySelector("span").textContent,
    standing: words("#tessStatDepth"),
    back: words("#tessStatBack"),
    least: shown("#tessDepthLeast") ? words("#tessDepthLeast") : "",
    adds: shown("#tessDesignStandOff") ? words("#tessDesignStandOff") : "",
    depth: wall.state().plan.depth,
    swing: wall.state().plan.pattern,
    pressed: wall.state().plan.pressed,
    hint: words("#tessPatternHint"),
    both: $("#tessAmplitudeBoth")?.textContent ?? null,
    amplitude: $("#weaveAmplitude").value,
    sent: bodies(PLAN).at(-1).job.stand_out_mm,
  });
  out.plain = seen();
  await weave(2);
  toggle("#tessPattern", true);
  await settle(1000);
  out.woven = seen();
  // Stands out at most: the Weaves are pressed on this wall only.
  const depth = out.woven.depth;
  out.cap = Math.round((depth.stands_out - depth.crest / 2) * 10) / 10;
  type("#tessStandOut", out.cap);
  await settle(1000);
  out.capped = seen();
  // Less than the back and the relief alone.
  type("#tessStandOut", 5);
  await settle(1000);
  out.flat = seen();
  // Blank again: as the Weaves and Images ask.
  type("#tessStandOut", "");
  await settle(1000);
  out.cleared = seen();
  click("#weaveModeButton");
  await settle(500);
  out.meshMode = {
    both: $("#tessAmplitudeBoth")?.textContent ?? null, amplitude: $("#weaveAmplitude").value,
  };
"""
    )
    plain, woven = out["plain"], out["woven"]
    depth = plain["depth"]
    # One figure, the wall to the furthest point of the face, the back's share under it.
    assert plain["label"] == "Stands out from the wall, fired"
    assert plain["standing"] == _length(depth["stands_out"])
    assert plain["back"] == f"{_length(depth['back'])} of it is the back."
    # What holds it there, under Tile depth and beside the design.
    back = _length(depth["least_back"])[:-3]
    assert plain["least"] == f"Shallowest for this wall: {_length(depth['least'])} (back {back})."
    assert plain["adds"] == (
        f"Flat adds {_length(depth['least_back'])} to how far the wall stands out: the back's "
        f"coils. A one-line tile adds {_length(depth['line_back'])}."
    )
    assert plain["sent"] is None and plain["pressed"] is None
    # Woven: the trough is part of the least, and the line under the switch
    # gives the stand-off.
    deep = woven["depth"]
    assert woven["least"] == (
        f"Shallowest for this wall: {_length(deep['least'])} "
        f"(back {_length(deep['least_back'])[:-3]}, deepest trough {_length(deep['trough'])[:-3]})."
    )
    swing = woven["swing"]
    assert woven["hint"] == (
        f"On. The face moves up to {_length(swing['inward_fired'], 1)} in and "
        f"{_length(swing['outward_fired'], 1)} out. "
        f"The wall stands out up to {_length(deep['stands_out'], 1)}."
    )
    # Beside Amplitude, on the wall's rail only: a sine moves as far each way.
    assert woven["both"] == "2 mm each way, 4 mm from trough to crest"
    assert out["meshMode"] == {"both": None, "amplitude": "2"}

    capped = out["capped"]
    share = capped["pressed"]["share"]
    assert capped["sent"] == out["cap"] and capped["pressed"]["stand_out_fired"] == out["cap"]
    assert 0.0 < share < 1.0
    assert capped["depth"]["stands_out"] <= out["cap"] + 1e-6
    assert capped["hint"].startswith(
        f"On. Pressed to {round(share * 100)}% to stand out {_length(out['cap'], 1)}. "
    )
    # The Amplitude keeps its number: it is shared with Mesh Mode.
    assert capped["amplitude"] == "2"

    flat = out["flat"]
    still = flat["depth"]["stands_out"]
    assert flat["pressed"]["share"] == 0.0
    assert flat["hint"].startswith(
        f"On. The back and the relief alone stand out {_length(still, 1)}, more than the "
        "5 mm typed, so the Weaves and Images are pressed flat. Stands out at most "
    )
    assert flat["hint"].endswith(
        f" or more brings them back. The wall stands out up to {_length(still, 1)}."
    )

    cleared = out["cleared"]
    assert cleared["sent"] is None and cleared["pressed"] is None
    assert cleared["depth"] == woven["depth"]


def test_a_capped_walls_tile_opened_in_mesh_mode_is_pressed_as_the_wall_is() -> None:
    # Open in Mesh Mode hands the tile over with the share its wall was
    # pressed by; Mesh Mode presses its own Weaves and Images by it for that
    # tile alone, so the tile fits the room it was drawn with.
    from clayline.webui.app import UiRequestError, _modulate_weave_payload
    from clayline.webui.tessellations_work import Tessellations

    job = {**WALL, "rows": 1, "design": "cleat"}
    free = planned(job, small_weaves())
    cap = free["depth"]["stands_out"] - 0.5 * free["depth"]["crest"]
    payload = {
        "blank": {"height_mm": 160.0},
        "job": {**job, "stand_out_mm": cap},
        "pattern": as_sent(small_weaves()),
    }
    _relief, plan, problems, _pattern = Tessellations()._planned(payload)
    assert not problems and 0.0 < plan.job.pressed < 1.0
    sliced = sliced_tile(plan, 0, 0)
    asked = {"pattern": as_sent(small_weaves()), "quality": "drag"}
    with pytest.raises(UiRequestError, match="drawn with room for"):
        _modulate_weave_payload(sliced, asked)
    _modulate_weave_payload(sliced, {**asked, "wall_press": plan.job.pressed})
