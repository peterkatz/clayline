"""Lead-in ring: clay laid round the piece before its first line (Pete, 2026-11-29).

Pete asked for it because the ram takes a while to bring the tube up to
working pressure and the first lines of a piece come out thin or broken: a
ring laid on the bed around the piece, outside it, in place of the start
charge piled over the bed centre.  It is a choice; the pile is still there.

The rule these tests hold is Pete's, given the same day: **the ring is laid
only where it runs straight into the piece as one unbroken line.**  A piece
that does not start on its outside edge would need the nozzle to cross to it,
with the ram stopped (the pressure sags into the piece's first line) or
pushing (a line of clay under the first layer); it gets no ring at all and
starts from the pile exactly as it did before, and the job says so.  With the
choice off, every byte is what it was.
"""

from __future__ import annotations

import math
import re
from dataclasses import replace
from functools import cache
from itertools import pairwise
from pathlib import Path

import pytest
from shapely.geometry import LineString, MultiPoint, Point
from shapely.ops import unary_union

import clayline as cl
from clayline.api import load_svg
from clayline.emit import (
    EmissionSettings,
    charge_position_line_index,
    render_start_block,
)
from clayline.lead_in import (
    DEFAULT_CLEARANCE_MM,
    DEFAULT_LAPS,
    LEAD_IN_ROLE,
    LeadInError,
    LeadInRing,
    lay_lead_in,
    lead_in_start,
    parse_lead_in,
)
from clayline.lint import lint_gcode
from clayline.models import Move, MoveKind, MoveStream, PageMode, ZMode, deposition_run_key
from clayline.profiles import load_profile
from clayline.support_models import FootSettings, SupportSettings
from clayline.weave_restore import parse_weave_gcode, restore_weave_result
from clayline.workflow import PipelineRequest, build_pipeline, build_plan_pipeline

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "clayline" / "webui" / "static"
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
WEAVE = (STATIC / "weave.js").read_text(encoding="utf-8")
APP = (STATIC / "app.js").read_text(encoding="utf-8")
SVG = ROOT / "tests" / "fixtures" / "svg" / "rings-grid.svg"
CYLINDER = ROOT / "tests" / "fixtures" / "mesh" / "cylinder.obj"
PROFILE = load_profile("potterbot-xl")
BEAD = 4.0
LAYER = 1.5
CENTRE = (PROFILE.center.x, PROFILE.center.y)


# ------------------------------------------------------------------ helpers


def _line(points: list[tuple[float, float]], stroke: str, *, z: float = 1.0) -> list[Move]:
    return [Move(MoveKind.PRINT, 0, 0, stroke, x=x, y=y, z=z, comment="wall") for x, y in points]


def _square(half: float, centre: tuple[float, float] = CENTRE) -> list[tuple[float, float]]:
    cx, cy = centre
    corners = [(-half, -half), (half, -half), (half, half), (-half, half), (-half, -half)]
    return [(cx + x, cy + y) for x, y in corners]


def _stream(*lines: list[Move]) -> MoveStream:
    return MoveStream(
        job_id="lead-in-test",
        profile_name=PROFILE.name,
        moves=tuple(move for line in lines for move in line),
    )


def _lay(stream: MoveStream, ring: LeadInRing | None = None, **overrides: float):
    return lay_lead_in(
        stream,
        PROFILE,
        LeadInRing() if ring is None else ring,
        bead_width=overrides.get("bead_width", BEAD),
        layer_height=overrides.get("layer_height", LAYER),
        coast_mm=overrides.get("coast_mm", 0.0),
    )


def _lead(stream: MoveStream) -> list[Move]:
    return [move for move in stream.moves if move.role == LEAD_IN_ROLE]


def _ring_clay(stream: MoveStream) -> LineString:
    """The centreline of every stretch of lead-in clay."""

    return LineString([(move.x, move.y) for move in _lead(stream) if move.kind is MoveKind.PRINT])


def _footprint(stream: MoveStream, bead: float = BEAD):
    runs: dict[tuple, list[tuple[float, float]]] = {}
    for move in stream.moves:
        if move.kind is MoveKind.PRINT and move.role != LEAD_IN_ROLE:
            runs.setdefault(deposition_run_key(move), []).append((move.x, move.y))
    return unary_union(
        [LineString(points).buffer(bead / 2.0) for points in runs.values() if len(points) > 1]
    )


def _leads_in(line: str) -> bool:
    """Whether a print-file line is a lead-in motion (the mark may end the line)."""

    return re.search(r" role=lead_in(?= |$)", line) is not None


def _start_block(gcode: str) -> list[str]:
    lines = gcode.splitlines()
    begin = lines.index("; CLAYLINE_PROFILE_START_BEGIN")
    return lines[begin + 1 : lines.index("; CLAYLINE_PROFILE_START_END")]


def _body(gcode: str) -> list[str]:
    lines = gcode.splitlines()
    return lines[lines.index("; CLAYLINE_BODY_BEGIN") + 1 : lines.index("; CLAYLINE_BODY_END")]


def _draw(**overrides: object) -> str:
    result = build_plan_pipeline(
        load_svg(SVG).plan(), profile="potterbot-xl", reproducible=True, **overrides
    )
    return result.emission.gcode


@cache
def _sliced() -> cl.SlicedFormFacade:
    return cl.load_mesh(CYLINDER).slice(layer_height=5.0)


@cache
def _weave(bottom: int, flowing: bool, ring: bool) -> cl.WeaveResult:
    pattern = cl.preset_pattern("flat")
    pattern = replace(pattern, settings=replace(pattern.settings, bottom_layers=bottom))
    return _sliced().modulate(
        pattern,
        reproducible=True,
        keep_clay_flowing=flowing,
        lead_in=LeadInRing() if ring else None,
    )


# ------------------------------------------------------- the ring by itself


def test_the_ring_stands_clear_of_the_piece_all_the_way_round() -> None:
    wall = _stream(_line(_square(20.0), "wall"))
    laid = _lay(wall, LeadInRing(laps=2, clearance_mm=15.0))
    assert laid.laid and laid.note is None and (laid.laps, laid.clearance_mm) == (2, 15.0)
    ring = [move for move in _lead(laid.stream) if move.comment == "lead-in ring"]
    clay = _footprint(wall)
    # Clay to clay: from the edge of the piece to the near edge of each lap.
    gaps = [clay.distance(Point(move.x, move.y)) - BEAD / 2.0 for move in ring]
    # The inner lap sits the asked distance out; the outer one a coil further.
    assert min(gaps) == pytest.approx(15.0, abs=0.05)
    assert max(gaps) == pytest.approx(15.0 + BEAD, abs=0.05)
    bounds = PROFILE.work_bounds
    assert all(bounds.min_x <= m.x <= bounds.max_x for m in ring)
    assert all(bounds.min_y <= m.y <= bounds.max_y for m in ring)
    assert {move.z for move in ring} == {1.0}
    # Two laps of a rounded square: straight sides of 40, corners of radius
    # (half a coil of piece + the distance + half a coil of ring), a coil apart.
    inner = BEAD / 2.0 + 15.0 + BEAD / 2.0
    assert LineString([(m.x, m.y) for m in ring]).length == pytest.approx(
        2 * 4 * 40.0 + 2 * math.pi * (inner + inner + BEAD) + BEAD, rel=0.02
    )


def test_the_ring_ends_nearest_the_start_and_runs_into_an_outside_start_unbroken() -> None:
    wall = _stream(_line(_square(20.0), "wall"))
    laid = _lay(wall)
    assert laid.laid
    lead = _lead(laid.stream)
    assert all(move.kind is MoveKind.PRINT for move in lead)
    start = wall.moves[0]
    assert (lead[-1].x, lead[-1].y) == (start.x, start.y) and lead[-1].comment == "lead-in run-in"
    # One line with the piece: nothing stops where the ring hands over.
    assert {deposition_run_key(move) for move in laid.stream.moves} == {deposition_run_key(start)}
    # The ring's last point is the innermost lap's nearest point to the start.
    end = lead[-2]
    assert math.dist((end.x, end.y), (start.x, start.y)) == pytest.approx(15.0 + BEAD, abs=0.1)
    # The piece's own moves are untouched and in order behind the ring.
    assert laid.stream.moves[len(lead) :] == wall.moves


NOT_AT_THE_EDGE = (
    "The lead-in ring is left out: this piece does not start on its outside edge, so the ring "
    "cannot run straight into it. This job starts as it would with Pile at centre."
)
NOT_A_LINE_ON_THE_BED = (
    "The lead-in ring is left out: this job does not start as a line laid on the bed, so the "
    "ring cannot run straight into it. This job starts as it would with Pile at centre."
)


