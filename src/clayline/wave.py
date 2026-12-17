"""Deterministic periodic curves and local-normal modulation for Weave mode.

The functions in this module are deliberately independent of emission.  They
turn the frozen M10 ``Pattern`` and ``Ring`` values into reproducible Stage-B
geometry without mutating either input.
"""

from __future__ import annotations

import bisect
import hashlib
import json
import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import ArrayLike, NDArray

from clayline.weave_models import (
    _WALL_LAYER_TIE,
    DEFAULT_NOZZLE_CLEARANCE_MM,
    MAX_EXTRA_WEAVES,
    TOO_MANY_EXTRA_WEAVES,
    CurvePoint,
    ExtraWeave,
    Pattern,
    Ring,
    SeamPolicy,
    WallFace,
    WeaveSettings,
)

FloatArray = NDArray[np.float64]

_INTERPOLATION = "monotone_cubic_periodic"
_PATTERN_VERSIONS = frozenset({1, 2, 3, 4})
_PATTERN_SCHEMA = "clayline.weave-pattern"
_TOP_LEVEL_KEYS = {
    "schema",
    "version",
    "name",
    "seed",
    "interpolation",
    "wave",
    "extrusion",
    "settings",
}
# Weaves 2 and 3 ride in one optional top-level key, so a one-weave pattern
# is the file 0.8.3 wrote and 0.8.3 refuses a file it cannot print whole.
_OPTIONAL_TOP_LEVEL_KEYS = {"extra_weaves", "images"}
_SETTINGS_KEYS_V1 = {
    "amplitude",
    "wavelength",
    "twist",
    "extrusion_phase_offset",
    "z_blend",
    "level_rim",
    "bottom_layers",
    "seam",
    "pinned_seam_angle",
    "overlap_fraction",
}
_SETTINGS_KEYS_V2 = _SETTINGS_KEYS_V1 | {"follow_lobes", "follow_coves"}
_SETTINGS_KEYS_V3 = _SETTINGS_KEYS_V2 | {"flow_lobes", "flow_coves"}
_SETTINGS_KEYS_V4 = _SETTINGS_KEYS_V3 | {
    "profile_blend",
    "profile_flat_mm",
    "profile_top_accent",
    "profile_blend_curve",
    "profile_custom_low",
    "profile_custom_high",
}
_OPTIONAL_SETTINGS_KEYS = {
    "fade_in_layers",
    "fade_out_layers",
    "bottom_alternate",
    "wavelength_follows_nozzle",
    "follow_top_edge",
    "top_follow_slope_multiplier",
    "layer_skip_enabled",
    "layer_skip_start",
    "layer_skip_on",
    "layer_skip_off",
    "layer_skip_end",
    "interior",
    "solid_pattern",
    "infill_pattern",
    "infill_spacing_beads",
    "infill_angle_deg",
    "infill_base_layers",
    "infill_cap_layers",
    "infill_ramp_layers",
    "stack_pieces",
    "nozzle_clearance_mm",
    "wave_on",
    "hold_wave_count",
    # Rotate (requested 2026-12-07): written only when the weave is turned.
    "rotate_deg",
    "rotate_design",
    "band_spacing_mm",
    # Sharpness (requested 2026-12-10): written only above 0.
    "wave_sharp",
    # Lean (requested 2026-12-10): written only when not 0.
    "wave_lean",
    # Stretch (requested 2026-12-10): all three or none.
    "stretch_mode",
    "stretch_ratio",
    "stretch_repeats",
    # Swell (requested 2026-12-10): all four or none.
    "swell_mode",
    "swell_axis",
    "swell_amount",
    "swell_repeats",
    # Twirl (requested 2026-12-10): all three or none.
    "twirl_mode",
    "twirl_amount",
    "twirl_repeats",
    # Written from 0.13.1 to 0.13.4, when how a bottom is laid was a switch.
    # It is how every bottom is laid now (Pete asked, 2026-11-11), so a file
    # that carries the key opens and the key is ignored; nothing writes it.
    "bottom_outward",
}
# One extra weave: only what a weave owns, never a whole-wall key.  Its Skip
# layers group is all five keys or none.  Its Clay along the wall
# (flow_lobes, flow_coves) is its own since 2026-10-18 and, like its other
# optional keys, is written only when set, so an extra weave saved before
# keeps its bytes.
_EXTRA_WEAVE_KEYS = {"name", "seed", "wave", "extrusion", "settings"}
_EXTRA_WEAVE_SETTINGS_KEYS = {
    "amplitude",
    "wavelength",
    "twist",
    "extrusion_phase_offset",
    "follow_lobes",
    "follow_coves",
}
_EXTRA_WEAVE_SKIP_KEYS = {
    "layer_skip_enabled",
    "layer_skip_start",
    "layer_skip_on",
    "layer_skip_off",
    "layer_skip_end",
}
_OPTIONAL_EXTRA_WEAVE_SETTINGS_KEYS = _EXTRA_WEAVE_SKIP_KEYS | {
    "fade_in_layers",
    "fade_out_layers",
    "flow_lobes",
    "flow_coves",
    "wavelength_follows_nozzle",
    "wave_on",
    "hold_wave_count",
    "rotate_deg",
    "rotate_design",
    "band_spacing_mm",
    "wave_sharp",
    "wave_lean",
    "stretch_mode",
    "stretch_ratio",
    "stretch_repeats",
    "swell_mode",
    "swell_axis",
    "swell_amount",
    "swell_repeats",
    "twirl_mode",
    "twirl_amount",
    "twirl_repeats",
}
_STRETCH_KEYS = ("stretch_mode", "stretch_ratio", "stretch_repeats")
_SWELL_KEYS = ("swell_mode", "swell_axis", "swell_amount", "swell_repeats")
_TWIRL_KEYS = ("twirl_mode", "twirl_amount", "twirl_repeats")
_CURVE_KEYS = {"u", "value"}
# Clay held by the extra weaves (2026-10-18, multi-weave plan §2): their swell
# or thinning adds to Weave 1's flow, and only then is the total held inside a
# quarter to three times a plain coil.  The hold never pulls Weave 1's own flow
# back inside those bounds; it widens to take it.
FLOW_HOLD_LOW = 0.25
FLOW_HOLD_HIGH = 3.0
_SILENT_WAVE = (CurvePoint(0.0, 0.0), CurvePoint(0.5, 0.0))
_PLAIN_TRACK = (CurvePoint(0.0, 1.0), CurvePoint(0.5, 1.0))
_PRESET_NAMES = (
    "flat",
    "sine",
    "triangle",
    "sawtooth",
    "rounded-square",
    "pulse",
    # Four more shapes (requested 2026-12-10); Scallop, Steps and Double were
    # the planner's suggestions.
    "square",
    "scallop",
    "steps",
    "double",
    "noise",
)
# The Sharpness each shape was drawn for (requested 2026-12-10): Square and
# Steps run straight between their points; Scallop's single point at each
# crease turns a corner while its many points keep the bumps round.  Every
# other shape is smooth and writes no Sharpness.  The page's
# WAVE_PRESET_SHARPNESS holds the same.
_PRESET_SHARPNESS = {"square": 1.0, "scallop": 1.0, "steps": 1.0}


@dataclass(frozen=True, slots=True)
class ModulatedRing:
    """One ring after waveform displacement, with reusable phase facts.

    Every phase, count and scale field is Weave 1's own.  ``points`` is the
    whole wall, every weave summed, and with extra weaves
    ``extrusion_multiplier`` is the whole wall's clay at each point, held.
    The ``extra_*`` tuples carry each printed extra weave's own facts in
    :func:`printed_weaves` order, and are empty with one weave;
    ``extra_curvature_flow_scales`` is each one's own Clay along the wall.
    ``clay_held`` names which way the hold took effect on this ring, if it did,
    and ``clay_held_by`` names, for each of those ways, the printed extra
    weaves whose own clay pushed that way where the hold took effect, each as
    (:func:`printed_weaves` position, its track pushed that way, its own Clay
    along the wall pushed that way).
    """

    points: FloatArray
    wave_phase: FloatArray
    wave_count: int | float
    wave_values: FloatArray
    extrusion_phase: FloatArray
    extrusion_multiplier: FloatArray
    amplitude_scale: FloatArray
    curvature_flow_scale: FloatArray
    extra_wave_phases: tuple[FloatArray, ...] = ()
    extra_wave_counts: tuple[int | float, ...] = ()
    extra_extrusion_phases: tuple[FloatArray, ...] = ()
    extra_amplitude_scales: tuple[FloatArray, ...] = ()
    extra_pattern_scales: tuple[float, ...] = ()
    extra_curvature_flow_scales: tuple[FloatArray, ...] = ()
    clay_held: tuple[str, ...] = ()
    clay_held_by: tuple[tuple[str, tuple[tuple[int, bool, bool], ...]], ...] = ()
    pattern_scale: float = 1.0
    image_flow_delta: FloatArray | None = None
    image_displacement: FloatArray | None = None
    # Where a sharpened weave turns a corner between two of the ring's samples
    # (:func:`sharp_corner_points`): each is (the sample the stretch starts
    # at, how far along it, x, y).  Empty unless a printed weave is sharpened.
    corner_points: tuple[tuple[int, float, float, float], ...] = ()

    def __post_init__(self) -> None:
        arrays = (
            _readonly_array(self.points, columns=2, label="points"),
            _readonly_vector(self.wave_phase, label="wave_phase"),
            _readonly_vector(self.wave_values, label="wave_values"),
            _readonly_vector(self.extrusion_phase, label="extrusion_phase"),
            _readonly_vector(self.extrusion_multiplier, label="extrusion_multiplier"),
            _readonly_vector(self.amplitude_scale, label="amplitude_scale"),
            _readonly_vector(self.curvature_flow_scale, label="curvature_flow_scale"),
        )
        if any(len(array) != len(arrays[0]) for array in arrays[1:]):
            raise ValueError("modulated ring arrays must have equal lengths")
        object.__setattr__(self, "points", arrays[0])
        object.__setattr__(self, "wave_phase", arrays[1])
        object.__setattr__(self, "wave_values", arrays[2])
        object.__setattr__(self, "extrusion_phase", arrays[3])
        object.__setattr__(self, "extrusion_multiplier", arrays[4])
        object.__setattr__(self, "amplitude_scale", arrays[5])
        object.__setattr__(self, "curvature_flow_scale", arrays[6])
        for name in ("image_flow_delta", "image_displacement"):
            vector = getattr(self, name)
            if vector is not None:
                vector = _readonly_vector(vector, label=name)
                if len(vector) != len(arrays[0]):
                    raise ValueError("image fields must match ring samples")
                object.__setattr__(self, name, vector)
        if not self.extra_wave_phases and not self.extra_pattern_scales:
            return
        extras = len(self.extra_wave_phases)
        if any(
            len(values) != extras
            for values in (
                self.extra_wave_counts,
                self.extra_extrusion_phases,
                self.extra_amplitude_scales,
                self.extra_pattern_scales,
                self.extra_curvature_flow_scales,
            )
        ):
            raise ValueError("a modulated ring needs every fact for each extra weave")
        for name in (
            "extra_wave_phases",
            "extra_extrusion_phases",
            "extra_amplitude_scales",
            "extra_curvature_flow_scales",
        ):
            vectors = tuple(_readonly_vector(vector, label=name) for vector in getattr(self, name))
            if any(len(vector) != len(arrays[0]) for vector in vectors):
                raise ValueError("modulated ring arrays must have equal lengths")
            object.__setattr__(self, name, vectors)
        object.__setattr__(
            self, "extra_pattern_scales", tuple(float(scale) for scale in self.extra_pattern_scales)
        )


@dataclass(frozen=True, slots=True)
class _Segment:
    x0: float
    h: float
    a: float
    b: float
    c: float
    d: float

    def value(self, x: FloatArray) -> FloatArray:
        t = (x - self.x0) / self.h
        return ((self.d * t + self.c) * t + self.b) * t + self.a

    def integral_between(self, start: float, end: float) -> float:
        t0 = (start - self.x0) / self.h
        t1 = (end - self.x0) / self.h
        return self.h * (
            self.a * (t1 - t0)
            + self.b * (t1**2 - t0**2) / 2.0
            + self.c * (t1**3 - t0**3) / 3.0
            + self.d * (t1**4 - t0**4) / 4.0
        )

    def integrals_between(self, start: float, ends: FloatArray) -> FloatArray:
        """:meth:`integral_between` from one start to many ends, bit for bit.

        The same operations in the same order, element by element.  Python's
        ``t**2`` calls the C library's pow, while numpy's ``**`` squares by a
        multiply, which can differ in the last bit; ``np.float_power`` calls
        pow for every power, as the scalar does.
        """

        t0 = (start - self.x0) / self.h
        t1 = (ends - self.x0) / self.h
        return self.h * (
            self.a * (t1 - t0)
            + self.b * (np.float_power(t1, 2.0) - t0**2) / 2.0
            + self.c * (np.float_power(t1, 3.0) - t0**3) / 3.0
            + self.d * (np.float_power(t1, 4.0) - t0**4) / 4.0
        )


@dataclass(frozen=True, slots=True)
class _PeriodicCurve:
    nodes: tuple[float, ...]
    segments: tuple[_Segment, ...]
    period_integral: float

    def evaluate(self, phase: ArrayLike) -> FloatArray:
        values = np.asarray(phase, dtype=np.float64)
        if values.ndim == 0:
            # Scalar hot path. _blend_revolution evaluates one phase per
            # toolpath point — ~192k scalar calls per pineapple settle. The
            # vectorized body below runs np.any once PER SEGMENT per point
            # (1.7M np.any calls, ~10 s of a 13.5 s settle; profiled
            # 2026-07-23). A direct bisect + one cubic evaluation removes all
            # of that numpy per-call overhead while producing the identical
            # IEEE-754 double result (segment.value is the same arithmetic on
            # the same wrapped sample), so goldens stay byte-identical.
            x = float(values)
            if not math.isfinite(x):
                raise ValueError("curve phase must be finite")
            wrapped_scalar = x % 1.0
            index = bisect.bisect_right(self.nodes, wrapped_scalar) - 1
            if index < 0:
                index = len(self.segments) - 1
            sample = wrapped_scalar
            if index == len(self.segments) - 1 and wrapped_scalar < self.nodes[0]:
                sample = wrapped_scalar + 1.0
            return self.segments[index].value(sample)
        if not np.isfinite(values).all():
            raise ValueError("curve phase must be finite")
        wrapped = np.remainder(values, 1.0)
        result = np.empty_like(wrapped, dtype=np.float64)
        indices = np.searchsorted(self.nodes, wrapped, side="right") - 1
        indices = np.where(indices < 0, len(self.segments) - 1, indices)
        for index, segment in enumerate(self.segments):
            mask = indices == index
            if np.any(mask):
                sample = wrapped[mask]
                if index == len(self.segments) - 1:
                    sample = np.where(sample < self.nodes[0], sample + 1.0, sample)
                result[mask] = segment.value(sample)
        return result

    def primitive(self, phase: float) -> float:
        cycle = math.floor(phase)
        wrapped = phase - cycle
        total = cycle * self.period_integral
        if wrapped == 0.0:
            return total

        cursor = 0.0
        for segment in _segments_over_unit_interval(self):
            start = max(cursor, segment.x0)
            end = min(wrapped, segment.x0 + segment.h)
            if end > start:
                total += segment.integral_between(start, end)
            cursor = max(cursor, segment.x0 + segment.h)
            if cursor >= wrapped:
                break
        return total

    def primitives(self, phases: FloatArray) -> FloatArray:
        """:meth:`primitive` at many phases, the same bits at each one.

        The pieces are walked in the same order and each phase adds the same
        pieces in that order.  The scalar's early ``break`` only skips pieces
        that start at or after the wrapped phase, which add nothing here.
        """

        # math.floor never returns -0.0; adding 0.0 clears it from np.floor.
        cycles = np.floor(phases) + 0.0
        wrapped = phases - cycles
        totals = cycles * self.period_integral
        cursor = 0.0
        for segment in _segments_over_unit_interval(self):
            start = max(cursor, segment.x0)
            ends = np.minimum(wrapped, segment.x0 + segment.h)
            inside = ends > start
            if np.any(inside):
                totals[inside] += segment.integrals_between(start, ends[inside])
            cursor = max(cursor, segment.x0 + segment.h)
        return totals


def evaluate_curve(
    points: tuple[CurvePoint, ...], phase: ArrayLike, *, sharp: float = 0.0
) -> float | FloatArray:
    """Evaluate a periodic shape-preserving C1 cubic at scalar/vector phases.

    ``sharp`` above 0 bends it toward straight lines between its points
    (:func:`_curve`); only a weave's wave is ever sharpened, never its clay
    track, so a wave is read through :func:`evaluate_wave`.
    """

    scalar = np.asarray(phase).ndim == 0
    curve = _curve(tuple(points)) if sharp == 0.0 else _curve(tuple(points), float(sharp))
    result = curve.evaluate(phase)
    return float(result) if scalar else result


def evaluate_wave(weave: Pattern, phase: ArrayLike) -> float | FloatArray:
    """One weave's wave at scalar/vector phases, as it prints.

    ``weave`` is a single weave (a :func:`printed_weaves` or
    :meth:`Pattern.weave_views` view, or a pattern of one weave): its wave is
    read at that weave's own Sharpness (requested 2026-12-10).  Every reader
    of a weave's wave goes through here, so none is left on the smooth curve.
    """

    return evaluate_curve(weave.wave, phase, sharp=weave.settings.wave_sharp)


def average_curve(points: tuple[CurvePoint, ...], start_phase: float, end_phase: float) -> float:
    """Return the exact piecewise-cubic average over an unwrapped phase interval."""

    if not math.isfinite(start_phase) or not math.isfinite(end_phase):
        raise ValueError("curve interval phases must be finite")
    if all(point.value == points[0].value for point in points[1:]):
        return points[0].value
    if start_phase == end_phase:
        return float(evaluate_curve(points, start_phase))
    curve = _curve(tuple(points))
    integral = curve.primitive(end_phase) - curve.primitive(start_phase)
    return integral / (end_phase - start_phase)


