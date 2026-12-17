"""Turn one frozen Weave slice and pattern into the shared MoveStream.

This Stage-B path builder owns discrete walls, continuous-Z walls, structural
bottom spirals, and settle-time warnings.  Every route ends in the same exact
MoveStream consumed by preview, report, lint, and emission.
"""

from __future__ import annotations

import math
import threading
from collections import OrderedDict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from functools import partial
from itertools import pairwise

import numpy as np
import shapely
from shapely.errors import ShapelyError
from shapely.geometry import LineString, Polygon
from shapely.geometry import Point as ShapelyPoint
from shapely.ops import substring

from clayline.meeting_walls import JoinedLine, LayerJoin
from clayline.meeting_walls import join_meeting_walls as join_meeting_walls_in_layer
from clayline.models import (
    JobSettings,
    Move,
    MoveKind,
    MoveStream,
    Point,
    Profile,
    Provenance,
    Severity,
    Warning,
)
from clayline.wave import (
    ModulatedRing,
    average_curve,
    average_curve_spans,
    effect_fade_scale,
    evaluate_curve,
    has_wall_clay,
    held_flow,
    modulate_ring,
    printed_weaves,
    profile_amplitude_scale,
    shapes_clay,
    spiral_stand_ins,
    wall_band_scale,
)
from clayline.weave_analysis import analyze_weave_geometry, weave_rhythm
from clayline.weave_bottom import (
    BottomStroke,
    build_bottom_plan,
    floors_above_cover,
    in_and_back_out_spiral,
    lay_from_the_wall,
    lay_in_and_back_out,
    lay_toward,
    one_way_spiral,
    seat_inside_walls,
    takes_turns,
    wall_floor_region,
)
from clayline.weave_continuity import (
    DirectStepGates,
    FillStrip,
    GateFailure,
    material_extent,
)
from clayline.weave_entry import LayerEntry, choose_layer_entry
from clayline.weave_fill import (
    RETURNING_SPIRAL_LEAD_SPACINGS,
    FillError,
    contained_connector,
    reaching_connector,
)
from clayline.weave_interior import build_interior_strokes
from clayline.weave_models import (
    FormWarning,
    FormWarningCode,
    LayerSpan,
    Pattern,
    Ring,
    RingProvenance,
    SeamPolicy,
    SlicedForm,
    SliceLayer,
    WallBand,
    WeaveSettings,
)
from clayline.weave_stack import (
    ClearanceRule,
    StackedInterval,
    StackPlan,
    plan_band,
)
from clayline.weave_thread_plan import (
    RELAY_LIMIT_MM,
    GreedyRecord,
    LayerFill,
    StretchLayer,
    StretchPlan,
    plan_stretch,
)
from clayline.weave_zblend import (
    SLOPE_MAX_RATIO,
    VaseFloor,
    ZBlendPath,
    ZBlendPoint,
    build_zblend_path,
    profile_silhouette_shapes,
    vase_floor,
)
from clayline.work_cancel import check_cancelled

_GOLDEN_ANGLE_FRACTION = (math.sqrt(5.0) - 1.0) / 2.0
_FIRST_LAYER_FLOW_FACTOR = JobSettings().first_layer_flow_factor
# How many separate rib pieces one layer may arrive in and still be linked into
# the thread.  Linking costs a proof per piece per placement, so this bounds the
# work explicitly rather than letting a pathological layer run unwatched.  The
# reference jobs need two; sixteen leaves room without hiding a runaway.
_MAX_LINKED_RIB_PIECES = 16
# How long a printed bead from a bottom's end to its own
# wall may be, in coil widths, before the nozzle lifts for it instead.
#
# A spiral laid from the middle outward ends on the ring point nearest the
# wall's start, so its step to the wall runs straight across the band the wall
# itself weaves through: half a coil plus however far the pattern has swung
# the wall in or out at its seam.  Two coil widths covers every pattern but
# the deepest swings, and nothing is crossed on the way that the wall will not
# cross too.  A spiral that went in and came back out is measured the same way
# across that band, with the distance it stops behind the wall's start by
# design allowed on top — see where the reach is used.
#
# Rows end wherever their last line does.  A bead from there to the seam runs
# ALONG the rim, at layer height, over the ends of the rows just laid — the
# very move the switch exists to remove — so rows get one coil width and no
# more.
_BOTTOM_OUTWARD_SPIRAL_REACH_COILS = 2.0
_BOTTOM_OUTWARD_ROWS_REACH_COILS = 1.0
# How far from level, as a share of the layer's own rise, the wall below may
# have ended for a returning spiral to carry straight on from it without a
# lift.  A wall that climbs as it goes round ends within one sample's rise of
# the next layer's height; a wall laid flat ends a whole layer below it, and
# that step up is left to the lifted travel it has always been.
_BOTTOM_CARRY_ON_LEVEL_SHARE = 0.25
# The grid a wall's bead and its floor's area are overlaid on to prove a step
# between them, in millimetres: far finer than a bead is laid, and coarse
# enough that two nearly touching outlines cannot stop a print.
_STEP_GRID_MM = 1e-6
# How far a turn under a base that takes turns may stand from its own layer's
# height, in millimetres, and still count as level: rounding, nothing a
# printer could lay.
_LEVEL_TURN_SLACK_MM = 1e-6
# How much floor, in square millimetres, cutting a spiral's innermost curl for
# a step up may leave bare: about the square millimetre a spiral that goes in
# and comes back out may leave at its seam.  More, and the step lifts instead.
_CUT_BARE_MM2 = 1.0
# The shared proof that a wall standing off its floor is reached by a straight
# step, under its own name for the one rule built on it here, so that a test
# refusing the sequencer's own questions counts each question once.
_reaching_connector = reaching_connector


class FormStackError(ValueError):
    """Raised when a Stage-A form cannot form an honest Weave path."""


@dataclass(frozen=True, slots=True)
class _PathPoint:
    x: float
    y: float
    z: float
    layer: int
    flow: float
    extrusion_phase: float
    comment: str = "weave wall"
    metadata: tuple[tuple[str, object], ...] = ()
    pattern_scale: float = 1.0
    # Each printed extra weave's clay-track phase and Skip-layers scale here,
    # in ``printed_weaves`` order.  Empty with one weave and on every fill.
    extra_extrusion_phases: tuple[float, ...] = ()
    extra_pattern_scales: tuple[float, ...] = ()
    image_flow_delta: float = 0.0
    # How many times the line passes over the segment arriving here.  Only a
    # line through walls that meet (``clayline.meeting_walls``) goes back over
    # a stretch; every other path lays each segment once.
    times_laid: int = 1


@dataclass(frozen=True, slots=True)
class _RingPath:
    ring: Ring
    points: tuple[_PathPoint, ...]
    perimeter_count: int = 0


@dataclass(frozen=True, slots=True)
class _ThreadBreak:
    """One layer the continuous thread could not open, and the gate that said so.

    A break is not a refusal of the form.  The layer prints; the thread simply
    stops and starts again there, which costs exactly one travel, at that layer,
    named.  Before this existed a single unopenable layer handed the whole form
    to the travelling route in silence.
    """

    layer_index: int
    island_index: int
    gate: str
    measured: float | str | bool | None
    limit: float | str | bool | None
    detail: str


@dataclass(frozen=True, slots=True)
class _LaidThread:
    """One way of laying a stretch's thread, and what it cost.

    ``held`` is whether every join and weld a plan promised was proved again
    when it was laid (always True for greedy's own thread).  ``record`` is what
    greedy actually laid, which a plan's new joins are told apart from.
    """

    segments: list[list[_RingPath]]
    welds: dict[tuple[int, int], np.ndarray]
    breaks: list[_ThreadBreak]
    held: bool
    record: GreedyRecord


#: Nothing laid yet, so nothing exempt: what greedy's own pass is measured against.
_NO_GREEDY = GreedyRecord(frozenset(), frozenset())


@dataclass(frozen=True, slots=True)
class _BottomFill:
    """One bottom path and the material region it was proved inside."""

    path: _RingPath
    plan: BottomStroke