def test_a_piece_that_starts_inside_gets_no_ring_at_all() -> None:
    cx, cy = CENTRE
    floor = _line([(cx, cy), (cx + 6, cy), (cx + 6, cy + 6), (cx - 6, cy + 6)], "floor")
    wall = _line(_square(20.0), "wall")
    piece = _stream(floor, wall)
    laid = _lay(piece)
    # Not a ring with a crossing, dry or flowing: no ring.  The stream is the
    # very one handed in, so the job is the pile job to the last move.
    assert not laid.laid and laid.stream is piece
    assert _lead(laid.stream) == [] and lead_in_start(laid.stream) is None
    assert laid.note == NOT_AT_THE_EDGE


@pytest.mark.parametrize("bead", (3.5, 4.13, 10.0))
def test_the_smallest_distance_still_leaves_the_ring_off_the_piece(bead: float) -> None:
    piece = _stream(_line(_square(20.0), "wall"))
    for distance in (1.0, bead / 2.0):
        laid = _lay(piece, LeadInRing(laps=1, clearance_mm=distance), bead_width=bead)
        assert laid.laid and laid.clearance_mm == distance
        ring = [m for m in _lead(laid.stream) if m.comment == "lead-in ring"]
        clay = LineString([(m.x, m.y) for m in ring]).buffer(bead / 2.0)
        own = _footprint(piece, bead)
        assert clay.intersection(own).area == 0.0
        # 0.05: the laps are many-sided, not true arcs, at the corners.
        assert clay.distance(own) == pytest.approx(distance, abs=0.05)


def test_a_start_behind_another_coil_gets_no_ring() -> None:
    # A floor ring that starts half a coil inside the wall it is laid before.
    piece = _stream(_line(_square(18.0), "floor"), _line(_square(20.0), "wall"))
    laid = _lay(piece)
    assert not laid.laid and laid.stream is piece and laid.note == NOT_AT_THE_EDGE


def test_a_start_with_clay_square_in_front_of_it_is_reached_at_a_slant() -> None:
    cx, cy = CENTRE
    # The wall starts at the middle of its bottom side; a tooth of low clay
    # stands 10 mm straight out from it, so the square-on run is blocked.
    wall = _line(
        [(cx, cy - 20), (cx + 20, cy - 20), (cx + 20, cy + 20), (cx - 20, cy + 20),
         (cx - 20, cy - 20), (cx, cy - 20)],
        "wall",
    )  # fmt: skip
    tooth = _line([(cx - 3, cy - 30), (cx + 3, cy - 30)], "tooth")
    piece = _stream(wall, tooth)
    laid = _lay(piece)
    assert laid.laid
    lead = _lead(laid.stream)
    leaves_at, joins_at = lead[-2], lead[-1]
    assert (joins_at.x, joins_at.y) == (cx, cy - 20)
    # It leaves well to one side of the tooth, and its whole coil clears it.
    assert abs(leaves_at.x - cx) > BEAD
    run_in = LineString([(leaves_at.x, leaves_at.y), (joins_at.x, joins_at.y)]).buffer(BEAD / 2.0)
    tooth_clay = LineString([(m.x, m.y) for m in tooth]).buffer(BEAD / 2.0)
    assert run_in.intersection(tooth_clay).area < 1e-6
    # Still one line with the piece.
    assert all(move.kind is MoveKind.PRINT for move in lead)
    assert {deposition_run_key(move) for move in lead} == {deposition_run_key(wall[0])}
    # Walled in on every side, the same start has no clear run and no ring.
    fence = _line(_square(34.0), "fence")
    shut = _stream(wall, fence)
    assert not _lay(shut).laid and _lay(shut).note == NOT_AT_THE_EDGE


def test_clay_low_enough_to_touch_the_ring_counts_and_clay_above_it_does_not() -> None:
    cx, cy = CENTRE
    low = _line(_square(20.0), "wall")
    # Clay off to one side, away from the start: less than a layer up it
    # reaches down to the ring's height, so the ring goes round it too.
    beside = [(cx + 60, cy + 10), (cx + 60, cy + 30)]
    climbing = _line(beside, "next", z=1.0 + LAYER - 0.1)
    above = _line(beside, "next", z=1.0 + LAYER)
    near = _lay(_stream(low, climbing))
    clear = _lay(_stream(low, above))
    assert near.laid and clear.laid
    reach = lambda laid: max(move.x for move in _lead(laid.stream))  # noqa: E731
    assert reach(near) > reach(clear) + 35.0


def _run_in_on(laid, other: list[tuple[float, float]]) -> float:
    """How much of ``other``'s clay the ring's run-in lies on, in mm2."""

    lead = _lead(laid.stream)
    run_in = LineString([(lead[-2].x, lead[-2].y), (lead[-1].x, lead[-1].y)])
    return run_in.buffer(BEAD / 2.0).intersection(LineString(other).buffer(BEAD / 2.0)).area


def _arc(radius: float) -> list[tuple[float, float]]:
    cx, cy = CENTRE
    return [
        (cx + radius * math.cos(math.radians(a)), cy + radius * math.sin(math.radians(a)))
        for a in range(0, 331, 5)
    ]


def test_a_second_line_that_begins_beside_the_start_is_not_run_over() -> None:
    # Two open arcs about one centre, both beginning at the same angle, the
    # first line the inner one.  A run-in slanted through the opening used to
    # miss the outer arc's end with its centre and lie on it with its side:
    # 5.7 mm2 of lead-in clay where the second line then starts.  Only the
    # join itself, the run-in's last half coil, may touch other clay.
    laid = _lay(_stream(_line(_arc(46.0), "inner"), _line(_arc(50.0), "outer")))
    if laid.laid:
        assert _run_in_on(laid, _arc(50.0)) < 1.0
    else:
        assert laid.note == NOT_AT_THE_EDGE
    # The outer arc alone starts on the outside edge and takes a ring.
    assert _lay(_stream(_line(_arc(50.0), "outer"))).laid


def test_a_neighbour_just_inside_the_first_line_does_not_cost_the_ring() -> None:
    # The first line is the outer one and a second line begins a fraction of a
    # coil inside it.  The run-in comes from outside and touches nothing new:
    # all of the inner line under it is under the outer line's own start.  The
    # ring must not turn on how two round ends about one point are drawn.
    for inside in (46.0, 46.8, 48.0, 49.0):
        laid = _lay(_stream(_line(_arc(50.0), "outer"), _line(_arc(inside), "inner")))
        assert laid.laid, inside


def test_a_first_line_that_starts_on_another_line_takes_the_ring_at_the_join() -> None:
    # A bar that begins on a side line, on the outside of the piece.  The
    # run-in's last half coil lies where the bar's own start lies; the side
    # line is laid over that later, as the far end of a closed wall is laid
    # over its own start.  That is the join, and no more of it than that.
    cx, cy = CENTRE
    side = [(cx - 20.0, cy + 20.0), (cx - 20.0, cy - 20.0)]
    laid = _lay(_stream(_line([(cx - 20.0, cy), (cx + 20.0, cy)], "bar"), _line(side, "side")))
    assert laid.laid
    # No more than the join's own half coil and round end.
    assert _run_in_on(laid, side) < 0.5 * BEAD * BEAD + math.pi * BEAD * BEAD / 8.0 + 0.1


def test_the_join_is_the_last_half_coil_and_no_more() -> None:
    # A stub that ends on the wall's start from just outside lies along the
    # run-in's own path.  The join is the run-in's last half coil, square
    # across at its back: clay further out than that is not hidden in it.
    cx, cy = CENTRE
    wall = _line(
        [(cx, cy - 20), (cx + 20, cy - 20), (cx + 20, cy + 20), (cx - 20, cy + 20),
         (cx - 20, cy - 20), (cx, cy - 20)],
        "wall",
    )  # fmt: skip
    feet = [
        _line([(cx + s * 40, cy - 24.0), (cx + s * 38, cy - 24.0)], f"foot{s}") for s in (-1, 1)
    ]
    assert _lay(_stream(wall, *feet)).laid
    for out in (1.0, 1.5, 3.0):
        stub = [(cx, cy - 20.0 - out), (cx, cy - 20.0)]
        laid = _lay(_stream(wall, _line(stub, "stub"), *feet))
        if laid.laid:
            assert _run_in_on(laid, stub) < 0.5 * BEAD * BEAD + math.pi * BEAD * BEAD / 8.0 + 0.1


def test_other_supports_are_not_the_starts_own_when_the_first_clay_is_a_support() -> None:
    # A wall with a curtain at its own start begins with a support's stretch.
    # That stretch is what the ring joins; another support beside the start,
    # on the same line, is still other clay.  How the first stretch is marked
    # must not change where the ring leaves from.
    cx, cy = CENTRE

    def point(x: float, y: float, role: str | None = None) -> Move:
        return Move(
            MoveKind.PRINT, 0, 0, "piece", x=cx + x, y=cy + y, z=1.0, comment="wall", role=role
        )

    def piece(first_clay: str | None) -> list[Move]:
        return [
            point(0, -20), point(1, -20, first_clay), point(20, -20), point(20, 20),
            point(-20, 20), point(-20, -20), point(-3.5, -20),
            point(-3.0, -23.5, "support_root"), point(-3.5, -20, "support_root"), point(0, -20),
        ]  # fmt: skip

    feet = [
        _line([(cx + s * 40, cy - 27.0), (cx + s * 38, cy - 27.0)], f"foot{s}") for s in (-1, 1)
    ]
    root = [(cx - 3.5, cy - 20.0), (cx - 3.0, cy - 23.5)]
    exits = []
    for first_clay in (None, "support_root"):
        laid = _lay(_stream(piece(first_clay), *feet))
        assert laid.laid
        assert _run_in_on(laid, root) < 2.0
        exits.append((_lead(laid.stream)[-2].x, _lead(laid.stream)[-2].y))
    assert exits[0] == exits[1]