def average_curve_spans(
    points: tuple[CurvePoint, ...], start_phases: ArrayLike, end_phases: ArrayLike
) -> FloatArray:
    """:func:`average_curve` over many intervals at once, the same value for each.

    Used for the extra weaves' clay tracks, a whole ring or spiral at a time
    (multi-weave plan §5); Weave 1 keeps its one-interval-at-a-time average.
    """

    starts = np.asarray(start_phases, dtype=np.float64)
    ends = np.asarray(end_phases, dtype=np.float64)
    if starts.shape != ends.shape or starts.ndim != 1:
        raise ValueError("curve intervals need matching one-dimensional start and end phases")
    if not np.isfinite(starts).all() or not np.isfinite(ends).all():
        raise ValueError("curve interval phases must be finite")
    if all(point.value == points[0].value for point in points[1:]):
        return np.full(len(starts), float(points[0].value), dtype=np.float64)
    curve = _curve(tuple(points))
    integrals = curve.primitives(ends) - curve.primitives(starts)
    same = starts == ends
    widths = np.where(same, 1.0, ends - starts)
    averages = integrals / widths
    if np.any(same):
        averages[same] = curve.evaluate(starts[same])
    return averages


def ring_wave_count(ring: Ring, wavelength: float) -> int | float:
    """Resolve closed whole waves or an open ring's literal fractional cycles.

    Closed loops use half-up rounding, never Python's ties-to-even rule.  Open
    paths do not need to close, so their physical length divided by wavelength
    is returned without rounding.
    """

    if not math.isfinite(wavelength) or wavelength <= 0.0:
        raise ValueError("wavelength must be finite and positive")
    cycles = ring.circumference / wavelength
    if ring.closed:
        return max(1, math.floor(cycles + 0.5))
    return cycles


def turned_wave_count(length: float, settings: WeaveSettings, *, closed: bool) -> int | float:
    """The waves a weave turned by Rotate puts round a pot's ring of ``length``.

    Rotate (requested 2026-12-07) leans a weave's crests from upright by its
    turn and keeps its wavelength measured across them, so going round a ring
    meets ``length * cos(turn) / wavelength`` waves.  A closed ring takes the
    whole count nearest that, its size rounded half up as an unturned count
    is, so the seam closes; it may be 0 (crests run level round the pot at a
    quarter turn) or below 0 (past a quarter turn the waves run the other way
    round).  An open ring keeps its literal cycles.
    """

    wavelength = settings.wavelength
    if not math.isfinite(wavelength) or wavelength <= 0.0:
        raise ValueError("wavelength must be finite and positive")
    cycles = length * math.cos(math.radians(settings.rotate_deg)) / wavelength
    if not closed:
        return cycles
    whole = math.floor(abs(cycles) + 0.5)
    return -whole if cycles < 0.0 else whole


def unheld_wave_count(ring: Ring, settings: WeaveSettings) -> int | float:
    """The count one weave puts round ``ring`` with Keep the same number of waves off.

    Exactly ``ring_wave_count(ring, settings.wavelength)`` for an unturned
    weave; a weave turned by Rotate counts by :func:`turned_wave_count`.
    """

    if settings.band_spacing_mm is not None and ring.wall is None:
        return 0
    if settings.rotate_deg == 0.0:
        return ring_wave_count(ring, settings.wavelength)
    if settings.rotate_design and ring.wall is None:
        return _design_frame(ring, settings, held=False).count()
    return turned_wave_count(ring.circumference, settings, closed=ring.closed)


def _waves_up_the_pot(ring: Ring, settings: WeaveSettings) -> float | None:
    """Waves a turned weave meets per millimetre up a pot, or None when unturned.

    None as well on a wall tile's ring, whose turn is laid on the wall's own
    face (:func:`ring_phase`, :func:`wall_turned_height`).
    """

    if settings.rotate_deg == 0.0 or ring.wall is not None:
        return None
    wavelength = settings.wavelength
    if not math.isfinite(wavelength) or wavelength <= 0.0:
        raise ValueError("wavelength must be finite and positive")
    return math.sin(math.radians(settings.rotate_deg)) / wavelength


def _height_up_the_surface(ring: Ring, layer: float) -> float:
    """How far up the pot's surface ``ring`` sits, measured up the wall itself.

    The slicer records it at every sample (``Ring.surface_height_mm``), which
    a range print keeps where it was; this is its mean round the ring.  A
    ring with none recorded counts its layers at the height it was sliced at,
    and a ring made by hand knows neither and is refused a turn.
    """

    heights = ring.surface_height_mm
    if heights is not None:
        return float(np.mean(heights[:-1] if ring.closed else heights))
    if ring.layer_mm <= 0.0:
        raise ValueError("a turned weave needs the layer height its pot is sliced at")
    return layer * ring.layer_mm


def turned_phase(ring: Ring, settings: WeaveSettings, layer: float) -> float:
    """Where a turned weave's waves stand on ``ring``, from how far up the pot it sits.

    Rotate (requested 2026-12-07) leans a weave's crests from upright by its
    turn and keeps its wavelength measured across them, so climbing the pot's
    wall meets ``sin(turn) / wavelength`` waves to the millimetre, measured
    up the wall itself, so a flared bowl leans its crests as far as an upright
    tumbler; a positive turn leans their tops to the left as the pot is faced,
    counter-clockwise.  0.0 for an unturned weave, and on a wall tile's ring.
    """

    slope = _waves_up_the_pot(ring, settings)
    if slope is None:
        return 0.0
    return _height_up_the_surface(ring, layer) * slope


def weave_climb(ring: Ring, settings: WeaveSettings, layer: float | None = None) -> float:
    """How many waves one weave gains over one lap of the spiral from ``ring`` up.

    Twist alone on an unturned weave, the very number it always was.  A
    turned weave also gains its turn's climb over the rise to the ring above
    (``Ring.rise_mm``, measured up the wall; :func:`turned_phase`).  Twist is
    something else: it slides each layer's waves round by its own amount
    whatever the wavelength, which leans the crests and closes them up across
    the lean; a turn keeps them a wavelength apart across it.
    """

    if settings.twirl_mode is not None:
        # Twirl's gain over this lap, from ``layer`` up (requested 2026-12-10).
        if layer is None:
            raise ValueError("a twirled weave climbs by its layer")
        return _plain_climb(ring, settings) + lap_twirl(ring, settings, layer)
    return _plain_climb(ring, settings)


def _plain_climb(ring: Ring, settings: WeaveSettings) -> float:
    slope = _waves_up_the_pot(ring, settings)
    if slope is None:
        return settings.twist
    if ring.surface_height_mm is not None:
        rise = ring.rise_mm
    elif ring.layer_mm > 0.0:
        rise = ring.layer_mm
    else:
        raise ValueError("a turned weave needs the layer height its pot is sliced at")
    return settings.twist + rise * slope


def twirl_share(settings: WeaveSettings, t: Any) -> Any:
    """Twirl's extra turn a layer, in cycles, at ``t`` from the bottom of the
    whole form (0) to its top (1): amount ``d`` times ``t`` (Linear), times
    ``ln(1 + 9t) / ln 10`` (Logarithmic) or times ``sin 2 pi R t`` (Cyclic).
    Requested 2026-12-10."""

    t = np.maximum(np.asarray(t, dtype=np.float64), 0.0)
    d = settings.twirl_amount
    if settings.twirl_mode == "linear":
        return d * t
    if settings.twirl_mode == "log":
        return d * np.log1p(9.0 * t) / math.log(10.0)
    if settings.twirl_mode == "cyclic":
        return d * np.sin(2.0 * math.pi * settings.twirl_repeats * t)
    raise ValueError("this weave does not twirl")


def _twirl_integral(settings: WeaveSettings, t: Any) -> Any:
    """:func:`twirl_share` summed from the bottom up to ``t``, exactly."""

    t = np.maximum(np.asarray(t, dtype=np.float64), 0.0)
    d = settings.twirl_amount
    if settings.twirl_mode == "linear":
        return d * t * t / 2.0
    if settings.twirl_mode == "log":
        grown = 1.0 + 9.0 * t
        return d * (grown * np.log(grown) - 9.0 * t) / (9.0 * math.log(10.0))
    if settings.twirl_mode == "cyclic":
        turns = 2.0 * math.pi * settings.twirl_repeats
        return d * (1.0 - np.cos(turns * t)) / turns
    raise ValueError("this weave does not twirl")


def twirl_mean(settings: WeaveSettings) -> float:
    """Twirl's extra turn a layer, in cycles, on average from the bottom of
    its run to the top: what it adds to Twist over the whole run, a layer at
    a time.  A Cyclic Twirl's whole swings add up to nothing."""

    return float(_twirl_integral(settings, 1.0))


def twirl_turns(settings: WeaveSettings, layer: Any, layers: float) -> Any:
    """How many waves Twirl has turned a weave by ``layer`` layers up a form
    of ``layers`` layers, a fraction of a layer where Vase mode's spiral is.

    The exact sum of each layer's extra turn from the bottom up
    (requested 2026-12-10): one function of the layer, so a Vase lap gains
    its difference across the lap and every lap starts where the layered
    print lays that layer.
    """

    count = max(float(layers), 1.0)
    value = count * _twirl_integral(settings, np.asarray(layer, dtype=np.float64) / count)
    return float(value) if np.ndim(value) == 0 else value


def twirl_layers(ring: Ring, wall: Any = None) -> float:
    """How many layers Twirl runs over: the whole form's (not the layers
    chosen to print), or, on a Tessellations wall, the layers across the
    face read (the whole wall, or one pattern cell)."""

    if wall is not None:
        layer = ring.layer_mm if ring.layer_mm > 0.0 else wall.layer_mm
        return wall.wall_w / layer if layer > 0.0 else 1.0
    return float(ring.source_layer_total or ring.layer_count or 1)


def layer_twist(ring: Ring, settings: WeaveSettings, layer: Any, wall: Any = None) -> Any:
    """Twist's turn at ``layer`` (layers across a wall's face when ``wall``),
    with Twirl's when it is set; otherwise ``layer * twist``, unchanged."""

    if settings.twirl_mode is None:
        return layer * settings.twist
    return layer * settings.twist + twirl_turns(settings, layer, twirl_layers(ring, wall))


def lap_twirl(ring: Ring, settings: WeaveSettings, layer: float, wall: Any = None) -> float:
    """What Twirl adds over one lap of the spiral from ``layer`` up."""

    layers = twirl_layers(ring, wall)
    return float(twirl_turns(settings, layer + 1.0, layers) - twirl_turns(settings, layer, layers))


def term_wall(wall: Any, marked: bool) -> Any:
    """The face a Weave or an Image reads on a wall tile: its pattern cell for
    one laid the same on every tile (requested 2026-12-09, WallFace.cell),
    otherwise the face itself, at its place on the wall.  None off a wall."""

    if marked and wall is not None and wall.cell is not None:
        return wall.cell
    return wall


def settings_wave_count(ring: Ring, settings: WeaveSettings) -> int | float:
    """The count one weave puts round ``ring``, held or the ring's own.

    With Keep the same number of waves off this is exactly
    ``ring_wave_count(ring, settings.wavelength)``.  On, a closed ring takes
    the count fitted, by the same half-up rule, at the widest ring of its part
    of the form (``Ring.hold_circumference``, recorded when the form is
    sliced), so the count never changes up that part.  Open rings keep their
    own fractional cycles either way.  A closed ring with no widest ring
    recorded was not made by slicing a form, and is refused rather than
    quietly left unheld.
    """

    if ring.wall is not None:
        # A wall tile's waves run up its face at the literal wavelength: nothing
        # has to close, and the count is only how many fit one tile.
        wavelength = settings.wavelength
        if not math.isfinite(wavelength) or wavelength <= 0.0:
            raise ValueError("wavelength must be finite and positive")
        if settings.rotate_deg == 0.0:
            return float(np.ptp(term_wall(ring.wall, settings.wall_cell).along_mm)) / wavelength
        # Turned by Rotate (requested 2026-12-07), one layer meets as many
        # waves as the turned weave's height changes along it, read where the
        # face lays it (ring_phase); the layer's own count only shifts that
        # height, so it is left out.
        wall = term_wall(ring.wall, settings.wall_cell)
        if settings.rotate_design:
            x, y = _wall_design_at(ring, wall, settings, ring.u)
            return float(np.ptp(y / wavelength + x * (settings.twist / wall.layer_mm)))
        across = wall.layer_offset if wall.layer_offset_each is None else wall.layer_offset_each
        return float(np.ptp(wall_turned_height(wall, across, settings.rotate_deg))) / wavelength
    if settings.band_spacing_mm is not None:
        return 0
    if not settings.hold_wave_count or not ring.closed:
        return unheld_wave_count(ring, settings)
    wavelength = settings.wavelength
    if not math.isfinite(wavelength) or wavelength <= 0.0:
        raise ValueError("wavelength must be finite and positive")
    if ring.hold_circumference is None:
        raise ValueError(
            "hold_wave_count needs a ring from a sliced form: this closed ring has no "
            "widest ring of its part recorded (hold_circumference is None)"
        )
    if settings.rotate_deg != 0.0:
        if settings.rotate_design:
            return _design_frame(ring, settings, held=True).count()
        # A turned weave holds the count it fits at the widest ring, turned.
        return turned_wave_count(ring.hold_circumference, settings, closed=True)
    return max(1, math.floor(ring.hold_circumference / wavelength + 0.5))


@dataclass(frozen=True, slots=True)
class _DesignFrame:
    """Inverse rotation on the unwrapped pot, in fractions of its width and height.

    A closed ring must gain a whole number of wave cycles from left to right.
    Fit that horizontal projection only, keeping the centre fixed. Each periodic
    variation has its own period, so its projection needs the same treatment.
    The vertical projection is unconstrained. See weave-surface.js for the swatch.
    """

    closed: bool
    layers: float
    aspect: float
    cosine: float
    sine: float
    waves: float
    shift: float
    mean_bend: float

    def fit(self, cycles: float) -> int | float:
        if not self.closed:
            return cycles
        whole = math.floor(abs(cycles) + 0.5)
        return -whole if cycles < 0 else whole

    def count(self) -> int | float:
        return self.fit(self.waves * self.cosine - self.shift * self.sine * self.aspect)

    def coordinate(self, dx: Any, dy: Any, around: bool, repeats: float) -> Any:
        along = self.cosine if around else -self.sine * self.aspect
        up = self.sine / self.aspect if around else self.cosine
        return 0.5 + dx * (self.fit(along * repeats) / repeats) + dy * up


def _design_frame(ring: Ring, settings: WeaveSettings, *, held: bool) -> _DesignFrame:
    length = ring.hold_circumference if held and ring.closed else ring.circumference
    if length is None:
        raise ValueError("a held weave needs the widest circumference of its form")
    if ring.layer_mm <= 0:
        raise ValueError("a turned weave needs the layer height its pot is sliced at")
    layers = twirl_layers(ring)
    angle = math.radians(settings.rotate_deg)
    waves = length / settings.wavelength
    if ring.closed:
        waves = max(1, math.floor(waves + 0.5))
    # Separate the net drift of a progressive bend from its periodic remainder.
    mean = twirl_mean(settings) if settings.twirl_mode in ("linear", "log") else 0.0
    return _DesignFrame(
        ring.closed,
        layers,
        length / (layers * ring.layer_mm),
        math.cos(angle),
        math.sin(angle),
        waves,
        layers * (settings.twist + mean),
        mean,
    )


def design_phase(ring: Ring, settings: WeaveSettings, u: Any, layer: Any) -> FloatArray:
    """Turn the complete pattern about its centre, before the final crest lean."""

    if settings.band_spacing_mm is not None:
        # Horizontal bands count millimetres up the pot. Keep the first active
        # layer anchored and spread Stretch over the active span, even when
        # printing a range. A vase lap supplies a fractional source layer.
        if ring.layer_mm <= 0:
            raise ValueError("horizontal bands need the layer height of the sliced form")
        start = settings.layer_skip_start if settings.layer_skip_enabled else 0
        distance = np.asarray(layer, dtype=np.float64) - start
        if settings.stretch_mode:
            end = settings.layer_skip_end if settings.layer_skip_enabled else 0
            span = max(1.0, twirl_layers(ring) - 1 - start - end)
            t = np.clip(distance / span, 0.0, 1.0)
            distance = distance + span * (stretch_fraction(settings, t) - t)
        # A flat ring needs one phase per sample, just like a climbing lap.
        phase = distance * (ring.layer_mm / settings.band_spacing_mm)
        return np.asarray(phase + np.zeros_like(u, dtype=np.float64))

    frame = _design_frame(ring, settings, held=settings.hold_wave_count)
    dx = np.asarray(u, dtype=np.float64) - phase_offset(ring, settings) - 0.5
    dy = np.asarray(layer, dtype=np.float64) / frame.layers - 0.5
    rise = frame.waves * frame.sine / frame.aspect + frame.shift * frame.cosine
    phase = 0.5 * (frame.waves + frame.shift) + dx * frame.count() + dy * rise
    if settings.stretch_mode:
        repeats = settings.stretch_repeats if settings.stretch_mode == "cyclic" else 1
        x = frame.coordinate(dx, dy, True, repeats)
        phase = phase + frame.waves * (stretch_turns(settings, x) - x)
    if settings.twirl_mode:
        repeats = settings.twirl_repeats if settings.twirl_mode == "cyclic" else 1
        y = frame.coordinate(dx, dy, False, repeats) % 1.0
        phase = phase + frame.layers * (_twirl_integral(settings, y) - frame.mean_bend * y)
    return np.asarray(phase, dtype=np.float64)


def design_swell(ring: Ring, settings: WeaveSettings, u: Any, layer: Any) -> FloatArray:
    """Depth bands follow the same turn as the ridges, including on a spiral."""

    frame = _design_frame(ring, settings, held=settings.hold_wave_count)
    dx = np.asarray(u, dtype=np.float64) - phase_offset(ring, settings) - 0.5
    dy = np.asarray(layer, dtype=np.float64) / frame.layers - 0.5
    around = settings.swell_axis == "round"
    if settings.swell_mode == "cyclic":
        at = frame.coordinate(dx, dy, around, settings.swell_repeats) % 1.0
    else:
        if ring.closed and around:
            raise ValueError(SWELL_SEAM_REFUSAL)
        # Mirror a gradual fade beyond either edge so it meets on a closed form.
        at = frame.coordinate(dx, dy, around, 0.5)
        if ring.closed:
            at = 1.0 - np.abs(at % 2.0 - 1.0)
    return swell_factor(settings, at)


def shapes_phase(settings: WeaveSettings) -> bool:
    """Whether a weave's phase is leaned or stretched (requested 2026-12-10).

    False for every weave saved before, which then takes today's arithmetic
    everywhere its phase is made.
    """

    return (
        settings.wave_lean != 0.0
        or settings.stretch_mode is not None
        or (settings.rotate_design and settings.rotate_deg != 0.0)
    )


