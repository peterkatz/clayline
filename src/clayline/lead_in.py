"""A ring of clay laid around the piece before its first line.

Asked for by Pete on 2026-11-29: the ram takes a while to bring the tube up to
working pressure, so the first lines of a piece come out thin or broken.  A
start charge pushed on one spot over the bed centre (the profile's own start
block) fills the tube but lays no line; a ring laid on the bed around the
piece, outside it, lets the pressure build on clay that is thrown away, so the
piece itself starts at full flow.

ONE RULE, Pete's, given the same day: **the ring is laid only where it can run
straight into the piece as one unbroken line.**  The ram then never stops
between the ring and the piece, which is the whole point of a lead-in.  A piece
that does not start on its outside edge — a floor that begins in its middle, a
wall behind a support base — would need the nozzle to cross to it, and either
way of crossing is wrong: with the ram stopped the pressure sags and arrives
low at the piece's first line, and with it pushing a line of clay is laid
under the first layer.  So such a piece gets no ring at all: it starts from the
pile at the bed centre exactly as it did before, and the job says so.

Asked again on 2026-12-03 for the ring on a cup with three bottom layers, and
then on every piece with three: in Mesh Mode a ring now starts a base of three
bottom layers or more on the rim (``build_form_move_stream(rim_start=True)``),
the first layer going in and coming back out after its wall turn, or off its
wall where the base is laid one layer at a time, wherever that floor proves
its cover (its seam may leave the slivers the two floors above close over)
and both its steps are printed; elsewhere it starts in its middle and the
ring is left out as before.  Where the base was started on its rim and the
ring is left out after all, the job is built again from the middle, so it is
still exactly the pile job.

The ring stands clear of the piece all the way round and leaves it from the
point with a clear straight run to where the piece starts: clear at the
run-in's centre and at its full coil width.

Every motion that belongs to the lead-in carries ``role == LEAD_IN_ROLE``.  The
mark is per motion, not per line, because an unbroken ring shares its line with
the piece (in Vase mode, with the whole wall): anything that sets the lead-in
aside must set aside motions, never the line.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any

from shapely.geometry import LinearRing, LineString, MultiPoint, Point
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from clayline.models import Move, MoveKind, MoveStream, Profile, deposition_run_key

LEAD_IN_ROLE = "lead_in"
DEFAULT_LAPS = 2
DEFAULT_CLEARANCE_MM = 15.0
MAX_LAPS = 10
MAX_CLEARANCE_MM = 100.0

# The run-in may lie over the coil it joins and over no other clay.  It has to
# reach half a coil into that coil to meet its centreline, and a little more
# when it meets the line at a slant.  Any OTHER coil laid beside the start
# stands at least half a coil off it, so its clay begins a whole coil width
# from the start along the run-in: a run-in that passes through less than this
# much clay-to-be, all of it at the start, has touched the start's coil alone.
_JOIN_REACH_BEADS = 0.9
# The run-in is a coil wide, so its sides are held clear as well as its centre.
# Within this many coil widths of the start it is merging with the clay of the
# line it joins; further out its sides may lie on no clay at all.
_AT_THE_START_BEADS = 1.5
# The run-in's last half coil, round end and all, IS the join: it lies where
# the first line's own start lies, whatever else is laid there afterwards (the
# far end of a loop closing on its start, a line that crosses the start).
# Clay under it is not counted, whoever's it is.  Without this the answer
# turned on how two round ends drawn about the same point happen to be faceted.
_JOIN_BEADS = 0.5
_JOIN_SLACK_MM = 0.01
_SIDE_TOUCH_MM2 = 1e-6
# Where the nearest point of the ring has no clear run, the ring may leave from
# another: every half coil along the innermost lap is tried, nearest first, out
# to run-ins this many times the shortest.
_EXIT_STEP_BEADS = 0.5
_EXIT_REACH = 3.0
# The distance asked for is clay to clay: from the edge of the piece's low clay
# to the near edge of the ring's innermost lap.  This is the closest the ring
# is ever pulled in to fit the bed, in coil widths; a request closer than that
# is kept as asked and never pulled in further.
_LEAST_CLEARANCE_BEADS = 1.0
_PULL_IN_STEPS = 8
_DEPOSITING = frozenset({MoveKind.PRINT, MoveKind.CARRY})


class LeadInError(ValueError):
    """Raised when a lead-in request is not one the ring can be laid from."""


@dataclass(frozen=True, slots=True)
class LeadInRing:
    """What the potter asked for: how many laps, and how far out from the piece."""

    laps: int = DEFAULT_LAPS
    clearance_mm: float = DEFAULT_CLEARANCE_MM

    def __post_init__(self) -> None:
        if isinstance(self.laps, bool) or not isinstance(self.laps, int):
            raise LeadInError("lead-in laps must be a whole number")
        if not 1 <= self.laps <= MAX_LAPS:
            raise LeadInError(f"lead-in laps must be between 1 and {MAX_LAPS}")
        if isinstance(self.clearance_mm, bool) or not isinstance(self.clearance_mm, (int, float)):
            raise LeadInError("lead-in distance must be a number")
        if not math.isfinite(self.clearance_mm) or not 0 < self.clearance_mm <= MAX_CLEARANCE_MM:
            raise LeadInError(
                f"lead-in distance must be more than 0 and at most {MAX_CLEARANCE_MM:g} mm"
            )


@dataclass(frozen=True, slots=True)
class LaidLeadIn:
    """The stream with its ring in front, and what became of the request.

    A ring that is laid always runs into the piece's first line unbroken.
    """

    stream: MoveStream
    # False when the ring could not be laid at all; the stream is then the one
    # handed in, untouched, and ``note`` says why.
    laid: bool
    laps: int = 0
    clearance_mm: float = 0.0
    # Plain words for the potter when the ring is not exactly what was asked
    # for: pulled in, fewer laps, or left out.  ``None`` when it is.
    note: str | None = None


def parse_lead_in(value: Any) -> LeadInRing | None:
    """Read a lead-in request from a payload: ``None``/``False`` means the pile."""

    if value is None or value is False:
        return None
    if isinstance(value, LeadInRing):
        return value
    if value is True:
        return LeadInRing()
    if not isinstance(value, dict):
        raise LeadInError("lead_in must be an object with laps and clearance_mm")
    unknown = set(value) - {"laps", "clearance_mm"}
    if unknown:
        raise LeadInError(f"lead_in has unknown keys: {', '.join(sorted(unknown))}")
    laps = value.get("laps", DEFAULT_LAPS)
    clearance = value.get("clearance_mm", DEFAULT_CLEARANCE_MM)
    if isinstance(laps, float) and laps.is_integer():
        laps = int(laps)
    return LeadInRing(laps=laps, clearance_mm=clearance)


def lead_in_start(stream: MoveStream) -> tuple[float, float] | None:
    """Where a stream's lead-in ring begins, or ``None`` when it has none.

    The start charge is pushed above this point instead of over the bed centre,
    so the pile lands outside the piece too.
    """

    for move in stream.moves:
        if move.kind is MoveKind.MARKER:
            continue
        if (
            move.kind is MoveKind.PRINT
            and move.role == LEAD_IN_ROLE
            and move.x is not None
            and move.y is not None
        ):
            return (float(move.x), float(move.y))
        return None
    return None


_PILE = "This job starts as it would with Pile at centre."


def lay_lead_in(
    stream: MoveStream,
    profile: Profile,
    ring: LeadInRing | None,
    *,
    bead_width: float,
    layer_height: float,
    may_join: bool = True,
    coast_mm: float = 0.0,
    draped: bool = False,
) -> LaidLeadIn:
    """Put the ring in front of ``stream``; ``ring=None`` hands it back untouched.

    The ring is laid only where it runs into the piece's first line unbroken.
    Everywhere else the stream comes back untouched with a note saying why,
    and the job starts from the pile.

    ``may_join=False`` says the piece's first line cannot take a ring at all:
    a job whose line starts are reinforced to make up for their own ramp, which
    a ring joined to the first of them would move the ramp away from.

    ``coast_mm`` is how far before its end every line of this job stops being
    pushed (the end-early length; none where the clay is kept flowing).  The
    ring and the piece's first line are one line, so a first line shorter than
    this would have the push stop inside the run-in.

    ``draped=True`` says the job is a draped thread, carried and let fall
    rather than laid on the bed: the ring is not used with one.
    """

    if ring is None:
        return LaidLeadIn(stream=stream, laid=False)
    moves = stream.moves
    first_index = next(
        (index for index, move in enumerate(moves) if move.kind is not MoveKind.MARKER), None
    )
    if first_index is None:
        return LaidLeadIn(stream=stream, laid=False)

    def left_out(why: str) -> LaidLeadIn:
        return LaidLeadIn(
            stream=stream, laid=False, note=f"The lead-in ring is left out: {why} {_PILE}"
        )

    if draped:
        return left_out("it is not used with a draped thread.")
    first = moves[first_index]
    first_line = _first_line(moves, first_index, coast_mm) if first.kind is MoveKind.PRINT else None
    if first_line is None or first.x is None or first.y is None or first.z is None:
        # A first line that is one dot would leave the ring to cross to the
        # line after it.
        return left_out(
            "this job does not start as a line laid on the bed, so the ring cannot run "
            "straight into it."
        )
    goes_on, long_enough = first_line
    if not may_join:
        return left_out(
            "with Protect the thread on, every line begins with its own reinforced start, "
            "so the ring cannot run straight into the piece."
        )
    if not long_enough:
        return left_out(
            "the first line of this job is too short to take it: the clay would stop "
            "before the ring reached the piece."
        )
    start = (float(first.x), float(first.y))
    z0 = float(first.z)
    runs = _low_runs(moves, z0, layer_height)
    lines = [line for _, line in runs]
    pattern = _ordinary_line(moves, z0, layer_height) or first
    points = [point for line in lines for point in line] or [start]

    def clay(some: list[list[tuple[float, float]]]) -> Any:
        return unary_union(
            [
                (LineString(line) if len(line) > 1 else Point(line[0])).buffer(bead_width / 2.0)
                for line in some
            ]
            or [Point(start).buffer(bead_width / 2.0)]
        )

    footprint = clay(lines)
    # The clay the ring joins: the same line AND the same kind of clay as the
    # piece's first point, and the one stretch the piece begins with, whatever
    # that is.  In Mesh Mode a whole piece is one line, supports and all, so
    # the line alone would count a curtain standing at the wall's start as the
    # wall's own clay; and where the first stretch is itself a support's, the
    # other supports on that line still are not the start's own.
    joined = (deposition_run_key(first), first.role)
    begins = (deposition_run_key(first), goes_on.role)
    own = clay(
        [
            line
            for key, line in runs
            if key == joined or (key == begins and math.dist(line[0], start) <= 1e-9)
        ]
    )
    # Samples a hair off a straight edge would each put a corner in the ring.
    hull = MultiPoint(points).convex_hull.simplify(0.05).buffer(bead_width / 2.0)

    fitted = _fit(hull, profile, ring, bead_width)
    if fitted is None:
        return left_out("it does not fit on the bed around this piece.")
    laps, clearance = fitted
    loops = _laps(hull, laps, clearance, bead_width)
    leaves_at = _exit_point(loops[-1], start, footprint, own, bead_width)
    if leaves_at is None:
        return left_out(
            "this piece does not start on its outside edge, so the ring cannot run "
            "straight into it."
        )
    path = _ring_path(loops, leaves_at)
    # One line with the piece: the same identity as its first move, so nothing
    # stops or restarts where the ring hands over.
    lead = [
        replace(
            pattern,
            kind=MoveKind.PRINT,
            page_index=first.page_index,
            layer_index=first.layer_index,
            stroke_id=first.stroke_id,
            metadata=_ring_metadata(first.metadata),
            x=x,
            y=y,
            z=z0,
            e=None,
            role=LEAD_IN_ROLE,
            support_id=None,
            comment="lead-in ring",
        )
        for x, y in path
    ]
    lead.append(replace(lead[-1], x=start[0], y=start[1], comment="lead-in run-in"))
    return LaidLeadIn(
        stream=replace(stream, moves=(*moves[:first_index], *lead, *moves[first_index:])),
        laid=True,
        laps=laps,
        clearance_mm=clearance,
        note=_fit_note(ring, laps, clearance),
    )


def _ordinary_line(moves: tuple[Move, ...], z0: float, layer_height: float) -> Move | None:
    """The move that says how an ordinary low line of this piece is laid.

    The ring takes its flow, its feed and whatever else rides on the move from
    here, NOT from the piece's first stretch: that stretch may be laid slow
    and deep, as a support root is.  Of the
    piece's own low lines (supports set aside), it is the one at the middle
    flow by length, so a few fat or lean stretches do not decide it.
    """

    ceiling = z0 + layer_height - 1e-9
    own: list[tuple[float, float, Move]] = []
    any_role: list[tuple[float, float, Move]] = []
    run: tuple[Any, ...] | None = None
    x = y = z = None
    for move in moves:
        before = (x, y, z)
        x = move.x if move.x is not None else x
        y = move.y if move.y is not None else y
        z = move.z if move.z is not None else z
        if move.kind is not MoveKind.PRINT or move.role == LEAD_IN_ROLE or None in (x, y, z):
            run = None
            continue
        key = deposition_run_key(move)
        if key != run:
            run = key
            continue
        if None in before or z >= ceiling or before[2] >= ceiling:  # type: ignore[operator]
            continue
        length = math.dist((before[0], before[1]), (x, y))  # type: ignore[arg-type]
        if length <= 1e-9:
            continue
        entry = (move.flow_multiplier, length, move)
        any_role.append(entry)
        if move.role is None:
            own.append(entry)
    stretches = own or any_role
    if not stretches:
        return None
    middle = _middle_flow(stretches)
    if _laid_again(middle):
        # A stretch the line goes back over is laid at half clay and twice
        # the speed: the ring copies a stretch laid once (Pete, 2026-12-06).
        once = [entry for entry in stretches if not _laid_again(entry[2])]
        if once:
            return _middle_flow(once)
    return middle


def _middle_flow(stretches: list[tuple[float, float, Move]]) -> Move:
    ordered = sorted(stretches, key=lambda entry: entry[0])
    half = sum(length for _, length, _ in ordered) / 2.0
    walked = 0.0
    for _, length, move in ordered:
        walked += length
        if walked >= half:
            return move
    return ordered[-1][2]


def _laid_again(move: Move) -> bool:
    return any(
        key == "times_laid" and isinstance(value, int) and value > 1 for key, value in move.metadata
    )


def _exit_point(
    inner_lap: LinearRing,
    start: tuple[float, float],
    footprint: Any,
    own: Any,
    bead_width: float,
) -> tuple[float, float] | None:
    """Where the ring leaves for the piece: the nearest point with a clear run.

    The nearest point of the innermost lap is tried first.  A start that sits
    a little way into a hollow of the outline (a tooth either side of it) has
    no clear run from there and may have one at a slant, so the lap is then
    walked for the shortest run-in that is clear.  ``None`` when there is
    none: the piece does not start on its outside edge.

    ``own`` is the low clay of the line the ring joins.  Near the start the
    run-in merges with that line and no other: a second line that begins
    beside the start is not the start's own clay, however close it lies.
    """

    if _depth(start, footprint) > _JOIN_REACH_BEADS * bead_width + 1e-6:
        # Buried deeper than any run-in may reach through clay: a floor that
        # begins in its middle.  No point of the lap can be clear, so none is
        # tried.
        return None
    near = Point(start).buffer(_AT_THE_START_BEADS * bead_width)
    away = footprint.difference(own.intersection(near))
    nearest = inner_lap.interpolate(inner_lap.project(Point(start)))
    nearest_point = (round(float(nearest.x), 6), round(float(nearest.y), 6))
    if _joins(nearest_point, start, footprint, away, bead_width):
        return nearest_point
    farthest = _EXIT_REACH * math.dist(nearest_point, start)
    steps = max(8, math.ceil(inner_lap.length / (_EXIT_STEP_BEADS * bead_width)))
    candidates = []
    for step in range(steps):
        point = inner_lap.interpolate(step * inner_lap.length / steps)
        candidate = (round(float(point.x), 6), round(float(point.y), 6))
        distance = math.dist(candidate, start)
        if distance <= farthest:
            candidates.append((distance, candidate))
    for _, candidate in sorted(candidates):
        if _joins(candidate, start, footprint, away, bead_width):
            return candidate
    return None


def _joins(
    ring_end: tuple[float, float],
    start: tuple[float, float],
    footprint: Any,
    away: Any,
    bead_width: float,
) -> bool:
    """Whether a straight run-in touches nothing but the coil it joins.

    ``away`` is the piece's low clay that is not the joined line's own clay at
    the start.  The run-in's centre may pass over clay only in its last
    stretch, at the start; its sides, a coil wide, may lie on ``away`` only in
    the join itself, its last half coil.
    """

    if math.dist(ring_end, start) <= 1e-9:
        return True
    reach = _JOIN_REACH_BEADS * bead_width
    run_in = LineString([ring_end, start])
    if run_in.intersection(footprint).length > reach:
        return False
    beyond = run_in.difference(Point(start).buffer(reach + 1e-6))
    if beyond.intersection(footprint).length > 1e-6:
        return False
    # The join: the last half coil, square across at its back, and the round
    # end about the start.  (A round end at the back as well would reach a
    # whole coil out along the centre and hide a line ending on the start.)
    half = bead_width / 2.0 + _JOIN_SLACK_MM
    join_from = run_in.interpolate(max(0.0, run_in.length - _JOIN_BEADS * bead_width))
    join = (
        LineString([(join_from.x, join_from.y), start])
        .buffer(half, cap_style="flat")
        .union(Point(start).buffer(half))
    )
    on_other_clay = run_in.buffer(bead_width / 2.0).intersection(away.difference(join))
    return on_other_clay.area <= _SIDE_TOUCH_MM2


# Marks that say where on a Vase-mode wall a point sits (which turn, which
# sample).  The ring is laid on that wall's line and is no turn of it.
_WALL_TURN_MARKS = frozenset({"zblend_revolution", "zblend_sample"})


def _ring_metadata(metadata: tuple[tuple[str, object], ...]) -> tuple[tuple[str, object], ...]:
    """What rides on a ring move: the first move's line and page, not its place on the wall."""

    return tuple(item for item in metadata if item[0] not in _WALL_TURN_MARKS)