def test_support_clay_beside_the_start_is_not_the_walls_own_even_on_one_line() -> None:
    # In Mesh Mode the wall and its supports are one line.  Support clay that
    # ends a coil outside the wall's start is still not the wall: the run-in
    # may not lie on it beyond the join.
    wall = _line(_arc(46.0), "piece")
    support = [replace(move, role="support_root") for move in _line(_arc(50.0)[::-1], "piece")]
    laid = _lay(_stream(wall + support))
    if laid.laid:
        assert _run_in_on(laid, _arc(50.0)) < 1.0
    else:
        assert laid.note == NOT_AT_THE_EDGE


def test_a_first_line_shorter_than_the_end_early_length_gets_no_ring() -> None:
    # The ring and the piece's first line are one line, and the last stretch
    # of every line is laid with the push already stopped.  On a first line
    # shorter than that stretch the push would stop inside the run-in.
    cx, cy = CENTRE
    wall = _line(_square(20.0), "wall")
    for length, takes_it in ((3.0, False), (8.0, True)):
        dash = _line([(cx - 30.0, cy - 30.0), (cx - 30.0 + length, cy - 30.0)], "dash")
        piece = _stream(dash, wall)
        laid = _lay(piece, coast_mm=5.0)
        assert laid.laid is takes_it, length
        if not takes_it:
            assert laid.stream is piece
            assert laid.note == (
                "The lead-in ring is left out: the first line of this job is too short to take "
                "it: the clay would stop before the ring reached the piece. This job starts as "
                "it would with Pile at centre."
            )
    # Where the clay is kept flowing no line ends early, and the short line takes it.
    assert _lay(_stream(_line([(cx - 30.0, cy - 30.0), (cx - 27.0, cy - 30.0)], "dash"), wall)).laid


def test_the_ring_carries_the_first_lines_identity_and_not_its_place_on_the_wall() -> None:
    # A Vase-mode wall that follows its top marks every point with its turn
    # and sample.  The ring is laid on that wall's line and is no turn of it.
    marks = (("deposition_run_id", "wall-run"), ("zblend_revolution", 0), ("zblend_sample", 0))
    wall = [replace(move, metadata=marks) for move in _line(_square(20.0), "wall")]
    laid = _lay(_stream(wall))
    assert laid.laid
    for move in _lead(laid.stream):
        assert dict(move.metadata) == {"deposition_run_id": "wall-run"}
        assert deposition_run_key(move) == deposition_run_key(wall[0])


def test_the_early_answer_for_a_buried_start_agrees_with_the_full_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A start buried deeper than a run-in may reach through clay is answered
    # without trying the lap.  It must be the answer the lap would have given.
    import clayline.lead_in as planner

    cx, cy = CENTRE
    spiral = [
        (cx + r * math.cos(t), cy + r * math.sin(t))
        for r, t in ((0.6 * i, 0.7 * i) for i in range(1, 60))
    ]
    toothed = [
        (
            cx + (30.0 + (6.0 if i % 2 else 0.0)) * math.cos(a),
            cy + (30.0 + (6.0 if i % 2 else 0.0)) * math.sin(a),
        )
        for i, a in enumerate(math.radians(10.0 * k) for k in range(37))
    ]
    pieces = [
        _stream(_line(_square(20.0), "wall")),
        _stream(_line(spiral, "floor")),
        _stream(_line(spiral, "floor"), _line(_square(40.0), "wall")),
        _stream(_line(list(reversed(spiral)), "floor")),
        _stream(
            _line([(cx, cy), (cx + 6, cy), (cx + 6, cy + 6)], "floor"), _line(_square(20.0), "wall")
        ),
        _stream(_line(toothed, "wall")),
        _stream(_line(toothed[1:] + toothed[1:2], "wall")),
        _stream(_line(_square(6.0), "inner"), _line(_square(20.0), "outer")),
    ]
    quick = [_lay(piece) for piece in pieces]
    assert {laid.laid for laid in quick} == {True, False}
    monkeypatch.setattr(planner, "_depth", lambda start, footprint: 0.0)
    for early, searched in zip(quick, (_lay(piece) for piece in pieces), strict=True):
        assert early.laid is searched.laid and early.note == searched.note
        assert _lead(early.stream) == _lead(searched.stream)


def test_a_run_in_that_only_touches_a_coils_edge_is_judged_without_error() -> None:
    # The run-in's centre line grazing another coil at one spot is a touch,
    # not a crossing; the test must answer, whatever shape the touch comes as.
    cx, cy = CENTRE
    wall = _line(_square(20.0), "wall")
    beside = _line(
        [(cx - 20.0 - 30.0, cy - 20.0 + BEAD / 2.0), (cx - 20.0 - 20.0, cy - 20.0 + BEAD / 2.0)],
        "beside",
    )
    assert isinstance(_lay(_stream(wall, beside)).laid, bool)


def test_a_first_line_that_is_one_dot_gets_no_ring() -> None:
    # The ring would run into the dot and the nozzle would then cross to the
    # wall: a crossing from the ring to the piece.
    cx, cy = CENTRE
    dot = _line([(cx - 20.0, cy - 20.0)], "dot")
    piece = _stream(dot, _line(_square(20.0), "wall"))
    laid = _lay(piece)
    assert not laid.laid and laid.stream is piece
    assert laid.note == NOT_A_LINE_ON_THE_BED


def test_a_ring_that_fits_by_a_hair_has_no_point_off_the_bed() -> None:
    # The fit is judged on the very lap that is laid.  A triangle turned a few
    # degrees is walked across the place where the full-size ring stops
    # fitting, two thousandths of a millimetre at a time: wherever a ring is
    # laid, every point of it is on the bed.  (Judged on a rougher drawing of
    # the lap, eleven of these steps put a point up to 0.02 mm off the bed and
    # the whole job was refused.)
    bounds = PROFILE.work_bounds
    cy = CENTRE[1]
    turned = [math.radians(3.0 + 120.0 * corner) for corner in range(3)]
    reach = max(25.0 * math.cos(a) for a in turned) + BEAD / 2.0 + 15.0 + 1.5 * BEAD
    full = pulled = 0
    for step in range(200):
        cx = bounds.max_x - reach - 0.2 + 0.002 * step
        corners = [(cx + 25.0 * math.cos(a), cy + 25.0 * math.sin(a)) for a in turned]
        laid = _lay(_stream(_line([*corners, corners[0]], "wall")))
        assert laid.laid
        for move in _lead(laid.stream):
            assert bounds.min_x <= move.x <= bounds.max_x, (step, move.x)
            assert bounds.min_y <= move.y <= bounds.max_y, (step, move.y)
        full += laid.note is None
        pulled += laid.note is not None
    assert full and pulled


def test_a_pulled_in_distance_is_told_to_a_tenth() -> None:
    from clayline.lead_in import _fit_note

    assert _fit_note(LeadInRing(2, 6.0), 2, 5.875) == (
        "The lead-in ring was pulled in to 5.9 mm from the piece to fit on the bed."
    )
    assert "pulled in to 9 mm" in _fit_note(LeadInRing(2, 15.0), 2, 9.0)


def test_a_job_whose_line_starts_are_reinforced_gets_no_ring() -> None:
    wall = _stream(_line(_square(20.0), "wall"))
    assert _lay(wall).laid
    left_out = lay_lead_in(
        wall, PROFILE, LeadInRing(), bead_width=BEAD, layer_height=LAYER, may_join=False
    )
    assert not left_out.laid and left_out.stream is wall
    assert left_out.note == (
        "The lead-in ring is left out: with Protect the thread on, every line begins with its "
        "own reinforced start, so the ring cannot run straight into the piece. This job starts "
        "as it would with Pile at centre."
    )