def stretch_fraction(settings: WeaveSettings, t: Any) -> FloatArray:
    """How far through a layer's waves a stretched weave is at ``t`` of the way along.

    Stretch (requested 2026-12-10), ratio ``X``: Linear makes each wave longer
    than the one before by the same amount, Logarithmic by the same share,
    and Cyclic swells and narrows ``stretch_repeats`` times.  Each runs from 0
    at ``t = 0`` to 1 at ``t = 1`` and never back, so the layer keeps its whole
    count and Wavelength is the average.  Linear's and Logarithmic's last wave
    is ``X`` times the first; Cyclic's widest ``X`` times its narrowest.
    """

    t = np.asarray(t, dtype=np.float64)
    ratio = settings.stretch_ratio
    if settings.stretch_mode == "linear":
        return (np.sqrt(1.0 + (ratio * ratio - 1.0) * t) - 1.0) / (ratio - 1.0)
    if settings.stretch_mode == "log":
        return np.log1p((ratio - 1.0) * t) / math.log(ratio)
    if settings.stretch_mode == "cyclic":
        repeats = float(settings.stretch_repeats)
        share = (ratio - 1.0) / (ratio + 1.0)
        return t - share * np.sin(2.0 * math.pi * repeats * t) / (2.0 * math.pi * repeats)
    raise ValueError("this weave is not stretched")


def stretch_turns(settings: WeaveSettings, x: Any) -> FloatArray:
    """Waves passed by ``x`` layers' worth along, stretched: whole layers plus the rest.

    :func:`stretch_fraction` carried on past each whole layer, so it runs on
    without a break where the count starts again (a held weave's part start,
    or past a layer's end).
    """

    x = np.asarray(x, dtype=np.float64)
    whole = np.floor(x)
    return whole + stretch_fraction(settings, x - whole)


def stretch_rate(settings: WeaveSettings, t: Any) -> FloatArray:
    """How fast a stretched weave's waves pass at ``t`` (0 to 1), 1 being the average.

    The local wavelength is Wavelength divided by this.
    """

    t = np.asarray(t, dtype=np.float64)
    ratio = settings.stretch_ratio
    if settings.stretch_mode == "linear":
        return (ratio + 1.0) / (2.0 * np.sqrt(1.0 + (ratio * ratio - 1.0) * t))
    if settings.stretch_mode == "log":
        return (ratio - 1.0) / ((1.0 + (ratio - 1.0) * t) * math.log(ratio))
    if settings.stretch_mode == "cyclic":
        share = (ratio - 1.0) / (ratio + 1.0)
        return 1.0 - share * np.cos(2.0 * math.pi * float(settings.stretch_repeats) * t)
    raise ValueError("this weave is not stretched")


# The most Lean bends a wave: at 1 a crest sits 0.9 of the way to touching the
# trough beside it, so the phase never runs backwards.
LEAN_REACH = 0.9


def lean_phase(settings: WeaveSettings, phase: Any) -> FloatArray:
    """A leaned weave's phase: ``p + lean * 0.9 * sin(2 pi p) / 2 pi``.

    Lean (requested 2026-12-10, suggested in the plan) pushes each crest
    toward the front or the back of its own wave.  It is ``p`` at every whole
    number, so counts and seams are untouched.  Taken last, once everything
    else has made the phase, and read by the wave and the clay track alike.
    """

    phase = np.asarray(phase, dtype=np.float64)
    return phase + settings.wave_lean * LEAN_REACH * np.sin(2.0 * math.pi * phase) / (2.0 * math.pi)


def lean_rate(settings: WeaveSettings, phase: Any) -> FloatArray:
    """How fast a leaned weave's phase runs, against the phase it leans: never below 0.1."""

    phase = np.asarray(phase, dtype=np.float64)
    return 1.0 + settings.wave_lean * LEAN_REACH * np.cos(2.0 * math.pi * phase)


def lap_phases(
    settings: WeaveSettings,
    phase_start: float,
    u: Any,
    wave_count: int | float,
    climb: float,
    *,
    offset: float = 0.0,
) -> FloatArray:
    """One weave's phase over a lap of Vase mode's spiral, before Lean.

    Today's ``phase_start + u * (wave_count + climb)`` for a weave that is not
    stretched.  Stretched, only the count's part runs at the stretched rate,
    from the part's own start ``offset`` (Keep the same number of waves), and
    the climb stays plain: ``phase_start + count * (W(u - offset) - W(-offset))
    + u * climb``.  The lap ends exactly where the next starts.
    """

    u = np.asarray(u, dtype=np.float64)
    if settings.stretch_mode is None:
        return phase_start + u * (wave_count + climb)
    count = float(wave_count)
    phases = (
        phase_start
        + count * (stretch_turns(settings, u - offset) - stretch_turns(settings, -offset))
        + u * climb
    )
    if len(u) and u[-1] == 1.0:
        phases[-1] = phase_start + (wave_count + climb)
    return phases


def phase_offset(ring: Ring, settings: WeaveSettings) -> float:
    """Where on ``ring`` a held weave's count starts (``Ring.hold_u_offset``), else 0."""

    if not settings.hold_wave_count or not ring.closed or not ring.hold_u_offset:
        return 0.0
    return float(ring.hold_u_offset)


def held_phase_shift(ring: Ring, settings: WeaveSettings, wave_count: int | float) -> float:
    """How far back a held weave's phase sits on ``ring``, so its crests carry on.

    Every band of a sliced form starts its seams afresh, so where a part of
    the form carries on across a band break its ring's seam can land
    somewhere else round it.  A weave that keeps the same number of waves
    counts its ``wave_count`` waves from where the part's seam was below
    instead (``Ring.hold_u_offset``), which is the phase ``hold_u_offset *
    wave_count`` back, so its crests stand where they stood on the layer
    below.  0.0 with the switch off, on open rings, and on every ring of a
    part's first band, so nothing there changes.
    """

    if not settings.hold_wave_count or not ring.closed or not ring.hold_u_offset:
        return 0.0
    if settings.stretch_mode is not None:
        # A stretched held weave counts from the part's start at the stretched
        # rate, so the waves before that start are W(-offset) of a layer.
        return -float(wave_count) * float(stretch_turns(settings, -ring.hold_u_offset))
    return ring.hold_u_offset * float(wave_count)


def ring_phase(
    ring: Ring,
    settings: WeaveSettings,
    *,
    layer_coordinate: float | None = None,
    spiral: bool = False,
) -> FloatArray:
    """Return unwrapped waveform phase at every resampled ring point.

    ``spiral`` places the ring where vase mode's spiral really puts it, which
    gains a layer's twist on the way round (:func:`spiral_stand_ins`).
    """

    layer = float(ring.provenance.layer_index) if layer_coordinate is None else layer_coordinate
    if not math.isfinite(layer):
        raise ValueError("layer coordinate must be finite")
    if shapes_phase(settings):
        # Leaned or stretched (requested 2026-12-10): one helper makes it.
        return _readonly_vector(
            shaped_phase(ring, settings, ring.u, layer=layer, spiral=spiral), label="wave_phase"
        )
    # A weave laid the same on every tile of a wall reads its pattern cell.
    wall = term_wall(ring.wall, settings.wall_cell)
    if wall is not None:
        # On a wall tile the wave is read at the wall's own coordinates: so far
        # up the wall, and so many layers across it.  Neighbouring tiles then
        # carry one pattern, whichever tile a sample is on.
        wavelength = settings.wavelength
        if not math.isfinite(wavelength) or wavelength <= 0.0:
            raise ValueError("wavelength must be finite and positive")
        # A tile standing on its bottom or top edge has each sample at a
        # place across the wall of its own, and so its own layers across.
        offset = wall.layer_offset if wall.layer_offset_each is None else wall.layer_offset_each
        if settings.rotate_deg == 0.0:
            phase = wall.along_mm / wavelength + layer_twist(ring, settings, offset + layer, wall)
        else:
            across = offset + layer + (ring.u if spiral else 0.0)
            phase = wall_turned_height(
                wall, across, settings.rotate_deg
            ) / wavelength + layer_twist(ring, settings, offset + layer, wall)
        if spiral:
            if settings.twirl_mode is None:
                phase = phase + ring.u * settings.twist
            else:
                phase = phase + ring.u * (
                    settings.twist + lap_twirl(ring, settings, offset + layer, wall)
                )
        return _readonly_vector(phase, label="wave_phase")
    wave_count = settings_wave_count(ring, settings)
    if spiral:
        # Twist over the lap, and a turned weave's climb with it (weave_climb).
        climb = weave_climb(ring, settings, layer)
        phase = ring.u * (float(wave_count) + climb) + layer_twist(ring, settings, layer)
    else:
        phase = ring.u * float(wave_count) + layer_twist(ring, settings, layer)
    if settings.rotate_deg != 0.0:
        # A turned weave's waves stand where its height up the pot puts them.
        phase = phase + turned_phase(ring, settings, layer)
    # A held weave counts its waves from where its part's seam was below a
    # band break; the twist still runs from this ring's own seam, as the
    # spiral climbs from it.
    shift = held_phase_shift(ring, settings, wave_count)
    if shift:
        phase = phase - shift
    return _readonly_vector(phase, label="wave_phase")


def shaped_phase(
    ring: Ring,
    settings: WeaveSettings,
    u: Any,
    *,
    layer: float,
    spiral: bool = False,
    lean: bool = True,
) -> FloatArray:
    """A leaned or stretched weave's phase at ``u`` of the way round ``ring``.

    The one place such a phase is made (requested 2026-12-10); every reader
    asks here, at the ring's own samples or anywhere between.  Stretch takes
    the part that runs along the layer: on a pot the layer's whole count times
    :func:`stretch_turns` of the way round from where the count starts
    (``Ring.hold_u_offset`` with Keep the same number of waves on), Twist,
    the spiral's climb and a turned weave's height left plain; on a wall tile
    the height up the whole wall, or up the pattern cell for a weave laid the
    same on every tile.  Lean is taken last, on the whole phase; with
    ``lean`` False it is left for a caller that adds to the phase first.
    """

    u = np.asarray(u, dtype=np.float64)
    wavelength = settings.wavelength
    if not math.isfinite(wavelength) or wavelength <= 0.0:
        raise ValueError("wavelength must be finite and positive")
    wall = term_wall(ring.wall, settings.wall_cell)
    if wall is not None:
        if settings.rotate_design and settings.rotate_deg:
            x, y = _wall_design_at(ring, wall, settings, u)
            return wall_design_phase(
                settings, x, y, wall.wall_w, wall.wall_h, wall.layer_mm, lean=lean
            )
        same = u is ring.u

        def at(values: Any) -> FloatArray:
            return values if same else np.interp(u, ring.u, values)

        along = at(wall.along_mm)
        offset = wall.layer_offset if wall.layer_offset_each is None else at(wall.layer_offset_each)
        if settings.rotate_deg == 0.0:
            height = along
        else:
            across = offset + layer + (u if spiral else 0.0)
            height = _turned_height(wall, along, across, settings.rotate_deg)
        if settings.stretch_mode is None:
            run = height / wavelength
        else:
            run = (wall.wall_h / wavelength) * stretch_turns(settings, height / wall.wall_h)
        phase = run + layer_twist(ring, settings, offset + layer, wall)
        if spiral:
            if settings.twirl_mode is None:
                phase = phase + u * settings.twist
            else:
                phase = phase + u * (
                    settings.twist + lap_twirl(ring, settings, offset + layer, wall)
                )
    elif settings.rotate_design and settings.rotate_deg:
        phase = design_phase(ring, settings, u, layer + u if spiral else layer)
    else:
        count = float(settings_wave_count(ring, settings))
        start = phase_offset(ring, settings)
        if settings.stretch_mode is None:
            phase = u * count - start * count
        else:
            phase = count * stretch_turns(settings, u - start)
        if spiral:
            phase = phase + u * weave_climb(ring, settings, layer)
        phase = phase + layer_twist(ring, settings, layer)
        if settings.rotate_deg != 0.0:
            phase = phase + turned_phase(ring, settings, layer)
    if lean and settings.wave_lean != 0.0:
        phase = lean_phase(settings, phase)
    return np.asarray(phase, dtype=np.float64)


def shortest_wavelength(settings: WeaveSettings, *, wall: bool = False) -> float:
    """The shortest wave one weave makes, in millimetres.

    Wavelength for a weave neither leaned nor stretched.  A stretched weave's
    waves run from Wavelength over the fastest rate down, and Lean squeezes
    half of each wave into as little as a tenth of it (requested 2026-12-10),
    so every check that reads how fine a wave is reads this, never the
    average.
    """

    shortest = settings.wavelength if wall else settings.band_spacing_mm or settings.wavelength
    if settings.stretch_mode is not None:
        fine = np.linspace(0.0, 1.0, 2049)
        shortest = shortest / float(np.max(stretch_rate(settings, fine)))
    if settings.wave_lean != 0.0:
        shortest = shortest / (1.0 + abs(settings.wave_lean) * LEAN_REACH)
    return shortest


def longest_wavelength(settings: WeaveSettings) -> float:
    """The longest wave a stretched weave makes, in millimetres (Wavelength otherwise)."""

    average = settings.band_spacing_mm or settings.wavelength
    if settings.stretch_mode is None:
        return average
    fine = np.linspace(0.0, 1.0, 2049)
    return average / float(np.min(stretch_rate(settings, fine)))


def wall_design_xy(
    angle: float, across: Any, up: Any, width: float, height: float
) -> tuple[Any, Any]:
    """Read a wall sample in the weave's frame, turned about the wall or repeat cell centre."""

    radians = math.radians(angle)
    c, s = math.cos(radians), math.sin(radians)
    dx, dy = across - 0.5 * width, up - 0.5 * height
    return 0.5 * width + dx * c + dy * s, 0.5 * height + dy * c - dx * s


def _wall_design_at(ring: Ring, wall: WallFace, settings: WeaveSettings, u: Any) -> tuple[Any, Any]:
    if wall.layer_mm <= 0.0:
        raise ValueError("a turned weave needs the layer height its wall tile is laid at")
    up = wall.along_mm if u is ring.u else np.interp(u, ring.u, wall.along_mm)
    across = wall.across_each_mm
    if across is not None and u is not ring.u:
        across = np.interp(u, ring.u, across)
    return wall_design_xy(
        settings.rotate_deg,
        wall.across_mm if across is None else across,
        up,
        wall.wall_w,
        wall.wall_h,
    )


def wall_design_twirl(settings: WeaveSettings, layers: Any, count: float) -> Any:
    """The turned pattern can reach beyond either side of its original frame."""

    # Carry a whole run's gain through each repeated run. A cyclic bend
    # returns to zero, including where rotation reads left of zero.
    period = max(1.0, count)
    if settings.twirl_mode == "cyclic":
        return twirl_turns(settings, np.remainder(layers, period), period)
    whole, rest = np.divmod(layers, period)
    return twirl_turns(settings, rest, period) + whole * period * twirl_mean(settings)


def wall_design_phase(
    settings: WeaveSettings,
    x: Any,
    y: Any,
    width: float,
    height: float,
    layer_mm: float,
    *,
    lean: bool = True,
) -> FloatArray:
    """Phase in turned wall coordinates, shared by print, preview and depth bounds."""

    if settings.stretch_mode is None:
        run = y / settings.wavelength
    else:
        run = height / settings.wavelength * stretch_turns(settings, y / height)
    # The first printed coil is centred half a layer in, where Shift starts.
    layers = x / layer_mm - 0.5
    phase = run + layers * settings.twist
    if settings.twirl_mode is not None:
        phase = phase + wall_design_twirl(settings, layers, width / layer_mm)
    return lean_phase(settings, phase) if lean and settings.wave_lean else phase


def wall_design_swell(
    settings: WeaveSettings, x: Any, y: Any, width: float, height: float
) -> FloatArray:
    """A repeating depth variation continues through the corners of the turned design."""

    at = x / width if settings.swell_axis == "up" else y / height
    return swell_factor(settings, at % 1.0 if settings.swell_mode == "cyclic" else at)


def _turned_height(wall: WallFace, along: Any, layers_across: Any, rotate_deg: float) -> FloatArray:
    """:func:`wall_turned_height` at heights ``along`` up the wall."""

    if wall.layer_mm <= 0.0:
        raise ValueError("a turned weave needs the layer height its wall tile is laid at")
    turn = math.radians(rotate_deg)
    middle_across = 0.5 * wall.wall_w
    middle_up = 0.5 * wall.wall_h
    across = np.asarray(layers_across, dtype=np.float64) * wall.layer_mm
    return (
        middle_up
        + (np.asarray(along, dtype=np.float64) - middle_up) * math.cos(turn)
        - (across - middle_across) * math.sin(turn)
    )


def wall_turned_height(wall: WallFace, layers_across: Any, rotate_deg: float) -> FloatArray:
    """How far up a weave turned by ``rotate_deg`` each sample of a wall face sits.

    Rotate (requested 2026-12-07) turns the whole weave on the wall's face
    about the wall's middle.  An unturned weave's waves run up the wall, its
    crests level across it; turned, its crests lie at ``rotate_deg`` to level,
    rising to the right as the wall hangs for a positive turn, and its waves
    run square to them at the same wavelength.  This is the height a sample
    would have on the wall turned back by that much, which the weave reads as
    an unturned weave reads a sample's height.  Twist is something else: it
    slides each layer's wave along the layer, which leans the crests but
    closes them up.

    ``layers_across`` is each sample's place across the wall counted in
    layers from the wall's left edge, the very count a weave's Twist reads, so
    a turned weave lines up from tile to tile just as its Twist does.
    """

    if wall.layer_mm <= 0.0:
        raise ValueError("a turned weave needs the layer height its wall tile is laid at")
    turn = math.radians(rotate_deg)
    middle_across = 0.5 * wall.wall_w
    middle_up = 0.5 * wall.wall_h
    across = np.asarray(layers_across, dtype=np.float64) * wall.layer_mm
    return (
        middle_up
        + (wall.along_mm - middle_up) * math.cos(turn)
        - (across - middle_across) * math.sin(turn)
    )


def pattern_push(ring: Ring) -> FloatArray:
    """Where one unit of pattern moves each sample of ``ring``.

    Along the ring's own outward normals, for every ring but a wall tile's.
    On a wall tile it is straight out from the wall on the face, less down the
    tile's two edges and nowhere on its back (:class:`WallFace`).  Anything
    that lays a pattern's displacement on a ring reads the direction here, so
    a check never tests another wall than the one that prints.
    """

    return ring.outward_normals if ring.wall is None else ring.wall.push