def _first_line(
    moves: tuple[Move, ...], first_index: int, coast_mm: float
) -> tuple[Move, bool] | None:
    """The move that lays the job's first clay, and whether its line is long enough.

    The ring runs into that line.  ``None`` when the line lays nothing after
    its start (a line that is one dot): the nozzle would then cross from the
    ring to the next line.  Long enough means longer than ``coast_mm``: the
    last ``coast_mm`` of every line is laid with the push already stopped, and
    on a shorter first line that stop would fall inside the ring's run-in.
    """

    first = moves[first_index]
    if first.x is None or first.y is None:
        return None
    key = deposition_run_key(first)
    here = (float(first.x), float(first.y))
    laying: Move | None = None
    length = 0.0
    for move in moves[first_index + 1 :]:
        if move.kind is MoveKind.MARKER:
            continue
        if move.kind is not MoveKind.PRINT or deposition_run_key(move) != key:
            break
        if move.x is None or move.y is None:
            continue
        there = (float(move.x), float(move.y))
        step = math.dist(here, there)
        if laying is None and step > 1e-6:
            laying = move
        length += step
        here = there
        if laying is not None and length > coast_mm + 1e-6:
            return laying, True
    return None if laying is None else (laying, False)


def _depth(start: tuple[float, float], footprint: Any) -> float:
    """How far ``start`` lies inside the outer edge of the clay it is part of.

    A run-in comes from outside everything, so it passes through at least this
    much clay on its way to the start.
    """

    point = Point(start)
    pieces = getattr(footprint, "geoms", [footprint])
    for piece in pieces:
        exterior = getattr(piece, "exterior", None)
        if exterior is not None and piece.buffer(1e-9).covers(point):
            return float(exterior.distance(point))
    return 0.0