def test_the_ring_is_pulled_in_then_loses_laps_then_is_left_out_to_fit_the_bed() -> None:
    bounds = PROFILE.work_bounds
    width = bounds.max_x - bounds.min_x
    centre = ((bounds.min_x + bounds.max_x) / 2.0, (bounds.min_y + bounds.max_y) / 2.0)

    def laid_for(margin: float):
        half = width / 2.0 - margin - BEAD / 2.0
        return _lay(_stream(_line(_square(half, centre), "wall")), LeadInRing(2, 15.0))

    roomy = laid_for(15.0 + BEAD / 2.0 + BEAD + 0.5)
    assert roomy.laid and roomy.note is None
    tight = laid_for(16.0)
    assert tight.laid and tight.laps == 2 and tight.clearance_mm < 15.0
    assert tight.note == (
        f"The lead-in ring was pulled in to {tight.clearance_mm:.1f} mm from the piece "
        "to fit on the bed."
    ).replace(".0 mm", " mm")
    tighter = laid_for(8.0)
    assert tighter.laid and tighter.laps == 1
    assert "laid as 1 lap to fit on the bed" in tighter.note
    none = laid_for(3.0)
    assert not none.laid and _lead(none.stream) == []
    assert none.note == (
        "The lead-in ring is left out: it does not fit on the bed around this piece. "
        "This job starts as it would with Pile at centre."
    )
    for laid in (roomy, tight, tighter):
        for move in _lead(laid.stream):
            assert bounds.min_x <= move.x <= bounds.max_x
            assert bounds.min_y <= move.y <= bounds.max_y


def test_no_request_hands_the_stream_back_untouched() -> None:
    wall = _stream(_line(_square(20.0), "wall"))
    laid = lay_lead_in(wall, PROFILE, None, bead_width=BEAD, layer_height=LAYER)
    assert laid.stream is wall and not laid.laid and laid.note is None
    assert lead_in_start(wall) is None


def test_the_ring_is_laid_as_an_ordinary_low_line_not_as_the_pieces_first_stretch() -> None:
    def move(point: tuple[float, float], flow: float, feed: float, role: str | None) -> Move:
        return Move(
            MoveKind.PRINT, 0, 0, "wall", x=point[0], y=point[1], z=1.0,
            flow_multiplier=flow, feed_mm_s=feed, comment="wall", role=role,
        )  # fmt: skip

    corners = _square(20.0)
    # A slow, fat start (as a support root is laid), then the wall.
    boosted = [move(corners[0], 1.65, 22.5, None), move(corners[1], 1.65, 22.5, None)]
    ordinary = [move(point, 1.1, 30.0, None) for point in corners[2:]]
    ring = [m for m in _lead(_lay(_stream(boosted + ordinary)).stream) if m.kind is MoveKind.PRINT]
    assert {m.flow_multiplier for m in ring} == {1.1}
    assert {m.feed_mm_s for m in ring} == {30.0}
    # Supports are set aside even when they are most of the low clay.
    support = [move(corners[0], 2.0, 15.0, "support_root")] + [
        move(point, 2.0, 15.0, "support_root") for point in corners[1:4]
    ]
    own = [move(corners[4], 1.1, 30.0, None)]
    ring = [m for m in _lead(_lay(_stream(support + own)).stream) if m.kind is MoveKind.PRINT]
    assert {(m.flow_multiplier, m.feed_mm_s, m.support_id) for m in ring} == {(1.1, 30.0, None)}


def test_a_request_is_read_strictly() -> None:
    assert parse_lead_in(None) is None and parse_lead_in(False) is None
    assert parse_lead_in(True) == LeadInRing(2, 15.0)
    assert parse_lead_in({"laps": 3, "clearance_mm": 20}) == LeadInRing(3, 20)
    assert parse_lead_in({"laps": 3.0}) == LeadInRing(3, 15.0)
    bad_requests = (
        {"laps": 0},
        {"laps": 11},
        {"laps": 1.5},
        {"clearance_mm": 0},
        {"clearance_mm": 101},
        {"clearance_mm": float("nan")},
        {"rings": 2},
        "ring",
        2,
    )
    for bad in bad_requests:
        with pytest.raises(LeadInError):
            parse_lead_in(bad)


# ------------------------------------------------------- the start charge


def test_the_charge_is_pushed_over_the_start_of_the_ring() -> None:
    position = charge_position_line_index(PROFILE)
    assert position == 4 and "X207.5 Y202.5 Z20" in PROFILE.start_gcode[position]
    block = render_start_block(PROFILE, None, (120.25, 80.5))
    assert block[position] == (
        "G1 X120.25 Y80.5 Z20 F10000 ; clayline: over the start of the lead-in ring"
    )
    assert [line for i, line in enumerate(block) if i != position] == [
        line for i, line in enumerate(PROFILE.start_gcode) if i != position
    ]
    # Both rewrites together: the place and the amount.
    both = render_start_block(PROFILE, 1500.0, (120.25, 80.5))
    assert both[position] == block[position] and both[6].startswith("G1 E1500 F40000 ;")
    # A profile that pushes no charge has nothing to move.
    plain = load_profile("generic-reprap-paste")
    assert charge_position_line_index(plain) is None
    assert render_start_block(plain, None, (120.25, 80.5)) == plain.start_gcode


# ------------------------------------------------------------- Draw files


def test_off_keeps_every_byte_and_records_nothing() -> None:
    plain = _draw()
    assert plain == _draw(lead_in=None)
    assert "lead_in" not in plain and "lead-in" not in plain
    assert _start_block(plain) == list(PROFILE.start_gcode)
    assert EmissionSettings(bead_width=4.0, layer_height=1.5).lead_in is None


def test_a_draw_job_lays_the_ring_first_and_passes_the_final_check() -> None:
    gcode = _draw(lead_in=LeadInRing(laps=3, clearance_mm=12.0))
    report = lint_gcode(gcode, PROFILE)
    assert report.ok, report.format()
    for line in ("; lead_in=ring", "; lead_in_laps=3", "; lead_in_clearance_mm=12"):
        assert line in gcode.splitlines()
    motions = [line for line in _body(gcode) if " ; clayline kind=" in line]
    lead = [line for line in motions if _leads_in(line)]
    assert lead and motions[: len(lead)] == lead
    # The charge is pushed over the ring's first point, and nowhere else changes.
    block = _start_block(gcode)
    header = {
        key: value
        for key, _, value in (line[2:].partition("=") for line in gcode.splitlines()[:80])
        if key.startswith("lead_in_start_")
    }
    assert block[4] == (
        f"G1 X{header['lead_in_start_x_mm']} Y{header['lead_in_start_y_mm']} Z20 F10000 "
        "; clayline: over the start of the lead-in ring"
    )
    assert [line for i, line in enumerate(block) if i != 4] == [
        line for i, line in enumerate(PROFILE.start_gcode) if i != 4
    ]
    first = lead[0].split(";")[0].split()
    assert first[0] == "G0" and "Z" in first[-2] + first[-1]
    # ...so the first motion of the body only comes down: it does not cross the bed.
    assert f"X{header['lead_in_start_x_mm']} Y{header['lead_in_start_y_mm']} " in lead[0]


def test_the_ring_and_a_set_charge_go_together() -> None:
    gcode = _draw(lead_in=LeadInRing(), start_charge_e=1500.0)
    assert lint_gcode(gcode, PROFILE).ok
    block = _start_block(gcode)
    assert "lead-in ring" in block[4] and block[6].startswith("G1 E1500 F40000 ;")


def _same_job_as_the_pile(ringed: str, plain: str) -> None:
    """A job that asked for the ring and did not get it is the pile job, plus the request."""

    assert _body(ringed) == _body(plain)
    assert _start_block(ringed) == _start_block(plain) == list(PROFILE.start_gcode)
    assert "role=lead_in" not in ringed and "lead_in_start_" not in ringed
    asked = ["; lead_in=ring", "; lead_in_laps=2", "; lead_in_clearance_mm=15"]

    def header(text: str) -> list[str]:
        lines = text.splitlines()
        return lines[: lines.index("; CLAYLINE_PROFILE_START_BEGIN")]

    added = [line for line in header(ringed) if line not in header(plain)]
    dropped = [line for line in header(plain) if line not in header(ringed)]
    # The warning count is the one other line that may differ: the notice.
    assert [line for line in added if not line.startswith("; stats.warning_count")] == asked
    assert all(line.startswith("; stats.warning_count") for line in dropped)


def test_a_draw_job_that_protects_its_thread_starts_from_the_pile_and_says_so() -> None:
    plain = build_plan_pipeline(
        load_svg(SVG).plan(), profile="potterbot-xl", reproducible=True, joint_boost=0.5
    )
    ringed = build_plan_pipeline(
        load_svg(SVG).plan(), profile="potterbot-xl", reproducible=True, joint_boost=0.5,
        lead_in=LeadInRing(),
    )  # fmt: skip
    assert lint_gcode(ringed.emission.gcode, PROFILE).ok
    _same_job_as_the_pile(ringed.emission.gcode, plain.emission.gcode)
    notes = [w.message for w in ringed.warnings if w.code.value == "lead_in_ring"]
    assert len(notes) == 1 and "with Protect the thread on" in notes[0]