def build_form_move_stream(
    sliced: SlicedForm,
    pattern: Pattern,
    profile: Profile,
    *,
    job_id: str | None = None,
    zblend_path: ZBlendPath | None = None,
    flow_multiplier: float = 1.0,
    plan_threads: bool = True,
    rim_start: bool = False,
    join_meeting_walls: bool = True,
) -> MoveStream:
    """Build the exact discrete-layer MoveStream consumed by emission.

    No marker is inserted between rings in a continuous wall.  The stable
    ``deposition_run_id`` metadata is the shared emitter/preview/report key,
    so changing ``layer_index`` does not restart prime or end-early handling.

    ``plan_threads=False`` lays every stretch's thread greedily, unplanned.
    Only the layer-by-layer count Stack pieces compares itself with asks for
    it: that count is read on layers of separate pieces, where no thread runs.

    ``rim_start`` starts a base that takes turns on its rim where an odd
    number of bottom layers, three or more, would start it in its middle: the
    first layer lays its wall turn and then its floor, going in and coming back
    out (see ``add_base_in_turns``).  A base of three layers or more laid one
    layer at a time starts on its rim too: its first floor is laid off its
    wall (see ``add_fill_then_wall``).  A lead-in ring asks for it, since the
    ring can only run straight into a piece that starts on its outside edge;
    off (the default) lays every base exactly as before.

    ``join_meeting_walls`` lays the walls of a layer that meet (run beside,
    touch or cross each other) as one line, the way Draw lays a drawing (see
    ``clayline.meeting_walls``).  Supports turn it off: they hang off a piece
    laid one wall at a time.
    """

    _validate_inputs(sliced, pattern, profile)
    if pattern.settings.z_blend and zblend_path is None:
        zblend_path = build_zblend_path(sliced, pattern)
    by_address = {ring.provenance: ring for layer in sliced.layers for ring in layer.rings}
    bottom_z = sliced.layers[0].z
    top_z = sliced.layers[-1].z
    # Every weave's Skip layers, read in one place: Weave 1's map is the one it
    # always had, and each extra weave keeps a rhythm of its own.
    rhythm = weave_rhythm(sliced, pattern, zblend_path=zblend_path)
    layer_pattern_scales = rhythm.weave_one
    weave_one, extras = printed_weaves(pattern)
    # Only an extra weave that shapes the clay, by its own clay track or its
    # own Clay along the wall, adds to the flow.
    extra_tracks = tuple(index for index, extra in enumerate(extras) if shapes_clay(extra))
    # In vase mode these rings are the stand-ins its checks read; with extra
    # weaves printing they sit at the spiral's own phase.
    spiral = spiral_stand_ins(pattern)
    modulated_by_address = {
        address: modulate_ring(
            ring,
            pattern,
            layer_coordinate=ring.provenance.layer_index + sliced.source_layer_start,
            pattern_scale=(
                1.0
                if layer_pattern_scales is None
                else layer_pattern_scales.get(ring.provenance.layer_index, 0.0)
            ),
            profile_scale=profile_amplitude_scale(
                ring.z,
                bottom_z,
                top_z,
                pattern.settings,
            ),
            extra_pattern_scales=rhythm.extra_scales(ring.provenance.layer_index),
            spiral=spiral,
        )
        for address, ring in by_address.items()
    }

    def wall_path(
        ring: Ring,
        modulated: ModulatedRing,
        seam_index: int,
        *,
        scale_layer: int,
        reverse_open: bool = False,
        profile_z_offsets: np.ndarray | None = None,
        corners: bool = False,
    ) -> _RingPath:
        """One wall ring's path at ``scale_layer``'s Skip-layers scale.

        Every route that lays a wall ring comes through here.  The extra
        weaves' own scales ride on ``modulated``, which was built with them.
        ``corners`` lays a sharpened weave's corners as points of their own
        (:func:`_ring_path`); a path read sample by sample leaves it off.
        """

        return _ring_path(
            ring,
            modulated,
            pattern,
            seam_index,
            reverse_open=reverse_open,
            profile_z_offsets=profile_z_offsets,
            corners=corners,
            pattern_scale=(
                1.0 if layer_pattern_scales is None else layer_pattern_scales.get(scale_layer, 0.0)
            ),
        )

    if pattern.settings.profile_blend:
        profile_shape_by_address, _profile_z_clamped = profile_silhouette_shapes(sliced, pattern)
        profile_z_by_address = {
            address: shape
            * profile_amplitude_scale(
                by_address[address].z,
                bottom_z,
                top_z,
                pattern.settings,
            )
            for address, shape in profile_shape_by_address.items()
        }
    else:
        profile_z_by_address = {}
    analysis_warnings = analyze_weave_geometry(
        sliced,
        pattern,
        modulated=modulated_by_address,
        zblend_path=zblend_path,
    )
    moves: list[Move] = []
    current: _PathPoint | None = None
    run_number = 0
    # Stack pieces lets one piece stand taller than the piece the nozzle
    # crosses to, so a crossing then lifts above the highest clay laid so far
    # rather than only above its own two ends.  Off, nothing reads this and
    # every crossing is exactly what it was.
    stacking = pattern.settings.stack_pieces
    highest_clay: float | None = None

    def extra_join_flow(previous: _PathPoint, point: _PathPoint) -> float:
        """What the extra weaves' clay tracks add to the bead that joins two paths.

        Each extra's own cfs-free term, averaged across the join like Weave
        1's: the join leaves out every weave's Clay along the wall, Weave 1's
        included (multi-weave plan §8), so a weave whose clay is only its
        Clay along the wall adds nothing here.  A fill, bottom, interior or
        weld tail carries no extra-weave phases, so there each extra weave
        takes its own sample at the point.
        """

        joined = len(previous.extra_extrusion_phases) == len(point.extra_extrusion_phases)
        total = 0.0
        for index in extra_tracks:
            end = point.extra_extrusion_phases[index]
            sample = (
                average_curve(extras[index].extrusion, previous.extra_extrusion_phases[index], end)
                if joined
                else float(evaluate_curve(extras[index].extrusion, end))
            )
            total += point.extra_pattern_scales[index] * (sample - 1.0)
        return total

    # The id of the run laid last, for a run that carries straight on from it.
    open_run_id: str | None = None

    def add_run(
        paths: Iterable[_RingPath],
        *,
        label: str,
        thread_id: str | None = None,
        carry_on: bool = False,
    ) -> None:
        """Lay ``paths`` as one run, each joined to the next by a printed bead.

        ``carry_on`` lays them as more of the run before instead: no lift, no
        travel, the same stroke, the nozzle printing straight from where it
        stands to the first point given.  The caller has proved that step.
        Only a returning bottom spiral and the layers of a one-line wall tile
        ask for it; everywhere else a run is its own stroke, reached by a
        paste-safe travel, exactly as it was.
        """

        nonlocal current, run_number, highest_clay, open_run_id
        resolved = tuple(paths)
        if not resolved:
            return
        carried = carry_on and current is not None and open_run_id is not None
        if carried:
            assert open_run_id is not None
            run_id = open_run_id
        else:
            run_id = f"weave-{run_number:05d}-{label}"
            run_number += 1
        open_run_id = run_id
        # One physical lump of clay, named once, so every move it contains can
        # be recognised as belonging to the same unbroken thread.  Only the
        # continuous-thread route passes one; every other route leaves the key
        # absent and its emitted bytes unchanged.
        thread_facts: tuple[tuple[str, object], ...] = (
            () if thread_id is None else (("clay_thread_id", thread_id),)
        )
        first = resolved[0].points[0]
        if current is not None and not carried:
            moves.extend(
                _paste_safe_travel(
                    current,
                    first,
                    profile,
                    run_id,
                    clay_top=highest_clay if stacking else None,
                )
            )
        if stacking:
            top = max(point.z for path in resolved for point in path.points)
            highest_clay = top if highest_clay is None else max(highest_clay, top)
        previous_path_end: _PathPoint | None = None
        for path in resolved:
            for point_index, point in enumerate(path.points):
                flow = point.flow
                if point_index == 0 and previous_path_end is not None:
                    flow = 1.0 + point.pattern_scale * (
                        average_curve(
                            weave_one.extrusion,
                            previous_path_end.extrusion_phase,
                            point.extrusion_phase,
                        )
                        - 1.0
                    )
                    added = 0.0
                    if extra_tracks and point.extra_extrusion_phases:
                        added = extra_join_flow(previous_path_end, point)
                        if not pattern.images:
                            flow = held_flow(flow, added)
                    if pattern.images:
                        flow = held_flow(
                            flow,
                            added
                            + 0.5 * (previous_path_end.image_flow_delta + point.image_flow_delta),
                        )
                feed = profile.first_layer_speed() if point.layer == 0 else None
                laid_again: tuple[tuple[str, object], ...] = ()
                if point.times_laid > 1 and (point_index or previous_path_end is None):
                    # Pete, 2026-12-03, for Draw and 2026-12-06 for Mesh Mode:
                    # a stretch laid twice gets half the clay per mm at twice
                    # the speed, so the ram never changes pace.
                    passes = max(1.0, min(float(point.times_laid), profile.repeat_speed_factor))
                    flow /= passes
                    feed = (profile.speed_default if feed is None else feed) * passes
                    laid_again = (("times_laid", point.times_laid),)
                moves.append(
                    Move(
                        MoveKind.PRINT,
                        page_index=0,
                        layer_index=point.layer,
                        stroke_id=run_id,
                        x=point.x,
                        y=point.y,
                        z=point.z,
                        flow_multiplier=(
                            flow * _FIRST_LAYER_FLOW_FACTOR if point.layer == 0 else flow
                        ),
                        feed_mm_s=feed,
                        comment=point.comment,
                        metadata=(
                            *_metadata(run_id, sliced.source_path.stem),
                            *thread_facts,
                            *point.metadata,
                            *laid_again,
                        ),
                    )
                )
            previous_path_end = path.points[-1]
        current = resolved[-1].points[-1]

    # Layers of an upright form are alike, so each set of walls is joined once.
    joins_seen: dict[bytes, LayerJoin | None] = {}

    def joined_layer(
        layer_index: int,
        layer: SliceLayer,
        chain_end: _PathPoint | None,
    ) -> tuple[tuple[_RingPath, ...], tuple[Ring, ...]] | None:
        """The layer's meeting walls as closed lines, and the walls that meet nothing.

        None when no two of its closed walls meet: the layer prints wall by
        wall exactly as before.  Each line starts where the layer's first
        wall would have started (its seam), moved to the nearest point the
        line passes once; a chained seam starts it where the line below closed.
        """

        positions = [position for position, ring in enumerate(layer.rings) if ring.closed]
        if len(positions) < 2:
            return None
        rings = [layer.rings[position] for position in positions]
        modulated = [modulated_by_address[ring.provenance] for ring in rings]
        # How the walls meet is read off the walls as sliced, before any weave
        # or image moves them: that is the drawing, the same on every layer
        # of an upright form, and a pattern that wiggles one wall across
        # another does not turn one meeting into hundreds.
        walls = [np.ascontiguousarray(ring.points[:-1, :2], dtype=np.float64) for ring in rings]
        key = b"|".join(wall.tobytes() for wall in walls)
        if key not in joins_seen:
            joins_seen[key] = join_meeting_walls_in_layer(walls, sliced.bead_width)
        join = joins_seen[key]
        if join is None:
            return None
        chained = pattern.settings.seam is SeamPolicy.CHAINED
        paths: list[_RingPath] = []
        for line in join.lines:
            anchor = min(line.walls, key=lambda wall: rings[wall].provenance.island_index)
            if chained and chain_end is not None:
                target = (chain_end.x, chain_end.y)
            else:
                seam = _seam_index(
                    rings[anchor],
                    modulated[anchor],
                    pattern,
                    None,
                    source_layer_index=layer_index + sliced.source_layer_start,
                )
                target = (
                    float(modulated[anchor].points[seam, 0]),
                    float(modulated[anchor].points[seam, 1]),
                )
            path = _joined_path(
                line,
                {
                    wall: wall_path(rings[wall], modulated[wall], 0, scale_layer=layer_index)
                    for wall in line.walls
                },
                {wall: walls[wall] for wall in line.walls},
                {wall: rings[wall].provenance.island_index for wall in line.walls},
                anchor,
                target,
                sliced.bead_width,
                corners={
                    wall: modulated[wall].corner_points
                    for wall in line.walls
                    if modulated[wall].corner_points
                },
            )
            if path is None:
                return None
            paths.append(path)
        joined_positions = {positions[wall] for line in join.lines for wall in line.walls}
        alone = tuple(
            ring for position, ring in enumerate(layer.rings) if position not in joined_positions
        )
        return tuple(paths), alone

    def lay_joined_lines(lines: Sequence[_RingPath], layer_index: int) -> None:
        """Lay a layer's lines through meeting walls, each its own run, nearest first."""

        waiting = list(lines)
        while waiting:
            here = None if current is None else (current.x, current.y)
            line_path = min(
                waiting,
                key=lambda item: (
                    0.0 if here is None else math.dist(here, (item.points[0].x, item.points[0].y))
                ),
            )
            waiting.remove(line_path)
            add_run(
                (line_path,),
                label=f"layer-{layer_index:05d}-joined-{len(lines) - len(waiting):03d}",
            )

    bottom_layers = pattern.settings.bottom_layers
    # Validation makes the two fill sources mutually exclusive — a filled
    # interior refuses a bottom outright — so one per-layer dict and one label
    # prefix serve both.  The bottom keeps its historical "bottom-..." run
    # labels, because a hollow job's G-code stroke ids are byte-pinned.
    interior_filled = pattern.settings.interior != "hollow"
    interior = build_interior_strokes(
        sliced,
        pattern.settings,
        modulated_by_address=modulated_by_address,
    )
    fill_by_layer: dict[int, list[_RingPath]] = {}
    # Interiors additionally group by the WALL island each stroke welds to, so a
    # layer costs one run per island instead of one run per stroke.
    fill_islands_by_layer: dict[int, dict[int, list[_RingPath]]] = {}
    # What the interior ACTUALLY answered when this emitter asked it for a weld,
    # keyed by ``(layer_index, island_index)`` — the pair its own proofs use.
    # A value is the exact array ``weld_route`` returned; ``None`` means we asked
    # and lifted; an ABSENT key means no fill-to-wall decision was ever put to
    # it here, and is never read as a refusal.  One decision per key: a layer is
    # sequenced once, so nothing overwrites an earlier answer.
    #
    # Declared out here rather than inside ``add_fill_then_wall`` because that
    # closure is called from both sequencing routes — the continuous band and
    # the layer-first walk — and the interior is asked once, at the end, with
    # everything they both chose.
    resolved_welds: dict[tuple[int, int], np.ndarray | None] = {}
    # The bottom's own parallel record: the same paths as ``fill_by_layer``, in
    # the same order, each still holding the material region and tolerance its
    # fill was proved with.  Sequencing reads it to prove the ONE connector the
    # bottom builder cannot see — the step out from the last stroke to that
    # island's own wall — and appending to both dicts on the same statement is
    # what makes the two impossible to drift apart.
    bottom_fills_by_layer: dict[int, list[_BottomFill]] = {}
    bottom_warnings: list[FormWarning] = []
    for entry in build_bottom_plan(
        sliced,
        bottom_layers=bottom_layers,
        overlap_fraction=pattern.settings.overlap_fraction,
        bottom_alternate=pattern.settings.bottom_alternate,
    ).strokes:
        bottom = entry.spiral
        bottom_points = tuple(
            _PathPoint(
                x=float(point[0]),
                y=float(point[1]),
                z=bottom.z,
                layer=bottom.bottom_layer_index,
                flow=bottom.flow_multiplier,
                extrusion_phase=0.0,
                comment=bottom.label,
            )
            for point in bottom.points
        )
        bottom_path = _RingPath(_bottom_seed_ring(sliced, entry), bottom_points)
        fill_by_layer.setdefault(bottom.bottom_layer_index, []).append(bottom_path)
        bottom_fills_by_layer.setdefault(bottom.bottom_layer_index, []).append(
            _BottomFill(path=bottom_path, plan=entry)
        )
    for stroke in interior.strokes:
        interior_points = tuple(
            _PathPoint(
                x=float(point[0]),
                y=float(point[1]),
                z=stroke.z,
                layer=stroke.layer_index,
                flow=stroke.flow_multiplier,
                extrusion_phase=0.0,
                comment=stroke.label,
            )
            for point in stroke.points
        )
        interior_path = _RingPath(
            _island_ring(sliced.layers[stroke.layer_index], stroke.island_index),
            interior_points,
        )
        fill_by_layer.setdefault(stroke.layer_index, []).append(interior_path)
        fill_islands_by_layer.setdefault(stroke.layer_index, {}).setdefault(
            stroke.island_index, []
        ).append(interior_path)

    # How far up the form fill reaches.  A bottom is the floor of a hollow
    # vessel and stops at its own layer count; an interior fills every layer it
    # was sliced for.
    fill_layers = len(sliced.layers) if interior_filled else bottom_layers
    # The last point of the wall a bottom layer was last joined to, so the next
    # bottom layer can tell that the nozzle still stands there.
    bottom_wall_end: _PathPoint | None = None
    # Whether a base was started on its rim (``rim_start``), which the stream
    # reports: only then is this job not the one laid without a ring.
    started_on_the_rim = False
    # Each base layer's wall line, where the route knows it better than the
    # wall path itself does: in Vase mode, the line its floor is filled inside
    # (weave_zblend.floor_line_xy) — a turn standing on something flat as laid,
    # lean and all, so the floor reaches under it; a turn standing on a climbing
    # turn at its own layer's height.  Any layer absent here takes its wall
    # path's first turn, which for a wall laid flat is that line already.
    floor_lines: dict[int, np.ndarray] = {}

    def add_fill_then_wall(
        layer_index: int,
        wall_paths: Iterable[_RingPath],
        *,
        label: str,
        walls_are_one_run: bool = True,
    ) -> tuple[_RingPath, ...]:
        """Emit one layer's fill before its wall without inventing a Z stack.

        ``walls_are_one_run`` says what shape ``wall_paths`` is, because the two
        shapes that reach here are not distinguishable from the argument alone
        and guessing wrong either shatters a coil or merges two islands.  True
        is a group that must be emitted in order as ONE run — the Z-blend
        branch's ``revolution_paths[layer_index:]`` and the continuous band's
        ``ring_paths[offset:]`` — where the only question is whether the fill
        leads it.  False is EVERY ring of the layer, from which the bottom
        picks the one belonging to the fill's own material region.

        Returns the wall paths this call did NOT emit, in their original
        relative order, so the caller can print the rest with its own labels.
        """

        nonlocal bottom_wall_end, started_on_the_rim
        fills = tuple(fill_by_layer.get(layer_index, ()))
        walls = tuple(wall_paths)
        if not fills:
            if interior_filled:
                # A layer whose EVERY island skipped arrives here with all of
                # its wall rings and no fill, and joining them in one run lays
                # an EXTRUDING connector from island to island.  Measured on
                # handStand_ex3.obj: layer 0 printed both islands' walls as
                # one chain with a 12.3 mm extruding connector, 0.9 mm of it
                # over open bed.  So each wall is its own run — the per-island
                # discipline the interior path keeps everywhere else — and
                # islands are reached by paste-safe travel instead.  (In the
                # continuous-band route an interior consumes every ring of the
                # band, so ``walls`` here is always a single ring and no coil
                # is ever split.)
                for path in walls:
                    add_run(
                        (path,),
                        label=f"{label}-island-{path.ring.provenance.island_index:03d}",
                    )
                return ()
            if walls_are_one_run:
                # The hollow path keeps the merged run byte-for-byte: it is the
                # historical continuous-wall behaviour, and the byte-pinned
                # goldens ride on it.
                add_run(walls, label=label)
                return ()
            # A layer-first bottom hands over EVERY ring, so merging them here
            # would lay island-to-island connectors for exactly the reason the
            # interior branch above refuses to.  Take one and hand the rest
            # back.  (Unreachable on a real form: every layer below
            # ``bottom_layers`` produces a region or the plan refuses first.)
            add_run(walls[:1], label=label)
            return walls[1:]
        if not interior_filled:
            # The bottom's sequencing, one MATERIAL REGION at a time: every
            # stroke of the region in turn, then that region's own wall welded
            # onto the last one — but only when the bead between them is proved
            # to stay inside that region's own clay, at the very tolerance its
            # strokes were proved with.
            #
            # The defect this replaces welded the layer's GLOBAL last fill to
            # whichever wall path the caller passed first.  Measured on the
            # two-island fixture: 51.5083 mm of EXTRUDING connector at layer 0,
            # from island 1's fill at (278.9750, 202.4279) to island 0's wall at
            # (227.4750, 201.5031), covered by neither region — a bead dragged
            # straight across the open bed between two separate lumps of clay.
            #
            # WALL SELECTION IS BY OWNERSHIP, NOT BY "OUTER".  A region owns its
            # outer ring AND every hole ring assigned to it, and the FIRST
            # passed path in that set leads.  That is deliberate and measured:
            # on layer 1 of the byte-pinned hollow-cylinder bottom the ring
            # nearest the nozzle is the HOLE, and the weld out to it is 2.5012
            # mm entirely inside the annulus.  It is the same lump of clay, so
            # it is a real weld; demanding the outer ring instead would re-pair
            # that layer and move a protected golden to no physical benefit.
            # What ownership DOES refuse is another island's wall, which is the
            # bug.
            bottom_fills = tuple(bottom_fills_by_layer.get(layer_index, ()))
            if len(bottom_fills) != len(fills):
                raise FormStackError(
                    f"bottom layer {layer_index + 1} has {len(fills)} fill strokes but "
                    f"{len(bottom_fills)} material-region proofs; a bottom weld may not be "
                    "sequenced without the region its fill was proved inside"
                )
            regions = _bottom_regions(bottom_fills)
            # Each region's fill is laid to END beside its own wall's start
            # (Pete asked, 2026-11-11, that every bottom be laid this way, with
            # no switch back to the old order): here, with the wall in
            # hand, a spiral is seated on the wall's own start — going in and
            # coming back out, so that it begins there too, or from the middle
            # outward where its floor refuses that — and rows are run whichever
            # way ends nearer it.  A spiral that begins beside a wall which has
            # just climbed to its height carries straight on from that wall as
            # the same run.  Any other first point is reached by the ordinary
            # lifted travel between runs, made before any of this layer's clay
            # is down.
            lead_region = None
            if walls_are_one_run and walls:
                lead_region = next(
                    (
                        position
                        for position, (plan, _paths) in enumerate(regions)
                        if walls[0].ring.provenance.island_index in plan.wall_island_indices
                    ),
                    None,
                )
                if lead_region is None:
                    raise FormStackError(
                        f"bottom layer {layer_index + 1} has a continuous wall starting on "
                        f"island {walls[0].ring.provenance.island_index}, which belongs to no "
                        "filled material region"
                    )
            consumed: set[int] = set()
            segment_number = 0

            def judge_steps(
                plan: BottomStroke,
                group: tuple[_RingPath, ...],
                region_fills: tuple[_RingPath, ...],
                *,
                returns: bool,
                leads: bool,
                inside_wall: bool = False,
            ) -> tuple[bool, bool, np.ndarray | None]:
                """Rule on the two steps between one region's fill and its wall.

                The answer is whether the fill carries straight on from the
                wall below as the same run, whether its step out is too long to
                be asked for at all, and the proved step out, or ``None`` for a
                lift.  ``returns`` is the planner's own word that the fill is a
                spiral that goes in and comes back out; ``leads`` that it is
                the first thing laid on this layer.
                """

                # A spiral that goes in and comes back out begins beside the
                # wall below it — and on a wall that climbs as it goes round,
                # that wall has just ended at this layer's own height.  Then
                # the nozzle need not lift at all: the step from the wall's end
                # to the spiral's first point is a short, level bead over the
                # finished layer, before any of this layer's clay is down, and
                # the spiral carries on as the same run.  It is a straight step
                # across the band the wall weaves through, like the step out of
                # a one-way spiral, and is held to the same two coil widths.
                # Anything else — a spiral that begins in the middle, a wall
                # that ended a layer lower, something laid in between — starts
                # its own run and is reached by the lifted travel it always
                # was.
                spiral_reach = _BOTTOM_OUTWARD_SPIRAL_REACH_COILS * sliced.bead_width
                carries_on = (
                    returns
                    and bool(group)
                    and leads
                    and layer_index > 0
                    and current is not None
                    and current is bottom_wall_end
                    and abs(region_fills[0].points[0].z - current.z)
                    <= _BOTTOM_CARRY_ON_LEVEL_SHARE
                    * (sliced.layers[layer_index].z - sliced.layers[layer_index - 1].z)
                    and math.hypot(
                        region_fills[0].points[0].x - current.x,
                        region_fills[0].points[0].y - current.y,
                    )
                    <= spiral_reach
                    and reaching_connector(
                        plan.region,
                        (region_fills[0].points[0].x, region_fills[0].points[0].y),
                        (current.x, current.y),
                        tolerance=plan.tolerance,
                    )
                    is not None
                )
                # A bead too long to be a weld would be printed
                # through this layer's own fresh fill, or across the open step
                # out to a wall swung far from it, so the nozzle lifts for it
                # instead.  A returning spiral ends on its outermost ring two
                # lines behind the wall's start by design, so that its first
                # bead covers the opening left in that ring; that sideways run
                # is no part of how far the wall has swung, and is allowed on
                # top of the reach.
                kept_apart = False
                if group:
                    sideways = (
                        RETURNING_SPIRAL_LEAD_SPACINGS
                        * sliced.bead_width
                        * (1.0 - pattern.settings.overlap_fraction)
                    )
                    reach = (
                        math.hypot(spiral_reach, sideways)
                        if returns
                        else spiral_reach
                        if plan.spiral.fill_kind == "spiral"
                        else _BOTTOM_OUTWARD_ROWS_REACH_COILS * sliced.bead_width
                    )
                    kept_apart = (
                        math.hypot(
                            group[0].points[0].x - region_fills[-1].points[-1].x,
                            group[0].points[0].y - region_fills[-1].points[-1].y,
                        )
                        > reach
                    )
                # The fill already ends
                # beside the wall's start, and a pattern can have swung that
                # start out past the outline, so the proof lets the bead leave
                # the region exactly as far as the wall it joins already has
                # and no farther.  A floor filled inside its own wall has that
                # wall for its edge, so its wall starts on that edge — or, where
                # the weave loops at a sharp hollow, just past it — and the step
                # to it may cut over the wall's own bead where the weave dents
                # the edge between them (``_inside_its_wall``).
                route = (
                    None
                    if not group or kept_apart
                    else _inside_its_wall(
                        plan.region,
                        (region_fills[-1].points[-1].x, region_fills[-1].points[-1].y),
                        (group[0].points[0].x, group[0].points[0].y),
                        bead_width=sliced.bead_width,
                        tolerance=plan.tolerance,
                    )
                    if inside_wall
                    else reaching_connector(
                        plan.region,
                        (region_fills[-1].points[-1].x, region_fills[-1].points[-1].y),
                        (group[0].points[0].x, group[0].points[0].y),
                        tolerance=plan.tolerance,
                    )
                )
                # A step out is a bead laid at layer height after everything
                # else on the layer, so the one thing it may never do is run
                # through the spiral it has just left.  The spiral's own
                # builder proves that for the wall start it was given; this is
                # the same question asked of the step actually about to be
                # laid.
                if (
                    route is not None
                    and plan.spiral.fill_kind == "spiral"
                    and _crosses_its_own_fill(region_fills[-1], route)
                ):
                    route = None
                return carries_on, kept_apart, route

            for position, (plan, region_fills) in enumerate(regions):
                if walls_are_one_run:
                    # Never filtered and never reordered: the established coil
                    # is emitted whole, from its own first ring, and only the
                    # fill-to-first-wall junction is proved.  Its later
                    # wall-to-wall continuations keep their own contract.
                    group = walls if position == lead_region else ()
                    consumed.update(range(len(walls)) if group else ())
                else:
                    index = next(
                        (
                            candidate
                            for candidate, path in enumerate(walls)
                            if candidate not in consumed
                            and path.ring.provenance.island_index in plan.wall_island_indices
                        ),
                        None,
                    )
                    group = () if index is None else (walls[index],)
                    if index is not None:
                        consumed.add(index)
                region_strokes = tuple(
                    item
                    for item in bottom_fills
                    if item.plan.outer_island_index == plan.outer_island_index
                )
                # Every floor is filled inside its own wall as laid, not to the
                # outline the plan had before any wall was known: a weave
                # swings the wall in and out across that outline, and a floor
                # filled to it would run out past the wall where it swings in
                # and leave a gap where it swings out.  A wall with no weave
                # that stands on the outline keeps the plan's own floor.
                seated_inside = False
                if group:
                    if walls_are_one_run:
                        line = floor_lines.get(layer_index)
                        wall_lines = {
                            group[0].ring.provenance.island_index: (
                                _first_turn(group[0]) if line is None else line
                            )
                        }
                    else:
                        wall_lines = {
                            path.ring.provenance.island_index: _first_turn(path)
                            for path in walls
                            if path.ring.provenance.island_index in plan.wall_island_indices
                        }
                    seated, kept_outline = _seated_fills(
                        sliced, region_strokes, wall_lines, settings=pattern.settings
                    )
                    if kept_outline:
                        bottom_warnings.append(_bottom_outline_warning(layer_index, plan))
                    if seated is not region_strokes:
                        region_strokes = seated
                        plan = next(
                            (item.plan for item in seated if not item.plan.side_lobe),
                            seated[0].plan,
                        )
                        region_fills = tuple(item.path for item in seated)
                        seated_inside = True
                # A lead-in ring can only run straight into a piece that
                # starts on its outside edge, and a floor laid before its wall
                # starts in its middle.  So on the print's first layer, under
                # two more bottom layers, the floor is laid off its wall
                # (Pete asked for the ring on three bottom layers on every
                # piece, 2026-12-03): the wall starts the piece on its rim,
                # the floor goes in and comes back out beside it, and the wall
                # carries on, ending where it always did, so every layer above
                # is laid exactly as before.  Where it cannot be laid so, the
                # layer is laid as before and the ring is left out.
                if (
                    rim_start
                    and layer_index == 0
                    and bottom_layers >= 3
                    and current is None
                    and group
                    and walls_are_one_run
                    and len(regions) == 1
                    and plan.spiral.fill_kind == "spiral"
                ):
                    # Whole first, as ``floor_from_the_rim`` lays it, and
                    # with slivers only under two floors that cover it all.
                    for buried in (False, True) if floors_above_cover(sliced) else (False,):
                        from_wall = _floor_from_its_wall(
                            sliced,
                            region_strokes,
                            group,
                            overlap_fraction=pattern.settings.overlap_fraction,
                            inside_wall=seated_inside,
                            buried=buried,
                        )
                        if from_wall is not None:
                            break
                    if from_wall is not None:
                        add_run(from_wall, label=label)
                        bottom_wall_end = from_wall[-1].points[-1]
                        started_on_the_rim = True
                        continue
                # The layer may be laid twice over: first as a spiral
                # that goes in and comes back out, and, where that one's step
                # out to the wall turns out not to be printable, again as the
                # spiral that closes every ring.  A returning spiral leaves its
                # outermost ring open where it meets the wall, and its step out
                # is part of what covers that opening; so one whose step is too
                # long, refused, or would cross its own floor is not laid with
                # a lift in the step's place.  It is not laid at all.
                returns = False
                if group:
                    wall_start = (group[0].points[0].x, group[0].points[0].y)
                    wall_onward = _a_little_farther_along(group[0], 2.0 * sliced.bead_width)
                    region_fills, returns = _bottom_fills_toward(
                        sliced,
                        region_strokes,
                        overlap_fraction=pattern.settings.overlap_fraction,
                        toward=wall_start,
                        onward=wall_onward,
                        wall=(
                            floor_lines.get(layer_index, _first_turn(group[0]))
                            if walls_are_one_run
                            else _first_turn(group[0])
                        ),
                    )
                carries_on, kept_apart, route = judge_steps(
                    plan,
                    group,
                    region_fills,
                    returns=returns,
                    leads=position == 0,
                    inside_wall=seated_inside,
                )
                if returns and route is None:
                    region_fills, returns = _bottom_fills_toward(
                        sliced,
                        region_strokes,
                        overlap_fraction=pattern.settings.overlap_fraction,
                        toward=wall_start,
                        onward=wall_onward,
                        returning=False,
                    )
                    carries_on, kept_apart, route = judge_steps(
                        plan,
                        group,
                        region_fills,
                        returns=returns,
                        leads=position == 0,
                        inside_wall=seated_inside,
                    )
                # Where the floor laid before its wall would cost a lift — the
                # step up a Layered bottom cannot carry on through, a pinched
                # floor's pieces, a wall that starts where no spiral sits
                # beside it — the floor is laid off its wall instead, each
                # piece where the wall first comes to it, and the layer stays
                # one line (Pete's mug, 2026-12-01).  Everywhere the floor
                # already joins its wall in one line nothing here runs.
                one_line = (
                    route is not None and len(region_fills) == 1 and (carries_on or current is None)
                )
                if (
                    not one_line
                    and group
                    and walls_are_one_run
                    and len(regions) == 1
                    and plan.spiral.fill_kind == "spiral"
                ):
                    from_wall = _floor_from_its_wall(
                        sliced,
                        region_strokes,
                        group,
                        overlap_fraction=pattern.settings.overlap_fraction,
                        inside_wall=seated_inside,
                    )
                    # A wall's layer change, printed as it always is between
                    # two turns of one wall.
                    steps_up = (
                        from_wall is not None
                        and current is not None
                        and current is bottom_wall_end
                        and math.hypot(
                            from_wall[0].points[0].x - current.x,
                            from_wall[0].points[0].y - current.y,
                        )
                        <= _BOTTOM_OUTWARD_SPIRAL_REACH_COILS * sliced.bead_width
                    )
                    if from_wall is not None and (steps_up or current is None):
                        add_run(from_wall, label=label, carry_on=steps_up)
                        # The last point laid: a turn held level for its floor
                        # is new points, not the ones ``group`` holds.
                        bottom_wall_end = from_wall[-1].points[-1]
                        continue
                    first = (
                        _first_floor_reaching_out(
                            sliced,
                            region_fills[-1],
                            plan,
                            group,
                            overlap_fraction=pattern.settings.overlap_fraction,
                            inside_wall=seated_inside,
                        )
                        if current is None
                        and len(region_strokes) == 1
                        and len(region_fills) == 1
                        and not returns
                        else None
                    )
                    if first is not None:
                        add_run(first, label=label)
                        bottom_wall_end = group[-1].points[-1]
                        continue
                # The route is measured, then discarded: its two points ARE the
                # two the run already joins, so a proved junction injects
                # nothing and emits exactly the moves it always did.
                welded = route is not None
                standalone = region_fills[:-1] if welded else region_fills
                for fill in standalone:
                    add_run(
                        (fill,),
                        label=f"bottom-{layer_index:03d}-segment-{segment_number:03d}",
                        carry_on=carries_on,
                    )
                    carries_on = False
                    segment_number += 1
                run_label = (
                    label if len(regions) == 1 else f"{label}-island-{plan.outer_island_index:03d}"
                )
                if welded:
                    add_run((region_fills[-1], *group), label=run_label, carry_on=carries_on)
                    bottom_wall_end = group[-1].points[-1]
                elif group:
                    # Refused: the fill run ended above, and ``add_run`` lays the
                    # paste-safe lift, traverse and approach it already lays
                    # between runs.  No new travel code, and no bead over a void.
                    add_run(group, label=run_label)
                    bottom_wall_end = group[-1].points[-1]
                    if not kept_apart:
                        bottom_warnings.append(_bottom_unwelded_wall_warning(layer_index, plan))
                    elif plan.spiral.fill_kind == "spiral":
                        # Rows that stop far from the seam lift by design.  A
                        # spiral is meant to END beside its wall, so one that
                        # could not — a wall swung far out at its seam, or a
                        # spiral that could not be seated there — is not the
                        # plan and says so.
                        bottom_warnings.append(
                            _bottom_unwelded_wall_warning(layer_index, plan, too_far=True)
                        )
            return tuple(path for position, path in enumerate(walls) if position not in consumed)
        # Per-island weld: fill island 0, weld wall 0, travel to island 1, fill,
        # weld wall 1.  That is one run per island rather than one per stroke,
        # which is what holds a layer's travels down to its island count.
        remaining = list(walls)
        for island_index, island_fills in fill_islands_by_layer.get(layer_index, {}).items():
            island_walls = tuple(
                path for path in remaining if path.ring.provenance.island_index == island_index
            )
            for path in island_walls:
                remaining.remove(path)
            # Welding lays a bead all the way from the last fill point to the
            # wall seam, so the interior is asked for the PATH that bead takes,
            # against the very polygon and tolerance its own fill was proved
            # with.  A dense island hands back the straight chord it always
            # laid; a sparse one hands back the ride along its inset boundary,
            # because a straight chord there would cross the open lattice.  The
            # sequencer does not choose between them and could not: which is
            # honest depends on where the material is, and that is not knowable
            # here.
            #
            # A route of None lifts and travels instead.  That is the fallback
            # and not the rule — a paste extruder cannot retract, so every stop
            # oozes and every restart lands a gap and then a blob, and a layer
            # is meant to lift exactly once, on the hop to the next layer.
            last_fill = island_fills[-1]
            if island_walls:
                route = interior.weld_route(
                    layer_index,
                    island_index,
                    (last_fill.points[-1].x, last_fill.points[-1].y),
                    (island_walls[0].points[0].x, island_walls[0].points[0].y),
                )
                # Recorded HERE: on the line after the answer, and before
                # ``_extended_path`` below folds ``route[1:-1]`` into the fill
                # path.  Afterwards there is no route left to record — a
                # two-point route extends nothing and leaves no trace at all,
                # and recovering the others from the rewritten path would mean
                # re-assembling the weld from sequencing state, which is a
                # second opinion about geometry this module does not own.
                resolved_welds[(layer_index, island_index)] = route
            else:
                # No wall of this island's own on this layer, so no fill-to-wall
                # decision was ever put to the interior.  The key stays ABSENT.
                # Writing None here would say the emitter asked and lifted at a
                # seam, and there is no seam here to lift at.
                route = None
            welded = route is not None
            if route is not None and len(route) > 2:
                # The route's two ends are the points already being joined, so
                # only what lies BETWEEN them is new deposition.  A dense weld
                # has nothing between and extends nothing, which is what keeps
                # the solid and bottom goldens byte for byte where they were.
                last_fill = _extended_path(last_fill, route[1:-1])
            standalone = island_fills[:-1] if welded else island_fills
            for segment_index, fill in enumerate(standalone):
                add_run(
                    (fill,),
                    label=(
                        f"interior-{layer_index:03d}-island-{island_index:03d}"
                        f"-segment-{segment_index:03d}"
                    ),
                )
            if welded:
                add_run((last_fill, *island_walls), label=f"{label}-island-{island_index:03d}")
            else:
                add_run(island_walls, label=f"{label}-island-{island_index:03d}")
        # A wall ring with no fill of its own — the ring around a hole — still
        # prints, and it gets its own run: welding it onto another island's run
        # would drag a bead across the void between them.
        for path in remaining:
            add_run(
                (path,),
                label=f"{label}-island-{path.ring.provenance.island_index:03d}",
            )
        # The interior consumes every ring of the layer itself, welded or as its
        # own run, so it never hands one back.
        return ()

    def base_takes_turns(walls_by_layer: Sequence[tuple[_RingPath, ...]]) -> bool:
        """Whether this base is laid taking turns, with its walls in hand.

        ``takes_turns`` reads the slice and settings; this also asks that each
        base layer's plan is the one spiral that implies and that every layer
        has its wall, so nothing below can be asked to lay what is not there.
        """

        count = len(walls_by_layer)
        if count != bottom_layers or count == 0 or interior_filled:
            return False
        if not takes_turns(
            sliced,
            bottom_layers=bottom_layers,
            bottom_alternate=pattern.settings.bottom_alternate,
            overlap_fraction=pattern.settings.overlap_fraction,
        ):
            return False
        for layer_index, walls in enumerate(walls_by_layer):
            items = bottom_fills_by_layer.get(layer_index, ())
            if (
                not walls
                or len(items) != 1
                or items[0].plan.spiral.fill_kind != "spiral"
                or walls[0].ring.provenance.island_index != items[0].plan.outer_island_index
            ):
                return False
        # A floor laid after its wall turn must not be laid below any of that
        # turn, or the clay would go down: every turn under the top base layer
        # stands at its own layer's height, which Profile blend's relief does
        # not, unless the base sits in its flat foot.
        return not _base_turns_lifted(sliced, walls_by_layer)

    def add_base_in_turns(walls_by_layer: Sequence[tuple[_RingPath, ...]], *, label: str) -> None:
        """Lay the whole base taking turns: rim to centre, then centre to rim.

        The top base layer always runs centre to rim, so
        it ends beside the start of the wall that carries on up the pot; below
        it the layers alternate.  A layer laid rim to centre puts its wall turn
        down first and starts its floor beside where that turn ended.  A layer
        laid centre to rim starts in the middle, where the layer below ended,
        and finishes beside its own wall's start, and that wall follows.  So
        each layer starts where the one before it ended, and the only travel
        is the one to the start of the print.

        Every floor is a one-way spiral filled inside its own wall as laid: one
        smooth spiral where it takes one, closed rings where it does not.  Every
        step between two pieces is printed when it is short and stays in clay —
        the floor's own area, or the wall's own bead — and the nozzle lifts for
        it otherwise, and says so.  A step up between two walls is
        printed as a wall's layer change always is.

        The caller has asked ``base_takes_turns``; in Vase mode the turns under
        the top base layer are level, so no floor is ever laid beside a wall
        taller than itself.
        """

        nonlocal bottom_wall_end, started_on_the_rim
        count = len(walls_by_layer)
        reach = _BOTTOM_OUTWARD_SPIRAL_REACH_COILS * sliced.bead_width
        # The first floor of a base started on its rim steps out as far as
        # ``floor_from_the_rim`` proved it may, and is held to that here.
        reach_out = _rim_step_out_reach(sliced.bead_width, pattern.settings.overlap_fraction)
        returning_floors: set[int] = set()
        floors: list[_RingPath] = []
        plans: list[BottomStroke] = []
        areas: list[Polygon] = []
        lines: list[np.ndarray] = []
        floor_regions: list[Polygon | None] = []
        inward = [(count - 1 - layer_index) % 2 == 1 for layer_index in range(count)]
        # An odd count starts in the middle of the first floor, because each
        # floor laid one way ends where the next begins and the top one must
        # end at the rim.  Asked to start on the rim (a lead-in ring, Pete,
        # 2026-12-03), the first layer lays its wall turn first and then its
        # floor going in and coming back out beside where that turn ended, so
        # the layer starts and ends on the rim and every layer above is laid
        # exactly as before.  Never with one bottom layer: its only floor is
        # the one the pot shows inside.
        from_the_rim = rim_start and count >= 3 and count % 2 == 1
        for layer_index, walls in enumerate(walls_by_layer):
            check_cancelled()
            (item,) = bottom_fills_by_layer[layer_index]
            plan = item.plan
            line = floor_lines.get(layer_index)
            if line is None:
                line = _first_turn(walls[0])
            region, kept_outline = wall_floor_region(
                sliced, plan, walls={plan.outer_island_index: line}
            )
            returned = None
            if layer_index == 0 and from_the_rim:
                end, start = walls[-1].points[-1], walls[0].points[0]
                returned = floor_from_the_rim(
                    sliced,
                    plan,
                    region,
                    end=(end.x, end.y),
                    wall=line,
                    above=_first_turn(walls_by_layer[1][0]),
                    overlap_fraction=pattern.settings.overlap_fraction,
                    one_way_seat=(start.x, start.y),
                )
            if returned is not None:
                points, area = returned
                inward[layer_index] = True
                returning_floors.add(layer_index)
                started_on_the_rim = True
            else:
                seat = walls[-1].points[-1] if inward[layer_index] else walls[0].points[0]
                points, area = _one_way_spiral(
                    sliced,
                    plan,
                    region,
                    seat=(seat.x, seat.y),
                    overlap_fraction=pattern.settings.overlap_fraction,
                )
                if not inward[layer_index]:
                    points = points[::-1]
            floor_regions.append(region)
            if kept_outline or (region is not None and area is plan.region):
                bottom_warnings.append(_bottom_outline_warning(layer_index, plan))
            template = item.path.points[0]
            floors.append(
                _RingPath(
                    item.path.ring,
                    tuple(replace(template, x=float(x), y=float(y)) for x, y in points),
                )
            )
            plans.append(plan)
            areas.append(area)
            lines.append(line)

        # The step up from one floor's middle to the next is printed rising, and
        # the floor it climbs into is laid after it.  Where the straight step
        # would cross either floor's line on its way — the end of the lower
        # spiral curling past it, or the start of the upper one curling back
        # across it — each floor is cut where the step first meets it instead,
        # so the step joins the two lines and runs over neither.
        # Never more than one line spacing of either floor is cut: a step that
        # would cross more of it than that lifts instead.
        # A step that is lifted after all crosses nothing, so its floors keep
        # every bit of their spirals.
        spacing = sliced.bead_width * (1.0 - pattern.settings.overlap_fraction)
        centre_steps: dict[int, bool] = {}
        for layer_index in range(count - 1):
            if inward[layer_index] and not inward[layer_index + 1]:
                lower, upper, met = _meet_without_crossing(
                    floors[layer_index].points,
                    floors[layer_index + 1].points,
                    most=spacing,
                )
                step_route = ((lower[-1].x, lower[-1].y), (upper[0].x, upper[0].y))
                printed = (
                    met
                    and _centre_step_up(
                        step_route,
                        (areas[layer_index], areas[layer_index + 1]),
                        tolerances=(
                            plans[layer_index].tolerance,
                            plans[layer_index + 1].tolerance,
                        ),
                        reach=reach,
                    )
                    and _cut_leaves_no_bare_floor(
                        (
                            (floors[layer_index].points, lower, areas[layer_index]),
                            (floors[layer_index + 1].points, upper, areas[layer_index + 1]),
                        ),
                        step_route,
                        cover=sliced.bead_width / 2.0,
                    )
                )
                if printed:
                    floors[layer_index] = _RingPath(floors[layer_index].ring, lower)
                    floors[layer_index + 1] = _RingPath(floors[layer_index + 1].ring, upper)
                centre_steps[layer_index + 1] = printed

        def step(start: _PathPoint, end: _PathPoint) -> tuple[tuple[float, float], ...]:
            return ((start.x, start.y), (end.x, end.y))

        # Each piece in print order, and whether the step into it is printed.
        calls: list[tuple[tuple[_RingPath, ...], bool]] = []
        previous: tuple[str, int] | None = None
        for layer_index in range(count):
            order = ("wall", "floor") if inward[layer_index] else ("floor", "wall")
            for kind in order:
                paths = walls_by_layer[layer_index] if kind == "wall" else (floors[layer_index],)
                joined = False
                warning: FormWarning | None = None
                if previous is not None:
                    before_kind, before_layer = previous
                    if before_kind == "wall" and kind == "wall":
                        joined = True
                    elif before_kind == "wall":
                        # The wall turn just laid, to the rim of its own floor.
                        joined = _wall_step_in(
                            step(walls_by_layer[before_layer][-1].points[-1], paths[0].points[0]),
                            areas[layer_index],
                            lines[layer_index],
                            bead_width=sliced.bead_width,
                            tolerance=plans[layer_index].tolerance,
                            reach=reach,
                        )
                        if not joined:
                            warning = _bottom_base_lift_warning(
                                layer_index, plans[layer_index], "wall_to_floor"
                            )
                    elif kind == "floor":
                        # The middle of one floor, up to the middle of the next,
                        # decided with the cut above.
                        joined = centre_steps.get(layer_index, False)
                        if not joined:
                            warning = _bottom_base_lift_warning(
                                layer_index, plans[layer_index], "floor_to_floor"
                            )
                    else:
                        # The rim of a floor, out to its own wall's start: the
                        # step out every spiral laid outward has, proved the
                        # same way, against the floor it leaves.
                        route = step(floors[before_layer].points[-1], paths[0].points[0])
                        joined = _floor_step_out(
                            route,
                            floors[before_layer],
                            areas[before_layer],
                            bead_width=sliced.bead_width,
                            tolerance=plans[before_layer].tolerance,
                            reach=reach_out if before_layer in returning_floors else reach,
                            # Half a coil past the outline is not the wall's
                            # bead where the floor kept the outline.
                            edge_is_wall=areas[before_layer] is not plans[before_layer].region,
                        )
                        if not joined and before_layer == 0 and len(calls) == 1 and current is None:
                            # The print's first floor, with its wall starting
                            # out on a sliver too thin for a ring (one bottom
                            # layer on Pete's mug, 2026-12-01).

                            def again(toward: tuple[float, float]) -> np.ndarray | None:
                                points, filled = _one_way_spiral(
                                    sliced,
                                    plans[0],
                                    floor_regions[0],
                                    seat=toward,
                                    overlap_fraction=pattern.settings.overlap_fraction,
                                )
                                # The same floor, filled anew: the area is
                                # rebuilt each time, so compare it by shape.
                                same = filled is areas[0] or filled.equals(areas[0])
                                return points[::-1] if same else None

                            reached = _first_floor_reaching_out(
                                sliced,
                                floors[0],
                                plans[0],
                                walls_by_layer[0],
                                overlap_fraction=pattern.settings.overlap_fraction,
                                inside_wall=areas[0] is not plans[0].region,
                                area=areas[0],
                                reseat=again,
                            )
                            if reached is not None:
                                floors[0] = reached[0]
                                calls[-1] = ((reached[0],), calls[-1][1])
                                joined = True
                        if not joined:
                            warning = _bottom_unwelded_wall_warning(
                                before_layer, plans[before_layer]
                            )
                if warning is not None:
                    bottom_warnings.append(warning)
                if joined and kind == "wall" and previous is not None and previous[0] == "wall":
                    calls[-1] = (calls[-1][0] + paths, calls[-1][1])
                else:
                    calls.append((paths, joined))
                previous = (kind, layer_index)
        for position, (paths, joined) in enumerate(calls):
            add_run(
                paths,
                label=label if position == 0 else f"{label}-segment-{position:03d}",
                carry_on=joined,
            )
        bottom_wall_end = walls_by_layer[-1][-1].points[-1]

    if pattern.settings.z_blend:
        blended = zblend_path if zblend_path is not None else build_zblend_path(sliced, pattern)
        top_follow_active = blended.top_follow is not None
        # Only top-follow writes per-sample coordinates into the print file.
        # For ordinary spirals only the ends of level base turns are special.
        level_ends = {id(lap.points[-1]) for lap in blended.revolutions if lap.is_level_base}
        if top_follow_active:
            point_locations = {
                id(point): (revolution.index, sample_index)
                for revolution in blended.revolutions
                for sample_index, point in enumerate(revolution.points)
            }
        previous_phase: float | None = None
        previous_curvature_flow = 1.0
        previous_thickness_flow = 1.0
        previous_image_flow = 0.0
        revolution_paths: list[_RingPath] = []
        if bottom_layers == 0:
            point_groups = ((blended.revolutions[0].source_layer_index, blended.points),)
        else:
            if bottom_layers > len(blended.revolutions):
                raise FormStackError(
                    f"{bottom_layers} bottom layers exceed the {len(blended.revolutions)} "
                    "printable continuous wall revolutions"
                )
            groups: list[tuple[int, tuple[ZBlendPoint, ...]]] = []
            for layer_index in range(bottom_layers):
                revolution = blended.revolutions[layer_index]
                if layer_index < bottom_layers - 1:
                    # A level base turn ends a layer below the turn above it
                    # and shares no point with it, so it keeps its last one.
                    geometry = (
                        revolution.points if revolution.is_level_base else revolution.points[:-1]
                    )
                else:
                    geometry = revolution.points + tuple(
                        point
                        for later in blended.revolutions[layer_index + 1 :]
                        for point in later.points[1:]
                    )
                groups.append((revolution.source_layer_index, geometry))
            point_groups = tuple(groups)
        # What the extra weaves' clay adds from each point to the next, summed
        # in the weaves' order: each one's exact segment average times the
        # mean of its own Clay along the wall at the two ends, as Weave 1's
        # is, the whole spiral at a time (multi-weave plan §5), the same
        # values as one point at a time.  ``spiral_step`` counts the points
        # already joined.
        extra_spiral_flows: list[float] = []
        spiral_step = 0
        if extra_tracks:
            sequence = [point for _group_layer, group in point_groups for point in group]
            spiral_flow = np.zeros(max(0, len(sequence) - 1), dtype=np.float64)
            for extra_index in extra_tracks:
                spiral_phases = np.fromiter(
                    (point.extra_weaves[extra_index].extrusion_phase for point in sequence),
                    dtype=np.float64,
                    count=len(sequence),
                )
                spiral_scales = np.fromiter(
                    (point.extra_weaves[extra_index].pattern_scale for point in sequence[1:]),
                    dtype=np.float64,
                    count=len(sequence) - 1,
                )
                spiral_clay = average_curve_spans(
                    extras[extra_index].extrusion, spiral_phases[:-1], spiral_phases[1:]
                )
                if has_wall_clay(extras[extra_index]):
                    # Each point's own Clay along the wall, and the one before
                    # it, as Weave 1's previous_curvature_flow is carried.
                    spiral_lobes = np.fromiter(
                        (
                            point.extra_weaves[extra_index].curvature_flow_scale
                            for point in sequence
                        ),
                        dtype=np.float64,
                        count=len(sequence),
                    )
                    spiral_clay = spiral_clay * 0.5 * (spiral_lobes[:-1] + spiral_lobes[1:])
                spiral_flow += spiral_scales * (spiral_clay - 1.0)
            extra_spiral_flows = spiral_flow.tolist()
        for source_layer_index, geometry_points in point_groups:
            path_points: list[_PathPoint] = []
            for position, point in enumerate(geometry_points):
                if position % 2048 == 0:
                    check_cancelled()
                if top_follow_active:
                    revolution_index, sample_index = point_locations[id(point)]
                flow = point.extrusion_multiplier
                if previous_phase is not None:
                    pattern_flow = 1.0 + point.pattern_scale * (
                        average_curve(
                            weave_one.extrusion,
                            previous_phase,
                            point.extrusion_phase,
                        )
                        * 0.5
                        * (previous_curvature_flow + point.curvature_flow_scale)
                        - 1.0
                    )
                    added = 0.0
                    if extra_tracks:
                        # Each extra weave's exact segment average is added
                        # after Weave 1's, and only then held.
                        added = extra_spiral_flows[spiral_step]
                        if not pattern.images:
                            pattern_flow = held_flow(pattern_flow, added)
                        spiral_step += 1
                    if pattern.images:
                        pattern_flow = held_flow(
                            pattern_flow,
                            added + 0.5 * (previous_image_flow + point.image_flow_delta),
                        )
                    # Layer rhythm neutralizes the decorative pattern only.
                    # Top-follow thickness compensation is structural and must
                    # remain active on a deliberately plain revolution.
                    flow = (
                        pattern_flow * 0.5 * (previous_thickness_flow + point.thickness_flow_scale)
                    )
                layer = (
                    point.target_layer_index
                    if point.revolution_u == 1.0 and id(point) not in level_ends
                    else point.source_layer_index
                )
                path_points.append(
                    _PathPoint(
                        x=point.x,
                        y=point.y,
                        z=point.z,
                        layer=layer,
                        flow=float(flow),
                        image_flow_delta=point.image_flow_delta,
                        extrusion_phase=point.extrusion_phase,
                        comment=(
                            "weave level rim"
                            if point.is_level_rim
                            else "weave crown"
                            if point.is_crown
                            else "weave top-follow wall"
                            if top_follow_active
                            else "weave profile z-blend wall"
                            if pattern.settings.profile_blend
                            else "weave z-blend wall"
                        ),
                        metadata=(
                            (
                                ("zblend_revolution", revolution_index),
                                ("zblend_sample", sample_index),
                            )
                            if top_follow_active
                            else ()
                        ),
                        pattern_scale=point.pattern_scale,
                        # So a later path's join in ``add_run`` adds the
                        # extra weaves' clay as it does on a layered wall.
                        extra_extrusion_phases=(
                            ()
                            if not point.extra_weaves
                            else tuple(extra.extrusion_phase for extra in point.extra_weaves)
                        ),
                        extra_pattern_scales=(
                            ()
                            if not point.extra_weaves
                            else tuple(extra.pattern_scale for extra in point.extra_weaves)
                        ),
                    )
                )
                previous_phase = point.extrusion_phase
                previous_curvature_flow = point.curvature_flow_scale
                previous_thickness_flow = point.thickness_flow_scale
                previous_image_flow = point.image_flow_delta
            seed_layer = min(source_layer_index, len(sliced.layers) - 1)
            revolution_paths.append(
                _RingPath(sliced.layers[seed_layer].rings[0], tuple(path_points))
            )
        # A continuous-Z wall is one unbroken coil, which validation already
        # refuses to combine with a filled interior, so this branch only ever
        # sees a bottom and its revolution groups always start at layer 0.
        consumed = bottom_layers
        for layer_index in range(max(1, consumed)):
            floor = vase_floor(sliced, blended, layer_index, pattern)
            floor_lines[layer_index] = floor.xy
            if floor.perimeter_flow is not None:
                revolution_paths[layer_index] = _with_base_perimeter(
                    revolution_paths[layer_index], floor
                )
        in_turns = [(revolution_paths[layer_index],) for layer_index in range(consumed)]
        if consumed and blended.level_base_count == consumed - 1 and base_takes_turns(in_turns):
            add_base_in_turns(in_turns, label="zblend-wall-base-in-turns")
            consumed_by_layers = 0
        else:
            consumed_by_layers = consumed
            # A base that would take turns but for a split top Z-blend follows:
            # the turns under it must stay climbing for the rim's own climb
            # rule, so it is laid one layer at a time, and says why.
            if consumed >= 2 and takes_turns(
                sliced,
                bottom_layers=bottom_layers,
                bottom_alternate=pattern.settings.bottom_alternate,
                overlap_fraction=pattern.settings.overlap_fraction,
            ):
                if blended.top_follow is not None:
                    bottom_warnings.append(_bottom_layer_by_layer_warning("split_top"))
                elif any(
                    point.profile_z_offset != 0.0
                    for revolution in blended.revolutions[: consumed - 1]
                    for point in revolution.points
                ):
                    bottom_warnings.append(_bottom_layer_by_layer_warning("relief"))
        for layer_index in range(consumed_by_layers):
            walls = (
                revolution_paths[layer_index:]
                if layer_index == consumed - 1
                else (revolution_paths[layer_index],)
            )
            leftover = add_fill_then_wall(
                layer_index,
                walls,
                label=f"zblend-wall-layer-{layer_index:03d}",
                walls_are_one_run=True,
            )
            if leftover:
                raise FormStackError(
                    f"bottom layer {layer_index + 1} left {len(leftover)} continuous "
                    "z-blend revolutions unprinted"
                )
        if consumed == 0:
            add_run(revolution_paths, label="zblend-wall")
        top_follow_warnings: list[FormWarning] = []
        slope_multiplier = pattern.settings.top_follow_slope_multiplier
        if blended.top_follow is not None and blended.top_follow.omitted:
            requested_z = [point[2] for point in blended.top_follow.requested]
            requested_swing = max(requested_z) - min(requested_z)
            supported_swing = max(blended.top_follow.supported_z_offsets) - min(
                blended.top_follow.supported_z_offsets
            )
            first_ghost = blended.top_follow.ghost_segments[0][0]
            # What happened to the clay, in the studio's own words: the rim it
            # was asked for, the rim this wall can hold up, and where the rest
            # of the shape went.
            reach_description = (
                "Even with Z-blend reach opened up, this wall holds "
                if slope_multiplier > 1.0
                else "At this coil width and layer height the wall holds "
            )
            top_follow_warnings.append(
                FormWarning(
                    code=FormWarningCode.TOP_FOLLOW_LIMIT,
                    severity=Severity.WARNING,
                    message=(
                        f"The rim was asked to rise and fall {requested_swing:.2f} mm "
                        f"across this form. {reach_description}"
                        f"{supported_swing:.2f} mm, so the rim follows the form that far "
                        "and the rest of it stays a faded ghost — that part is not printed."
                    ),
                    point=Point(first_ghost[0], first_ghost[1]),
                )
            )
        if blended.top_follow is not None and blended.top_follow.slope_headroom > 0.0:
            top_follow_warnings.append(
                FormWarning(
                    code=FormWarningCode.TOP_FOLLOW_EASED,
                    severity=Severity.WARNING,
                    message="Z-blend was eased slightly to stay within the climb limit.",
                )
            )
        if blended.top_follow is not None and slope_multiplier > 1.0:
            slope_ratio = (
                SLOPE_MAX_RATIO * slope_multiplier * sliced.layer_height / sliced.bead_width
            )
            angle_degrees = math.degrees(math.atan(slope_ratio))
            top_follow_warnings.append(
                FormWarning(
                    code=FormWarningCode.TOP_FOLLOW_EXPERIMENTAL,
                    severity=Severity.WARNING,
                    message=(
                        f"Z-blend reach {slope_multiplier:.2f}\N{MULTIPLICATION SIGN} lets the "
                        f"coil climb up to {angle_degrees:.1f}\N{DEGREE SIGN} as it travels "
                        "round the form, with that much less clay under it to hold it up. "
                        "Nothing here has been tried on your clay at that angle — print a "
                        "short test piece before the whole form."
                    ),
                )
            )
        # NO interior warnings here, and no second place to resolve a weld.
        # ``validate_weave_settings`` refuses a filled interior outright whenever
        # ``z_blend`` is set, so ``interior`` on this path is always the frozen
        # hollow default — no strokes, no warnings, no support context — and the
        # only fill this branch sequences is a bottom, whose islands never enter
        # the per-island weld loop.  A resolution call here could therefore only
        # ever be dead, and having one would tell the next reader that a filled
        # interior can reach this return.
        return MoveStream(
            job_id=job_id or f"weave-{sliced.id}",
            profile_name=profile.name,
            moves=tuple(moves),
            warnings=tuple(
                _adapt_warning(
                    item,
                    sliced,
                )
                # Bottom warnings DO reach this return.  A Z-blend bottom leaves
                # here and nowhere else, so a refused bottom weld collected in
                # the shared closure would be silently dropped for exactly the
                # forms this branch sequences.
                for item in (
                    *sliced.warnings,
                    *analysis_warnings,
                    *_sorted_bottom_warnings(bottom_warnings),
                    *top_follow_warnings,
                )
            ),
            nominal_label=f"Weave mesh — {sliced.source_path.name}",
            started_on_the_rim=started_on_the_rim,
        )

    # What the thread had to say about the stretches it ran through, and about
    # any stretch it tried and could not hold.  Scope — hollow, a seam the artist
    # placed, more than one ring a layer — is silent by design; a stretch the
    # route TRIED and could not hold is not.
    thread_warnings: list[FormWarning] = []
    # The layers a one-line wall tile's line could not carry on into.
    line_breaks: list[int] = []

    def one_piece(band: WallBand) -> bool:
        """One closed ring on every layer of the band: one piece, all the way up it."""

        if band.ring_count != 1 or not band.tracks:
            return False
        return all(by_address[address].closed for address in band.tracks[0].rings)

    def thread_groups() -> tuple[tuple[bool, tuple[WallBand, ...]], ...]:
        """The form's bands in print order, grouped by whether one thread runs through them.

        A stretch is every band in a row that is one piece all the way up.  The
        thread runs through each stretch on its own; the bands between them —
        two pieces side by side, a ring around a hole, an open contour — keep
        the layer-first order they always had.  The join between a stretch and
        its neighbour is an ordinary crossing between pieces.  A form that is
        one piece all the way up is a single stretch, printed exactly as it
        always was.  Before this, one band of two pieces anywhere handed every
        layer of the form to the travelling route, so Pete's head job lifted
        and crossed the piece on 89 layers that were one piece.
        """

        bands = tuple(sliced.wall_bands)
        # CHAINED only, for v1.  This route seats each wall's seam where that
        # layer's ribs ended, because it welds and then climbs from that same
        # column — which is exactly what a chained seam already asks for.  A
        # PINNED seam is placed by the artist and must be left where they put
        # it, so the weld back to it becomes a lap rather than a step; a
        # SCATTER seam moves every layer by design.  Both are printable, and
        # both need their own answer.  Pete's 2026-08-04 scope ruling defers
        # every-seam-policy coverage: deferred, not deleted.
        if not interior_filled or pattern.settings.seam is not SeamPolicy.CHAINED:
            return ((False, bands),)
        groups: list[tuple[bool, list[WallBand]]] = []
        for band in bands:
            threaded = one_piece(band)
            if groups and groups[-1][0] is threaded:
                groups[-1][1].append(band)
            else:
                groups.append((threaded, [band]))
        return tuple((threaded, tuple(members)) for threaded, members in groups)

    def clay_below(ring: Ring) -> tuple[np.ndarray | None, tuple[np.ndarray, ...]]:
        """The wall and the clay the layer under ``ring`` actually laid.

        A stretch that starts above two pieces has no thread below it to
        inherit: the layer below was printed piece by piece and is already in
        ``moves``.  So the clay this layer's links are proved against is read
        back from exactly what was printed there, run by run, and the wall it
        stands on is the ring below that this one covers most.  If it covers
        none, there is no wall to stand on and every link on the layer cuts,
        by name — never a bead struck across the open fill.
        """

        below = ring.provenance.layer_index - 1
        paths: list[list[tuple[float, float]]] = []
        run: str | None = None
        for move in moves:
            if (
                move.kind is not MoveKind.PRINT
                or move.layer_index != below
                or move.x is None
                or move.y is None
            ):
                run = None
                continue
            if run != move.stroke_id:
                paths.append([])
                run = move.stroke_id
            paths[-1].append((move.x, move.y))
        deposition = tuple(np.asarray(path, dtype=np.float64) for path in paths if len(path) >= 2)
        upper = material_extent(
            np.asarray(modulated_by_address[ring.provenance].points, dtype=np.float64)
        )
        wall: np.ndarray | None = None
        covered = 0.0
        if upper is not None:
            for candidate in sliced.layers[below].rings:
                if not candidate.closed or candidate.is_hole:
                    continue
                points = np.asarray(
                    modulated_by_address[candidate.provenance].points, dtype=np.float64
                )
                region = material_extent(points)
                if region is None:
                    continue
                overlap = float(region.intersection(upper).area)
                if overlap > covered:
                    wall, covered = points, overlap
        return wall, deposition

    def continuous_thread_paths(
        bands: Sequence[WallBand],
        *,
        whole_form: bool,
        leaving_to: np.ndarray | None = None,
    ) -> tuple[list[list[_RingPath]], dict[tuple[int, int], np.ndarray], list[_ThreadBreak]] | None:
        """The thread through every layer of a stretch of one-piece bands."""

        return thread_through(
            [by_address[address] for band in bands for address in band.tracks[0].rings],
            whole_form=whole_form,
            leaving_to=leaving_to,
        )

    def thread_through(
        rings: list[Ring],
        *,
        whole_form: bool,
        column: bool = False,
        leaving_to: np.ndarray | None = None,
    ) -> tuple[list[list[_RingPath]], dict[tuple[int, int], np.ndarray], list[_ThreadBreak]] | None:
        """The deposited thread through one stretch of one-piece layers, in segments.

        A piece that wants sparse structural webbing is printed the way a
        potter coils one: the head never leaves the clay.  Each layer finishes
        its wall at a seam, climbs vertically at that exact column while still
        depositing, opens the next layer's fill from that column, traverses it,
        welds to the next wall, and goes round again.

        Laying is one pass in deposition order and its whole state is the
        climb column: the fill trail's two ends are the candidates for each
        join, and :func:`choose_layer_entry` picks between them and constructs
        the coil that reaches the winner.  That pass takes the nearest piece
        next.  Where the stretch is not a whole form and that order breaks, the
        stretch is planned (:func:`~clayline.weave_thread_plan.plan_stretch`) and
        laid again in the planned order, through the same proofs; the plan is
        kept only if every join it promised holds, it breaks strictly fewer
        times, and its crossings are no longer in all than greedy's.  A whole
        form is never planned.

        The thread comes back as SEGMENTS, and normally there is exactly one:
        the whole stretch, printed without the head ever leaving the clay.  A
        layer whose entry or weld cannot be proved ENDS a segment and begins
        the next, and names itself in the returned breaks.  That costs one
        travel, at that layer, said out loud — where before a single unopenable
        layer handed the entire form back to the travelling route without a
        word.  Nothing here may respond to a hard layer by dragging the head
        across the piece: the break is the whole of the concession, and it is
        bounded to one layer.

        A stretch that starts above two pieces opens where its own fill
        begins, after the crossing that reaches it, the way the first layer of
        a print does; the links on that first layer are proved against what the
        layer below actually printed (:func:`clay_below`).

        ``None`` is reserved for a stretch this route does not cover — fill on
        a layer that belongs to some other island — and for a stretch the
        thread tried and could not hold, which says so.  Those print exactly as
        they always have, layer by layer.

        ``column`` is one piece of a form that stands in several on these
        layers (Stack pieces): its own fill is the only fill it lays, and the
        other pieces' fill on the same layers is theirs to print.

        ``leaving_to`` is where what prints after the stretch may start, so the
        crossing out of it is counted when its plan is weighed against greedy's
        (None: nothing follows).
        """

        # Every layer of the stretch, filled, exactly once.  Anything else and
        # the thread would have a hole in it that only a travel could close.
        if whole_form and len(rings) != len(sliced.layers):
            return None
        if any(ring.provenance.layer_index >= fill_layers for ring in rings):
            return None
        first_layer = rings[0].provenance.layer_index
        start_wall: np.ndarray | None = None
        start_deposition: tuple[np.ndarray, ...] = ()
        # Where the head stands when the stretch begins, if it begins above two
        # pieces.  It only chooses which end of the first layer to start from,
        # so the crossing in is as short as the fill allows; it is never a
        # climb column, because the head arrives by travel, not by climbing.
        start_head: tuple[float, float] | None = None
        if first_layer > 0:
            start_wall, start_deposition = clay_below(rings[0])
            start_head = None if current is None else (current.x, current.y)
        strips: dict[tuple[int, int], FillStrip | None] = {}
        # Every weld asked of the interior, once: greedy's pass, the planner and
        # the planned pass ask about the same fill ends and seams.
        welds_asked: dict[
            tuple[int, int, tuple[float, float], tuple[float, float]], np.ndarray | None
        ] = {}

        def weld_of(
            layer_index: int,
            island_index: int,
            start: tuple[float, float],
            end: tuple[float, float],
        ) -> np.ndarray | None:
            key = (layer_index, island_index, start, end)
            if key not in welds_asked:
                welds_asked[key] = interior.weld_route(layer_index, island_index, start, end)
            return welds_asked[key]

        def strip_of(
            layer_index: int, island_index: int, upper_wall: np.ndarray
        ) -> FillStrip | None:
            key = (layer_index, island_index)
            if key not in strips:
                strips[key] = interior.fill_strip(
                    layer_index, island_index, upper_wall, sliced.bead_width
                )
            return strips[key]

        def first_layer_link_failure(
            layer_index: int,
            island_index: int,
            start: tuple[float, float],
            end: tuple[float, float],
        ) -> GateFailure | None:
            """The bed supports a joining bead; the island must still contain it."""

            proof = interior.proofs.get((layer_index, island_index))
            if (
                proof is not None
                and contained_connector(proof.polygon, start, end, tolerance=proof.tolerance)
                is not None
            ):
                return None
            measured: float | None = None
            if proof is not None:
                measured = float(
                    LineString((start, end))
                    .difference(proof.polygon.buffer(proof.tolerance or 0.0))
                    .length
                )
            return GateFailure(
                "current_material_containment",
                measured,
                0.0,
                "the first-layer joining bead is not proved inside this island's material",
            )

        def lay(plan: StretchPlan | None, exempt: GreedyRecord) -> _LaidThread | None:
            """Lay the stretch: greedily with no plan, or exactly as planned."""

            segments: list[list[_RingPath]] = [[]]
            breaks: list[_ThreadBreak] = []
            welds: dict[tuple[int, int], np.ndarray] = {}
            # What greedy laid, so a plan's new joins can be told from today's.
            joins: set[tuple[int, tuple[float, float], tuple[float, float]]] = set()
            seams: set[tuple[int, tuple[float, float], int]] = set()
            # Whether every join and weld the plan promised was proved again.
            held = True
            climb_xy: tuple[float, float] | None = None
            lower_wall: np.ndarray | None = start_wall
            lower_deposition: tuple[np.ndarray, ...] = start_deposition
            head_xy: tuple[float, float] | None = start_head

            def cut(record: _ThreadBreak) -> None:
                """End the thread here, name why, and let the next layer start one."""

                breaks.append(record)
                if segments[-1]:
                    segments.append([])

            for stretch_position, ring in enumerate(rings):
                layer_index = ring.provenance.layer_index
                island_index = ring.provenance.island_index
                modulated = modulated_by_address[ring.provenance]
                opening_head, head_xy = head_xy, None
                fills = tuple(fill_islands_by_layer.get(layer_index, {}).get(island_index, ()))
                # At most one island.  Its ribs may arrive as several pieces — a
                # concavity or a hole splits a raster — and those pieces are linked
                # to each other below by the same constructions that open the layer.
                if not column and len(fills) != len(fill_by_layer.get(layer_index, ())):
                    # Fill on this layer belongs to an island this route does not
                    # own.  That is the multi-island scope, not a hard layer.
                    return None

                # Linking is quadratic in the piece count, so past this bound the
                # layer is placed WITHOUT proving each link rather than either
                # spending unbounded work or surrendering the form.  The pieces
                # still print, in reach order, and the layer says it broke.
                prove_links = len(fills) <= _MAX_LINKED_RIB_PIECES
                if not prove_links:
                    cut(
                        _ThreadBreak(
                            layer_index,
                            island_index,
                            "linked_rib_pieces",
                            len(fills),
                            _MAX_LINKED_RIB_PIECES,
                            "the layer's ribs arrive in more pieces than one pass will prove",
                        )
                    )

                upper_wall = np.asarray(modulated.points, dtype=np.float64)
                region = material_extent(upper_wall)
                if region is None:
                    # No usable material geometry, so nothing on this layer can be
                    # proved against it.  The layer still prints.
                    cut(
                        _ThreadBreak(
                            layer_index,
                            island_index,
                            "material_extent",
                            None,
                            None,
                            "this layer's wall does not resolve to a material region",
                        )
                    )

                opening_of = (
                    # The first layer opens wherever its own fill begins: there is
                    # no column below it yet, and its approach is the one startup
                    # travel every print is allowed — or, above two pieces, the
                    # crossing that reaches this stretch.
                    None
                    if climb_xy is None or lower_wall is None or region is None or not prove_links
                    else partial(
                        choose_layer_entry,
                        layer_index=layer_index,
                        island_index=island_index,
                        climb_xy=climb_xy,
                        lower_wall=lower_wall,
                        upper_wall=upper_wall,
                        lower_deposition=lower_deposition,
                        current_region=region,
                        bead_width=sliced.bead_width,
                        wall_ride=whole_form,
                    )
                )

                if not fills:
                    # Wall only.  The seam chains off the column below, so the
                    # entry is at most one ring sample long and usually nothing at
                    # all, and the climb lands straight onto the wall's own start.
                    wall = wall_path(
                        ring,
                        modulated,
                        _seam_index(
                            ring,
                            modulated,
                            pattern,
                            climb_xy if climb_xy is not None else opening_head,
                            source_layer_index=layer_index + sliced.source_layer_start,
                        ),
                        scale_layer=layer_index,
                        profile_z_offsets=profile_z_by_address.get(ring.provenance),
                        corners=True,
                    )
                    chosen = (
                        None
                        if opening_of is None
                        else opening_of(
                            fill_points=np.asarray(
                                [(point.x, point.y) for point in wall.points], dtype=np.float64
                            ),
                            allow_reverse=False,
                        )
                    )
                    if isinstance(chosen, GateFailure):
                        cut(
                            _ThreadBreak(
                                layer_index,
                                island_index,
                                chosen.gate,
                                chosen.measured,
                                chosen.limit,
                                chosen.detail,
                            )
                        )
                        chosen = None
                    wall = _RingPath(
                        wall.ring, (*_entry_points(chosen, wall.points[0]), *wall.points)
                    )
                    segments[-1].append(wall)
                    climb_xy = (wall.points[-1].x, wall.points[-1].y)
                    lower_wall = upper_wall
                    lower_deposition = (
                        np.asarray([(point.x, point.y) for point in wall.points], dtype=np.float64),
                    )
                    continue

                layer_plan = None if plan is None else plan.layers[stretch_position]
                laid: list[np.ndarray] = []
                deposited: list[_PathPoint] = []
                position = climb_xy
                if layer_plan is not None:
                    # The planned order: every piece once, each the way round
                    # the plan says, each reached by the same proved step greedy
                    # takes — only which piece, which end, and where a crossing
                    # lands differ.
                    if sorted(index for index, _ in layer_plan.order) != list(range(len(fills))):
                        raise FormStackError(
                            f"layer {layer_index + 1}'s planned fill does not lay every piece once"
                        )
                    own_fill = LayerFill(
                        [
                            np.asarray([(point.x, point.y) for point in piece.points])
                            for piece in fills
                        ],
                        sliced.bead_width,
                    )
                    leaving: tuple[int, int] | None = None
                    # One layer's gates, built once from exactly the walls, clay
                    # and outline every step on it is proved against.
                    step_gates = (
                        None
                        if lower_wall is None or region is None
                        else DirectStepGates(
                            lower_wall=lower_wall,
                            upper_wall=upper_wall,
                            lower_deposition=lower_deposition,
                            current_region=region,
                            bead_width=sliced.bead_width,
                            fill_strip=strip_of(layer_index, island_index, upper_wall),
                        )
                    )
                    # A crossing the plan chose is proved as greedy proves a
                    # step, without the band, so the reason it names is the
                    # reason greedy would give.
                    plain_gates = (
                        None
                        if lower_wall is None or region is None
                        else DirectStepGates(
                            lower_wall=lower_wall,
                            upper_wall=upper_wall,
                            lower_deposition=lower_deposition,
                            current_region=region,
                            bead_width=sliced.bead_width,
                        )
                    )
                    for step, (index, backwards) in enumerate(layer_plan.order):
                        piece = fills[index]
                        ordered = tuple(reversed(piece.points)) if backwards else piece.points
                        target = (ordered[0].x, ordered[0].y)
                        if position is None or region is None or not prove_links:
                            reach = None
                        elif lower_wall is None:
                            reach = (
                                first_layer_link_failure(
                                    layer_index, island_index, position, target
                                )
                                if layer_index == 0
                                else GateFailure(
                                    "lower_clay_support",
                                    False,
                                    True,
                                    "nothing printed on the layer below reaches under this "
                                    "layer to carry a joining bead",
                                )
                            )
                        else:
                            crossing = layer_plan.linked[step] is False
                            reach = choose_layer_entry(
                                layer_index=layer_index,
                                island_index=island_index,
                                climb_xy=position,
                                fill_points=np.asarray(
                                    [(point.x, point.y) for point in ordered], dtype=np.float64
                                ),
                                lower_wall=lower_wall,
                                upper_wall=upper_wall,
                                lower_deposition=lower_deposition,
                                current_region=region,
                                bead_width=sliced.bead_width,
                                allow_reverse=False,
                                wall_ride=False,
                                fill_strip=(
                                    None
                                    if crossing
                                    else strip_of(layer_index, island_index, upper_wall)
                                ),
                                gates=plain_gates if crossing else step_gates,
                            )
                        if isinstance(reach, GateFailure):
                            if layer_plan.linked[step]:
                                held = False
                            if deposited:
                                opened = _RingPath(fills[0].ring, tuple(deposited))
                                laid.append(
                                    np.asarray(
                                        [(point.x, point.y) for point in opened.points],
                                        dtype=np.float64,
                                    )
                                )
                                segments[-1].append(opened)
                                deposited = []
                            cut(
                                _ThreadBreak(
                                    layer_index,
                                    island_index,
                                    reach.gate,
                                    reach.measured,
                                    reach.limit,
                                    reach.detail,
                                )
                            )
                            reach = None
                        elif (
                            reach is not None
                            and reach.entry_points is not None
                            and (layer_index, position, target) not in exempt.joins
                        ):
                            # A join greedy would not have made may not lay
                            # clay on this layer's other fill.
                            trims = {index: 1 if backwards else 0}
                            if leaving is not None:
                                trims[leaving[0]] = leaving[1]
                            if own_fill.relaid((position, target), trims) > RELAY_LIMIT_MM:
                                held = False
                        if not deposited:
                            deposited.extend(_entry_points(reach, ordered[0]))
                        else:
                            deposited.extend(_link_points(reach, ordered[0]))
                        deposited.extend(ordered)
                        position = (deposited[-1].x, deposited[-1].y)
                        leaving = (index, 0 if backwards else 1)
                else:
                    # Ribs first, in the order the head can reach them.  The
                    # piece that opens the layer is the one with an end nearest
                    # the climb column; each later piece is reached from where
                    # the previous one finished, by the same three
                    # constructions.  This is one forward pass with no
                    # backtracking: a piece is placed and never reconsidered.
                    pending = list(fills)
                    while pending:
                        if position is not None:
                            piece = min(
                                pending,
                                key=lambda candidate: min(
                                    math.dist(
                                        position, (candidate.points[0].x, candidate.points[0].y)
                                    ),
                                    math.dist(
                                        position, (candidate.points[-1].x, candidate.points[-1].y)
                                    ),
                                ),
                            )
                        elif opening_head is not None:
                            piece = min(
                                pending,
                                key=lambda candidate: min(
                                    math.dist(
                                        opening_head, (candidate.points[0].x, candidate.points[0].y)
                                    ),
                                    math.dist(
                                        opening_head,
                                        (candidate.points[-1].x, candidate.points[-1].y),
                                    ),
                                ),
                            )
                        else:
                            piece = pending[0]
                        pending.remove(piece)
                        piece_points = np.asarray(
                            [(point.x, point.y) for point in piece.points], dtype=np.float64
                        )
                        if position is None or region is None or not prove_links:
                            reach = None
                        elif lower_wall is None:
                            # The bed carries the bead, but does not turn a gap
                            # outside this island into material. Keep contained
                            # first-layer links; break before an unproved one.
                            reach = (
                                first_layer_link_failure(
                                    layer_index,
                                    island_index,
                                    position,
                                    (piece.points[0].x, piece.points[0].y),
                                )
                                if layer_index == 0
                                else GateFailure(
                                    "lower_clay_support",
                                    False,
                                    True,
                                    "nothing printed on the layer below reaches under this layer "
                                    "to carry a joining bead",
                                )
                            )
                        else:
                            reach = choose_layer_entry(
                                layer_index=layer_index,
                                island_index=island_index,
                                climb_xy=position,
                                fill_points=piece_points,
                                lower_wall=lower_wall,
                                upper_wall=upper_wall,
                                lower_deposition=lower_deposition,
                                current_region=region,
                                bead_width=sliced.bead_width,
                                # A ride lays clay on the wall line that the wall then
                                # prints again, so a stretch never rides: it breaks.  A
                                # form that is one piece all the way up still rides as
                                # it always has (its bytes are pinned); that its rides
                                # print its wall twice as well is reported, not changed
                                # here.
                                wall_ride=whole_form,
                            )
                        broke = isinstance(reach, GateFailure)
                        if isinstance(reach, GateFailure):
                            # No proved coil reaches this piece from where the head
                            # stands.  The thread stops just short of it and starts
                            # again on it: one travel, at this layer, named.  It is
                            # never answered by dragging the head somewhere the clay
                            # would have been easier to reach.
                            if deposited:
                                opened = _RingPath(fills[0].ring, tuple(deposited))
                                laid.append(
                                    np.asarray(
                                        [(point.x, point.y) for point in opened.points],
                                        dtype=np.float64,
                                    )
                                )
                                segments[-1].append(opened)
                                deposited = []
                            cut(
                                _ThreadBreak(
                                    layer_index,
                                    island_index,
                                    reach.gate,
                                    reach.measured,
                                    reach.limit,
                                    reach.detail,
                                )
                            )
                            reach = None
                        # Above two pieces the head arrives by crossing, so the first
                        # piece starts from whichever of its ends is nearer.  So does a
                        # piece a stretch had to break to reach: the crossing is the
                        # whole cost of the break, and it should be the short one.
                        # Reversing a trail lays the same clay the other way round.
                        arrival = (
                            opening_head
                            if position is None
                            else position
                            if broke and not whole_form
                            else None
                        )
                        reverse_opening = (
                            reach is None
                            and arrival is not None
                            and math.dist(arrival, (piece.points[-1].x, piece.points[-1].y))
                            < math.dist(arrival, (piece.points[0].x, piece.points[0].y))
                        )
                        ordered = (
                            tuple(reversed(piece.points))
                            if (reach is not None and reach.reversed_fill) or reverse_opening
                            else piece.points
                        )
                        if reach is not None and reach.entry_points is not None:
                            joins.add((layer_index, position, (ordered[0].x, ordered[0].y)))
                        if not deposited:
                            # Opening the layer: the climb belongs to this reach, and
                            # it carries the transition's proof facts.
                            deposited.extend(_entry_points(reach, ordered[0]))
                        else:
                            # Linking one piece to the next, on the layer the head is
                            # already standing on.  No climb here — the only vertical
                            # move in a layer is the one that entered it.
                            deposited.extend(_link_points(reach, ordered[0]))
                        deposited.extend(ordered)
                        position = (deposited[-1].x, deposited[-1].y)

                fill_path = _RingPath(fills[0].ring, tuple(deposited))
                fill_end = (fill_path.points[-1].x, fill_path.points[-1].y)
                # The seam is seated at the rib's end for every island here, dense
                # or sparse: this route welds and then climbs from that same seam,
                # so a seam anywhere else buys a longer weld and a worse column.
                seam_at = (
                    layer_plan.seam_index
                    if layer_plan is not None and layer_plan.seam_index is not None
                    else _seam_index(
                        ring,
                        modulated,
                        pattern,
                        fill_end,
                        source_layer_index=layer_index + sliced.source_layer_start,
                    )
                )
                wall = wall_path(
                    ring,
                    modulated,
                    seam_at,
                    scale_layer=layer_index,
                    profile_z_offsets=profile_z_by_address.get(ring.provenance),
                    corners=True,
                )
                route = weld_of(
                    layer_index,
                    island_index,
                    fill_end,
                    (wall.points[0].x, wall.points[0].y),
                )
                if route is None:
                    if layer_plan is not None and layer_plan.welded:
                        held = False
                    # No proved bead from the ribs out to the wall.  Lifting here
                    # and still calling the result one thread would be a lie, so the
                    # thread ends at the ribs and the wall opens the next one — the
                    # break is this layer's, and it says so.
                    segments[-1].append(fill_path)
                    cut(
                        _ThreadBreak(
                            layer_index,
                            island_index,
                            "interior_weld_route",
                            None,
                            None,
                            "no proved bead runs from this layer's ribs out to its wall",
                        )
                    )
                    segments[-1].append(wall)
                else:
                    if layer_plan is None:
                        seams.add((layer_index, fill_end, seam_at))
                    elif (layer_index, fill_end, seam_at) not in exempt.welds:
                        # A weld greedy would not have laid may not lay clay
                        # on this layer's other fill either, and stands on the
                        # clay below by the half bead every join does.
                        last_index, last_backwards = layer_plan.order[-1]
                        if (
                            own_fill.relaid(route, {last_index: 0 if last_backwards else 1})
                            > RELAY_LIMIT_MM
                        ):
                            held = False
                        if layer_index > 0 and (
                            step_gates is None or not step_gates.stands_on_clay(route)
                        ):
                            held = False
                    welds[(layer_index, island_index)] = route
                    if len(route) > 2:
                        fill_path = _extended_path(fill_path, route[1:-1])
                    segments[-1].extend((fill_path, wall))
                # A closed ring ends where it began, so the wall's last point IS
                # the next layer's climb column.
                climb_xy = (wall.points[-1].x, wall.points[-1].y)
                lower_wall = upper_wall
                laid.append(
                    np.asarray([(point.x, point.y) for point in fill_path.points], dtype=np.float64)
                )
                # Every stretch this layer laid supports the next one, not only the
                # stretch that happened to be last before a break.
                lower_deposition = (
                    *laid,
                    np.asarray([(point.x, point.y) for point in wall.points], dtype=np.float64),
                )

            return _LaidThread(
                segments, welds, breaks, held, GreedyRecord(frozenset(joins), frozenset(seams))
            )

        def planned(greedy: _LaidThread) -> StretchPlan | None:
            """The plan for a stretch that broke, or None where there is nothing to plan."""

            layers: list[StretchLayer] = []
            for ring in rings:
                layer_index = ring.provenance.layer_index
                island_index = ring.provenance.island_index
                modulated = modulated_by_address[ring.provenance]
                fills = tuple(fill_islands_by_layer.get(layer_index, {}).get(island_index, ()))
                upper_wall = np.asarray(modulated.points, dtype=np.float64)
                region = material_extent(upper_wall)
                if len(fills) > _MAX_LINKED_RIB_PIECES or region is None:
                    # Links laid unproved, or no outline to prove them in: the
                    # thread there is greedy's and is not second-guessed.
                    return None
                proof = interior.proofs.get((layer_index, island_index))
                layers.append(
                    StretchLayer(
                        layer_index=layer_index,
                        pieces=tuple(
                            np.asarray([(point.x, point.y) for point in piece.points])
                            for piece in fills
                        ),
                        ring=upper_wall,
                        region=region,
                        fill_strip=(
                            strip_of(layer_index, island_index, upper_wall) if fills else None
                        ),
                        default_seam=partial(
                            _seam_index,
                            ring,
                            modulated,
                            pattern,
                            source_layer_index=layer_index + sliced.source_layer_start,
                        ),
                        weld=partial(weld_of, layer_index, island_index),
                        weld_ride_limit=0.0 if proof is None else proof.weld_ride_limit,
                    )
                )
            return plan_stretch(
                layers,
                bead_width=sliced.bead_width,
                opening_head=start_head,
                first_lower_wall=start_wall,
                first_lower_deposition=start_deposition,
                seam_free=pattern.settings.seam is SeamPolicy.CHAINED,
                greedy=greedy.record,
                lift=profile.travel_policy.lift,
                exit_landings=leaving_to,
            )

        def crossing_mm(thread: _LaidThread) -> float:
            """What a thread's crossings lay off the line, counted as the plan ranks them.

            Each break's lift, move across and lowering; the move onto the
            stretch from where the head stands; and the move out of it to the
            nearest place what prints next may start.
            """

            laid = [segment for segment in thread.segments if segment]
            if not laid:
                return 0.0
            first = laid[0][0].points[0]
            last = laid[-1][-1].points[-1]
            total = 0.0 if start_head is None else math.dist(start_head, (first.x, first.y))
            for before, after in pairwise(laid):
                end, start = before[-1].points[-1], after[0].points[0]
                total += 2.0 * max(0.0, profile.travel_policy.lift) + math.dist(
                    (end.x, end.y), (start.x, start.y)
                )
            if leaving_to is not None and len(leaving_to):
                total += float(
                    np.min(np.hypot(leaving_to[:, 0] - last.x, leaving_to[:, 1] - last.y))
                )
            return total

        laid_greedy = lay(None, _NO_GREEDY)
        if laid_greedy is None:
            return None
        kept = laid_greedy
        # A form that is one piece all the way up keeps its route and its bytes.
        # A stretch that broke is planned, and the plan is laid through the same
        # proofs; it stands only if everything it promised held, it breaks
        # strictly less often, and its crossings lay no more off the line in
        # all.  Otherwise greedy's thread stands, as it was.
        if plan_threads and not whole_form and laid_greedy.breaks:
            plan = planned(laid_greedy)
            if plan is not None and plan.breaks < len(laid_greedy.breaks):
                laid_plan = lay(plan, laid_greedy.record)
                if (
                    laid_plan is not None
                    and laid_plan.held
                    and len(laid_plan.breaks) < len(laid_greedy.breaks)
                    and crossing_mm(laid_plan) <= crossing_mm(laid_greedy) + 1e-9
                ):
                    kept = laid_plan
        segments, welds, breaks = kept.segments, kept.welds, kept.breaks

        # Measured, not guessed: a line that stops more often than it holds is
        # not a thread, and calling it one would cost the layers their welds as
        # well.  Concentric ribs on cone.obj land here — they end deep inside
        # the wall with only ring gaps to reach across, and break 48 times in 49
        # layers.  That pattern needs its own construction, and until it has one
        # the historical route prints it better.  This is the ONLY decision
        # about a whole form left after planning, it is taken on a count that
        # was actually measured, and it says so out loud.
        #
        # A stretch keeps its pieces however often it breaks.  It never rides
        # the wall, so it breaks wherever the fill does not start within a coil
        # of where the line arrives — and each break is one crossing, where the
        # layer-by-layer route crosses at least once on EVERY layer.  Measured
        # on Pete's head job: handing the stretches that broke on more than half
        # their layers back to that route printed 117 crossings and 6.2 m of
        # them; keeping their pieces, 91 and 3.3 m.
        if whole_form and len(breaks) * 2 > len(rings):
            reason = f"{len(breaks)} of {len(rings)} layers could not be opened along the clay"
            thread_warnings.append(
                FormWarning(
                    code=FormWarningCode.INTERIOR_THREAD_BROKEN,
                    severity=Severity.WARNING,
                    message=(
                        f"This form printed with a lift at every layer instead of as one "
                        f"continuous line: {reason}, so the continuous route would have "
                        f"stopped more often than it ran."
                    ),
                )
            )
            return None

        return segments, welds, breaks

    thread_id = f"weave-thread-{sliced.id}"
    threads_laid = 0
    # Each stacked interval as (first layer, last layer, its plan), in print
    # order, so the pieces-apart warning can count what stacking cost there.
    stacked_spans: list[tuple[int, int, StackPlan]] = []

    spans_planned: dict[int, tuple[StackedInterval, ...]] = {}

    def stack_spans(band: WallBand) -> tuple[StackedInterval, ...]:
        """The band's layers cut where its tracks stop being separate pieces, planned.

        With Stack pieces off, or a band this route does not stack, the band is
        one interval with no plan, and prints exactly as it always has.  Planned
        once per band: a stretch below it asks where it starts before it prints.
        """

        if not stacking:
            return (StackedInterval(band.span.first_layer, band.span.last_layer, None),)
        if band.index not in spans_planned:
            spans_planned[band.index] = stack_plan_for_band(
                band,
                sliced,
                pattern,
                modulated_by_address,
                first_stackable_layer=0 if interior_filled else fill_layers,
                flow_multiplier=flow_multiplier,
            )
        return spans_planned[band.index]

    def landings_on(layer_index: int, island_index: int | None) -> np.ndarray | None:
        """Where a line that starts on this layer, or this piece of it, may start.

        Every end of its fill, which a thread opens on whichever is nearest; or
        where it has none, every point of its wall.
        """

        if layer_index >= len(sliced.layers):
            return None
        points = [
            (end.x, end.y)
            for island, pieces in fill_islands_by_layer.get(layer_index, {}).items()
            if island_index is None or island == island_index
            for piece in pieces
            for end in (piece.points[0], piece.points[-1])
        ]
        if not points:
            points = [
                (float(point[0]), float(point[1]))
                for ring in sliced.layers[layer_index].rings
                if island_index is None or ring.provenance.island_index == island_index
                for point in np.asarray(modulated_by_address[ring.provenance].points)
            ]
        return np.asarray(points, dtype=np.float64) if points else None

    def band_landings(band: WallBand, interval_index: int = 0) -> np.ndarray | None:
        """Where the band's ``interval_index``-th interval starts to print."""

        intervals = stack_spans(band)
        if interval_index >= len(intervals):
            return None
        interval = intervals[interval_index]
        if interval.plan is not None and interval.plan.chunks:
            column, chunk_first, _chunk_last = interval.plan.chunks[0]
            ring = by_address[interval.columns[column][chunk_first - interval.first_layer]]
            return landings_on(chunk_first, ring.provenance.island_index)
        layer_index = interval.first_layer
        islands = fill_islands_by_layer.get(layer_index, {})
        if interior_filled and layer_index < fill_layers and islands:
            # Layer by layer, a layer's first island opens on its first rib,
            # wherever the head stands.
            first_fill = next(iter(islands.values()))
            if first_fill:
                start = first_fill[0].points[0]
                return np.asarray(((start.x, start.y),), dtype=np.float64)
        return landings_on(layer_index, None)

    def group_landings(position: int) -> np.ndarray | None:
        """Where the ``position``-th group of bands starts to print, if there is one."""

        if position >= len(stretches):
            return None
        threaded, bands = stretches[position]
        if threaded:
            return landings_on(bands[0].span.first_layer, None)
        return band_landings(bands[0])

    def stack_interval(interval: StackedInterval, then: np.ndarray | None = None) -> None:
        """Print one interval of separate pieces a few layers of a piece at a time.

        The order was planned from each piece's outline, height and print time
        before any path is built, and never changes after: each column's run of
        layers is then built where the head stands, as one line through the
        same thread a one-piece stretch uses (or, hollow, the chained wall
        rings a one-piece band uses), and breaks only where that thread does.
        """

        nonlocal threads_laid
        first, last, plan = interval.first_layer, interval.last_layer, interval.plan
        assert plan is not None
        columns = [[by_address[address] for address in column] for column in interval.columns]
        stacked_spans.append((first, last, plan))
        wall_paths: list[list[_RingPath]] = []
        if not interior_filled:
            # Each piece's wall rings with their seams chained up the piece, as
            # a one-piece band chains them, built once before any is printed.
            for rings in columns:
                previous_seam: tuple[float, float] | None = None
                paths: list[_RingPath] = []
                for ring in rings:
                    modulated = modulated_by_address[ring.provenance]
                    path = wall_path(
                        ring,
                        modulated,
                        _seam_index(
                            ring,
                            modulated,
                            pattern,
                            previous_seam,
                            source_layer_index=ring.provenance.layer_index
                            + sliced.source_layer_start,
                        ),
                        scale_layer=ring.provenance.layer_index,
                        profile_z_offsets=profile_z_by_address.get(ring.provenance),
                        corners=True,
                    )
                    paths.append(path)
                    previous_seam = (path.points[0].x, path.points[0].y)
                wall_paths.append(paths)
        for chunk_position, (column, chunk_first, chunk_last) in enumerate(plan.chunks):
            rings = columns[column][chunk_first - first : chunk_last - first + 1]
            island = rings[0].provenance.island_index
            if interior_filled:
                if chunk_position + 1 < len(plan.chunks):
                    next_column, next_first, _next_last = plan.chunks[chunk_position + 1]
                    leaving_to = landings_on(
                        next_first,
                        columns[next_column][next_first - first].provenance.island_index,
                    )
                else:
                    leaving_to = then
                thread = thread_through(rings, whole_form=False, column=True, leaving_to=leaving_to)
                if thread is None:
                    raise FormStackError(
                        f"layers {chunk_first + 1}-{chunk_last + 1} of piece {island + 1} "
                        "could not be threaded"
                    )
                segments, welds, breaks = thread
                resolved_welds.update(welds)
                for segment in segments:
                    add_run(
                        segment,
                        label=f"stacked-thread-island-{island:03d}",
                        thread_id=f"{thread_id}-{threads_laid:03d}",
                    )
                    threads_laid += 1
                lines = sum(1 for segment in segments if segment)
            else:
                chunk_paths = wall_paths[column][chunk_first - first : chunk_last - first + 1]
                breaks = []
                run: list[_RingPath] = [chunk_paths[0]]
                lines = 1
                for below, above in pairwise(chunk_paths):
                    end, start = below.points[-1], above.points[0]
                    step = math.dist((end.x, end.y), (start.x, start.y))
                    if step > sliced.bead_width:
                        # The next ring starts too far from where this one
                        # closed to climb onto it: the line stops and crosses.
                        add_run(run, label=f"stacked-wall-island-{island:03d}")
                        breaks.append(
                            _ThreadBreak(
                                above.ring.provenance.layer_index,
                                island,
                                "stacked_ring_step",
                                step,
                                sliced.bead_width,
                                "the next layer of the piece starts more than one coil width "
                                "from where the layer below closed",
                            )
                        )
                        run = [above]
                        lines += 1
                    else:
                        run.append(above)
                add_run(run, label=f"stacked-wall-island-{island:03d}")
            thread_warnings.extend(
                _stack_break_warnings(breaks, first=chunk_first, last=chunk_last, lines=lines)
            )
        processed_fill_layers.update(range(first, last + 1))

    stretches = thread_groups()
    whole_form = len(stretches) == 1 and stretches[0][0]
    processed_fill_layers: set[int] = set()
    for group_position, (threaded, group_bands) in enumerate(stretches):
        thread = (
            continuous_thread_paths(
                group_bands,
                whole_form=whole_form,
                # A whole form is never planned, so it never asks.
                leaving_to=None if whole_form else group_landings(group_position + 1),
            )
            if threaded
            else None
        )
        if thread is not None:
            thread_segments, thread_welds, thread_breaks = thread
            resolved_welds.update(thread_welds)
            for segment in thread_segments:
                add_run(
                    segment,
                    label="continuous-thread",
                    # One lump of clay, one id.  A form that printed unbroken
                    # keeps the single id it always had; a form that broke, or
                    # that has more than one stretch, names each piece
                    # separately rather than calling two threads one.
                    thread_id=(
                        thread_id
                        if whole_form and len(thread_segments) == 1
                        else f"{thread_id}-{threads_laid:03d}"
                    ),
                )
                threads_laid += 1
            thread_warnings.extend(
                _thread_break_warnings(
                    thread_breaks,
                    stretch=(
                        None
                        if whole_form
                        else LayerSpan(
                            first_layer=group_bands[0].span.first_layer,
                            last_layer=group_bands[-1].span.last_layer,
                        )
                    ),
                    lines=sum(1 for segment in thread_segments if segment),
                )
            )
            continue
        for band_position, band in enumerate(group_bands):
            rings_by_track = tuple(
                tuple(by_address[address] for address in track.rings) for track in band.tracks
            )
            continuous = (
                band.ring_count == 1
                and bool(rings_by_track)
                and all(ring.closed for ring in rings_by_track[0])
                and pattern.settings.seam is not SeamPolicy.SCATTER
            )
            if continuous:
                previous_seam: tuple[float, float] | None = None
                ring_paths: list[_RingPath] = []
                for ring in rings_by_track[0]:
                    modulated = modulated_by_address[ring.provenance]
                    # A layer with sparse fill asks for its seam to sit where its
                    # last rib ended, so the weld between them is one step outward
                    # instead of a lap of the form.  Every other layer chains off
                    # the wall below exactly as it always has: the anchor is None
                    # for a hollow vessel, for a bottom, and for a dense interior,
                    # whose weld crosses its own clay from any seam.
                    anchor = interior.seam_anchor(
                        ring.provenance.layer_index,
                        ring.provenance.island_index,
                    )
                    seam_index = _seam_index(
                        ring,
                        modulated,
                        pattern,
                        previous_seam if anchor is None else anchor,
                        source_layer_index=ring.provenance.layer_index + sliced.source_layer_start,
                    )
                    path = wall_path(
                        ring,
                        modulated,
                        seam_index,
                        scale_layer=ring.provenance.layer_index,
                        profile_z_offsets=profile_z_by_address.get(ring.provenance),
                        corners=True,
                    )
                    ring_paths.append(path)
                    previous_seam = (path.points[0].x, path.points[0].y)
                # Band-relative, deliberately: ``ring_paths[offset]`` is the offset-th
                # layer OF THIS BAND, not of the form.  While only bottoms filled,
                # every filled band started at layer 0 and the two coincided; an
                # interior fills every band, so a band that starts higher would have
                # looked up the wrong layer's fill and printed it at the wrong Z.
                consumed = min(max(0, fill_layers - band.span.first_layer), len(ring_paths))
                in_turns = [
                    (ring_paths[offset],) if offset < consumed - 1 else tuple(ring_paths[offset:])
                    for offset in range(consumed)
                ]
                if consumed and band.span.first_layer == 0 and base_takes_turns(in_turns):
                    add_base_in_turns(in_turns, label=f"band-{band.index:03d}-base-in-turns")
                    processed_fill_layers.update(range(consumed))
                    continue
                if (
                    consumed >= 2
                    and band.span.first_layer == 0
                    and consumed == bottom_layers
                    and takes_turns(
                        sliced,
                        bottom_layers=bottom_layers,
                        bottom_alternate=pattern.settings.bottom_alternate,
                        overlap_fraction=pattern.settings.overlap_fraction,
                    )
                    and _base_turns_lifted(sliced, in_turns)
                ):
                    bottom_warnings.append(_bottom_layer_by_layer_warning("relief"))
                for offset in range(consumed):
                    layer_index = band.span.first_layer + offset
                    walls = ring_paths[offset:] if offset == consumed - 1 else (ring_paths[offset],)
                    leftover = add_fill_then_wall(
                        layer_index,
                        walls,
                        label=f"band-{band.index:03d}-layer-{layer_index:03d}",
                        walls_are_one_run=True,
                    )
                    if leftover:
                        raise FormStackError(
                            f"layer {layer_index + 1} left {len(leftover)} continuous band "
                            "revolutions unprinted"
                        )
                    processed_fill_layers.add(layer_index)
                if consumed == 0:
                    add_run(ring_paths, label=f"band-{band.index:03d}-track-000")
                continue

            # Multi-ring and open geometry is sequenced layer-first.  That keeps
            # every deposited Z monotonic and gives each ring its own paste-safe
            # run/travel boundary.  With Stack pieces on, an interval of
            # separate pieces prints a few layers of a piece at a time instead.
            intervals = stack_spans(band)
            for interval_position, interval in enumerate(intervals):
                # Layers laid as one line each, waiting to be laid as one run:
                # each climbs straight on from where the layer below closed.
                chain: list[_RingPath] = []
                if interval.plan is not None:
                    # What prints after the interval's last piece: the band's
                    # next interval, the group's next band, or the next group.
                    if interval_position + 1 < len(intervals):
                        then = band_landings(band, interval_position + 1)
                    elif band_position + 1 < len(group_bands):
                        then = band_landings(group_bands[band_position + 1])
                    else:
                        then = group_landings(group_position + 1)
                    stack_interval(interval, then)
                    continue
                for layer_index in range(interval.first_layer, interval.last_layer + 1):
                    if layer_index in processed_fill_layers:
                        continue
                    layer = sliced.layers[layer_index]
                    joined = (
                        joined_layer(layer_index, layer, chain[-1].points[-1] if chain else None)
                        if join_meeting_walls
                        and layer_index >= fill_layers
                        and not pattern.settings.profile_blend
                        else None
                    )
                    if joined is not None and len(joined[0]) == 1 and not joined[1]:
                        path = joined[0][0]
                        if chain:
                            end, start = chain[-1].points[-1], path.points[0]
                            if math.dist((end.x, end.y), (start.x, start.y)) > sliced.bead_width:
                                add_run(chain, label=_joined_label(chain))
                                chain = []
                        chain.append(path)
                        continue
                    if chain:
                        add_run(chain, label=_joined_label(chain))
                        chain = []
                    rings_here = layer.rings
                    late_lines: tuple[_RingPath, ...] = ()
                    if joined is not None:
                        lines, rings_here = joined
                        if current is None and min(
                            (ring.provenance.island_index for ring in rings_here), default=None
                        ) == min(ring.provenance.island_index for ring in layer.rings):
                            # The piece starts on its first wall, as it always
                            # has, so a start ring still runs into it.
                            late_lines = lines
                        else:
                            lay_joined_lines(lines, layer_index)
                    pending = [(ring, modulated_by_address[ring.provenance]) for ring in rings_here]
                    ordered: list[_RingPath] = []
                    endpoint = None if current is None else (current.x, current.y)
                    while pending:
                        selected = _nearest_modulated_ring(pending, endpoint)
                        pending.remove(selected)
                        ring, modulated = selected
                        seam_index = _seam_index(
                            ring,
                            modulated,
                            pattern,
                            # This route never chained — with no previous seam a chained
                            # policy simply started every ring at sample zero — so the
                            # rib's end is the first anchor it has ever had.  A layer
                            # with no sparse fill still gets None and still starts at
                            # zero, which is what the byte-pinned multi-ring goldens
                            # hold.
                            interior.seam_anchor(
                                ring.provenance.layer_index,
                                ring.provenance.island_index,
                            ),
                            source_layer_index=ring.provenance.layer_index
                            + sliced.source_layer_start,
                        )
                        reverse_open = (
                            not ring.closed
                            and endpoint is not None
                            and _distance_sq(modulated.points[-1], endpoint)
                            < _distance_sq(modulated.points[0], endpoint)
                        )
                        path = wall_path(
                            ring,
                            modulated,
                            seam_index,
                            scale_layer=ring.provenance.layer_index,
                            reverse_open=reverse_open,
                            profile_z_offsets=profile_z_by_address.get(ring.provenance),
                            corners=True,
                        )
                        ordered.append(path)
                        endpoint = (path.points[-1].x, path.points[-1].y)
                    if layer_index < fill_layers:
                        if not ordered:
                            if interior_filled and not fill_by_layer.get(layer_index):
                                # The top of a taper: the slice plane has passed the tip,
                                # so this layer has neither a wall ring nor any fill to
                                # weld to one.  Nothing to print is not a failure — the
                                # interior builder already skipped it for the same
                                # reason, and the same form prints hollow without
                                # complaint.
                                continue
                            noun = "interior" if interior_filled else "bottom"
                            raise FormStackError(
                                f"{noun} layer {layer_index + 1} has no printable wall ring"
                            )
                        if interior_filled:
                            # Every ring of the layer goes in, because the per-island
                            # weld has to see all of them to pair each island's fill with
                            # its own wall.
                            add_fill_then_wall(
                                layer_index,
                                ordered,
                                label=f"layer-{layer_index:05d}-interior-and-wall",
                                walls_are_one_run=True,
                            )
                            ordered = []
                        else:
                            # Every ring of the layer goes in, for the same reason the
                            # interior gets them all: the bottom cannot pick each
                            # region's own wall unless it can see them.  What it does
                            # not consume comes straight back and prints below with the
                            # historical separate-run labels, in the same order.
                            ordered = list(
                                add_fill_then_wall(
                                    layer_index,
                                    ordered,
                                    label=f"layer-{layer_index:05d}-bottom-and-wall",
                                    walls_are_one_run=False,
                                )
                            )
                        processed_fill_layers.add(layer_index)
                    for path in ordered:
                        ring = path.ring
                        start = path.points[0]
                        # A one-line wall tile (requested 2026-12-06) is one
                        # unbroken line: a layer that is only its open line,
                        # starting where the layer below ended, is laid as
                        # more of that run, with no lift, travel, end-early or
                        # prime between them.  Every other layer is its own
                        # run, exactly as before.
                        line_tile = (
                            len(ordered) == 1
                            and not ring.closed
                            and ring.wall is not None
                            and ring.wall.one_line
                            and current is not None
                        )
                        one_line = (
                            line_tile
                            and current is not None
                            and math.dist((current.x, current.y), (start.x, start.y))
                            <= sliced.bead_width
                        )
                        if line_tile and not one_line:
                            # Counted, and said once below (requested 2026-12-07).
                            line_breaks.append(layer_index)
                        add_run(
                            (path,),
                            label=(
                                f"layer-{layer_index:05d}-island-{ring.provenance.island_index:03d}"
                            ),
                            carry_on=one_line,
                        )
                    lay_joined_lines(late_lines, layer_index)
                if chain:
                    add_run(chain, label=_joined_label(chain))

    # Asked LAST, and asked with the routes this sequencer actually took.  Two
    # of the interior's warning families are about the weld, and the weld is not
    # decided until here — the builder that raised them ran before any wall seam
    # existed.  ``interior.warnings`` is the static half and would silently drop
    # both.
    interior_warnings = interior.resolved_warnings(resolved_welds)
    if not moves:
        raise FormStackError("the sliced form produced no printable wall moves")
    slice_warnings: tuple[FormWarning, ...] = sliced.warnings
    if stacked_spans:
        # What the same form costs printed layer by layer, built the 0.8.0
        # way, so the warning can say what stacking saved — counted, not
        # estimated.
        layer_by_layer = build_form_move_stream(
            sliced,
            replace(pattern, settings=replace(pattern.settings, stack_pieces=False)),
            profile,
            job_id=job_id,
            zblend_path=zblend_path,
            plan_threads=False,
            rim_start=rim_start,
            join_meeting_walls=join_meeting_walls,
        )
        slice_warnings = _stacked_pieces_apart(
            sliced.warnings,
            stacked_spans,
            _crossings_by_layer(moves),
            _crossings_by_layer(layer_by_layer.moves),
        )
    return MoveStream(
        job_id=job_id or f"weave-{sliced.id}",
        profile_name=profile.name,
        moves=tuple(moves),
        warnings=tuple(
            _adapt_warning(
                item,
                sliced,
            )
            # Interior warnings ride the same adapter, so an artist reads them
            # with the same provenance and one-based layer numbers as every
            # other Weave warning.
            for item in (
                *slice_warnings,
                *analysis_warnings,
                *_sorted_bottom_warnings(bottom_warnings),
                *interior_warnings,
                *thread_warnings,
                *_line_break_warnings(line_breaks),
            )
        ),
        nominal_label=f"Weave mesh — {sliced.source_path.name}",
        started_on_the_rim=started_on_the_rim,
    )