def _low_lines(
    moves: tuple[Move, ...], z0: float, layer_height: float
) -> list[list[tuple[float, float]]]:
    """Every stretch of clay low enough to stand beside the ring."""

    return [line for _, line in _low_runs(moves, z0, layer_height)]


def _low_runs(
    moves: tuple[Move, ...], z0: float, layer_height: float
) -> list[tuple[tuple[Any, ...], list[tuple[float, float]]]]:
    """Every stretch of clay low enough to stand beside the ring, with whose it is.

    The ring is one coil lying on the bed at ``z0``.  Clay laid less than a
    layer above it reaches down to its height, so it counts: the first layer,
    and the first climbing turn of a Vase-mode wall.  Each stretch comes with
    the identity of the line it belongs to and the role of the clay (the
    piece's own, or a support's), and a line is cut where its role changes.
    """

    ceiling = z0 + layer_height - 1e-9
    lines: list[tuple[tuple[Any, ...], list[tuple[float, float]]]] = []
    current: list[tuple[float, float]] | None = None
    run: tuple[Any, ...] | None = None
    role: str | None = None
    x = y = z = None
    for move in moves:
        before = (x, y, z)
        x = move.x if move.x is not None else x
        y = move.y if move.y is not None else y
        z = move.z if move.z is not None else z
        if (
            x is None
            or y is None
            or z is None
            or move.kind not in _DEPOSITING
            or move.role == LEAD_IN_ROLE
        ):
            current = None
            run = None
            continue
        here = (float(x), float(y))
        key = deposition_run_key(move)
        if move.kind is MoveKind.PRINT and key != run:
            # A line's own first move is where the nozzle stands as it begins:
            # it lays nothing on the way there.
            run = key
            role = move.role
            current = [here] if z < ceiling else None
            if current is not None:
                lines.append(((key, role), current))
            continue
        if z < ceiling and before[2] is not None and before[2] < ceiling:
            if current is None or move.role != role:
                current = [(float(before[0]), float(before[1]))]  # type: ignore[arg-type]
                lines.append(((key, move.role), current))
            role = move.role
            current.append(here)
        else:
            current = None
    return lines