def test_a_ring_leaves_valley_settling_as_it_was(tmp_path: Path) -> None:
    # A job that settled into its valleys says of every stretch it lays what
    # ground it runs over.  The ring runs over the bare bed and says so; left
    # unsaid, the final check refused the ring and every valley went back up.
    bar = '<path d="M {} {} L {} {}" fill="none" stroke="#000" stroke-width="1"/>'
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">{}</svg>'
    below = svg.format(bar.format(40, 80, 40, 120) + bar.format(120, 80, 120, 120))
    above = svg.format(bar.format(20, 100, 140, 100))
    settled = {}
    for name, ring in (("pile", None), ("ring", LeadInRing())):
        folder = tmp_path / name
        folder.mkdir()
        sources = []
        for tier, text in (("tier1.svg", below), ("tier2.svg", above)):
            (folder / tier).write_text(text, encoding="utf-8")
            sources.append(folder / tier)
        emission = build_pipeline(
            PipelineRequest(
                sources=tuple(sources), profile="potterbot-xl", scale=1.0, nozzle_diameter=5.0,
                bead_width=5.0, layers=1, layer_height=2.0, first_layer_height=2.0,
                alternate=False, z_mode=ZMode.CALIBRATED, settle_valleys=True,
                reproducible=True, page_mode=PageMode.STACK, lead_in=ring,
            )
        ).emission  # fmt: skip
        assert lint_gcode(emission.gcode, PROFILE).ok
        settled[name] = emission.stream.settle_outcome
        assert ("role=lead_in" in emission.gcode) is (ring is not None)
    assert settled["pile"] is not None and settled["pile"].applied_mm > 0.0
    assert settled["ring"] is not None
    assert settled["ring"].applied_mm == pytest.approx(settled["pile"].applied_mm)


def test_the_draw_page_says_at_a_glance_that_the_ring_was_left_out() -> None:
    assert 'title: "Lead-in ring left out"' in APP
    assert 'title: "Lead-in ring fitted to the bed"' in APP
    assert "Lead-in ring changed" not in APP
    # ... and the one place that picks between them reads this notice's severity.
    picker = APP[APP.index("function warningCopyFor(warning) {") :]
    picker = picker[: picker.index("\n}\n")]
    assert 'warning.code === "lead_in_ring"' in picker
    assert 'entry[warning.severity === "info" ? "info" : "warning"]' in picker
    # The hint is true on a printer that pushes no pile, too.
    assert 'hint: "This job starts as it would with Pile at centre. Open it to see why."' in APP


def test_a_draped_thread_keeps_the_pile_and_says_so() -> None:
    result = build_plan_pipeline(
        load_svg(SVG).plan(), profile="potterbot-xl", reproducible=True, z_mode="drape",
        lead_in=LeadInRing(),
    )  # fmt: skip
    gcode = result.emission.gcode
    assert "role=lead_in" not in gcode and _start_block(gcode) == list(PROFILE.start_gcode)
    notes = [w.message for w in result.warnings if w.code.value == "lead_in_ring"]
    assert notes == [
        "The lead-in ring is left out: it is not used with a draped thread. "
        "This job starts as it would with Pile at centre."
    ]
    # A thread draped from no height at all is still a draped thread.
    low = build_plan_pipeline(
        load_svg(SVG).plan(), profile="potterbot-xl", reproducible=True, z_mode="drape",
        standoff_z=0.0, lead_in=LeadInRing(),
    )  # fmt: skip
    assert "role=lead_in" not in low.emission.gcode
    assert [w.message for w in low.warnings if w.code.value == "lead_in_ring"] == notes


# ------------------------------------------------------ the final check


def test_the_final_check_refuses_a_charge_moved_somewhere_the_header_does_not_say() -> None:
    gcode = _draw(lead_in=LeadInRing())
    block = _start_block(gcode)
    moved = block[4].split(" ", 2)
    wrong = gcode.replace(block[4], f"G1 X50 {moved[2]}")
    report = lint_gcode(wrong, PROFILE)
    assert any(
        issue.code == "profile_block" and "lead-in start is wrong" in issue.message
        for issue in report.issues
    )
    # More than the place: nothing else on that line may change.
    faster = gcode.replace(block[4], block[4].replace("F10000", "F20000"))
    assert any(
        "changes more than X and Y" in issue.message for issue in lint_gcode(faster, PROFILE).issues
    )
    # A start with no header behind it is just a block that differs.
    orphan = "\n".join(
        line for line in gcode.splitlines() if not line.startswith("; lead_in_start_")
    )
    assert any(issue.code == "profile_block" for issue in lint_gcode(orphan + "\n", PROFILE).issues)


def test_the_final_check_refuses_a_lead_in_after_the_piece_has_begun() -> None:
    gcode = _draw(lead_in=LeadInRing())
    lines = gcode.splitlines()
    piece = next(
        index
        for index, line in enumerate(lines)
        if " ; clayline kind=print " in line and not _leads_in(line)
    )
    later = next(
        i for i in range(piece + 1, len(lines))
        if " ; clayline kind=print " in lines[i] and " role=" not in lines[i]
    )  # fmt: skip
    lines[later] += " role=lead_in"
    report = lint_gcode("\n".join(lines) + "\n", PROFILE)
    assert any(issue.code == "lead_in" for issue in report.issues)


def test_the_final_check_refuses_a_ring_that_crosses_to_the_piece() -> None:
    gcode = _draw(lead_in=LeadInRing())
    lines = gcode.splitlines()
    last_ring = max(i for i, line in enumerate(lines) if " note=lead-in ring" in line)
    for words in ("G0 X200 Y200 Z4 F2400", "G1 X200 Y200 Z4 E99999 F1800"):
        tampered = list(lines)
        tampered.insert(
            last_ring + 1,
            f"{words} ; clayline kind=travel_xy page=0 layer=0 stroke=stroke-0000 "
            "role=lead_in note=lead-in crossing",
        )
        report = lint_gcode("\n".join(tampered) + "\n", PROFILE)
        assert any(
            issue.code == "lead_in" and "crosses to the piece" in issue.message
            for issue in report.issues
        ), words
        # A crossing is one whether or not it says it belongs to the ring.
        unmarked = [line.replace("role=lead_in note=lead-in crossing", "note=stroke start")
                    if "lead-in crossing" in line else line for line in tampered]  # fmt: skip
        report = lint_gcode("\n".join(unmarked) + "\n", PROFILE)
        assert any(
            issue.code == "lead_in" and "crosses to the piece" in issue.message
            for issue in report.issues
        ), words


def test_the_final_check_refuses_a_ring_that_stops_before_the_piece() -> None:
    gcode = _draw(lead_in=LeadInRing())
    lines = gcode.splitlines()
    run_in = next(i for i, line in enumerate(lines) if " note=lead-in run-in" in line)
    # The ring's line ended and the piece begun as a line of its own.
    broken = list(lines)
    broken[run_in + 1 : run_in + 1] = [
        "; CLAYLINE_STROKE_END page=0 layer=0 id=stroke-0000",
        "; CLAYLINE_STROKE_BEGIN page=0 layer=0 id=stroke-0000",
    ]
    report = lint_gcode("\n".join(broken) + "\n", PROFILE)
    assert any(
        issue.code == "lead_in" and "stops before the piece" in issue.message
        for issue in report.issues
    )
    # The piece's first clay on another line than the ring's.
    other = list(lines)
    other[run_in + 1] = other[run_in + 1].replace("stroke=stroke-0000", "stroke=stroke-9999")
    report = lint_gcode("\n".join(other) + "\n", PROFILE)
    assert any(
        issue.code == "lead_in" and "stops before the piece" in issue.message
        for issue in report.issues
    )
    # The file as written has neither fault.
    assert not [issue for issue in lint_gcode(gcode, PROFILE).issues if issue.code == "lead_in"]


def test_the_final_check_reads_a_hair_length_ring_stretch_as_clay() -> None:
    # A stretch too short to move the E word by its last decimal is written
    # without one and marked.  It is the ring's clay, not a crossing, and when
    # it is the ring's very first stretch the ring still begins under the charge.
    gcode = _draw(lead_in=LeadInRing())
    lines = gcode.splitlines()
    ring = [i for i, line in enumerate(lines) if " note=lead-in ring" in line]

    def hair(line: str) -> str:
        words, comment = line.split(" ; clayline kind=print ", 1)
        kept = " ".join(word for word in words.split(" ") if not word.startswith("E"))
        return f"{kept} ; clayline kind=print e_deferred=true {comment}"

    for at in (ring[0], ring[5]):
        marked = list(lines)
        marked[at] = hair(marked[at])
        issues = [
            i for i in lint_gcode("\n".join(marked) + "\n", PROFILE).issues if i.code == "lead_in"
        ]
        assert issues == [], (at, issues)


def test_a_vase_wall_that_follows_its_top_takes_a_ring_and_passes_the_final_check() -> None:
    from test_m23_crown_finish import _crown_pattern, _split_form

    plain = _split_form().modulate(_crown_pattern(), reproducible=True, keep_clay_flowing=True)
    ringed = _split_form().modulate(
        _crown_pattern(), reproducible=True, keep_clay_flowing=True, lead_in=LeadInRing()
    )
    assert lint_gcode(plain.emission.gcode, PROFILE).ok
    report = lint_gcode(ringed.emission.gcode, PROFILE)
    assert report.ok, report.format()
    ring_lines = [line for line in ringed.emission.gcode.splitlines() if _leads_in(line)]
    assert ring_lines and not any("zrev=" in line for line in ring_lines)
    assert any("zrev=" in line for line in ringed.emission.gcode.splitlines())