def stack_plan_for_band(
    band: WallBand,
    sliced: SlicedForm,
    pattern: Pattern,
    modulated_by_address: dict[RingProvenance, ModulatedRing],
    *,
    first_stackable_layer: int,
    flow_multiplier: float = 1.0,
) -> tuple[StackedInterval, ...]:
    """Stack pieces' plan for one band, from geometry alone.

    The one place the form stack and the drag preview both ask, so the order
    the file prints in is the order the preview draws.  The clay the nozzle
    must clear is taken as wide as the job lays it at its fullest: the coil
    width times the clay flow and the pattern's own widest flow, never
    narrower than the coil width.
    """

    rings = {ring.provenance: ring for layer in sliced.layers for ring in layer.rings}
    return plan_band(
        band,
        rings.__getitem__,
        lambda address: np.asarray(modulated_by_address[address].points, dtype=np.float64),
        filled=pattern.settings.interior != "hollow",
        seam=pattern.settings.seam,
        rule=ClearanceRule(
            opening_mm=sliced.bead_width,
            bead_width_mm=sliced.bead_width * widest_flow(pattern, flow_multiplier),
            sticks_out_mm=pattern.settings.nozzle_clearance_mm,
        ),
        first_stackable_layer=first_stackable_layer,
    )


def widest_flow(pattern: Pattern, flow_multiplier: float = 1.0) -> float:
    """The most clay per millimetre a wall of this pattern lays, against a plain coil.

    The clay flow, times the extrusion curve's highest point (the curve never
    overshoots its points), times the larger of the lobe and cove flows.  A bead
    laid with more clay at the same layer height is that much wider.  Never
    below 1: a thinner bead is still planned as a full coil.  Each extra
    weave that shapes the clay adds its own highest swell, its track's highest
    point times its own larger lobe or cove flow, held as the wall's flow is.
    Weave 1's track and Clay along the wall are read as it prints, so Weave 1
    switched off adds none of either.
    """

    weave_one, extras = printed_weaves(pattern)
    curve = max(1.0, *(float(point.value) for point in weave_one.extrusion))
    shape = max(1.0, weave_one.settings.flow_lobes, weave_one.settings.flow_coves)
    tracked = tuple(extra for extra in extras if shapes_clay(extra))
    if not tracked:
        return max(1.0, flow_multiplier) * curve * shape
    swell = sum(max(0.0, _highest_clay(extra) - 1.0) for extra in tracked)
    return max(1.0, flow_multiplier) * float(held_flow(curve * shape, swell))


