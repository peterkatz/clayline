"""Pure continuous-Z geometry for Weave-mode single-track walls.

This module deliberately stops at immutable geometry and phase facts.  It does
not know about printer profiles, travel moves, or G-code, which lets the shared
MoveStream adapter consume exactly the same path used by previews and tests.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from itertools import pairwise

import numpy as np

from clayline import emit_core
from clayline.emit_core import coordinate_rounding_allowance
from clayline.wave import (
    design_phase,
    design_swell,
    effect_fade_scale,
    evaluate_curve,
    evaluate_wave,
    has_wall_clay,
    held_flow,
    held_phase_shift,
    image_ring_fields,
    lap_phases,
    lap_twirl,
    layer_twist,
    lean_phase,
    modulate_ring,
    pattern_layer_is_active,
    phase_offset,
    printed_weaves,
    profile_amplitude_scale,
    profile_blend_progress,
    ring_curvature_scales,
    settings_wave_count,
    shaped_phase_between,
    shapes_clay,
    shapes_phase,
    sharp_corner_points,
    swell_layer_scale,
    turned_phase,
)
from clayline.weave_bottom import takes_turns
from clayline.weave_models import Pattern, Ring, SeamPolicy, SlicedForm, WeaveSettings
from clayline.work_cancel import check_cancelled


def _whole_count(count: object) -> bool:
    """A lap's wave count: a whole number, below 1 only for a turned weave."""

    return isinstance(count, (int, np.integer)) and not isinstance(count, bool)


# This dimensionless ratio becomes ``layer_height / bead_width`` for each
# slice.  It is a physical clay-overhang limit, deliberately named because it
# must be tuned against real prints rather than hidden as a geometry epsilon.
SLOPE_MAX_RATIO = 1.0
# How far a level base turn's points may stray from its one height, in
# millimetres: the arithmetic that takes the climb out, and nothing a printer
# could lay.
_LEVEL_BASE_HEIGHT_SLACK = 1e-9


class ZBlendGeometryError(ValueError):
    """Raised when a sliced form cannot produce an honest continuous-Z path."""


@dataclass(frozen=True, slots=True)
class ZBlendExtraWeave:
    """Weave 2's or 3's own phase facts at one path sample.

    Each printed extra weave climbs the spiral on a running position of its
    own, seeded and carried as Weave 1's is on the point itself
    (2026-10-18, multi-weave plan §2).  ``amplitude_scale`` holds the height
    fade and Skip-layers scale, as Weave 1's does.  ``curvature_flow_scale``
    is this weave's own Clay along the wall here (2026-10-18, after Pete's
    question in the plan), blended from one ring to the next as Weave 1's is;
    one when it is neutral.
    """

    wave_phase: float
    extrusion_phase: float
    wave_value: float
    amplitude_scale: float
    pattern_scale: float
    curvature_flow_scale: float = 1.0

    def __post_init__(self) -> None:
        numeric = (
            self.wave_phase,
            self.extrusion_phase,
            self.wave_value,
            self.amplitude_scale,
            self.pattern_scale,
            self.curvature_flow_scale,
        )
        if not all(map(math.isfinite, numeric)):
            raise ValueError("z-blend point values must be finite")
        if (
            self.amplitude_scale < 0.0
            or not 0.0 <= self.pattern_scale <= 1.0
            or self.curvature_flow_scale < 0.0
        ):
            raise ValueError("z-blend curvature scales cannot be negative")


@dataclass(frozen=True, slots=True)
class ZBlendPoint:
    """One immutable path sample with emission-ready unwrapped phase facts.

    ``extra_weaves`` holds each printed extra weave's own facts in
    :func:`clayline.wave.printed_weaves` order, and is empty with one weave.
    ``x``, ``y`` and ``extrusion_multiplier`` are always the whole wall's.
    """

    x: float
    y: float
    z: float
    source_layer_index: int
    target_layer_index: int
    layer_coordinate: float
    revolution_u: float
    wave_count: int
    wave_phase: float
    extrusion_phase: float
    wave_value: float
    extrusion_multiplier: float
    amplitude_scale: float
    is_level_rim: bool
    curvature_flow_scale: float = 1.0
    thickness_flow_scale: float = 1.0
    is_crown: bool = False
    profile_z_offset: float = 0.0
    pattern_scale: float = 1.0
    extra_weaves: tuple[ZBlendExtraWeave, ...] = ()
    image_displacement: float = 0.0
    image_flow_delta: float = 0.0
    unheld_extrusion_multiplier: float | None = None
    weave_one_extrusion_multiplier: float | None = None
    extra_flow_delta: float = 0.0
    # The way every weave pushes the wall here, kept only on a lap where a
    # weave is sharpened, so its corners can be laid (:func:`_with_sharp_corners`).
    push: tuple[float, float] | None = None

    def __post_init__(self) -> None:
        numeric = (
            self.x,
            self.y,
            self.z,
            self.layer_coordinate,
            self.revolution_u,
            self.wave_phase,
            self.extrusion_phase,
            self.wave_value,
            self.extrusion_multiplier,
            self.amplitude_scale,
            self.curvature_flow_scale,
            self.thickness_flow_scale,
            self.profile_z_offset,
            self.pattern_scale,
        )
        if not all(map(math.isfinite, numeric)):
            raise ValueError("z-blend point values must be finite")
        if self.source_layer_index < 0 or self.target_layer_index < 0:
            raise ValueError("z-blend layer provenance cannot be negative")
        # A weave turned by Rotate can fit no whole wave round a lap, or run
        # its waves the other way round (clayline.wave.turned_wave_count):
        # every count is still whole, and an unturned one at least 1.
        if not _whole_count(self.wave_count):
            raise ValueError("z-blend wave count must be a whole number")
        if not 0.0 <= self.revolution_u <= 1.0:
            raise ValueError("z-blend revolution u must be in [0, 1]")
        if (
            self.amplitude_scale < 0.0
            or not 0.0 <= self.pattern_scale <= 1.0
            or self.curvature_flow_scale < 0.0
            or self.thickness_flow_scale <= 0.0
        ):
            raise ValueError("z-blend curvature scales cannot be negative")


@dataclass(frozen=True, slots=True)
class ZBlendRevolution:
    """One inclusive revolution, either a layer ramp or the final level rim.

    ``extra_wave_counts`` is each printed extra weave's own whole count on
    this lap, matching every point's ``extra_weaves``; empty with one weave.

    ``is_level_base`` is a turn under a base laid taking turns (rim to centre,
    then centre to rim): the same lap, point for point round, laid level at
    its own layer's height instead of climbing to the next.  It keeps the lap's
    lean out toward the next layer's ring, as every turn above leans, so it
    ends straight under where the next turn starts, one layer up.  Only the
    turns under the base are ever level, so a floor laid after its wall turn
    never runs beside a wall taller than itself.
    """

    index: int
    source_layer_index: int
    target_layer_index: int
    wave_count: int
    is_level_rim: bool
    points: tuple[ZBlendPoint, ...]
    is_crown: bool = False
    extra_wave_counts: tuple[int, ...] = ()
    is_level_base: bool = False
    holds_source_outline: bool = False

    def __post_init__(self) -> None:
        if self.index < 0 or self.source_layer_index < 0 or self.target_layer_index < 0:
            raise ValueError("z-blend revolution indices cannot be negative")
        if not _whole_count(self.wave_count) or len(self.points) < 2:
            raise ValueError("a z-blend revolution needs a wave count and at least two points")
        if not all(_whole_count(count) for count in self.extra_wave_counts):
            raise ValueError("every extra weave needs a whole wave count")
        if any(len(point.extra_weaves) != len(self.extra_wave_counts) for point in self.points):
            raise ValueError("every revolution point must carry each extra weave")
        if self.points[0].revolution_u != 0.0 or self.points[-1].revolution_u != 1.0:
            raise ValueError("a z-blend revolution must span u=0 through u=1")
        if any(point.wave_count != self.wave_count for point in self.points):
            raise ValueError("every revolution point must retain its revolution wave count")
        if any(point.is_level_rim != self.is_level_rim for point in self.points):
            raise ValueError("every revolution point must retain its level-rim provenance")
        if any(point.is_crown != self.is_crown for point in self.points):
            raise ValueError("every revolution point must retain its crown provenance")
        if self.is_level_rim and self.is_crown:
            raise ValueError("a revolution cannot be both a level rim and a crown")
        if any(
            point.source_layer_index != self.source_layer_index
            or point.target_layer_index != self.target_layer_index
            for point in self.points
        ):
            raise ValueError("every revolution point must retain its layer provenance")
        if self.is_level_base:
            if self.is_level_rim or self.is_crown:
                raise ValueError("a level base turn is neither a level rim nor a crown")
            if self.target_layer_index != self.source_layer_index + 1:
                raise ValueError("a level base turn stands under the next layer's turn")
            height = self.points[0].z - self.points[0].profile_z_offset
            if any(
                abs((point.z - point.profile_z_offset) - height) > _LEVEL_BASE_HEIGHT_SLACK
                for point in self.points[1:]
            ):
                raise ValueError("a level base turn must stay at its own layer's height")
        elif self.is_level_rim:
            if self.source_layer_index != self.target_layer_index:
                raise ValueError("a level rim stays on the top layer")
            if not any(abs(point.profile_z_offset) > 1e-12 for point in self.points) and any(
                point.z != self.points[0].z for point in self.points[1:]
            ):
                raise ValueError("a level-rim revolution must remain at one exact Z")
            if abs(self.points[-1].profile_z_offset) > 1e-12:
                raise ValueError("a shaped level rim must finish flat")
        elif self.is_crown:
            if self.target_layer_index != self.source_layer_index + 1:
                raise ValueError("a crown revolution must advance one nominal layer")
        else:
            if self.target_layer_index != self.source_layer_index + 1:
                raise ValueError("a z-blend ramp must connect consecutive layers")
            if not any(abs(point.profile_z_offset) > 1e-12 for point in self.points) and any(
                following.z <= previous.z
                for previous, following in zip(self.points, self.points[1:], strict=False)
            ):
                raise ValueError("Z must increase strictly through every blend revolution")


@dataclass(frozen=True, slots=True)
class TopFollowPlan:
    """Requested source edge and the actual terminal path carried together."""

    requested: tuple[tuple[float, float, float], ...]
    supported: tuple[tuple[float, float, float], ...]
    supported_z_offsets: tuple[float, ...]
    ghost_segments: tuple[tuple[tuple[float, float, float], tuple[float, float, float]], ...]
    support_scale: float
    slope_clamped: bool
    # Climb given back beyond the geometric limit, so the written file lands
    # under it. Zero on every path solved the ordinary way; positive only when
    # the final check rejected an earlier build of this same form and the
    # relief was re-solved with room to spare.
    slope_headroom: float = 0.0

    def __post_init__(self) -> None:
        if (
            len(self.requested) != len(self.supported)
            or len(self.supported) != len(self.supported_z_offsets)
            or len(self.requested) < 2
        ):
            raise ValueError("top-follow fields need matching terminal path samples")
        if not all(math.isfinite(value) for value in self.supported_z_offsets):
            raise ValueError("top-follow supported Z offsets must be finite")
        if not 0.0 <= self.support_scale <= 1.0:
            raise ValueError("top-follow support scale must be in [0, 1]")
        if not math.isfinite(self.slope_headroom) or self.slope_headroom < 0.0:
            raise ValueError("top-follow slope headroom must be finite and nonnegative")

    @property
    def omitted(self) -> bool:
        return bool(self.ghost_segments)


@dataclass(frozen=True, slots=True)
class ZBlendPath:
    """The continuous single-run wall path grouped into inclusive revolutions."""

    form_id: str
    revolutions: tuple[ZBlendRevolution, ...]
    top_follow: TopFollowPlan | None = None
    eased_turns: bool = False

    def __post_init__(self) -> None:
        if not self.form_id.strip():
            raise ValueError("a z-blend path needs its sliced-form id")
        if not self.revolutions:
            raise ValueError("a z-blend path needs at least one revolution")
        if tuple(item.index for item in self.revolutions) != tuple(range(len(self.revolutions))):
            raise ValueError("z-blend revolution indices must be contiguous and zero-based")
        for previous, following in zip(self.revolutions, self.revolutions[1:], strict=False):
            # A level base turn ends a layer below where the next turn starts:
            # the step up between them is the one place the path is not
            # continuous in space.  Its weave still is.
            _assert_continuous_boundary(
                previous.points[-1], following.points[0], in_space=not previous.is_level_base
            )
        if any(item.is_level_rim for item in self.revolutions[:-1]):
            raise ValueError("only the final z-blend revolution may be a level rim")
        if self.revolutions[-1].is_level_base or any(
            following.is_level_base and not previous.is_level_base
            for previous, following in zip(self.revolutions, self.revolutions[1:], strict=False)
        ):
            raise ValueError("only the turns under a base may be level, and never the last")

    @property
    def points(self) -> tuple[ZBlendPoint, ...]:
        """Return one emission sequence with shared revolution boundaries de-duplicated.

        A turn after a level base turn shares no point with it, so its first
        point is kept: the step up between them is part of the sequence.
        """

        if not self.revolutions[0].is_level_base:
            return self.revolutions[0].points + tuple(
                point for revolution in self.revolutions[1:] for point in revolution.points[1:]
            )
        sequence = list(self.revolutions[0].points)
        for previous, revolution in zip(self.revolutions, self.revolutions[1:], strict=False):
            sequence.extend(revolution.points if previous.is_level_base else revolution.points[1:])
        return tuple(sequence)

    @property
    def level_base_count(self) -> int:
        """How many turns under the base are laid level (a base taking turns)."""

        return sum(1 for revolution in self.revolutions if revolution.is_level_base)

    @property
    def has_level_rim(self) -> bool:
        return self.revolutions[-1].is_level_rim

    @property
    def has_crown(self) -> bool:
        return any(revolution.is_crown for revolution in self.revolutions)

    @property
    def has_top_follow(self) -> bool:
        return self.top_follow is not None