def _fit(
    hull: Any, profile: Profile, ring: LeadInRing, bead_width: float
) -> tuple[int, float] | None:
    """The laps and distance nearest the request that stay on the bed.

    The ring is pulled in toward the piece first; only when it still does not
    fit at its closest is a lap given up.
    """

    least = min(ring.clearance_mm, _LEAST_CLEARANCE_BEADS * bead_width)
    distances = [
        ring.clearance_mm + (least - ring.clearance_mm) * step / _PULL_IN_STEPS
        for step in range(_PULL_IN_STEPS + 1)
    ]
    bounds = profile.work_bounds
    for laps in range(ring.laps, 0, -1):
        for distance in distances:
            # The very lap that would be laid, not a rougher drawing of it: a
            # ring that fits by a hair must not put one point off the bed.
            min_x, min_y, max_x, max_y = _lap(
                hull, _lap_offset(distance, laps, 0, bead_width)
            ).bounds
            if (
                min_x >= bounds.min_x
                and max_x <= bounds.max_x
                and min_y >= bounds.min_y
                and max_y <= bounds.max_y
            ):
                return laps, distance
    return None


def _lap_offset(clearance: float, laps: int, lap: int, bead_width: float) -> float:
    """How far lap ``lap``'s centreline stands from the edge of the piece's clay.

    Lap 0 is the outermost and is laid first.  The innermost lap's near edge
    is ``clearance`` from the piece, so its centreline is half a coil further.
    """

    return clearance + bead_width / 2.0 + (laps - 1 - lap) * bead_width


