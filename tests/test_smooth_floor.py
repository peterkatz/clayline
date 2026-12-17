"""A floor laid as one smooth spiral, so no line of steps runs across it.

Asked for 2026-12-03: a cup's floor laid as closed rings steps in from each
ring to the next at the same place on every ring, and on a finished cup those
steps show as one line from the middle to the rim.  A smooth floor turns inward
as it goes round, a spacing a lap, so no move ever steps across from one lap
to the next.

Measured on round floors, where how far in a point lies is plain to see: the
line never moves back out, and no move steps in by more than half a spacing
but the step off the outermost ring and the last into the middle (the closed
rings step in a whole spacing at every ring).  Nowhere does it lay clay on
clay: away from where it joins itself, no two stretches of it come nearer
than half a spacing.  Every floor here is
also one line that never crosses itself, stays on the floor, starts beside
the wall's seat and leaves no more floor bare than the rings it replaces.
"""

from __future__ import annotations

import math
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.ops import unary_union

import clayline as cl
import clayline.weave_fill as weave_fill
from clayline.models import MoveKind
from clayline.weave_fill import FillError, fill_region

MESH = Path(__file__).resolve().parent / "fixtures" / "mesh"
BEAD = 4.0


def _floor(region: Polygon, overlap: float, seat: tuple[float, float], **options: object):
    (points,) = fill_region(
        region,
        fill_kind="spiral",
        first_inset=BEAD / 2.0,
        spacing=BEAD * (1.0 - overlap),
        island_index=0,
        start_near=seat,
        **options,
    )
    return points


def _bare(region: Polygon, points: np.ndarray) -> float:
    """Floor left uncovered by the line and by a wall laid round the outline."""

    lines = [LineString(points), LineString(region.exterior.coords)]
    covered = unary_union([line.buffer(BEAD / 2.0, quad_segs=8) for line in lines])
    return float(region.difference(covered).area)


def _closest_approach(points: np.ndarray, spacing: float) -> float:
    """The nearest the line comes to itself between places far apart along it.

    "Far apart" is two beads and a spacing, which is more than any join of
    the line to itself spans.  The last move into the middle, which is
    shorter than a spacing, is left out.
    """

    along = np.concatenate(([0.0], np.cumsum(np.hypot(*np.diff(points, axis=0).T))))
    keep = along <= along[-1] - spacing
    points, along = points[keep], along[keep]
    # Measured every half millimetre, straight stretches included.
    fine = np.unique(np.concatenate((np.arange(0.0, along[-1], 0.5), along)))
    points = np.column_stack(
        (np.interp(fine, along, points[:, 0]), np.interp(fine, along, points[:, 1]))
    )
    along = fine
    apart = 2.0 * BEAD + spacing
    worst = math.inf
    for index in range(0, len(points), 2):
        for others in (points[along < along[index] - apart], points[along > along[index] + apart]):
            if len(others) >= 2:
                worst = min(worst, Point(points[index]).distance(LineString(others)))
    return worst


def _is_one_good_line(region: Polygon, points: np.ndarray, seat: tuple[float, float]) -> None:
    line = LineString(points)
    assert line.is_simple
    assert region.covers(line)
    # It starts on the outermost ring, at the place on it nearest the seat.
    assert Point(points[0]).distance(region.exterior) == pytest.approx(BEAD / 2.0, abs=1e-6)
    rim = region.buffer(-BEAD / 2.0, quad_segs=16).exterior
    assert math.dist(points[0], seat) <= Point(seat).distance(rim) + 0.05


