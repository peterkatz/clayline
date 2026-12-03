"""Lines drawn on top of each other are planned as one line (Pete, 2026-12-03).

Every drawing here is a small synthetic SVG written to a temporary folder.
"""

from __future__ import annotations

import math
from itertools import pairwise
from pathlib import Path

import pytest
from shapely import LineString
from shapely import Point as ShapelyPoint

import clayline.plan as plan_module
from clayline.api import load_svg, plan_design
from clayline.models import Point, Provenance
from clayline.plan import _PlannedStroke, _reverse_stroke, _rotate_closed_vertex

BEAD = 5.0


def _svg(tmp_path: Path, body: str, name: str = "drawing.svg") -> Path:
    path = tmp_path / name
    path.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="400mm" height="400mm" '
        f'viewBox="0 0 400 400">{body}</svg>'
    )
    return path


def _path(points: list[tuple[float, float]], closed: bool) -> str:
    data = "M" + " L".join(f"{x:.4f},{y:.4f}" for x, y in points) + (" Z" if closed else "")
    return f'<path d="{data}" fill="none" stroke="black"/>'


def _rect(x: float, y: float, width: float, height: float) -> str:
    return _path([(x, y), (x + width, y), (x + width, y + height), (x, y + height)], True)


def _circle_points(
    cx: float, cy: float, radius: float, count: int = 120
) -> list[tuple[float, float]]:
    return [
        (
            cx + radius * math.cos(2 * math.pi * k / count),
            cy + radius * math.sin(2 * math.pi * k / count),
        )
        for k in range(count)
    ]


def _plan(tmp_path: Path, body: str, **kwargs):
    design = load_svg(_svg(tmp_path, body))
    return design, plan_design(design, nozzle_diameter=BEAD, bead_width=BEAD, kiss=True, **kwargs)


def _stroke_shape(plan) -> list[tuple[bool, float, int, tuple[int, ...]]]:
    return [
        (stroke.closed, round(stroke.length, 6), len(stroke.points), stroke.times_laid)
        for stroke in plan.strokes
    ]


def _without_merge(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        plan_module, "_merge_shared_lines", lambda polylines, bead: (polylines, frozenset())
    )


def test_two_squares_sharing_an_edge_become_one_open_line(tmp_path: Path) -> None:
    _, plan = _plan(tmp_path, _rect(10, 10, 80, 80) + _rect(90, 10, 80, 80))
    assert len(plan.strokes) == 1
    stroke = plan.strokes[0]
    assert not stroke.closed
    assert stroke.length == pytest.approx(560.0, abs=0.5)
    assert stroke.times_laid == ()
    assert plan.intersections == ()


def test_squares_a_millimetre_apart_share_one_piece_halfway(tmp_path: Path) -> None:
    _, plan = _plan(tmp_path, _rect(10, 10, 80, 80) + _rect(91, 10, 80, 80))
    assert len(plan.strokes) == 1
    shared = [
        (a, b)
        for a, b in pairwise(plan.strokes[0].points)
        if abs(a.x - b.x) < 0.01 and a.distance_to(b) > 70.0 and 89 < a.x < 92
    ]
    assert len(shared) == 1
    assert all(abs(p.x - 90.5) < 0.05 for p in shared[0])
    assert plan.intersections == ()


def _petal(angle: float, steps: int) -> list[tuple[float, float]]:
    cx = cy = 200.0
    hub_r, rim_r = 40.5, 149.5
    hub_half = 12.5 / hub_r
    rim_half = 12.5 / rim_r
    hub = [
        (
            cx + hub_r * math.cos(angle + hub_half * (2 * k / steps - 1)),
            cy + hub_r * math.sin(angle + hub_half * (2 * k / steps - 1)),
        )
        for k in range(steps + 1)
    ]
    rim = [
        (
            cx + rim_r * math.cos(angle + rim_half * (1 - 2 * k / steps)),
            cy + rim_r * math.sin(angle + rim_half * (1 - 2 * k / steps)),
        )
        for k in range(steps + 1)
    ]
    return hub + rim


