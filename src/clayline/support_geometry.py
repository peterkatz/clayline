"""External support routes attached to the final sculpture wall.

The base and every curtain are part of the wall's own line: each leaves the
wall, or the base, at one point and comes back to that point, laying clay all
the way. Nothing here lifts the nozzle, crosses, or starts a new stroke.
The preexisting wall, floor, artwork, and continuous Z edges stay in order.
"""

from __future__ import annotations

import contextlib
import math
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise

import numpy as np
import shapely
from shapely.geometry import LineString, Polygon
from shapely.geometry import Point as ShapelyPoint
from shapely.ops import substring

from clayline.models import (
    JobSettings,
    Move,
    MoveKind,
    MoveStream,
    Profile,
    Severity,
    deposition_run_key,
)
from clayline.support_analysis import (
    CURTAIN_BRIDGE_BEADS,
    MAX_SUPPORT_FILL,
    SupportTarget,
)
from clayline.support_models import CurtainPlacement, SupportSettings
from clayline.support_patterns import SupportArtwork
from clayline.support_profile import bearing_envelope
from clayline.support_route_clearance import SupportRouteClearance
from clayline.support_route_scoring import SupportRouteScorer
from clayline.weave_models import FormWarning, FormWarningCode, Pattern, Ring, SlicedForm
from clayline.weave_stack import tip_radius_mm
from clayline.work_cancel import check_cancelled

_EPS = 1e-7
# Match the full analyzer's motion budget, including the original sculpture.
_MAX_SUPPORT_POINTS = 400_000
_WALL_COMMENTS = frozenset(
    (
        "weave wall",
        "weave profile wall",
        "weave z-blend wall",
        "weave profile z-blend wall",
        "weave top-follow wall",
        "weave level rim",
        "weave crown",
    )
)


# How far a curtain's outer end may step out past its own course below, in
# bead widths per layer. What the automatic curtains used at the default 40%.
CURTAIN_EDGE_STEP_BEADS = 0.24
# How soon a curtain's two lines part after leaving the wall, in bead widths.
# They part early so the wall above, which stands a little further out than
# this course's start, has clay under its full width there, not a single line.
CURTAIN_ROOT_SPREAD_BEADS = 0.75
# How many courses in a row may stand upright before a stretch of lean is over.
CURTAIN_LEAN_GAP_COURSES = 3
# Why a curtain the standing check kept objecting to is left out altogether.
_WOULD_NOT_STAND = "it would not stand"


class SupportRoutingError(ValueError):
    """No support route was proven for the selected placement and settings."""


@dataclass(frozen=True, slots=True)
class _Course:
    ring: Ring
    original: LineString
    wall: LineString
    outline: Polygon
    indices: tuple[int, ...]
    xy: np.ndarray
    z: np.ndarray
    flow: np.ndarray


@dataclass(frozen=True, slots=True)
class _Route:
    moves: tuple[Move, ...]
    line: LineString
    attachable: range = range(0)


@dataclass(frozen=True, slots=True)
class _FootRouteParameters:
    pitch_beads: float
    minimum_flow: float
    rounding_beads: float
    gate_beads: float = 0.68
    edge_margin: float = 0.05
    preserve_lower_contact: bool = False
    wall_bearing_margin: float | None = None


# Start with economical lanes. The dense route also fits each course to
# earlier clay and to the wall that prints afterward; a full-flow alternative
# retains the wider gate for shapes that need it.
_FOOT_ROUTE_PARAMETERS = (
    _FootRouteParameters(pitch_beads=0.70, minimum_flow=0.70, rounding_beads=0.35),
    _FootRouteParameters(pitch_beads=0.65, minimum_flow=0.70, rounding_beads=0.35),
    _FootRouteParameters(pitch_beads=0.70, minimum_flow=0.80, rounding_beads=0.70),
    _FootRouteParameters(pitch_beads=0.62, minimum_flow=0.80, rounding_beads=0.35),
    _FootRouteParameters(
        pitch_beads=0.50,
        minimum_flow=1.00,
        rounding_beads=0.35,
        gate_beads=0.50,
        edge_margin=0.15,
        preserve_lower_contact=True,
        wall_bearing_margin=0.05,
    ),
    _FootRouteParameters(pitch_beads=0.62, minimum_flow=1.00, rounding_beads=0.35),
)
FOOT_ROUTE_VARIANT_COUNT = len(_FOOT_ROUTE_PARAMETERS)


def foot_lane_spacing(pattern: Pattern, bead: float) -> float:
    """How far apart two side-by-side support lanes sit: a floor's ring spacing."""
    return bead * (1.0 - pattern.settings.overlap_fraction)