def _highest_clay(extra: Pattern) -> float:
    """One extra weave's most clay, against a plain coil.

    Its track's highest point, times its own larger lobe or cove flow when
    its Clay along the wall pushes any.
    """

    peak = max(float(point.value) for point in extra.extrusion)
    if not has_wall_clay(extra):
        return peak
    return peak * max(1.0, extra.settings.flow_lobes, extra.settings.flow_coves)


def _measured_text(value: float | str | bool | None) -> str:
    """A gate's number as a potter would read it, or nothing if it has none."""

    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, str):
        return value
    return f"{value:.3f} mm"


#: What stopped the line, in a potter's words, one clause per kind of stop.  A
#: stretch's warning counts each kind; the order is the order they are listed.
_BREAK_CLAUSES: tuple[tuple[frozenset[str], str], ...] = (
    (
        frozenset({"wall_ride_prints_wall_twice", "direct_connector_length"}),
        "the next part of the fill starts more than one coil width from where the line "
        "arrives, and going round on the wall to reach it would print that part of the "
        "wall twice",
    ),
    (
        frozenset({"swept_wall_containment", "current_material_containment"}),
        "the way there would step outside the wall's line",
    ),
    (frozenset({"lower_clay_support"}), "the way there would hang coil over open fill"),
    (
        frozenset({"interior_weld_route"}),
        "there is no way along the clay from the fill out to the wall",
    ),
    (frozenset({"linked_rib_pieces"}), "the fill comes in too many parts to join up"),
    (frozenset({"material_extent"}), "the wall does not close into an outline"),
)