def modulate_ring(
    ring: Ring,
    pattern: Pattern,
    *,
    layer_coordinate: float | None = None,
    profile_scale: float = 1.0,
    pattern_scale: float = 1.0,
    extra_pattern_scales: Sequence[float] | None = None,
    spiral: bool = False,
    include_corners: bool = True,
) -> ModulatedRing:
    """Displace a ring only along its supplied local in-plane normals.

    Every weave pushes along the ring's own outward normals and the pushes
    add, each weave at its own whole wave count, so the seam closes for every
    one.  ``pattern_scale`` is Weave 1's Skip-layers scale and
    ``extra_pattern_scales`` each printed extra weave's, in
    :func:`printed_weaves` order (None: every extra weave at full).
    ``spiral`` sets every weave at vase mode's spiral phase, for the stand-in
    rings its checks read (:func:`spiral_stand_ins`).
    A sampler that only reads the existing points can set ``include_corners``
    to False to skip finding the toolpath's extra points between them.
    """

    if not math.isfinite(profile_scale) or profile_scale < 0.0:
        raise ValueError("profile_scale must be finite and non-negative")
    if not math.isfinite(pattern_scale) or not 0.0 <= pattern_scale <= 1.0:
        raise ValueError("pattern_scale must be finite and in [0, 1]")
    weave_one, extras = printed_weaves(pattern)
    extra_scales = _extra_scales(extras, extra_pattern_scales)
    if ring.tip_scale != 1.0:
        pattern_scale *= ring.tip_scale
        extra_scales = tuple(scale * ring.tip_scale for scale in extra_scales)
    bands = wall_band_scale(ring, pattern.settings)
    extra_bands = tuple(wall_band_scale(ring, view.settings) for view in extras)
    if (
        bands is None
        and not pattern.settings.z_blend
        and (pattern.settings.fade_in_layers or pattern.settings.fade_out_layers)
    ):
        pattern_scale *= _ring_fade(ring, pattern.settings)
    extra_scales = tuple(
        scale * _ring_fade(ring, view.settings)
        if mask is None
        and not pattern.settings.z_blend
        and (view.settings.fade_in_layers or view.settings.fade_out_layers)
        else scale
        for view, scale, mask in zip(extras, extra_scales, extra_bands, strict=True)
    )
    phase = ring_phase(ring, pattern.settings, layer_coordinate=layer_coordinate, spiral=spiral)
    wave_values = np.asarray(evaluate_wave(weave_one, phase), dtype=np.float64)
    # Weave 1's Wave depth and Clay along the wall as it prints: switched off,
    # its Clay along the wall is silent (:func:`printed_weaves`).  On, these
    # are the pattern's own settings.
    amplitude_scale, curvature_flow_scale = ring_curvature_scales(ring, weave_one.settings)
    if bands is not None:
        amplitude_scale = amplitude_scale * bands
    # Every ring but a wall tile's moves along its own outward normals, the
    # very array it always did.
    normals = pattern_push(ring)
    if bands is None and not reads_depth(pattern.settings):
        # This is intentionally the pre-W13 arithmetic expression.  Existing
        # v1 patterns must retain bit-exact geometry and G-code.
        points = ring.points + (
            pattern.settings.amplitude
            * profile_scale
            * pattern_scale
            * wave_values[:, np.newaxis]
            * normals
        )
    else:
        points = ring.points + (
            pattern.settings.amplitude
            * profile_scale
            * pattern_scale
            * amplitude_scale[:, np.newaxis]
            * wave_values[:, np.newaxis]
            * normals
        )
    extra_phases: list[FloatArray] = []
    extra_amplitude_scales: list[FloatArray] = []
    extra_flow_scales: list[FloatArray] = []
    for view, scale, mask in zip(extras, extra_scales, extra_bands, strict=True):
        # Each extra weave rides the form's own normals, never Weave 1's
        # displaced wall, with its own count, twist, Wave depth and Clay
        # along the wall.
        extra_phase = ring_phase(
            ring, view.settings, layer_coordinate=layer_coordinate, spiral=spiral
        )
        extra_values = np.asarray(evaluate_wave(view, extra_phase), dtype=np.float64)
        extra_amplitude_scale, extra_flow_scale = ring_curvature_scales(ring, view.settings)
        if mask is not None:
            extra_amplitude_scale = extra_amplitude_scale * mask
        if mask is None and not reads_depth(view.settings):
            points += (
                view.settings.amplitude
                * profile_scale
                * scale
                * extra_values[:, np.newaxis]
                * normals
            )
        else:
            points += (
                view.settings.amplitude
                * profile_scale
                * scale
                * extra_amplitude_scale[:, np.newaxis]
                * extra_values[:, np.newaxis]
                * normals
            )
        extra_phases.append(extra_phase)
        extra_amplitude_scales.append(extra_amplitude_scale)
        extra_flow_scales.append(extra_flow_scale)
    image_displacement = image_flow_delta = None
    if pattern.images and not ring.is_hole:
        image_displacement, image_flow_delta = image_ring_fields(ring, pattern)
        if ring.tip_scale != 1.0:
            image_displacement = image_displacement * ring.tip_scale
            image_flow_delta = image_flow_delta * ring.tip_scale
        points += image_displacement[:, np.newaxis] * normals
    if ring.closed:
        # A whole wave count makes the values mathematically periodic.  Copying
        # the first coordinate removes any last-bit arithmetic drift too.
        points[-1] = points[0]
        wave_values[-1] = wave_values[0]
    corner_points: tuple[tuple[int, float, float, float], ...] = ()
    if include_corners and (
        weave_one.settings.wave_sharp != 0.0
        or any(view.settings.wave_sharp != 0.0 for view in extras)
    ):
        # Only a sharpened weave has corners to keep; a smooth job never gets here.
        sharpened = []
        if weave_one.settings.wave_sharp != 0.0:
            reach = pattern.settings.amplitude * profile_scale * pattern_scale
            if bands is not None or reads_depth(pattern.settings):
                reach = reach * amplitude_scale
            sharpened.append((weave_one, phase, reach))
        for view, scale, extra_phase, extra_amplitude_scale, mask in zip(
            extras, extra_scales, extra_phases, extra_amplitude_scales, extra_bands, strict=True
        ):
            if view.settings.wave_sharp == 0.0:
                continue
            reach = view.settings.amplitude * profile_scale * scale
            if mask is not None or reads_depth(view.settings):
                reach = reach * extra_amplitude_scale
            sharpened.append((view, extra_phase, reach))
        corner_points = sharp_corner_points(points, normals, sharpened)
    extrusion_phase = phase + pattern.settings.extrusion_phase_offset
    extrusion_multiplier = np.asarray(
        evaluate_curve(weave_one.extrusion, extrusion_phase), dtype=np.float64
    )
    if weave_one.settings.flow_lobes != 1.0 or weave_one.settings.flow_coves != 1.0:
        extrusion_multiplier *= curvature_flow_scale
    if bands is not None:
        extrusion_multiplier = 1.0 + pattern_scale * bands * (extrusion_multiplier - 1.0)
    elif pattern_scale != 1.0:
        extrusion_multiplier = 1.0 + pattern_scale * (extrusion_multiplier - 1.0)
    extra_extrusion_phases = tuple(
        extra_phase + view.settings.extrusion_phase_offset
        for view, extra_phase in zip(extras, extra_phases, strict=True)
    )
    clay_held: tuple[str, ...] = ()
    clay_held_by: tuple[tuple[str, tuple[tuple[int, bool, bool], ...]], ...] = ()
    tracked = tuple(index for index, view in enumerate(extras) if shapes_clay(view))
    weave_one_flow = extrusion_multiplier
    if tracked:
        # A flat clay track with neutral Clay along the wall adds exactly
        # nothing, so only a weave that shapes the clay is summed, and only
        # then is the total held.  Each weave's term has Weave 1's form: its
        # own track times its own Clay along the wall, gated by its own Skip
        # layers.
        extra_flow = np.zeros(len(extrusion_multiplier), dtype=np.float64)
        terms: list[tuple[int, FloatArray, FloatArray, FloatArray | None]] = []
        for index in tracked:
            clay = np.asarray(
                evaluate_curve(extras[index].extrusion, extra_extrusion_phases[index]),
                dtype=np.float64,
            )
            # For naming only, never summed: the swell or thinning the track
            # asks for, and what this weave's Clay along the wall does to it.
            scale = extra_scales[index]
            if extra_bands[index] is not None:
                scale = scale * extra_bands[index]
            track_part = scale * (clay - 1.0)
            wall_part: FloatArray | None = None
            if has_wall_clay(extras[index]):
                wall_part = scale * clay * (extra_flow_scales[index] - 1.0)
                clay = clay * extra_flow_scales[index]
            term = scale * (clay - 1.0)
            extra_flow += term
            terms.append((index, term, track_part, wall_part))
        unheld = extrusion_multiplier + extra_flow
        extrusion_multiplier = held_flow(extrusion_multiplier, extra_flow)
        held_sides = tuple(
            (name, side, sign)
            for name, side, sign in (
                ("high", unheld > extrusion_multiplier, 1.0),
                ("low", unheld < extrusion_multiplier, -1.0),
            )
            if bool(np.any(side))
        )
        clay_held = tuple(name for name, _side, _sign in held_sides)
        clay_held_by = tuple(
            (name, _clay_pushed_by(terms, side, sign)) for name, side, sign in held_sides
        )
    if image_flow_delta is not None:
        extrusion_multiplier = held_flow(
            weave_one_flow, (extra_flow if tracked else 0.0) + image_flow_delta
        )
    if ring.wall is not None:
        # Only a wall tile's face carries the pattern's clay.  Its back, its
        # groove and its edges print plain.
        extrusion_multiplier = 1.0 + ring.wall.weight * (
            np.asarray(extrusion_multiplier, dtype=np.float64) - 1.0
        )
    if ring.closed:
        extrusion_multiplier[-1] = extrusion_multiplier[0]
    return ModulatedRing(
        points=points,
        wave_phase=phase,
        wave_count=settings_wave_count(ring, pattern.settings),
        wave_values=wave_values,
        extrusion_phase=extrusion_phase,
        extrusion_multiplier=extrusion_multiplier,
        amplitude_scale=amplitude_scale,
        curvature_flow_scale=curvature_flow_scale,
        extra_wave_phases=tuple(extra_phases),
        extra_wave_counts=tuple(settings_wave_count(ring, view.settings) for view in extras),
        extra_extrusion_phases=extra_extrusion_phases,
        extra_amplitude_scales=tuple(extra_amplitude_scales),
        extra_pattern_scales=extra_scales,
        extra_curvature_flow_scales=tuple(extra_flow_scales),
        clay_held=clay_held,
        clay_held_by=clay_held_by,
        pattern_scale=pattern_scale,
        image_displacement=image_displacement,
        image_flow_delta=image_flow_delta,
        corner_points=corner_points,
    )


# A corner is laid as a point of its own only where the straight stretch
# between two samples would miss the wave by more than this many millimetres.
CORNER_TOLERANCE_MM = 0.01


def sharp_corner_points(
    points: FloatArray,
    normals: FloatArray,
    sharpened: Sequence[tuple[Pattern, FloatArray, Any]],
) -> tuple[tuple[int, float, float, float], ...]:
    """Points to lay where a sharpened weave turns a corner between two samples.

    A ring is sampled at its own spacing, wherever the wave's points fall, so
    a corner between two samples would be cut by the straight stretch joining
    them (Sharpness, requested 2026-12-10).  At each of a sharpened weave's
    points that falls strictly inside a stretch, the wall is placed where the
    wave puts it: the stretch's own straight line, moved out by how far each
    sharpened weave stands from its own straight line there.  ``sharpened``
    holds each sharpened weave with its phase and its push at every sample
    (Amplitude and every scale on it, a number or one per sample).  A corner
    the stretch already meets within :data:`CORNER_TOLERANCE_MM` adds nothing.
    Each is (the sample the stretch starts at, how far along it, x, y), in
    order along the ring.
    """

    found: dict[tuple[int, float], None] = {}
    for weave, phase, _reach in sharpened:
        nodes = np.asarray([point.u for point in weave.wave], dtype=np.float64)
        start, end = phase[:-1], phase[1:]
        low, high = np.minimum(start, end), np.maximum(start, end)
        curved = shapes_phase(weave.settings)
        for node in nodes:
            # Every copy of this point, node + a whole number, strictly inside.
            first = np.floor(low - node) + 1.0
            for stretch in np.flatnonzero(node + first < high):
                at = node + first[stretch]
                while at < high[stretch]:
                    if at > low[stretch]:
                        along = (at - start[stretch]) / (end[stretch] - start[stretch])
                        if curved:
                            along = _along_to(phase, int(stretch), float(at), float(along))
                        found[(int(stretch), float(along))] = None
                    at += 1.0
    corners: list[tuple[int, float, float, float]] = []
    for stretch, along in sorted(found):
        offset = 0.0
        for weave, phase, reach in sharpened:
            if shapes_phase(weave.settings):
                here = shaped_phase_between(phase, stretch, along)
            else:
                here = phase[stretch] + along * (phase[stretch + 1] - phase[stretch])
            ends = evaluate_wave(weave, phase[stretch : stretch + 2])
            line = ends[0] + along * (ends[1] - ends[0])
            push = np.broadcast_to(np.asarray(reach, dtype=np.float64), (len(phase),))
            depth = push[stretch] + along * (push[stretch + 1] - push[stretch])
            offset += depth * (float(evaluate_wave(weave, here)) - line)
        if abs(offset) <= CORNER_TOLERANCE_MM:
            continue
        normal = normals[stretch] + along * (normals[stretch + 1] - normals[stretch])
        chord = points[stretch] + along * (points[stretch + 1] - points[stretch])
        x, y = chord + offset * normal
        corners.append((stretch, along, float(x), float(y)))
    return tuple(corners)


def shaped_phase_between(phase: FloatArray, stretch: int, along: float) -> float:
    """A leaned or stretched phase ``along`` a stretch between two samples.

    Such a phase is not straight between samples, so it is read off the
    smooth cubic through the stretch's ends with slopes from their neighbours
    (requested 2026-12-10).
    """

    last = len(phase) - 1
    p0, p1 = float(phase[stretch]), float(phase[stretch + 1])
    before = float(phase[stretch - 1]) if stretch > 0 else 2.0 * p0 - p1
    after = float(phase[stretch + 2]) if stretch + 2 <= last else 2.0 * p1 - p0
    m0, m1 = 0.5 * (p1 - before), 0.5 * (after - p0)
    t = along
    t2, t3 = t * t, t * t * t
    return (
        (2.0 * t3 - 3.0 * t2 + 1.0) * p0
        + (t3 - 2.0 * t2 + t) * m0
        + (-2.0 * t3 + 3.0 * t2) * p1
        + (t3 - t2) * m1
    )


def _along_to(phase: FloatArray, stretch: int, target: float, guess: float) -> float:
    """How far along a stretch a leaned or stretched phase reaches ``target``."""

    along = guess
    p0, p1 = float(phase[stretch]), float(phase[stretch + 1])
    for _ in range(12):
        here = shaped_phase_between(phase, stretch, along)
        step = 1e-7
        slope = (shaped_phase_between(phase, stretch, min(1.0, along + step)) - here) / step
        if slope == 0.0:
            slope = p1 - p0
        along = min(1.0, max(0.0, along - (here - target) / slope))
    return along


def _clay_pushed_by(
    terms: Sequence[tuple[int, FloatArray, FloatArray, FloatArray | None]],
    side: Any,
    sign: float,
) -> tuple[tuple[int, bool, bool], ...]:
    """Which extra weaves pushed the clay the held way, and with what.

    Only a weave whose own clay pushed that way where the hold took effect is
    named for it: a swell never answers for a thinning, and a weave on its
    plain Skip layers adds nothing there at all.  At those points each says
    which of its own two pushed that way, its track, its Clay along the wall
    or both, so a cove thinning is never named for a swell on the crests.
    """

    named: list[tuple[int, bool, bool]] = []
    for index, term, track_part, wall_part in terms:
        pushed = side & (sign * term > 0.0)
        if not bool(np.any(pushed)):
            continue
        by_track = bool(np.any(sign * track_part[pushed] > 0.0))
        by_wall = wall_part is not None and bool(np.any(sign * wall_part[pushed] > 0.0))
        named.append((index, by_track, by_wall))
    return tuple(named)


def printed_weaves(pattern: Pattern) -> tuple[Pattern, tuple[Pattern, ...]]:
    """Weave 1 as it prints, and each extra weave that prints, every one alone.

    Each comes back as a single-weave pattern on the whole wall's settings
    (:meth:`Pattern.weave_views`).  A weave switched off prints nothing of
    its own: no wave, no clay track and no Clay along the wall.  Weave 1
    switched off keeps its place, its phase and its whole-wall settings, with
    its wave, track and Clay along the wall silenced here, at the source, so
    every reader of Weave 1's clay reads it from the weave this returns.  An
    extra weave switched off is left out.  Its settings stay on the pattern
    either way, for when it is switched back on.  One weave, switched on, is
    the pattern itself.
    """

    if pattern.settings.wave_on and not pattern.extra_weaves:
        return pattern, ()
    return _printed_weaves(pattern)


@lru_cache(maxsize=16)
def _printed_weaves(pattern: Pattern) -> tuple[Pattern, tuple[Pattern, ...]]:
    weave_one = replace(pattern, extra_weaves=())
    if not pattern.settings.wave_on:
        # Switched off, Weave 1 prints nothing of its own, as an extra weave
        # switched off does: its Clay along the wall falls silent with its
        # wave and track (2026-10-18).
        weave_one = replace(
            weave_one,
            wave=_SILENT_WAVE,
            extrusion=_PLAIN_TRACK,
            settings=replace(weave_one.settings, flow_lobes=1.0, flow_coves=1.0),
        )
    views = pattern.weave_views()[1:]
    return weave_one, tuple(view for view in views if view.settings.wave_on)


def spiral_stand_ins(pattern: Pattern) -> bool:
    """Whether vase mode's per-ring stand-ins sit at the spiral's own phase.

    Pinch, overhang and the safe offer read one stand-in ring per layer in
    vase mode.  With one weave they keep their long-standing phase,
    u·count + layer·twist.  With extra weaves printing, two weaves of
    different twist would drift up to half a wave apart there, so every
    weave is placed where the spiral puts it: u·(count + twist) + layer·twist
    (2026-10-18, multi-weave plan §2).
    """

    return pattern.settings.z_blend and bool(printed_weaves(pattern)[1])