@pytest.mark.parametrize("overlap", [0.2, 0.5])
def test_a_round_floor_turns_inward_and_never_steps_across(overlap: float) -> None:
    # Discs a millimetre and a half apart, from one barely two lines across to
    # sixty millimetres, so the middle lands at every place in a lap.
    spacing = BEAD * (1.0 - overlap)
    for radius in np.arange(3.0, 30.01, 1.5):
        region = Point(0.0, 0.0).buffer(float(radius), quad_segs=64)
        seat = (float(radius), 0.0)
        rings = _floor(region, overlap, seat)
        smooth = _floor(region, overlap, seat, smooth=True)

        _is_one_good_line(region, smooth, seat)
        inward = -np.diff(np.hypot(*smooth.T))
        # Back out by no more than a many-sided circle's own wobble.
        assert inward.min() >= -0.005, radius
        # Two moves step in farther than half a spacing, and neither by a
        # whole one: the step off the outermost ring into the spiral, which
        # begins at most three quarters of a spacing in, and, where the lap
        # outside already covers the middle, the last move into it.
        assert int((inward > spacing / 2.0 + 1e-6).sum()) <= 2, radius
        assert inward[:-1].max() <= 0.75 * spacing + 0.05, radius
        assert inward[-1] <= spacing, radius
        if radius in (12.0, 25.5):
            assert _closest_approach(smooth, spacing) >= 0.45 * spacing, radius
        # It leaves no more of the floor bare, but for half a square
        # millimetre where one more lap round the middle would lay clay on
        # clay to cover it.
        assert _bare(region, smooth) <= max(_bare(region, rings) + 0.01, 0.6), radius

        # The rings it replaces step in a whole spacing wherever a floor has
        # room for two of them; that is the line this does away with.
        if radius >= 3.0 * BEAD:
            assert (-np.diff(np.hypot(*rings.T))).max() >= 0.9 * spacing


@pytest.mark.parametrize("overlap", [0.2, 0.5])
@pytest.mark.parametrize(
    "region, seat",
    [
        (Polygon([(0.0, 0.0), (90.0, 0.0), (90.0, 50.0), (0.0, 50.0)]), (91.0, 20.0)),
        (Polygon([(0.0, 0.0), (80.0, 0.0), (80.0, 80.0), (0.0, 80.0)]), (80.0, 0.0)),
        (
            Polygon(
                np.column_stack(
                    (
                        30.0 * np.cos(np.linspace(0.0, 2.0 * math.pi, 240, endpoint=False)),
                        24.0 * np.sin(np.linspace(0.0, 2.0 * math.pi, 240, endpoint=False)),
                    )
                )
            ),
            (31.0, 3.0),
        ),
    ],
    ids=["box", "box-seated-on-a-corner", "oval"],
)
def test_a_box_and_an_oval_are_laid_smooth_too(
    overlap: float, region: Polygon, seat: tuple[float, float]
) -> None:
    rings = _floor(region, overlap, seat)
    smooth = _floor(region, overlap, seat, smooth=True)

    assert not np.array_equal(smooth, rings)
    _is_one_good_line(region, smooth, seat)
    assert _bare(region, smooth) <= _bare(region, rings) + 0.05
    assert _closest_approach(smooth, BEAD * (1.0 - overlap)) >= 0.45 * BEAD * (1.0 - overlap)
    # About the clay the rings take: a little more where a lap runs beside the
    # closed outermost ring, never a great deal either way.
    assert LineString(smooth).length == pytest.approx(LineString(rings).length, rel=0.1)


def test_a_polygon_can_finish_smoothly_when_the_first_entry_would_plow_the_middle() -> None:
    # At 5 mm bead and 20% overlap the last turn on this rounded polygon
    # used to be refused. Falling back to closed rings left a radial seam.
    angles = np.arange(8) * math.tau / 8 + math.pi / 6
    region = Polygon(np.column_stack((54 * 1.3 * np.cos(angles), 54 * np.sin(angles))))
    region = region.buffer(-4).buffer(4, quad_segs=4)
    seat = tuple(region.exterior.coords[2])
    options = dict(
        fill_kind="spiral", first_inset=2.5, spacing=4.0, island_index=0, start_near=seat
    )
    (rings,) = fill_region(region, **options)
    (smooth,) = fill_region(region, smooth=True, **options)
    # Check both the planned path and the coordinates the printer will read.
    for points in (smooth, np.round(smooth, 6)):
        assert LineString(points).is_simple
        assert region.covers(LineString(points))
        assert (
            math.dist(points[0], seat) <= Point(seat).distance(region.buffer(-2.5).exterior) + 1e-6
        )
    # The new entry still needs to fill the centre and keep the rim joined.
    inside = region.buffer(-2.5)
    assert inside.difference(LineString(smooth).buffer(2.5, quad_segs=8)).area <= 0.5
    assert LineString(smooth).length == pytest.approx(LineString(rings).length, rel=0.1)