def _stretch_break_warnings(
    breaks: Sequence[_ThreadBreak],
    stretch: LayerSpan,
    lines: int,
) -> tuple[FormWarning, ...]:
    """One warning for a stretch whose line stops, saying what that costs.

    Every number in it is counted from the breaks themselves: how many lines
    the stretch prints as, how many times the nozzle lifts and crosses, on which
    layers, and why — one clause per kind of stop, with how often it happened.
    One warning per stretch rather than per layer, because a potter reads it as
    one fact about that part of the form.
    """

    if not breaks:
        return ()
    per_layer: dict[int, int] = {}
    for record in breaks:
        per_layer[record.layer_index] = per_layer.get(record.layer_index, 0) + 1
    layers = ", ".join(
        f"{layer + 1}" + ("" if count == 1 else " (twice)" if count == 2 else f" ({count} times)")
        for layer, count in sorted(per_layer.items())
    )
    times = {1: "once", 2: "twice"}.get(len(breaks), f"{len(breaks)} times")
    counted: list[tuple[int, str]] = []
    named: set[str] = set()
    for gates, clause in _BREAK_CLAUSES:
        count = sum(1 for record in breaks if record.gate in gates)
        named |= gates
        if count:
            counted.append((count, clause))
    for detail in dict.fromkeys(record.detail for record in breaks if record.gate not in named):
        counted.append((sum(1 for record in breaks if record.detail == detail), detail))
    if len(breaks) == 1 or len(counted) == 1:
        lead = "" if len(breaks) == 1 else "Each time, "
        clauses = [f"{lead}{counted[0][1]}"]
    else:
        clauses = [
            f"{'On' if position == 0 else 'on'} {count}{' of them' if position == 0 else ''}, "
            f"{clause}"
            for position, (count, clause) in enumerate(counted)
        ]
    first, last = stretch.first_layer + 1, stretch.last_layer + 1
    because = "; ".join(clauses)
    because = because[:1].upper() + because[1:]
    where = f"on {'layer' if len(per_layer) == 1 else 'layers'} {layers}"
    message = (
        f"Layers {first} to {last} print as {lines} lines instead of one: the nozzle lifts "
        f"and crosses {times}, {where}, where the line cannot reach the next part of the "
        f"fill along the clay. {because}."
        if lines > 1
        # Only a stop before the stretch's first clay leaves it one line, and
        # that stop costs nothing the crossing onto the stretch did not.
        else f"Layers {first} to {last} print as one line, but {where} the line starts "
        f"without being checked against the clay. {because}."
    )
    return (
        FormWarning(
            code=FormWarningCode.INTERIOR_THREAD_BROKEN,
            severity=Severity.WARNING,
            message=message,
            layer_span=stretch,
        ),
    )