def route_supports(
    stream: MoveStream,
    sliced: SlicedForm,
    pattern: Pattern,
    profile: Profile,
    settings: SupportSettings,
    *,
    foot_variant: int = 0,
    reference_stream: MoveStream | None = None,
    flow_multiplier: float = 1.0,
    curtain_stops: Mapping[str, float] | None = None,
    base_may_stop: bool = False,
) -> MoveStream:
    """Insert the base and the curtains in the exact deposition stream, as part of its one line.

    ``curtain_stops`` ends a named curtain below that height (mm); the final
    check uses it to end a curtain below clay it found nothing under.
    ``base_may_stop`` ends the base below a layer it cannot be laid on, and
    says so, where otherwise that layer would refuse the whole job. It is the
    last thing tried, after every other way of laying the base.
    """
    curtain_stops = curtain_stops or {}
    placements = _placements(settings)
    if not settings.enabled or not (settings.foot.enabled or placements):
        return stream
    if any(sum(not ring.is_hole for ring in layer.rings) > 1 for layer in sliced.layers):
        from clayline.support_split_routing import route_split_supports

        return route_split_supports(
            stream,
            sliced,
            pattern,
            profile,
            settings,
            foot_variant=foot_variant,
            reference_stream=reference_stream,
            flow_multiplier=flow_multiplier,
            curtain_stops=curtain_stops,
            base_may_stop=base_may_stop,
        )
    _require_continuous(stream)
    courses = _wall_courses(stream, sliced)
    reference_stream = reference_stream or stream
    reference_courses = _wall_courses(reference_stream, sliced)
    if len(reference_courses) != len(courses):
        raise SupportRoutingError("The support profile does not match the sculpture's courses.")
    wall_paths = [tuple(stream.moves[index] for index in course.indices) for course in courses]
    source_starts = [0, *(course.indices[-1] for course in courses[:-1])]
    source_paths = [
        stream.moves[start : course.indices[-1] + 1]
        for start, course in zip(source_starts, courses, strict=True)
    ]
    source_tops = [
        max((move.z for move in path if move.z is not None), default=-math.inf)
        for path in source_paths
    ]
    artwork = SupportArtwork(sliced, pattern)
    bead = sliced.bead_width
    foot_parameters = _FOOT_ROUTE_PARAMETERS[foot_variant]
    widths = _foot_widths(
        reference_courses,
        settings,
        bead,
        foot_parameters,
        lane=foot_lane_spacing(pattern, bead),
    )
    curtains = []
    for placement, fraction in placements:
        check_cancelled()
        lane = foot_lane_spacing(pattern, bead)
        stations, direction, reach, thickness = _curtain_placement(
            placement,
            fraction,
            courses,
            sliced,
            profile,
            settings,
            reference_courses=reference_courses,
        )
        if bool(widths) and widths[0] > _EPS:
            # Whether it must move off the base's opening is judged at full
            # height, the same way the targets judge it; then it is placed
            # again, whole, where it stands, and its height judged there.
            probe = (
                replace(placement, top_height_mm=courses[-1].ring.z)
                if _automatic_repeated_height(placement, settings)
                else placement
            )

            def full_height(at: float, probe: CurtainPlacement = probe) -> tuple[list[int], float]:
                laid, _, _, laid_thickness = _curtain_placement(
                    probe,
                    at,
                    courses,
                    sliced,
                    profile,
                    settings,
                    reference_courses=reference_courses,
                )
                return laid, laid_thickness

            probe_stations, probe_thickness = stations, thickness
            if probe is not placement:
                with contextlib.suppress(SupportRoutingError):
                    probe_stations, probe_thickness = full_height(fraction)
            moved = _clear_fraction(
                placement,
                settings,
                probe_stations,
                probe_thickness,
                courses,
                reference_courses,
                bead,
                lane,
                math.radians(sliced.rotation_deg),
                full_height,
            )
            if moved is not None:
                # Where it cannot be placed there, it stays where it was put.
                with contextlib.suppress(SupportRoutingError):
                    stations, direction, reach, thickness = _curtain_placement(
                        placement,
                        moved,
                        courses,
                        sliced,
                        profile,
                        settings,
                        reference_courses=reference_courses,
                    )
        if not stations:
            continue
        # A curtain's two lanes sit a ring spacing apart, never closer: the
        # lane coming back is laid beside the one going out, not on it. Nor
        # farther than touching: the stretch of wall between the two roots is
        # left to them, and lanes more than a bead apart would leave it bare.
        thickness = _curtain_thickness(thickness, bead, lane)
        curtains.append((placement, (stations, direction, reach, thickness)))
    # A curtain is part of the wall's own line: out along the curtain, round
    # its end, back beside the outgoing line, and on along the wall. It hangs
    # from the wall (or from the base where the base is) on every course and
    # stands on its own course below. Nothing is laid round the piece for it,
    # and the nozzle never leaves the clay to reach it.
    stopped: list[FormWarning] = []
    additions: dict[int, list[Move]] = defaultdict(list)
    existing: dict[int, list[LineString]] = defaultdict(list)
    feet: dict[int, tuple[int, _Route]] = {}
    foot_tops: dict[int, float] = {}
    wall_tops = [float(np.max(course.z)) for course in courses]
    web_insertions: dict[tuple[int, int], list[Move]] = defaultdict(list)
    # The stretch of line a curtain's two roots stand in for is not laid again.
    stream_skips: set[int] = set()
    foot_skips: dict[int, set[int]] = defaultdict(set)
    spacing = max(0.1, min(sliced.sample_spacing, bead / 4.0))
    # Plain annuli retain every simplified contour vertex. Subdividing their
    # straight stretches at the sculpture's artwork resolution multiplies
    # contact and nozzle checks without adding shape detail. Half a bead is
    # enough for the undecorated base; artwork and curtain turns stay finer.
    foot_spacing = (
        spacing
        if settings.style.bases_apply_weaves or settings.style.bases_apply_images
        else max(spacing, bead / 2.0)
    )
    for course_index, (course, width) in enumerate(zip(courses, widths, strict=True)):
        check_cancelled()
        if width <= _EPS:
            continue
        anchor_index = course.indices[0]
        anchor = stream.moves[anchor_index]
        lower_foot = None
        if foot_parameters.preserve_lower_contact and course_index - 1 in feet:
            previous_index, previous_route = feet[course_index - 1]
            previous_moves = [stream.moves[previous_index], *previous_route.moves]
            previous_points = np.asarray([(move.x, move.y, move.z) for move in previous_moves])
            lower_foot = np.stack((previous_points[:-1], previous_points[1:]), axis=1)
        foot_bearing = None
        # Even an undecorated base follows the actual sculpture outline at
        # its attachment. A weave there can leave a local gap below a plain
        # base, so every upper course needs actual previous-clay contact.
        if course_index:
            # Helical courses overlap in height. A low point on this turn
            # can rest on a high point two turns earlier; retain every
            # already printed course that reaches its possible contact band.
            bearing_min = min(course.ring.z, float(np.min(course.z)), anchor.z) - (
                1.25 * sliced.layer_height
            )
            foot_lower_paths = []
            for earlier in range(course_index):
                if wall_tops[earlier] >= bearing_min - _EPS:
                    foot_lower_paths.append(wall_paths[earlier])
                if earlier in feet and foot_tops[earlier] >= bearing_min - _EPS:
                    old_anchor, old_route = feet[earlier]
                    foot_lower_paths.append((stream.moves[old_anchor], *old_route.moves))
            foot_bearing = SupportRouteScorer(
                foot_lower_paths,
                bead_width=bead,
                layer_height=sliced.layer_height,
                first_layer_height=sliced.first_layer_height,
                max_stations=150_000,
            )
        try:
            route = _foot_route(
                course,
                anchor,
                width,
                artwork,
                settings,
                profile,
                foot_spacing,
                footing_scale=None,
                parameters=foot_parameters,
                soften_footing=bool(curtains),
                limit_footing_descent=bool(curtains),
                lower_segments=lower_foot,
                bearing=foot_bearing,
                # Curtains stand on the outer ring: sample it as finely as the
                # wall, so each curtain leaves it at its own place, not at the
                # nearest of points half a bead apart.
                outer_spacing=spacing if curtains else None,
            )
        except SupportRoutingError as error:
            if not base_may_stop or course_index == 0:
                raise SupportRoutingError(f"Layer {course_index + 1}: {error}") from error
            # The base ends here. What is below it is whole and standing.
            stopped.append(
                FormWarning(
                    code=FormWarningCode.SUPPORT_STOPPED,
                    severity=Severity.WARNING,
                    message=(
                        f"The base stops at {courses[course_index - 1].ring.z:.0f} mm. {error}"
                    ),
                )
            )
            break
        feet[course_index] = anchor_index, route
        foot_tops[course_index] = max(anchor.z, *(move.z for move in route.moves))
        existing[course_index].append(route.line)

    foot_paths = {
        index: (stream.moves[anchor_index], *route.moves)
        for index, (anchor_index, route) in feet.items()
    }
    web_paths: dict[int, list[tuple[Move, ...]]] = defaultdict(list)
    decorated = settings.style.curtains_apply_weaves or settings.style.curtains_apply_images
    bridge = CURTAIN_BRIDGE_BEADS * bead
    for placement, (stations, direction, reach, thickness) in curtains:
        check_cancelled()
        # External curtains follow the unweaved profile. Their lower edge
        # grows only enough to carry the selected exterior overhang.
        roots = []
        reference_course = courses[len(stations) - 1]
        reference = reference_course.xy[stations[-1]]
        # A curtain leaves the line at one point and comes back to it one
        # ring spacing further along; the line between is the curtain's own
        # two roots. It never comes back onto the clay it left from.
        jump = thickness - bead
        for course_index, (course, station) in enumerate(zip(courses, stations, strict=False)):
            anchor_index = course.indices[station]
            anchor = stream.moves[anchor_index]
            foot_index = None
            if course_index in feet:
                anchor_index, foot = feet[course_index]
                # The outer ring as laid, which is never closer than a bead.
                outer = float(
                    _foot_ring_offsets(
                        widths[course_index], bead, foot_lane_spacing(pattern, bead)
                    )[-1]
                )
                desired = _xy(anchor) + outer * direction
                foot_index = min(
                    foot.attachable, key=lambda i: np.linalg.norm(_xy(foot.moves[i]) - desired)
                )
                aligned = _foot_curtain_anchor(
                    foot, _xy(anchor), direction, bead, reference=reference
                )
                if aligned is not None:
                    foot_index = aligned
                host = np.asarray([_xy(move) for move in foot.moves])
                last = foot.attachable.stop - 1
                # Centred on its place whichever way the line runs: leave half
                # a ring spacing before it and come back half a spacing after.
                foot_index = max(foot.attachable.start, _step_back(host, foot_index, jump / 2.0, 0))
                rejoin = _rejoin(host, foot_index, jump, last)
                while rejoin is None and foot_index > foot.attachable.start:
                    foot_index -= 1
                    rejoin = _rejoin(host, foot_index, jump, last)
                anchor = foot.moves[foot_index]
            else:
                first, last = course.indices[0], course.indices[-1]
                host = np.asarray([_xy(move) for move in stream.moves[first : last + 1]])
                anchor_index = first + _step_back(host, anchor_index - first, jump / 2.0, 0)
                rejoin = _rejoin(host, anchor_index - first, jump, len(host) - 1)
                while rejoin is None and anchor_index > first:
                    anchor_index -= 1
                    rejoin = _rejoin(host, anchor_index - first, jump, len(host) - 1)
                anchor = stream.moves[anchor_index]
                if rejoin is not None:
                    rejoin = (first + rejoin[0], rejoin[1])
            roots.append((anchor_index, foot_index, anchor, station, rejoin))
        axis_origin = _xy(roots[-1][2])
        perpendicular = np.array((-direction[1], direction[0]))
        root_radii = np.array(
            [float((_xy(root) - axis_origin) @ direction) for _, _, root, _, _ in roots]
        )
        # A curtain's outer end may lean out past its own course below by
        # this much a layer. It is the curtain's own clay standing on itself,
        # so it does not move with the allowable overhang: that number says
        # how much of the piece gets a curtain, not how square the curtain is.
        edge_step = CURTAIN_EDGE_STEP_BEADS * bead
        tips = bearing_envelope(root_radii + reach, edge_step)
        follows_radial_contour = (
            not pattern.settings.z_blend
            and _angular_curtain(placement, settings)
            and placement.direction_deg is None
        )
        tip_laterals = None
        if follows_radial_contour:
            # Radials share the placed form's base axis. Their extent follows
            # the overhang profile; the axis does not drift with each slice's
            # centroid or move to the final attachment of a leaning vessel.
            radial_origin = _radial_origin(reference_courses)
            tip_laterals = np.full(len(roots), (radial_origin - axis_origin) @ perpendicular)
        previous_web_path = None
        previous_z = None
        for course_index, (anchor_index, foot_index, anchor, station, rejoin) in enumerate(roots):
            check_cancelled()
            course = courses[course_index]
            root_xy = _xy(anchor)
            # The end of this course comes from the contour's local bearing
            # envelope, not the largest radius anywhere on the sculpture.
            forward = tips[course_index] - float((root_xy - axis_origin) @ direction)
            lateral = (
                float(tip_laterals[course_index] - (root_xy - axis_origin) @ perpendicular)
                if tip_laterals is not None
                else float((axis_origin - root_xy) @ perpendicular)
            )
            footing = feet[course_index][1].line if foot_index is not None else None
            # Where the wall changes from flat layers to its climbing turn, and
            # where a curtain leaves the top of the base, this course sits more
            # than one layer above the course below. It is laid with enough
            # clay to fill down to it.
            # The first course fills down to the bed the same way where the
            # wall climbs straight off it.
            assert anchor.z is not None
            first_course = previous_z is None
            rise = (
                anchor.z / sliced.first_layer_height
                if first_course
                else (anchor.z - previous_z) / sliced.layer_height
            )
            # Above the first course a little slack is the bead's own give.
            # On the bed there is none: anything higher than a first layer
            # is filled, and nothing higher than the most a course can fill.
            fill = rise if rise > (1.0 + 1e-6 if first_course else 1.02) else 1.0
            most = MAX_SUPPORT_FILL if first_course else MAX_SUPPORT_FILL + 0.02
            cutoff = anchor.z + min(0.15, 0.1 * sliced.layer_height)
            prior_paths = [
                source_paths[index] for index in range(course_index) if source_tops[index] > cutoff
            ]
            prior_paths.extend(
                path
                for index, path in foot_paths.items()
                if index < course_index and foot_tops[index] > cutoff
            )
            prior_paths.extend(
                path for index, paths in web_paths.items() if index < course_index for path in paths
            )
            prior_paths.append(stream.moves[source_starts[course_index] : anchor_index + 1])
            if rejoin is None:
                stopped.append(
                    _curtain_stopped(
                        placement, course_index, courses, "there is no room on the line beside it"
                    )
                )
                break
            rejoin_at, rejoin_xy = rejoin
            onward = rejoin_xy - root_xy
            onward = onward / max(float(np.linalg.norm(onward)), _EPS)
            if foot_index is None:
                resumed = replace(
                    stream.moves[rejoin_at - 1], x=float(rejoin_xy[0]), y=float(rejoin_xy[1])
                )
                following_paths = [(resumed, *stream.moves[rejoin_at : course.indices[-1] + 1])]
            else:
                following_paths = [stream.moves[anchor_index : course.indices[-1] + 1]]
            if foot_index is not None:
                foot_anchor, current_foot = feet[course_index]
                prior_paths.append(
                    (stream.moves[foot_anchor], *current_foot.moves[: foot_index + 1])
                )
                resumed = replace(
                    current_foot.moves[rejoin_at - 1],
                    x=float(rejoin_xy[0]),
                    y=float(rejoin_xy[1]),
                )
                following_paths.append((resumed, *current_foot.moves[rejoin_at:]))
                for (index, at), inserted in web_insertions.items():
                    if index == course_index:
                        path = (current_foot.moves[at], *inserted)
                        (prior_paths if at <= foot_index else following_paths).append(path)
            else:
                for at in course.indices:
                    if at in additions:
                        path = (stream.moves[at], *additions[at])
                        (prior_paths if at <= anchor_index else following_paths).append(path)
            clearance = SupportRouteClearance(
                prior_paths,
                following_paths,
                bead_width=bead,
                layer_height=sliced.layer_height,
                nozzle_clearance_mm=pattern.settings.nozzle_clearance_mm,
                flow_multiplier=flow_multiplier,
                minimum_nozzle_z=anchor.z,
            )
            # What this course can stand on: its own course below, and the
            # wall and base of the two courses below it.
            beneath = []
            if previous_web_path:
                beneath.append(previous_web_path)
            for lower_index in (course_index - 1, course_index - 2):
                if lower_index >= 0:
                    beneath.append(wall_paths[lower_index])
                    if lower_index in foot_paths:
                        beneath.append(foot_paths[lower_index])
            standing = SupportRouteScorer(
                beneath,
                bead_width=bead,
                layer_height=sliced.layer_height,
                first_layer_height=sliced.first_layer_height,
                flow_multiplier=flow_multiplier,
                deep=fill > 1.0,
                first_course=first_course,
            )
            route = None
            reason = "the nozzle has no clear way out from the wall there"
            stop = curtain_stops.get(placement.id)
            if stop is not None and anchor.z > stop - 0.25 * sliced.layer_height:
                # ``stop`` is the height of the clay that would not stand:
                # that course goes, the one below it stays.
                reason = (
                    _WOULD_NOT_STAND
                    if stop <= 0.0 or course_index == 0
                    else "the clay above that would have nothing under it"
                )
            elif fill > most:
                reason = "it would start too far above the clay below it"
            else:
                # A woven or pictured curtain is eased toward plain where its
                # pattern would carry it off the course below.
                for gain in (1.0, 0.6, 0.25, 0.0) if decorated else (1.0,):
                    try:
                        candidate = _clear_curtain_route(
                            course,
                            anchor,
                            station,
                            direction,
                            forward,
                            lateral,
                            thickness,
                            artwork,
                            settings,
                            profile,
                            spacing,
                            placement.id,
                            existing[course_index],
                            footing=footing,
                            lateral_blend_mm=2.25 * bead if follows_radial_contour else None,
                            clearance=clearance,
                            artwork_gain=gain,
                            fill=min(fill, MAX_SUPPORT_FILL),
                            onward=onward,
                        )
                    except SupportRoutingError:
                        continue
                    if standing.longest_gap((anchor, *candidate.moves)) <= bridge + _EPS:
                        route = candidate
                        break
                    reason = "the clay above that would have nothing under it"
            if route is None:
                # The curtain ends here. Everything below it is whole and
                # standing; nothing is refused.
                stopped.append(_curtain_stopped(placement, course_index, courses, reason))
                break
            existing[course_index].append(route.line)
            previous_web_path = (anchor, *route.moves)
            previous_z = anchor.z
            web_paths[course_index].append(previous_web_path)
            if foot_index is None:
                additions[anchor_index].extend(route.moves)
                stream_skips.update(range(anchor_index + 1, rejoin_at))
            else:
                web_insertions[course_index, foot_index].extend(route.moves)
                foot_skips[course_index].update(range(foot_index + 1, rejoin_at))
    for course_index, (anchor_index, foot) in feet.items():
        joined = []
        skipped = foot_skips.get(course_index, set())
        for point_index, move in enumerate(foot.moves):
            if point_index in skipped:
                continue
            joined.append(move)
            joined.extend(web_insertions.get((course_index, point_index), ()))
        additions[anchor_index].extend(joined)
    if len(stream.moves) + sum(map(len, additions.values())) > _MAX_SUPPORT_POINTS:
        raise SupportRoutingError(
            "The piece and its supports are too large to lay together. Use fewer supports."
        )
    moves = []
    for index, move in enumerate(stream.moves):
        if index not in stream_skips:
            moves.append(move)
        moves.extend(additions.get(index, ()))
    # Path warnings carry a page; the same adapter every other Weave warning
    # rides gives these theirs.
    from clayline.form_stack import _adapt_warning

    return replace(
        stream,
        moves=tuple(moves),
        warnings=(*stream.warnings, *(_adapt_warning(item, sliced) for item in stopped)),
    )