def _fit_note(ring: LeadInRing, laps: int, clearance: float) -> str | None:
    pulled_in = clearance < ring.clearance_mm - 1e-9
    fewer = laps < ring.laps
    if not pulled_in and not fewer:
        return None
    parts = []
    if pulled_in:
        parts.append(f"pulled in to {_mm(clearance)} mm from the piece")
    if fewer:
        parts.append(f"laid as {laps} lap{'s' if laps != 1 else ''}")
    return f"The lead-in ring was {' and '.join(parts)} to fit on the bed."


def _mm(distance: float) -> str:
    """A distance for the potter: whole where it is whole, else to a tenth."""

    return f"{distance:.1f}".removesuffix(".0")


def _lap(hull: Any, offset: float) -> LinearRing:
    """One lap: the outline of the piece's low clay, ``offset`` further out."""

    return LinearRing(orient(hull.buffer(offset, quad_segs=24).simplify(0.02)).exterior)


def _laps(hull: Any, laps: int, clearance: float, bead_width: float) -> list[LinearRing]:
    """The ring's laps, outermost first, each a coil width further in."""

    return [_lap(hull, _lap_offset(clearance, laps, lap, bead_width)) for lap in range(laps)]


def _ring_path(
    loops: list[LinearRing], leaves_at: tuple[float, float]
) -> list[tuple[float, float]]:
    """The laps as one line, outermost first, ending where the ring leaves for the piece.

    Every lap closes on itself and steps in to the next beside its own seam.
    The seams line up on ``leaves_at``, a point of the innermost lap, so the
    ring ends there.
    """

    path: list[tuple[float, float]] = []
    for loop in loops:
        for x, y in _from_nearest(loop, leaves_at):
            # Held to the six decimals a print file writes, so the start block
            # that pushes the charge over the ring's first point and the ring
            # itself name exactly the same place.
            point = (round(x, 6), round(y, 6))
            if not path or math.dist(path[-1], point) > 1e-6:
                path.append(point)
    return path


def _from_nearest(loop: LinearRing, target: tuple[float, float]) -> list[tuple[float, float]]:
    """``loop`` once round, starting and ending at its point nearest ``target``."""

    coords = [(float(x), float(y)) for x, y in loop.coords][:-1]
    along = loop.project(Point(target))
    seam = loop.interpolate(along)
    seam_point = (float(seam.x), float(seam.y))
    walked = 0.0
    cut = len(coords) - 1
    for index in range(len(coords)):
        following = coords[(index + 1) % len(coords)]
        walked += math.dist(coords[index], following)
        if walked >= along - 1e-12:
            cut = index
            break
    ordered = [*coords[cut + 1 :], *coords[: cut + 1]]
    return [seam_point, *ordered, seam_point]


__all__ = [
    "DEFAULT_CLEARANCE_MM",
    "DEFAULT_LAPS",
    "LEAD_IN_ROLE",
    "LaidLeadIn",
    "LeadInError",
    "LeadInRing",
    "lay_lead_in",
    "lead_in_start",
    "parse_lead_in",
]