def zblend_pattern_scales_by_source_layer(path: ZBlendPath, weave: int = 0) -> dict[int, float]:
    """Return the actual printed rhythm envelope keyed by source layer.

    A Z-blend prints revolutions, not every sliced source layer. Split-top
    target layers can therefore outnumber the wall lines substantially, and a
    level-rim finish adds one printable line without adding a source layer.
    Diagnostics must derive their rhythm domain from this path rather than
    re-counting ``SlicedForm.layers``.

    ``weave`` 0 is Weave 1; 1 and 2 are the printed extra weaves, in
    :func:`clayline.wave.printed_weaves` order, each with its own rhythm.
    """

    scales: dict[int, float] = {}
    for revolution in path.revolutions:
        if weave == 0:
            scale = max(point.pattern_scale for point in revolution.points)
        else:
            scale = max(point.extra_weaves[weave - 1].pattern_scale for point in revolution.points)
        scales[revolution.source_layer_index] = max(
            scales.get(revolution.source_layer_index, 0.0),
            scale,
        )
    return scales


def _crown_split_layer_index(sliced: SlicedForm) -> int | None:
    """Return the first layer whose outer-ring count exceeds the base layer's.

    Crown and default-range decisions deliberately share
    ``weave_emergence.outer_ring_count`` so open organic tips count as outer
    material while nested hole walls never masquerade as islands.
    """

    from clayline.weave_emergence import outer_ring_count

    base_count: int | None = None
    for index, layer in enumerate(sliced.layers):
        count = outer_ring_count(sliced, index)
        if base_count is None:
            if count:
                base_count = count
            continue
        if count > base_count:
            return layer.index
    return None


def vase_lapped_layer_end(sliced: SlicedForm, pattern: Pattern) -> int | None:
    """The first layer vase mode never laps, or None when it laps them all.

    Vase mode laps the one continuous wall below a top that splits
    (:func:`build_zblend_path`); the layers from the split up never print as
    laps, and Follow the top edge only shapes the last lap's rise over them.
    None when vase mode is off, or the top never splits.
    """

    if not pattern.settings.z_blend:
        return None
    return _crown_split_layer_index(sliced)


def _crown_prefix_hint(sliced: SlicedForm, crown_layer_index: int) -> str | None:
    """Name the first reason the wall below a candidate crown is not continuous.

    ``_crown_split_layer_index`` only guarantees the ring count is constant
    below the split, not that every one of those rings is the single closed
    outer wall Vase mode actually needs -- a non-1 base count (never truly
    continuous to begin with) or a stray open/hole ring in the prefix must
    still refuse here rather than reach ``build_zblend_path`` and crash.
    """

    for layer in sliced.layers[:crown_layer_index]:
        ring = layer.rings[0] if len(layer.rings) == 1 else None
        if ring is None or not ring.closed or ring.is_hole:
            public = sliced.source_layer_start + layer.index + 1
            return (
                f"Layer {public} is not one closed outer ring \N{EM DASH} Vase mode needs "
                "one continuous closed-ring wall below the crown."
            )
    return None


def zblend_disabled_hint(sliced: SlicedForm, seam: SeamPolicy) -> str | None:
    """Return the first exact reason continuous Z cannot be enabled.

    Geometry is reported before the seam policy so a complex form always gets
    the more useful layer/ring diagnosis first.
    """

    crown_layer_index = _crown_split_layer_index(sliced)
    if crown_layer_index is not None:
        if crown_layer_index < 2:
            return (
                f"Layer {sliced.source_layer_start + crown_layer_index + 1} starts islands "
                "before Vase mode has two continuous closed-ring layers below the crown."
            )
        prefix_hint = _crown_prefix_hint(sliced, crown_layer_index)
        if prefix_hint is not None:
            return prefix_hint
        if seam is not SeamPolicy.CHAINED:
            return (
                f"Z-blend requires seam=chained; current seam is {seam.value} \N{EM DASH} "
                "choose Chained to enable continuous Z."
            )
        return None

    for band in sliced.wall_bands:
        if band.ring_count == 1:
            continue
        layers = _layer_span_text(sliced, band.span.first_layer, band.span.last_layer)
        if band.ring_count == 0:
            return (
                f"{layers} contain 0 rings \N{EM DASH} "
                "Vase mode needs one continuous ring per layer."
            )
        return (
            f"{layers} split into {band.ring_count} islands \N{EM DASH} "
            "Vase mode needs one continuous ring per layer."
        )

    if len(sliced.wall_bands) != 1:
        offending = sliced.wall_bands[1]
        layers = _layer_span_text(sliced, offending.span.first_layer, offending.span.last_layer)
        return (
            f"{layers} start a separate {offending.ring_count}-ring wall band \N{EM DASH} "
            "Vase mode needs one continuous ring per layer."
        )

    band = sliced.wall_bands[0]
    for address in band.tracks[0].rings:
        ring = sliced.layers[address.layer_index].rings[address.island_index]
        if not ring.closed:
            return (
                f"Layer {sliced.source_layer_start + address.layer_index + 1} "
                f"ring {address.island_index} is open \N{EM DASH} "
                "Vase mode needs one closed ring per layer."
            )

    if seam is not SeamPolicy.CHAINED:
        return (
            f"Z-blend requires seam=chained; current seam is {seam.value} \N{EM DASH} "
            "choose Chained to enable continuous Z."
        )
    return None


def top_follow_rounding_slope(
    path: ZBlendPath,
    *,
    layer_height: float,
    bead_width: float,
    slope_multiplier: float,
) -> float:
    """Return this path's rounding allowance measured as a climb.

    :func:`coordinate_rounding_allowance` is a rise in millimetres. Divided by
    the shortest step this path actually takes, it becomes the steepest climb
    that writing the coordinates down can add anywhere on it — the number a
    repair has to give back for the written file to read under the limit.

    Deliberately reached through the module rather than through this module's
    own imported name: a test that switches the solver's allowance off to
    reproduce the old refusal must still leave the repair able to measure what
    the rounding really costs.
    """

    slope_limit = SLOPE_MAX_RATIO * slope_multiplier * layer_height / bead_width
    shortest = min(
        math.hypot(right.x - left.x, right.y - left.y)
        for revolution in path.revolutions
        for left, right in pairwise(revolution.points)
    )
    if shortest <= 0.0:
        return 0.0
    return emit_core.coordinate_rounding_allowance(slope_limit) / shortest


def _top_follow_support_scale(
    revolutions: tuple[ZBlendRevolution, ...],
    *,
    layer_height: float,
    bead_width: float,
    slope_multiplier: float,
    slope_headroom: float = 0.0,
) -> float:
    """Scale relief until inter-layer support and final-path slope are printable.

    The flow contract permits local deposited thickness from 0.25x through
    3.0x nominal. The along-path slope contract applies to the actual helix,
    including its nominal vase rise and patterned XY displacement. Because the
    unscaled vase path satisfies both bounds, each constraint gives one upper
    bound for a shared relief scale that preserves the contour shape.
    """

    scale = 1.0
    minimum = 0.25 * layer_height
    maximum = 3.0 * layer_height
    for lower, upper in pairwise(revolutions):
        if len(lower.points) != len(upper.points):
            raise ZBlendGeometryError(
                "Top-follow needs matching wall samples to solve local thickness."
            )
        for support, point in zip(lower.points, upper.points, strict=True):
            base_gap = (point.z - point.profile_z_offset) - (support.z - support.profile_z_offset)
            offset_change = point.profile_z_offset - support.profile_z_offset
            scale = _bounded_relief_scale(
                scale,
                base=base_gap,
                change=offset_change,
                minimum=minimum,
                maximum=maximum,
                description="same-column thickness",
            )

    slope_limit = SLOPE_MAX_RATIO * slope_multiplier * layer_height / bead_width
    # The solved path is written to the file with rounded coordinates, and the
    # rounded step is what anyone measures afterwards. Spend the rounding here,
    # so the tightest step lands under the limit once written instead of
    # exactly on it beforehand. The same tightened bound guards the nominal
    # path inside _bounded_relief_scale, because at scale zero it is the
    # written path.
    rounding_allowance = coordinate_rounding_allowance(slope_limit)
    # ``slope_headroom`` is climb handed back after a final check rejected an
    # earlier build of this form. It is zero for every ordinary solve, so the
    # bound below is bit-for-bit what it was.
    slope_max = max(0.0, slope_limit - slope_headroom)
    for revolution in revolutions:
        for left, right in pairwise(revolution.points):
            distance_xy = math.hypot(right.x - left.x, right.y - left.y)
            if distance_xy <= 1e-12:
                raise ZBlendGeometryError(
                    "The continuous top-follow path contains a zero-length XY segment."
                )
            nominal_change = (right.z - right.profile_z_offset) - (left.z - left.profile_z_offset)
            offset_change = right.profile_z_offset - left.profile_z_offset
            rise_limit = max(0.0, slope_max * distance_xy - rounding_allowance)
            scale = _bounded_relief_scale(
                scale,
                base=nominal_change,
                change=offset_change,
                minimum=-rise_limit,
                maximum=rise_limit,
                description="along-path slope",
            )
    return min(1.0, max(0.0, scale))


def _bounded_relief_scale(
    scale: float,
    *,
    base: float,
    change: float,
    minimum: float,
    maximum: float,
    description: str,
) -> float:
    """Intersect ``base + alpha * change`` with a printable interval."""

    tolerance = 1e-9
    if base < minimum - tolerance or base > maximum + tolerance:
        raise ZBlendGeometryError(
            f"The nominal vase path violates the top-follow {description} limit."
        )
    if abs(change) <= 1e-12:
        return scale
    first = (minimum - base) / change
    second = (maximum - base) / change
    upper = max(first, second)
    if upper < -tolerance:
        raise ZBlendGeometryError(
            f"The requested relief has no feasible top-follow {description} scale."
        )
    return min(scale, max(0.0, upper))


def _with_thickness_compensation(
    points: tuple[ZBlendPoint, ...],
    below: tuple[ZBlendPoint, ...] | None,
    *,
    layer_height: float,
) -> tuple[ZBlendPoint, ...]:
    """Multiply flow by the exact same-column deposited thickness ratio."""

    if below is None:
        return points
    if len(points) != len(below):
        raise ZBlendGeometryError(
            "Top-follow needs matching wall samples to compensate local thickness."
        )
    resolved: list[ZBlendPoint] = []
    for point, support in zip(points, below, strict=True):
        scale = (point.z - support.z) / layer_height
        if scale < 0.25 - 1e-9 or scale > 3.0 + 1e-9:
            raise ZBlendGeometryError(
                "Top-follow relief exceeds the printable 0.25x-3.0x local thickness band."
            )
        scale = min(3.0, max(0.25, scale))
        resolved.append(
            replace(
                point,
                extrusion_multiplier=point.extrusion_multiplier * scale,
                thickness_flow_scale=scale,
            )
        )
    return tuple(resolved)


def _wall_revolutions(
    rings: tuple[Ring, ...],
    pattern: Pattern,
    *,
    source_layer_offset: int,
    bottom_z: float,
    top_z: float,
    profile_top_z: float,
    profile_shapes: dict[object, np.ndarray],
    top_follow: bool,
    top_follow_scale: float,
    layer_height: float,
    compensate_thickness: bool,
    pattern_line_count: int,
    hold_outline_layers: frozenset[int],
) -> tuple[list[ZBlendRevolution], float, tuple[float, ...]]:
    """Build ordinary vase revolutions at one resolved top-follow scale.

    Returns the revolutions, Weave 1's phase where they end, and each printed
    extra weave's.
    """

    revolutions: list[ZBlendRevolution] = []
    weave_one, extras = printed_weaves(pattern)
    phase_cursor = _seeded_cursor(rings[0], pattern.settings, source_layer_offset)
    # Each extra weave climbs on a cursor of its own, seeded as Weave 1's is,
    # so a count change in one never jolts another.
    extra_cursors = tuple(
        _seeded_cursor(rings[0], extra.settings, source_layer_offset) for extra in extras
    )
    for revolution_index, (source, target) in enumerate(pairwise(rings)):
        check_cancelled()
        if pattern.settings.layer_skip_enabled:
            pattern_active = pattern_layer_is_active(
                pattern.settings,
                revolution_index,
                pattern_line_count,
            )
            previous_pattern_active = (
                pattern_active
                if revolution_index == 0
                else pattern_layer_is_active(
                    pattern.settings,
                    revolution_index - 1,
                    pattern_line_count,
                )
            )
        else:
            pattern_active = previous_pattern_active = True
        wave_count = _closed_wave_count(source, pattern.settings)
        laps = tuple(
            _extra_lap(extra, source, cursor, revolution_index, pattern_line_count, target=target)
            for extra, cursor in zip(extras, extra_cursors, strict=True)
        )
        hold_outline = source.provenance.layer_index in hold_outline_layers
        points = _blend_revolution(
            source,
            target,
            weave_one,
            wave_count=wave_count,
            phase_start=phase_cursor,
            source_layer_offset=source_layer_offset,
            is_level_rim=False,
            bottom_z=bottom_z,
            top_z=top_z,
            profile_top_z=profile_top_z,
            profile_shape=profile_shapes.get(source.provenance),
            top_follow=top_follow,
            top_follow_scale=top_follow_scale,
            pattern_active=pattern_active,
            previous_pattern_active=previous_pattern_active,
            extra_laps=laps,
            fade_layer_count=pattern_line_count,
            hold_source_outline=hold_outline,
        )
        if top_follow and compensate_thickness:
            points = _with_thickness_compensation(
                points,
                None if not revolutions else revolutions[-1].points,
                layer_height=layer_height,
            )
        if revolutions:
            _assert_continuous_boundary(revolutions[-1].points[-1], points[0])
        revolutions.append(
            ZBlendRevolution(
                index=len(revolutions),
                source_layer_index=source.provenance.layer_index,
                target_layer_index=target.provenance.layer_index,
                wave_count=wave_count,
                is_level_rim=False,
                points=points,
                is_crown=False,
                extra_wave_counts=tuple(lap.wave_count for lap in laps),
                holds_source_outline=hold_outline,
            )
        )
        if shapes_phase(weave_one.settings):
            # A leaned weave's points hold the leaned phase; the next lap
            # starts from the phase before Lean (requested 2026-12-10).
            phase_cursor = _lap_end(
                weave_one.settings,
                phase_cursor,
                wave_count,
                _lap_climb(source, target, weave_one.settings, source.provenance.layer_index),
            )
        else:
            phase_cursor = points[-1].wave_phase
        if any(shapes_phase(lap.weave.settings) for lap in laps):
            extra_cursors = tuple(
                _lap_end(lap.weave.settings, lap.phase_start, lap.wave_count, lap.climb)
                if shapes_phase(lap.weave.settings)
                else extra.wave_phase
                for lap, extra in zip(laps, points[-1].extra_weaves, strict=True)
            )
        else:
            extra_cursors = tuple(extra.wave_phase for extra in points[-1].extra_weaves)
    return revolutions, phase_cursor, extra_cursors