def _curtain_stopped(
    placement: CurtainPlacement, course_index: int, courses: tuple[_Course, ...], reason: str
) -> FormWarning:
    """Say in a potter's words where a curtain ends short, and why."""
    label = _curtain_label(placement)
    if reason == _WOULD_NOT_STAND:
        message = f"{label} was left out: {reason}."
    elif course_index == 0:
        message = f"{label} could not be started on the bed: {reason}."
    else:
        height = courses[course_index - 1].ring.z
        message = f"{label} stops at {height:.0f} mm: {reason}."
    return FormWarning(
        code=FormWarningCode.SUPPORT_STOPPED, severity=Severity.WARNING, message=message
    )


def _curtain_label(placement: CurtainPlacement | str) -> str:
    """The name the page gives a support: "The base", "Curtain 2", "Local support 1"."""
    identifier = placement if isinstance(placement, str) else placement.id
    if identifier == "foot":
        return "The base"
    kind, _, number = identifier.partition("-")
    name = "Curtain" if kind == "repeated" else "Local support"
    return f"{name} {number}" if number else name


def curtain_guides(
    stream: MoveStream, sliced: SlicedForm, profile: Profile, settings: SupportSettings
) -> list[dict[str, object]]:
    """Describe requested curtain positions independently of route validity."""
    placements = _placements(settings) if settings.enabled else []
    if not placements:
        return []
    try:
        courses = _wall_courses(stream, sliced)
    except SupportRoutingError:
        return []
    guides = []
    for placement, fraction in placements:
        try:
            stations, direction, reach, _ = _curtain_placement(
                placement, fraction, courses, sliced, profile, settings
            )
        except SupportRoutingError:
            continue
        if not stations:
            continue
        courses_to_show = np.unique(
            np.linspace(0, len(stations) - 1, min(8, len(stations)), dtype=int)
        )
        sections = []
        for index in courses_to_show:
            course = courses[index]
            root = course.xy[stations[index]]
            z = float(course.z[stations[index]])
            tip = root + reach * direction
            sections.append(
                [[float(root[0]), float(root[1]), z], [float(tip[0]), float(tip[1]), z]]
            )
        guides.append({"id": placement.id, "sections": sections})
    return guides


def curtain_targets(
    stream: MoveStream,
    sliced: SlicedForm,
    profile: Profile,
    settings: SupportSettings,
    *,
    pattern: Pattern | None = None,
    actual_stream: MoveStream | None = None,
) -> tuple[SupportTarget, ...]:
    """Keep each requested wall target independent of generated route fallbacks.

    With ``pattern`` given, a curtain the base's opening moves along the wall
    answers for the place it is moved to, by the same move the route makes
    (judged on ``actual_stream``, the decorated wall the route lays curtains
    on, when given): it is placed again, whole, at that place.
    """

    if any(sum(not ring.is_hole for ring in layer.rings) > 1 for layer in sliced.layers):
        from clayline.support_split_routing import split_curtain_targets

        return split_curtain_targets(stream, sliced, profile, settings, pattern=pattern)
    courses = _wall_courses(stream, sliced)
    bead = sliced.bead_width
    lane = None if pattern is None else foot_lane_spacing(pattern, bead)
    actual_courses = None
    base_laid = False
    if lane is not None and settings.foot.enabled:
        widths = _foot_widths(courses, settings, bead, _FOOT_ROUTE_PARAMETERS[0], lane=lane)
        base_laid = bool(widths) and widths[0] > _EPS
        if base_laid and actual_stream is not None:
            actual_courses = _wall_courses(actual_stream, sliced)
            if len(actual_courses) != len(courses):
                actual_courses = None
    targets = []
    for placement, fraction in _placements(settings):
        automatic = _automatic_repeated_height(placement, settings)
        # Discover every requested exterior need before routing; a route
        # cannot hide a missed higher exterior overhang by ending early.
        target_placement = (
            replace(placement, top_height_mm=courses[-1].ring.z) if automatic else placement
        )
        stations, _, _, thickness = _curtain_placement(
            target_placement, fraction, courses, sliced, profile, settings
        )
        if lane is not None and base_laid and stations:
            # Judged on the wall the route lays the curtain on, where given
            # and where the curtain can be placed on it; else on the plain one.
            wall, laid, laid_thickness = courses, stations, thickness
            if actual_courses is not None:
                with contextlib.suppress(SupportRoutingError):
                    laid, _, _, laid_thickness = _curtain_placement(
                        target_placement,
                        fraction,
                        actual_courses,
                        sliced,
                        profile,
                        settings,
                        reference_courses=courses,
                    )
                    wall = actual_courses

            def full_height(
                at: float, target_placement: CurtainPlacement = target_placement, wall=wall
            ) -> tuple[list[int], float]:
                laid, _, _, laid_thickness = _curtain_placement(
                    target_placement,
                    at,
                    wall,
                    sliced,
                    profile,
                    settings,
                    reference_courses=courses if wall is not courses else None,
                )
                return laid, laid_thickness

            moved = _clear_fraction(
                placement,
                settings,
                laid,
                laid_thickness,
                wall,
                courses,
                bead,
                lane,
                math.radians(sliced.rotation_deg),
                full_height,
            )
            if moved is not None:
                # As the route does: where it cannot be placed there, it stays.
                with contextlib.suppress(SupportRoutingError):
                    stations, _, _, _ = _curtain_placement(
                        target_placement, moved, courses, sliced, profile, settings
                    )
        # An automatic curtain answers for the same stretch of lean it is
        # built under, no more: a lean further up the piece is shown as a
        # place that still leans out, not as this curtain falling short.
        needed = (
            set(
                _first_lean_stretch(
                    _external_curtain_needs(courses, stations, bead, settings.curtain_threshold)
                )
            )
            if automatic
            else set(range(len(stations)))
        )
        if not needed:
            continue
        targets.append(
            SupportTarget(
                support_id=placement.id,
                sections=tuple(
                    (
                        course.ring.provenance.layer_index,
                        float(point.x),
                        float(point.y),
                        course.ring.z,
                    )
                    for index, (course, station) in enumerate(zip(courses, stations, strict=False))
                    if index in needed
                    for point in (
                        course.original.interpolate(
                            course.original.project(ShapelyPoint(course.xy[station]))
                        ),
                    )
                ),
                radius_mm=bead / 2,
                automatic=automatic,
            )
        )
    return tuple(targets)


def _automatic_repeated_height(placement: CurtainPlacement, settings: SupportSettings) -> bool:
    return (
        placement.origin == "repeated"
        and (placement.anchor is None or placement.anchor.z_mm is None)
        and placement.top_height_mm is None
        and settings.repeated_curtains.top_height_mm is None
        and settings.repeated_curtains.extent_mode == "auto"
    )


def _angular_curtain(placement: CurtainPlacement, settings: SupportSettings) -> bool:
    anchor = placement.anchor
    return (
        placement.origin == "repeated"
        and settings.repeated_curtains.distribution == "angular"
        and (anchor is None or (anchor.fraction is None and anchor.x_mm is None))
    )


def _automatic_curtain_extent(
    courses: tuple[_Course, ...], stations: list[int], bead: float, threshold: float
) -> list[int]:
    """Stop where the lowest stretch of wall that leans out stops."""
    needed = _first_lean_stretch(_external_curtain_needs(courses, stations, bead, threshold))
    return stations[: needed[-1] + 1] if needed else []


def _first_lean_stretch(needed: list[int]) -> list[int]:
    """The lowest unbroken stretch of courses that lean out past the limit.

    2026-11-13: a curtain is only for support. It carries the stretch of
    wall that leans and ends where that stretch ends; it does not climb wall
    that stands upright to reach another lean further up. That higher lean
    is still shown, and a local support can be placed under it. A stretch
    carries on through a few upright courses, so one level layer in the
    middle of a flare does not cut the curtain short.
    """
    stretch: list[int] = []
    for index in needed:
        if stretch and index - stretch[-1] > CURTAIN_LEAN_GAP_COURSES + 1:
            break
        stretch.append(index)
    return stretch


def _external_curtain_needs(
    courses: tuple[_Course, ...], stations: list[int], bead: float, threshold: float
) -> list[int]:
    """Locate outward needs; an inward taper is not an external support target."""
    needed = []
    for index in range(1, len(stations)):
        check_cancelled()
        course = courses[index]
        # The print phase locates the selected attachment, but its demand
        # comes only from the source cross-section. Neither helical blending,
        # weave displacement, image relief nor flow changes this estimate.
        selected = course.xy[stations[index]]
        points = course.ring.points
        count = len(points) - int(course.ring.closed)
        station = int(np.argmin(np.linalg.norm(points[:count] - selected, axis=1)))
        samples = sorted({(station + offset) % count for offset in range(-2, 3)})
        lower_outline = Polygon(courses[index - 1].ring.points)
        if not lower_outline.is_valid:
            lower_outline = lower_outline.buffer(0)
        outside = shapely.distance(shapely.points(points[samples]), lower_outline)
        if float(np.max(outside)) > threshold * bead + _EPS:
            needed.append(index)
    return needed


def _foot_curtain_anchor(
    route: _Route,
    wall: np.ndarray,
    direction: np.ndarray,
    bead: float,
    *,
    reference: np.ndarray | None = None,
) -> int | None:
    # Find the last clay lane facing out along the web. The closest point to
    # an offset wall sample can land in a scallop behind a later arc.
    lateral_axis = np.array((-direction[1], direction[0]))
    candidates = []
    for index in route.attachable:
        delta = _xy(route.moves[index]) - wall
        advance = float(delta @ direction)
        offset = abs(
            float(
                (_xy(route.moves[index]) - (wall if reference is None else reference))
                @ lateral_axis
            )
        )
        if advance > 0 and offset <= 0.4 * bead:
            candidates.append((advance - offset, index))
    return max(candidates, default=(0.0, None))[1]


def _placements(settings: SupportSettings) -> list[tuple[CurtainPlacement, float]]:
    repeat = settings.repeated_curtains
    overrides = {p.id: p for p in settings.placements if p.origin == "repeated"}
    result = []
    if repeat.enabled:
        for index in range(repeat.count):
            identifier = f"repeated-{index + 1}"
            placement = overrides.get(identifier, CurtainPlacement(identifier, "repeated"))
            if placement.enabled:
                result.append((placement, (repeat.offset + index / repeat.count) % 1.0))
    result.extend((p, 0.0) for p in settings.placements if p.origin == "local" and p.enabled)
    return result


def _require_continuous(stream: MoveStream) -> None:
    active = [index for index, move in enumerate(stream.moves) if move.kind == MoveKind.PRINT]
    if not active:
        raise SupportRoutingError("Supports need a printed sculpture wall.")
    run = deposition_run_key(stream.moves[active[0]])
    for move in stream.moves[active[0] : active[-1] + 1]:
        if move.kind != MoveKind.PRINT or deposition_run_key(move) != run:
            # Say where: "between parts of it" read as a piece in two parts
            # to Pete on a mug that is one piece all the way up (2026-12-01).
            raise SupportRoutingError(
                "Supports hang off a piece laid as one unbroken line, and this job "
                f"lifts the nozzle on layer {move.layer_index + 1}, so supports cannot be "
                "added to it."
            )