def _wheel_body(fine: bool = False) -> str:
    """A hub, a rim and five petals whose ends run along both for about 25 mm."""

    hub_points, rim_points, steps = (360, 720, 50) if fine else (120, 180, 8)
    body = _path(_circle_points(200, 200, 40, hub_points), True)
    body += _path(_circle_points(200, 200, 150, rim_points), True)
    for index in range(5):
        body += _path(_petal(index * 2 * math.pi / 5, steps), True)
    return body


def _twice_laid_pairs_match(stroke) -> None:
    """Every segment laid twice has its twin elsewhere in the line, and no other does."""

    segments = list(pairwise(stroke.points))
    times = stroke.times_laid or (1,) * len(segments)

    def key(a: Point, b: Point) -> tuple[tuple[float, float], tuple[float, float]]:
        ends = sorted([(round(a.x, 4), round(a.y, 4)), (round(b.x, 4), round(b.y, 4))])
        return ends[0], ends[1]

    seen: dict[object, list[int]] = {}
    for index, (a, b) in enumerate(segments):
        seen.setdefault(key(a, b), []).append(times[index])
    for counts in seen.values():
        assert len(counts) == counts[0], (
            counts,
            "a stretch's count must match how often it is laid",
        )


@pytest.mark.parametrize(
    ("fine", "start"),
    [(False, None), (False, Point(200.0, 50.0)), (True, None)],
    ids=["plain", "from another start", "finely drawn"],
)
def test_wheel_is_one_line_with_the_way_back_laid_twice(tmp_path: Path, fine: bool, start) -> None:
    design = load_svg(_svg(tmp_path, _wheel_body(fine)))
    plan = plan_design(design, nozzle_diameter=BEAD, bead_width=BEAD, kiss=True, start_point=start)
    assert len(plan.strokes) == 1
    stroke = plan.strokes[0]
    assert not stroke.closed
    assert stroke.times_laid and set(stroke.times_laid) <= {1, 2}
    _twice_laid_pairs_match(stroke)

    merged, _shared = plan_module._merge_shared_lines(design.polylines, BEAD)
    drawn = sum(line.length for line in merged)
    twice = sum(
        a.distance_to(b)
        for (a, b), count in zip(pairwise(stroke.points), stroke.times_laid, strict=True)
        if count == 2
    )
    # Each stretch walked twice adds its length once to the drawn length.
    assert stroke.length == pytest.approx(drawn + twice / 2.0, abs=0.01)
    assert twice > 0
    # Each of the ten shared stretches has its two ends welded into a three-way
    # meeting, so twenty ends pair up and all but one pair's way back is laid
    # again, a stretch at a time.
    assert 6 <= round(twice / 2.0 / 25.0) <= 12
    # Nothing drawn is left out: every sample of every original line is on the line.
    laid = LineString([(p.x, p.y) for p in stroke.points])
    for line in design.polylines:
        ring = [*line.points, line.points[0]] if line.closed else list(line.points)
        for a, b in pairwise(ring):
            for t in (0.0, 0.25, 0.5, 0.75, 1.0):
                point = ShapelyPoint(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t)
                assert laid.distance(point) < 1.5
    assert plan.intersections == ()
    # Going back over a stretch is not crowding it or crossing it.
    assert [w for w in plan.warnings if w.code.value in ("under_spaced", "tight_radius")] == []