def printed_extra_numbers(pattern: Pattern) -> tuple[int, ...]:
    """The potter's number (2 or 3) of each extra weave that prints, in order."""

    return tuple(
        position + 2 for position, extra in enumerate(pattern.extra_weaves) if extra.wave_on
    )


def has_clay_track(weave: Pattern) -> bool:
    """Whether this weave's clay track changes the flow anywhere."""

    return any(point.value != 1.0 for point in weave.extrusion)


def has_wall_clay(weave: Pattern) -> bool:
    """Whether this weave's Clay along the wall pushes more or less clay anywhere."""

    return weave.settings.flow_lobes != 1.0 or weave.settings.flow_coves != 1.0


def shapes_clay(weave: Pattern) -> bool:
    """Whether this weave changes the clay at all.

    By its clay track, or by its own Clay along the wall, which shapes the
    clay even with a flat track.  An extra weave that does is added to the
    wall's clay and holds it (:func:`held_flow`); one that does not adds
    exactly nothing.
    """

    return has_clay_track(weave) or has_wall_clay(weave)


def held_flow(weave_one_flow: Any, extra_flow: Any) -> Any:
    """Weave 1's clay plus the extra weaves' swell or thinning, held.

    Used at every place the wall's flow is summed, and only when an extra
    weave shapes the clay (:func:`shapes_clay`).  Extras can never push the wall
    outside a quarter to three times a plain coil, and never pull Weave 1's
    own flow back inside it.  Works on numbers and on arrays alike.
    """

    total = weave_one_flow + extra_flow
    if isinstance(total, (int, float)) and isinstance(weave_one_flow, (int, float)):
        # A spiral holds each point and segment individually. Avoid four
        # NumPy dispatches per scalar while preserving Weave 1's own bounds.
        low = min(FLOW_HOLD_LOW, weave_one_flow)
        high = max(FLOW_HOLD_HIGH, weave_one_flow)
        return float(min(max(total, low), high))
    low = np.minimum(FLOW_HOLD_LOW, weave_one_flow)
    high = np.maximum(FLOW_HOLD_HIGH, weave_one_flow)
    held = np.minimum(np.maximum(total, low), high)
    return held if isinstance(held, np.ndarray) else float(held)


def _extra_scales(
    extras: tuple[Pattern, ...], supplied: Sequence[float] | None
) -> tuple[float, ...]:
    if supplied is None:
        return (1.0,) * len(extras)
    scales = tuple(float(scale) for scale in supplied)
    if len(scales) != len(extras):
        raise ValueError("extra_pattern_scales must give one scale per printed extra weave")
    if any(not math.isfinite(scale) or not 0.0 <= scale <= 1.0 for scale in scales):
        raise ValueError("extra_pattern_scales must be finite and in [0, 1]")
    return scales


def counted_layer(
    ring: Ring, settings: WeaveSettings, layer_index: int, layer_count: int
) -> tuple[int, int]:
    """The layer and the count a Weave's or an Image's Skip layers and fades
    read on ``ring``: ``layer_index`` of ``layer_count``, the tile's own, or,
    for one whose Skip layers and fades run along a Tessellations wall
    (``wall_rhythm``, requested 2026-12-10), the wall's own layer and count
    (:meth:`WallFace.wall_layer`).  Always the face at its place on the wall,
    never its pattern cell. A layer crossing several bands is handled
    separately by wall_band_scale. Vase mode retains its own count."""

    if not settings.wall_rhythm or settings.z_blend or ring.wall is None:
        return layer_index, layer_count
    counted = ring.wall.wall_layer()
    return (layer_index, layer_count) if counted is None else counted


def layer_skip_scale(
    ring: Ring, settings: WeaveSettings, layer_index: int, layer_count: int
) -> float:
    """1.0 where a weave's Skip layers lay it on ``ring``, 0.0 where they
    leave it plain, counted as :func:`counted_layer` counts."""

    if not settings.layer_skip_enabled:
        return 1.0
    if _crosses_bands(ring, settings):
        # Never switch off a whole layer that can cross several active bands.
        return 1.0
    index, count = counted_layer(ring, settings, layer_index, layer_count)
    return 1.0 if pattern_layer_is_active(settings, index, count) else 0.0


def _crosses_bands(ring: Ring, settings: WeaveSettings) -> bool:
    wall = ring.wall
    return (
        settings.wall_rhythm
        and not settings.z_blend
        and wall is not None
        and wall.layer_mm > 0
        and wall.across_each_mm is not None
        and (wall.project_across or wall.wall_layer() is None)
    )


def wall_band_scale(ring: Ring, settings: WeaveSettings) -> FloatArray | None:
    """Read skip and fade bands at each sample of a sloping print layer.

    One band is a layer wide in the assembled wall. Use the same boundary
    tolerance and coil centres as WallFace.wall_layer on upright tiles.
    None keeps the existing whole-layer calculation for other rings.
    """

    if not _crosses_bands(ring, settings):
        return None
    wall = ring.wall
    assert wall is not None and wall.across_each_mm is not None
    return wall_band_values(settings, wall.across_each_mm, wall.wall_w, wall.layer_mm)


def wall_band_values(
    settings: WeaveSettings, across: FloatArray, width: float, layer: float
) -> FloatArray:
    """The same wall bands for the preview grid and the sliced tile."""

    count = max(1, round(width / layer))
    index = np.clip(np.floor(across / layer + _WALL_LAYER_TIE), 0, count - 1)
    scale = effect_fade_scale(settings, index + 0.5, count)
    if settings.layer_skip_enabled:
        start = settings.layer_skip_start
        take = (index >= start) & (index < count - settings.layer_skip_end)
        if settings.layer_skip_off:
            period = settings.layer_skip_on + settings.layer_skip_off
            take &= (index - start) % period < settings.layer_skip_on
        scale *= take
    return scale


def _ring_fade(ring: Ring, settings: WeaveSettings) -> float:
    index, count = counted_layer(ring, settings, ring.provenance.layer_index, ring.layer_count)
    return effect_fade_scale(settings, index + 0.5, count)


def pattern_layer_is_active(
    settings: WeaveSettings,
    layer_index: int,
    layer_count: int,
) -> bool:
    """Return whether the wall pattern is active on one zero-based print layer.

    Start/end plain counts are applied first.  The remaining middle band repeats
    ``on`` then ``off``.  Phase is intentionally not part of this decision and
    therefore continues advancing while the geometry and flow are neutral.
    """

    if isinstance(layer_index, bool) or not isinstance(layer_index, int):
        raise ValueError("layer_index must be an integer")
    if isinstance(layer_count, bool) or not isinstance(layer_count, int):
        raise ValueError("layer_count must be an integer")
    if layer_count < 1 or not 0 <= layer_index < layer_count:
        raise ValueError("layer index must address a non-empty layer sequence")
    if not settings.layer_skip_enabled:
        return True
    if layer_index < settings.layer_skip_start:
        return False
    if layer_index >= max(settings.layer_skip_start, layer_count - settings.layer_skip_end):
        return False
    if not settings.layer_skip_off:
        return True
    middle_index = layer_index - settings.layer_skip_start
    return (
        middle_index % (settings.layer_skip_on + settings.layer_skip_off) < settings.layer_skip_on
    )


def reads_depth(settings: WeaveSettings) -> bool:
    """Whether a weave's depth changes along its ring: Wave depth on curves or Swell.

    False keeps a layered ring on today's own arithmetic, which never reads
    the depth field (requested 2026-12-10 for Swell).
    """

    return (
        settings.follow_lobes != 1.0
        or settings.follow_coves != 1.0
        or settings.swell_mode is not None
    )


def swell_factor(settings: WeaveSettings, t: Any) -> FloatArray:
    """How much of Amplitude a swelled weave lays at ``t`` along its run, 0 to 1.

    Swell (requested 2026-12-10), amount ``a`` (its size): Linear ``1 - a t``,
    Logarithmic ``1 - a ln(1 + 9t) / ln 10``, most of the change early,
    Cyclic ``1 - a (1 - cos 2 pi R t) / 2``.  A negative amount runs the
    other way, reading ``1 - t`` for ``t``.  Never above 1, so every limit
    worked out at full Amplitude still holds.
    """

    t = np.clip(np.asarray(t, dtype=np.float64), 0.0, 1.0)
    amount = settings.swell_amount
    if amount < 0.0:
        t = 1.0 - t
    size = abs(amount)
    if settings.swell_mode == "linear":
        return 1.0 - size * t
    if settings.swell_mode == "log":
        return 1.0 - size * np.log1p(9.0 * t) / math.log(10.0)
    if settings.swell_mode == "cyclic":
        repeats = float(settings.swell_repeats)
        return 1.0 - size * (1.0 - np.cos(2.0 * math.pi * repeats * t)) / 2.0
    raise ValueError("this weave does not swell")


# The house refusal for a Swell that would step at a closed layer's seam.
SWELL_SEAM_REFUSAL = (
    "Round a closed layer only Cyclic closes at the seam, so this Swell would step "
    "the wall in or out there on every layer. Choose Cyclic for Swell, or run it up "
    "the layers."
)


def swell_round_scale(ring: Ring, settings: WeaveSettings, u: Any) -> FloatArray:
    """A weave's Swell round the layer at ``u`` of the way round ``ring``.

    ``t`` is the place along the layer Stretch reads (from where a held
    weave's count starts, Ring.hold_u_offset), plain, never stretched; up a
    wall tile it is the height up the whole wall, or up the pattern cell for
    a weave laid the same on every tile.  Round a closed layer only Cyclic,
    which comes back to where it began, closes at the seam: Linear and
    Logarithmic there are refused (requested 2026-12-10).
    """

    u = np.asarray(u, dtype=np.float64)
    wall = term_wall(ring.wall, settings.wall_cell)
    if wall is not None:
        if settings.rotate_design and settings.rotate_deg:
            x, y = _wall_design_at(ring, wall, settings, u)
            return wall_design_swell(settings, x, y, wall.wall_w, wall.wall_h)
        along = wall.along_mm if u is ring.u else np.interp(u, ring.u, wall.along_mm)
        return swell_factor(settings, np.asarray(along, dtype=np.float64) / wall.wall_h)
    if ring.closed and settings.swell_mode != "cyclic":
        raise ValueError(SWELL_SEAM_REFUSAL)
    if not ring.closed:
        return swell_factor(settings, u)
    t = (u - phase_offset(ring, settings)) % 1.0
    if u is ring.u and len(t):
        # The seam's closing sample reads the place it closes on, so the
        # ring meets itself to the last digit.
        t = t.copy()
        t[-1] = t[0]
    return swell_factor(settings, t)


def swell_layer_scale(ring: Ring, settings: WeaveSettings, position: Any) -> Any:
    """A weave's Swell up the layers at ``position`` layers up ``ring``'s form, or 1.0.

    ``t`` is the place in the whole form, not in the layers chosen to print
    (Ring.source_layer_start and source_layer_total), read at the fraction
    of a layer where Vase mode's spiral is; on a Tessellations wall it runs
    across the whole wall, or across the pattern cell for a weave laid the
    same on every tile. A layer crossing the wall has a different position
    at each sample, handled by ring_curvature_scales. It multiplies with Skip layers
    and the fades wherever they are read (requested 2026-12-10).
    """

    if settings.swell_mode is None or settings.swell_axis != "up":
        return 1.0
    wall = term_wall(ring.wall, settings.wall_cell)
    counted = None if wall is None or settings.z_blend else wall.wall_layer()
    if counted is not None:
        index, count = counted
        t = (index + 0.5) / max(1, count)
    else:
        total = ring.source_layer_total or ring.layer_count or 1
        t = (ring.source_layer_start + np.asarray(position, dtype=np.float64)) / total
    factor = swell_factor(settings, t)
    return float(factor) if np.ndim(factor) == 0 else factor


def effect_fade_scale(settings: WeaveSettings, position: Any, layer_count: int) -> Any:
    """Smooth an effect at each active band's edges without moving its phase.

    Positions address layer boundaries; discrete layers use their centers and
    a rising vase samples its actual fractional layer position.
    """

    if not settings.fade_in_layers and not settings.fade_out_layers:
        return np.ones_like(position, dtype=np.float64) if np.ndim(position) else 1.0
    p = np.asarray(position, dtype=np.float64)
    count = max(1, layer_count)
    if settings.layer_skip_enabled:
        start = float(settings.layer_skip_start)
        if settings.layer_skip_off:
            period = settings.layer_skip_on + settings.layer_skip_off
            block = np.floor(np.maximum(0.0, p - start) / period)
            starts = start + block * period
            ends = np.minimum(starts + settings.layer_skip_on, count - settings.layer_skip_end)
        else:
            # Without a gap there is only one band. Never restart its fades.
            starts, ends = start, float(count - settings.layer_skip_end)
    else:
        starts, ends = 0.0, float(count)
    scale = np.ones_like(p)
    for distance, duration in (
        (p - starts, settings.fade_in_layers),
        (ends - p, settings.fade_out_layers),
    ):
        if duration:
            t = np.clip(distance / duration, 0.0, 1.0)
            scale *= t * t * (3.0 - 2.0 * t)
    return float(scale) if scale.ndim == 0 else scale


def image_ring_fields(
    ring: Ring,
    pattern: Pattern,
    *,
    around: ArrayLike | None = None,
    surface_height_mm: ArrayLike | None = None,
    layer_position: ArrayLike | None = None,
    circumference_mm: ArrayLike | None = None,
    curvature_ring: Ring | None = None,
    continuous: bool = False,
    layer_count: int | None = None,
) -> tuple[FloatArray, FloatArray]:
    """Sum Images on original exterior coordinates, independent of print start."""

    from clayline.image_relief import evaluate_image

    own_samples = around is None
    wall = ring.wall
    reference_mm = ring.hold_circumference or ring.circumference
    if wall is not None and own_samples:
        # A wall tile reads an Image as it hangs: across the wall is the
        # Image's way round, up the wall its way up, and 0 on both is the
        # middle of the wall.  The wall does not join up at its two ends.
        around = (
            np.full(len(ring.u), wall.across_mm / wall.wall_w - 0.5)
            if wall.across_each_mm is None
            else wall.across_each_mm / wall.wall_w - 0.5
        )
        surface_height_mm = wall.along_mm - 0.5 * wall.wall_h
        circumference_mm = reference_mm = wall.wall_w
    # Images laid the same on every tile of a wall read the face in its
    # pattern cell (requested 2026-12-09): the same coordinates, from there.
    cell_read = None
    if wall is not None and own_samples and wall.cell is not None:
        cell = wall.cell
        cell_read = (
            np.full(len(ring.u), cell.across_mm / cell.wall_w - 0.5)
            if cell.across_each_mm is None
            else cell.across_each_mm / cell.wall_w - 0.5,
            cell.along_mm - 0.5 * cell.wall_h,
            cell.wall_w,
        )
    u = np.asarray(ring.u - ring.hold_u_offset if around is None else around, dtype=np.float64)
    height = (
        ring.surface_height_mm
        if surface_height_mm is None and ring.surface_height_mm is not None
        else ring.z
        if surface_height_mm is None
        else surface_height_mm
    )
    position = ring.provenance.layer_index + 0.5 if layer_position is None else layer_position
    displacement = np.zeros_like(u)
    flow_delta = np.zeros_like(u)
    if ring.is_hole:
        return displacement, flow_delta
    for image in pattern.images:
        if not image.enabled:
            continue
        settings = image.settings
        count = max(layer_count or ring.layer_count, ring.provenance.layer_index + 1)
        active = np.asarray(position, dtype=np.float64)
        use_wall = (
            settings.wall_rhythm
            and wall is not None
            and own_samples
            and layer_position is None
            and not continuous
        )
        bands = wall_band_scale(ring, settings) if use_wall else None
        if use_wall and bands is None:
            # Its Skip layers and fades run along the wall (requested
            # 2026-12-10): this layer counted from the wall's edge.
            index, count = counted_layer(ring, settings, ring.provenance.layer_index, count)
            active = np.asarray(index + 0.5, dtype=np.float64)
        if bands is None and settings.layer_skip_enabled:
            if continuous:
                index = min(ring.provenance.layer_index, count - 1)
                current = pattern_layer_is_active(settings, index, count)
                previous = pattern_layer_is_active(settings, max(0, index - 1), count)
                t = np.clip((active - index) / 0.05, 0.0, 1.0)
                t = t * t * (3.0 - 2.0 * t)
                rhythm = float(previous) + (float(current) - float(previous)) * t
            else:
                indices = np.clip(np.floor(active).astype(int), 0, count - 1)
                rhythm = np.asarray(
                    [pattern_layer_is_active(settings, int(index), count) for index in indices.flat]
                ).reshape(indices.shape)
        else:
            rhythm = 1.0
        scale = bands if bands is not None else rhythm * effect_fade_scale(settings, active, count)
        here_u, here_height = u, height
        here_round = ring.circumference if circumference_mm is None else circumference_mm
        here_reference = reference_mm
        if image.wall_cell and cell_read is not None:
            here_u, here_height, here_round = cell_read
            here_reference = here_round
        relief, footprint = evaluate_image(
            image,
            here_u,
            here_height,
            here_round,
            here_reference,
            joins_round=wall is None,
        )
        depth, clay = ring_curvature_scales(ring, settings)
        if curvature_ring is not None:
            target_depth, target_clay = ring_curvature_scales(curvature_ring, settings)
            blend = np.asarray(layer_position) - ring.provenance.layer_index
            depth = (1.0 - blend) * depth + blend * target_depth
            clay = (1.0 - blend) * clay + blend * target_clay
        displacement += image.amplitude * scale * relief * footprint * depth
        flow_relief = relief
        if image.extrusion_phase_offset:
            flow_relief, _flow_footprint = evaluate_image(
                image,
                here_u,
                here_height,
                here_round,
                here_reference,
                phase_offset=image.extrusion_phase_offset,
                joins_round=wall is None,
            )
        phase = (1.0 - flow_relief) * 0.25
        track = np.asarray(evaluate_curve(image.extrusion, phase), dtype=np.float64)
        flow_delta += scale * footprint * (track * clay - 1.0)
    if ring.closed and len(u) > 1 and own_samples:
        displacement[-1] = displacement[0]
        flow_delta[-1] = flow_delta[0]
    return displacement, flow_delta