def test_the_final_check_ties_the_moved_charge_to_a_ring_in_the_body() -> None:
    gcode = _draw(lead_in=LeadInRing())
    lines = gcode.splitlines()
    # A header that moves the charge, and no ring laid.
    no_ring = [line for line in lines if not _leads_in(line)]
    report = lint_gcode("\n".join(no_ring) + "\n", PROFILE)
    assert any(
        issue.code == "lead_in" and "the body lays none" in issue.message for issue in report.issues
    )
    # A ring that begins somewhere other than under the charge.
    approach = next(i for i, line in enumerate(lines) if _leads_in(line))
    assert "kind=travel_approach" in lines[approach]
    elsewhere = list(lines)
    words = elsewhere[approach].split(" ")
    words[1] = "X" + str(round(float(words[1][1:]) + 3.0, 6))
    elsewhere[approach] = " ".join(words)
    report = lint_gcode("\n".join(elsewhere) + "\n", PROFILE)
    assert any(
        issue.code == "lead_in" and "does not begin where the header says" in issue.message
        for issue in report.issues
    )
    # A ring in the body and no word of it in the header.
    silent = [line for line in lines if not line.startswith("; lead_in_start_")]
    report = lint_gcode("\n".join(silent) + "\n", PROFILE)
    assert any(
        issue.code == "lead_in" and "does not say where it starts" in issue.message
        for issue in report.issues
    )


def test_a_ring_on_a_printer_with_no_start_charge_passes_the_final_check() -> None:
    # Most printers push no charge at the start, so a ring moves nothing and
    # the header says nothing of where it starts.  That is a whole file.
    profile = load_profile("generic-marlin-paste")
    result = build_plan_pipeline(
        load_svg(SVG).plan(),
        profile="generic-marlin-paste",
        reproducible=True,
        lead_in=LeadInRing(),
    )
    gcode = result.emission.gcode
    assert "role=lead_in" in gcode and "; lead_in=ring" in gcode
    assert "; lead_in_start_x_mm" not in gcode
    report = lint_gcode(gcode, profile)
    assert report.ok, report.format()


def test_the_final_check_measures_a_ringed_line_from_where_the_piece_starts() -> None:
    # Whoever repairs a named stretch measures along the stroke as drawn,
    # without the ring: a ring of 500 mm must not push every position on the
    # first line 500 mm along.
    from clayline.lint import _measured_from_the_piece, _ReplayDeposit
    from clayline.segment_clearance import LinearSegment3D

    def deposit(stroke: str, start: float, end: float) -> _ReplayDeposit:
        return _ReplayDeposit(
            LinearSegment3D(0.0, 0.0, 1.0, 1.0, 0.0, 1.0), 0, 0, stroke, 0, start, end, 1
        )

    deposits = [deposit("a", 0.0, 500.0), deposit("a", 500.0, 540.0), deposit("b", 0.0, 30.0)]
    assert _measured_from_the_piece(deposits, {}) is deposits
    measured = _measured_from_the_piece(deposits, {(0, 0, "a"): 500.0})
    assert [(d.arc_start, d.arc_end) for d in measured] == [
        (-500.0, 0.0),
        (0.0, 40.0),
        (0.0, 30.0),
    ]


# ------------------------------------------------------------ Weave files


def test_a_wall_with_no_bottom_joins_the_ring_as_one_unbroken_line() -> None:
    plain = _weave(0, True, False).emission.gcode
    gcode = _weave(0, True, True).emission.gcode
    assert lint_gcode(gcode, PROFILE).ok
    count = lambda text, key: next(  # noqa: E731
        int(line.split("=")[1]) for line in text.splitlines() if line.startswith(f"; {key}=")
    )
    assert count(gcode, "stats.stroke_count") == count(plain, "stats.stroke_count")
    assert count(gcode, "stats.travel_motion_count") <= count(plain, "stats.travel_motion_count")
    lead = [line for line in _body(gcode) if _leads_in(line)]
    assert lead and all(" kind=print " in line or " note=stroke start" in line for line in lead)
    assert " note=lead-in run-in" in lead[-1]


def test_a_floor_that_starts_in_its_middle_gets_the_pile_and_says_so() -> None:
    # One bottom layer: its only floor is the one the pot shows inside, laid
    # from the middle out to the wall, so the piece starts in its middle.
    for flowing in (True, False):
        ringed, plain = _weave(1, flowing, True), _weave(1, flowing, False)
        assert lint_gcode(ringed.emission.gcode, PROFILE).ok
        _same_job_as_the_pile(ringed.emission.gcode, plain.emission.gcode)
        notes = [
            w.message
            for w in ringed.emission.prepared.source_stream.warnings
            if w.code.value == "lead_in_ring"
        ]
        assert notes == [NOT_AT_THE_EDGE]


def _piece(result: cl.WeaveResult) -> list[Move]:
    return [move for move in result.emission.stream.moves if move.role != LEAD_IN_ROLE]


def _layer_points(moves: list[Move], layer: int) -> list[tuple[float, float, float]]:
    return [
        (move.x, move.y, move.z)
        for move in moves
        if move.kind is MoveKind.PRINT and move.layer_index == layer
    ]


def test_three_bottom_layers_start_on_the_rim_so_the_ring_runs_straight_in() -> None:
    # Asked 2026-12-03: an odd number of bottom layers starts its first floor
    # in the middle, so the ring was left out.  With the ring, the first layer
    # lays its wall turn first and its floor goes in and comes back out beside
    # where that turn ended; every layer above is laid exactly as before.
    for flowing in (True, False):
        ringed, plain = _weave(3, flowing, True), _weave(3, flowing, False)
        gcode = ringed.emission.gcode
        assert lint_gcode(gcode, PROFILE).ok
        lead = [line for line in _body(gcode) if _leads_in(line)]
        assert lead and " note=lead-in run-in" in lead[-1]
        notes = [w.message for w in ringed.warnings if w.code.value == "lead_in_ring"]
        assert notes == []
        piece, pile = _piece(ringed), [m for m in plain.emission.stream.moves]
        # One line, and no more travels than the pile job.
        assert len({m.stroke_id for m in piece if m.kind is MoveKind.PRINT}) == len(
            {m.stroke_id for m in pile if m.kind is MoveKind.PRINT}
        )
        travel = lambda moves: sum(m.kind is MoveKind.TRAVEL_XY for m in moves)  # noqa: E731
        assert travel(piece) <= travel(pile)
        # Every layer above the first, and the wall above the base, unchanged.
        for layer in range(1, 3):
            assert _layer_points(piece, layer) == _layer_points(pile, layer)
        assert [m for m in piece if m.layer_index >= 3] == [m for m in pile if m.layer_index >= 3]
        # The first layer: before, its floor from the middle out and then its
        # wall turn; now that same wall turn first, then the floor, which
        # starts beside where the turn ends and comes back out to the rim.
        first = [m for m in piece if m.kind is MoveKind.PRINT and m.layer_index == 0]
        before = [m for m in pile if m.kind is MoveKind.PRINT and m.layer_index == 0]
        floor = lambda move: (move.comment or "").startswith("bottom ")  # noqa: E731
        wall_turn = [(m.x, m.y, m.z) for m in before if not floor(m)]
        assert wall_turn and all(floor(m) for m in before[: len(before) - len(wall_turn)])
        assert [(m.x, m.y, m.z) for m in first[: len(wall_turn)]] == wall_turn
        laid = first[len(wall_turn) :]
        assert laid and all(floor(m) for m in laid)
        bead = _sliced().bead_width
        rim = MultiPoint([(x, y) for x, y, _z in wall_turn]).convex_hull.exterior
        end = Point(wall_turn[-1][0], wall_turn[-1][1])
        assert end.distance(Point(laid[0].x, laid[0].y)) <= 1.5 * bead
        assert rim.distance(Point(laid[-1].x, laid[-1].y)) <= 1.5 * bead


def test_one_two_or_four_bottom_layers_are_laid_as_before_with_the_ring() -> None:
    # Four, laid in turns, starts with its wall turn already.
    for bottom in (1, 2, 4):
        ringed, plain = _weave(bottom, True, True), _weave(bottom, True, False)
        assert _piece(ringed) == list(plain.emission.stream.moves)
        assert not ringed.emission.stream.started_on_the_rim