def _wall_courses(stream: MoveStream, sliced: SlicedForm) -> tuple[_Course, ...]:
    by_layer: dict[int, list[int]] = defaultdict(list)
    for index, move in enumerate(stream.moves):
        if move.kind == MoveKind.PRINT and move.comment in _WALL_COMMENTS:
            by_layer[move.layer_index].append(index)
    # A tilted mesh can finish below the last scheduled slice plane. Empty
    # trailing slices contain no wall to support; keep all actual wall moves
    # and still reject gaps within the printed stack.
    last_layer = max(
        (layer.index for layer in sliced.layers if layer.rings or by_layer[layer.index]),
        default=-1,
    )
    courses = []
    for layer in sliced.layers:
        check_cancelled()
        if layer.index > last_layer:
            break
        outer = tuple(ring for ring in layer.rings if not ring.is_hole)
        indices = tuple(by_layer[layer.index])
        # An open Vase rim may contribute only the final endpoint of the
        # preceding revolution. There is no new course at that point.
        if len(indices) == 1 and layer.index == last_layer and courses:
            break
        if len(outer) != 1 or not outer[0].closed or len(indices) < 3:
            raise SupportRoutingError(
                f"Layer {layer.index + 1} needs a single closed outer wall to place supports."
            )
        ring = outer[0]
        xy = np.asarray([_xy(stream.moves[index]) for index in indices])
        original = LineString(ring.points)
        outline = Polygon(xy)
        if not outline.is_valid or outline.area <= _EPS:
            # Vase ramps need a seam closure for an XY envelope. A short
            # chord can cross its own start when the next turn is wider.
            repaired = outline.buffer(0.0)
            if isinstance(repaired, Polygon) and repaired.area > _EPS:
                outline = repaired
            else:
                outline = Polygon(ring.points)
        if not outline.is_valid or outline.area <= _EPS:
            raise SupportRoutingError(f"Layer {layer.index + 1} has an invalid support boundary.")
        z = np.asarray([stream.moves[index].z for index in indices], dtype=float)
        flow = np.asarray([stream.moves[index].flow_multiplier for index in indices], dtype=float)
        courses.append(_Course(ring, original, LineString(xy), outline, indices, xy, z, flow))
    if not courses:
        raise SupportRoutingError("Supports need a printed sculpture wall.")
    return tuple(courses)


def _foot_widths(
    courses: tuple[_Course, ...],
    settings: SupportSettings,
    bead: float,
    parameters: _FootRouteParameters,
    *,
    maximum_height_mm: float | None = None,
    lane: float | None = None,
) -> list[float]:
    """How far out from the wall line the base reaches on each layer.

    With ``lane`` (the ring spacing) given, an automatic base also ends below
    the first layer whose rings could not stand within Base allowable
    overhang of the base below. Its outer ring sits on the width itself
    (:func:`_foot_ring_offsets`), except where the base is narrower than one
    ring a bead out from the wall: that ring cannot come in closer without
    being laid into the wall.
    """
    foot = settings.foot
    widths = [0.0] * len(courses)
    if not foot.enabled:
        return widths
    minimum = 0.65 * bead
    pitch = parameters.pitch_beads * bead
    if foot.extent_mode == "manual":
        if foot.height_mm + _EPS < courses[0].ring.z:
            raise SupportRoutingError(
                "The base height set under Advanced is below the first layer."
            )
        if foot.extra_width_mm < minimum:
            raise SupportRoutingError(
                f"The base needs a width of at least {minimum:.2f} mm under Advanced."
            )
        for index, course in enumerate(courses):
            fraction = max(0.0, 1.0 - (course.ring.z - courses[0].ring.z) / foot.height_mm)
            if course.ring.z > foot.height_mm + _EPS or fraction <= 0:
                break
            width = foot.extra_width_mm * fraction
            if foot.outline == "stepped":
                width = min(foot.extra_width_mm, math.ceil(width / pitch) * pitch)
            widths[index] = max(minimum, width)
        return widths
    height = (
        _automatic_foot_height(courses, settings.base_threshold * bead)
        if maximum_height_mm is None
        else maximum_height_mm
    )
    allowed_shift = max(0.0, settings.base_threshold - parameters.edge_margin) * bead
    advances = [0.0] * len(courses)
    for index in range(len(courses) - 2, -1, -1):
        check_cancelled()
        lower = courses[index]
        if lower.ring.z > height + _EPS:
            continue
        upper = courses[index + 1]
        outside = np.asarray(
            shapely.distance(shapely.points(upper.ring.points), Polygon(lower.ring.points))
        )
        advance = float(outside.max())
        advances[index + 1] = advance
        upper = widths[index + 1]
        if lane is not None and upper > _EPS:
            # What this layer must carry is the ring the layer above lays,
            # and that ring is never closer than a bead to the wall.
            upper = float(_foot_ring_offsets(upper, bead, lane)[-1])
        requested = max(0.0, upper + advance - allowed_shift)
        if requested > _EPS:
            width = max(minimum, requested)
            if lane is not None:
                # Wide enough that this layer's rings, at their spacing, reach it.
                width = max(minimum, _foot_width_reaching(width, bead, lane))
            if foot.outline == "stepped":
                width = math.ceil(width / pitch) * pitch
            widths[index] = width
    # Carry every generated ring on its predecessor. Automatic extents use
    # the required envelope instead of silently clipping it at a manual width.
    for index in range(1, len(courses)):
        if widths[index] <= _EPS:
            continue
        bearing_limit = widths[index - 1] - advances[index] + allowed_shift
        width = min(widths[index], bearing_limit)
        if foot.outline == "stepped" and width < widths[index] - _EPS:
            width = math.floor(width / pitch) * pitch
        # A rounding hair must not drop a ring the limit allows.
        widths[index] = width if width >= minimum - 1e-9 else 0.0
    if lane is None:
        return widths
    # No ring of the base hangs further past the base below than Base
    # allowable overhang allows (tests pinned it; 0.14.4 let the outer ring
    # step out with the wall). Where the rings cannot stand, the base ends.
    allowed = settings.base_threshold * bead + 1e-6
    below = None
    for index, width in enumerate(widths):
        if width <= _EPS:
            below = None
            continue
        outer = float(_foot_ring_offsets(width, bead, lane)[-1])
        if below is not None and outer > below - advances[index] + allowed:
            for later in range(index, len(widths)):
                widths[later] = 0.0
            break
        below = outer
    return widths


def _foot_ring_offsets(width: float, bead: float, lane: float) -> np.ndarray:
    """Where the base's rings sit, out from the wall line, every one at full clay.

    The first ring sits a whole bead out, so the wall is laid beside it, not
    into it (Pete's first supports print, 15 Nov 2026, tore up where it was).
    Each ring after it sits between a floor's ring spacing and a bead out
    from the one before: never closer, so no ring is laid into the one beside
    it, and never farther, so they always touch. The outer ring sits on the
    base's width where those spacings can reach it, and otherwise as far out
    as they reach short of it, so the edge never stands further out than
    Base allowable overhang allows.
    """
    span = width - bead
    if span < lane - 1e-9:
        return np.array((bead,))
    gaps = max(1, math.ceil(span / bead - 1e-9))
    if gaps * lane > span + 1e-9:
        # No even spacing in reach: the rings sit a bead apart and stop short.
        gaps -= 1
        pitch = bead
    else:
        pitch = span / gaps
    return bead + pitch * np.arange(gaps + 1)


def _foot_width_reaching(outer: float, bead: float, lane: float) -> float:
    """The least base width whose outer ring reaches ``outer`` (see _foot_ring_offsets)."""
    span = outer - bead
    if span <= 1e-9:
        return min(outer, bead)
    gaps = math.floor(span / lane + 1e-9)
    if gaps < 1 or gaps * bead < span - 1e-9:
        # No even spacing lands on it: one ring more, each a spacing apart.
        return bead + (gaps + 1) * lane
    return outer


def _automatic_foot_height(courses: tuple[_Course, ...], allowed_shift: float) -> float:
    """End the basal foot after the first flaring silhouette settles.

    The source silhouette determines which low flare belongs to the foot;
    decoration farther up belongs to curtains. The actual decorated wall is
    still used when sizing every ring in that selected basal band.
    """
    last_weak = -1
    bearing_courses = 0
    for index in range(1, len(courses)):
        lower = Polygon(courses[index - 1].ring.points)
        outside = shapely.distance(shapely.points(courses[index].ring.points), lower)
        if float(np.max(outside)) > allowed_shift + _EPS:
            last_weak = index
            bearing_courses = 0
        else:
            bearing_courses += 1
            if bearing_courses >= 2:
                break
    return courses[last_weak].ring.z if last_weak >= 0 else -math.inf


def _foot_route(
    course: _Course,
    anchor: Move,
    width: float,
    artwork: SupportArtwork,
    settings: SupportSettings,
    profile: Profile,
    spacing: float,
    *,
    footing_scale: float | None,
    parameters: _FootRouteParameters,
    soften_footing: bool = False,
    limit_footing_descent: bool = False,
    lower_segments: np.ndarray | None = None,
    bearing: SupportRouteScorer | None = None,
    outer_spacing: float | None = None,
) -> _Route:
    bead = artwork.sliced.bead_width
    root = _xy(anchor)
    basis = course.outline
    if artwork.pattern.images or artwork.pattern.extra_weaves or artwork.pattern.settings.amplitude:
        rounding = bead * parameters.rounding_beads
        basis = basis.buffer(rounding).buffer(-rounding)
    if not isinstance(basis, Polygon) or not basis.is_valid:
        raise SupportRoutingError(
            "The form's outline folds over itself here, so the base cannot follow it."
        )
    _, normals = _wall_coordinates(course, root[None, :])
    outward = normals[0]
    # A weave can change the wall's tangent at its seam. Try the actual
    # exterior normal as well as the registered normal and bounded turns.
    tangent = course.xy[min(3, len(course.xy) - 1)] - root
    length = float(np.linalg.norm(tangent))
    actual = outward
    if length > _EPS:
        actual = np.array((-tangent[1], tangent[0])) / length
        if float(actual @ outward) < 0:
            actual = -actual
    directions = [outward, actual]
    for degrees in (-15, 15, -30, 30, -45, 45):
        angle = math.radians(degrees)
        rotation = np.array(
            ((math.cos(angle), -math.sin(angle)), (math.sin(angle), math.cos(angle)))
        )
        directions.append(outward @ rotation.T)
    first_error = None
    artwork_gains = (
        (1.0, 0.85, 0.7, 0.55, 0.4, 0.25, 0.1, 0.0)
        if settings.style.bases_apply_weaves or settings.style.bases_apply_images
        else (1.0,)
    )
    margins = [parameters.wall_bearing_margin]
    if bearing is not None and parameters.wall_bearing_margin is not None:
        # Move the innermost lane within the requested wall-bearing width
        # when the actual contour leaves a small contact gap. The base's
        # outside extent and all exact clearance/contact checks stay fixed.
        margins.extend(margin for margin in (0.025, 0.0, 0.10, 0.15) if margin not in margins)
    for margin in margins:
        candidate_parameters = replace(parameters, wall_bearing_margin=margin)
        tested = set()
        for try_other_angles in (False, True):
            for artwork_gain in artwork_gains:
                for direction_index, direction in enumerate(directions):
                    check_cancelled()
                    key = artwork_gain, direction_index
                    if key in tested:
                        continue
                    tested.add(key)
                    try:
                        route = _foot_route_at(
                            course,
                            anchor,
                            basis,
                            direction,
                            width,
                            artwork,
                            settings,
                            profile,
                            spacing,
                            footing_scale,
                            candidate_parameters,
                            soften_footing=soften_footing,
                            limit_footing_descent=limit_footing_descent,
                            lower_segments=lower_segments,
                            artwork_gain=artwork_gain,
                            outer_spacing=outer_spacing,
                        )
                        if bearing is None or bearing.score((anchor, *route.moves))[0] < 0.98:
                            return route
                        if first_error is None:
                            first_error = SupportRoutingError(
                                "The base would have nothing under part of it here. "
                                "Raise Base allowable overhang a little."
                            )
                        # Keep the intended departure and ease unsupported art
                        # first. If every gain fails, revisit all other angles.
                        if not try_other_angles:
                            break
                    except SupportRoutingError as error:
                        if first_error is None:
                            first_error = error
    assert first_error is not None
    raise first_error