def profile_amplitude_scale(
    z: float,
    bottom_z: float,
    top_z: float,
    settings: WeaveSettings,
) -> float:
    """Scale wave amplitude from a planar foot to an accented rim.

    The feature is a vertical envelope around the existing modulation path:
    curvature scaling, waveform phase, and vase/discrete topology stay owned
    by their established machinery.
    """

    if not settings.profile_blend:
        return 1.0
    return profile_blend_progress(z, bottom_z, top_z, settings) * settings.profile_top_accent


def profile_blend_progress(
    z: float,
    bottom_z: float,
    top_z: float,
    settings: WeaveSettings,
) -> float:
    """Return the configured planar-foot-to-rim envelope in ``[0, 1]``.

    This is deliberately independent of ``profile_blend``.  The legacy wall
    profile uses the same envelope to grow XY amplitude, while top-follow uses
    it only for the Z contour.  Keeping those activations separate prevents
    "Z-blend" from silently becoming an XY-wave fade again.
    """

    span = max(0.0, float(top_z) - float(bottom_z))
    height = min(span, max(0.0, float(z) - float(bottom_z)))
    if span <= 1e-12 or height <= settings.profile_flat_mm:
        return 0.0
    blend_span = span - settings.profile_flat_mm
    if blend_span <= 1e-12:
        return 0.0
    t = min(1.0, max(0.0, (height - settings.profile_flat_mm) / blend_span))
    if settings.profile_blend_curve == "ease":
        progress = t * t * (3.0 - 2.0 * t)
    elif settings.profile_blend_curve == "custom":
        progress = float(
            np.interp(
                t,
                (0.0, 1.0 / 3.0, 2.0 / 3.0, 1.0),
                (0.0, settings.profile_custom_low, settings.profile_custom_high, 1.0),
            )
        )
    else:
        progress = t
    return progress


def ring_curvature_scales(
    ring: Ring,
    settings: WeaveSettings,
    *,
    up: bool = True,
) -> tuple[FloatArray, FloatArray]:
    """Return amplitude and flow multipliers from one shared curvature field.

    A swelled weave (requested 2026-12-10) has its depth swelled here too,
    round the layer as each sample's place along it gives (:func:`swell_round_scale`),
    or up the layers as this layer's place in the whole form gives
    (:func:`swell_layer_scale`), so it goes wherever Wave depth on curves
    goes; its clay is never swelled.  Every other weave's are
    :func:`_form_curvature_scales`, unchanged.  ``up=False`` leaves out a
    Swell up the layers, for Vase mode, which reads it where its spiral is.
    """

    scales = _form_curvature_scales(ring, settings)
    if settings.swell_mode is None or (not up and settings.swell_axis == "up"):
        return scales
    depth, flow = scales
    if ring.wall is None and settings.rotate_design and settings.rotate_deg:
        if not up:
            return scales
        swell = design_swell(
            ring, settings, ring.u, ring.provenance.layer_index + ring.source_layer_start + 0.5
        )
    elif settings.swell_axis == "round":
        swell = swell_round_scale(ring, settings, ring.u)
    else:
        wall = term_wall(ring.wall, settings.wall_cell)
        across = None if wall is None else wall.across_each_mm
        if wall is not None and settings.rotate_design and settings.rotate_deg:
            x, y = _wall_design_at(ring, wall, settings, ring.u)
            swell = wall_design_swell(settings, x, y, wall.wall_w, wall.wall_h)
        elif wall is not None and across is not None and np.ptp(across) > 0.0:
            # A turned or slanted tile crosses the wall within one layer.
            # Its own layer number would restart Swell at each tile's edge.
            swell = swell_factor(settings, across / wall.wall_w)
        else:
            # On an upright tile preserve the original coil-middle count.
            swell = swell_layer_scale(ring, settings, ring.provenance.layer_index + 0.5)
    swelled = _readonly_vector(np.asarray(depth, dtype=np.float64) * swell, label="curvature_scale")
    return swelled, flow


def _form_curvature_scales(
    ring: Ring,
    settings: WeaveSettings,
) -> tuple[FloatArray, FloatArray]:
    """Return amplitude and flow multipliers from one shared curvature field.

    Curvature is computed entirely from the pre-texture ring with fixed,
    symmetric smoothing.  Convex and concave magnitudes are normalized
    independently, so their strongest samples land exactly on the two artist
    multipliers while near-flat samples interpolate back toward 1.0.  Computing
    both responses here prevents amplitude and flow from drifting onto subtly
    different curvature definitions.
    """

    if (
        settings.follow_lobes == 1.0
        and settings.follow_coves == 1.0
        and settings.flow_lobes == 1.0
        and settings.flow_coves == 1.0
    ):
        neutral = _readonly_vector(np.ones(len(ring.points)), label="curvature_scale")
        return neutral, neutral
    if ring.wall is not None:
        return _wall_curvature_scales(ring, settings)
    unique = ring.points[:-1] if ring.closed else ring.points
    count = len(unique)
    if count < 3:
        neutral = _readonly_vector(np.ones(len(ring.points)), label="curvature_scale")
        return neutral, neutral

    weights = np.asarray((1.0, 4.0, 6.0, 4.0, 1.0), dtype=np.float64) / 16.0
    if ring.closed:
        smooth = sum(
            weight * np.roll(unique, shift, axis=0)
            for weight, shift in zip(weights, (2, 1, 0, -1, -2), strict=True)
        )
        previous = np.roll(smooth, 1, axis=0)
        following = np.roll(smooth, -1, axis=0)
    else:
        padded = np.pad(unique, ((2, 2), (0, 0)), mode="edge")
        smooth = sum(weights[index] * padded[index : index + count] for index in range(5))
        previous = np.vstack((smooth[0], smooth[:-1]))
        following = np.vstack((smooth[1:], smooth[-1]))

    # A nearly circular closed ring has no artist-visible lobe/cove
    # distinction. Decide that from radial form geometry, not from normalized
    # turning values, whose tiny polygon-corner noise changes with tessellation
    # and sample spacing.
    if ring.closed:
        center = np.asarray((ring.centroid.x, ring.centroid.y), dtype=np.float64)
        radii = np.linalg.norm(smooth - center, axis=1)
        mean_radius = float(np.mean(radii))
        if mean_radius > 1e-12 and float(np.ptp(radii)) / mean_radius <= 0.005:
            neutral = _readonly_vector(np.ones(len(ring.points)), label="curvature_scale")
            return neutral, neutral

    incoming = smooth - previous
    outgoing = following - smooth
    cross = incoming[:, 0] * outgoing[:, 1] - incoming[:, 1] * outgoing[:, 0]
    dot = np.einsum("ij,ij->i", incoming, outgoing)
    turning = np.arctan2(cross, dot)
    if ring.closed and ring.signed_area < 0.0:
        turning = -turning
    if not ring.closed:
        turning[[0, -1]] = 0.0

    convex = np.maximum(turning, 0.0)
    concave = np.maximum(-turning, 0.0)
    convex_peak = float(np.max(convex))
    concave_peak = float(np.max(concave))
    if convex_peak > 0.0:
        convex /= convex_peak
    if concave_peak > 0.0:
        concave /= concave_peak
    amplitude_scale = (
        1.0 + (settings.follow_lobes - 1.0) * convex + (settings.follow_coves - 1.0) * concave
    )
    flow_scale = 1.0 + (settings.flow_lobes - 1.0) * convex + (settings.flow_coves - 1.0) * concave
    if ring.closed:
        amplitude_scale = np.concatenate((amplitude_scale, amplitude_scale[:1]))
        flow_scale = np.concatenate((flow_scale, flow_scale[:1]))
    return (
        _readonly_vector(amplitude_scale, label="amplitude_scale"),
        _readonly_vector(flow_scale, label="curvature_flow_scale"),
    )