def _thread_break_warnings(
    breaks: Sequence[_ThreadBreak],
    *,
    stretch: LayerSpan | None = None,
    lines: int = 1,
) -> tuple[FormWarning, ...]:
    """Name every layer the thread could not open, with the measurement.

    One warning per break, one-based, in layer order.  Silence here was the
    whole of the old defect: a form could lose its thread on one layer and
    report nothing but a travel count.

    ``stretch`` is the run of one-piece layers the thread was printing, when
    that is not the whole form, and ``lines`` how many lines it printed as.
    A stretch says what each layer's stops cost, counted, and in the potter's
    words (:func:`_stretch_break_warnings`).  A whole form keeps the wording it
    has always had.
    """

    if stretch is not None:
        return _stretch_break_warnings(breaks, stretch, lines)
    rest = "the rest of the form still prints as one line"
    warnings: list[FormWarning] = []
    for record in sorted(breaks, key=lambda item: (item.layer_index, item.island_index)):
        measured = _measured_text(record.measured)
        limit = _measured_text(record.limit)
        # These gates measure HOW MUCH of the route was off, against a limit of
        # none at all.  "0.105 against 0.000" reads like a near miss and is the
        # opposite of what it says, so the sentence spells the comparison out.
        against = f": {measured} where {limit} is the most allowed" if measured and limit else ""
        warnings.append(
            FormWarning(
                code=FormWarningCode.INTERIOR_THREAD_BROKEN,
                severity=Severity.WARNING,
                message=(
                    f"Layer {record.layer_index + 1} could not be opened from the clay below "
                    f"without leaving it, so the thread stops there and starts again: one lift "
                    f"at this layer, and {rest}. "
                    f"{record.detail.capitalize()}{against}."
                ),
                ring=RingProvenance(record.layer_index, record.island_index),
                layer_span=LayerSpan(first_layer=record.layer_index, last_layer=record.layer_index),
            )
        )
    return tuple(warnings)


def _line_break_warnings(layers: Sequence[int]) -> tuple[FormWarning, ...]:
    """One warning for a one-line wall tile whose line breaks, or none.

    Each layer of a one-line tile carries on from where the layer below ended.
    Where the Weaves and Images move the line's end further than a coil from
    one layer to the next, that layer starts a line of its own instead, and
    the tile prints as separate lines there (requested 2026-12-07).  Said once,
    with how many layers, over the layers it happens on.
    """

    if not layers:
        return ()
    count = len(layers)
    return (
        FormWarning(
            code=FormWarningCode.INTERIOR_THREAD_BROKEN,
            severity=Severity.WARNING,
            message=(
                f"On {count} {'layer' if count == 1 else 'layers'} the line's end moves too "
                "far to carry on, so the tile prints as separate lines there. In "
                "Tessellations, turn Brackets to wire off on, or choose a gentler Weave or "
                "Image, to keep it one line."
            ),
            layer_span=LayerSpan(first_layer=min(layers), last_layer=max(layers)),
        ),
    )


def _stack_break_warnings(
    breaks: Sequence[_ThreadBreak],
    *,
    first: int,
    last: int,
    lines: int,
) -> tuple[FormWarning, ...]:
    """One warning for a stacked run of one piece whose line stops, counted.

    The same clauses a one-piece stretch uses, about one piece's run of
    layers: how many lines it prints as, where the nozzle lifts and crosses,
    and why.
    """

    if not breaks:
        return ()
    span = LayerSpan(first_layer=first, last_layer=last)
    (warning,) = _stretch_break_warnings(breaks, span, lines)
    where = (
        f"Layer {first + 1} of one piece prints as"
        if first == last
        else f"Layers {first + 1} to {last + 1} of one piece, printed in a row, print as"
    )
    message = warning.message.replace(f"Layers {first + 1} to {last + 1} print as", where, 1)
    return (replace(warning, message=message, ring=RingProvenance(first, breaks[0].island_index)),)


def _stacked_pieces_apart(
    warnings: Sequence[FormWarning],
    stacked: Sequence[tuple[int, int, StackPlan]],
    crossings_now: dict[int, int],
    crossings_before: dict[int, int],
) -> tuple[FormWarning, ...]:
    """Say what a run of separate pieces costs once Stack pieces has ordered it.

    The layer-by-layer wording ("lifts and moves between them on each of
    those layers") stops being true where pieces stack, so each such run says
    how often the nozzle crosses on it now, and how often it did before.
    """

    adapted: list[FormWarning] = []
    for warning in warnings:
        span = warning.layer_span
        if (
            warning.code is not FormWarningCode.PIECES_APART
            or span is None
            or not any(
                first <= span.last_layer and span.first_layer <= last
                for first, last, _plan in stacked
            )
        ):
            adapted.append(warning)
            continue
        layers = range(span.first_layer, span.last_layer + 1)
        now = sum(crossings_now.get(layer, 0) for layer in layers)
        before = sum(crossings_before.get(layer, 0) for layer in layers)
        head, _sep, _rest = warning.message.partition(", so the nozzle")
        # Only intervals where some piece printed layers in a row are listed,
        # so where the count did not drop, the lines' own breaks ate the
        # saving, and the wording says that rather than that nothing stacked.
        if now < before:
            tail = (
                f". Stack pieces prints a few layers of one piece at a time here, so the "
                f"nozzle lifts and crosses {_times(now)} on these layers instead of "
                f"{_times(before)}."
            )
        elif now == before:
            tail = (
                f". Stack pieces prints some layers of one piece in a row here, but the line "
                f"breaks between them as often as it saves, so the nozzle still lifts and "
                f"crosses {_times(now)} on these layers, the same as layer by layer."
            )
        else:
            tail = (
                f". Stack pieces prints some layers of one piece in a row here, but the line "
                f"breaks between them more often than it saves, so the nozzle lifts and "
                f"crosses {_times(now)} on these layers instead of {_times(before)}."
            )
        adapted.append(replace(warning, message=f"{head}{tail}"))
    return tuple(adapted)


def _times(count: int) -> str:
    return {1: "once", 2: "twice"}.get(count, f"{count} times")


def _crossings_by_layer(moves: Sequence[Move]) -> dict[int, int]:
    """How many crossings land on each layer: one lift, traverse and approach each."""

    landed: dict[int, int] = {}
    for move in moves:
        if move.kind is MoveKind.TRAVEL_LIFT:
            landed[move.layer_index] = landed.get(move.layer_index, 0) + 1
    return landed


def _link_points(reach: LayerEntry | None, head: _PathPoint) -> tuple[_PathPoint, ...]:
    """The coil from one rib piece to the next, on the layer they both sit on.

    A concavity or a hole splits a layer's raster into pieces.  Reaching the
    next piece is the same problem as reaching the next layer minus the climb —
    the head is already at this height — so it reuses the same constructions and
    keeps only the route's interior points, for the reason
    :func:`_entry_points` gives.
    """

    if reach is None or reach.entry_points is None:
        return ()
    return tuple(
        _PathPoint(
            x=float(point[0]),
            y=float(point[1]),
            z=head.z,
            layer=head.layer,
            flow=head.flow,
            extrusion_phase=head.extrusion_phase,
            comment="weave rib link",
            pattern_scale=head.pattern_scale,
            extra_extrusion_phases=head.extra_extrusion_phases,
            extra_pattern_scales=head.extra_pattern_scales,
        )
        for point in reach.entry_points[1:-1]
    )


def _entry_points(entry: LayerEntry | None, head: _PathPoint) -> tuple[_PathPoint, ...]:
    """The deposited climb into a layer, and the coil that reaches its first rib.

    The climb is a single vertical PRINT at the exact column the wall below
    finished on.  It carries the transition's proof facts because it is the one
    move that crosses between layers, and a reader looking for evidence that a
    layer change was deposited rather than travelled should find it there.

    Only the route's INTERIOR points follow.  Its first point is the climb
    column, which the climb already deposited, and its last is the rib the fill
    itself starts at; a run joins adjacent points with deposition, so emitting
    either again would lay one bead twice.  A direct entry has no interior
    points at all and correctly adds nothing — the join IS the route.  A wall
    ride has its kept corners here, which is what stops the emitted bead from
    collapsing into the straight chord the join would otherwise lay.
    """

    if entry is None:
        return ()
    facts: list[tuple[str, object]] = [
        ("interior_role", "layer_climb"),
        ("continuity_from_layer", entry.layer_index - 1),
        ("continuity_to_layer", entry.layer_index),
        ("continuity_route_class", entry.route_class),
        ("continuity_supported", entry.supported),
        ("continuity_candidate_xy_mm", round(entry.candidate_xy_mm, 6)),
        ("continuity_support_max_xy_mm", round(entry.support_max_xy_mm, 6)),
    ]
    if entry.proof_hash is not None:
        facts.append(("continuity_proof_hash", entry.proof_hash))
    climb = _PathPoint(
        x=entry.climb_xy[0],
        y=entry.climb_xy[1],
        z=head.z,
        layer=head.layer,
        flow=head.flow,
        extrusion_phase=head.extrusion_phase,
        comment="weave layer climb",
        metadata=tuple(facts),
        pattern_scale=head.pattern_scale,
        extra_extrusion_phases=head.extra_extrusion_phases,
        extra_pattern_scales=head.extra_pattern_scales,
    )
    if entry.entry_points is None:
        return (climb,)
    return (
        climb,
        *(
            _PathPoint(
                x=float(point[0]),
                y=float(point[1]),
                z=head.z,
                layer=head.layer,
                flow=head.flow,
                extrusion_phase=head.extrusion_phase,
                comment="weave wall entry",
                pattern_scale=head.pattern_scale,
                extra_extrusion_phases=head.extra_extrusion_phases,
                extra_pattern_scales=head.extra_pattern_scales,
            )
            for point in entry.entry_points[1:-1]
        ),
    )


def _extended_path(path: _RingPath, points: np.ndarray) -> _RingPath:
    """Carry a path on through ``points``, still as one continuous deposition.

    Everything but the position is inherited from the point the path already
    ended on — Z, layer, flow, extrusion phase — because this is the same
    stroke continuing, not a new one.  The extrusion phase matters most: the
    wall's first point is flowed against the phase of whatever preceded it, so
    inheriting the fill's phase leaves that arithmetic exactly as it was and a
    weld cannot change how the wall behind it is extruded.

    The comment is the fill's own with ``weld`` on the end, so the bead that
    joins a rib to its wall can be found and measured in the emitted file
    rather than inferred from where it sits.
    """

    tail = path.points[-1]
    return _RingPath(
        path.ring,
        (
            *path.points,
            *(
                _PathPoint(
                    x=float(point[0]),
                    y=float(point[1]),
                    z=tail.z,
                    layer=tail.layer,
                    flow=tail.flow,
                    extrusion_phase=tail.extrusion_phase,
                    comment=f"{tail.comment} weld",
                    extra_extrusion_phases=tail.extra_extrusion_phases,
                    extra_pattern_scales=tail.extra_pattern_scales,
                )
                for point in points
            ),
        ),
    )


def _bottom_regions(
    fills: tuple[_BottomFill, ...],
) -> tuple[tuple[BottomStroke, tuple[_RingPath, ...]], ...]:
    """Group one layer's bottom paths by the material region they came from.

    The plan is built layer-first, then by sorted region ordinal, then by
    segment, so a region's strokes are already consecutive here and grouping
    consecutively preserves both that order and the emitted order.  The first
    stroke of each group stands for the region: every stroke of one region
    carries the same polygon, tolerance, provenance and ordinal.
    """

    groups: list[tuple[BottomStroke, list[_RingPath]]] = []
    for item in fills:
        if not groups or groups[-1][0].outer_island_index != item.plan.outer_island_index:
            groups.append((item.plan, []))
        elif groups[-1][0].side_lobe and not item.plan.side_lobe:
            # A pinched floor's main lobe stands for it: the one stroke that
            # ends beside the wall, with the whole floor to prove steps in.
            groups[-1] = (item.plan, groups[-1][1])
        groups[-1][1].append(item.path)
    return tuple((plan, tuple(paths)) for plan, paths in groups)


def _bottom_fills_toward(
    sliced: SlicedForm,
    fills: tuple[_BottomFill, ...],
    *,
    overlap_fraction: float,
    toward: tuple[float, float],
    onward: tuple[float, float] | None = None,
    wall: np.ndarray | None = None,
    returning: bool = True,
) -> tuple[tuple[_RingPath, ...], bool]:
    """One region's bottom paths on one layer, laid to end beside ``toward``.

    ``fills`` are every stroke the plan gave that region, in its order.  Every
    point of a bottom stroke carries the same Z, layer, flow and label, and
    every stroke of a region seeds the same wall ring, so the first point of
    the first path is the template for all of them and only X and Y are new.
    ``onward`` is a point a little farther along the wall being joined.

    The second answer is whether what comes back is ONE spiral that goes in and
    comes back out, and so begins beside ``toward`` as well as ending there.
    ``wall`` is the wall being joined, as (x, y) points from its start, which
    such a spiral is measured against; ``returning=False`` asks for the
    one-way spiral (smooth where the floor takes one, closed rings where not)
    whatever the floor would allow.
    """

    template = fills[0].path.points[0]
    ring = fills[0].path.ring
    strokes = tuple(item.plan for item in fills)
    # A pinched floor's side lobes go down first, as planned; the main lobe is
    # the spiral asked to go in and come back out.
    sides = tuple(item.spiral.points for item in strokes if item.side_lobe)
    mains = tuple(item for item in strokes if not item.side_lobe)
    there_and_back = (
        lay_in_and_back_out(
            sliced,
            mains[0],
            overlap_fraction=overlap_fraction,
            toward=toward,
            onward=onward,
            wall=wall,
        )
        if returning and len(mains) == 1 and mains[0].spiral.fill_kind == "spiral"
        else None
    )
    laid = (
        (*sides, there_and_back)
        if there_and_back is not None
        else lay_toward(
            sliced,
            strokes,
            overlap_fraction=overlap_fraction,
            toward=toward,
            onward=onward,
            returning=False,
        )
    )
    return (
        tuple(
            _RingPath(
                ring,
                tuple(replace(template, x=float(point[0]), y=float(point[1])) for point in points),
            )
            for points in laid
        ),
        there_and_back is not None,
    )


# How many places along its wall each piece of a floor is tried from, about a
# coil apart, starting where the wall first comes to that piece.  Each try is a
# whole floor built and proved, so few: on a floor that refuses everywhere,
# 24 tries per piece made one job with supports run for minutes and lock up
# Pete's laptop (2026-12-01).
_FROM_THE_WALL_TRIES = 4
# The floors already laid off a wall, by everything they were laid from.  A
# job with supports builds its path several times over and asks again each
# time; the answer never changes, so it is worked out once.
_FROM_THE_WALL_MEMO: OrderedDict[tuple[object, ...], np.ndarray | None] = OrderedDict()
_FROM_THE_WALL_MEMO_SIZE = 256
_FROM_THE_WALL_LOCK = threading.Lock()
# How far a wall turn's points may stand from its floor's height and still be
# a level turn the floor can be laid off.
_LEVEL_TURN_MM = 1e-6


def floor_from_the_rim(
    sliced: SlicedForm,
    plan: BottomStroke,
    region: Polygon | None,
    *,
    end: tuple[float, float],
    wall: np.ndarray,
    above: np.ndarray,
    overlap_fraction: float,
    one_way_seat: tuple[float, float],
) -> tuple[np.ndarray, Polygon] | None:
    """The first floor of a base started on its rim, or ``None`` where it is laid as before.

    Laid after its own wall turn, which ends at ``end``: in, and back out
    beside it (:func:`clayline.weave_bottom.in_and_back_out_spiral`), so the
    layer starts and ends on the rim.  ``wall`` is that turn and ``above`` the
    wall turn of the layer above, which carries on from beside it, each as
    (x, y) points from its start; ``one_way_seat`` is where the floor it
    replaces, laid one way from the middle out, would end.  Only where both
    its steps are printed, the
    one in from its wall turn and the one out to the wall above: the floor's
    outermost line is open where it meets the wall, and those steps are what
    close it.  The form stack lays it and the drag preview draws it from this
    one answer.

    Two whole floors are laid over it, so where it cannot be laid whole, and
    those two cover every part of it (:func:`clayline.weave_bottom.floors_above_cover`),
    its seam may leave the slivers they close over (``buried``,
    :func:`clayline.weave_bottom.lay_in_and_back_out`); a floor that can be
    laid whole is laid whole, as before.  Its step out may be as long as its
    step in and its own opening put together (:func:`_rim_step_out_reach`).
    Without both, three bottom layers on Pete's tumblers and plain vases were
    refused over a few square millimetres of seam and a step out a millimetre
    too long (2026-12-03).
    """

    bead = sliced.bead_width
    above = np.asarray(above, dtype=np.float64)[:, :2]
    along = np.concatenate(([0.0], np.cumsum(np.hypot(*np.diff(above, axis=0).T))))
    ahead = int(np.searchsorted(along, 2.0 * bead))
    onward = None if ahead >= len(above) else (float(above[ahead][0]), float(above[ahead][1]))
    reach = _BOTTOM_OUTWARD_SPIRAL_REACH_COILS * bead
    reach_out = _rim_step_out_reach(bead, overlap_fraction)
    # Whole first: the slivers are taken only where no whole floor is printed,
    # and only where the two floors above cover all of this one.
    for buried in (False, True) if floors_above_cover(sliced) else (False,):
        returned = in_and_back_out_spiral(
            sliced,
            plan,
            region,
            seat=end,
            onward=onward,
            wall=wall,
            overlap_fraction=overlap_fraction,
            one_way_seat=one_way_seat,
            buried=buried,
        )
        if returned is None:
            continue
        laid, filled = returned
        first = (float(laid[0][0]), float(laid[0][1]))
        last = (float(laid[-1][0]), float(laid[-1][1]))
        if _wall_step_in(
            (end, first), filled, wall, bead_width=bead, tolerance=plan.tolerance, reach=reach
        ) and _floor_step_out(
            (last, (float(above[0][0]), float(above[0][1]))),
            np.asarray(laid, dtype=np.float64),
            filled,
            bead_width=bead,
            tolerance=plan.tolerance,
            reach=reach_out,
            edge_is_wall=filled is not plan.region,
        ):
            return returned
    return None


def _rim_step_out_reach(bead: float, overlap_fraction: float) -> float:
    """How long the step out from a base's first floor laid from its rim may be.

    That floor is seated where its wall turn ended, the one place it can be
    (:func:`floor_from_the_rim`).  It begins within the reach of that point,
    which its step in is held to, and ends on its outermost ring two lines
    back from where it began, by design; so its step out, back to that point
    where the wall above starts, is never longer than those two put together.
    Where the wall's first turn laps past its own start, the floor begins
    beside that start rather than straight in from the turn's end, and the
    step out runs the lap's length too.  Taking the reach and the two lines
    as square to each other is no bound: on Pete's plain vase the floor's two
    ends lie exactly two lines apart, and its step out came within half a
    millimetre of that allowance (2026-12-04).  The step is still held to
    running inside its wall and through none of the floor it leaves.
    """

    return (
        _BOTTOM_OUTWARD_SPIRAL_REACH_COILS
        + RETURNING_SPIRAL_LEAD_SPACINGS * (1.0 - overlap_fraction)
    ) * bead


def _laid_from_the_wall(
    sliced: SlicedForm,
    plan: BottomStroke,
    *,
    overlap_fraction: float,
    seat: tuple[float, float],
    onward: tuple[float, float] | None,
    wall: np.ndarray,
    buried: bool = False,
) -> np.ndarray | None:
    """:func:`clayline.weave_bottom.lay_from_the_wall`, worked out once per question."""

    key = (
        plan.filled.wkb,
        plan.spiral.fill_kind,
        plan.region_ordinal,
        plan.tolerance,
        plan.rounded,
        float(sliced.bead_width),
        float(overlap_fraction),
        seat,
        onward,
        np.ascontiguousarray(wall, dtype=np.float64).tobytes(),
        buried,
    )
    with _FROM_THE_WALL_LOCK:
        if key in _FROM_THE_WALL_MEMO:
            _FROM_THE_WALL_MEMO.move_to_end(key)
            return _FROM_THE_WALL_MEMO[key]
    points = lay_from_the_wall(
        sliced,
        plan,
        overlap_fraction=overlap_fraction,
        seat=seat,
        onward=onward,
        wall=wall,
        buried=buried,
    )
    with _FROM_THE_WALL_LOCK:
        _FROM_THE_WALL_MEMO[key] = points
        _FROM_THE_WALL_MEMO.move_to_end(key)
        while len(_FROM_THE_WALL_MEMO) > _FROM_THE_WALL_MEMO_SIZE:
            _FROM_THE_WALL_MEMO.popitem(last=False)
    return points


def _touches_only_at(step: LineString, laid: LineString, ends: Sequence[np.ndarray]) -> bool:
    """Whether ``step`` meets ``laid`` nowhere but at one of the points ``ends``."""

    met = step.intersection(laid)
    if met.is_empty:
        return True
    return all(
        part.geom_type == "Point"
        and min(part.distance(ShapelyPoint(float(end[0]), float(end[1]))) for end in ends) <= 1e-6
        for part in getattr(met, "geoms", (met,))
        if not part.is_empty
    )


def _floor_from_its_wall(
    sliced: SlicedForm,
    fills: tuple[_BottomFill, ...],
    group: tuple[_RingPath, ...],
    *,
    overlap_fraction: float,
    inside_wall: bool,
    buried: bool = False,
) -> tuple[_RingPath, ...] | None:
    """One layer's floor laid as turns off its own wall, as one run; ``None`` where it cannot.

    Asked only where the floor laid before its wall would cost a lift: on a
    Layered bottom the step up from the wall below can only be a wall's own
    layer change, and a pinched floor's pieces, or a floor whose wall starts
    where no spiral can be seated beside it (a mug's handle, Pete's mug,
    2026-12-01), cannot all end beside the wall's start.  So the wall is laid
    from its start, and each piece of the floor — each lobe of a pinched
    floor, or the whole floor — is laid where the wall first comes to it: the
    floor goes in and comes back out beside that point of the wall
    (:func:`clayline.weave_bottom.lay_from_the_wall`), and the wall carries on
    from the very point it left.  Nothing crosses from one piece to another;
    the wall itself is the way between them.

    Each piece is tried from up to ``_FROM_THE_WALL_TRIES`` points of its
    wall, about a coil apart, and every step on and off is held to the proofs
    a floor's steps to its wall always are: short, inside the floor or over
    the wall's own bead, and through none of the floor just laid.

    A turn that climbs as it goes round (Vase mode) is held at the floor's
    height from its start to the last place a piece is laid off it, and then
    makes its whole climb over the rest of its lap, in the same shape it had
    (Pete asked for Vase mode too, 2026-12-01).  ``None`` where the turn does
    not start at the floor's height or ever goes down, or any piece finds no
    such point.

    Asked first, too, on the print's first layer of a base started on its rim
    for a lead-in ring, so the piece starts with its wall; ``buried`` then says
    two more bottom layers are laid over that floor
    (:func:`clayline.weave_bottom.lay_in_and_back_out`).
    """

    if not group or not fills:
        return None
    wall = group[0]
    turn = _first_turn(wall)
    count = len(turn)
    if count < 4:
        return None
    level = fills[0].path.points[0].z
    heights = np.asarray([point.z for point in wall.points[:count]], dtype=np.float64)
    # A turn that climbs as it goes round (Vase mode) starts at the floor's
    # height; it is held there up to the last place a piece of floor is laid
    # off it, and makes its whole climb over the rest of its lap.
    climbing = bool(np.any(np.abs(heights - level) > _LEVEL_TURN_MM))
    if climbing and (
        abs(float(heights[0]) - level) > _LEVEL_TURN_MM
        or bool(np.any(np.diff(heights) < -_LEVEL_TURN_MM))
        or float(heights[-1]) - level <= _LEVEL_TURN_MM
    ):
        return None
    bead = sliced.bead_width
    spacing = bead * (1.0 - overlap_fraction)
    reach = _BOTTOM_OUTWARD_SPIRAL_REACH_COILS * bead
    reach_out = math.hypot(reach, RETURNING_SPIRAL_LEAD_SPACINGS * spacing)
    closed = bool(np.hypot(*(turn[-1] - turn[0])) <= 1e-6)
    steps = np.hypot(*np.diff(turn, axis=0).T)
    along = np.concatenate(([0.0], np.cumsum(steps)))
    lobes = [item.plan.filled for item in fills]
    try:
        distances = np.asarray(
            [[lobe.distance(ShapelyPoint(x, y)) for lobe in lobes] for x, y in turn],
            dtype=np.float64,
        )
    except ShapelyError:
        return None
    owner = distances.argmin(axis=1)
    laid_lines: list[LineString] = []
    excursions: list[tuple[int, _RingPath]] = []
    for position, item in enumerate(fills):
        plan = item.plan
        others = [index for index in range(len(lobes)) if index != position]
        # The wall's points at this piece, clear of every other piece by half
        # a coil; the last point of a closed turn is its first again.
        candidates = [
            index
            for index in range(count - 1 if closed else count)
            if owner[index] == position
            and (not others or float(distances[index, others].min()) >= bead / 2.0)
        ]
        tried: list[int] = []
        for index in candidates:
            if tried and along[index] - along[tried[-1]] < bead:
                continue
            tried.append(index)
            if len(tried) >= _FROM_THE_WALL_TRIES:
                break
        found: tuple[int, _RingPath] | None = None
        for index in tried:
            seat = (float(turn[index][0]), float(turn[index][1]))
            onward_line = (
                np.vstack((turn[index:], turn[1 : index + 1]))
                if closed
                else np.vstack((turn[index:], turn[:index]))
            )
            onward_along = np.concatenate(
                ([0.0], np.cumsum(np.hypot(*np.diff(onward_line, axis=0).T)))
            )
            ahead = int(np.searchsorted(onward_along, 2.0 * bead))
            onward = (
                None
                if ahead >= len(onward_line)
                else (float(onward_line[ahead][0]), float(onward_line[ahead][1]))
            )
            points = _laid_from_the_wall(
                sliced,
                plan,
                overlap_fraction=overlap_fraction,
                seat=seat,
                onward=onward,
                wall=onward_line,
                buried=buried,
            )
            if points is None or len(points) < 2:
                continue
            start = np.asarray(points[0], dtype=np.float64)
            end = np.asarray(points[-1], dtype=np.float64)
            here = np.asarray(seat, dtype=np.float64)
            if (
                float(np.hypot(*(start - here))) > reach
                or float(np.hypot(*(end - here))) > reach_out
            ):
                continue
            try:
                if inside_wall:
                    held = all(
                        _inside_its_wall(
                            plan.region,
                            (float(point[0]), float(point[1])),
                            seat,
                            bead_width=bead,
                            tolerance=plan.tolerance,
                        )
                        is not None
                        for point in (start, end)
                    )
                else:
                    held = all(
                        reaching_connector(
                            plan.region,
                            (float(point[0]), float(point[1])),
                            seat,
                            tolerance=plan.tolerance,
                        )
                        is not None
                        for point in (start, end)
                    )
                if not held:
                    continue
                floor_line = LineString(points)
                step_in = LineString((seat, (float(start[0]), float(start[1]))))
                step_out = LineString(((float(end[0]), float(end[1])), seat))
                if step_in.length > 0.0 and not _touches_only_at(step_in, floor_line, (start, end)):
                    continue
                if step_out.length > 0.0 and not _touches_only_at(
                    step_out, floor_line, (start, end)
                ):
                    continue
                # No piece is laid within half a line of another piece's
                # floor, nor stepped onto across one.
                pieces = [floor_line, step_in, step_out]
                if any(
                    piece.length > 0.0 and piece.distance(other) < spacing / 2.0
                    for piece in pieces
                    for other in laid_lines
                ):
                    continue
            except ShapelyError:
                continue
            template = item.path.points[0]
            found = (
                index,
                _RingPath(
                    item.path.ring,
                    tuple(replace(template, x=float(x), y=float(y)) for x, y in points),
                ),
            )
            laid_lines.append(floor_line)
            break
        if found is None:
            return None
        excursions.append(found)
    excursions.sort(key=lambda entry: entry[0])
    if climbing:
        last = excursions[-1][0]
        rise = float(heights[-1]) - level
        reached = (float(heights[last]) - level) / rise
        if reached >= 1.0 - 1e-9:
            return None
        held = list(wall.points)
        for position in range(count):
            share = (float(heights[position]) - level) / rise
            climbed = 0.0 if position <= last else max(0.0, (share - reached) / (1.0 - reached))
            held[position] = replace(held[position], z=level + rise * climbed)
        wall = _RingPath(wall.ring, tuple(held))
    run: list[_RingPath] = []
    begin = 0
    for index, floor in excursions:
        run.append(_RingPath(wall.ring, wall.points[begin : index + 1]))
        run.append(floor)
        begin = index
    run.append(_RingPath(wall.ring, wall.points[begin:]))
    return (*run, *group[1:])