def test_a_fragment_at_one_offset_does_not_force_a_seam(monkeypatch) -> None:
    # A rounded polygon at a 5 mm bead produced a separate ~1e-6 mm²
    # polygon at 67.75 and 67.625 mm. Reproduce this independently of the
    # local GEOS version. The alternative must not ignore any polygon.
    region = Point(0, 0).buffer(75, quad_segs=32)
    original = weave_fill._inset
    splits = []

    def fragmented(area, distance, *, rounded):
        inset = original(area, distance, rounded=rounded)
        if rounded and distance in (67.75, 67.625):
            splits.append(distance)
            return MultiPolygon([inset, Point(7.5, 0).buffer(0.0006)])
        return inset

    monkeypatch.setattr(weave_fill, "_inset", fragmented)
    (points,) = fill_region(
        region,
        fill_kind="spiral",
        first_inset=2.5,
        spacing=4.0,
        island_index=0,
        start_near=(75, 0),
        smooth=True,
    )
    assert 67.75 in splits
    line = LineString(points)
    assert line.is_simple and region.covers(line)
    assert region.buffer(-2.5).difference(line.buffer(2.5, quad_segs=8)).area <= 0.5
    assert np.max(-np.diff(np.hypot(*points.T))[1:-1]) < 3.0


def test_a_floor_with_a_hole_keeps_its_rings() -> None:
    # Insets round a hole do not close on a middle, so there is no spiral to
    # turn inward: the floor is laid as the closed rings it always was.
    donut = (
        Point(0.0, 0.0)
        .buffer(28.0, quad_segs=48)
        .difference(Point(0.0, 0.0).buffer(8.0, quad_segs=48))
    )
    for overlap in (0.2, 0.5):
        rings = _floor(donut, overlap, (28.0, 0.0))
        assert np.array_equal(_floor(donut, overlap, (28.0, 0.0), smooth=True), rings)


def test_lines_laid_edge_to_edge_keep_their_rings() -> None:
    # With no overlap a smooth spiral's widest gap would be a whole line's
    # width, right at the limit past which floor is left bare, so one layer of
    # a base could be laid smooth and the next not: the floor keeps its rings.
    # From the next setting up (Fill overlap 0.05) it is laid smooth.
    region = Point(0.0, 0.0).buffer(24.0, quad_segs=64)
    rings = _floor(region, 0.0, (24.0, 0.0))
    assert np.array_equal(_floor(region, 0.0, (24.0, 0.0), smooth=True), rings)
    for overlap in (0.05, 0.1, 0.15):
        rings = _floor(region, overlap, (24.0, 0.0))
        smooth = _floor(region, overlap, (24.0, 0.0), smooth=True)
        assert not np.array_equal(smooth, rings), overlap
        assert _bare(region, smooth) <= _bare(region, rings) + 0.01, overlap


def test_only_a_one_way_spiral_is_laid_smooth() -> None:
    region = Point(0.0, 0.0).buffer(24.0, quad_segs=64)
    common = {"first_inset": 2.0, "spacing": 3.2, "island_index": 0}
    with pytest.raises(FillError, match="only a one-way spiral can be laid smooth"):
        fill_region(region, fill_kind="raster", angle_degrees=45.0, smooth=True, **common)
    with pytest.raises(FillError, match="only a one-way spiral can be laid smooth"):
        fill_region(region, fill_kind="spiral", returning=True, smooth=True, **common)
    with pytest.raises(FillError, match="fill smooth must be a boolean"):
        fill_region(region, fill_kind="spiral", smooth=1, **common)