def _foot_route_at(
    course: _Course,
    anchor: Move,
    basis: Polygon,
    outward: np.ndarray,
    width: float,
    artwork: SupportArtwork,
    settings: SupportSettings,
    profile: Profile,
    spacing: float,
    footing_scale: float | None,
    parameters: _FootRouteParameters,
    soften_footing: bool = False,
    limit_footing_descent: bool = False,
    lower_segments: np.ndarray | None = None,
    artwork_gain: float = 1.0,
    outer_spacing: float | None = None,
) -> _Route:
    bead = artwork.sliced.bead_width
    root = _xy(anchor)
    # No bead of the base is laid into clay already standing at its height
    # (Pete's first supports print, 15 Nov 2026, tore up where it was). The
    # wall turn prints after the base on its layer, so the first ring sits a
    # whole bead out from the wall's line: the two beads touch and the wall is
    # laid exactly as it is without a base. Each ring after it sits one Fill
    # overlap spacing out from the one before, as a floor's rings do.
    lane = foot_lane_spacing(artwork.pattern, bead)
    offsets = _foot_ring_offsets(width, bead, lane)
    count = len(offsets)
    # Ring count is not a printability limit: a wide, grounded base can
    # legitimately need more than 32 lanes. Bound work by the same point
    # budget as other supports, then check the actual route against the bed.
    if count * 3 > _MAX_SUPPORT_POINTS:
        raise SupportRoutingError("The base is too large to lay. Raise Base allowable overhang.")
    segments = [root[None, :]]
    first_lane_stop = 1
    attachable = range(0)
    width_limit = (
        course.outline.buffer(
            # Never clip the outer ring onto the one inside it.
            max(
                settings.foot.extra_width_mm if settings.foot.extent_mode == "manual" else width,
                float(offsets[-1]),
            ),
            quad_segs=4,
        )
        if parameters.rounding_beads > _FOOT_ROUTE_PARAMETERS[0].rounding_beads
        else None
    )
    for index, distance in enumerate(offsets):
        check_cancelled()
        offset = basis.buffer(float(distance), quad_segs=4)
        if width_limit is not None and not width_limit.covers(offset):
            offset = offset.intersection(width_limit)
        if not isinstance(offset, Polygon):
            raise SupportRoutingError("The base has no room to go round the piece here.")
        contour = offset.exterior
        # The way back to the wall runs out through the middle of this
        # opening. Each ring ends a full ring spacing either side of it, so
        # that bead passes the ring ends as one ring passes the next.
        half_gate = max(parameters.gate_beads * bead, lane)
        # Rings alternate direction, counted from the outer ring, so the
        # outer ring (the one curtains stand on) runs the same way on every
        # layer however many rings are inside it. A curtain comes back to it
        # ahead of where it left; were the ring to run the other way on the
        # next layer, that layer's curtain would stand to the other side.
        reverse = bool((count - 1 - index) % 2) != (footing_scale is not None)
        # The first ring starts a bead to the side of the way back, on
        # whichever side it is entered from, so the bead out from the wall and
        # the bead coming home meet only at the wall, the way two sides of a
        # corner do.
        wide = max(half_gate, bead) if index == 0 else None
        arc = _outer_arc(
            contour,
            root,
            outward,
            half_gate,
            outer_spacing if outer_spacing is not None and index == count - 1 else spacing,
            left_gate=None if reverse else wide,
            right_gate=wide if reverse else None,
        )
        if reverse:
            # Face a shaped skirt's high side on approach, so its slow
            # return follows the long contour down to the wall seam.
            arc = arc[::-1]
        if index == 0:
            # Only the half bead where the line leaves the wall is laid thin;
            # the rest of the way out to the first ring takes a whole bead, so
            # the same stretch on the layer above has full clay under it.
            segments.append(_near(root, arc[0], bead / 2.0)[None, :])
        if index == count - 1:
            size = sum(len(part) for part in segments)
            attachable = range(size - 1, size + len(arc) - 1)
        segments.append(arc)
        if sum(len(part) for part in segments) > _MAX_SUPPORT_POINTS:
            raise SupportRoutingError(
                "The base is too large to lay. Raise Base allowable overhang."
            )
        if index == 0:
            first_lane_stop += 1 + len(arc)
    # Fill the outer gate back to its middle, then return along the same
    # radial center at every course. This leaves a deposited spoke under
    # the next wall/foot junction even as the wall itself flares outward.
    midpoint = contour.interpolate(_gate_station(contour, root, outward, bead))
    gate = np.asarray(midpoint.coords)
    # Likewise only the last half bead home to the wall is laid thin.
    segments.extend((gate, _near(root, gate[-1], bead / 2.0)[None, :], root[None, :]))
    if footing_scale is not None:
        attachable = range(attachable.start, attachable.stop + 1)
    xy = np.concatenate(segments)
    # Put the annulus on the course schedule. The spiral wall's anchor can
    # differ from it, so the short root connection carries that difference.
    heights = np.full(len(xy), course.ring.z)
    assert anchor.z is not None
    heights[[0, -1]] = anchor.z
    # The two points half a bead from the wall sit part way between the
    # wall's height and the ring's, as far along as they are.
    for near, toward in ((1, 2), (len(xy) - 2, len(xy) - 3)):
        whole = float(np.linalg.norm(xy[toward] - root))
        if whole > _EPS:
            share = float(np.linalg.norm(xy[near] - root)) / whole
            heights[near] = anchor.z + share * (course.ring.z - anchor.z)
    if footing_scale is not None and footing_scale > 0:
        station = shapely.line_locate_point(course.wall, shapely.points(xy))
        along = np.r_[0, np.cumsum(np.linalg.norm(np.diff(course.xy, axis=0), axis=1))]
        rise = np.interp(station, along, course.z) - course.ring.z
        # Close the lobe at its original seam without a descending spoke.
        # The fade begins far enough away for the nozzle to descend gently.
        distance = np.linalg.norm(xy - root, axis=1)
        fade_width = 4.5 if soften_footing else 3.0
        fade = _smoothstep((distance - 1.65 * bead) / (fade_width * bead))
        heights += footing_scale * rise * fade
    # Rings a floor's spacing or more apart take a whole bead, as a floor's do.
    flow = np.ones(len(xy))
    if settings.style.bases_apply_weaves or settings.style.bases_apply_images:
        u, normals = _wall_coordinates(course, xy)
        displacement, effect_flow = artwork.evaluate(
            course.ring,
            parent_u=u,
            extension_mm=np.zeros_like(u),
            height=heights,
            weaves=settings.style.bases_apply_weaves,
            images=settings.style.bases_apply_images,
            web=False,
        )
        blend = _smoothstep(np.linalg.norm(xy - root, axis=1) / (1.5 * bead))
        amplitude = float(np.max(np.abs(displacement)))
        if amplitude > _EPS:
            # The inner annulus already follows the decorated wall. Reserve
            # its bead clearance before adding support artwork, so an inward
            # lobe cannot push the first ring back through the sculpture.
            # Outer rings recover the complete artwork in open space.
            clearance = np.asarray(shapely.distance(shapely.points(xy), course.outline))
            available = np.maximum(0.0, clearance - bead / 2.0)
            blend *= _smoothstep(available / (2.0 * amplitude))
        blend *= artwork_gain
        xy += displacement[:, None] * blend[:, None] * normals
        flow *= 1.0 + blend * (effect_flow - 1.0)
    # Height fitting cannot repair an invalid XY departure. Reject it before
    # building the large contact graph; the exact same line is emitted below.
    line = LineString(xy)
    if not line.is_simple or line.length <= _EPS:
        identifier = "foot"
        raise SupportRoutingError(f"{_curtain_label(identifier)} crosses its own return lane.")
    _check_crossing(line, [course.wall], root, bead, "foot")
    _check_exterior(line, course, root, bead, "foot")
    if footing_scale is not None and footing_scale > 0 and limit_footing_descent:
        if parameters.wall_bearing_margin is not None:
            # A ramped footing must still leave a lower shelf beneath the
            # future wall. Once the wall is a quarter-layer above the flat
            # course, cap the first lane inside that contact window. The
            # exact solver below propagates this small descent while keeping
            # the fixed root, nozzle clearance, and previous-course bearing.
            first_xy = xy[1:first_lane_stop]
            station = shapely.line_locate_point(course.wall, shapely.points(first_xy))
            along = np.r_[0, np.cumsum(np.linalg.norm(np.diff(course.xy, axis=0), axis=1))]
            wall_z = np.interp(station, along, course.z)
            minimum_drop = 0.25 * artwork.sliced.layer_height
            eligible = wall_z >= course.ring.z + minimum_drop
            first_z = heights[1:first_lane_stop]
            first_z[eligible] = np.minimum(
                first_z[eligible], wall_z[eligible] - minimum_drop - 0.001
            )
        _limit_footing_descent(
            xy,
            heights,
            bead,
            artwork.sliced.layer_height,
            spacing,
            following_xy=course.xy,
            following_z=course.z,
            allow_raise=not parameters.preserve_lower_contact,
            lower_segments=lower_segments,
        )
    # Moves take the mean of their two ends: thinning the root point thins
    # only the half bead out from the wall and the half bead back to it.
    flow[[0, -1]] *= 0.70
    route = _emit_route(
        anchor,
        xy,
        heights,
        flow,
        profile,
        bead,
        "support_foot",
        "foot",
        attachable=attachable,
    )
    return route


def _near(origin: np.ndarray, toward: np.ndarray, distance: float) -> np.ndarray:
    """The point ``distance`` from ``origin`` toward ``toward``, at most half way."""
    step = toward - origin
    length = float(np.linalg.norm(step))
    if length <= _EPS:
        return origin.copy()
    return origin + step * min(0.5, distance / length)