# The longest step the print's first floor may take out to its wall's start,
# in coils, where the part beyond an ordinary step runs through floor too
# narrow for a ring.
_FIRST_STEP_LONGEST_COILS = 4.0


def _first_floor_reaching_out(
    sliced: SlicedForm,
    floor: _RingPath,
    plan: BottomStroke,
    group: tuple[_RingPath, ...],
    *,
    overlap_fraction: float,
    inside_wall: bool,
    area: Polygon | None = None,
    reseat: Callable[[tuple[float, float]], np.ndarray] | None = None,
) -> tuple[_RingPath, ...] | None:
    """The print's first floor joined to its wall by a longer step out; or ``None``.

    The very first thing printed may begin anywhere, so a first floor that
    cannot go in and come back out is laid from its middle out.  Where its
    wall starts out at the tip of a part of the floor narrower than a coil —
    the root of a mug's handle, where no ring fits and the wall's own bead
    lays all the clay (Pete's mug, 2026-12-01) — the floor ends on its
    rim where a straight step from there to the wall's start runs down the
    middle of that narrow part, farthest from the wall's line, and the step
    runs on to it, up to ``_FIRST_STEP_LONGEST_COILS`` coils, instead of
    lifting.

    Every proof of an ordinary step out holds, and beyond the reach of one the
    bead runs only where no ring of this floor fits and keeps half a line clear
    of the floor laid.  ``area`` is what the floor was filled in, the plan's
    outline by default, and ``reseat`` lays it again from its middle out to
    end beside a given point, by default as the plan would.  ``None``
    otherwise.
    """

    if not group:
        return None
    bead = sliced.bead_width
    spacing = bead * (1.0 - overlap_fraction)
    reach = _BOTTOM_OUTWARD_SPIRAL_REACH_COILS * bead
    longest = _FIRST_STEP_LONGEST_COILS * bead
    seat = (group[0].points[0].x, group[0].points[0].y)
    here = ShapelyPoint(seat)
    region = plan.region if area is None else area
    try:
        narrow = region.difference(region.buffer(-bead / 2.0).buffer(bead / 2.0))
        # The step may stray from the floor no farther than the wall's start
        # itself stands from it.
        slack = float(region.distance(here)) * 1.01 + 1e-3
        if narrow.is_empty or narrow.distance(here) > slack:
            return None
        edge = region.boundary
        room = region.buffer(slack)
        rim = (plan.filled if area is None else area).buffer(-bead / 2.0)
        best: tuple[tuple[float, float], tuple[float, float]] | None = None
        for part in getattr(rim, "geoms", (rim,)):
            if part.is_empty or part.geom_type != "Polygon":
                continue
            ring = part.exterior
            for along in np.arange(0.0, ring.length, 0.5):
                foot = ring.interpolate(float(along))
                length = foot.distance(here)
                if not reach < length <= longest:
                    continue
                chord = LineString(((foot.x, foot.y), seat))
                if not room.covers(chord):
                    continue
                clearance = min(
                    edge.distance(chord.interpolate(float(t)))
                    for t in np.arange(0.0, max(length - bead / 2.0, 0.5), 0.5)
                )
                key = (round(float(clearance), 6), -float(length))
                if best is None or key > best[0]:
                    best = (key, (foot.x, foot.y))
        if best is None:
            return None
        if reseat is None:
            (points,) = lay_toward(
                sliced,
                (plan,),
                overlap_fraction=overlap_fraction,
                toward=best[1],
                returning=False,
            )
        else:
            points = reseat(best[1])
    except (ShapelyError, ValueError, FillError):
        return None
    if points is None or len(points) < 2:
        return None
    template = floor.points[0]
    floor = _RingPath(
        floor.ring, tuple(replace(template, x=float(x), y=float(y)) for x, y in points)
    )
    end = (floor.points[-1].x, floor.points[-1].y)
    length = math.hypot(seat[0] - end[0], seat[1] - end[1])
    if length <= reach or length > longest:
        return None
    try:
        route = (
            _inside_its_wall(region, end, seat, bead_width=bead, tolerance=plan.tolerance)
            if inside_wall
            else reaching_connector(region, end, seat, tolerance=plan.tolerance)
        )
        if route is None or _crosses_its_own_fill(floor, np.asarray((end, seat))):
            return None
        beyond = substring(LineString((end, seat)), reach, length)
        if beyond.difference(narrow.buffer(slack)).length > 1e-6:
            return None
        laid = LineString([(point.x, point.y) for point in floor.points])
        if beyond.distance(laid) < spacing / 2.0:
            return None
    except (ShapelyError, ValueError):
        return None
    return (floor, *group)


def _seated_fills(
    sliced: SlicedForm,
    items: tuple[_BottomFill, ...],
    walls: dict[int, np.ndarray],
    *,
    settings: WeaveSettings,
) -> tuple[tuple[_BottomFill, ...], bool]:
    """One region's bottom paths on one layer, filled inside its own walls as laid.

    ``walls`` maps each of the region's wall rings to its line at the floor's
    height.  The second answer is whether the walls made no clean area, so the
    plan's own paths to the outline come back for the caller to say so.  When
    nothing changes the very ``items`` given come back, so a caller can tell.
    """

    plans = tuple(item.plan for item in items)
    strokes, kept_outline = seat_inside_walls(
        sliced,
        plans,
        walls=walls,
        overlap_fraction=settings.overlap_fraction,
        bottom_alternate=settings.bottom_alternate,
    )
    if len(strokes) == len(plans) and all(
        seated is planned for seated, planned in zip(strokes, plans, strict=True)
    ):
        return items, kept_outline
    template = items[0].path.points[0]
    ring = items[0].path.ring
    return (
        tuple(
            _BottomFill(
                path=_RingPath(
                    ring,
                    tuple(
                        replace(template, x=float(point[0]), y=float(point[1]))
                        for point in stroke.spiral.points
                    ),
                ),
                plan=stroke,
            )
            for stroke in strokes
        ),
        kept_outline,
    )


def _one_way_spiral(
    sliced: SlicedForm,
    plan: BottomStroke,
    region: Polygon | None,
    *,
    seat: tuple[float, float],
    overlap_fraction: float,
) -> tuple[np.ndarray, Polygon]:
    """A floor's one-way spiral from its rim inward, starting beside ``seat``.

    :func:`clayline.weave_bottom.one_way_spiral`, which the drag preview asks
    too, so the floor dragged is the floor that settles.
    """

    return one_way_spiral(sliced, plan, region, seat=seat, overlap_fraction=overlap_fraction)


def _meet_without_crossing(
    lower: tuple[_PathPoint, ...],
    upper: tuple[_PathPoint, ...],
    *,
    most: float,
) -> tuple[tuple[_PathPoint, ...], tuple[_PathPoint, ...], bool]:
    """Two floors joined by a straight step up, cut so the step crosses neither line.

    ``lower`` ends where the step leaves it and ``upper`` begins where the step
    arrives.  Where the step would cross the lower line before leaving it, the
    lower floor ends at the last such crossing instead; where it would cross
    the upper line before arriving, the upper floor begins at the first.  What
    is cut away is the curl of a spiral's innermost ring, never more than
    ``most`` millimetres of either line; whether that leaves any floor bare is
    the caller's to measure (:func:`_cut_leaves_no_bare_floor`).

    The third answer is whether the step now crosses neither line.  ``False``
    hands back both floors as they were, for the step to be lifted instead:
    more would have to be cut than ``most``, or the geometry cannot be measured.
    """

    original_lower, original_upper = lower, upper
    for _attempt in range(4):
        if len(lower) < 2 or len(upper) < 2:
            return original_lower, original_upper, False
        start = (lower[-1].x, lower[-1].y)
        end = (upper[0].x, upper[0].y)
        if math.hypot(end[0] - start[0], end[1] - start[1]) <= 1e-9:
            break
        try:
            step = LineString((start, end))
            cut_lower = _cut_at_crossing(lower, step, keep="before", away_from=start)
            cut_upper = (
                None
                if cut_lower is not None
                else _cut_at_crossing(upper, step, keep="after", away_from=end)
            )
        except ShapelyError:
            return original_lower, original_upper, False
        if cut_lower is not None:
            lower = cut_lower
        elif cut_upper is not None:
            upper = cut_upper
        else:
            break
    else:
        return original_lower, original_upper, False
    if (
        _path_length(original_lower) - _path_length(lower) > most
        or _path_length(original_upper) - _path_length(upper) > most
    ):
        return original_lower, original_upper, False
    return lower, upper, True


def _cut_leaves_no_bare_floor(
    cuts: tuple[tuple[tuple[_PathPoint, ...], tuple[_PathPoint, ...], Polygon], ...],
    step: tuple[tuple[float, float], ...],
    *,
    cover: float,
) -> bool:
    """Whether cutting a spiral's innermost curl for a step leaves no floor bare.

    ``cuts`` is each floor as laid before and after the cut, with its area;
    ``cover`` is half a coil.  The floor the full spiral covered, less what the
    cut spiral and the step itself cover, must come to no more than about a
    square millimetre, the floor a spiral that goes in and back out may leave.
    A cut that cannot be measured leaves floor bare.
    """

    try:
        (start, end) = step
        laid = (
            LineString(step).buffer(cover, quad_segs=8)
            if math.hypot(end[0] - start[0], end[1] - start[1]) > 1e-9
            else None
        )
        for original, cut, area in cuts:
            if cut is original:
                continue
            before = shapely.intersection(
                LineString([(point.x, point.y) for point in original]).buffer(cover, quad_segs=8),
                area,
                grid_size=_STEP_GRID_MM,
            )
            after = LineString([(point.x, point.y) for point in cut]).buffer(cover, quad_segs=8)
            if laid is not None:
                after = shapely.union(after, laid, grid_size=_STEP_GRID_MM)
            if shapely.difference(before, after, grid_size=_STEP_GRID_MM).area > _CUT_BARE_MM2:
                return False
    except ShapelyError:
        return False
    return True


def _path_length(points: tuple[_PathPoint, ...]) -> float:
    return float(
        sum(
            math.hypot(after.x - before.x, after.y - before.y) for before, after in pairwise(points)
        )
    )


def _cut_at_crossing(
    path: tuple[_PathPoint, ...],
    step: LineString,
    *,
    keep: str,
    away_from: tuple[float, float],
) -> tuple[_PathPoint, ...] | None:
    """``path`` cut where ``step`` crosses it, or ``None`` where it does not.

    ``keep="before"`` keeps the path up to the crossing nearest the step's far
    end (the step leaves the path's end); ``keep="after"`` keeps it from the
    crossing nearest the step's start (the step arrives at the path's start).
    Meeting the path at ``away_from``, its own joining point, is no crossing.
    """

    line = LineString([(point.x, point.y) for point in path])
    met = step.intersection(line)
    if met.is_empty:
        return None
    candidates: list[tuple[float, float]] = []
    for part in getattr(met, "geoms", (met,)):
        for x, y in part.coords:
            if math.hypot(x - away_from[0], y - away_from[1]) > 1e-6:
                candidates.append((float(x), float(y)))
    if not candidates:
        return None
    along_step = [step.project(ShapelyPoint(x, y)) for x, y in candidates]
    chosen = candidates[
        int(np.argmax(along_step)) if keep == "before" else int(np.argmin(along_step))
    ]
    xy = np.asarray([(point.x, point.y) for point in path], dtype=np.float64)
    arcs = np.concatenate(([0.0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))))
    at = line.project(ShapelyPoint(*chosen))
    if keep == "before":
        kept = [point for point, arc in zip(path, arcs, strict=True) if arc < at - 1e-9]
        if not kept:
            return None
        return (*kept, replace(kept[-1], x=chosen[0], y=chosen[1]))
    kept = [point for point, arc in zip(path, arcs, strict=True) if arc > at + 1e-9]
    if not kept:
        return None
    return (replace(kept[0], x=chosen[0], y=chosen[1]), *kept)


def _wall_step_in(
    route: tuple[tuple[float, float], ...],
    area: Polygon,
    wall: np.ndarray,
    *,
    bead_width: float,
    tolerance: float | None,
    reach: float,
) -> bool:
    """Whether the step from a wall turn's end to the rim of its own floor is printed.

    No longer than ``reach``, and in clay: the floor's own area, or the wall
    turn's own bead, which is already down.  The step leaves from the middle of
    the wall's line, and on a turn that does not quite close it runs across the
    wall's own first bead to reach the floor.  A step that cannot be measured
    is not printed.
    """

    (start, end) = route
    length = math.hypot(end[0] - start[0], end[1] - start[1])
    if length > reach:
        return False
    if length <= 1e-9:
        return True
    try:
        if contained_connector(area, start, end, tolerance=tolerance) is not None:
            return True
        clay = shapely.union(
            area, LineString(wall).buffer(bead_width / 2.0), grid_size=_STEP_GRID_MM
        )
        line = LineString(route)
        return bool(clay.covers(line) if tolerance is None else clay.buffer(tolerance).covers(line))
    except ShapelyError:
        return False


def _centre_step_up(
    route: tuple[tuple[float, float], ...],
    areas: tuple[Polygon, Polygon],
    *,
    tolerances: tuple[float | None, float | None],
    reach: float,
) -> bool:
    """Whether the step from one floor's middle up to the next floor's middle is printed.

    No longer than ``reach``, and inside both floors, each proved on its own.
    """

    (start, end) = route
    length = math.hypot(end[0] - start[0], end[1] - start[1])
    if length > reach:
        return False
    if length <= 1e-9:
        return True
    try:
        return all(
            contained_connector(area, start, end, tolerance=tolerance) is not None
            for area, tolerance in zip(areas, tolerances, strict=True)
        )
    except ShapelyError:
        return False


def _floor_step_out(
    route: tuple[tuple[float, float], ...],
    fill: _RingPath | np.ndarray,
    area: Polygon,
    *,
    bead_width: float,
    tolerance: float | None,
    reach: float,
    edge_is_wall: bool = True,
) -> bool:
    """Whether the step from a floor's rim out to its own wall's start is printed.

    No longer than ``reach``, inside the wall's outer face or reaching a wall
    that stands off its floor (:func:`_inside_its_wall`), and never through the
    floor it has just left.  ``edge_is_wall`` is whether the floor was filled
    inside its own wall; one that kept the outline is held to the reaching
    rule alone.
    """

    (start, end) = route
    length = math.hypot(end[0] - start[0], end[1] - start[1])
    if length > reach:
        return False
    if length <= 1e-9:
        return True
    try:
        proved = (
            _inside_its_wall(area, start, end, bead_width=bead_width, tolerance=tolerance)
            if edge_is_wall
            else _reaching_connector(area, start, end, tolerance=tolerance)
        )
        if proved is None:
            return False
        return not _crosses_its_own_fill(fill, np.asarray(route, dtype=np.float64))
    except ShapelyError:
        return False


def _inside_its_wall(
    area: Polygon,
    start: tuple[float, float],
    end: tuple[float, float],
    *,
    bead_width: float,
    tolerance: float | None,
) -> np.ndarray | None:
    """The straight step out from a floor filled inside its own wall to that wall's start.

    The floor's edge is the wall's own line, so the wall starts on that edge,
    and the straight step to it may cut a little outside the floor where the
    weave dents the edge between them.  It may leave the floor by up to half a
    coil: inside the wall's outer face, over the wall's own bead, never across
    open air.  A wall that starts farther out than that — where the weave
    loops at a sharp hollow — is reached as any wall standing off its floor
    is (:func:`reaching_connector`).  ``None`` where neither holds, or the
    step cannot be measured.
    """

    try:
        reached = _reaching_connector(area, start, end, tolerance=tolerance)
        if reached is not None:
            return reached
        line = LineString((start, end))
        slack = bead_width / 2.0 + (0.0 if tolerance is None else tolerance)
        if not area.buffer(slack).covers(line):
            return None
    except ShapelyError:
        return None
    return np.asarray((start, end), dtype=np.float64)


def _crosses_its_own_fill(fill: _RingPath | np.ndarray, step: np.ndarray) -> bool:
    """Whether the bead ``step`` runs through the bottom path it steps out from.

    ``step`` leaves ``fill`` at its last point, so meeting it there is no
    crossing.  Nor is meeting its FIRST point: a spiral that goes in and comes
    back out begins at the wall's start when the wall starts inside its rim,
    and the step out ends there, the two sides of a V.  Anywhere else is clay
    already laid on this layer.  ``fill`` is the path, or its (x, y) points.
    """

    xy = (
        np.asarray(fill, dtype=np.float64)[:, :2]
        if isinstance(fill, np.ndarray)
        else np.asarray([(point.x, point.y) for point in fill.points], dtype=np.float64)
    )
    laid = LineString(xy)
    met = LineString(step).intersection(laid)
    if met.is_empty:
        return False
    ends = (
        ShapelyPoint(float(xy[-1][0]), float(xy[-1][1])),
        ShapelyPoint(float(xy[0][0]), float(xy[0][1])),
    )
    return any(
        part.geom_type != "Point" or min(part.distance(end) for end in ends) > 1e-6
        for part in getattr(met, "geoms", (met,))
    )


def _with_base_perimeter(wall: _RingPath, floor: VaseFloor) -> _RingPath:
    """Finish the level perimeter, then climb from its endpoint in the same stroke."""

    assert floor.perimeter_flow is not None and floor.rise_factors is not None
    seam = wall.points[0]
    perimeter = [
        replace(
            seam,
            x=float(x),
            y=float(y),
            flow=float(flow),
            comment="weave base perimeter",
            metadata=(),
        )
        for (x, y), flow in zip(floor.xy[:-1], floor.perimeter_flow[:-1], strict=True)
    ]
    perimeter.append(
        replace(
            seam,
            flow=float(floor.perimeter_flow[-1]),
            metadata=(*seam.metadata, ("vase_base_end", True)),
        ),
    )
    # The last perimeter point already IS the first point of the climb.
    # Scale the combined clay track after all weave and image adjustments.
    # A floor followed by a separate floor stroke leaves the shared last
    # sample to the next group.
    end = min(len(wall.points), 1 + len(floor.rise_factors))
    rise = tuple(
        replace(
            point,
            flow=point.flow * float(factor),
            metadata=(*point.metadata, ("vase_rise_flow", point.flow)),
        )
        for point, factor in zip(wall.points[1:end], floor.rise_factors[: end - 1], strict=True)
    )
    return replace(
        wall, points=(*perimeter, *rise, *wall.points[end:]), perimeter_count=len(perimeter)
    )


def _first_turn(path: _RingPath) -> np.ndarray:
    """The (x, y) points of a wall path's first turn round the form.

    A wall laid flat is one turn already.  A wall that climbs as it goes round
    is one path for the whole pot from its last bottom layer up — tens of
    thousands of points lying over one another — and what a floor is measured
    against is only the turn it is joined to.  Every point of a turn carries
    that turn's own layer but the last, which already carries the next.
    """

    if path.perimeter_count:
        return np.asarray([(p.x, p.y) for p in path.points[: path.perimeter_count]])
    layer = path.points[0].layer
    turn = [(path.points[0].x, path.points[0].y)]
    for point in path.points[1:]:
        if point.layer != layer:
            break
        turn.append((point.x, point.y))
    return np.asarray(turn, dtype=np.float64)


def _a_little_farther_along(path: _RingPath, distance: float) -> tuple[float, float] | None:
    """The first point of ``path`` at least ``distance`` along it from its start.

    Enough to say which way round a wall runs from its seam.  ``None`` for a
    path too short to say.
    """

    travelled = 0.0
    for previous, point in zip(path.points, path.points[1:], strict=False):
        travelled += math.hypot(point.x - previous.x, point.y - previous.y)
        if travelled >= distance:
            return (point.x, point.y)
    return None


def _bottom_seed_ring(sliced: SlicedForm, entry: BottomStroke) -> Ring:
    """The wall ring on the bottom stroke's OWN layer with its own provenance.

    Fail-closed and exact.  This lookup used to read layer ZERO's rings for
    every bottom layer and clamp the index with ``min(...)``, so a form whose
    island count changed across the base silently seeded a stroke with a
    stranger's ring and never said so.  Zero or two matches is a topology this
    module cannot honestly sequence, so it refuses rather than falling back to
    ring zero.
    """

    layer = sliced.layers[entry.spiral.bottom_layer_index]
    matches = tuple(
        ring for ring in layer.rings if ring.provenance.island_index == entry.outer_island_index
    )
    if len(matches) != 1:
        raise FormStackError(
            f"bottom layer {entry.spiral.bottom_layer_index + 1} has {len(matches)} wall "
            f"rings with island provenance {entry.outer_island_index}; a bottom fill must "
            "weld to exactly one wall ring of its own island"
        )
    return matches[0]


def _bottom_unwelded_wall_warning(
    layer_index: int, plan: BottomStroke, *, too_far: bool = False
) -> FormWarning:
    """Say out loud that a bottom skin had to lift to reach its own wall.

    One-based layer and one-based SORTED region ordinal in the sentence, because
    that is what a potter counts on the bed; the original zero-based outer
    provenance in ``ring``, because that is what addresses the ring.  Only a
    refused SAME-REGION weld reaches here: cross-island travel, hole-wall travel
    and already-separate fill segments are intentional and stay quiet.

    Every fill ends beside its wall's start, so the lift is one short step.

    ``too_far`` is a spiral whose wall starts beyond a short step from its end,
    so no join was even asked for.
    """

    if too_far:
        return FormWarning(
            code=FormWarningCode.BOTTOM_UNWELDED_WALL,
            severity=Severity.WARNING,
            message=(
                f"layer {layer_index + 1}: the wall of island "
                f"{plan.region_ordinal + 1} of {plan.region_count} starts too far from where "
                "its bottom fill ends to be joined by a short step, so the printer lifts and "
                "travels there instead of laying a joining bead. Expect one extra lift and a "
                "start mark where the wall begins."
            ),
            ring=RingProvenance(layer_index, plan.outer_island_index),
            layer_span=LayerSpan(layer_index, layer_index),
        )
    return FormWarning(
        code=FormWarningCode.BOTTOM_UNWELDED_WALL,
        severity=Severity.WARNING,
        message=(
            f"layer {layer_index + 1}: the bottom fill of island "
            f"{plan.region_ordinal + 1} of {plan.region_count} ends beside its own wall "
            "but cannot reach it through its own clay, so the printer lifts for that "
            "short step instead of laying a joining bead. Expect a small start mark "
            "where the wall begins."
        ),
        ring=RingProvenance(layer_index, plan.outer_island_index),
        layer_span=LayerSpan(layer_index, layer_index),
    )


def _bottom_outline_warning(layer_index: int, plan: BottomStroke) -> FormWarning:
    """Say that one layer's floor could not follow its woven wall and kept the outline."""

    return FormWarning(
        code=FormWarningCode.BOTTOM_ON_OUTLINE,
        severity=Severity.WARNING,
        message=(
            f"layer {layer_index + 1}: the bottom of island {plan.region_ordinal + 1} of "
            f"{plan.region_count} could not be fitted inside its woven wall, so on this layer "
            "it fills the form's outline instead. Where the weave swings in, a little of it "
            "may show outside the wall."
        ),
        ring=RingProvenance(layer_index, plan.outer_island_index),
        layer_span=LayerSpan(layer_index, layer_index),
    )


def _base_turns_lifted(sliced: SlicedForm, walls_by_layer: Sequence[tuple[_RingPath, ...]]) -> bool:
    """Whether any wall turn under the top base layer stands off its own layer's height."""

    return any(
        abs(point.z - sliced.layers[layer_index].z) > _LEVEL_TURN_SLACK_MM
        for layer_index, walls in enumerate(walls_by_layer[:-1])
        for point in walls[0].points
    )