def _seeded_cursor(first: Ring, settings: WeaveSettings, source_layer_offset: int) -> float:
    """Where one weave's phase starts the first lap: its layer's twist.

    A weave that keeps the same number of waves starts its count where its
    part's seam was below a band break (:func:`clayline.wave.held_phase_shift`).
    Vase mode laps only one band, every ring of it on one track, so that
    shift is the same on every lap and riding the cursor carries it up the
    whole spiral; on the band at the foot of a form it is zero.
    """

    layer = float(first.provenance.layer_index + source_layer_offset)
    if first.wall is None and settings.rotate_design and settings.rotate_deg:
        return float(design_phase(first, settings, 0.0, layer))
    # Twist's turn there, with Twirl's when it is set (requested 2026-12-10).
    cursor = layer_twist(first, settings, layer)
    if settings.rotate_deg != 0.0:
        # A turned weave starts where its height up the pot puts its waves.
        cursor = cursor + turned_phase(first, settings, layer)
    if not settings.hold_wave_count:
        return cursor
    shift = held_phase_shift(first, settings, _closed_wave_count(first, settings))
    if shift:
        cursor = cursor - shift
    return cursor


@dataclass(frozen=True, slots=True)
class _ExtraLap:
    """One printed extra weave over one lap: its count, start, climb and rhythm."""

    weave: Pattern
    ring: Ring
    rim: bool
    wave_count: int
    phase_start: float
    pattern_active: bool
    previous_pattern_active: bool
    tracked: bool
    line_index: int
    line_count: int
    # Its Twist over the lap, and its climb when turned (_lap_climb).
    climb: float


def _extra_lap(
    weave: Pattern,
    ring: Ring,
    phase_start: float,
    line_index: int,
    pattern_line_count: int,
    *,
    target: Ring | None = None,
) -> _ExtraLap:
    """An extra weave's lap, counted on ``ring`` with its own Skip layers.

    ``target`` is the ring the lap climbs to; None on the level rim, which
    climbs to no ring.

    A plain line of one weave never switches another off, and each weave
    eases in and out over the same first 5% of a lap as Weave 1.
    """

    if weave.settings.layer_skip_enabled:
        active = pattern_layer_is_active(weave.settings, line_index, pattern_line_count)
        previous_active = (
            active
            if line_index == 0
            else pattern_layer_is_active(weave.settings, line_index - 1, pattern_line_count)
        )
    else:
        active = previous_active = True
    return _ExtraLap(
        weave=weave,
        ring=ring,
        rim=target is None,
        wave_count=_closed_wave_count(ring, weave.settings),
        phase_start=phase_start,
        pattern_active=active,
        previous_pattern_active=previous_active,
        tracked=shapes_clay(weave),
        line_index=line_index,
        line_count=pattern_line_count,
        climb=_lap_climb(ring, target, weave.settings, line_index),
    )


# One extra weave at one sample: its amplitude, wave phase, clay-track phase,
# wave value, Wave-depth scale, Skip-layers scale, clay-track value (None for
# a weave that shapes no clay, which adds nothing) and its own Clay along the
# wall.
_ExtraSample = tuple[float, float, float, float, float, float, float | None, float]


def _extra_lap_samples(
    lap: _ExtraLap, u: np.ndarray, depth_scales: np.ndarray, flow_scales: np.ndarray
) -> list[_ExtraSample]:
    """An extra weave at every sample of one lap, the whole lap at once.

    Weave 1 is still read one sample at a time.  Each extra weave's curves
    are read once per lap over all its phases instead (multi-weave plan §5);
    the curves' array path does the scalar path's arithmetic on each phase,
    so every value is the one a sample at a time would give.
    """

    settings = lap.weave.settings
    phases = _shaped_lap(
        settings, lap.ring, lap.phase_start, u, lap.wave_count, lap.climb, rim=lap.rim
    )
    if phases is None:
        phases = lap.phase_start + u * (lap.wave_count + lap.climb)
    extrusion_phases = phases + settings.extrusion_phase_offset
    values = np.asarray(evaluate_wave(lap.weave, phases), dtype=np.float64)
    if lap.previous_pattern_active == lap.pattern_active:
        pattern_scales = [1.0 if lap.pattern_active else 0.0] * len(u)
    else:
        pattern_scales = [
            _pattern_transition_scale(value, lap.previous_pattern_active, lap.pattern_active)
            for value in u.tolist()
        ]
    if settings.fade_in_layers or settings.fade_out_layers:
        pattern_scales = (
            np.asarray(pattern_scales)
            * effect_fade_scale(settings, lap.line_index + u, lap.line_count)
        ).tolist()
    clay: list[float] | list[None] = (
        np.asarray(evaluate_curve(lap.weave.extrusion, extrusion_phases), dtype=np.float64).tolist()
        if lap.tracked
        else [None] * len(u)
    )
    amplitude = settings.amplitude
    return [
        (amplitude, phase, extrusion_phase, value, depth, scale, track, lobes)
        for phase, extrusion_phase, value, depth, scale, track, lobes in zip(
            phases.tolist(),
            extrusion_phases.tolist(),
            values.tolist(),
            depth_scales.tolist(),
            pattern_scales,
            clay,
            flow_scales.tolist(),
            strict=True,
        )
    ]