def _limit_footing_descent(
    xy: np.ndarray,
    z: np.ndarray,
    bead: float,
    layer_height: float,
    spacing: float,
    *,
    following_xy: np.ndarray,
    following_z: np.ndarray,
    lower_segments: np.ndarray | None = None,
    allow_raise: bool = True,
) -> None:
    """Fit a small, collision-free height adjustment around a closed footing.

    Long joins between annular lanes need segment bounds, not point-neighbor
    bounds based on sample spacing. Constrain both endpoints of each earlier
    segment against every nearby later segment, including the sculpture wall
    that resumes after the footing. The fixed root and the normal support-slope
    limit remain constraints. Two shortest-path closures give the smallest
    uniform adjustment that satisfies all the height inequalities.
    Bearing against previous courses is still checked on the final emitted path.
    """
    import heapq

    from clayline.support_spatial import distance_pairs

    segments = shapely.linestrings(np.stack((xy[:-1], xy[1:]), axis=1))
    tree = shapely.STRtree(segments)
    base_radius = bead / 2 + tip_radius_mm(bead)
    allowed_lead = min(0.15, 0.1 * layer_height) * 0.95
    rounding_margin = min(1e-4, spacing / 1_000.0)
    radius = base_radius + float(np.ptp(z)) + rounding_margin
    try:
        rows, neighbors, distances = distance_pairs(
            tree, segments, radius, forward_only=True, max_pairs=2_000_000
        )
    except ValueError as error:
        raise SupportRoutingError(
            "The base is too large to check here. Raise Base allowable overhang."
        ) from error
    limits = np.maximum(allowed_lead, distances - base_radius - rounding_margin)
    # An edge v -> u encodes z[u] <= z[v] + limit. Taking the minimum
    # elevation on the later segment bounds every interpolated nozzle point.
    # Each segment pair contributes four endpoint constraints. Build and
    # combine them in bulk: repeated Python dictionary updates dominate large
    # annuli despite representing the same sparse graph. Packed vertex pairs
    # retain the minimum of duplicate constraints, exactly as the old graph.
    size = len(z)
    sources = np.concatenate((neighbors, neighbors, neighbors + 1, neighbors + 1))
    destinations = np.concatenate((rows, rows + 1, rows, rows + 1))
    edge_limits = np.tile(limits, 4)
    indices = np.arange(size - 1)
    slope_limits = 0.95 * layer_height / bead * np.linalg.norm(np.diff(xy, axis=0), axis=1)
    sources = np.concatenate((sources, indices, indices + 1))
    destinations = np.concatenate((destinations, indices + 1, indices))
    edge_limits = np.concatenate((edge_limits, slope_limits, slope_limits))
    keep = sources != destinations
    packed = sources[keep] * size + destinations[keep]
    order = np.argsort(packed, kind="stable")
    packed = packed[order]
    unique = np.r_[0, np.flatnonzero(np.diff(packed)) + 1]
    edge_limits = np.minimum.reduceat(edge_limits[keep][order], unique)
    packed = packed[unique]
    destinations = packed % size
    sources = packed // size
    offsets = np.r_[0, np.cumsum(np.bincount(sources, minlength=size))]
    check_cancelled()

    wall = shapely.linestrings(np.stack((following_xy[:-1], following_xy[1:]), axis=1))
    wall_tree = shapely.STRtree(wall)
    feet, wall_segments, distances = distance_pairs(wall_tree, segments, radius)
    ceiling = np.full(len(z), np.inf)
    cap = np.minimum(following_z[wall_segments], following_z[wall_segments + 1]) + np.maximum(
        allowed_lead, distances - base_radius - rounding_margin
    )
    np.minimum.at(ceiling, feet, cap)
    np.minimum.at(ceiling, feet + 1, cap)
    original = z.copy()
    bearing_floor = np.full(len(z), -np.inf)
    if lower_segments is not None and len(lower_segments):
        lower_lines = shapely.linestrings(lower_segments[:, :, :2])
        lower_tree = shapely.STRtree(lower_lines)
        points, deposits, _ = distance_pairs(lower_tree, shapely.points(xy), bead / 2)
        starts = lower_segments[deposits, 0]
        vectors = lower_segments[deposits, 1] - starts
        lengths = np.einsum("ij,ij->i", vectors[:, :2], vectors[:, :2])
        fraction = np.clip(
            np.einsum("ij,ij->i", xy[points] - starts[:, :2], vectors[:, :2])
            / np.maximum(lengths, _EPS),
            0,
            1,
        )
        closest = starts + fraction[:, None] * vectors
        distances = np.linalg.norm(closest[:, :2] - xy[points], axis=1)
        eligible = closest[:, 2] <= original[points] - 0.25 * layer_height + _EPS
        # Pick a previously deposited surface actually underneath each point.
        # This keeps course-to-course smoothing from creating a tall gap or
        # flattening the new course into the one below it.
        order = np.lexsort((distances[eligible], points[eligible]))
        eligible_points = points[eligible][order]
        eligible_heights = closest[eligible, 2][order]
        if len(order):
            first = np.r_[True, np.diff(eligible_points) != 0]
            indices, lower_z = eligible_points[first], eligible_heights[first]
            ceiling[indices] = np.minimum(ceiling[indices], lower_z + 1.20 * layer_height)
            bearing_floor[indices] = lower_z + 0.30 * layer_height

    def closure(upper: np.ndarray) -> np.ndarray:
        values = upper.copy()
        # A node whose outgoing bounds already hold need not enter the
        # queue. If a predecessor later lowers it, the update below queues
        # it then. Most footing points never need any height correction.
        active = np.unique(sources[values[destinations] > values[sources] + edge_limits])
        queue = [(float(values[index]), int(index)) for index in active]
        heapq.heapify(queue)
        steps = 0
        while queue:
            if steps % 4096 == 0:
                check_cancelled()
            steps += 1
            value, index = heapq.heappop(queue)
            if value != values[index]:
                continue
            first, last = offsets[index : index + 2]
            adjacent = destinations[first:last]
            candidates = value + edge_limits[first:last]
            changed = candidates < values[adjacent]
            if np.any(changed):
                targets, updates = adjacent[changed], candidates[changed]
                values[targets] = updates
                for neighbor, candidate in zip(targets.tolist(), updates.tolist(), strict=True):
                    heapq.heappush(queue, (candidate, neighbor))
        return values

    # A shortest-path closure distributes over min and uniform offsets.
    # Thus closure(min(original + d, ceiling)) equals min(profile + d,
    # fixed). Solve the lower adjustment bound directly, without repeatedly
    # traversing this graph in a numeric search.
    profile = closure(original)
    ceiling[[0, -1]] = np.minimum(ceiling[[0, -1]], original[[0, -1]])
    fixed = closure(ceiling)
    adjustment = max(
        0.0,
        0.5 * float(np.max(original - profile)),
        float(np.max(original - fixed)),
        float(np.max(original[[0, -1]] - profile[[0, -1]])),
        float(np.max(bearing_floor - profile)),
    )
    if np.any(fixed < bearing_floor - _EPS):
        raise SupportRoutingError(
            "The base cannot come back to the wall here without leaving clay unsupported."
        )
    result = np.minimum(profile + adjustment if allow_raise else profile, fixed)
    if np.any(result < bearing_floor - _EPS):
        raise SupportRoutingError(
            "The base cannot come back to the wall here without leaving clay unsupported."
        )
    if np.any(np.abs(result[[0, -1]] - original[[0, -1]]) > _EPS):
        raise SupportRoutingError("The base has no clear way back to the wall here.")
    z[:] = result


def _outer_arc(
    contour: LineString,
    root: np.ndarray,
    outward: np.ndarray,
    half_gate: float,
    spacing: float,
    left_gate: float | None = None,
    right_gate: float | None = None,
) -> np.ndarray:
    # Keep the openings on fixed rays through every nested contour. Taking
    # the nearest points on independent rings can put their gates on opposite
    # sides of a scallop, causing the return to cross the outgoing spiral.
    length = contour.length
    if length <= 4 * half_gate:
        raise SupportRoutingError("The base has no room to leave the wall and come back here.")
    tangent = np.array((-outward[1], outward[0]))
    middle = _gate_station(contour, root, outward, half_gate)
    left_gate = half_gate if left_gate is None else left_gate
    left = _gate_station(contour, root + left_gate * tangent, outward, half_gate)
    right_gate = half_gate if right_gate is None else right_gate
    right = _gate_station(contour, root - right_gate * tangent, outward, half_gate)
    if (middle - left) % length < (right - left) % length:
        start, stop, reverse = right, left, True
    else:
        start, stop, reverse = left, right, False
    if (stop - start) % length < length / 2:
        raise SupportRoutingError("The base has no room to leave the wall and come back here.")
    if start < stop:
        line = substring(contour, start, stop)
    else:
        a = np.asarray(substring(contour, start, length).coords)
        b = np.asarray(substring(contour, 0, stop).coords)
        line = LineString(np.concatenate((a, b[1:])))
    line = line.simplify(min(0.04, spacing / 12.0), preserve_topology=False)
    points = np.asarray(shapely.segmentize(line, spacing).coords)
    return points[::-1] if reverse else points


def _gate_station(
    contour: LineString, start: np.ndarray, direction: np.ndarray, tolerance: float
) -> float:
    ray = LineString((start - direction * tolerance, start + direction * contour.length))
    crossings = contour.intersection(ray)
    candidates = []
    for geometry in shapely.get_parts(crossings):
        if geometry.geom_type in {"Point", "LineString"}:
            candidates.extend(np.asarray(geometry.coords))
    if not candidates:
        raise SupportRoutingError("The base cannot reach its outer edge from the wall here.")
    match = min(candidates, key=lambda point: abs(float((point - start) @ direction)))
    return contour.project(ShapelyPoint(match))


def _corresponding_station(actual: _Course, reference: _Course, station: int) -> int:
    """Keep the same registered print phase across decorated and plain paths."""
    return round(station / max(1, len(actual.xy) - 1) * (len(reference.xy) - 1))


def _curtain_placement(
    placement: CurtainPlacement,
    fraction: float,
    courses: tuple[_Course, ...],
    sliced: SlicedForm,
    profile: Profile,
    settings: SupportSettings,
    *,
    reference_courses: tuple[_Course, ...] | None = None,
) -> tuple[list[int], np.ndarray, float, float]:
    repeated = settings.repeated_curtains
    bead = sliced.bead_width
    anchor = placement.anchor
    yaw = math.radians(sliced.rotation_deg)
    selected = courses[0]
    target_height = placement.top_height_mm
    world = None
    if anchor and anchor.source_sha256 and anchor.source_sha256 != sliced.source_sha256:
        raise SupportRoutingError(
            f"{_curtain_label(placement)} was placed on a different form. "
            "Place it again on this one."
        )
    if anchor and anchor.x_mm is not None and anchor.y_mm is not None:
        local = np.array((anchor.x_mm, anchor.y_mm))
        rotation = np.array(((math.cos(yaw), -math.sin(yaw)), (math.sin(yaw), math.cos(yaw))))
        world = local @ rotation.T + np.array(
            (
                profile.center.x + sliced.placement_offset.x,
                profile.center.y + sliced.placement_offset.y,
            )
        )
        if anchor.z_mm is not None:
            if anchor.z_mm > courses[-1].ring.z + sliced.layer_height + _EPS:
                raise SupportRoutingError(
                    f"{_curtain_label(placement)} is above the layers chosen to print."
                )
            selected = min(courses, key=lambda c: abs(c.ring.z - anchor.z_mm))
        if selected.wall.distance(ShapelyPoint(world)) > 2.0 * bead:
            raise SupportRoutingError(
                f"{_curtain_label(placement)} is no longer on the wall. Place it again."
            )
        if target_height is None:
            target_height = anchor.z_mm
    elif anchor and anchor.fraction is not None:
        fraction = anchor.fraction % 1.0
    if target_height is None and placement.origin == "repeated":
        target_height = repeated.top_height_mm
    if target_height is None:
        target_height = courses[-1].ring.z
    if target_height < courses[0].ring.z - _EPS:
        raise SupportRoutingError(
            f"{_curtain_label(placement)}: its top height is below the first layer."
        )
    if target_height > courses[-1].ring.z + sliced.layer_height + _EPS:
        raise SupportRoutingError(
            f"{_curtain_label(placement)}: its top height is above the layers chosen to print."
        )
    angular = _angular_curtain(placement, settings)
    registration_axis = np.array((math.cos(yaw), math.sin(yaw)))
    if world is not None:
        target = np.asarray(
            selected.original.interpolate(selected.original.project(ShapelyPoint(world))).coords[0]
        )
        fraction = _perimeter_fraction(selected, target, registration_axis)
    angle = yaw + 2.0 * math.pi * fraction
    ray = np.array((math.cos(angle), math.sin(angle)))
    desired = _station(selected, registration_axis, fraction, ray if angular else None)
    if placement.direction_deg is None:
        _, normals = _wall_coordinates(selected, desired[None, :])
        direction = ray if angular else normals[0]
    else:
        direction_angle = yaw + math.radians(placement.direction_deg)
        direction = np.array((math.cos(direction_angle), math.sin(direction_angle)))
    # Follow one registered print phase through the stack. Nearest-XY lookup
    # on each decorated course can jump from the start to the end of a Vase
    # revolution, skipping an entire course of the support.
    reference_station = int(np.argmin(np.linalg.norm(selected.xy - desired, axis=1)))
    phase = reference_station / max(1, len(selected.xy) - 1)
    if phase > 0.98 and fraction % 1.0 < 0.02:
        phase = 0.0
    stations = []
    reference_stations = []
    basis = reference_courses or courses
    layered_radial = angular and all(np.ptp(course.z) <= _EPS for course in basis)
    radial_origin = _radial_origin(basis) if layered_radial else None
    for course, reference in zip(courses, basis, strict=True):
        if course.ring.z > target_height + _EPS:
            break
        if layered_radial:
            # Intersect the same radial with each underlying cross-section;
            # recomputing its origin per layer makes a leaning form's ribs
            # drift sideways and intersect one another.
            # Intersect the decorated wall with that same ray too: nearest
            # XY to a reference point can choose a sideways weave valley,
            # making a long curtain's attachment wander across its plane.
            # Layered chained seams may start at different array positions
            # on the actual and reference courses.
            desired = _radial_station(reference, ray, radial_origin)
            if desired is None:
                break
            reference_station = int(np.argmin(np.linalg.norm(reference.xy - desired, axis=1)))
            attachment = _radial_station(course, ray, radial_origin, decorated=True)
            stations.append(
                -1
                if attachment is None
                else int(np.argmin(np.linalg.norm(course.xy - attachment, axis=1)))
            )
            reference_stations.append(reference_station)
        else:
            stations.append(round(phase * (len(course.xy) - 1)))
            reference_stations.append(_corresponding_station(course, reference, stations[-1]))
    if _automatic_repeated_height(placement, settings):
        extent = _automatic_curtain_extent(
            basis, reference_stations, bead, settings.curtain_threshold
        )
        stations = stations[: len(extent)]
    if not layered_radial and stations:
        # A curtain is one flat web. The print phase finds its neighbourhood
        # on each course; within that, it leaves the wall where the wall
        # crosses the web's own plane, so every course lies over the one
        # below and under the wall it is there to carry. The search stays
        # inside the course: it never steps across a Vase turn's seam.
        # The plane is fixed by the form itself, not by the nearest sample of
        # a woven wall, so the curtain and the wall it carries share it.
        origin = np.asarray(desired, dtype=float)
        across = np.array((-direction[1], direction[0]))
        for index, course in enumerate(courses[: len(stations)]):
            count = len(course.xy)
            window = max(3, round(0.04 * count))
            first = max(0, stations[index] - window)
            last = min(count, stations[index] + window + 1)
            offsets = np.abs((course.xy[first:last] - origin) @ across)
            stations[index] = first + int(np.argmin(offsets))
    if -1 in stations:
        index = stations.index(-1)
        raise SupportRoutingError(
            f"{_curtain_label(placement)} cannot find the wall "
            f"on layer {courses[index].ring.provenance.layer_index + 1}."
        )
    reach = placement.reach_mm or repeated.reach_mm
    thickness = placement.thickness_mm or repeated.thickness_mm
    auto_thickness = "thickness_mm" in placement.automatic_fields or (
        placement.thickness_mm is None
        and (placement.origin == "local" or repeated.extent_mode == "auto")
    )
    # A local foot needs a little tangential contact beyond its two lanes.
    # Honor explicitly chosen thickness; automatic Base-off curtains reserve
    # this narrow margin instead of relying on an annulus at the root.
    minimum = bead * (1.82 if auto_thickness and not settings.foot.enabled else 1.72)
    if thickness < minimum:
        if not auto_thickness:
            raise SupportRoutingError(
                f"{_curtain_label(placement)} needs a thickness of at least {minimum:.2f} mm."
            )
        thickness = minimum
    # A curtain is laid no thicker than two touching lanes (_curtain_thickness).
    thickness = min(thickness, 2.0 * bead)
    minimum_reach = 1.15 * bead + (thickness - bead) / 2
    auto_reach = "reach_mm" in placement.automatic_fields or (
        placement.reach_mm is None
        and (placement.origin == "local" or repeated.extent_mode == "auto")
    )
    if auto_reach:
        reach = minimum_reach
    if reach < minimum_reach:
        raise SupportRoutingError(
            f"{_curtain_label(placement)} needs a reach of at least {minimum_reach:.2f} mm."
        )
    return stations, direction, reach, thickness