@pytest.mark.parametrize("overlap", [0.2, 0.5])
def test_a_cups_floor_has_no_line_of_steps_and_stays_one_line(overlap: float) -> None:
    base = cl.preset_pattern("sine")
    pattern = replace(
        base,
        settings=replace(
            base.settings,
            amplitude=2.0,
            wavelength=18.0,
            twist=0.25,
            z_blend=True,
            level_rim=False,
            bottom_layers=3,
            overlap_fraction=overlap,
        ),
    )
    sliced = cl.load_mesh(MESH / "cylinder.obj").slice(layer_height=2.0, sample_spacing=1.0)
    result = sliced.modulate(pattern, reproducible=True, prime_mm=0.0, end_early_mm=0.0)
    moves = result.emission.stream.moves
    spacing = sliced.bead_width * (1.0 - overlap)

    assert not [m for m in moves if m.kind is MoveKind.TRAVEL_LIFT and m.layer_index < 3]
    for layer in range(3):
        points = np.array(
            [
                (move.x, move.y)
                for move in moves
                if move.layer_index == layer
                and move.kind is MoveKind.PRINT
                and (move.comment or "").startswith("bottom ")
            ]
        )
        centre = np.array(Polygon(sliced.layers[layer].rings[0].points[:, :2]).centroid.coords[0])
        radius = np.hypot(*(points - centre).T)
        # Away from the join out to the wall, no move goes in or out by more
        # than half a spacing, but for one short move to or from the middle.
        inside = (radius[1:] < radius.max() - sliced.bead_width) & (
            radius[:-1] < radius.max() - sliced.bead_width
        )
        across = np.abs(np.diff(radius))[inside]
        assert int((across > spacing / 2.0 + 1e-6).sum()) <= 1, layer
        assert across.max() <= spacing, layer


def test_a_narrow_floor_its_outermost_ring_covers_gets_no_lap_on_top() -> None:
    # The floor of an upright torus: an oval only a little more than two lines
    # across.  The outermost ring alone covers it, so the spiral lays no lap
    # inside it, only the short move into the middle where a base's layers
    # meet; a lap there would be clay laid on clay.
    turns = np.linspace(0.0, 2.0 * math.pi, 120, endpoint=False)
    region = Polygon(np.column_stack((5.1 * np.cos(turns), 10.7 * np.sin(turns))))
    bead, spacing = 5.0, 4.0
    common = {"fill_kind": "spiral", "first_inset": bead / 2.0, "spacing": spacing}
    (rings,) = fill_region(region, island_index=0, **common)
    (smooth,) = fill_region(region, island_index=0, smooth=True, **common)
    assert LineString(smooth).length <= LineString(rings).length + spacing
    covered = LineString(smooth).buffer(bead / 2.0, quad_segs=8)
    assert region.difference(covered).area <= 0.5


def test_a_middle_it_cannot_finish_without_clay_on_clay_is_refused() -> None:
    # Where the run round the deepest inset would pass within half a spacing
    # of a line already laid before it covered the floor, it is not laid: the
    # floor is refused, to be laid as closed rings instead.
    region = Polygon([(0.0, 0.0), (60.0, 0.0), (60.0, 12.0), (0.0, 12.0)])
    deepest = np.array([(5.0, 5.0), (55.0, 5.0), (55.0, 7.0), (5.0, 7.0), (5.0, 5.0)])
    laid_before = np.array([(55.0, 4.6), (10.0, 4.6), (6.0, 4.6)])
    with pytest.raises(FillError, match="without laying clay on clay"):
        weave_fill._smooth_ending(
            region,
            np.array([(5.0, 5.0)]),
            deepest,
            [laid_before],
            before=2.0,
            first_inset=2.0,
            spacing=3.2,
            island_index=0,
            subject="bottom island",
        )