@pytest.mark.parametrize(
    "body",
    [
        _rect(10, 10, 50, 50) + _rect(200, 200, 50, 50),
        _path([(20, 100), (180, 100)], False) + _path([(100, 20), (100, 180)], False),
    ],
    ids=["separate rings", "lines crossing at 90 degrees"],
)
def test_drawings_without_a_shared_stretch_are_unchanged(
    tmp_path: Path, body: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    design, plan = _plan(tmp_path, body)
    assert plan_module._merge_shared_lines(design.polylines, BEAD) == (
        design.polylines,
        frozenset(),
    )
    assert plan_module._merge_shared_lines(design.polylines, BEAD)[0] is design.polylines
    _without_merge(monkeypatch)
    before = plan_design(design, nozzle_diameter=BEAD, bead_width=BEAD, kiss=True)
    assert plan.strokes == before.strokes
    assert plan.warnings == before.warnings
    assert plan.intersections == before.intersections
    assert all(stroke.times_laid == () for stroke in plan.strokes)


def test_two_touching_rings_still_join_by_the_touch_hop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = _path(_circle_points(100, 100, 20), True) + _path(_circle_points(140, 100, 20), True)
    design, plan = _plan(tmp_path, body)
    assert len(plan.strokes) == 1
    assert plan_module._merge_shared_lines(design.polylines, BEAD)[0] is design.polylines
    _without_merge(monkeypatch)
    before = plan_design(design, nozzle_diameter=BEAD, bead_width=BEAD, kiss=True)
    assert plan.strokes == before.strokes


def test_lines_crossing_at_thirty_degrees_do_not_merge(tmp_path: Path) -> None:
    angle = math.radians(30)
    body = _path([(20, 100), (180, 100)], False) + _path(
        [
            (100 - 80 * math.cos(angle), 100 - 80 * math.sin(angle)),
            (100 + 80 * math.cos(angle), 100 + 80 * math.sin(angle)),
        ],
        False,
    )
    design, _plan_result = _plan(tmp_path, body)
    assert plan_module._merge_shared_lines(design.polylines, BEAD)[0] is design.polylines


def test_a_line_doubling_back_on_itself_is_merged(tmp_path: Path) -> None:
    body = _path([(50, 50), (80, 50), (80, 51), (50, 51)], False)
    design, plan = _plan(tmp_path, body)
    merged, shared = plan_module._merge_shared_lines(design.polylines, BEAD)
    assert merged is not design.polylines and shared
    assert len(plan.strokes) == 1
    # 30 + 1 + 30 drawn; the doubled back stretch is one copy now.
    assert plan.strokes[0].length < 45.0


def test_a_ring_touching_a_shared_line_drawing_still_hops_onto_it(tmp_path: Path) -> None:
    body = _rect(10, 60, 80, 80) + _rect(90, 60, 80, 80) + _path(_circle_points(50, 40, 20), True)
    _design, plan = _plan(tmp_path, body)
    assert len(plan.strokes) == 1
    assert not plan.strokes[0].closed
    ring = 2 * math.pi * 20
    assert plan.strokes[0].length == pytest.approx(560.0 + ring, abs=2.0)


def test_planning_twice_gives_identical_strokes(tmp_path: Path) -> None:
    design = load_svg(_svg(tmp_path, _wheel_body()))
    first = plan_design(design, nozzle_diameter=BEAD, bead_width=BEAD, kiss=True)
    second = plan_design(design, nozzle_diameter=BEAD, bead_width=BEAD, kiss=True)
    assert first.strokes == second.strokes
    assert first.warnings == second.warnings


def _planned(
    points: list[tuple[float, float]], times: tuple[int, ...], closed: bool
) -> _PlannedStroke:
    provenance = Provenance("t.svg", "a", 0, 0)
    segments = len(points) - 1
    return _PlannedStroke(
        points=tuple(Point(x, y) for x, y in points),
        segment_provenance=(provenance,) * segments,
        provenance=(provenance,),
        source_edge_ids=("edge-0",),
        closed=closed,
        times_laid=times,
    )


def test_reversing_and_turning_a_stroke_keeps_times_laid_aligned() -> None:
    open_stroke = _planned([(0, 0), (1, 0), (2, 0), (3, 0)], (1, 2, 3), False)
    assert _reverse_stroke(open_stroke).times_laid == (3, 2, 1)
    ring = _planned([(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)], (1, 2, 1, 3), True)
    turned = _rotate_closed_vertex(ring, 1)
    assert turned.points[0] == Point(1, 0)
    assert turned.times_laid == (2, 1, 3, 1)
    plain = _planned([(0, 0), (1, 0), (2, 0)], (), False)
    assert _reverse_stroke(plain).times_laid == ()


def _covered_degrees(strokes, centre: tuple[float, float], low: float, high: float) -> set[int]:
    """Whole degrees round ``centre`` that some stroke passes through between two radii."""

    seen: set[int] = set()
    for stroke in strokes:
        for a, b in pairwise(stroke.points):
            for step in range(21):
                t = step / 20
                x = a.x + (b.x - a.x) * t - centre[0]
                y = a.y + (b.y - a.y) * t - centre[1]
                if low <= math.hypot(x, y) <= high:
                    seen.add(int(math.degrees(math.atan2(y, x)) % 360))
    return seen


def _arc_points(
    cx: float, cy: float, radius: float, degrees: float, count: int = 120
) -> list[tuple[float, float]]:
    steps = max(2, round(count * degrees / 360))
    return [
        (
            cx + radius * math.cos(math.radians(degrees * k / steps)),
            cy + radius * math.sin(math.radians(degrees * k / steps)),
        )
        for k in range(steps + 1)
    ]


@pytest.mark.parametrize("degrees", [90, 180, 200, 270, 340])
def test_a_line_along_most_of_a_ring_joins_it_without_losing_any_of_the_ring(
    tmp_path: Path, degrees: float
) -> None:
    # A match longer than half the ring once cut the ring the short way round
    # and left most of it out (found in review, 2026-12-03).
    body = _path(_circle_points(200, 200, 30), True) + _path(
        _arc_points(200, 200, 31, degrees), False
    )
    _design, plan = _plan(tmp_path, body)
    assert len(plan.strokes) == 1
    assert len(_covered_degrees(plan.strokes, (200, 200), 27, 34)) == 360
    # One ring's worth of line, give or take the half a millimetre the shared
    # part moves outward: the arc is laid on the ring, not beside it.
    assert sum(stroke.length for stroke in plan.strokes) == pytest.approx(2 * math.pi * 30, abs=4.0)


def test_a_ring_drawn_twice_with_a_spike_on_one_copy_lays_its_outline_once(
    tmp_path: Path,
) -> None:
    ring = _circle_points(200, 200, 30)
    spiked = [ring[0], (250.0, 200.0), *ring[1:]]
    _design, plan = _plan(tmp_path, _path(ring, True) + _path(spiked, True))
    assert len(plan.strokes) == 1
    # The outline once plus the spike out and back, not two outlines.
    assert plan.strokes[0].length == pytest.approx(2 * math.pi * 30 + 40.0, abs=3.0)
    assert len(_covered_degrees(plan.strokes, (200, 200), 27, 34)) == 360


@pytest.mark.parametrize(
    "copy",
    [
        [(50.0, 300.4), (99.0, 300.4), (99.0, 250.0)],
        [(50.0, 300.8), (100.8, 300.8), (100.8, 250.0)],
    ],
)
def test_a_corner_redrawn_a_little_off_is_one_line_with_nothing_laid_twice(
    tmp_path: Path, copy: list[tuple[float, float]]
) -> None:
    # Each copy's corner once left its own sliver joining the same two points,
    # and the line went out, back and out again over them (review, 2026-12-03).
    body = _path([(50.0, 300.0), (100.0, 300.0), (100.0, 250.0)], False) + _path(copy, False)
    _design, plan = _plan(tmp_path, body)
    assert len(plan.strokes) == 1
    assert plan.strokes[0].times_laid == ()
    assert plan.strokes[0].length == pytest.approx(100.0, abs=1.5)


def test_a_zigzag_redrawn_half_a_millimetre_off_is_one_line_with_nothing_laid_twice(
    tmp_path: Path,
) -> None:
    zig = [(20.0, 100.0), (60.0, 140.0), (100.0, 100.0), (140.0, 140.0), (180.0, 100.0)]
    body = _path(zig, False) + _path([(x, y + 0.5) for x, y in zig], False)
    _design, plan = _plan(tmp_path, body)
    assert len(plan.strokes) == 1
    assert plan.strokes[0].times_laid == ()