def _station(
    course: _Course,
    registration_axis: np.ndarray,
    fraction: float,
    angular_axis: np.ndarray | None,
) -> np.ndarray:
    if angular_axis is not None:
        return _ray_station(course, angular_axis)
    start = course.original.project(ShapelyPoint(_ray_station(course, registration_axis)))
    station = (start + fraction * course.original.length) % course.original.length
    return np.asarray(course.original.interpolate(station).coords[0])


def _perimeter_fraction(course: _Course, point: np.ndarray, axis: np.ndarray) -> float:
    start = course.original.project(ShapelyPoint(_ray_station(course, axis)))
    station = course.original.project(ShapelyPoint(point))
    return ((station - start) / course.original.length) % 1.0


def _ray_station(course: _Course, direction: np.ndarray) -> np.ndarray:
    polygon = Polygon(course.ring.points)
    center = np.asarray(polygon.representative_point().coords[0])
    ray = LineString((center, center + course.ring.circumference * direction))
    intersections = course.original.intersection(ray)
    candidates = []
    for geometry in shapely.get_parts(intersections):
        if geometry.geom_type in {"Point", "LineString"}:
            candidates.extend(np.asarray(geometry.coords))
    if not candidates:
        raise SupportRoutingError("A curtain ray could not be matched to its wall perimeter.")
    return min(candidates, key=lambda point: float(np.linalg.norm(point - center)))


def _radial_origin(courses: tuple[_Course, ...]) -> np.ndarray:
    return np.asarray(Polygon(courses[0].ring.points).centroid.coords[0])


def _radial_station(
    course: _Course,
    direction: np.ndarray,
    origin: np.ndarray,
    *,
    decorated: bool = False,
) -> np.ndarray | None:
    length = float(np.max(np.linalg.norm(course.xy - origin, axis=1))) + course.ring.circumference
    ray = LineString((origin, origin + max(1.0, length) * direction))
    points = []
    wall = course.wall if decorated else course.original
    for part in shapely.get_parts(wall.intersection(ray)):
        if part.geom_type in {"Point", "LineString"}:
            points.extend(np.asarray(part.coords))
    if not points:
        return None
    return max(points, key=lambda point: float((point - origin) @ direction))


def _clear_curtain_route(
    course: _Course,
    anchor: Move,
    station: int,
    direction: np.ndarray,
    reach: float,
    lateral: float,
    thickness: float,
    artwork: SupportArtwork,
    settings: SupportSettings,
    profile: Profile,
    spacing: float,
    identifier: str,
    earlier: list[LineString],
    *,
    footing: LineString | None,
    lateral_blend_mm: float | None = None,
    clearance: SupportRouteClearance | None = None,
    artwork_gain: float = 1.0,
    fill: float = 1.0,
    onward: np.ndarray | None = None,
) -> _Route:
    """Lay one curtain course: the first shape the nozzle can make without touching clay.

    The course leaves straight along the curtain. Only where that would meet
    earlier clay does it leave at a slight angle instead, the smallest that
    clears. Nothing is searched for beyond that: where the course stands is
    the caller's question, asked once.
    """
    bead = artwork.sliced.bead_width
    root = _xy(anchor)
    first_error = None
    for degrees in (0, -5, 5, -10, 10, -15, 15, -20, 20, -25, 25, -30, 30, -45, 45, -65, 65):
        check_cancelled()
        angle = math.radians(degrees)
        heading = np.array(
            (
                direction[0] * math.cos(angle) - direction[1] * math.sin(angle),
                direction[0] * math.sin(angle) + direction[1] * math.cos(angle),
            )
        )
        try:
            route = _curtain_route(
                course,
                anchor,
                station,
                direction,
                reach,
                lateral,
                thickness,
                artwork,
                settings,
                profile,
                spacing,
                identifier,
                entry_direction=heading if degrees else None,
                root_spread_mm=CURTAIN_ROOT_SPREAD_BEADS * bead,
                lateral_blend_mm=lateral_blend_mm,
                artwork_obstacles=earlier,
                artwork_gain=artwork_gain,
                fill=fill,
                onward=onward,
            )
            if footing is not None:
                _check_crossing(route.line, [footing], root, bead, identifier, joint_beads=1.15)
            others = [line for line in earlier if line is not footing]
            _check_crossing(route.line, others, root, bead, identifier)
            if clearance is not None:
                finding = clearance.check((anchor, *route.moves))
                if finding is not None:
                    raise SupportRoutingError(finding)
            return route
        except SupportRoutingError as error:
            if first_error is None:
                first_error = error
    assert first_error is not None
    raise first_error


def _curtain_route(
    course: _Course,
    anchor: Move,
    station: int,
    direction: np.ndarray,
    reach: float,
    lateral: float,
    thickness: float,
    artwork: SupportArtwork,
    settings: SupportSettings,
    profile: Profile,
    spacing: float,
    identifier: str,
    *,
    entry_direction: np.ndarray | None = None,
    root_spread_mm: float | None = None,
    lateral_blend_mm: float | None = None,
    artwork_obstacles: Sequence[LineString] = (),
    artwork_gain: float = 1.0,
    fill: float = 1.0,
    onward: np.ndarray | None = None,
) -> _Route:
    """One course of a curtain: out from ``anchor``, round its end, and back beside it.

    The lane coming back meets the line one ring spacing further along
    ``forward`` (the way the line runs on), never at ``anchor`` itself.

    The course lies level at its attachment's own height. On a climbing wall
    that is one layer above the same curtain's course below, so the nozzle
    never dips beside the wall it has just laid. ``fill`` is how many layers
    deep this course has to fill (more than one only at a change of level).
    """
    blend_root = True
    bead = artwork.sliced.bead_width
    root = _xy(anchor)
    assert anchor.z is not None
    perpendicular = np.array((-direction[1], direction[0]))
    radius = (thickness - bead) / 2.0
    leg = reach - radius
    d = np.linspace(0.0, leg, math.ceil(leg / spacing) + 1)
    root_blend = _smoothstep(d / (1.15 * bead))
    axis_blend = _smoothstep(d / min(leg, lateral_blend_mm or leg))
    root_u, _ = _wall_coordinates(course, course.xy[station : station + 1])
    heights = np.full_like(d, anchor.z)
    disp, flow = artwork.evaluate(
        course.ring,
        parent_u=np.full_like(d, root_u[0]),
        extension_mm=d,
        height=heights,
        weaves=settings.style.curtains_apply_weaves,
        images=settings.style.curtains_apply_images,
        web=True,
    )
    lateral_path = lateral * axis_blend
    # Which side of the curtain the lane out runs on: the lane back must
    # land ahead of it on the line.
    side = -1.0 if onward is not None and float(perpendicular @ onward) > 0 else 1.0
    midsurface = (
        root
        - side * radius * perpendicular
        + d[:, None] * direction
        + lateral_path[:, None] * perpendicular
    )
    if entry_direction is not None:
        departure = d * (1.0 - _smoothstep(d / (2.25 * bead)))
        midsurface += departure[:, None] * (entry_direction - direction)
    artwork_blend = root_blend
    amplitude = float(np.max(np.abs(disp)))
    if amplitude > _EPS:
        # The sculpture can have a neighboring weave lobe beyond the root.
        # Release artwork according to the space around the actual plain
        # branch, including earlier supports, rather than a fixed distance
        # from its attachment. Reserve both lane radius and bead footprint.
        points = shapely.points(midsurface)
        clearance = np.asarray(shapely.distance(points, course.outline))
        for obstacle in artwork_obstacles:
            clearance = np.minimum(clearance, shapely.distance(points, obstacle))
        available = np.maximum(0.0, clearance - radius - bead / 2.0)
        # smoothstep(a / 2A) * A <= a: the transition cannot consume more
        # lateral space than is available. Full artwork resumes in free space.
        artwork_blend = root_blend * _smoothstep(available / (2.0 * amplitude))
    midsurface += (artwork_gain * artwork_blend * disp)[:, None] * perpendicular
    tangent = np.gradient(midsurface, axis=0)
    normal = np.column_stack((-tangent[:, 1], tangent[:, 0]))
    normal /= np.linalg.norm(normal, axis=1)[:, None]
    if blend_root and artwork_gain * amplitude <= _EPS:
        normal[-1] = perpendicular
    # Both lanes start on the line itself, a lane spacing apart along it,
    # whichever way the course leaves.
    normal[0] = perpendicular
    # Open the neighboring lanes gradually enough to pass over the previous
    # turn's narrower junction when a patterned wall steps inward or outward.
    # A one-bead-long flare otherwise puts a full-width lane over empty space
    # beside that junction even though the rest of the curtain is aligned.
    # The two lanes stand a ring spacing apart from the line on: neither is
    # laid over the other, and neither over the line it leaves.
    spread_blend = np.ones_like(d)
    spread = (side * radius * spread_blend)[:, None] * normal
    outbound = midsurface + spread
    inbound = midsurface - spread
    angles = np.linspace(0.0, math.pi, max(5, math.ceil(math.pi * radius / spacing) + 1))
    tip_normal = side * normal[-1]
    tip_direction = tangent[-1] / max(float(np.linalg.norm(tangent[-1])), _EPS)
    turn = midsurface[-1] + radius * (
        np.cos(angles)[:, None] * tip_normal + np.sin(angles)[:, None] * tip_direction
    )
    xy = np.concatenate((outbound, turn[1:-1], inbound[::-1]))
    z = np.concatenate((heights, np.full(len(turn) - 2, heights[-1]), heights[::-1]))
    # Share a bounded junction between the two lanes while retaining enough
    # lower contact for the requested wall bearing. A fixed half-width root
    # cannot by itself satisfy a requirement for 60% bearing (40% overhang).
    lane_offset = (thickness / bead - 1.0) / 2.0
    # What the automatic curtains used at the default 40%; it no longer moves
    # with the allowable overhang, which only says how high a curtain goes.
    root_flow = min(1.0, max(0.50, 1.0 - 2.0 * (0.40 - lane_offset - 0.05)))
    del root_flow
    # Two separate lanes each take a whole bead.
    clay = 1.0 + artwork_gain * artwork_blend * (flow - 1.0)
    if not LineString(xy).is_simple:
        raise SupportRoutingError(f"{_curtain_label(identifier)} would cross its own lane here.")
    clay = np.concatenate((clay, np.full(len(turn) - 2, clay[-1]), clay[::-1]))
    route = _emit_route(
        anchor, xy, z, clay * fill, profile, bead, "support_curtain", identifier, fill=fill
    )
    _check_crossing(
        route.line,
        [course.wall],
        root,
        bead,
        identifier,
        joint_beads=1.15 if blend_root else 0.65,
    )
    _check_exterior(route.line, course, root, bead, identifier)
    return route