def _lap_depth(
    ring: Ring, lap: Ring, settings: WeaveSettings, climbed: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """``ring``'s Wave depth and Clay along the wall for one Vase lap, a
    Swell up the layers (requested 2026-12-10) read where the spiral is,
    ``climbed`` layers up ``lap``'s form, as the fades are; every other
    weave's are :func:`ring_curvature_scales`, unchanged."""

    depth, flow = ring_curvature_scales(ring, settings, up=False)
    if settings.swell_mode and settings.rotate_design and settings.rotate_deg and ring.wall is None:
        swell = design_swell(ring, settings, ring.u, climbed + lap.source_layer_start)
        return np.asarray(depth, dtype=np.float64) * swell, flow
    if settings.swell_mode is None or settings.swell_axis != "up":
        return depth, flow
    return np.asarray(depth, dtype=np.float64) * swell_layer_scale(lap, settings, climbed), flow


def _extra_samples_by_point(
    laps: tuple[_ExtraLap, ...],
    u: np.ndarray,
    depth_scales: tuple[np.ndarray, ...],
    flow_scales: tuple[np.ndarray, ...],
) -> list[tuple[_ExtraSample, ...]]:
    """Every printed extra weave's sample at each point of one lap, in order."""

    if not laps:
        return [()] * len(u)
    return list(
        zip(
            *(
                _extra_lap_samples(lap, u, depth, lobes)
                for lap, depth, lobes in zip(laps, depth_scales, flow_scales, strict=True)
            ),
            strict=True,
        )
    )


def _top_follow_plan(
    sliced: SlicedForm,
    pattern: Pattern,
    *,
    reference: Ring,
    first_layer_index: int,
    terminal: tuple[ZBlendPoint, ...],
    support_scale: float,
    slope_clamped: bool,
    slope_headroom: float,
) -> TopFollowPlan:
    """Carry omitted source contour as preview-only data, never as moves."""

    requested_top = _top_silhouette_height_field(
        sliced,
        reference,
        first_layer_index,
    )
    strength = pattern.settings.profile_top_accent if pattern.settings.profile_blend else 1.0
    requested_z = reference.z + np.maximum(requested_top - reference.z, 0.0) * strength
    requested_closed = np.concatenate((requested_z, requested_z[:1]))
    requested_offsets = requested_closed - reference.z
    requested = tuple(
        (point.x, point.y, float(z)) for point, z in zip(terminal, requested_closed, strict=True)
    )
    supported = tuple((point.x, point.y, point.z) for point in terminal)
    supported_offsets = np.asarray(
        [point.profile_z_offset for point in terminal],
        dtype=np.float64,
    )
    # Ghost only relief removed by the slope/thickness support solve. The
    # ordinary one-layer vase rise across this terminal revolution is real
    # emitted geometry, but it is not unsupported *relief* and must not make
    # an otherwise reached valley look omitted.
    omitted = requested_offsets - supported_offsets > 1e-6
    ghost_segments = tuple(
        (requested[index], requested[index + 1])
        for index in range(len(requested) - 1)
        if omitted[index] or omitted[index + 1]
    )
    return TopFollowPlan(
        requested=requested,
        supported=supported,
        supported_z_offsets=tuple(supported_offsets),
        ghost_segments=ghost_segments,
        support_scale=support_scale,
        slope_clamped=slope_clamped,
        slope_headroom=slope_headroom,
    )


def build_zblend_path(
    sliced: SlicedForm,
    pattern: Pattern,
    *,
    top_follow_slope_headroom: float = 0.0,
    hold_outline_layers: frozenset[int] = frozenset(),
) -> ZBlendPath:
    """Morph one closed ring track into a continuous-Z Weave path.

    Whole ring counts remain local to each source ring.  A cumulative integer
    cycle offset keeps the stored phases unwrapped and continuous when counts
    change, without changing the periodic waveform value.

    ``top_follow_slope_headroom`` is climb held back from the rim relief. It is
    zero everywhere except on a rebuild that a final check asked for, so an
    ordinary path is unchanged. A supported split can hold the source
    outline until the seam so its previous handle wall stays beneath the
    first detached course.
    """

    if not math.isfinite(top_follow_slope_headroom) or top_follow_slope_headroom < 0.0:
        raise ZBlendGeometryError("Top-follow slope headroom must be finite and nonnegative.")

    hint = zblend_disabled_hint(sliced, pattern.settings.seam)
    if hint is not None:
        raise ZBlendGeometryError(hint)
    if any(ring.wall is not None for layer in sliced.layers for ring in layer.rings):
        # A wall tile.  Its waves run up its face at the wavelength as it is, so
        # their count round a lap need not be whole (settings_wave_count), and
        # Vase mode's lap reads a whole one only for its records
        # (_closed_wave_count stands one in).  A tile whose Weaves or Images
        # show winds the plain tile's spiral, and its face is then laid on that
        # spiral as the layers lay it (requested 2026-12-07: a wall tile prints
        # in Vase mode with its Weaves and Images).
        from clayline.wall_pattern import lays_anything

        if lays_anything(pattern):
            plain = build_zblend_path(
                sliced,
                _silenced_wall_pattern(pattern),
                top_follow_slope_headroom=top_follow_slope_headroom,
                hold_outline_layers=hold_outline_layers,
            )
            return _with_wall_face(plain, sliced, pattern)

    crown_layer_index = _crown_split_layer_index(sliced)
    # "Follow the top edge" (the crown) is its own choice, distinct from vase
    # mode's seamless spiral. With it off, a split top is not chased into a
    # crown — the continuous wall simply ends at its last one-ring layer.
    follow_top = crown_layer_index is not None and pattern.settings.follow_top_edge
    if crown_layer_index is not None and follow_top and pattern.settings.level_rim:
        first = sliced.source_layer_start + crown_layer_index + 1
        last = sliced.source_layer_start + len(sliced.layers)
        raise ZBlendGeometryError(
            f"Layers {first}\N{EN DASH}{last} split above one continuous wall \N{EM DASH} "
            "turn off the level rim so the crown can follow the form's top."
        )

    rings = _track_rings(sliced, crown_layer_index)
    if len(rings) < 2 and not pattern.settings.level_rim:
        raise ZBlendGeometryError(
            "Vase mode needs at least two closed-ring layers when the level-rim finish is off."
        )

    source_layer_offset = sliced.source_layer_start
    bottom_z = sliced.layers[0].z
    top_z = sliced.layers[-1].z
    # Top-follow must be fully present before the terminal ordinary wall
    # revolution begins.  Holding the contour through that last revolution
    # makes it the one continuous shaped top path, supported by the morph below,
    # instead of appending another lap that floods the valleys.
    profile_top_z = rings[-2].z if follow_top and len(rings) >= 2 else rings[-1].z
    profile_shape_result = (
        profile_silhouette_shapes(sliced, pattern)
        if pattern.settings.profile_blend or follow_top
        else ({}, False)
    )
    profile_shapes, profile_slope_clamped = profile_shape_result
    # Reaching the apex along a spiral only touches the closing radius at
    # one point. Finish the turn even when an open vessel's level rim is off.
    finish_turn = pattern.settings.level_rim or rings[-1].tip_finish
    pattern_line_count = max(0, len(rings) - 1) + int(finish_turn)
    if follow_top:
        raw_revolutions, _, _ = _wall_revolutions(
            rings,
            pattern,
            source_layer_offset=source_layer_offset,
            bottom_z=bottom_z,
            top_z=top_z,
            profile_top_z=profile_top_z,
            profile_shapes=profile_shapes,
            top_follow=True,
            top_follow_scale=1.0,
            layer_height=sliced.layer_height,
            compensate_thickness=False,
            pattern_line_count=pattern_line_count,
            hold_outline_layers=hold_outline_layers,
        )
        # A shorter XY step at a tight bend also changes the available
        # climb. Solve for the same eased contour that the printer follows.
        _ease_weave_turns(raw_revolutions, rings, pattern)
        top_follow_scale = _top_follow_support_scale(
            tuple(raw_revolutions),
            layer_height=sliced.layer_height,
            bead_width=sliced.bead_width,
            slope_multiplier=pattern.settings.top_follow_slope_multiplier,
            slope_headroom=top_follow_slope_headroom,
        )
    else:
        top_follow_scale = 1.0
    revolutions, phase_cursor, extra_cursors = _wall_revolutions(
        rings,
        pattern,
        source_layer_offset=source_layer_offset,
        bottom_z=bottom_z,
        top_z=top_z,
        profile_top_z=profile_top_z,
        profile_shapes=profile_shapes,
        top_follow=follow_top,
        top_follow_scale=top_follow_scale,
        layer_height=sliced.layer_height,
        compensate_thickness=follow_top,
        pattern_line_count=pattern_line_count,
        hold_outline_layers=hold_outline_layers,
    )

    if finish_turn:
        top = rings[-1]
        wave_count = _closed_wave_count(top, pattern.settings)
        if pattern.settings.layer_skip_enabled:
            rim_index = len(revolutions)
            rim_pattern_active = pattern_layer_is_active(
                pattern.settings,
                rim_index,
                pattern_line_count,
            )
            previous_rim_pattern_active = pattern_layer_is_active(
                pattern.settings,
                max(0, rim_index - 1),
                pattern_line_count,
            )
        else:
            rim_pattern_active = previous_rim_pattern_active = True
        weave_one, extras = printed_weaves(pattern)
        rim_laps = tuple(
            _extra_lap(extra, top, cursor, len(revolutions), pattern_line_count)
            for extra, cursor in zip(extras, extra_cursors, strict=True)
        )
        points = _level_rim_revolution(
            top,
            weave_one,
            wave_count=wave_count,
            phase_start=phase_cursor,
            source_layer_offset=source_layer_offset,
            bottom_z=bottom_z,
            top_z=top_z,
            profile_shape=profile_shapes.get(top.provenance),
            pattern_active=rim_pattern_active,
            previous_pattern_active=previous_rim_pattern_active,
            extra_laps=rim_laps,
            fade_layer_count=pattern_line_count,
        )
        if revolutions:
            _assert_continuous_boundary(revolutions[-1].points[-1], points[0])
        revolutions.append(
            ZBlendRevolution(
                index=len(revolutions),
                source_layer_index=top.provenance.layer_index,
                target_layer_index=top.provenance.layer_index,
                wave_count=wave_count,
                is_level_rim=True,
                points=points,
                is_crown=False,
                extra_wave_counts=tuple(lap.wave_count for lap in rim_laps),
            )
        )

    # The top-follow plan needs the corrected XY contour on its original
    # sample grid. Ordinary spirals can wait until the sharp knots are in.
    eased_turns = follow_top and _ease_weave_turns(revolutions, rings, pattern)
    top_follow_plan = (
        _top_follow_plan(
            sliced,
            pattern,
            reference=rings[-1],
            first_layer_index=crown_layer_index,
            terminal=revolutions[-1].points,
            support_scale=top_follow_scale,
            slope_clamped=profile_slope_clamped,
            slope_headroom=top_follow_slope_headroom,
        )
        if follow_top and crown_layer_index is not None
        else None
    )
    if pattern.images:
        revolutions = _with_image_relief(revolutions, pattern, rings)
    if not follow_top:
        revolutions = _with_level_base(revolutions, rings, sliced, pattern)
    path = ZBlendPath(
        form_id=sliced.id,
        revolutions=tuple(revolutions),
        top_follow=top_follow_plan,
        eased_turns=eased_turns,
    )
    sharpened = any(revolution.points[0].push is not None for revolution in revolutions)
    if sharpened:
        # Only a lap with a sharpened weave kept its push: corners last, once
        # every other pass has read the laps sample by sample.
        path = _with_sharp_corners(path, pattern)
    if not follow_top or sharpened:
        laps = list(path.revolutions)
        if _ease_weave_turns(laps, rings, pattern):
            return replace(path, revolutions=tuple(laps), eased_turns=True)
    return path


def _normal_convergence(ring: Ring) -> np.ndarray:
    """Signed curvature bounds at both ends of each edge, including the join.

    For edge e and change in unit normal dn, an offset d advances along
    the edge by a fraction 1 + d * dot(e, dn) / dot(e, e). At zero the
    neighboring normals meet. Beyond that, a crease can double back.
    """
    edges = np.diff(ring.points, axis=0)
    normals = np.diff(ring.outward_normals, axis=0)
    lengths2 = np.einsum("ij,ij->i", edges, edges)
    k = np.divide(
        np.einsum("ij,ij->i", edges, normals),
        lengths2,
        out=np.zeros_like(lengths2),
        where=lengths2 > 1e-16,
    )
    # Estimate a radius only on a resolved arc. On either side of an
    # isolated polygon corner the normal jumps but the face is straight.
    # Using that jump as curvature would round off deliberate facets and
    # change the wall with the sampling interval.
    tangents = edges / np.sqrt(np.maximum(lengths2, 1e-16))[:, None]
    previous = np.roll(tangents, 1, axis=0)
    turn = previous[:, 0] * tangents[:, 1] - previous[:, 1] * tangents[:, 0]
    sense = np.where(abs(turn) > 1e-6, np.sign(turn), 0)
    arc = (sense != 0) & (sense == np.roll(sense, 1)) & (sense == np.roll(sense, -1))
    before = np.roll(k, 1)
    bounds = np.column_stack((np.maximum(before, k), np.minimum(before, k)))
    bounds[~arc] = 0
    return np.vstack((bounds, bounds[0]))


def _ease_weave_turns(
    laps: list[ZBlendRevolution], rings: tuple[Ring, ...], pattern: Pattern
) -> bool:
    """Replace laps that fold into a bend and report whether any changed.

    Read the finished laps, including sharp knots between samples. Scale
    all active weaves together only where their sum folds into a bend.
    The same ring supplies both copies of a shared endpoint. Phase, clay
    flow, images and the rise of the spiral stay as drawn.
    """
    one, extras = printed_weaves(pattern)
    if not any(
        view.settings.amplitude and any(p.value for p in view.wave) for view in (one, *extras)
    ):
        return False
    # Leave room for the wave and radius to change between samples.
    # On tapered and scanned bends margins up to 15% still let edges cross.
    limit = 0.82
    changed = False
    previous = _normal_convergence(rings[0])
    for index, lap in enumerate(laps):
        source = rings[index]
        target = source if lap.is_level_rim else rings[index + 1]
        following = previous if lap.is_level_rim else _normal_convergence(target)
        blend = (_outline_blend(source.u) if lap.holds_source_outline else source.u)[:, None]
        bounds = (1 - blend) * previous + blend * following
        previous = following
        if not np.any(bounds):
            continue
        points = lap.points
        xy = np.asarray([(p.x, p.y) for p in points])
        base = (1 - blend) * source.points + blend * target.points
        normals = (1 - blend) * source.outward_normals + blend * target.outward_normals
        normals /= np.linalg.norm(normals, axis=1)[:, None]
        if len(points) != len(source.u):
            u = np.asarray([p.revolution_u for p in points])
            base, normals, bounds = (
                np.column_stack([np.interp(u, source.u, column) for column in values.T])
                for values in (base, normals, bounds)
            )
        if pattern.images:
            base += normals * np.asarray([p.image_displacement for p in points])[:, None]
        shift = xy - base
        depth = np.einsum("ij,ij->i", shift, normals)
        convergence = -depth * np.where(depth < 0, bounds[:, 0], bounds[:, 1])
        affected = np.flatnonzero(convergence > limit)
        if not len(affected):
            continue
        eased = list(points)
        for i in affected:
            p = points[i]
            factor = float(limit / convergence[i])
            x, y = base[i] + factor * shift[i]
            eased[i] = replace(
                p,
                x=float(x),
                y=float(y),
                amplitude_scale=p.amplitude_scale * factor,
                extra_weaves=tuple(
                    replace(extra, amplitude_scale=extra.amplitude_scale * factor)
                    for extra in p.extra_weaves
                ),
            )
        laps[index] = replace(lap, points=tuple(eased))
        changed = True
    return changed


def _track_rings(sliced: SlicedForm, crown_layer_index: int | None) -> tuple[Ring, ...]:
    """The one ring per layer a continuous-Z wall morphs through, bottom first."""

    if crown_layer_index is None:
        band = sliced.wall_bands[0]
        return tuple(
            sliced.layers[address.layer_index].rings[address.island_index]
            for address in band.tracks[0].rings
        )
    # Every prefix band has exactly one ring per layer (guaranteed by
    # _crown_split_layer_index), so indexing directly is both correct
    # and immune to the closed/hole classification quirks that can
    # affect the crown region itself above this point.
    return tuple(sliced.layers[index].rings[0] for index in range(crown_layer_index))


def level_turn_xy(sliced: SlicedForm, revolution: ZBlendRevolution) -> np.ndarray:
    """One turn of a Vase-mode wall seen at its own layer's height, as (x, y) points.

    A turn that climbs leans from its own layer's ring to the next one's as it
    goes round.  What stands at its own layer's height is its weave on its own
    layer's ring: the turn with that lean taken out, point by point.  This is
    the line a floor meets beside a turn that stands on a climbing turn, and on
    a wall with no weave it is the sliced ring exactly.  A level turn is laid
    level and returns its own line, lean and all, and so does anything this
    cannot match to its rings.
    """

    points = np.asarray([(point.x, point.y) for point in revolution.points], dtype=np.float64)
    if revolution.is_level_base or revolution.is_level_rim:
        return points
    rings = {
        ring.provenance.layer_index: ring
        for ring in _track_rings(sliced, _crown_split_layer_index(sliced))
    }
    source = rings.get(revolution.source_layer_index)
    target = rings.get(revolution.target_layer_index)
    if (
        source is None
        or target is None
        or not len(points) == len(source.points) == len(target.points)
    ):
        return points
    lean = np.asarray(target.points, dtype=np.float64) - np.asarray(source.points, dtype=np.float64)
    u = np.asarray([point.revolution_u for point in revolution.points], dtype=np.float64)
    blend = _outline_blend(u) if revolution.holds_source_outline else u
    return points - blend[:, None] * lean


@dataclass(frozen=True, slots=True)
class VaseFloor:
    """Floor boundary and, at the change from level to spiral, its closing pass."""

    xy: np.ndarray
    perimeter_flow: np.ndarray | None = None
    rise_factors: np.ndarray | None = None


def vase_floor(
    sliced: SlicedForm, path: ZBlendPath, layer_index: int, pattern: Pattern | None = None
) -> VaseFloor:
    """Use the same floor, closing perimeter and rise for the preview and print.

    Above a level turn the first climbing coil would end TWO layers above
    its support. Close the top floor at its own height before climbing.
    At the start of the climb the two lines coincide. By the end they are
    a full layer apart, so the rising pass needs only the fraction of clay
    that fits above the perimeter, averaged over each arriving segment.
    """

    revolution = path.revolutions[layer_index]
    if layer_index > 0 and not path.revolutions[layer_index - 1].is_level_base:
        return VaseFloor(level_turn_xy(sliced, revolution))
    if (
        revolution.is_level_base
        or revolution.is_level_rim
        or revolution.is_crown
        or (layer_index == 0 and pattern is None)
    ):
        return VaseFloor(np.asarray([(p.x, p.y) for p in revolution.points]))

    # Keep both neighbours' sharp corners, even when the weave inserts
    # different samples on each lap. At u=0 follow the climbing turn. At
    # u=1 meet the end of the lower turn, directly below the same seam.
    # This keeps even a flaring foot within one lap's sideways step.
    def samples(lap: ZBlendRevolution) -> np.ndarray:
        return np.asarray([(p.x, p.y, p.extrusion_multiplier) for p in lap.points])

    tile = False
    if layer_index:
        lower = path.revolutions[layer_index - 1]
        below = np.asarray([p.revolution_u for p in lower.points])
        base = samples(lower)
    else:
        # On the bed there is no previous turn. Use the closed first slice
        # with its own pattern, even for an open-bottom vase. A single
        # perimeter leaves the opening intact.
        ring = sliced.layers[0].rings[0]
        assert pattern is not None
        first = revolution.points[0]
        # A tile's seam can be on its plain back. Sample the entire face
        # at the first layer, with the same rhythm as _with_wall_face.
        tile = ring.wall is not None
        if tile:
            _, extras = printed_weaves(pattern)
            pattern = replace(pattern, settings=replace(pattern.settings, z_blend=False))
            count = len(sliced.layers)
            depth = _layered_rhythm_scale(pattern.settings, 0, count)
            extra_depths = tuple(_layered_rhythm_scale(p.settings, 0, count) for p in extras)
        else:
            depth = first.pattern_scale
            extra_depths = tuple(p.pattern_scale for p in first.extra_weaves)
        foot = modulate_ring(
            ring,
            pattern,
            layer_coordinate=sliced.source_layer_start,
            pattern_scale=depth,
            profile_scale=profile_amplitude_scale(
                ring.z, ring.z, sliced.layers[-1].z, pattern.settings
            ),
            extra_pattern_scales=extra_depths,
            spiral=not tile,
            include_corners=False,
        )
        below = ring.u
        base = np.column_stack((foot.points, foot.extrusion_multiplier))
    above = np.asarray([p.revolution_u for p in revolution.points])
    u = np.union1d(below, above)

    def resample(values: np.ndarray, positions: np.ndarray) -> np.ndarray:
        return np.column_stack([np.interp(u, positions, v) for v in values.T])

    top = resample(samples(revolution), above)
    bottom = resample(base, below)
    delta = bottom - top
    # Don't pull the support back inside a flared foot. Keep it within
    # half a bead of the climbing line, allowing for the actual step at
    # the seam, where the end of the perimeter has to meet its start.
    sideways = np.linalg.norm(delta[:, :2], axis=1)
    reach = max(sliced.bead_width / 2, sideways[-1])
    weight = np.minimum(u, reach / np.maximum(reach, sideways))
    perimeter = bottom if tile else top + weight[:, None] * delta
    perimeter[0] = top[0]
    perimeter[-1] = perimeter[0]
    flow = perimeter[:, 2].copy()
    flow[1:-1] = 0.5 * (flow[:-2] + flow[1:-1])
    return VaseFloor(perimeter[:, :2], flow, 0.5 * (above[:-1] + above[1:]))


def floor_line_xy(
    sliced: SlicedForm, path: ZBlendPath, layer_index: int, pattern: Pattern | None = None
) -> np.ndarray:
    """The wall line the floor is filled inside, including its closing perimeter."""

    return vase_floor(sliced, path, layer_index, pattern).xy


def _with_level_base(
    revolutions: list[ZBlendRevolution],
    rings: tuple[Ring, ...],
    sliced: SlicedForm,
    pattern: Pattern,
) -> list[ZBlendRevolution]:
    """Lay the turns under a base that takes turns level, each at its own layer.

    A base laid rim to centre, then centre to rim puts
    some layers' wall turn down BEFORE their floor.  A floor laid after a turn
    that climbs would run its nozzle beside wall up to a layer taller than
    itself, so every turn under the top base layer is laid level: the same lap
    at its own layer's height, flat instead of climbing.  It keeps its path
    round point for point, lean out toward the next layer's ring and all, so
    each level turn steps out from the one under it exactly as the climbing
    turns above step out from theirs, and the top base layer's turn, which
    climbs, steps out from the last level turn by no more than that either.
    Taking the lean out as well (0.13.3 to 0.13.5) laid each level turn on its
    own layer's ring, and on a foot that flares the first climbing turn then
    stood up to two layers' lean out from the turn under it, with nothing
    under its far side (Pete's report, 2026-11-11).

    A level turn cannot follow a climbing one without running into the end of
    its climb, so they are the bottom turns and only those; the top base
    layer's turn climbs exactly as before, and so does everything above it.

    Nothing changes unless the base takes turns, and never on a form whose top
    edge is followed, whose climb is measured column by column at the rim.
    """

    settings = pattern.settings
    count = settings.bottom_layers - 1
    if count < 1 or count >= len(revolutions):
        return revolutions
    if not takes_turns(
        sliced,
        bottom_layers=settings.bottom_layers,
        bottom_alternate=settings.bottom_alternate,
        overlap_fraction=settings.overlap_fraction,
    ):
        return revolutions
    if any(
        revolution.is_level_rim
        or revolution.is_crown
        or revolution.source_layer_index != position
        or revolution.target_layer_index != position + 1
        for position, revolution in enumerate(revolutions[: count + 1])
    ):
        return revolutions
    # A turn Profile blend lifts in relief is not level, and a floor laid after
    # it would be laid below it: such a base is laid one layer at a time.
    if any(
        point.profile_z_offset != 0.0
        for revolution in revolutions[:count]
        for point in revolution.points
    ):
        return revolutions
    by_layer = {ring.provenance.layer_index: ring for ring in rings}
    output = list(revolutions)
    for position in range(count):
        revolution = revolutions[position]
        source = by_layer[revolution.source_layer_index]
        target = by_layer[revolution.target_layer_index]
        if not len(revolution.points) == len(source.points) == len(target.points):
            return revolutions
        output[position] = replace(
            revolution,
            points=tuple(
                replace(point, z=source.z + point.profile_z_offset) for point in revolution.points
            ),
            is_level_base=True,
        )
    return output


def _with_image_relief(
    revolutions: list[ZBlendRevolution], pattern: Pattern, rings: tuple[Ring, ...]
) -> list[ZBlendRevolution]:
    """Drape artwork over the actual rising original surface, lap by lap."""

    by_layer = {ring.provenance.layer_index: ring for ring in rings}
    # Replace each lap as we go so the source and relieved versions of
    # the entire vessel never have to be resident together.
    for position, revolution in enumerate(revolutions):
        check_cancelled()
        source = by_layer[revolution.source_layer_index]
        target = by_layer[revolution.target_layer_index]
        u = source.u
        height_blend = np.zeros_like(u) if revolution.is_level_rim else u
        blend = _outline_blend(u) if revolution.holds_source_outline else height_blend
        source_height = (
            source.surface_height_mm
            if source.surface_height_mm is not None
            else np.full(len(u), source.z)
        )
        target_height = (
            target.surface_height_mm
            if target.surface_height_mm is not None
            else np.full(len(u), target.z)
        )
        displacement, flow = image_ring_fields(
            source,
            pattern,
            around=u - ((1.0 - blend) * source.hold_u_offset + blend * target.hold_u_offset),
            surface_height_mm=(1.0 - height_blend) * source_height + height_blend * target_height,
            layer_position=source.provenance.layer_index + u,
            circumference_mm=(1.0 - blend) * source.circumference + blend * target.circumference,
            curvature_ring=target,
            continuous=True,
            layer_count=len(revolutions),
        )
        if source.tip_scale != 1.0 or target.tip_scale != 1.0:
            scale = (1.0 - blend) * source.tip_scale + blend * target.tip_scale
            displacement *= scale
            flow *= scale
        if revolution.is_level_rim:
            displacement *= 1.0 - u
            flow *= 1.0 - u
        normals = _lap_normals(source, target, blend)
        points: list[ZBlendPoint] = []
        for index, point in enumerate(revolution.points):
            if displacement[index] == 0 and flow[index] == 0:
                points.append(point)
                continue
            normal = normals[index]
            points.append(
                replace(
                    point,
                    x=point.x + float(displacement[index] * normal[0]),
                    y=point.y + float(displacement[index] * normal[1]),
                    extrusion_multiplier=float(
                        held_flow(
                            point.weave_one_extrusion_multiplier
                            if point.weave_one_extrusion_multiplier is not None
                            else point.extrusion_multiplier / point.thickness_flow_scale,
                            point.extra_flow_delta + flow[index],
                        )
                        * point.thickness_flow_scale
                    ),
                    image_displacement=float(displacement[index]),
                    image_flow_delta=float(flow[index]),
                )
            )
        if position:
            # Both samples describe the same point on the source surface.
            # Copying avoids a final-bit discrepancy after normal blending.
            previous = revolutions[position - 1].points[-1]
            points[0] = replace(
                points[0],
                x=previous.x,
                y=previous.y,
                image_displacement=previous.image_displacement,
                image_flow_delta=previous.image_flow_delta,
                extrusion_multiplier=previous.extrusion_multiplier,
            )
        revolutions[position] = replace(revolution, points=tuple(points))
    return revolutions


def _silenced_wall_pattern(pattern: Pattern) -> Pattern:
    """``pattern`` with every Weave and Image laying nothing, and nothing else changed.

    Each weave keeps its place among the weaves that print, its wavelength,
    twist and Skip layers, so the spiral wound with it has the plain tile's
    laps, heights and records.  Only depth, clay track and Clay along the wall
    are made plain, and the Images are left out.
    """

    plain_track = Pattern().extrusion
    return replace(
        pattern,
        extrusion=plain_track,
        settings=replace(pattern.settings, amplitude=0.0, flow_lobes=1.0, flow_coves=1.0),
        extra_weaves=tuple(
            replace(extra, amplitude=0.0, extrusion=plain_track, flow_lobes=1.0, flow_coves=1.0)
            for extra in pattern.extra_weaves
        ),
        images=(),
    )


# The columns of one wall-tile layer's face as _wall_face_layer lays them out,
# one row per ring sample: how far the pattern moves the sample (across, then
# out), Weave 1's wave and clay-track phases, the clay multiplier, Weave 1's
# amplitude and Skip-layers scales, its Clay along the wall, the Images' push
# and their clay; then five for each printed extra weave (wave phase,
# clay-track phase, amplitude scale, Skip-layers scale, Clay along the wall).
(
    _FACE_MOVE_X,
    _FACE_MOVE_Y,
    _FACE_WAVE_PHASE,
    _FACE_EXTRUSION_PHASE,
    _FACE_FLOW,
    _FACE_AMPLITUDE,
    _FACE_PATTERN,
    _FACE_CURVATURE,
    _FACE_IMAGE_MOVE,
    _FACE_IMAGE_FLOW,
) = range(10)
_FACE_COLUMNS = 10
_FACE_EXTRA_COLUMNS = 5


def _layered_rhythm_scale(settings: WeaveSettings, layer_index: int, layer_count: int) -> float:
    """One weave's Skip layers on one layer, counted as a layered wall counts them."""

    if not settings.layer_skip_enabled:
        return 1.0
    return 1.0 if pattern_layer_is_active(settings, layer_index, layer_count) else 0.0


def _wall_face_layer(
    ring: Ring,
    layered: Pattern,
    *,
    layer_coordinate: int,
    profile_scale: float,
    pattern_scale: float,
    extra_pattern_scales: tuple[float, ...],
) -> np.ndarray:
    """One layer of a wall tile's face as the layered print lays it, sample by sample.

    ``layered`` is the pattern with Vase mode off, so Fade is counted as the
    layers count it.  Every scale is weighted by how much of the face the
    sample is on, as the layered ring weights its clay: the back keeps a
    plain coil.  Columns as named above (_FACE_COLUMNS).
    """

    if ring.wall is None:
        raise AssertionError("only a wall tile's ring has a face")
    modulated = modulate_ring(
        ring,
        layered,
        layer_coordinate=layer_coordinate,
        profile_scale=profile_scale,
        pattern_scale=pattern_scale,
        extra_pattern_scales=extra_pattern_scales,
    )
    weight = np.asarray(ring.wall.weight, dtype=np.float64)
    count = len(ring.points)
    nothing = np.zeros(count, dtype=np.float64)
    columns: list[np.ndarray] = [
        modulated.points[:, 0] - ring.points[:, 0],
        modulated.points[:, 1] - ring.points[:, 1],
        modulated.wave_phase,
        modulated.extrusion_phase,
        modulated.extrusion_multiplier,
        modulated.amplitude_scale * profile_scale * modulated.pattern_scale * weight,
        modulated.pattern_scale * weight,
        modulated.curvature_flow_scale,
        nothing if modulated.image_displacement is None else modulated.image_displacement * weight,
        nothing if modulated.image_flow_delta is None else modulated.image_flow_delta * weight,
    ]
    for phase, extrusion_phase, amplitude, scale, lobes in zip(
        modulated.extra_wave_phases,
        modulated.extra_extrusion_phases,
        modulated.extra_amplitude_scales,
        modulated.extra_pattern_scales,
        modulated.extra_curvature_flow_scales,
        strict=True,
    ):
        reach = amplitude * profile_scale * scale * weight
        columns.extend((phase, extrusion_phase, reach, scale * weight, lobes))
    return np.column_stack(
        [np.broadcast_to(np.asarray(column, dtype=np.float64), (count,)) for column in columns]
    )


def _with_wall_face(path: ZBlendPath, sliced: SlicedForm, pattern: Pattern) -> ZBlendPath:
    """Lay a wall tile's Weaves and Images on its plain spiral, as the layers lay them.

    ``path`` is the tile's spiral wound with every Weave and Image silenced
    (:func:`_silenced_wall_pattern`).  Each layer's ring is laid exactly as
    the layered print lays it (:func:`clayline.wave.modulate_ring`, with Skip
    layers and Fade counted as the layers count them), and each lap moves
    from its own layer's laid ring to the next one's as it climbs, carrying
    every weave's clay track, Clay along the wall and the Images' clay with
    it.  So the face carries the layers' relief, and the back, which the
    pattern never moves, stays the plain tile's, coil and clay.  The level
    last lap round the top is the top layer as laid.  Every height is the
    plain spiral's (requested 2026-12-07).
    """

    crown_layer_index = _crown_split_layer_index(sliced)
    track = _track_rings(sliced, crown_layer_index)
    rings = {ring.provenance.layer_index: ring for ring in track}
    weave_one, extras = printed_weaves(pattern)
    layered = replace(pattern, settings=replace(pattern.settings, z_blend=False))
    layer_count = len(sliced.layers)
    bottom_z = sliced.layers[0].z
    top_z = sliced.layers[-1].z
    faces: dict[int, np.ndarray] = {}
    # A sharpened weave's corners are laid on the face as laid (Sharpness,
    # requested 2026-12-10): each sample then keeps the way one unit of
    # wave moves it, the tile's push without the face share its depth holds.
    sharpened = weave_one.settings.wave_sharp != 0.0 or any(
        extra.settings.wave_sharp != 0.0 for extra in extras
    )
    pushes: dict[int, np.ndarray] = {}

    def push(layer_index: int) -> np.ndarray:
        if layer_index not in pushes:
            ring = rings[layer_index]
            assert ring.wall is not None
            weight = np.asarray(ring.wall.weight, dtype=np.float64)[:, None]
            pushes[layer_index] = np.divide(
                np.asarray(ring.wall.push, dtype=np.float64),
                weight,
                out=np.zeros((len(ring.points), 2), dtype=np.float64),
                where=weight > 0.0,
            )
        return pushes[layer_index]

    def face(layer_index: int) -> np.ndarray:
        if layer_index not in faces:
            ring = rings[layer_index]
            faces[layer_index] = _wall_face_layer(
                ring,
                layered,
                layer_coordinate=layer_index + sliced.source_layer_start,
                profile_scale=profile_amplitude_scale(ring.z, bottom_z, top_z, pattern.settings),
                pattern_scale=_layered_rhythm_scale(pattern.settings, layer_index, layer_count),
                extra_pattern_scales=tuple(
                    _layered_rhythm_scale(extra.settings, layer_index, layer_count)
                    for extra in extras
                ),
            )
        return faces[layer_index]

    revolutions: list[ZBlendRevolution] = []
    for revolution in path.revolutions:
        source = face(revolution.source_layer_index)
        target = face(revolution.target_layer_index)
        if len(revolution.points) != len(source) or len(source) != len(target):
            raise ZBlendGeometryError(
                "A wall tile's layers need matching samples to lay its face in Vase mode."
            )
        u = np.asarray([point.revolution_u for point in revolution.points], dtype=np.float64)
        if revolution.is_level_rim:
            blend = np.zeros_like(u)
        elif revolution.holds_source_outline:
            blend = _outline_blend(u)
        else:
            blend = u
        laid = (1.0 - blend)[:, None] * source + blend[:, None] * target
        laid_push = (
            (1.0 - blend)[:, None] * push(revolution.source_layer_index)
            + blend[:, None] * push(revolution.target_layer_index)
            if sharpened
            else None
        )
        wave_values = np.asarray(
            evaluate_wave(weave_one, laid[:, _FACE_WAVE_PHASE]), dtype=np.float64
        )
        extra_values = tuple(
            np.asarray(
                evaluate_wave(extra, laid[:, _FACE_COLUMNS + position * _FACE_EXTRA_COLUMNS]),
                dtype=np.float64,
            )
            for position, extra in enumerate(extras)
        )
        points: list[ZBlendPoint] = []
        for index, point in enumerate(revolution.points):
            row = laid[index]
            records: list[ZBlendExtraWeave] = []
            for position in range(len(extras)):
                first = _FACE_COLUMNS + position * _FACE_EXTRA_COLUMNS
                records.append(
                    ZBlendExtraWeave(
                        wave_phase=float(row[first]),
                        extrusion_phase=float(row[first + 1]),
                        wave_value=float(extra_values[position][index]),
                        amplitude_scale=max(0.0, float(row[first + 2])),
                        pattern_scale=min(1.0, max(0.0, float(row[first + 3]))),
                        curvature_flow_scale=max(0.0, float(row[first + 4])),
                    )
                )
            points.append(
                replace(
                    point,
                    x=point.x + float(row[_FACE_MOVE_X]),
                    y=point.y + float(row[_FACE_MOVE_Y]),
                    wave_phase=float(row[_FACE_WAVE_PHASE]),
                    extrusion_phase=float(row[_FACE_EXTRUSION_PHASE]),
                    wave_value=float(wave_values[index]),
                    extrusion_multiplier=float(row[_FACE_FLOW]) * point.thickness_flow_scale,
                    amplitude_scale=max(0.0, float(row[_FACE_AMPLITUDE])),
                    pattern_scale=min(1.0, max(0.0, float(row[_FACE_PATTERN]))),
                    curvature_flow_scale=max(0.0, float(row[_FACE_CURVATURE])),
                    image_displacement=float(row[_FACE_IMAGE_MOVE]),
                    image_flow_delta=float(row[_FACE_IMAGE_FLOW]),
                    extra_weaves=tuple(records),
                    push=(
                        None
                        if laid_push is None
                        else (float(laid_push[index, 0]), float(laid_push[index, 1]))
                    ),
                )
            )
        if revolutions:
            # The two samples are one point of the same layer's laid ring:
            # copying keeps the last bit of arithmetic from parting them.
            previous = revolutions[-1].points[-1]
            points[0] = replace(
                points[0],
                x=previous.x,
                y=previous.y,
                wave_phase=previous.wave_phase,
                extrusion_phase=previous.extrusion_phase,
                wave_value=previous.wave_value,
                extrusion_multiplier=previous.extrusion_multiplier,
                amplitude_scale=previous.amplitude_scale,
                pattern_scale=previous.pattern_scale,
                curvature_flow_scale=previous.curvature_flow_scale,
                image_displacement=previous.image_displacement,
                image_flow_delta=previous.image_flow_delta,
                extra_weaves=previous.extra_weaves,
            )
        revolutions.append(replace(revolution, points=tuple(points)))

    top_follow = path.top_follow
    if top_follow is not None and crown_layer_index is not None:
        # The rim's contour is drawn over the face as laid.
        top_follow = _top_follow_plan(
            sliced,
            pattern,
            reference=track[-1],
            first_layer_index=crown_layer_index,
            terminal=revolutions[-1].points,
            support_scale=top_follow.support_scale,
            slope_clamped=top_follow.slope_clamped,
            slope_headroom=top_follow.slope_headroom,
        )
    laid_face = ZBlendPath(
        form_id=path.form_id, revolutions=tuple(revolutions), top_follow=top_follow
    )
    return _with_sharp_corners(laid_face, pattern) if sharpened else laid_face


def _outline_blend(u: np.ndarray) -> np.ndarray:
    """Hold the fused wall under its new branch and merge near the seam."""
    t = np.clip((u - 0.90) / 0.10, 0.0, 1.0)
    t[-1] = 1.0
    return t * t * (3.0 - 2.0 * t)


def _blend_revolution(
    source: Ring,
    target: Ring,
    pattern: Pattern,
    *,
    wave_count: int,
    phase_start: float,
    source_layer_offset: int,
    is_level_rim: bool,
    bottom_z: float,
    top_z: float,
    profile_top_z: float,
    profile_shape: np.ndarray | None,
    top_follow: bool,
    top_follow_scale: float,
    pattern_active: bool,
    previous_pattern_active: bool,
    extra_laps: tuple[_ExtraLap, ...] = (),
    fade_layer_count: int = 0,
    hold_source_outline: bool = False,
) -> tuple[ZBlendPoint, ...]:
    if source.sample_count != target.sample_count:
        raise ZBlendGeometryError(
            f"Layers {source_layer_offset + source.provenance.layer_index + 1}\N{EN DASH}"
            f"{source_layer_offset + target.provenance.layer_index + 1} "
            "have mismatched ring sample counts "
            f"({source.sample_count} and {target.sample_count}); reslice the form before "
            "enabling Z-blend."
        )
    # Weave 1's Twist over the lap, and its climb when turned.
    climb = _lap_climb(source, target, pattern.settings, source.provenance.layer_index)
    # ``pattern`` is Weave 1 as it prints (clayline.wave.printed_weaves), so
    # its Clay along the wall is silent while it is switched off.
    lap_u = np.asarray(source.u, dtype=np.float64)
    climbed = source.provenance.layer_index + lap_u
    source_scale, source_flow_scale = _lap_depth(source, source, pattern.settings, climbed)
    target_scale, target_flow_scale = _lap_depth(target, source, pattern.settings, climbed)
    # Each extra weave's own Wave depth and Clay along the wall, blended from
    # one ring to the next as Weave 1's are.
    outline_u = _outline_blend(lap_u) if hold_source_outline else lap_u
    extra_scales = tuple(
        (
            _lap_depth(source, source, lap.weave.settings, climbed),
            _lap_depth(target, source, lap.weave.settings, climbed),
        )
        for lap in extra_laps
    )
    extra_samples = _extra_samples_by_point(
        extra_laps,
        lap_u,
        tuple(
            (1.0 - outline_u) * from_ring[0] + outline_u * to_ring[0]
            for from_ring, to_ring in extra_scales
        ),
        # A weave whose Clay along the wall is neutral keeps exact ones, so
        # its clay is the track alone, as it was before the setting was its own.
        tuple(
            (1.0 - outline_u) * from_ring[1] + outline_u * to_ring[1]
            if has_wall_clay(lap.weave)
            else np.ones(len(lap_u), dtype=np.float64)
            for lap, (from_ring, to_ring) in zip(extra_laps, extra_scales, strict=True)
        ),
    )
    sharpened = _lap_sharpened(pattern, extra_laps)
    shaped = _shaped_lap(pattern.settings, source, phase_start, lap_u, wave_count, climb)
    phases = phase_start + lap_u * (wave_count + climb) if shaped is None else shaped
    waves = evaluate_wave(pattern, phases)
    clay = evaluate_curve(pattern.extrusion, phases + pattern.settings.extrusion_phase_offset)
    fade = effect_fade_scale(pattern.settings, climbed, fade_layer_count or source.layer_count)
    bases = (1.0 - outline_u[:, None]) * source.points + outline_u[:, None] * target.points
    normals = _lap_normals(source, target, outline_u)
    points: list[ZBlendPoint] = []
    for index, u_value in enumerate(source.u):
        u = float(u_value)
        wall_u = float(outline_u[index])
        base = bases[index]
        normal = normals[index]
        z = source.z + u * (target.z - source.z)
        if index == 0:
            z = source.z
        elif index == source.sample_count:
            base = target.points[-1]
            z = target.z
        nominal_z = z
        if profile_shape is None:
            profile_z_scale = 0.0
        elif top_follow:
            strength = (
                pattern.settings.profile_top_accent if pattern.settings.profile_blend else 1.0
            )
            profile_z_scale = (
                profile_blend_progress(
                    nominal_z,
                    bottom_z,
                    profile_top_z,
                    pattern.settings,
                )
                * strength
                * top_follow_scale
            )
        else:
            profile_z_scale = profile_amplitude_scale(
                nominal_z,
                bottom_z,
                profile_top_z,
                pattern.settings,
            )
        profile_z_offset = (
            0.0 if profile_shape is None else profile_z_scale * float(profile_shape[index])
        )
        z += profile_z_offset
        points.append(
            _pattern_point(
                base,
                normal,
                z,
                source_layer=source.provenance.layer_index,
                target_layer=target.provenance.layer_index,
                layer_coordinate=(float(source.provenance.layer_index + source_layer_offset) + u),
                revolution_u=u,
                wave_count=wave_count,
                phase=float(phases[index]),
                wave_value=float(waves[index]),
                clay=float(clay[index]),
                amplitude_scale=(1.0 - wall_u) * source_scale[index] + wall_u * target_scale[index],
                profile_scale=profile_amplitude_scale(
                    nominal_z,
                    bottom_z,
                    top_z,
                    pattern.settings,
                ),
                curvature_flow_scale=(
                    (1.0 - wall_u) * source_flow_scale[index] + wall_u * target_flow_scale[index]
                ),
                is_level_rim=is_level_rim,
                is_crown=False,
                pattern=pattern,
                profile_z_offset=profile_z_offset,
                pattern_scale=_pattern_transition_scale(
                    u,
                    previous_pattern_active,
                    pattern_active,
                )
                * float(fade[index]),
                tip_scale=(1.0 - wall_u) * source.tip_scale + wall_u * target.tip_scale,
                extras=extra_samples[index],
                keep_push=sharpened,
            )
        )
    return tuple(points)


def _level_rim_revolution(
    top: Ring,
    pattern: Pattern,
    *,
    wave_count: int,
    phase_start: float,
    source_layer_offset: int,
    bottom_z: float,
    top_z: float,
    profile_shape: np.ndarray | None,
    pattern_active: bool,
    previous_pattern_active: bool,
    extra_laps: tuple[_ExtraLap, ...] = (),
    fade_layer_count: int = 0,
) -> tuple[ZBlendPoint, ...]:
    # Weave 1 as it prints, as on every lap below it.
    rim_u = np.asarray(top.u, dtype=np.float64)
    climbed = top.provenance.layer_index + rim_u
    form_scale, form_flow_scale = _lap_depth(top, top, pattern.settings, climbed)
    climb = _lap_climb(top, None, pattern.settings, top.provenance.layer_index)
    extra_fades: list[np.ndarray] = []
    extra_lobes: list[np.ndarray] = []
    for lap in extra_laps:
        depth, lobes = _lap_depth(top, top, lap.weave.settings, climbed)
        fade = depth * (1.0 - rim_u)
        # Every weave fades out together over the last lap, to nothing at its end.
        fade[top.sample_count] = 0.0
        extra_fades.append(fade)
        # Its Clay along the wall stays its own over the rim, as Weave 1's does.
        extra_lobes.append(np.asarray(lobes, dtype=np.float64))
    extra_samples = _extra_samples_by_point(
        extra_laps, rim_u, tuple(extra_fades), tuple(extra_lobes)
    )
    sharpened = _lap_sharpened(pattern, extra_laps)
    shaped = _shaped_lap(pattern.settings, top, phase_start, rim_u, wave_count, climb, rim=True)
    phases = phase_start + rim_u * (wave_count + climb) if shaped is None else shaped
    waves = evaluate_wave(pattern, phases)
    clay = evaluate_curve(pattern.extrusion, phases + pattern.settings.extrusion_phase_offset)
    fade = effect_fade_scale(pattern.settings, climbed, fade_layer_count or top.layer_count)
    normals = _lap_normals(top, top, rim_u)
    points: list[ZBlendPoint] = []
    layer = top.provenance.layer_index
    for index, u_value in enumerate(top.u):
        u = float(u_value)
        base = top.points[index]
        normal = normals[index]
        amplitude_scale = float(form_scale[index]) * (1.0 - u)
        profile_z_offset = (
            0.0
            if profile_shape is None
            else profile_amplitude_scale(top.z, bottom_z, top_z, pattern.settings)
            * float(profile_shape[index])
            * (1.0 - u)
        )
        if index == top.sample_count:
            base = top.points[0]
            amplitude_scale = 0.0
            profile_z_offset = 0.0
        points.append(
            _pattern_point(
                base,
                normal,
                top.z + profile_z_offset,
                source_layer=layer,
                target_layer=layer,
                layer_coordinate=float(layer + source_layer_offset) + u,
                revolution_u=u,
                wave_count=wave_count,
                phase=float(phases[index]),
                wave_value=float(waves[index]),
                clay=float(clay[index]),
                amplitude_scale=amplitude_scale,
                profile_scale=profile_amplitude_scale(
                    top.z,
                    bottom_z,
                    top_z,
                    pattern.settings,
                ),
                curvature_flow_scale=float(form_flow_scale[index]),
                is_level_rim=True,
                is_crown=False,
                pattern=pattern,
                profile_z_offset=profile_z_offset,
                pattern_scale=_pattern_transition_scale(
                    u,
                    previous_pattern_active,
                    pattern_active,
                )
                * float(fade[index]),
                tip_scale=top.tip_scale,
                extras=extra_samples[index],
                keep_push=sharpened,
            )
        )
    final = points[-1]
    points[-1] = ZBlendPoint(
        x=float(top.points[0, 0]),
        y=float(top.points[0, 1]),
        z=top.z,
        source_layer_index=final.source_layer_index,
        target_layer_index=final.target_layer_index,
        layer_coordinate=final.layer_coordinate,
        revolution_u=1.0,
        wave_count=final.wave_count,
        wave_phase=final.wave_phase,
        extrusion_phase=final.extrusion_phase,
        wave_value=final.wave_value,
        extrusion_multiplier=final.extrusion_multiplier,
        amplitude_scale=0.0,
        curvature_flow_scale=final.curvature_flow_scale,
        is_level_rim=True,
        is_crown=False,
        profile_z_offset=0.0,
        pattern_scale=final.pattern_scale,
        extra_weaves=tuple(replace(extra, amplitude_scale=0.0) for extra in final.extra_weaves),
        unheld_extrusion_multiplier=final.unheld_extrusion_multiplier,
        weave_one_extrusion_multiplier=final.weave_one_extrusion_multiplier,
        extra_flow_delta=final.extra_flow_delta,
        push=final.push,
    )
    return tuple(points)


def _shaped_lap(
    settings: WeaveSettings,
    ring: Ring,
    phase_start: float,
    u: np.ndarray,
    wave_count: int,
    climb: float,
    *,
    rim: bool = False,
) -> np.ndarray | None:
    """A leaned or stretched weave's phase at every sample of one lap; None otherwise.

    Stretch runs the count's part of the lap at the stretched rate from the
    part's own start, and Lean is taken on the whole phase last
    (:func:`clayline.wave.lap_phases`, requested 2026-12-10).  None for every
    other weave, which takes today's own arithmetic, a sample at a time.
    """

    if not shapes_phase(settings):
        return None
    if ring.wall is None and settings.rotate_design and settings.rotate_deg:
        layer = ring.provenance.layer_index + ring.source_layer_start
        phases = design_phase(ring, settings, u, layer if rim else layer + u)
        # Carry the accumulated whole turns. If the next ring is a different
        # size, distribute its change of registration over this lap.
        phases += phase_start - phases[0]
        end = phase_start + (wave_count + climb)
        phases += u * (end - phases[-1])
        phases[0], phases[-1] = phase_start, end
    else:
        phases = lap_phases(
            settings, phase_start, u, wave_count, climb, offset=phase_offset(ring, settings)
        )
    return lean_phase(settings, phases) if settings.wave_lean != 0.0 else phases


def _lap_end(settings: WeaveSettings, phase_start: float, wave_count: int, climb: float) -> float:
    """Where a leaned or stretched weave's lap ends, before Lean: the next lap's start."""

    return phase_start + (wave_count + climb)


def _lap_sharpened(pattern: Pattern, extra_laps: tuple[_ExtraLap, ...]) -> bool:
    """Whether any weave on this lap is sharpened, so its corners are laid."""

    return pattern.settings.wave_sharp != 0.0 or any(
        lap.weave.settings.wave_sharp != 0.0 for lap in extra_laps
    )


def _with_sharp_corners(path: ZBlendPath, pattern: Pattern) -> ZBlendPath:
    """The spiral with a sharpened weave's corners laid as points of their own.

    A lap is sampled where its rings are, wherever the wave's points fall, so
    a corner between two samples would be cut by the straight stretch joining
    them (Sharpness, requested 2026-12-10).  Each lap's corners are found as a
    layered ring's are (:func:`clayline.wave.sharp_corner_points`), from every
    sharpened weave's phase and push along the lap as laid, and each goes in
    between its two samples, every other fact read that far along.  Only a lap
    whose points kept their push (:func:`_lap_sharpened`) is read, so a path
    with no sharpened weave is returned as it is.
    """

    weave_one, extras = printed_weaves(pattern)
    revolutions: list[ZBlendRevolution] = []
    changed = False
    for revolution in path.revolutions:
        points = revolution.points
        if len(points) < 2 or any(point.push is None for point in points):
            revolutions.append(revolution)
            continue
        xy = np.asarray([(point.x, point.y) for point in points], dtype=np.float64)
        pushes = np.asarray([point.push for point in points], dtype=np.float64)
        sharpened = []
        if weave_one.settings.wave_sharp != 0.0:
            sharpened.append(
                (
                    weave_one,
                    np.asarray([point.wave_phase for point in points], dtype=np.float64),
                    weave_one.settings.amplitude
                    * np.asarray([point.amplitude_scale for point in points], dtype=np.float64),
                )
            )
        for position, view in enumerate(extras):
            if view.settings.wave_sharp == 0.0:
                continue
            sharpened.append(
                (
                    view,
                    np.asarray(
                        [point.extra_weaves[position].wave_phase for point in points],
                        dtype=np.float64,
                    ),
                    view.settings.amplitude
                    * np.asarray(
                        [point.extra_weaves[position].amplitude_scale for point in points],
                        dtype=np.float64,
                    ),
                )
            )
        corners = sharp_corner_points(xy, pushes, sharpened) if sharpened else ()
        if not corners:
            revolutions.append(revolution)
            continue
        by_stretch: dict[int, list[tuple[float, float, float]]] = {}
        for stretch, along, x, y in corners:
            by_stretch.setdefault(stretch, []).append((along, x, y))
        laid: list[ZBlendPoint] = [points[0]]
        for stretch in range(len(points) - 1):
            start, end = points[stretch], points[stretch + 1]
            for along, x, y in by_stretch.get(stretch, ()):
                laid.append(
                    _corner_point(
                        start, end, along, x, y, weave_one, extras, points=points, stretch=stretch
                    )
                )
            laid.append(end)
        revolutions.append(replace(revolution, points=tuple(laid)))
        changed = True
    if not changed:
        return path
    return replace(path, revolutions=tuple(revolutions))


def _corner_point(
    start: ZBlendPoint,
    end: ZBlendPoint,
    along: float,
    x: float,
    y: float,
    weave_one: Pattern,
    extras: tuple[Pattern, ...],
    *,
    points: tuple[ZBlendPoint, ...] | None = None,
    stretch: int = 0,
) -> ZBlendPoint:
    """A corner ``along`` the stretch from ``start`` to ``end``, laid at (x, y).

    A leaned or stretched weave's phase there is read as the corner was found
    (:func:`clayline.wave.shaped_phase_between`), not straight between the
    two samples, so the corner keeps its wave's own value (requested
    2026-12-10).
    """

    def at(first: float, last: float) -> float:
        return first + along * (last - first)

    def phase_at(view: Pattern, phases: Callable[[ZBlendPoint], float]) -> float:
        if points is None or not shapes_phase(view.settings):
            return at(phases(start), phases(end))
        laid = np.asarray([phases(point) for point in points], dtype=np.float64)
        return float(shaped_phase_between(laid, stretch, along))

    wave_phase = phase_at(weave_one, lambda point: point.wave_phase)
    offset_one = start.extrusion_phase - start.wave_phase
    records = tuple(
        replace(
            last,
            wave_phase=(
                extra_phase := phase_at(
                    view, lambda point, i=index: point.extra_weaves[i].wave_phase
                )
            ),
            extrusion_phase=(
                at(first.extrusion_phase, last.extrusion_phase)
                if points is None or not shapes_phase(view.settings)
                else extra_phase + (first.extrusion_phase - first.wave_phase)
            ),
            wave_value=float(evaluate_wave(view, extra_phase)),
            amplitude_scale=at(first.amplitude_scale, last.amplitude_scale),
            pattern_scale=at(first.pattern_scale, last.pattern_scale),
            curvature_flow_scale=at(first.curvature_flow_scale, last.curvature_flow_scale),
        )
        for index, (first, last, view) in enumerate(
            zip(start.extra_weaves, end.extra_weaves, extras, strict=True)
        )
    )
    return replace(
        end,
        x=x,
        y=y,
        z=at(start.z, end.z),
        layer_coordinate=at(start.layer_coordinate, end.layer_coordinate),
        revolution_u=at(start.revolution_u, end.revolution_u),
        wave_phase=wave_phase,
        extrusion_phase=(
            at(start.extrusion_phase, end.extrusion_phase)
            if points is None or not shapes_phase(weave_one.settings)
            else wave_phase + offset_one
        ),
        wave_value=float(evaluate_wave(weave_one, wave_phase)),
        extrusion_multiplier=at(start.extrusion_multiplier, end.extrusion_multiplier),
        amplitude_scale=at(start.amplitude_scale, end.amplitude_scale),
        curvature_flow_scale=at(start.curvature_flow_scale, end.curvature_flow_scale),
        thickness_flow_scale=at(start.thickness_flow_scale, end.thickness_flow_scale),
        profile_z_offset=at(start.profile_z_offset, end.profile_z_offset),
        pattern_scale=at(start.pattern_scale, end.pattern_scale),
        extra_weaves=records,
        image_displacement=at(start.image_displacement, end.image_displacement),
        image_flow_delta=at(start.image_flow_delta, end.image_flow_delta),
        push=(
            None
            if start.push is None or end.push is None
            else (at(start.push[0], end.push[0]), at(start.push[1], end.push[1]))
        ),
    )


def _top_silhouette_height_field(
    sliced: SlicedForm,
    rim: Ring,
    first_layer_index: int,
) -> np.ndarray:
    """Project suffix outer samples to the nearest reference-ring arc coordinate.

    A crown-region island is genuine solid material whether or not its
    cross-section happened to close into a loop: an organic top tapering to
    a point routinely slices as an *open* contour right before it vanishes.
    Height projection only needs the material's location, not a printable
    loop, so open islands are projected the same as closed ones -- only
    real holes (nested inside another island) are excluded.
    """

    unique_u = np.asarray(rim.u[:-1], dtype=np.float64)
    top = np.full(rim.sample_count, rim.z, dtype=np.float64)
    for layer in sliced.layers[first_layer_index:]:
        for island in layer.rings:
            if island.is_hole:
                continue
            sample_points = island.points[:-1] if island.closed else island.points
            for point in sample_points:
                projected_u = _nearest_ring_u(rim, point)
                distance_u = np.abs(unique_u - projected_u)
                distance_u = np.minimum(distance_u, 1.0 - distance_u)
                index = int(np.argmin(distance_u))
                top[index] = max(top[index], layer.z)
    return top


def profile_silhouette_shapes(
    sliced: SlicedForm,
    pattern: Pattern,
) -> tuple[dict[object, np.ndarray], bool]:
    """Return one slope-safe silhouette shape per closed ring.

    Legacy profile blend keeps its established zero-mean, seam-normalized
    field. Split-top following instead keeps the physical valley datum so the
    supporting wall never dives below its continuous rim. Both return values
    before the vertical blend envelope; top-follow also removes artist accent
    before returning so its caller applies that strength exactly once.
    """

    closed_rings = tuple(
        ring for layer in sliced.layers for ring in layer.rings if ring.closed and not ring.is_hole
    )
    crown_layer_index = _crown_split_layer_index(sliced)
    top_follow = (
        crown_layer_index is not None
        and pattern.settings.z_blend
        and pattern.settings.follow_top_edge
    )
    if not (pattern.settings.profile_blend or top_follow) or not closed_rings:
        return (
            {
                ring.provenance: np.zeros(len(ring.points), dtype=np.float64)
                for ring in closed_rings
            },
            False,
        )
    if crown_layer_index is not None and crown_layer_index > 0:
        reference = sliced.layers[crown_layer_index - 1].rings[0]
        first_layer_index = crown_layer_index
    else:
        reference = closed_rings[-1]
        first_layer_index = reference.provenance.layer_index
    raw_top = _top_silhouette_height_field(
        sliced,
        reference,
        first_layer_index,
    )
    if top_follow:
        accent = pattern.settings.profile_top_accent if pattern.settings.profile_blend else 1.0
        # Preserve the silhouette's physical valley datum. A zero-mean rewrite
        # lowers valleys below the actual continuous rim and makes the wall
        # dive through material that is already present.
        raw_shape = np.maximum(raw_top - reference.z, 0.0)
        if accent <= 1e-12:
            shape = np.zeros_like(raw_shape)
            clamped = False
        else:
            accented_shape = raw_shape * accent
            slope_max = (
                SLOPE_MAX_RATIO
                * pattern.settings.top_follow_slope_multiplier
                * sliced.layer_height
                / sliced.bead_width
            )
            limited = _cyclic_slope_clamp(
                accented_shape,
                reference,
                slope_max=slope_max,
                floor=0.0,
                pin_seam=False,
            )
            clamped = not np.allclose(accented_shape, limited, atol=1e-9, rtol=0.0)
            shape = limited / accent
    else:
        # Preserve the pre-recovery profile-blend bytes and semantics: zero
        # mean, slope-clamped after a nonnegative shift, then seam-normalized
        # without changing the field's sum.
        accent = pattern.settings.profile_top_accent
        raw_shape = raw_top - float(np.mean(raw_top))
        if accent <= 1e-12:
            shape = np.zeros_like(raw_shape)
            clamped = False
        else:
            accented_shape = raw_shape * accent
            shifted = accented_shape - float(np.min(accented_shape))
            slope_max = SLOPE_MAX_RATIO * sliced.layer_height / sliced.bead_width
            limited = _cyclic_slope_clamp(
                shifted,
                reference,
                slope_max=slope_max,
                floor=0.0,
                pin_seam=False,
            )
            limited_shape = limited - float(np.mean(limited))
            clamped = not np.allclose(
                accented_shape,
                limited_shape,
                atol=1e-9,
                rtol=0.0,
            )
            shape = limited_shape / accent
        if len(shape) > 1:
            seam_value = float(shape[0])
            shape[0] = 0.0
            shape[1:] += seam_value / (len(shape) - 1)
    reference_u = np.asarray(reference.u, dtype=np.float64)
    closed_shape = np.concatenate((shape, shape[:1]))
    shapes: dict[object, np.ndarray] = {}
    for ring in closed_rings:
        interpolated = np.interp(ring.u, reference_u, closed_shape)
        interpolated[-1] = interpolated[0]
        shapes[ring.provenance] = interpolated
    return shapes, clamped


def _nearest_ring_u(rim: Ring, point: np.ndarray) -> float:
    """Return normalized arc u of the nearest XY location on a closed rim."""

    starts = rim.points[:-1]
    vectors = rim.points[1:] - starts
    lengths_squared = np.einsum("ij,ij->i", vectors, vectors)
    offsets = point - starts
    fractions = np.divide(
        np.einsum("ij,ij->i", offsets, vectors),
        lengths_squared,
        out=np.zeros_like(lengths_squared),
        where=lengths_squared > 1e-18,
    )
    fractions = np.clip(fractions, 0.0, 1.0)
    projections = starts + fractions[:, None] * vectors
    distances_squared = np.einsum("ij,ij->i", point - projections, point - projections)
    segment = int(np.argmin(distances_squared))
    return float(rim.u[segment] + fractions[segment] * (rim.u[segment + 1] - rim.u[segment]))


def _cyclic_slope_clamp(
    heights: np.ndarray,
    rim: Ring,
    *,
    slope_max: float,
    floor: float,
    pin_seam: bool,
) -> np.ndarray:
    """Lower a cyclic field until every edge obeys ``abs(dz/ds)``."""

    values = np.maximum(np.asarray(heights, dtype=np.float64), floor).copy()
    if len(values) != rim.sample_count:
        raise ValueError("crown height field must have one value per unique rim sample")
    distances = np.linalg.norm(rim.points[1:] - rim.points[:-1], axis=1)
    if not np.isfinite(distances).all() or np.any(distances <= 0.0):
        raise ZBlendGeometryError("The continuous rim has a zero-length crown segment.")
    if pin_seam:
        values[0] = floor
    # Repeated bidirectional edge relaxation computes the greatest field no
    # steeper than the physical limit while never inventing height.  A cycle
    # has at most N-1 edges in its shortest path, so N passes converge.
    for _ in range(len(values)):
        changed = False
        for left in range(len(values)):
            right = (left + 1) % len(values)
            rise = slope_max * float(distances[left])
            right_cap = values[left] + rise
            if values[right] > right_cap:
                values[right] = right_cap
                changed = True
            left_cap = values[right] + rise
            if values[left] > left_cap:
                values[left] = left_cap
                changed = True
        if pin_seam:
            values[0] = floor
        if not changed:
            break
    return values


def _pattern_point(
    base: np.ndarray,
    normal: np.ndarray,
    z: float,
    *,
    source_layer: int,
    target_layer: int,
    layer_coordinate: float,
    revolution_u: float,
    wave_count: int,
    phase: float,
    wave_value: float,
    clay: float,
    amplitude_scale: float,
    profile_scale: float,
    curvature_flow_scale: float,
    is_level_rim: bool,
    is_crown: bool,
    pattern: Pattern,
    profile_z_offset: float = 0.0,
    pattern_scale: float = 1.0,
    tip_scale: float = 1.0,
    extras: tuple[_ExtraSample, ...] = (),
    keep_push: bool = False,
) -> ZBlendPoint:
    """One sample of the whole wall.

    ``pattern`` is Weave 1 as it prints.  ``extras`` gives each printed extra
    weave's sample here, read a lap at a time (:func:`_extra_lap_samples`).
    ``keep_push`` records ``normal`` on the point, for a lap whose corners
    are laid (Sharpness, requested 2026-12-10).
    """

    pattern_scale *= tip_scale
    amplitude_scale *= profile_scale
    displacement = pattern.settings.amplitude * amplitude_scale * pattern_scale * wave_value
    extra_weaves: tuple[ZBlendExtraWeave, ...] = ()
    extra_flow = 0.0
    tracked = False
    if extras:
        # Every weave pushes along the same normal, so the pushes add first,
        # in the weaves' own order, and the sum moves the point once.
        records: list[ZBlendExtraWeave] = []
        for (
            extra_amplitude,
            extra_phase,
            extra_extrusion_phase,
            extra_value,
            extra_amplitude_scale,
            extra_pattern_scale,
            extra_clay,
            extra_lobes,
        ) in extras:
            extra_pattern_scale *= tip_scale
            extra_amplitude_scale *= profile_scale
            displacement += (
                extra_amplitude * extra_amplitude_scale * extra_pattern_scale * extra_value
            )
            if extra_clay is not None:
                # A weave that shapes no clay adds exactly nothing, so only a
                # weave with a track or Clay along the wall of its own is
                # summed, in Weave 1's form, and only then is the total held.
                tracked = True
                extra_flow += extra_pattern_scale * (extra_clay * extra_lobes - 1.0)
            records.append(
                ZBlendExtraWeave(
                    wave_phase=extra_phase,
                    extrusion_phase=extra_extrusion_phase,
                    wave_value=extra_value,
                    amplitude_scale=extra_amplitude_scale * extra_pattern_scale,
                    pattern_scale=extra_pattern_scale,
                    curvature_flow_scale=extra_lobes,
                )
            )
        extra_weaves = tuple(records)
    xy = base + displacement * normal
    extrusion_phase = phase + pattern.settings.extrusion_phase_offset
    extrusion_multiplier = 1.0 + pattern_scale * (clay * curvature_flow_scale - 1.0)
    unheld_extrusion_multiplier = extrusion_multiplier + extra_flow
    weave_one_extrusion_multiplier = extrusion_multiplier
    if tracked:
        extrusion_multiplier = held_flow(extrusion_multiplier, extra_flow)
    return ZBlendPoint(
        x=float(xy[0]),
        y=float(xy[1]),
        z=float(z),
        source_layer_index=source_layer,
        target_layer_index=target_layer,
        layer_coordinate=layer_coordinate,
        revolution_u=revolution_u,
        wave_count=wave_count,
        wave_phase=phase,
        extrusion_phase=extrusion_phase,
        wave_value=wave_value,
        extrusion_multiplier=extrusion_multiplier,
        amplitude_scale=amplitude_scale * pattern_scale,
        curvature_flow_scale=curvature_flow_scale,
        is_level_rim=is_level_rim,
        is_crown=is_crown,
        profile_z_offset=profile_z_offset,
        pattern_scale=pattern_scale,
        extra_weaves=extra_weaves,
        unheld_extrusion_multiplier=unheld_extrusion_multiplier if pattern.images else None,
        weave_one_extrusion_multiplier=weave_one_extrusion_multiplier if pattern.images else None,
        extra_flow_delta=extra_flow if pattern.images else 0.0,
        push=(float(normal[0]), float(normal[1])) if keep_push else None,
    )


def _pattern_transition_scale(u: float, previous_active: bool, active: bool) -> float:
    """Keep a vase path continuous while changing its per-revolution rhythm.

    Discrete layers switch exactly. A continuous vase revolution eases across
    the first five percent of its seam so there is no teleport between the
    preceding plain/patterned endpoint and the new line.
    """

    start = 1.0 if previous_active else 0.0
    end = 1.0 if active else 0.0
    if start == end or u >= 0.05:
        return end
    progress = max(0.0, min(1.0, u / 0.05))
    smooth = progress * progress * (3.0 - 2.0 * progress)
    return start + (end - start) * smooth


def _lap_normals(source: Ring, target: Ring, blend: np.ndarray) -> np.ndarray:
    """Interpolate and validate one lap in bulk, reporting the first bad sample."""
    u = blend[:, None]
    blended = (1.0 - u) * source.outward_normals + u * target.outward_normals
    lengths = np.linalg.norm(blended, axis=1)
    invalid = ~np.isfinite(lengths) | (lengths <= 1e-12)
    if invalid.any():
        source_layer = source.provenance.layer_index
        sample_index = int(invalid.argmax())
        raise ZBlendGeometryError(
            f"Layers {source_layer}\N{EN DASH}{source_layer + 1} have opposing normals "
            f"at ring sample {sample_index}; reslice the form before enabling Z-blend."
        )
    return blended / lengths[:, None]


def _lap_climb(source: Ring, target: Ring | None, settings: WeaveSettings, layer: float) -> float:
    """How many waves one weave gains over a lap from ``source`` up to ``target``.

    Twist alone on an unturned weave, the number it always was.  A turned
    weave (Rotate, requested 2026-12-07) also gains what its height up the
    pot gains between the two rings (:func:`clayline.wave.turned_phase`), so
    every lap starts where the layered print lays its layer.  The level rim
    climbs to no ring and gains Twist alone.  Only the difference counts, so
    ``layer`` (which only a ring with no surface heights reads) needs only be
    the same count for both rings, one layer apart.
    """

    if source.wall is None and settings.rotate_design and settings.rotate_deg:
        if target is None:
            return 0.0
        at = source.provenance.layer_index + source.source_layer_start
        return float(
            design_phase(target, settings, 0.0, at + 1) - design_phase(source, settings, 0.0, at)
        )
    if settings.twirl_mode is not None:
        # Twirl's gain over the lap, counted up the whole form as the layered
        # print counts it (requested 2026-12-10).
        climbed = float(source.provenance.layer_index + source.source_layer_start)
        return _turned_climb(source, target, settings, layer) + lap_twirl(source, settings, climbed)
    return _turned_climb(source, target, settings, layer)


def _turned_climb(
    source: Ring, target: Ring | None, settings: WeaveSettings, layer: float
) -> float:
    if settings.rotate_deg == 0.0 or target is None:
        return settings.twist
    return (
        settings.twist
        + turned_phase(target, settings, layer + 1.0)
        - turned_phase(source, settings, layer)
    )


def _closed_wave_count(ring: Ring, settings: WeaveSettings) -> int:
    if ring.wall is not None:
        # Only a wall tile's plain spiral is wound here: a tile whose Weaves or
        # Images show winds it with them silenced, and its face is laid after
        # (_with_wall_face).  So no point or clay depends on this count: it
        # only fills the lap's records.
        return _wall_stand_in_count(ring, settings)
    # Held or the ring's own: with Keep the same number of waves off this is
    # ring_wave_count(ring, settings.wavelength), the count every lap had.
    result = settings_wave_count(ring, settings)
    if not isinstance(result, int):
        raise AssertionError("z-blend eligibility must guarantee a closed ring")
    return result


def _wall_stand_in_count(ring: Ring, settings: WeaveSettings) -> int:
    """The whole count that stands in on one lap of a plain wall tile.

    A wall tile's own count is how many waves fit up its face, which need not
    be whole.  Every weave on a tile's spiral as it is wound here lays nothing
    (a tile whose Weaves or Images show is wound with them silenced, and its
    face laid after by :func:`_with_wall_face`, at the wall's own phase), so
    the waves' phase it sets moves no point and changes no clay: its wave is
    flat or has no depth, and its clay track and Clay along the wall are
    plain.  The nearest whole count, by the half-up
    rule a closed ring's count is fitted by, keeps the lap's records and the
    page's "waves" label next to what the tile shows printed in layers.
    """

    return max(1, math.floor(float(settings_wave_count(ring, settings)) + 0.5))


def _layer_span_text(sliced: SlicedForm, first: int, last: int) -> str:
    public_first = sliced.source_layer_start + first + 1
    public_last = sliced.source_layer_start + last + 1
    if public_first == public_last:
        return f"Layer {public_first}"
    return f"Layers {public_first}\N{EN DASH}{public_last}"


def _assert_continuous_boundary(
    previous: ZBlendPoint, following: ZBlendPoint, *, in_space: bool = True
) -> None:
    """Refuse a seam between two turns that is not one continuous point.

    ``in_space=False`` is the step up after a level base turn: the two points
    stand a layer apart, so only the weave is held to be continuous there.
    """

    placed = (
        (
            (previous.x, following.x, "X"),
            (previous.y, following.y, "Y"),
            (previous.z, following.z, "Z"),
        )
        if in_space
        else ()
    )
    values = (
        *placed,
        (previous.wave_phase, following.wave_phase, "wave phase"),
        (previous.extrusion_phase, following.extrusion_phase, "extrusion phase"),
        (previous.wave_value, following.wave_value, "wave value"),
        (previous.extrusion_multiplier, following.extrusion_multiplier, "extrusion multiplier"),
        (previous.amplitude_scale, following.amplitude_scale, "amplitude scale"),
        (previous.profile_z_offset, following.profile_z_offset, "profile Z offset"),
    )
    for left, right, label in values:
        if left != right:
            raise ZBlendGeometryError(
                f"z-blend {label} is discontinuous at nominal layer {following.source_layer_index}"
            )
    if not previous.extra_weaves and not following.extra_weaves:
        return
    if len(previous.extra_weaves) != len(following.extra_weaves):
        raise ZBlendGeometryError(
            "z-blend extra weaves are discontinuous at nominal layer "
            f"{following.source_layer_index}"
        )
    # Numbered among the weaves that print, Weave 1 first.
    for number, (before, after) in enumerate(
        zip(previous.extra_weaves, following.extra_weaves, strict=True), start=2
    ):
        extra_values = (
            (before.wave_phase, after.wave_phase, "wave phase"),
            (before.extrusion_phase, after.extrusion_phase, "extrusion phase"),
            (before.wave_value, after.wave_value, "wave value"),
            (before.amplitude_scale, after.amplitude_scale, "amplitude scale"),
            (before.pattern_scale, after.pattern_scale, "pattern scale"),
        )
        for left, right, label in extra_values:
            if left != right:
                raise ZBlendGeometryError(
                    f"z-blend weave {number} {label} is discontinuous at nominal layer "
                    f"{following.source_layer_index}"
                )


__all__ = [
    "TopFollowPlan",
    "VaseFloor",
    "ZBlendExtraWeave",
    "ZBlendGeometryError",
    "ZBlendPath",
    "ZBlendPoint",
    "ZBlendRevolution",
    "build_zblend_path",
    "floor_line_xy",
    "level_turn_xy",
    "profile_silhouette_shapes",
    "top_follow_rounding_slope",
    "vase_floor",
    "zblend_disabled_hint",
]