def _wall_face_chain(ring: Ring) -> np.ndarray | None:
    """A wall tile's face as one open run, in order, or None where it has no curves.

    The samples on the face alone (weight 1), in the order the coil lays them.
    None for a face in more than one run, of fewer than five samples, or with
    no relief: then Wave depth on curves leaves the whole ring at 1.
    """

    wall = ring.wall
    assert wall is not None
    count = len(ring.points)
    unique = count - 1 if ring.closed else count
    on_face = wall.weight[:unique] >= 1.0
    if ring.closed:
        starts = np.flatnonzero(on_face & ~np.roll(on_face, 1))
        if len(starts) != 1:
            return None
        order = (int(starts[0]) + np.arange(int(on_face.sum()))) % unique
        if not bool(on_face[order].all()):
            return None
    else:
        order = np.flatnonzero(on_face)
        if len(order) and bool(np.any(np.diff(order) != 1)):
            return None
    if len(order) < 5:
        return None
    chain = ring.points[order]
    out = wall.push[order[len(order) // 2]]
    length = float(np.linalg.norm(chain[-1] - chain[0]))
    # Whether the face has relief is read without its first and last
    # samples.  Each is where the coil turns down the tile's edge: the slicer
    # samples the ring a millimetre or so apart, so it may sit on the edge up
    # to half that short of the face, and on a face under 100 mm long that
    # alone read as relief (found 2026-12-09: on a blank wall of tiles 80 mm
    # tall standing on their left edge, Wave depth on curves 2.5 laid the
    # weave up to 2.5 times as deep on the face's last three samples beside a
    # corner, about 2 mm further than anywhere else on the face).
    if length <= 1e-9 or float(np.ptp(chain[1:-1] @ out)) <= 0.005 * length:
        return None
    return order


def wall_face_has_curves(ring: Ring) -> bool:
    """Whether Wave depth on curves changes anything on this wall tile's ring.

    A face with no relief, such as every tile of a blank wall, has no lobes or
    coves, so every Weave and Image is laid on it at its own depth, whatever
    Wave depth on curves is set to.
    """

    return ring.wall is not None and _wall_face_chain(ring) is not None


def _wall_curvature_scales(ring: Ring, settings: WeaveSettings) -> tuple[FloatArray, FloatArray]:
    """The same two multipliers for a wall tile, read from its face alone.

    A tile's ring is a box with the face on one side, and its four corners
    would drown the relief's own lobes and coves.  So the curves are read
    along the face only, as an open run, and the back and the edges stay as
    they are.  A face with no relief has no lobes or coves and is left alone.
    """

    wall = ring.wall
    assert wall is not None
    count = len(ring.points)
    amplitude_scale = np.ones(count, dtype=np.float64)
    flow_scale = np.ones(count, dtype=np.float64)

    def done() -> tuple[FloatArray, FloatArray]:
        return (
            _readonly_vector(amplitude_scale, label="amplitude_scale"),
            _readonly_vector(flow_scale, label="curvature_flow_scale"),
        )

    order = _wall_face_chain(ring)
    if order is None:
        return done()
    chain = ring.points[order]
    out = wall.push[order[len(order) // 2]]
    run = chain[-1] - chain[0]

    weights = np.asarray((1.0, 4.0, 6.0, 4.0, 1.0), dtype=np.float64) / 16.0
    padded = np.pad(chain, ((2, 2), (0, 0)), mode="edge")
    smooth = sum(weights[index] * padded[index : index + len(chain)] for index in range(5))
    incoming = smooth - np.vstack((smooth[0], smooth[:-1]))
    outgoing = np.vstack((smooth[1:], smooth[-1])) - smooth
    cross = incoming[:, 0] * outgoing[:, 1] - incoming[:, 1] * outgoing[:, 0]
    turning = np.arctan2(cross, np.einsum("ij,ij->i", incoming, outgoing))
    # A turn to the left stands out from the wall when the wall's outside is on
    # the right of the way the coil runs, and into it when it is on the left.
    if run[0] * out[1] - run[1] * out[0] > 0.0:
        turning = -turning
    turning[[0, -1]] = 0.0
    convex = np.maximum(turning, 0.0)
    concave = np.maximum(-turning, 0.0)
    if float(convex.max()) > 0.0:
        convex /= float(convex.max())
    if float(concave.max()) > 0.0:
        concave /= float(concave.max())
    amplitude_scale[order] = (
        1.0 + (settings.follow_lobes - 1.0) * convex + (settings.follow_coves - 1.0) * concave
    )
    flow_scale[order] = (
        1.0 + (settings.flow_lobes - 1.0) * convex + (settings.flow_coves - 1.0) * concave
    )
    if ring.closed:
        amplitude_scale[-1] = amplitude_scale[0]
        flow_scale[-1] = flow_scale[0]
    return done()


def ring_amplitude_scale(ring: Ring, settings: WeaveSettings) -> FloatArray:
    """Return the amplitude half of the shared curvature response."""

    return ring_curvature_scales(ring, settings)[0]


def ring_extrusion_scale(ring: Ring, settings: WeaveSettings) -> FloatArray:
    """Return the flow half of the shared curvature response."""

    return ring_curvature_scales(ring, settings)[1]


def preset_pattern(name: str, *, seed: int | None = None) -> Pattern:
    """Build one editable built-in pattern; noise is SHA-256 deterministic."""

    normalized = name.strip().lower().replace("_", "-").replace(" ", "-")
    if normalized == "rounded-square-wave":
        normalized = "rounded-square"
    if normalized not in _PRESET_NAMES:
        choices = ", ".join(_PRESET_NAMES)
        raise ValueError(f"unknown pattern preset {name!r}; choose one of: {choices}")
    if normalized != "noise" and seed is not None:
        raise ValueError("seed is only valid for the noise preset")

    if normalized == "flat":
        wave = _points(((0.0, 0.0), (0.5, 0.0)))
    elif normalized == "sine":
        wave = _sampled_wave(lambda u: math.sin(math.tau * u), count=16)
    elif normalized == "triangle":
        wave = _points(((0.0, 0.0), (0.25, 1.0), (0.5, 0.0), (0.75, -1.0)))
    elif normalized == "sawtooth":
        wave = _points(((0.0, -1.0), (0.25, -0.5), (0.5, 0.0), (0.75, 0.5), (0.95, 0.9)))
    elif normalized == "rounded-square":
        wave = _sampled_wave(
            lambda u: math.tanh(3.0 * math.sin(math.tau * u)) / math.tanh(3.0),
            count=16,
        )
    elif normalized == "pulse":
        wave = _points(
            (
                (0.0, -1.0),
                (0.20, -1.0),
                (0.35, -0.5),
                (0.45, 1.0),
                (0.55, 1.0),
                (0.65, -0.5),
                (0.80, -1.0),
            )
        )
    elif normalized == "square":
        # Flat tops and flat bottoms with steep sides.
        wave = _points(((0.0, 0.0), (0.04, 1.0), (0.46, 1.0), (0.54, -1.0), (0.96, -1.0)))
    elif normalized == "scallop":
        # Round bumps outward meeting in a crease at 0: many points along each
        # bump, one at the crease.  Invert wave turns it into flutes.
        wave = _points(
            (
                (0.0, -1.0),
                (0.0625, -0.6098),
                (0.125, -0.2346),
                (0.1875, 0.1111),
                (0.25, 0.4142),
                (0.3125, 0.6629),
                (0.375, 0.8478),
                (0.4375, 0.9616),
                (0.5, 1.0),
                (0.5625, 0.9616),
                (0.625, 0.8478),
                (0.6875, 0.6629),
                (0.75, 0.4142),
                (0.8125, 0.1111),
                (0.875, -0.2346),
                (0.9375, -0.6098),
            )
        )
    elif normalized == "steps":
        # Three flat levels, up and back down, the top one centred where a
        # sine crests.
        wave = _points(
            (
                (0.05, 0.0),
                (0.08, 1.0),
                (0.42, 1.0),
                (0.45, 0.0),
                (0.55, 0.0),
                (0.58, -1.0),
                (0.92, -1.0),
                (0.95, 0.0),
            )
        )
    elif normalized == "double":
        # A tall crest, then a short one.
        wave = _points(
            (
                (0.0, -1.0),
                (0.0625, -0.7071),
                (0.125, 0.0),
                (0.1875, 0.7071),
                (0.25, 1.0),
                (0.3125, 0.7071),
                (0.375, 0.0),
                (0.4375, -0.7071),
                (0.5, -1.0),
                (0.5625, -0.8243),
                (0.625, -0.4),
                (0.6875, 0.0243),
                (0.75, 0.2),
                (0.8125, 0.0243),
                (0.875, -0.4),
                (0.9375, -0.8243),
            )
        )
    else:
        resolved_seed = 0 if seed is None else _valid_seed(seed)
        wave = tuple(
            CurvePoint(index / 16.0, _noise_value(resolved_seed, index)) for index in range(16)
        )
        seed = resolved_seed

    sharp = _PRESET_SHARPNESS.get(normalized)
    if sharp is not None:
        # The Sharpness the shape was drawn for (requested 2026-12-10).
        return Pattern(
            wave=wave, name=normalized, seed=seed, settings=WeaveSettings(wave_sharp=sharp)
        )
    return Pattern(wave=wave, name=normalized, seed=seed)


def extrusion_preset(name: str, *, base: Pattern | None = None, weave: int = 0) -> Pattern:
    """Replace only the editable extrusion curve of one weave on a pattern.

    ``ridge-boost`` puts a gentle 1.4x swell ON the base wave's actual
    outward crest — measured from the wave curve itself, not assumed.  The
    2026-07-19 re-phase pinned the bump at cycle position 0.25, which is
    only the crest of the symmetric presets (sine/triangle/rounded-square);
    fitted textures and drawn curves crest anywhere (measured 2026-07-20:
    sawtooth 0.95, pulse 0.45, an asymmetric fitted curve 0.60), leaving
    the boost visibly off the ridges.  A flat wave keeps the legacy 0.25
    placement so sine-based jobs stay byte-identical.

    ``trough-boost`` is the mirror: the same swell shape and values, but
    parked on the wave's TROUGH (its lowest point) instead of the crest —
    valleys round into soft beads rather than creases.  A flat wave keeps
    the legacy 0.75 placement (0.25 + 0.5, the trough-side counterpart of
    ridge-boost's 0.25).

    ``flat`` restores the neutral 1.0 multiplier.  Every other pattern
    field is kept, the other weaves included.

    ``weave`` counts from 0, the pattern's own weave; 1 and 2 are its extra
    weaves, and a boost there is measured on that weave's own wave.
    """

    source = Pattern() if base is None else base
    if not isinstance(source, Pattern):
        raise TypeError("base must be a Pattern")
    if isinstance(weave, bool) or not isinstance(weave, int):
        raise ValueError("weave must be an integer")
    if not 0 <= weave <= len(source.extra_weaves):
        raise ValueError(f"this pattern has no weave {weave + 1}")
    wave = source.wave if weave == 0 else source.extra_weaves[weave - 1].wave
    sharp = source.settings.wave_sharp if weave == 0 else source.extra_weaves[weave - 1].wave_sharp
    normalized = name.strip().lower().replace("_", "-").replace(" ", "-")
    if normalized == "flat":
        extrusion = _points(((0.0, 1.0), (0.5, 1.0)))
    elif normalized in ("ridge-boost", "trough-boost"):
        lowest = normalized == "trough-boost"
        shift = (_wave_crest_phase(wave, lowest=lowest, sharp=sharp) - 0.25) % 1.0
        extrusion = _points(
            tuple(
                sorted(
                    (round((u + shift) % 1.0, 4), value)
                    for u, value in ((0.0, 1.1), (0.25, 1.4), (0.5, 1.1), (0.75, 1.0))
                )
            )
        )
    else:
        raise ValueError("unknown extrusion preset; choose flat, ridge-boost, or trough-boost")
    # replace() copies every field, so nothing added to Pattern later is lost
    # here the way a hand-built copy would lose it.
    if weave == 0:
        return replace(source, extrusion=extrusion)
    extras = list(source.extra_weaves)
    extras[weave - 1] = replace(extras[weave - 1], extrusion=extrusion)
    return replace(source, extra_weaves=tuple(extras))


def pattern_to_json(pattern: Pattern) -> str:
    """Serialize a strict canonical compact Weave pattern."""

    payload = {
        "schema": _PATTERN_SCHEMA,
        "version": pattern.version,
        "name": pattern.name,
        "seed": pattern.seed,
        "interpolation": pattern.interpolation,
        "wave": [_curve_point_payload(point) for point in pattern.wave],
        "extrusion": [_curve_point_payload(point) for point in pattern.extrusion],
        "settings": {
            "amplitude": float(pattern.settings.amplitude),
            "wavelength": float(pattern.settings.wavelength),
            "twist": float(pattern.settings.twist),
            "extrusion_phase_offset": float(pattern.settings.extrusion_phase_offset),
            "z_blend": pattern.settings.z_blend,
            "level_rim": pattern.settings.level_rim,
            "bottom_layers": pattern.settings.bottom_layers,
            "seam": pattern.settings.seam.value,
            "pinned_seam_angle": float(pattern.settings.pinned_seam_angle),
            "overlap_fraction": float(pattern.settings.overlap_fraction),
        },
    }
    if pattern.version >= 2:
        payload["settings"].update(
            follow_lobes=float(pattern.settings.follow_lobes),
            follow_coves=float(pattern.settings.follow_coves),
        )
    if pattern.version >= 3:
        payload["settings"].update(
            flow_lobes=float(pattern.settings.flow_lobes),
            flow_coves=float(pattern.settings.flow_coves),
        )
    if pattern.version >= 4:
        payload["settings"].update(
            profile_blend=pattern.settings.profile_blend,
            profile_flat_mm=float(pattern.settings.profile_flat_mm),
            profile_top_accent=float(pattern.settings.profile_top_accent),
            profile_blend_curve=pattern.settings.profile_blend_curve,
            profile_custom_low=float(pattern.settings.profile_custom_low),
            profile_custom_high=float(pattern.settings.profile_custom_high),
        )
    # False is the frozen engine default. Omitting it preserves every legacy
    # canonical pattern byte while explicit true remains reproducible.
    if pattern.settings.bottom_alternate:
        payload["settings"]["bottom_alternate"] = True
    # True is the frozen engine default (crown on when the top splits). Only the
    # explicit off state is serialized, so legacy canonical patterns stay
    # byte-identical.
    if not pattern.settings.follow_top_edge:
        payload["settings"]["follow_top_edge"] = False
    # One is the frozen engine contract. Omission preserves every existing
    # canonical pattern byte; an explicit expert override remains reproducible.
    if pattern.settings.top_follow_slope_multiplier != 1.0:
        payload["settings"]["top_follow_slope_multiplier"] = float(
            pattern.settings.top_follow_slope_multiplier
        )
    if pattern.settings.layer_skip_enabled:
        payload["settings"].update(
            layer_skip_enabled=True,
            layer_skip_start=pattern.settings.layer_skip_start,
            layer_skip_on=pattern.settings.layer_skip_on,
            layer_skip_off=pattern.settings.layer_skip_off,
            layer_skip_end=pattern.settings.layer_skip_end,
        )
    # "hollow" is the frozen engine default, so omitting the whole interior
    # group keeps every legacy canonical pattern byte-identical. A chosen
    # interior records all eight keys together — a solid form still carries the
    # infill sub-settings that were in effect, the way layer_skip records its
    # full group — so reopening a filled pattern restores every control.
    # The cost is the layer_skip precedent's cost, accepted deliberately: an
    # artist who tunes an infill and then switches back to hollow before saving
    # loses that tuning, because a hollow pattern writes no interior keys at all.
    if pattern.settings.interior != "hollow":
        payload["settings"].update(
            interior=pattern.settings.interior,
            solid_pattern=pattern.settings.solid_pattern,
            infill_pattern=pattern.settings.infill_pattern,
            infill_spacing_beads=float(pattern.settings.infill_spacing_beads),
            infill_angle_deg=float(pattern.settings.infill_angle_deg),
            infill_base_layers=pattern.settings.infill_base_layers,
            infill_cap_layers=pattern.settings.infill_cap_layers,
            infill_ramp_layers=pattern.settings.infill_ramp_layers,
        )
    # Stack pieces is off by default and then writes nothing, so every pattern
    # from before it existed keeps its canonical bytes.  On, it writes itself
    # and the nozzle length only where that differs from the 10 mm default —
    # the layer-rhythm precedent: a length typed and then switched off is not
    # kept, because with stacking off it shapes nothing.
    if pattern.settings.stack_pieces:
        payload["settings"]["stack_pieces"] = True
        if pattern.settings.nozzle_clearance_mm != DEFAULT_NOZZLE_CLEARANCE_MM:
            payload["settings"]["nozzle_clearance_mm"] = float(pattern.settings.nozzle_clearance_mm)
    # On is the frozen default; only a weave switched off writes its switch.
    if not pattern.settings.wave_on:
        payload["settings"]["wave_on"] = False
    # Keep the same number of waves: off is the frozen default and writes
    # nothing; only a weave that holds its count writes its switch.
    if pattern.settings.hold_wave_count:
        payload["settings"]["hold_wave_count"] = True
    # Rotate: zero is the frozen default and writes nothing, so every pattern
    # saved before it existed keeps its bytes; a turned weave writes its turn.
    if pattern.settings.rotate_deg != 0.0:
        payload["settings"]["rotate_deg"] = float(pattern.settings.rotate_deg)
    # Sharpness likewise: smooth is the frozen default and writes nothing.
    if pattern.settings.wave_sharp != 0.0:
        payload["settings"]["wave_sharp"] = float(pattern.settings.wave_sharp)
    payload["settings"].update(_phase_shaping_payload(pattern.settings))
    if pattern.wavelength_follows_nozzle is not None:
        payload["settings"]["wavelength_follows_nozzle"] = pattern.wavelength_follows_nozzle
    # One weave writes no key at all, so its file is the one 0.8.3 wrote.
    if pattern.extra_weaves:
        payload["extra_weaves"] = [_extra_weave_payload(extra) for extra in pattern.extra_weaves]
    for key in ("fade_in_layers", "fade_out_layers"):
        if getattr(pattern.settings, key):
            payload["settings"][key] = getattr(pattern.settings, key)
    if pattern.images:
        from clayline.image_relief import image_to_payload

        payload["images"] = [image_to_payload(image) for image in pattern.images]
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def pattern_from_json(text: str) -> Pattern:
    """Load strict versioned pattern JSON and reject ambiguous schemas."""

    if not isinstance(text, str):
        raise TypeError("pattern JSON must be text")
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError(f"invalid pattern JSON: {error.msg}") from error
    _require_object(payload, "pattern")
    _require_exact_keys(payload, _TOP_LEVEL_KEYS, "pattern", optional=_OPTIONAL_TOP_LEVEL_KEYS)
    if payload["schema"] != _PATTERN_SCHEMA:
        raise ValueError(f"unsupported pattern schema {payload['schema']!r}")
    version = _strict_int(payload["version"], "version")
    if version not in _PATTERN_VERSIONS:
        raise ValueError("unsupported pattern version")
    if payload["interpolation"] != _INTERPOLATION:
        raise ValueError("unsupported pattern interpolation")
    name = payload["name"]
    if name is not None and (not isinstance(name, str) or not name.strip()):
        raise ValueError("pattern name must be null or non-blank text")
    seed = payload["seed"]
    if seed is not None:
        seed = _valid_seed(seed)
    settings_payload = payload["settings"]
    _require_object(settings_payload, "settings")
    settings_keys = (
        _SETTINGS_KEYS_V1
        if version == 1
        else _SETTINGS_KEYS_V2
        if version == 2
        else _SETTINGS_KEYS_V3
        if version == 3
        else _SETTINGS_KEYS_V4
    )
    actual_settings_keys = set(settings_payload)
    if not settings_keys <= actual_settings_keys <= settings_keys | _OPTIONAL_SETTINGS_KEYS:
        _require_exact_keys(
            settings_payload,
            settings_keys,
            "settings",
            optional=_OPTIONAL_SETTINGS_KEYS,
        )
    if "bottom_outward" in settings_payload:
        # Ignored, but still a switch: a file that holds anything else is damaged.
        _strict_bool(settings_payload["bottom_outward"], "settings.bottom_outward")
    settings = WeaveSettings(
        amplitude=_strict_number(settings_payload["amplitude"], "settings.amplitude"),
        wavelength=_strict_number(settings_payload["wavelength"], "settings.wavelength"),
        twist=_strict_number(settings_payload["twist"], "settings.twist"),
        extrusion_phase_offset=_strict_number(
            settings_payload["extrusion_phase_offset"], "settings.extrusion_phase_offset"
        ),
        z_blend=_strict_bool(settings_payload["z_blend"], "settings.z_blend"),
        follow_top_edge=(
            True
            if "follow_top_edge" not in settings_payload
            else _strict_bool(settings_payload["follow_top_edge"], "settings.follow_top_edge")
        ),
        top_follow_slope_multiplier=(
            1.0
            if "top_follow_slope_multiplier" not in settings_payload
            else _strict_number(
                settings_payload["top_follow_slope_multiplier"],
                "settings.top_follow_slope_multiplier",
            )
        ),
        level_rim=_strict_bool(settings_payload["level_rim"], "settings.level_rim"),
        bottom_layers=_strict_int(settings_payload["bottom_layers"], "settings.bottom_layers"),
        bottom_alternate=(
            False
            if "bottom_alternate" not in settings_payload
            else _strict_bool(settings_payload["bottom_alternate"], "settings.bottom_alternate")
        ),
        seam=SeamPolicy(_strict_text(settings_payload["seam"], "settings.seam")),
        pinned_seam_angle=_strict_number(
            settings_payload["pinned_seam_angle"], "settings.pinned_seam_angle"
        ),
        overlap_fraction=_strict_number(
            settings_payload["overlap_fraction"], "settings.overlap_fraction"
        ),
        follow_lobes=(
            1.0
            if version == 1
            else _strict_number(settings_payload["follow_lobes"], "settings.follow_lobes")
        ),
        follow_coves=(
            1.0
            if version == 1
            else _strict_number(settings_payload["follow_coves"], "settings.follow_coves")
        ),
        flow_lobes=(
            1.0
            if version < 3
            else _strict_number(settings_payload["flow_lobes"], "settings.flow_lobes")
        ),
        flow_coves=(
            1.0
            if version < 3
            else _strict_number(settings_payload["flow_coves"], "settings.flow_coves")
        ),
        profile_blend=(
            False
            if version < 4
            else _strict_bool(settings_payload["profile_blend"], "settings.profile_blend")
        ),
        profile_flat_mm=(
            10.0
            if version < 4
            else _strict_number(settings_payload["profile_flat_mm"], "settings.profile_flat_mm")
        ),
        profile_top_accent=(
            1.5
            if version < 4
            else _strict_number(
                settings_payload["profile_top_accent"], "settings.profile_top_accent"
            )
        ),
        profile_blend_curve=(
            "ease"
            if version < 4
            else _strict_text(
                settings_payload["profile_blend_curve"], "settings.profile_blend_curve"
            )
        ),
        profile_custom_low=(
            0.25
            if version < 4
            else _strict_number(
                settings_payload["profile_custom_low"], "settings.profile_custom_low"
            )
        ),
        profile_custom_high=(
            0.75
            if version < 4
            else _strict_number(
                settings_payload["profile_custom_high"], "settings.profile_custom_high"
            )
        ),
        layer_skip_enabled=(
            False
            if "layer_skip_enabled" not in settings_payload
            else _strict_bool(settings_payload["layer_skip_enabled"], "settings.layer_skip_enabled")
        ),
        layer_skip_start=(
            0
            if "layer_skip_start" not in settings_payload
            else _strict_int(settings_payload["layer_skip_start"], "settings.layer_skip_start")
        ),
        layer_skip_on=(
            2
            if "layer_skip_on" not in settings_payload
            else _strict_int(settings_payload["layer_skip_on"], "settings.layer_skip_on")
        ),
        layer_skip_off=(
            2
            if "layer_skip_off" not in settings_payload
            else _strict_int(settings_payload["layer_skip_off"], "settings.layer_skip_off")
        ),
        layer_skip_end=(
            0
            if "layer_skip_end" not in settings_payload
            else _strict_int(settings_payload["layer_skip_end"], "settings.layer_skip_end")
        ),
        interior=(
            "hollow"
            if "interior" not in settings_payload
            else _strict_text(settings_payload["interior"], "settings.interior")
        ),
        solid_pattern=(
            "crossing"
            if "solid_pattern" not in settings_payload
            else _strict_text(settings_payload["solid_pattern"], "settings.solid_pattern")
        ),
        infill_pattern=(
            "lines"
            if "infill_pattern" not in settings_payload
            else _strict_text(settings_payload["infill_pattern"], "settings.infill_pattern")
        ),
        infill_spacing_beads=(
            3.0
            if "infill_spacing_beads" not in settings_payload
            else _strict_number(
                settings_payload["infill_spacing_beads"], "settings.infill_spacing_beads"
            )
        ),
        infill_angle_deg=(
            45.0
            if "infill_angle_deg" not in settings_payload
            else _strict_number(settings_payload["infill_angle_deg"], "settings.infill_angle_deg")
        ),
        infill_base_layers=(
            0
            if "infill_base_layers" not in settings_payload
            else _strict_int(settings_payload["infill_base_layers"], "settings.infill_base_layers")
        ),
        infill_cap_layers=(
            0
            if "infill_cap_layers" not in settings_payload
            else _strict_int(settings_payload["infill_cap_layers"], "settings.infill_cap_layers")
        ),
        infill_ramp_layers=(
            3
            if "infill_ramp_layers" not in settings_payload
            else _strict_int(settings_payload["infill_ramp_layers"], "settings.infill_ramp_layers")
        ),
        stack_pieces=(
            False
            if "stack_pieces" not in settings_payload
            else _strict_bool(settings_payload["stack_pieces"], "settings.stack_pieces")
        ),
        nozzle_clearance_mm=(
            DEFAULT_NOZZLE_CLEARANCE_MM
            if "nozzle_clearance_mm" not in settings_payload
            else _strict_number(
                settings_payload["nozzle_clearance_mm"], "settings.nozzle_clearance_mm"
            )
        ),
        wave_on=(
            True
            if "wave_on" not in settings_payload
            else _strict_bool(settings_payload["wave_on"], "settings.wave_on")
        ),
        hold_wave_count=(
            False
            if "hold_wave_count" not in settings_payload
            else _strict_bool(settings_payload["hold_wave_count"], "settings.hold_wave_count")
        ),
        rotate_deg=(
            0.0
            if "rotate_deg" not in settings_payload
            else _strict_number(settings_payload["rotate_deg"], "settings.rotate_deg")
        ),
        wave_sharp=(
            0.0
            if "wave_sharp" not in settings_payload
            else _strict_number(settings_payload["wave_sharp"], "settings.wave_sharp")
        ),
        **_phase_shaping_from(settings_payload, "settings"),
        fade_in_layers=_strict_int(settings_payload.get("fade_in_layers", 0), "fade_in_layers"),
        fade_out_layers=_strict_int(settings_payload.get("fade_out_layers", 0), "fade_out_layers"),
    )
    return Pattern(
        wave=_curve_from_payload(payload["wave"], "wave"),
        extrusion=_curve_from_payload(payload["extrusion"], "extrusion"),
        settings=settings,
        interpolation=payload["interpolation"],
        version=version,
        name=name,
        seed=seed,
        wavelength_follows_nozzle=(
            None
            if "wavelength_follows_nozzle" not in settings_payload
            else _strict_bool(
                settings_payload["wavelength_follows_nozzle"],
                "settings.wavelength_follows_nozzle",
            )
        ),
        extra_weaves=(
            ()
            if "extra_weaves" not in payload
            else _extra_weaves_from_payload(payload["extra_weaves"])
        ),
        images=_images_from_payload(payload.get("images", [])),
    )


def _images_from_payload(value: Any) -> tuple:
    from clayline.image_relief import image_from_payload

    if not isinstance(value, list) or len(value) > 3:
        raise ValueError("Images must be an array with up to three images")
    return tuple(image_from_payload(item) for item in value)


def load_pattern(value: Pattern | str | Path) -> Pattern:
    """Resolve a Pattern, JSON text/path, wave preset, or fitted texture preset."""

    if isinstance(value, Pattern):
        return value
    if isinstance(value, Path):
        return pattern_from_json(value.read_text(encoding="utf-8"))
    if not isinstance(value, str):
        raise TypeError("pattern must be a Pattern, preset name, JSON text, or JSON path")
    stripped = value.strip()
    if stripped.startswith("{"):
        return pattern_from_json(stripped)
    path = Path(value)
    if path.is_file():
        return pattern_from_json(path.read_text(encoding="utf-8"))
    from clayline.textures import is_texture_preset, load_texture_preset

    if is_texture_preset(value):
        return load_texture_preset(value)
    return preset_pattern(value)


@lru_cache(maxsize=128)
def _curve(points: tuple[CurvePoint, ...], sharp: float = 0.0) -> _PeriodicCurve:
    """The periodic cubic through ``points``, ``sharp`` of the way to straight lines.

    Each piece is a cubic set by the height and slope at its two ends.  A
    straight line between two points is the same piece with both end slopes
    equal to the line's own, so Sharpness (requested 2026-12-10) builds each
    piece with its end slopes ``(1 - sharp)`` of the smooth curve's and
    ``sharp`` of its own line's: exactly that blend of the two curves, and
    still a cubic, so every exact average taken of it still holds.  A point
    then has one slope arriving and another leaving, which is the corner.
    The blend stays inside the region where a piece never passes its two
    ends, so the curve still never overshoots its points.  At 0 it is today's
    curve, built by today's own arithmetic.
    """
    if len(points) < 2:
        raise ValueError("a periodic curve needs at least two control points")
    nodes = tuple(point.u for point in points)
    values = tuple(point.value for point in points)
    if nodes != tuple(sorted(nodes)) or len(nodes) != len(set(nodes)):
        raise ValueError("periodic curve points must have unique ascending u values")

    count = len(points)
    widths = tuple(
        (nodes[(index + 1) % count] + (1.0 if index == count - 1 else 0.0)) - nodes[index]
        for index in range(count)
    )
    slopes = tuple(
        (values[(index + 1) % count] - values[index]) / widths[index] for index in range(count)
    )
    derivatives = tuple(
        _pchip_derivative(
            widths[(index - 1) % count],
            widths[index],
            slopes[(index - 1) % count],
            slopes[index],
        )
        for index in range(count)
    )
    segments = []
    for index in range(count):
        y0 = values[index]
        y1 = values[(index + 1) % count]
        h = widths[index]
        m0 = derivatives[index]
        m1 = derivatives[(index + 1) % count]
        if sharp != 0.0:
            # Toward this piece's own straight line; skipped at 0, so a smooth
            # wave keeps today's bits exactly.
            m0 = (1.0 - sharp) * m0 + sharp * slopes[index]
            m1 = (1.0 - sharp) * m1 + sharp * slopes[index]
        segments.append(
            _Segment(
                x0=nodes[index],
                h=h,
                a=y0,
                b=h * m0,
                c=-3.0 * y0 + 3.0 * y1 - 2.0 * h * m0 - h * m1,
                d=2.0 * y0 - 2.0 * y1 + h * m0 + h * m1,
            )
        )
    period_integral = math.fsum(
        segment.integral_between(segment.x0, segment.x0 + segment.h) for segment in segments
    )
    return _PeriodicCurve(nodes=nodes, segments=tuple(segments), period_integral=period_integral)


def _pchip_derivative(h_previous: float, h_next: float, d_previous: float, d_next: float) -> float:
    if d_previous == 0.0 or d_next == 0.0 or d_previous * d_next <= 0.0:
        return 0.0
    weight_previous = 2.0 * h_next + h_previous
    weight_next = h_next + 2.0 * h_previous
    return (weight_previous + weight_next) / (weight_previous / d_previous + weight_next / d_next)


def _segments_over_unit_interval(curve: _PeriodicCurve) -> tuple[_Segment, ...]:
    pieces: list[_Segment] = []
    last = curve.segments[-1]
    if curve.nodes[0] > 0.0:
        pieces.append(
            _Segment(
                x0=last.x0 - 1.0,
                h=last.h,
                a=last.a,
                b=last.b,
                c=last.c,
                d=last.d,
            )
        )
    pieces.extend(curve.segments[:-1])
    pieces.append(last)
    return tuple(pieces)


def _points(values: tuple[tuple[float, float], ...]) -> tuple[CurvePoint, ...]:
    return tuple(CurvePoint(u, value) for u, value in values)


def _wave_crest_phase(
    wave: tuple[CurvePoint, ...], *, lowest: bool = False, sharp: float = 0.0
) -> float:
    """Cycle position of the wave's outward crest; 0.25 for a flat wave.

    ``lowest=True`` finds the trough (argmin) instead of the crest
    (argmax) — the trough-boost variant.  A flat wave then returns 0.75
    (0.25 + 0.5), trough-boost's legacy placement.  ``sharp`` is the weave's
    Sharpness, so the crest is found on the wave as it prints.
    """
    u = np.linspace(0.0, 1.0, 2048, endpoint=False)
    values = np.asarray(evaluate_curve(wave, u, sharp=sharp), dtype=np.float64)
    if float(values.max() - values.min()) <= 1e-9:
        return 0.75 if lowest else 0.25
    index = int(np.argmin(values)) if lowest else int(np.argmax(values))
    return float(u[index])


def _sampled_wave(function: Any, *, count: int) -> tuple[CurvePoint, ...]:
    return tuple(CurvePoint(index / count, function(index / count)) for index in range(count))


def _noise_value(seed: int, index: int) -> float:
    message = f"clayline-weave-noise-v1:{seed}:{index}".encode()
    integer = int.from_bytes(hashlib.sha256(message).digest()[:8], "big")
    return integer / ((1 << 64) - 1) * 2.0 - 1.0


def _valid_seed(value: Any) -> int:
    seed = _strict_int(value, "seed")
    if seed < 0 or seed > (1 << 63) - 1:
        raise ValueError("seed must be in [0, 2^63 - 1]")
    return seed


def _curve_point_payload(point: CurvePoint) -> dict[str, float]:
    return {"u": float(point.u), "value": float(point.value)}


def _extra_weave_payload(extra: ExtraWeave) -> dict[str, Any]:
    settings: dict[str, Any] = {
        "amplitude": float(extra.amplitude),
        "wavelength": float(extra.wavelength),
        "twist": float(extra.twist),
        "extrusion_phase_offset": float(extra.extrusion_phase_offset),
        "follow_lobes": float(extra.follow_lobes),
        "follow_coves": float(extra.follow_coves),
    }
    # Optional keys follow Weave 1's rule: written only when set, so a plain
    # extra weave reads the same however it was made.  Clay along the wall is
    # written only when it moves the clay, so every extra weave saved before
    # it was the weave's own keeps its bytes.
    if extra.flow_lobes != 1.0:
        settings["flow_lobes"] = float(extra.flow_lobes)
    if extra.flow_coves != 1.0:
        settings["flow_coves"] = float(extra.flow_coves)
    if extra.layer_skip_enabled:
        settings.update(
            layer_skip_enabled=True,
            layer_skip_start=extra.layer_skip_start,
            layer_skip_on=extra.layer_skip_on,
            layer_skip_off=extra.layer_skip_off,
            layer_skip_end=extra.layer_skip_end,
        )
    if extra.wavelength_follows_nozzle:
        settings["wavelength_follows_nozzle"] = True
    if not extra.wave_on:
        settings["wave_on"] = False
    if extra.hold_wave_count:
        settings["hold_wave_count"] = True
    if extra.rotate_deg != 0.0:
        settings["rotate_deg"] = float(extra.rotate_deg)
    if extra.wave_sharp != 0.0:
        settings["wave_sharp"] = float(extra.wave_sharp)
    settings.update(_phase_shaping_payload(extra))
    for key in ("fade_in_layers", "fade_out_layers"):
        if getattr(extra, key):
            settings[key] = getattr(extra, key)
    return {
        "name": extra.name,
        "seed": extra.seed,
        "wave": [_curve_point_payload(point) for point in extra.wave],
        "extrusion": [_curve_point_payload(point) for point in extra.extrusion],
        "settings": settings,
    }


def _extra_weaves_from_payload(value: Any) -> tuple[ExtraWeave, ...]:
    if not isinstance(value, list):
        raise ValueError("extra_weaves must be an array of weaves")
    if not value:
        raise ValueError(
            "A pattern with only its own weave leaves extra_weaves out; "
            "an empty list of extra weaves is not one Clayline writes."
        )
    if len(value) > MAX_EXTRA_WEAVES:
        raise ValueError(TOO_MANY_EXTRA_WEAVES)
    return tuple(
        _extra_weave_from_payload(item, f"extra_weaves[{index}]")
        for index, item in enumerate(value)
    )


def _extra_weave_from_payload(value: Any, label: str) -> ExtraWeave:
    _require_object(value, label)
    _require_exact_keys(value, _EXTRA_WEAVE_KEYS, label)
    name = value["name"]
    if name is not None and (not isinstance(name, str) or not name.strip()):
        raise ValueError(f"{label}.name must be null or non-blank text")
    seed = value["seed"]
    if seed is not None:
        seed = _valid_seed(seed)
    settings = value["settings"]
    settings_label = f"{label}.settings"
    _require_object(settings, settings_label)
    _require_exact_keys(
        settings,
        _EXTRA_WEAVE_SETTINGS_KEYS,
        settings_label,
        optional=_OPTIONAL_EXTRA_WEAVE_SETTINGS_KEYS,
    )
    skip_keys = _EXTRA_WEAVE_SKIP_KEYS & set(settings)
    if skip_keys and skip_keys != _EXTRA_WEAVE_SKIP_KEYS:
        missing = ", ".join(sorted(_EXTRA_WEAVE_SKIP_KEYS - skip_keys))
        raise ValueError(f"{settings_label} schema mismatch: missing {missing}")

    def number(key: str) -> float:
        return _strict_number(settings[key], f"{settings_label}.{key}")

    def skip_count(key: str, default: int) -> int:
        if not skip_keys:
            return default
        return _strict_int(settings[key], f"{settings_label}.{key}")

    return ExtraWeave(
        wave=_curve_from_payload(value["wave"], f"{label}.wave"),
        extrusion=_curve_from_payload(value["extrusion"], f"{label}.extrusion"),
        amplitude=number("amplitude"),
        wavelength=number("wavelength"),
        twist=number("twist"),
        extrusion_phase_offset=number("extrusion_phase_offset"),
        follow_lobes=number("follow_lobes"),
        follow_coves=number("follow_coves"),
        flow_lobes=1.0 if "flow_lobes" not in settings else number("flow_lobes"),
        flow_coves=1.0 if "flow_coves" not in settings else number("flow_coves"),
        layer_skip_enabled=(
            False
            if not skip_keys
            else _strict_bool(
                settings["layer_skip_enabled"], f"{settings_label}.layer_skip_enabled"
            )
        ),
        layer_skip_start=skip_count("layer_skip_start", 0),
        layer_skip_on=skip_count("layer_skip_on", 2),
        layer_skip_off=skip_count("layer_skip_off", 2),
        layer_skip_end=skip_count("layer_skip_end", 0),
        fade_in_layers=_strict_int(settings.get("fade_in_layers", 0), "fade_in_layers"),
        fade_out_layers=_strict_int(settings.get("fade_out_layers", 0), "fade_out_layers"),
        wavelength_follows_nozzle=(
            False
            if "wavelength_follows_nozzle" not in settings
            else _strict_bool(
                settings["wavelength_follows_nozzle"],
                f"{settings_label}.wavelength_follows_nozzle",
            )
        ),
        wave_on=(
            True
            if "wave_on" not in settings
            else _strict_bool(settings["wave_on"], f"{settings_label}.wave_on")
        ),
        hold_wave_count=(
            False
            if "hold_wave_count" not in settings
            else _strict_bool(settings["hold_wave_count"], f"{settings_label}.hold_wave_count")
        ),
        rotate_deg=0.0 if "rotate_deg" not in settings else number("rotate_deg"),
        wave_sharp=0.0 if "wave_sharp" not in settings else number("wave_sharp"),
        **_phase_shaping_from(settings, settings_label),
        name=name,
        seed=seed,
    )


def _phase_shaping_payload(settings: Any) -> dict[str, Any]:
    """One weave's Lean and Stretch as its JSON holds them: only what is set.

    Lean is written when it is not 0; Stretch's three keys together, when it
    is on, and none of them when it is off (requested 2026-12-10).
    """

    payload: dict[str, Any] = {}
    if settings.rotate_design and settings.rotate_deg:
        payload["rotate_design"] = True
    if settings.band_spacing_mm is not None:
        payload["band_spacing_mm"] = settings.band_spacing_mm
    if settings.wave_lean != 0.0:
        payload["wave_lean"] = float(settings.wave_lean)
    if settings.stretch_mode is not None:
        payload["stretch_mode"] = settings.stretch_mode
        payload["stretch_ratio"] = float(settings.stretch_ratio)
        payload["stretch_repeats"] = int(settings.stretch_repeats)
    if settings.swell_mode is not None:
        payload["swell_mode"] = settings.swell_mode
        payload["swell_axis"] = settings.swell_axis
        payload["swell_amount"] = float(settings.swell_amount)
        payload["swell_repeats"] = int(settings.swell_repeats)
    if settings.twirl_mode is not None:
        payload["twirl_mode"] = settings.twirl_mode
        payload["twirl_amount"] = float(settings.twirl_amount)
        payload["twirl_repeats"] = int(settings.twirl_repeats)
    return payload


def _phase_shaping_from(settings: dict[str, Any], label: str) -> dict[str, Any]:
    """One weave's Lean and Stretch read back; Stretch is all three keys or none."""

    found: dict[str, Any] = {}
    if "rotate_design" in settings:
        found["rotate_design"] = _strict_bool(settings["rotate_design"], f"{label}.rotate_design")
    if "band_spacing_mm" in settings:
        found["band_spacing_mm"] = _strict_number(
            settings["band_spacing_mm"], f"{label}.band_spacing_mm"
        )
    if "wave_lean" in settings:
        found["wave_lean"] = _strict_number(settings["wave_lean"], f"{label}.wave_lean")
    present = [key for key in _STRETCH_KEYS if key in settings]
    if present and len(present) != len(_STRETCH_KEYS):
        missing = ", ".join(key for key in _STRETCH_KEYS if key not in settings)
        raise ValueError(f"{label} sets Stretch without {missing}")
    if present:
        mode = settings["stretch_mode"]
        if not isinstance(mode, str):
            raise ValueError(f"{label}.stretch_mode must be a string")
        found["stretch_mode"] = mode
        found["stretch_ratio"] = _strict_number(settings["stretch_ratio"], f"{label}.stretch_ratio")
        found["stretch_repeats"] = _strict_int(
            settings["stretch_repeats"], f"{label}.stretch_repeats"
        )
    present = [key for key in _SWELL_KEYS if key in settings]
    if present and len(present) != len(_SWELL_KEYS):
        missing = ", ".join(key for key in _SWELL_KEYS if key not in settings)
        raise ValueError(f"{label} sets Swell without {missing}")
    if present:
        for key in ("swell_mode", "swell_axis"):
            if not isinstance(settings[key], str):
                raise ValueError(f"{label}.{key} must be a string")
            found[key] = settings[key]
        found["swell_amount"] = _strict_number(settings["swell_amount"], f"{label}.swell_amount")
        found["swell_repeats"] = _strict_int(settings["swell_repeats"], f"{label}.swell_repeats")
    present = [key for key in _TWIRL_KEYS if key in settings]
    if present and len(present) != len(_TWIRL_KEYS):
        missing = ", ".join(key for key in _TWIRL_KEYS if key not in settings)
        raise ValueError(f"{label} sets Twirl without {missing}")
    if present:
        if not isinstance(settings["twirl_mode"], str):
            raise ValueError(f"{label}.twirl_mode must be a string")
        found["twirl_mode"] = settings["twirl_mode"]
        found["twirl_amount"] = _strict_number(settings["twirl_amount"], f"{label}.twirl_amount")
        found["twirl_repeats"] = _strict_int(settings["twirl_repeats"], f"{label}.twirl_repeats")
    return found


def _curve_from_payload(value: Any, label: str) -> tuple[CurvePoint, ...]:
    if not isinstance(value, list):
        raise ValueError(f"{label} must be an array of control points")
    points = []
    for index, item in enumerate(value):
        point_label = f"{label}[{index}]"
        _require_object(item, point_label)
        _require_exact_keys(item, _CURVE_KEYS, point_label)
        points.append(
            CurvePoint(
                _strict_number(item["u"], f"{point_label}.u"),
                _strict_number(item["value"], f"{point_label}.value"),
            )
        )
    return tuple(points)


def _require_object(value: Any, label: str) -> None:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")


def _require_exact_keys(
    value: dict[str, Any],
    expected: set[str],
    label: str,
    *,
    optional: set[str] = frozenset(),
) -> None:
    actual = set(value)
    if not expected <= actual <= expected | optional:
        missing = sorted(expected - actual)
        unknown = sorted(actual - expected - optional)
        details = []
        if missing:
            details.append(f"missing {', '.join(missing)}")
        if unknown:
            details.append(f"unknown {', '.join(unknown)}")
        raise ValueError(f"{label} schema mismatch: {'; '.join(details)}")


def _strict_number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{label} must be finite")
    return number


def _strict_int(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{label} must be an integer")
    return value


def _strict_bool(value: Any, label: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{label} must be true or false")
    return value


def _strict_text(value: Any, label: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} must be text")
    return value


def _readonly_array(value: ArrayLike, *, columns: int, label: str) -> FloatArray:
    contiguous = np.ascontiguousarray(value, dtype=np.float64)
    array = np.frombuffer(contiguous.tobytes(), dtype=np.float64)
    if contiguous.ndim == 2:
        array = array.reshape(contiguous.shape)
    if array.ndim != 2 or array.shape[1] != columns:
        raise ValueError(f"{label} must have shape (n, {columns})")
    if not np.isfinite(array).all():
        raise ValueError(f"{label} must be finite")
    return array


def _readonly_vector(value: ArrayLike, *, label: str) -> FloatArray:
    contiguous = np.ascontiguousarray(value, dtype=np.float64)
    array = np.frombuffer(contiguous.tobytes(), dtype=np.float64)
    if array.ndim != 1:
        raise ValueError(f"{label} must have shape (n,)")
    if not np.isfinite(array).all():
        raise ValueError(f"{label} must be finite")
    return array


__all__ = [
    "FLOW_HOLD_HIGH",
    "FLOW_HOLD_LOW",
    "ModulatedRing",
    "average_curve",
    "average_curve_spans",
    "evaluate_curve",
    "evaluate_wave",
    "extrusion_preset",
    "has_clay_track",
    "has_wall_clay",
    "held_flow",
    "held_phase_shift",
    "load_pattern",
    "modulate_ring",
    "pattern_from_json",
    "pattern_push",
    "pattern_to_json",
    "preset_pattern",
    "printed_extra_numbers",
    "printed_weaves",
    "profile_amplitude_scale",
    "profile_blend_progress",
    "ring_amplitude_scale",
    "ring_curvature_scales",
    "ring_extrusion_scale",
    "ring_phase",
    "ring_wave_count",
    "settings_wave_count",
    "shapes_clay",
    "sharp_corner_points",
    "spiral_stand_ins",
    "turned_phase",
    "turned_wave_count",
    "unheld_wave_count",
    "wall_face_has_curves",
    "wall_turned_height",
    "weave_climb",
]