def _curtain_thickness(thickness: float, bead: float, lane: float) -> float:
    """A curtain's two lanes: a ring spacing apart at least, touching at most."""
    return min(max(thickness, bead + lane), 2.0 * bead)


def _clear_fraction(
    placement: CurtainPlacement,
    settings: SupportSettings,
    stations: list[int],
    thickness: float,
    wall: tuple[_Course, ...],
    basis: tuple[_Course, ...],
    bead: float,
    lane: float,
    yaw: float,
    full_height: Callable[[float], tuple[list[int], float]],
) -> float | None:
    """Where a spread curtain must be placed to clear the base's opening at the seam.

    The base opens at the seam for its way back to the wall. A curtain there
    would have no ring to stand its two roots on, so it moves along the wall,
    judged on the first layer, until clear. The answer is a new placement
    (an angle round the piece for a radial curtain, a share of the perimeter
    for one spread along it): the caller places the curtain again, whole,
    there. Moving each layer's attachment the same distance along the wall
    instead, while turning the curtain's direction by the first layer's
    angle, made the layers disagree on a flaring piece, and the first course
    hung from the wall above the base stood beside the one below it.

    ``wall`` is the wall the curtain is laid on and ``stations`` its places
    there at full height; ``basis`` is the plain form's courses, which
    _curtain_placement reads to choose how it finds a radial curtain's places;
    ``full_height`` places it at a new placement the same way. Each new place
    is laid out and judged again: where it lands short of clear (a direction
    typed by hand on a woven wall shifts it a little), the aim moves on by
    what it fell short, always round the piece, away from the opening.

    ``None`` where there is nothing to clear: a curtain placed by hand, or
    one already clear. A direction typed by hand is kept by the new placement.
    """
    anchor = placement.anchor
    spread = placement.origin == "repeated" and (
        anchor is None or (anchor.fraction is None and anchor.x_mm is None)
    )
    if not (settings.foot.enabled and spread and stations):
        return None
    clearance = _seam_clearance(_curtain_thickness(thickness, bead, lane), bead, lane)
    course = wall[0]
    along = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(course.xy, axis=0), axis=1))]
    total = float(along[-1])
    if total <= 2.0 * clearance:
        return None

    def short_of_clear(station: int) -> float:
        at = float(along[station])
        if at < clearance:
            return clearance - at
        if total - at < clearance:
            # Just before the seam, at the end of the turn.
            return total - at + clearance
        return 0.0

    if short_of_clear(stations[0]) <= 0.0:
        return None
    # A quarter bead past the edge, so placing it again on a sampled wall
    # does not land it a sample short of clear.
    aim = clearance + bead / 4.0
    moved = None
    for _ in range(4):
        point = course.xy[int(np.searchsorted(along, min(aim, total - clearance))) % len(course.xy)]
        moved = _placement_at(placement, settings, course, basis, point, yaw)
        try:
            stations, _ = full_height(moved)
        except SupportRoutingError:
            break
        if not stations:
            break
        short = short_of_clear(stations[0])
        if short <= 0.0:
            break
        # Landed short of clear: aim on by what it fell short.
        aim += min(short, clearance) + bead / 8.0
    return moved


def _seam_clearance(thickness: float, bead: float, lane: float) -> float:
    """How far along the wall a curtain must stand from the seam to clear the base's opening."""
    return bead + lane + (thickness - bead) / 2.0 + lane


def _placement_at(
    placement: CurtainPlacement,
    settings: SupportSettings,
    course: _Course,
    basis: tuple[_Course, ...],
    point: np.ndarray,
    yaw: float,
) -> float:
    """The placement (fraction) whose first-layer place is ``point``.

    An angle round the piece for a radial curtain, about the centre
    _curtain_placement casts its ray from (the plain first layer's centroid
    when every layer is flat, otherwise the point _ray_station uses); a share
    of the perimeter for a curtain spread along it.
    """
    if _angular_curtain(placement, settings):
        if all(np.ptp(layer.z) <= _EPS for layer in basis):
            center = _radial_origin(basis)
        else:
            center = np.asarray(Polygon(course.ring.points).representative_point().coords[0])
        angle = math.atan2(point[1] - center[1], point[0] - center[0])
        return ((angle - yaw) / (2.0 * math.pi)) % 1.0
    return _perimeter_fraction(course, point, np.array((math.cos(yaw), math.sin(yaw))))


def _step_back(points: np.ndarray, index: int, distance: float, first: int) -> int:
    """The point about ``distance`` back along a line from ``points[index]``."""
    travelled = 0.0
    while index > first and travelled < distance - 1e-9:
        step = float(np.linalg.norm(points[index] - points[index - 1]))
        if travelled + step / 2.0 > distance:
            break
        travelled += step
        index -= 1
    return index


def _rejoin(
    points: np.ndarray, start: int, jump: float, last: int
) -> tuple[int, np.ndarray] | None:
    """Where a line comes back ``jump`` along from ``points[start]``.

    Returns the first point index at or past that distance and the exact
    point there; ``None`` when the line ends at ``last`` before it.
    """
    travelled = 0.0
    for index in range(start + 1, last + 1):
        step = float(np.linalg.norm(points[index] - points[index - 1]))
        if travelled + step >= jump - 1e-9:
            fraction = (jump - travelled) / step if step > _EPS else 1.0
            return index, points[index - 1] + fraction * (points[index] - points[index - 1])
        travelled += step
    return None


def _curtain_corridor(
    spine: np.ndarray,
    radii: np.ndarray,
    heights: np.ndarray,
    flow: np.ndarray,
    spacing: float,
    identifier: str,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Resolve offset cusps as the boundary of the actual ribbon envelope.

    A sampled normal offset can cross itself at a sharp weave corner even
    though the styled spine is simple. The union of its growing root disks
    and rounded full-width corridor has one exterior; its root remains the
    original zero-width attachment rather than a new connection chord.
    """
    radius = float(radii[-1])
    full = int(np.flatnonzero(radii >= radius - _EPS)[0])
    disks = [
        ShapelyPoint(point).buffer(float(width), quad_segs=8)
        if width > _EPS
        else ShapelyPoint(point)
        for point, width in zip(spine[: full + 1], radii[: full + 1], strict=True)
    ]
    pieces = [shapely.union_all(pair).convex_hull for pair in pairwise(disks)]
    body = LineString(spine[full:]) if full < len(spine) - 1 else ShapelyPoint(spine[-1])
    pieces.append(body.buffer(radius, quad_segs=8))
    corridor = shapely.union_all(pieces)
    if not isinstance(corridor, Polygon) or not corridor.is_valid:
        raise SupportRoutingError(f"{_curtain_label(identifier)} has no room for its pattern here.")
    boundary = np.asarray(corridor.exterior.coords)[:-1]
    if corridor.exterior.is_ccw:
        boundary = boundary[::-1]
    joint = int(np.argmin(np.linalg.norm(boundary - spine[0], axis=1)))
    if np.linalg.norm(boundary[joint] - spine[0]) > 1e-7:
        raise SupportRoutingError(
            f"{_curtain_label(identifier)} has no room for its pattern beside the wall."
        )
    boundary = np.roll(boundary, -joint, axis=0).copy()
    boundary[0] = spine[0]
    line = shapely.segmentize(LineString(np.vstack((boundary, boundary[0]))), spacing)
    xy = np.asarray(line.coords)
    stations = np.concatenate(([0.0], np.cumsum(np.linalg.norm(np.diff(spine, axis=0), axis=1))))
    position = np.asarray(shapely.line_locate_point(LineString(spine), shapely.points(xy)))
    return xy, np.interp(position, stations, heights), np.interp(position, stations, flow)


def _wall_coordinates(course: _Course, xy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    u = np.asarray(shapely.line_locate_point(course.original, shapely.points(xy), normalized=True))
    normals = np.column_stack(
        tuple(np.interp(u, course.ring.u, course.ring.outward_normals[:, axis]) for axis in (0, 1))
    )
    lengths = np.linalg.norm(normals, axis=1)
    if np.any(lengths <= _EPS):
        raise SupportRoutingError("The wall has no clear outward side here.")
    return u, normals / lengths[:, None]


def _emit_route(
    anchor: Move,
    xy: np.ndarray,
    z: np.ndarray,
    clay: np.ndarray,
    profile: Profile,
    bead: float,
    role: str,
    identifier: str,
    *,
    attachable: range = range(0),
    fill: float = 1.0,
) -> _Route:
    line = LineString(xy)
    if not line.is_simple or line.length <= _EPS:
        raise SupportRoutingError(f"{_curtain_label(identifier)} crosses its own return lane.")
    envelope = profile.machine_envelope
    work = profile.work_bounds
    if (
        np.min(xy[:, 0]) - bead / 2 < max(envelope.min_x, work.min_x) - _EPS
        or np.max(xy[:, 0]) + bead / 2 > min(envelope.max_x, work.max_x) + _EPS
        or np.min(xy[:, 1]) - bead / 2 < max(envelope.min_y, work.min_y) - _EPS
        or np.max(xy[:, 1]) + bead / 2 > min(envelope.max_y, work.max_y) + _EPS
        or np.min(z) < envelope.min_z - _EPS
        or np.max(z) > envelope.max_z + _EPS
    ):
        raise SupportRoutingError(
            f"{_curtain_label(identifier)} would reach past the edge of the printer's bed."
        )
    speed = min(anchor.feed_mm_s or profile.speed_default, profile.speed_default * 0.75)
    first_layer = JobSettings().first_layer_flow_factor if anchor.layer_index == 0 else 1.0
    route_metadata = {
        "support_role",
        "support_id",
        "support_fill",
        "zblend_revolution",
        "zblend_sample",
        "vase_rise_flow",
        "vase_base_end",
    }
    metadata = tuple((key, value) for key, value in anchor.metadata if key not in route_metadata)
    if fill > 1.0:
        # Read back by the standing check: this clay reaches that far down.
        metadata = (*metadata, ("support_fill", float(fill)))
    moves = []
    new_attachable = []
    for index, ((x0, y0), (x, y)) in enumerate(pairwise(xy), 1):
        if math.hypot(x - x0, y - y0) <= _EPS and abs(z[index] - z[index - 1]) <= _EPS:
            continue
        if index - 1 in attachable:
            new_attachable.append(len(moves))
        root_segment = index == 1 or index == len(xy) - 1
        move_role = "support_root" if root_segment else role
        move = replace(
            anchor,
            x=float(x),
            y=float(y),
            z=float(z[index]),
            e=None,
            flow_multiplier=float(first_layer * 0.5 * (clay[index] + clay[index - 1])),
            feed_mm_s=speed * (0.75 if root_segment else 1.0),
            comment=move_role.replace("_", " "),
            metadata=(*metadata, ("support_role", move_role), ("support_id", identifier)),
            role=move_role,
            support_id=identifier,
        )
        moves.append(move)
    if not moves:
        raise SupportRoutingError(f"{_curtain_label(identifier)} has nothing to lay here.")
    arc = range(new_attachable[0], new_attachable[-1] + 1) if new_attachable else range(0)
    return _Route(tuple(moves), line, arc)


def _check_exterior(
    line: LineString, course: _Course, root: np.ndarray, bead: float, identifier: str
) -> None:
    """Support branches may join the wall but may not enter the vessel interior."""
    interior = course.outline.buffer(-bead / 2.0)
    away_from_join = line.difference(ShapelyPoint(root).buffer(1.15 * bead))
    if not interior.is_empty and away_from_join.intersection(interior).length > _EPS:
        raise SupportRoutingError(
            f"{_curtain_label(identifier)} enters the piece's interior. Supports must stay outside."
        )


def _check_crossing(
    path: LineString,
    others: list[LineString],
    root: np.ndarray,
    bead: float,
    identifier: str,
    *,
    joint_beads: float = 0.65,
) -> None:
    if not others:
        return
    joint = ShapelyPoint(root).buffer(bead * joint_beads)
    for other in others:
        overlap = path.intersection(other)
        if not overlap.is_empty and not joint.covers(overlap):
            raise SupportRoutingError(
                f"{_curtain_label(identifier)} would cross clay already laid here."
            )


def _smoothstep(value: np.ndarray) -> np.ndarray:
    t = np.clip(value, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _xy(move: Move) -> np.ndarray:
    assert move.x is not None and move.y is not None
    return np.array((move.x, move.y))