def _bottom_layer_by_layer_warning(cause: str) -> FormWarning:
    """Say that this base could not be laid taking turns, and why."""

    why = (
        "Z-blend follows this form's split top, which keeps every turn of the wall climbing"
        if cause == "split_top"
        else "this pattern's profile blend rides the wall under the base up and down, so a "
        "floor laid after its wall would sit below it"
    )
    return FormWarning(
        code=FormWarningCode.BOTTOM_LAYER_BY_LAYER,
        severity=Severity.WARNING,
        message=(
            f"The bottom layers cannot take turns here: {why}. Each bottom layer is laid on "
            "its own instead, ending beside its own wall."
        ),
    )


def _bottom_base_lift_warning(layer_index: int, plan: BottomStroke, step: str) -> FormWarning:
    """Say that a base laid taking turns had to lift between two of its pieces."""

    where = (
        "its wall turn ends too far from where its bottom starts, or the step between them "
        "would leave the clay"
        if step == "wall_to_floor"
        else "the middle of the bottom below is too far from the middle of this one, or the "
        "step between them would leave the clay or run across a line of one of those bottoms"
    )
    return FormWarning(
        code=FormWarningCode.BOTTOM_UNWELDED_WALL,
        severity=Severity.WARNING,
        message=(
            f"layer {layer_index + 1}: {where}, so the printer lifts there instead of laying "
            "a joining bead. Expect one extra lift and a small start mark."
        ),
        ring=RingProvenance(layer_index, plan.outer_island_index),
        layer_span=LayerSpan(layer_index, layer_index),
    )


def _sorted_bottom_warnings(warnings: list[FormWarning]) -> tuple[FormWarning, ...]:
    """Bottom warnings in layer then island order, whichever route collected them."""

    return tuple(
        sorted(
            warnings,
            key=lambda item: (
                -1 if item.ring is None else item.ring.layer_index,
                -1 if item.ring is None else item.ring.island_index,
            ),
        )
    )


def _island_ring(layer: SliceLayer, island_index: int) -> Ring:
    """Return the wall ring a fill stroke welds to, for path bookkeeping.

    A stroke's island index comes from the region's outer contour, so the ring
    is normally present; the fallback keeps a path buildable for a layer whose
    ring numbering has moved rather than failing over a label.
    """

    for ring in layer.rings:
        if ring.provenance.island_index == island_index:
            return ring
    return layer.rings[0]


def _validate_inputs(sliced: SlicedForm, pattern: Pattern, profile: Profile) -> None:
    if sliced.profile_name != profile.name:
        raise FormStackError(
            f"slice profile {sliced.profile_name!r} does not match emission profile "
            f"{profile.name!r}; reload the mesh against the requested profile"
        )


def _ring_path(
    ring: Ring,
    modulated: ModulatedRing,
    pattern: Pattern,
    seam_index: int,
    *,
    reverse_open: bool = False,
    z_offset: float = 0.0,
    layer_offset: int = 0,
    profile_z_offsets: np.ndarray | None = None,
    pattern_scale: float = 1.0,
    corners: bool = False,
) -> _RingPath:
    weave_one, extras = printed_weaves(pattern)
    # The modulator owns the fade envelope; emission reuses its exact weight
    # when integrating the established weave tracks over each segment.
    if pattern.settings.wall_rhythm:
        pattern_scale = modulated.pattern_scale
    elif pattern.settings.fade_in_layers or pattern.settings.fade_out_layers:
        pattern_scale *= effect_fade_scale(
            pattern.settings, ring.provenance.layer_index + 0.5, ring.layer_count
        )
    if len(modulated.extra_wave_phases) != len(extras):
        raise FormStackError("a wall ring was modulated without every weave of its pattern")
    if ring.closed:
        unique_count = ring.sample_count
        indices = tuple(range(seam_index, unique_count)) + tuple(range(0, seam_index + 1))
        count = float(modulated.wave_count)
        phases = tuple(
            float(modulated.extrusion_phase[index]) for index in range(seam_index, unique_count)
        )
        phases += tuple(
            float(modulated.extrusion_phase[index]) + count for index in range(0, seam_index + 1)
        )
    else:
        indices = tuple(range(len(modulated.points)))
        if reverse_open:
            indices = tuple(reversed(indices))
        phases = tuple(float(value) for value in modulated.extrusion_phase)
        if reverse_open:
            phases = tuple(reversed(phases))
    flows = [float(modulated.extrusion_multiplier[indices[0]])]
    # Weave 1's Clay along the wall as it prints: silent while it is switched
    # off (clayline.wave.printed_weaves); on, the pattern's own.
    if weave_one.settings.flow_lobes == 1.0 and weave_one.settings.flow_coves == 1.0:
        # Preserve the frozen pre-round-4 arithmetic for every neutral job.
        flows.extend(
            1.0 + pattern_scale * (average_curve(weave_one.extrusion, start, end) - 1.0)
            for start, end in pairwise(phases)
        )
    else:
        curvature = [float(modulated.curvature_flow_scale[index]) for index in indices]
        flows.extend(
            1.0
            + pattern_scale
            * (average_curve(weave_one.extrusion, start, end) * 0.5 * (left + right) - 1.0)
            for start, end, left, right in zip(
                phases[:-1],
                phases[1:],
                curvature[:-1],
                curvature[1:],
                strict=True,
            )
        )

    # On sloping tiles even a single stretch can enter or leave a wall
    # band. Average its two ends as for Images. Keep the endpoint weights
    # too, for a path joined to the preceding ring at its seam.
    def bands_for(settings: WeaveSettings) -> np.ndarray | None:
        bands = wall_band_scale(ring, settings)
        return None if bands is None else bands[list(indices)]

    bands = bands_for(weave_one.settings)
    if bands is not None:
        part = 0.5 * (bands[:-1] + bands[1:])
        flows[1:] = (1.0 + part * (np.asarray(flows[1:]) - 1.0)).tolist()
    extra_bands = tuple(bands_for(view.settings) for view in extras)
    vary_extras = any(mask is not None for mask in extra_bands)
    point_extras: tuple[tuple[float, ...], ...] = ((),) * len(indices)
    weave_one_flows = np.asarray(flows[1:], dtype=np.float64)
    image_extra_flow: float | np.ndarray = 0.0
    if extras:
        # Each extra weave's phase unwrapped across the seam with its own whole
        # count, so its clay track runs on round the seam like Weave 1's.
        # Whole rings at a time for the extra weaves (multi-weave plan §5),
        # the same values element by element as one sample at a time.
        extra_phases: list[np.ndarray] = []
        for extra_phase, extra_count in zip(
            modulated.extra_extrusion_phases, modulated.extra_wave_counts, strict=True
        ):
            if ring.closed:
                unwrapped = np.concatenate(
                    (
                        extra_phase[seam_index : ring.sample_count],
                        extra_phase[: seam_index + 1] + float(extra_count),
                    )
                )
            else:
                unwrapped = extra_phase[list(indices)]
            extra_phases.append(unwrapped)
        point_extras = tuple(zip(*(spans.tolist() for spans in extra_phases), strict=True))
        tracked = tuple(index for index, extra in enumerate(extras) if shapes_clay(extra))
        if tracked:
            # Weave 1's flow above stays as it was; each extra weave's own
            # exact segment average, times the mean of its own Clay along the
            # wall at the segment's two ends as Weave 1's is, is added after
            # it, and only then held.
            extra_flow = np.zeros(len(flows) - 1, dtype=np.float64)
            for index in tracked:
                spans = extra_phases[index]
                clay = average_curve_spans(extras[index].extrusion, spans[:-1], spans[1:])
                if has_wall_clay(extras[index]):
                    lobes = modulated.extra_curvature_flow_scales[index][list(indices)]
                    clay = clay * 0.5 * (lobes[:-1] + lobes[1:])
                term = modulated.extra_pattern_scales[index] * (clay - 1.0)
                mask = extra_bands[index]
                if mask is not None:
                    term *= 0.5 * (mask[:-1] + mask[1:])
                extra_flow += term
            plain_flow = np.asarray(flows[1:], dtype=np.float64)
            if modulated.image_flow_delta is not None:
                image_extra_flow = extra_flow
            else:
                flows[1:] = held_flow(plain_flow, extra_flow).tolist()
    image_flows = (
        np.zeros(len(indices))
        if modulated.image_flow_delta is None
        else modulated.image_flow_delta[list(indices)]
    )
    if modulated.image_flow_delta is not None:
        flows[1:] = held_flow(
            weave_one_flows, image_extra_flow + 0.5 * (image_flows[:-1] + image_flows[1:])
        ).tolist()
    if ring.wall is not None and ring.wall.one_line:
        # A one-line wall tile (requested 2026-12-07) lays its pattern's clay on
        # its face only, as its first point already is: each stretch's swell or
        # thinning, from every weave and Image, is scaled by how much of the
        # face its two ends are on, so a bracket leg prints plain.  A tile with
        # a back is left exactly as it was.
        weights = ring.wall.weight[list(indices)]
        on_face = 0.5 * (weights[:-1] + weights[1:])
        flows[1:] = (1.0 + on_face * (np.asarray(flows[1:], dtype=np.float64) - 1.0)).tolist()
    points = tuple(
        _PathPoint(
            x=float(modulated.points[index, 0]),
            y=float(modulated.points[index, 1]),
            z=(
                ring.z
                + z_offset
                + (0.0 if profile_z_offsets is None else float(profile_z_offsets[index]))
            ),
            layer=ring.provenance.layer_index + layer_offset,
            flow=float(flow),
            extrusion_phase=float(phase),
            comment=("weave profile wall" if pattern.settings.profile_blend else "weave wall"),
            pattern_scale=pattern_scale
            if bands is None
            else pattern_scale * float(bands[position]),
            extra_extrusion_phases=extra_phase_here,
            extra_pattern_scales=(
                tuple(
                    scale if mask is None else scale * float(mask[position])
                    for scale, mask in zip(modulated.extra_pattern_scales, extra_bands, strict=True)
                )
                if vary_extras
                else modulated.extra_pattern_scales
            ),
            image_flow_delta=float(image_flows[position]),
        )
        for position, (index, flow, phase, extra_phase_here) in enumerate(
            zip(indices, flows, phases, point_extras, strict=True)
        )
    )
    if corners and modulated.corner_points:
        points = _with_corners(points, indices, modulated, ring)
    if ring.closed and (points[0].x, points[0].y) != (points[-1].x, points[-1].y):
        raise FormStackError("a modulated closed ring lost exact seam closure")
    return _RingPath(ring=ring, points=points)


def _with_corners(
    points: tuple[_PathPoint, ...],
    indices: tuple[int, ...],
    modulated: ModulatedRing,
    ring: Ring,
) -> tuple[_PathPoint, ...]:
    """A wall ring's path with a sharpened weave's corners laid as points.

    Each corner (:func:`clayline.wave.sharp_corner_points`) goes between the
    two samples of its stretch, in the order the path runs, so a corner is
    printed where the wave turns rather than cut across (Sharpness, requested
    2026-12-10).  Both halves of a stretch lay the stretch's own clay per
    millimetre; a corner's phases, height and Image clay are its stretch's,
    read that far along.
    """

    by_stretch: dict[int, list[tuple[float, float, float]]] = {}
    for stretch, along, x, y in modulated.corner_points:
        by_stretch.setdefault(stretch, []).append((along, x, y))
    unique = ring.sample_count
    laid: list[_PathPoint] = [points[0]]
    for position in range(1, len(points)):
        before, after = indices[position - 1], indices[position]
        following = (before + 1) % unique if ring.closed else before + 1
        if after == following:
            stretch, forward = before, True
        elif not ring.closed and before == after + 1:
            stretch, forward = after, False
        else:
            stretch, forward = -1, True
        start, end = points[position - 1], points[position]
        found = by_stretch.get(stretch, ())
        rows = sorted(((along if forward else 1.0 - along), x, y) for along, x, y in found)
        for along, x, y in rows:
            laid.append(
                replace(
                    end,
                    x=x,
                    y=y,
                    z=start.z + along * (end.z - start.z),
                    extrusion_phase=start.extrusion_phase
                    + along * (end.extrusion_phase - start.extrusion_phase),
                    extra_extrusion_phases=tuple(
                        a + along * (b - a)
                        for a, b in zip(
                            start.extra_extrusion_phases, end.extra_extrusion_phases, strict=True
                        )
                    ),
                    image_flow_delta=start.image_flow_delta
                    + along * (end.image_flow_delta - start.image_flow_delta),
                )
            )
        laid.append(end)
    return tuple(laid)


def _joined_label(chain: Sequence[_RingPath]) -> str:
    return f"layer-{chain[0].points[0].layer:05d}-joined"


def _joined_path(
    line: JoinedLine,
    full: dict[int, _RingPath],
    drawn: dict[int, np.ndarray],
    islands: dict[int, int],
    anchor: int,
    target: tuple[float, float],
    bead_width: float,
    corners: dict[int, tuple[tuple[int, float, float, float], ...]] | None = None,
) -> _RingPath | None:
    """One closed line through meeting walls, as the path the print lays.

    The line was routed on the walls as sliced (``drawn``).  Each of its
    points stands for one sample of one wall: the wall it was cut from, or,
    for a point the line made itself (halfway along a stretch two walls
    share, or where it steps onto a touching wall), the nearest sample of the
    first of the walls within half a coil.  The point is printed moved as
    that sample is moved by the pattern, and carries that sample's clay,
    weave phases and image from the wall's own path (``full``, from its
    first sample round).  A point the line passes twice is printed in the
    same place both times.

    The line starts at a point it passes once, on its once-laid stretches of
    ``anchor`` if it can, nearest ``target``, and ends there.  None when the
    pattern would pull a step of the line more than a coil longer than it
    is drawn: the layer then prints wall by wall.

    ``corners`` holds a sharpened weave's corners on each wall
    (:attr:`clayline.wave.ModulatedRing.corner_points`).  Where the line runs
    from one sample of a wall to the next, each corner between them is laid
    as a point of its own, moved as the two samples are (Sharpness,
    requested 2026-12-10); ``full`` stays one point per sample.
    """

    points = line.points
    count = len(points) - 1
    times = line.times_laid
    keys = [(float(x), float(y)) for x, y in points[:-1]]
    exact: dict[tuple[float, float], tuple[int, int]] = {}
    for wall in sorted(drawn, key=lambda item: (islands[item], item)):
        for index, (x, y) in enumerate(drawn[wall]):
            exact.setdefault((float(x), float(y)), (wall, index))
    by_island = sorted(drawn, key=lambda item: (islands[item], item))

    def sample_of(vertex: tuple[float, float]) -> tuple[int, int]:
        found = exact.get(vertex)
        if found is not None:
            return found
        best: tuple[float, int, int] | None = None
        for wall in by_island:
            cloud = drawn[wall]
            squares = np.square(cloud[:, 0] - vertex[0]) + np.square(cloud[:, 1] - vertex[1])
            index = int(np.argmin(squares))
            distance = float(squares[index])
            if distance <= (0.5 * bead_width) ** 2 + 1e-9:
                return wall, index
            if best is None or distance < best[0]:
                best = (distance, wall, index)
        assert best is not None
        return best[1], best[2]

    samples = [sample_of(vertex) for vertex in keys]
    printed: list[tuple[float, float]] = []
    for (x, y), (wall, index) in zip(keys, samples, strict=True):
        moved = full[wall].points[index]
        printed.append(
            (
                x + moved.x - float(drawn[wall][index, 0]),
                y + moved.y - float(drawn[wall][index, 1]),
            )
        )
    for segment in range(count):
        following = (segment + 1) % count
        step = math.dist(printed[segment], printed[following])
        if step > math.dist(keys[segment], keys[following]) + bead_width:
            return None
    seen: dict[tuple[float, float], int] = {}
    for vertex in keys:
        seen[vertex] = seen.get(vertex, 0) + 1

    def eligible(on_anchor: bool) -> list[int]:
        return [
            vertex
            for vertex in range(count)
            if seen[keys[vertex]] == 1
            and times[vertex] == 1
            and times[vertex - 1] == 1
            and (not on_anchor or samples[vertex][0] == anchor)
        ]

    candidates = eligible(True) or eligible(False) or [0]
    start = min(
        candidates,
        key=lambda vertex: (
            (printed[vertex][0] - target[0]) ** 2 + (printed[vertex][1] - target[1]) ** 2,
            vertex,
        ),
    )

    def arriving_flow(wall: int, index: int) -> float:
        path = full[wall]
        return path.points[index if index else len(path.points) - 1].flow

    def segment_flow(segment: int) -> float:
        first_wall, first = samples[segment]
        second_wall, second = samples[(segment + 1) % count]
        if first_wall == second_wall:
            unique = len(full[first_wall].points) - 1
            if second == (first + 1) % unique:
                return arriving_flow(second_wall, second)
            if first == (second + 1) % unique:
                return arriving_flow(first_wall, first)
        return arriving_flow(second_wall, second)

    order = [*range(start, count), *range(0, start + 1)]
    laid: list[_PathPoint] = []
    for position, vertex in enumerate(order):
        here = vertex % count
        wall, index = samples[here]
        source = full[wall].points[index]
        x, y = printed[here]
        if position == 0:
            laid.append(replace(source, x=x, y=y, times_laid=1))
            continue
        segment = order[position - 1]
        if corners:
            laid.extend(
                _joined_corners(
                    corners,
                    full,
                    samples[segment],
                    (wall, index),
                    printed[segment],
                    (x, y),
                    times[segment],
                    segment_flow(segment),
                )
            )
        laid.append(
            replace(
                source,
                x=x,
                y=y,
                flow=segment_flow(segment),
                times_laid=times[segment],
            )
        )
    return _RingPath(ring=full[anchor].ring, points=tuple(laid))


def _joined_corners(
    corners: dict[int, tuple[tuple[int, float, float, float], ...]],
    full: dict[int, _RingPath],
    first: tuple[int, int],
    second: tuple[int, int],
    first_xy: tuple[float, float],
    second_xy: tuple[float, float],
    times_laid: int,
    flow: float,
) -> list[_PathPoint]:
    """The corners a joined line passes going from one wall sample to the next.

    Only a step between two neighbouring samples of one wall runs along that
    wall, so only it lays the wall's corners, in the order the line goes.
    Each corner is moved by what the line's two points are moved off their
    samples, read that far along, and carries the step's own clay and its
    count of passes.
    """

    (first_wall, first_index), (second_wall, second_index) = first, second
    if first_wall != second_wall or first_wall not in corners:
        return []
    path = full[first_wall]
    unique = len(path.points) - 1
    if second_index == (first_index + 1) % unique:
        stretch, forward = first_index, True
    elif first_index == (second_index + 1) % unique:
        stretch, forward = second_index, False
    else:
        return []
    found = sorted(
        ((along if forward else 1.0 - along), x, y)
        for at, along, x, y in corners[first_wall]
        if at == stretch
    )
    if not found:
        return []
    start, end = path.points[first_index], path.points[second_index]
    start_shift = (first_xy[0] - start.x, first_xy[1] - start.y)
    end_shift = (second_xy[0] - end.x, second_xy[1] - end.y)
    return [
        replace(
            end,
            x=x + start_shift[0] + along * (end_shift[0] - start_shift[0]),
            y=y + start_shift[1] + along * (end_shift[1] - start_shift[1]),
            extrusion_phase=start.extrusion_phase
            + along * (end.extrusion_phase - start.extrusion_phase),
            flow=flow,
            times_laid=times_laid,
        )
        for along, x, y in found
    ]


def _seam_index(
    ring: Ring,
    modulated: ModulatedRing,
    pattern: Pattern,
    previous_seam: tuple[float, float] | None,
    *,
    source_layer_index: int | None = None,
) -> int:
    return ring_seam_index(
        ring,
        modulated.points,
        pattern,
        previous_seam,
        source_layer_index=source_layer_index,
    )


def ring_seam_index(
    ring: Ring,
    points: np.ndarray,
    pattern: Pattern,
    previous_seam: tuple[float, float] | None,
    *,
    source_layer_index: int | None = None,
) -> int:
    """Where a wall ring starts as the print lays it, as an index into ``points``.

    ``points`` is the ring as modulated, its first point repeated at its end
    when it is closed.  The drag preview asks this too, so a floor it measures
    against a wall starts that wall where the print does.
    """

    if not ring.closed:
        return 0
    unique = points[:-1]
    policy = pattern.settings.seam
    if policy is SeamPolicy.SCATTER:
        layer = ring.provenance.layer_index if source_layer_index is None else source_layer_index
        fraction = (layer * _GOLDEN_ANGLE_FRACTION) % 1.0
        return math.floor(fraction * ring.sample_count + 0.5) % ring.sample_count
    if policy is SeamPolicy.PINNED:
        target = math.radians(pattern.settings.pinned_seam_angle)
        angles = np.arctan2(
            ring.points[:-1, 1] - ring.centroid.y,
            ring.points[:-1, 0] - ring.centroid.x,
        )
        delta = np.abs(np.angle(np.exp(1j * (angles - target))))
        return int(np.argmin(delta))
    if previous_seam is None:
        return 0
    distances = np.square(unique[:, 0] - previous_seam[0]) + np.square(
        unique[:, 1] - previous_seam[1]
    )
    return int(np.argmin(distances))


def _nearest_modulated_ring(
    pending: list[tuple[Ring, ModulatedRing]],
    endpoint: tuple[float, float] | None,
) -> tuple[Ring, ModulatedRing]:
    if endpoint is None:
        return min(pending, key=lambda item: item[0].provenance.island_index)
    return min(
        pending,
        key=lambda item: (
            min(
                _distance_sq(item[1].points[0], endpoint),
                _distance_sq(item[1].points[-1], endpoint),
            ),
            item[0].provenance.island_index,
        ),
    )


def _distance_sq(point: np.ndarray, target: tuple[float, float]) -> float:
    return (float(point[0]) - target[0]) ** 2 + (float(point[1]) - target[1]) ** 2


def _paste_safe_travel(
    current: _PathPoint,
    target: _PathPoint,
    profile: Profile,
    target_run_id: str,
    *,
    clay_top: float | None = None,
) -> tuple[Move, ...]:
    # ``clay_top`` is the highest clay laid so far, given only with Stack pieces
    # on: the crossing then clears every piece, however much taller than its
    # two ends, the way slicers clear finished objects.  None keeps the lift
    # every job has always had.
    lift_z = (
        max(current.z, target.z) if clay_top is None else max(current.z, target.z, clay_top)
    ) + profile.travel_policy.lift
    if lift_z > profile.work_bounds.max_z:
        raise FormStackError(
            f"paste-safe lift Z {lift_z:g} exceeds profile work maximum "
            f"{profile.work_bounds.max_z:g}"
        )
    common = {
        "page_index": 0,
        "layer_index": target.layer,
        "stroke_id": target_run_id,
        "metadata": _metadata(target_run_id, "form"),
    }
    return (
        Move(
            MoveKind.TRAVEL_LIFT,
            x=current.x,
            y=current.y,
            z=lift_z,
            comment="weave paste-safe lift",
            **common,
        ),
        Move(
            MoveKind.TRAVEL_XY,
            x=target.x,
            y=target.y,
            z=lift_z,
            comment="weave paste-safe traverse",
            **common,
        ),
        Move(
            MoveKind.TRAVEL_APPROACH,
            x=target.x,
            y=target.y,
            z=target.z,
            comment="weave paste-safe approach",
            **common,
        ),
    )


def _metadata(run_id: str, page_name: str) -> tuple[tuple[str, object], ...]:
    return (
        ("deposition_run_id", run_id),
        ("page_id", "form"),
        ("page_name", page_name),
    )


def _adapt_warning(
    item: FormWarning,
    sliced: SlicedForm,
    *,
    layer_offset: int = 0,
    z_offset: float = 0.0,
) -> Warning:
    source_layer = None
    island = None
    if item.ring is not None:
        source_layer = item.ring.layer_index
        island = item.ring.island_index
    elif item.layer_span is not None:
        source_layer = item.layer_span.first_layer
    print_layer = None if source_layer is None else source_layer + layer_offset
    layer_text = "none" if print_layer is None else str(print_layer)
    island_text = "none" if island is None else str(island)
    span_text = (
        "none"
        if item.layer_span is None
        else (
            f"{item.layer_span.first_layer + layer_offset}-"
            f"{item.layer_span.last_layer + layer_offset}"
        )
    )
    z_text = "none" if source_layer is None else f"{sliced.layers[source_layer].z + z_offset:g}"
    original_source_layer = (
        None if source_layer is None else source_layer + sliced.source_layer_start
    )
    source_layer_text = "none" if original_source_layer is None else str(original_source_layer)
    provenance = Provenance(
        source_path=str(sliced.source_path),
        element_id=(
            f"layer={layer_text};island={island_text};span={span_text};z={z_text};"
            f"source_layer={source_layer_text}"
        ),
        element_index=0 if print_layer is None else print_layer,
        subpath_index=0 if island is None else island,
    )
    public_print_layer = "none" if print_layer is None else str(print_layer + 1)
    public_source_layer = (
        "none" if original_source_layer is None else str(original_source_layer + 1)
    )
    public_span = (
        "none"
        if item.layer_span is None
        else (
            f"{item.layer_span.first_layer + layer_offset + 1}-"
            f"{item.layer_span.last_layer + layer_offset + 1}"
        )
    )
    fields = (public_print_layer, island_text, public_span, z_text, public_source_layer)
    if all(field == "none" for field in fields):
        # A warning about the whole form carries no ring and no layer span, so
        # every field here would read "none". An artist cannot act on
        # "[print layer=none island=none ...]", so the sentence stands alone.
        # The provenance above still records the same fields for tooling.
        message = item.message
    else:
        location = (
            f"print layer={public_print_layer} island={island_text} "
            f"span={public_span} z={z_text}; source layer={public_source_layer}"
        )
        message = f"{item.message} [{location}]"
    return Warning(
        code=item.code,  # type: ignore[arg-type] -- boundary adapter keeps Weave taxonomy
        severity=item.severity,
        message=message,
        point=item.point,
        provenance=provenance,
        page_id="form",
    )


__all__ = ["FormStackError", "build_form_move_stream"]