@pytest.mark.parametrize("bottom", [3, 4])
def test_a_base_laid_one_layer_at_a_time_starts_on_its_rim_with_the_ring(bottom: int) -> None:
    # Alternate bottom direction lays rows above the first layer, so the base
    # is laid one layer at a time, each floor before its wall, and the first
    # floor started in its middle: the ring was left out.  Pete asked for the
    # ring on three bottom layers on every piece (2026-12-03), so now that
    # floor is laid off its wall: the wall starts the piece on its rim, the
    # floor goes in and comes back out beside it, and the wall carries on, so
    # every layer above is laid exactly as before.
    pattern = cl.preset_pattern("flat")
    settings = replace(pattern.settings, bottom_layers=bottom, bottom_alternate=True)
    pattern = replace(pattern, settings=settings)
    ringed = _sliced().modulate(
        pattern, reproducible=True, keep_clay_flowing=True, lead_in=LeadInRing()
    )
    plain = _sliced().modulate(pattern, reproducible=True, keep_clay_flowing=True)
    assert lint_gcode(ringed.emission.gcode, PROFILE).ok
    assert [w.message for w in ringed.warnings if w.code.value == "lead_in_ring"] == []
    assert ringed.emission.stream.started_on_the_rim
    piece, pile = _piece(ringed), list(plain.emission.stream.moves)
    floor = lambda move: (move.comment or "").startswith("bottom ")  # noqa: E731
    first = [m for m in piece if m.kind is MoveKind.PRINT and m.layer_index == 0]
    assert not floor(first[0]) and any(floor(m) for m in first)
    travel = lambda moves: sum(m.kind is MoveKind.TRAVEL_XY for m in moves)  # noqa: E731
    assert travel(piece) <= travel(pile)
    for layer in range(1, bottom):
        assert _layer_points(piece, layer) == _layer_points(pile, layer)
    above = lambda moves: [(m.kind, m.x, m.y, m.z, m.e) for m in moves if m.layer_index >= bottom]  # noqa: E731
    assert above(piece) == above(pile)


def _counting_builds(monkeypatch) -> list[bool]:
    """Each form-stack build a Mesh Mode job makes from now on: did it ask for the rim start?"""

    import clayline.weave_workflow as weave_workflow

    built: list[bool] = []
    build = weave_workflow.build_form_move_stream

    def counted(*args: object, **kwargs: object) -> object:
        built.append(bool(kwargs.get("rim_start")))
        return build(*args, **kwargs)

    monkeypatch.setattr(weave_workflow, "build_form_move_stream", counted)
    return built


@cache
def _vase() -> tuple[cl.SlicedFormFacade, cl.Pattern]:
    # A woven cylinder in Vase mode whose first floor can go in and come back
    # out from its rim (as the drag preview's own test shows).
    sliced = cl.load_mesh(CYLINDER).slice(layer_height=2.0, sample_spacing=1.0)
    pattern = cl.preset_pattern("sine")
    settings = replace(
        pattern.settings,
        amplitude=2.0, wavelength=18.0, twist=0.25, z_blend=True, level_rim=False,
        bottom_layers=3, overlap_fraction=0.3,
    )  # fmt: skip
    return sliced, replace(pattern, settings=settings)


@pytest.mark.parametrize("vase", [False, True])
@pytest.mark.parametrize(
    ("refusal", "said"),
    [("_fit", "does not fit on the bed"), ("_exit_point", NOT_AT_THE_EDGE)],
)
def test_a_rim_start_whose_ring_is_left_out_after_all_is_the_pile_job(
    monkeypatch, refusal: str, said: str, vase: bool
) -> None:
    # The base is started on its rim only for the ring.  A ring left out after
    # all, whatever the reason, leaves exactly the job with no ring: here the
    # bed, or a wall start no run-in can reach (one tucked into a hollow of
    # the outline, as a pinned seam on an inward swing can be).  Layered and
    # in Vase mode, whose walls the form stack lays by different routes.
    import clayline.lead_in as lead_in

    if vase:
        sliced, pattern = _vase()
    else:
        sliced, pattern = _sliced(), cl.preset_pattern("flat")
        pattern = replace(pattern, settings=replace(pattern.settings, bottom_layers=3))
    plain = sliced.modulate(pattern, reproducible=True, keep_clay_flowing=True)
    taken = sliced.modulate(
        pattern, reproducible=True, keep_clay_flowing=True, lead_in=LeadInRing()
    )
    assert taken.emission.stream.started_on_the_rim
    built = _counting_builds(monkeypatch)
    monkeypatch.setattr(lead_in, refusal, lambda *args, **kwargs: None)
    ringed = sliced.modulate(
        pattern, reproducible=True, keep_clay_flowing=True, lead_in=LeadInRing()
    )
    # Started on the rim, then built again from the middle.
    assert built == [True, False]
    _same_job_as_the_pile(ringed.emission.gcode, plain.emission.gcode)
    notes = [w.message for w in ringed.warnings if w.code.value == "lead_in_ring"]
    assert len(notes) == 1 and said in notes[0]


@pytest.mark.parametrize("refusal", [None, "_fit"])
def test_a_base_that_cannot_start_on_its_rim_is_the_pile_job_built_once(
    monkeypatch, refusal: str | None
) -> None:
    # Under a Fill overlap of 0.1 this floor, with room for many lines, cannot
    # go in and come back out, so three bottom layers start in the middle and
    # the ring is left out for that, or (patched) for the bed.  That job is
    # the pile job already: it is not built a second time, whatever the reason.
    import clayline.lead_in as lead_in

    pattern = cl.preset_pattern("flat")
    pattern = replace(
        pattern, settings=replace(pattern.settings, bottom_layers=3, overlap_fraction=0.05)
    )
    plain = _sliced().modulate(pattern, reproducible=True, keep_clay_flowing=True)
    built = _counting_builds(monkeypatch)
    if refusal is not None:
        monkeypatch.setattr(lead_in, refusal, lambda *args, **kwargs: None)
    ringed = _sliced().modulate(
        pattern, reproducible=True, keep_clay_flowing=True, lead_in=LeadInRing()
    )
    assert built == [True] and not ringed.emission.stream.started_on_the_rim
    _same_job_as_the_pile(ringed.emission.gcode, plain.emission.gcode)
    notes = [w.message for w in ringed.warnings if w.code.value == "lead_in_ring"]
    assert len(notes) == 1
    assert ("does not fit on the bed" if refusal else NOT_AT_THE_EDGE) in notes[0]


def test_a_wall_with_a_support_base_round_it_gets_the_pile_and_says_so() -> None:
    pattern = cl.preset_pattern("flat")
    pattern = replace(pattern, settings=replace(pattern.settings, bottom_layers=0))
    supports = SupportSettings(
        enabled=True,
        foot=FootSettings(enabled=True, extent_mode="manual", extra_width_mm=10, height_mm=5),
    )

    def build(ring: bool) -> cl.WeaveResult:
        return _sliced().modulate(
            pattern, reproducible=True, keep_clay_flowing=True, support_settings=supports,
            lead_in=LeadInRing() if ring else None,
        )  # fmt: skip

    ringed, plain = build(True), build(False)
    assert any(move.role == "support_foot" for move in plain.emission.stream.moves)
    assert lint_gcode(ringed.emission.gcode, PROFILE).ok
    _same_job_as_the_pile(ringed.emission.gcode, plain.emission.gcode)
    notes = [w.message for w in ringed.warnings if w.code.value == "lead_in_ring"]
    assert notes == [NOT_AT_THE_EDGE]


def test_a_curtain_standing_at_the_walls_start_gets_the_pile_and_one_elsewhere_does_not() -> None:
    # Supports with no base.  Curtains spaced round the wall put one at the
    # wall's start: the piece then begins with a curtain standing outside it,
    # and every run-in would lie on that curtain.  A single curtain elsewhere
    # leaves the start on the outside edge, and the ring's run-in lies on no
    # support clay at all.
    import test_supports_never_travel as supports

    sliced = supports._slice(CYLINDER, fit_height=24, scale_x=2, scale_y=2)
    pattern = supports._pattern(False, bottom_layers=0)

    def build(kind: str, ring: bool) -> cl.WeaveResult:
        settings, _ = supports._cylinder_supports(False, kind)
        return sliced.modulate(
            pattern, reproducible=True, keep_clay_flowing=True, support_settings=settings,
            lead_in=LeadInRing() if ring else None,
        )  # fmt: skip

    at_the_start, plain = build("radial-4", True), build("radial-4", False)
    assert lint_gcode(at_the_start.emission.gcode, PROFILE).ok
    _same_job_as_the_pile(at_the_start.emission.gcode, plain.emission.gcode)
    notes = [w.message for w in at_the_start.warnings if w.code.value == "lead_in_ring"]
    assert notes == [NOT_AT_THE_EDGE]

    elsewhere = build("local", True)
    assert lint_gcode(elsewhere.emission.gcode, PROFILE).ok
    moves = elsewhere.emission.stream.moves
    lead = [move for move in moves if move.role == LEAD_IN_ROLE]
    assert lead
    run_in = LineString([(lead[-2].x, lead[-2].y), (lead[-1].x, lead[-1].y)]).buffer(
        sliced.bead_width / 2.0
    )
    z0 = lead[-1].z
    support_clay = [
        LineString([(a.x, a.y), (b.x, b.y)]).buffer(sliced.bead_width / 2.0)
        for a, b in pairwise(moves)
        if b.kind is MoveKind.PRINT and (b.role or "").startswith("support") and b.z <= z0 + 1e-6
    ]
    assert support_clay
    assert run_in.intersection(unary_union(support_clay)).area == 0.0


def test_a_ring_file_reopens_and_reprints_byte_for_byte() -> None:
    for bottom in (0, 3):
        original = _weave(bottom, True, True).emission.gcode
        recipe = parse_weave_gcode(original)
        assert recipe.lead_in == LeadInRing(2, 15.0)
        restored = restore_weave_result(recipe, CYLINDER)
        assert restored.mesh_warning is None
        assert restored.result.emission.gcode.encode() == original.encode()
    assert parse_weave_gcode(_weave(0, True, False).emission.gcode).lead_in is None


def test_a_ring_file_read_back_as_a_form_gives_the_piece_and_not_the_ring() -> None:
    from clayline.form_from_print import AS_PRINTED, form_from_print

    for bottom in (0, 3):
        plain = form_from_print(_weave(bottom, True, False).emission.gcode, print_file="p.gcode")
        ringed = form_from_print(_weave(bottom, True, True).emission.gcode, print_file="p.gcode")
        assert plain.kind == ringed.kind == AS_PRINTED
        assert ringed.obj_text == plain.obj_text
        assert ringed.layers == plain.layers


def test_the_server_reads_the_ring_and_echoes_it_the_way_the_page_saves_it() -> None:
    from clayline.webui.app import (
        UiRequestError,
        _modulate_weave_payload,
        _restore_weave_gcode_payload,
        _weave_settings_snapshot,
    )

    base = {"quality": "settle", "wave": "flat", "reproducible": True}
    off, _ = _modulate_weave_payload(_sliced(), dict(base))
    on, _ = _modulate_weave_payload(_sliced(), {**base, "lead_in": {"laps": 3, "clearance_mm": 20}})
    assert off.settings.lead_in is None and on.settings.lead_in == LeadInRing(3, 20)
    assert "lead_in" not in _weave_settings_snapshot(off, {})["export"]
    assert _weave_settings_snapshot(on, {})["export"]["lead_in"] == {
        "laps": 3,
        "clearance_mm": 20,
    }
    with pytest.raises(UiRequestError):
        _modulate_weave_payload(_sliced(), {**base, "lead_in": {"laps": 0}})
    payload = _restore_weave_gcode_payload(_weave(0, True, True).emission.gcode.encode(), None)
    assert payload["settings"]["lead_in"] == {"laps": 2, "clearance_mm": 15.0}
    payload = _restore_weave_gcode_payload(_weave(0, True, False).emission.gcode.encode(), None)
    assert payload["settings"]["lead_in"] is None


def test_a_new_mesh_job_starts_from_the_ring_and_a_new_drawing_from_the_pile() -> None:
    # Pete asked for the ring as the studio's default start, 2026-12-04.
    from clayline import defaults
    from clayline.webui.app import _modulate_weave_payload

    served = defaults.ui_defaults()
    weave = served["weave"]
    assert weave["lead_in"] == {"laps": DEFAULT_LAPS, "clearance_mm": DEFAULT_CLEARANCE_MM}
    assert weave["lead_in"] is not defaults.ui_defaults()["weave"]["lead_in"]
    # Draw takes its start from the top of the table, which names no ring.
    assert "lead_in" not in served
    # The page applies the served table on load and on a fresh start, and
    # reads a saved job without a ring as the pile, as before.
    defaults_start = WEAVE.index("function applyWeaveDefaults")
    applied = WEAVE[defaults_start : WEAVE.index("\n  }\n", defaults_start)]
    assert "setLeadIn(root.lead_in);" in applied
    assert '$("#weaveStartStyle").value = ring ? "ring" : "pile";' in WEAVE
    # A new job as the page builds it from the served table lays the ring
    # straight into the piece, with nothing to say about it.
    assert weave["bottom_layers"] == cl.preset_pattern(weave["wave"]).settings.bottom_layers
    prepared, payload = _modulate_weave_payload(
        _sliced(),
        {
            "quality": "settle",
            "wave": weave["wave"],
            "reproducible": True,
            "keep_clay_flowing": True,
            "lead_in": weave["lead_in"],
        },
    )
    assert any(move.role == LEAD_IN_ROLE for move in prepared.stream.moves)
    assert not [row for row in payload["warnings"] if row["code"] == "lead_in_ring"]


def test_a_ring_that_had_to_give_says_so_on_the_weave_page_too() -> None:
    from clayline.webui.app import _modulate_weave_payload

    # The same cylinder at 348 mm across: two laps fit only pulled well in.
    big = cl.load_mesh(CYLINDER, scale=8.7).slice(layer_height=5.0)
    prepared, payload = _modulate_weave_payload(
        big, {"quality": "settle", "wave": "flat", "reproducible": True, "lead_in": {}}
    )
    notes = [row for row in payload["warnings"] if row["code"] == "lead_in_ring"]
    assert len(notes) == 1 and notes[0]["severity"] == "info"
    assert notes[0]["message"].startswith("The lead-in ring was pulled in to ")
    assert notes[0]["message"].endswith(" mm from the piece to fit on the bed.")
    assert any(move.role == LEAD_IN_ROLE for move in prepared.stream.moves)


# -------------------------------------------------------------- the page


def test_the_start_choice_sits_with_the_start_charge_in_both_modes() -> None:
    # Before the studio's own starting values arrive, the page shows what they
    # hold: the ring in Mesh Mode (Pete asked for it as the default start,
    # 2026-12-04), the pile in Draw, where Protect the thread, on for a new
    # drawing, leaves the ring out.
    for prefix, charge, chosen in (
        ("weave", "weaveStartCharge", "ring"),
        ("draw", "startCharge", "pile"),
    ):
        style = HTML.index(f'id="{prefix}StartStyle"')
        laps = HTML.index(f'id="{prefix}LeadInLaps"')
        distance = HTML.index(f'id="{prefix}LeadInDistance"')
        assert style < laps < distance < HTML.index(f'id="{charge}"')
        select = HTML[style : HTML.index("</select>", style)]
        pile = " selected" if chosen == "pile" else ""
        ring = " selected" if chosen == "ring" else ""
        assert f'<option value="pile"{pile}>Pile at centre</option>' in select
        assert f'<option value="ring"{ring}>Lead-in ring</option>' in select
        # The two ring boxes show only while the ring is chosen.
        for field in (f"{prefix}LeadInLapsField", f"{prefix}LeadInDistanceField"):
            label = HTML[HTML.index(f'id="{field}"') :]
            assert (" hidden>" in label[: label.index("<span>")]) is (chosen == "pile")
        label = HTML[HTML.rindex("<label", 0, style) : style]
        title = label[label.index('title="') + 7 : label.index('">')]
        assert "only where the piece starts on its outside edge" in title
        assert "starts from the pile" in title
        for word in ("E ", "engine", "lint", "payload", "G-code", "stream", "hull"):
            assert word not in title


def test_the_weave_page_sends_saves_and_restores_the_choice() -> None:
    def function(name: str, following: str) -> str:
        start = WEAVE.index(f"function {name}")
        return WEAVE[start : WEAVE.index(following, start)]

    sent = "...(leadInValue() ? { lead_in: leadInValue() } : {})"
    assert sent in function("modulationPayload", "function layerRhythmValues")
    assert sent in function("weaveSettingsSnapshot", "function validWeaveSettings")
    assert "setLeadIn(exportSettings.lead_in)" in function(
        "applyWeaveSettings", "function restoreWeaveSettings"
    )
    restore = function("settingsSnapshotFromRestore", "function exportWithoutFlowing")
    assert "...(saved.lead_in ? { lead_in: saved.lead_in } : {})" in restore
    # A print file is a record: one with no ring does not inherit this session's.
    assert "lead_in: _ring" in function("exportWithoutFlowing", "// `everything`")
    listener = WEAVE[WEAVE.index('["#weaveStartStyle", "#weaveLeadInLaps"') :]
    listener = listener[: listener.index("});\n    });")]
    assert 'scheduleModulation("settle")' in listener
    assert "invalidateSlice" not in listener and "uploadMesh" not in listener


def test_the_draw_page_carries_the_choice_and_old_projects_still_open() -> None:
    assert '"start_charge_e", "lead_in", "reproducible"' in APP
    assert "...(drawLeadInValue() ? { lead_in: drawLeadInValue() } : {})," in APP
    assert "...(job.lead_in ? { lead_in: job.lead_in } : {})" in APP
    assert "setDrawLeadIn(job.lead_in);" in APP
    # Read, never written back: a held entry and a fresh one are compared as
    # they stand, so reading an older job must not add the entry to it.
    normalize = APP[APP.index("function normalizeDrawSettings") :]
    normalize = normalize[: normalize.index("function hasDrawJobKeys")]
    assert "lead_in" not in normalize
    check = APP[APP.index("function hasDrawJobKeys") :]
    check = check[: check.index("function validDrawSettings")]
    assert 'sameKeys("lead_in" in job ? job : { ...job, lead_in: null }, DRAW_JOB_KEYS)' in check
    assert "&& hasDrawJobKeys(snapshot.job)" in APP
