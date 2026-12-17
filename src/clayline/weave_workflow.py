"""Immutable one-true Stage-B result for Weave mesh forms."""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, replace
from itertools import pairwise
from pathlib import Path
from typing import TYPE_CHECKING

from clayline.emit import (
    DEFAULT_WET_DENSITY_G_CM3,
    EmissionMotion,
    EmissionSettings,
    PreparedEmission,
    emit_gcode_with_motion_lines,
    prepare_emission,
)
from clayline.form_stack import build_form_move_stream
from clayline.lead_in import LaidLeadIn, LeadInError, LeadInRing, lay_lead_in
from clayline.lint import LintReport, lint_gcode
from clayline.models import (
    Move,
    MoveKind,
    MoveStream,
    Point,
    Profile,
    Severity,
    Warning,
    deposition_run_key,
)
from clayline.preview import PreviewOptions, write_plan_png, write_toolpath_html
from clayline.profiles import emission_defaults, load_profile
from clayline.report import JobReport, build_report, write_report
from clayline.support_models import SupportSettings, parse_support_settings
from clayline.support_primary import SupportedVaseWall, supported_vase_wall
from clayline.wave import load_pattern
from clayline.weave_emergence import with_pieces_apart_warnings
from clayline.weave_models import FormWarningCode, Pattern, SlicedForm
from clayline.weave_range import (
    LAYER_RANGE_SEMANTICS,
    LayerRangeInput,
    bottom_disabled_hint,
    interior_disabled_hint,
    layer_range_payload,
    select_layer_range,
    trim_leading_empty_layers,
    trim_leading_unprinted_layers,
)
from clayline.weave_restore_codec import (
    PATTERN_PARAMETER,
    RESTORE_CAPSULE_PARAMETER,
    chunk_parameter_value,
    encode_restore_capsule,
    pattern_header_projection,
)
from clayline.weave_zblend import (
    ZBlendPath,
    build_zblend_path,
    top_follow_rounding_slope,
    vase_floor,
)
from clayline.work_cancel import check_cancelled

if TYPE_CHECKING:
    from clayline.support_analysis import SupportAnalysis

# The one final-check finding a Weave job can repair instead of refusing: the
# shaped rim climbs a shade too steeply once its coordinates are written down.
TOP_FOLLOW_CLIMB_CODE = "weave_top_follow_slope"
# Strictly bounded, like the Draw settle path's selective recovery: at most
# three rebuilds, each giving back twice the climb of the one before.
MAX_CLIMB_REPAIR_REBUILDS = 3
# How many times the final check may end a curtain lower and lay the path
# again before the job is refused. One is enough in practice: a curtain is
# already ended, while it is laid, below any course that would not stand.
MAX_CURTAIN_SHORTENINGS = 3


class WeaveWorkflowError(ValueError):
    """Raised when a Weave result cannot be built or reused safely."""


class SupportPlanRefused(WeaveWorkflowError):
    """The candidate can be inspected, but it cannot be exported."""

    def __init__(
        self,
        message: str,
        analysis: SupportAnalysis | None = None,
        *,
        retryable: bool = False,
        draft: PreparedWeaveResult | None = None,
    ) -> None:
        super().__init__(message)
        self.analysis = analysis
        self.retryable = retryable
        self.draft = draft


class TopFollowClimbRefused(WeaveWorkflowError):
    """The final check still refuses this job over its written climb.

    Raised only once the bounded repair in :func:`finalize_weave_result` has
    either exhausted its rebuild budget or found nothing to ease (no shaped
    rim, or no recipe to replay). A caller that wants to offer a way out
    (Layer 3: lower the reach a notch and rebuild) can catch this
    specifically instead of parsing the message.
    """


@dataclass(frozen=True, slots=True)
class WeaveEmission:
    """Exact shared stream, trace, bytes, and independent lint result."""

    stream: MoveStream
    settings: EmissionSettings
    prepared: PreparedEmission
    gcode: str
    lint_report: LintReport
    # W17 sidecar (additive, default-empty): 1-based line number of each
    # EmissionMotion's rendered line, in prepared-event order. Never encoded
    # into the emitted bytes.
    motion_line_numbers: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if self.prepared.source_stream is not self.stream:
            raise WeaveWorkflowError("prepared trace lost the exact Weave MoveStream identity")
        if self.prepared.settings != self.settings:
            raise WeaveWorkflowError("prepared trace settings differ from Weave emission settings")


@dataclass(frozen=True, slots=True)
class WeaveRebuildRecipe:
    """Exactly what :func:`prepare_weave_result` was given, kept for a rebuild.

    Every value here is already resolved — the loaded pattern, the resolved
    profile, and the job id the first build realized — so replaying it is a
    pure function of the same inputs and reproduces the same bytes.  The
    ``sliced`` form is the one handed in, before any range selection, because
    that selection is part of what has to be replayed.
    """

    sliced: SlicedForm
    pattern: Pattern
    profile: Profile
    profile_prime_mm: float | None
    profile_end_early_mm: float | None
    flow_multiplier: float
    wet_density_g_cm3: float
    prime_mm: float | None
    end_early_mm: float | None
    start_charge_e: float | None
    reproducible: bool
    job_id: str
    layer_range: LayerRangeInput
    top_follow_slope_headroom: float
    keep_clay_flowing: bool = False
    support_settings: SupportSettings | None = None
    lead_in: LeadInRing | None = None


@dataclass(frozen=True, slots=True)
class ClimbRepair:
    """What the bounded climb repair did, for callers that must follow it.

    ``prepared`` is the eased trace that was finalized, which is NOT the
    object the caller handed to :func:`finalize_weave_result`.  Anything
    showing the artist a preview has to switch to this one, or the picture on
    screen stops being the file that downloads.
    """

    rebuilds: int
    slope_headroom: float
    prepared: PreparedWeaveResult

    def __post_init__(self) -> None:
        if self.rebuilds < 1 or self.rebuilds > MAX_CLIMB_REPAIR_REBUILDS:
            raise WeaveWorkflowError("a climb repair records between one and three rebuilds")
        if not math.isfinite(self.slope_headroom) or self.slope_headroom <= 0.0:
            raise WeaveWorkflowError("a climb repair gives back a finite, positive climb")


@dataclass(frozen=True, slots=True)
class WeaveResult:
    """One frozen M11 result used by API, CLI, report, preview, and export."""

    sliced: SlicedForm
    pattern: Pattern
    profile: Profile
    emission: WeaveEmission
    job_report: JobReport
    zblend_path: ZBlendPath | None = None
    # Present only when the final check rejected the first build's climb and
    # an eased rebuild was accepted in its place.  ``None`` on every job that
    # passed the first time, which is every job that passes today.
    climb_repair: ClimbRepair | None = None
    support_settings: SupportSettings | None = None
    support_repair: PreparedWeaveResult | None = None

    @property
    def warnings(self) -> tuple[Warning, ...]:
        return self.emission.stream.warnings

    @property
    def settings(self) -> EmissionSettings:
        """Expose the frozen settings used by every result artifact."""

        return self.emission.settings

    def report(self) -> JobReport:
        return self.job_report

    def preview(
        self,
        path: str | Path,
        *,
        options: PreviewOptions | None = None,
    ) -> Path:
        return write_toolpath_html(
            path,
            self.emission.stream,
            self.profile,
            settings=self.emission.settings,
            prepared=self.emission.prepared,
            options=options,
        )

    def plan_png(
        self,
        path: str | Path,
        *,
        options: PreviewOptions | None = None,
    ) -> Path:
        return write_plan_png(
            path,
            self.emission.stream,
            self.profile,
            settings=self.emission.settings,
            prepared=self.emission.prepared,
            options=options,
        )

    def write_gcode(
        self,
        path: str | Path,
        *,
        profile: str | Path | Profile | None = None,
        flow: float | None = None,
    ) -> Path:
        if profile is not None:
            requested = profile if isinstance(profile, Profile) else load_profile(profile)
            if requested != self.profile:
                raise WeaveWorkflowError(
                    "profile is fixed by mesh placement and modulation; rebuild from load_mesh "
                    "with the requested profile"
                )
        if flow is not None and not math.isclose(
            float(flow), self.emission.settings.flow_multiplier, rel_tol=0.0, abs_tol=1e-12
        ):
            raise WeaveWorkflowError(
                "flow is fixed when the immutable WeaveResult is built; rebuild with that flow"
            )
        output = Path(path).expanduser().resolve()
        if output.suffix.lower() != ".gcode":
            output = output.with_suffix(".gcode")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(self.emission.gcode, encoding="utf-8")
        return output

    def write_report(self, path: str | Path) -> Path:
        return write_report(path, self.job_report)


@dataclass(frozen=True, slots=True)
class _SupportSource:
    stream: MoveStream
    vase_wall: SupportedVaseWall | None
    helical_stream: MoveStream | None
    reference_stream: MoveStream | None = None
    reference_helical_stream: MoveStream | None = None


@dataclass(frozen=True, slots=True)
class PreparedWeaveResult:
    """Exact Stage-B geometry awaiting audited artifact finalization.

    The browser may render ``prepared`` immediately after pointer release.
    :func:`finalize_weave_result` then retains these exact ``stream`` and
    ``prepared`` objects while owned-core emission, independent lint, and the
    report finish.  This makes the W9.3 visible-settle deadline independent of
    artifact serialization without introducing a second geometry path.
    """

    sliced: SlicedForm
    pattern: Pattern
    profile: Profile
    stream: MoveStream
    settings: EmissionSettings
    prepared: PreparedEmission
    zblend_path: ZBlendPath | None = None
    # How this trace was built, so the final check can ask for one eased
    # rebuild instead of refusing the job.  Never used on a job that passes.
    rebuild: WeaveRebuildRecipe | None = None
    support_settings: SupportSettings | None = None
    support_error: str | None = None
    support_source: _SupportSource | None = None
    support_reference: PreparedEmission | None = None
    support_reference_error: str | None = None
    supported_restore_body_sha256: str | None = None
    # Which way the base's rings were laid, and where the final check has
    # ended a curtain, so the supports can be laid again on the same wall.
    support_foot_variant: int = 0
    support_curtain_stops: Mapping[str, float] = field(default_factory=dict)
    support_base_may_stop: bool = False

    def __post_init__(self) -> None:
        if self.prepared.source_stream is not self.stream:
            raise WeaveWorkflowError("prepared trace lost the exact Weave MoveStream identity")
        if self.prepared.settings != self.settings:
            raise WeaveWorkflowError("prepared trace settings differ from Weave settings")

    @property
    def warnings(self) -> tuple[Warning, ...]:
        return self.stream.warnings


def _support_reference_pattern(pattern: Pattern) -> Pattern:
    """Use the placed source form, excluding all applied surface decoration."""
    flat = Pattern()
    return replace(
        pattern,
        wave=flat.wave,
        extrusion=flat.extrusion,
        extra_weaves=(),
        images=(),
        settings=replace(
            pattern.settings,
            amplitude=0.0,
            follow_lobes=1.0,
            follow_coves=1.0,
            flow_lobes=1.0,
            flow_coves=1.0,
        ),
    )


def prepare_weave_result(
    sliced: SlicedForm,
    pattern: Pattern | str | Path = "flat",
    *,
    profile: str | Path | Profile | None = None,
    profile_prime_mm: float | None = None,
    profile_end_early_mm: float | None = None,
    flow_multiplier: float = 1.0,
    wet_density_g_cm3: float = DEFAULT_WET_DENSITY_G_CM3,
    prime_mm: float | None = None,
    end_early_mm: float | None = None,
    reproducible: bool = False,
    job_id: str | None = None,
    layer_range: LayerRangeInput = None,
    start_charge_e: float | None = None,
    top_follow_slope_headroom: float = 0.0,
    keep_clay_flowing: bool = False,
    support_settings: SupportSettings | None = None,
    lead_in: LeadInRing | None = None,
    _from_the_rim: bool = True,
) -> PreparedWeaveResult:
    """Build the exact immutable export trace without serializing artifacts.

    ``lead_in`` lays a ring of clay around the piece before its first line
    (``clayline.lead_in``); ``None`` keeps the start charge at the bed centre
    and every byte as before.  With a ring and no supports, three bottom layers
    or more start on the rim so the ring can run straight into them
    (``build_form_move_stream(rim_start=True)``).  Where the
    base was started on its rim and the ring is left out after all, for any
    reason, the job is built again as it would be with no ring
    (``_from_the_rim=False``, for that rebuild only), so a job without its
    ring is always exactly the pile job.

    ``top_follow_slope_headroom`` is climb held back from the shaped rim. It is
    zero unless :func:`finalize_weave_result` is rebuilding this trace after
    its own final check read the written path as a shade too steep.

    ``keep_clay_flowing`` keeps the ram pushing at the print rate from the
    first line to the last: no prime ramp, no E-less end-early tail, and every
    crossing laid as clay.  Off (the default) writes exactly what 0.7.2 wrote.
    """

    if not isinstance(keep_clay_flowing, bool):
        raise WeaveWorkflowError("keep_clay_flowing must be true or false")
    if keep_clay_flowing:
        for label, value in (("prime_mm", prime_mm), ("end_early_mm", end_early_mm)):
            if value is not None and value != 0.0:
                raise WeaveWorkflowError(
                    f"Keep clay flowing lays no prime ramp and no end-early tail; {label} "
                    "must be unset or 0"
                )

    if support_settings is not None:
        support_settings = parse_support_settings(support_settings)
    resolved_pattern = load_pattern(pattern)
    bottoms = resolved_pattern.settings.bottom_layers
    # A support base or a curtain stands at the start of a supported piece,
    # where the ring is left out whatever the floor does.  An even base laid
    # in turns starts on its rim already; the form stack asks no more of it.
    rim_start = (
        _from_the_rim
        and lead_in is not None
        and bottoms >= 3
        and not (support_settings is not None and support_settings.enabled)
    )
    # Supports hang off a piece laid one wall at a time, so walls that meet
    # are laid as one line only without them.
    join_meeting_walls = not (support_settings is not None and support_settings.enabled)
    selected = select_layer_range(sliced, layer_range)
    try:
        selected = trim_leading_empty_layers(selected)
    except ValueError as error:
        raise WeaveWorkflowError(str(error)) from error
    # The layers this print goes through in separate pieces, named once.
    selected = with_pieces_apart_warnings(selected)
    bottom_hint = bottom_disabled_hint(selected)
    if bottom_hint is not None and resolved_pattern.settings.bottom_layers:
        raise WeaveWorkflowError(f"Bottom cannot be enabled: {bottom_hint}")
    interior_hint = interior_disabled_hint(selected)
    if interior_hint is not None and resolved_pattern.settings.interior != "hollow":
        raise WeaveWorkflowError(f"The interior cannot be filled: {interior_hint}")
    resolved_profile = _resolve_profile(selected, profile)
    profile_defaults = emission_defaults(resolved_profile)

    def wall_source(
        form: SlicedForm,
        render_pattern: Pattern = resolved_pattern,
        render_job_id: str | None = job_id,
    ) -> tuple[ZBlendPath | None, _SupportSource]:
        vase_wall = (
            supported_vase_wall(form)
            if support_settings is not None
            and support_settings.enabled
            and render_pattern.settings.z_blend
            else None
        )
        vase_form = form if vase_wall is None else vase_wall.sliced
        hold_outline_layers = (
            frozenset(
                lower.index
                for lower, upper in pairwise(form.layers)
                if len(lower.rings) != len(upper.rings)
            )
            if vase_wall is not None
            else frozenset()
        )
        path = (
            build_zblend_path(
                vase_form,
                render_pattern,
                top_follow_slope_headroom=top_follow_slope_headroom,
                hold_outline_layers=hold_outline_layers,
            )
            if render_pattern.settings.z_blend
            else None
        )
        check_cancelled()
        primary = build_form_move_stream(
            vase_form,
            render_pattern,
            resolved_profile,
            job_id=render_job_id,
            zblend_path=path,
            flow_multiplier=flow_multiplier,
            rim_start=rim_start,
            join_meeting_walls=join_meeting_walls,
        )
        check_cancelled()
        if vase_wall is None:
            return path, _SupportSource(primary, None, None)
        layered_pattern = replace(
            render_pattern, settings=replace(render_pattern.settings, z_blend=False)
        )
        layered = build_form_move_stream(
            form,
            layered_pattern,
            resolved_profile,
            job_id=primary.job_id,
            flow_multiplier=flow_multiplier,
            rim_start=rim_start,
            join_meeting_walls=join_meeting_walls,
        )
        return path, _SupportSource(layered, vase_wall, primary)

    zblend_path, source = wall_source(selected)
    stream = source.stream
    if resolved_pattern.settings.bottom_layers == 0:
        first_deposited_layer = _first_deposited_stream_layer(
            stream,
            end_early_mm=(
                0.0
                if keep_clay_flowing
                else profile_defaults.end_early_mm
                if end_early_mm is None
                else end_early_mm
            ),
        )
        if first_deposited_layer is None:
            raise WeaveWorkflowError(
                "the selected form produces no deposited clay after the pattern and profile rules"
            )
        if first_deposited_layer > 0:
            selected = trim_leading_unprinted_layers(selected, first_deposited_layer)
            zblend_path, source = wall_source(selected)
            stream = source.stream
    # Read off the stream the form stack built: whether the base really was
    # started on its rim, which only then makes this job differ from the one
    # laid without a ring.
    started_on_the_rim = rim_start and stream.started_on_the_rim
    support_error = None
    support_foot_variant = 0
    if support_settings is not None:
        stream = replace(
            stream,
            warnings=tuple(w for w in stream.warnings if w.code != FormWarningCode.OVERHANG),
        )
        source = replace(source, stream=stream)
        if support_settings.enabled:
            from clayline.support_geometry import _placements

            _, reference_source = wall_source(
                selected, _support_reference_pattern(resolved_pattern), source.stream.job_id
            )
            source = replace(
                source,
                reference_stream=reference_source.stream,
                reference_helical_stream=reference_source.helical_stream,
            )
            regular_curtains = (
                bool(_placements(support_settings))
                and source.vase_wall is None
                and all(
                    sum(not ring.is_hole for ring in layer.rings) <= 1 for layer in selected.layers
                )
            )
            # With curtains, the base is laid densely enough to carry their
            # roots; alone it is laid as lightly as it can be.
            support_foot_variant = 4 if regular_curtains else 0
            stream, support_error = _route_support_candidate(
                source,
                selected,
                resolved_pattern,
                resolved_profile,
                support_settings,
                flow_multiplier=flow_multiplier,
                foot_variant=support_foot_variant,
            )
        # Overhangs use source-mesh slices, so a second routed print is no
        # longer necessary. Keep only the reference wall for support sizing.
    range_facts = layer_range_payload(selected)
    snapshot_prime_mm = (
        profile_defaults.prime_mm if profile_prime_mm is None else float(profile_prime_mm)
    )
    snapshot_end_early_mm = (
        profile_defaults.end_early_mm
        if profile_end_early_mm is None
        else float(profile_end_early_mm)
    )
    for label, value in (
        ("profile_prime_mm", snapshot_prime_mm),
        ("profile_end_early_mm", snapshot_end_early_mm),
    ):
        if not math.isfinite(value) or value < 0:
            raise WeaveWorkflowError(f"{label} must be finite and nonnegative")
    effective_prime_mm = snapshot_prime_mm if prime_mm is None else prime_mm
    effective_end_early_mm = snapshot_end_early_mm if end_early_mm is None else end_early_mm
    if keep_clay_flowing:
        # The ram never stops, so the file records the ramp and tail it printed:
        # none.  The capsule says the same, so a restore rebuilds these bytes.
        effective_prime_mm = 0.0
        effective_end_early_mm = 0.0
    restore_capsule = encode_restore_capsule(
        source_mesh_name=selected.source_path.name,
        source_mesh_sha256=selected.source_sha256,
        pattern=resolved_pattern,
        profile=resolved_profile,
        profile_prime_mm=snapshot_prime_mm,
        profile_end_early_mm=snapshot_end_early_mm,
        up_axis=selected.up_axis,
        scale=selected.scale,
        offset=selected.placement_offset,
        rotation_deg=selected.rotation_deg,
        rotation_x_deg=selected.rotation_x_deg,
        rotation_y_deg=selected.rotation_y_deg,
        scale_x=selected.scale_x,
        scale_y=selected.scale_y,
        scale_z=selected.scale_z,
        layer_height=selected.layer_height,
        first_layer_height=selected.first_layer_height,
        sample_spacing=selected.sample_spacing,
        bead_width=selected.bead_width,
        layer_range=(int(range_facts["from"]), int(range_facts["to"])),
        source_layer_total=int(range_facts["total"]),
        flow_multiplier=flow_multiplier,
        wet_density_g_cm3=wet_density_g_cm3,
        prime_mm=effective_prime_mm,
        end_early_mm=effective_end_early_mm,
        reproducible=reproducible,
        job_id=stream.job_id,
        top_layer=selected.top_layer,
        hollows=selected.hollows,
        keep_clay_flowing=keep_clay_flowing,
        support_settings=(
            support_settings if support_settings is not None and support_settings.enabled else None
        ),
    )
    parameters = {
        "bottom_layers": resolved_pattern.settings.bottom_layers,
        "first_layer_height_mm": selected.first_layer_height,
        # KNOWN WRONG WHEN A BOTTOM IS ON, AND DELIBERATELY LEFT ALONE (2026-08-02).
        #
        # Adding ``bottom_layers`` is a lift-era formula: bottoms once raised the
        # wall onto their own Z stack, so the job really did print more layers
        # than the slice had.  Round 5 made the bottom coexist at the SAME Z as
        # the wall's first layers — the form is never rebased — so the addition
        # now double-counts.  Measured on the emitted stream, cylinder.obj at
        # layer_height 5 (5 sliced layers) with bottom_layers=3 reports
        # layer_count=8 while depositing exactly 5 distinct Z values and 5
        # distinct layer_index values; the report's own
        # ``totals.layer_count`` says 5 for the same job.  The honest number is
        # ``len(selected.layers)``.
        #
        # It stays because correcting it moves the header bytes of every job
        # that uses a bottom, and two byte-pinned goldens are exactly that:
        # ``hollow-cylinder-bottom3.gcode`` and
        # ``lobed-weave-zblend-bottom3.gcode`` in tests/test_m12_goldens.py.
        # Regenerating goldens is a heavy, serialized job this round did not own.
        #
        # A FILLED INTERIOR MUST NOT COPY THE PATTERN.  Validation refuses a
        # bottom alongside a non-hollow interior, so ``bottom_layers`` is 0 here
        # and this already reduces to ``len(selected.layers)`` — which is the
        # measured truth: a solid or infill interior fills layers that already
        # exist rather than adding any.  Adding a fill-layer count here would
        # re-import the same bug into a feature that starts out honest.
        #
        # form_from_print.py (``_laid_layers``) reads this field back as a
        # ceiling on the layers a print's body lays, which holds whether or
        # not the bottoms are added here.
        "layer_count": len(selected.layers) + resolved_pattern.settings.bottom_layers,
        "layer_range_from": range_facts["from"],
        "layer_range_semantics": LAYER_RANGE_SEMANTICS,
        "layer_range_to": range_facts["to"],
        "layer_range_total": range_facts["total"],
        "level_rim": str(resolved_pattern.settings.level_rim).lower(),
        "mode": "weave",
        "print_range": range_facts["truth"],
        "range_rebased_to_bed": "true",
        "first_layer_flow_factor": _first_layer_flow_factor(),
        "reproducible": str(reproducible).lower(),
        "sample_spacing_mm": selected.sample_spacing,
        "seam": resolved_pattern.settings.seam.value,
        "source_mesh": selected.source_path.name,
        "source_mesh_sha256": selected.source_sha256,
        "source_offset_x_mm": selected.placement_offset.x,
        "source_offset_y_mm": selected.placement_offset.y,
        "source_scale": selected.scale,
        "source_up_axis": selected.up_axis.value,
        "z_blend": str(resolved_pattern.settings.z_blend).lower(),
    }
    if selected.rotation_deg % 360.0 != 0.0:
        # Omitted at the identity rotation so unrotated Weave G-code stays
        # byte-identical to output from before rotation_deg existed.
        parameters["source_rotation_deg"] = selected.rotation_deg
    if selected.rotation_x_deg % 360.0 != 0.0:
        # Same independent-per-axis omission for the X/Y companions
        # (W-rotate-3).
        parameters["source_rotation_x_deg"] = selected.rotation_x_deg
    if selected.rotation_y_deg % 360.0 != 0.0:
        parameters["source_rotation_y_deg"] = selected.rotation_y_deg
    # Bed-axis stretch, each omitted at 1.0 under the same contract, so an
    # unstretched form's G-code stays byte-identical to output from before
    # the factors existed.
    if selected.scale_x != 1.0:
        parameters["source_scale_x"] = selected.scale_x
    if selected.scale_y != 1.0:
        parameters["source_scale_y"] = selected.scale_y
    if selected.scale_z != 1.0:
        parameters["source_scale_z"] = selected.scale_z
    if resolved_pattern.settings.top_follow_slope_multiplier != 1.0:
        parameters["top_follow_slope_multiplier"] = (
            resolved_pattern.settings.top_follow_slope_multiplier
        )
    if resolved_pattern.settings.interior != "hollow":
        # Omitted entirely at the "hollow" default, the way an identity rotation
        # and an identity top-follow multiplier are, so a hollow form's G-code
        # header stays byte-identical to output from before interiors existed.
        #
        # Only the sub-settings that SHAPED THIS FILL are written.  A solid
        # interior carries its solid pattern and nothing else; the infill
        # spacing, angle, skins and ramp did not touch a solid form's clay, and
        # a reproducibility header that named them would be claiming an effect
        # they did not have.  Nothing is lost by leaving them out: the pattern
        # projection and the restore capsule below both carry all eight keys, so
        # a reprint from this file restores every control exactly.
        parameters["interior"] = resolved_pattern.settings.interior
        if resolved_pattern.settings.interior == "solid":
            parameters["solid_pattern"] = resolved_pattern.settings.solid_pattern
        else:
            # Once every printed layer is a skin there is no sparse layer left
            # and the whole rib description shapes nothing.  Measured on
            # cylinder.obj: with base and cap both covering the form, sweeping
            # the spacing 3.0 to 8.0, the angle 45 to 13, the pattern lines to
            # concentric and the ramp 3 to 9 each emits byte-identical moves.
            #
            # WHICH layers are skins is the interior's reading of the form, not
            # a count: Cap and Base skin wherever the form has open air above
            # or below an island, so a cone with Cap 29 of 30 printed layers is
            # dense throughout, and a range of 4 with Base 2 and Cap 2 can still
            # rib one layer.  Counting ``base + cap`` against the printed layers
            # named rib settings on the first that shaped nothing.  The plan
            # itself says when it holds no rib — INFILL_NO_RIBS, raised exactly
            # when every planned layer is dense — and that statement rides the
            # stream this header is written from, so it is what decides.
            ribbed = not any(
                warning.code == FormWarningCode.INFILL_NO_RIBS for warning in stream.warnings
            )
            parameters["infill_base_layers"] = resolved_pattern.settings.infill_base_layers
            parameters["infill_cap_layers"] = resolved_pattern.settings.infill_cap_layers
            if ribbed:
                parameters["infill_pattern"] = resolved_pattern.settings.infill_pattern
                parameters["infill_spacing_beads"] = resolved_pattern.settings.infill_spacing_beads
            # The ramp only acts under a cap, and its own count is a ceiling the
            # dense floor truncates.  With no cap there is nothing to ramp into:
            # ramp 0 and ramp 7 emit byte-identical moves, so naming the number
            # would claim an effect it did not have.
            if ribbed and resolved_pattern.settings.infill_cap_layers > 0:
                parameters["infill_ramp_layers"] = resolved_pattern.settings.infill_ramp_layers
            if ribbed and resolved_pattern.settings.infill_pattern != "concentric":
                # The same principle one paragraph up, applied where it was
                # being argued and not followed.  ``_infill_fill_for_layer``
                # returns ``("spiral", 0.0, None)`` for a concentric rib: nested
                # rings follow the wall inward and the angle is discarded before
                # a single point is built, and the dense skins take crossing's
                # own fixed 45°/135° rather than this value.  Naming it in a
                # reproducibility header would claim an effect it did not have —
                # the very thing this block refuses to do for a solid form.
                parameters["infill_angle_deg"] = resolved_pattern.settings.infill_angle_deg
    if resolved_pattern.settings.stack_pieces:
        # Written only when on, so every other job's header keeps its bytes.
        # The final check reads both: with them, a line may stand lower than
        # one printed before it, and every motion is replayed against the
        # nozzle cone over the clay laid so far.
        parameters["weave_stack_pieces"] = "true"
        parameters["nozzle_clearance_mm"] = resolved_pattern.settings.nozzle_clearance_mm
    if support_settings is not None and support_settings.enabled:
        parameters["support_path_version"] = 1
        parameters["support_clearance_mm"] = resolved_pattern.settings.nozzle_clearance_mm
    parameters.update(
        chunk_parameter_value(PATTERN_PARAMETER, pattern_header_projection(resolved_pattern))
    )
    parameters.update(chunk_parameter_value(RESTORE_CAPSULE_PARAMETER, restore_capsule))
    # A wall tile Clayline stood on the bed itself is kept on it whole, its
    # face's Weaves and Images included (requested 2026-12-07).
    stream = _wall_tile_on_the_bed(stream, resolved_profile, selected)
    # Last of all, once every line of the piece and its supports is known: the
    # ring stands clear of all of them and is no part of the form.
    stream, ring = _with_lead_in(
        stream,
        resolved_profile,
        lead_in,
        selected,
        end_early_mm=end_early_mm,
        keep_clay_flowing=keep_clay_flowing,
    )
    if started_on_the_rim and ring is not None and not ring.laid:
        # The base was started on its rim for a ring that is left out after
        # all, whatever the reason (the bed, a first line too short, a wall
        # start no run-in can reach): build it again from the middle, as the
        # job with no ring is.  Where the rim start did not take, the job is
        # that one already and is not built twice.
        return prepare_weave_result(
            sliced,
            pattern,
            profile=profile,
            profile_prime_mm=profile_prime_mm,
            profile_end_early_mm=profile_end_early_mm,
            flow_multiplier=flow_multiplier,
            wet_density_g_cm3=wet_density_g_cm3,
            prime_mm=prime_mm,
            end_early_mm=end_early_mm,
            reproducible=reproducible,
            job_id=job_id,
            layer_range=layer_range,
            start_charge_e=start_charge_e,
            top_follow_slope_headroom=top_follow_slope_headroom,
            keep_clay_flowing=keep_clay_flowing,
            support_settings=support_settings,
            lead_in=lead_in,
            _from_the_rim=False,
        )
    if ring is not None and not ring.laid:
        from clayline.wall_pattern import on_a_wall

        if on_a_wall(selected):
            # A wall tile the ring cannot run into is exactly the plain pile
            # job, its file included (requested 2026-12-08).
            lead_in = None
    settings = EmissionSettings(
        bead_width=selected.bead_width,
        layer_height=selected.layer_height,
        flow_multiplier=flow_multiplier,
        wet_density_g_cm3=wet_density_g_cm3,
        prime_mm=prime_mm,
        end_early_mm=end_early_mm,
        start_charge_e=start_charge_e,
        first_layer_z=(
            None
            if resolved_pattern.settings.z_blend and resolved_pattern.settings.bottom_layers == 0
            else selected.layers[0].z
        ),
        reproducible=reproducible,
        parameters=parameters,
        keep_clay_flowing=keep_clay_flowing,
        lead_in=lead_in,
    )
    prepared = prepare_emission(stream, resolved_profile, settings=settings)
    return PreparedWeaveResult(
        sliced=selected,
        pattern=resolved_pattern,
        profile=resolved_profile,
        stream=stream,
        settings=settings,
        prepared=prepared,
        zblend_path=zblend_path,
        support_settings=support_settings,
        support_error=support_error,
        support_source=source
        if support_settings is not None and support_settings.enabled
        else None,
        support_foot_variant=support_foot_variant,
        rebuild=WeaveRebuildRecipe(
            # The form as handed in, not ``selected``: the range selection and
            # the leading-layer trim are part of what a rebuild has to redo.
            sliced=sliced,
            pattern=resolved_pattern,
            profile=resolved_profile,
            profile_prime_mm=profile_prime_mm,
            profile_end_early_mm=profile_end_early_mm,
            flow_multiplier=flow_multiplier,
            wet_density_g_cm3=wet_density_g_cm3,
            prime_mm=prime_mm,
            end_early_mm=end_early_mm,
            start_charge_e=start_charge_e,
            reproducible=reproducible,
            # The realized id, never the ``None`` that would mint a fresh one
            # and move the header bytes on a rebuild.
            job_id=stream.job_id,
            layer_range=layer_range,
            top_follow_slope_headroom=top_follow_slope_headroom,
            keep_clay_flowing=keep_clay_flowing,
            support_settings=support_settings,
            lead_in=lead_in,
        ),
    )


def _route_support_candidate(
    source: _SupportSource,
    sliced: SlicedForm,
    pattern: Pattern,
    profile: Profile,
    settings: SupportSettings,
    *,
    foot_variant: int = 0,
    flow_multiplier: float = 1.0,
    curtain_stops: Mapping[str, float] | None = None,
    base_may_stop: bool = False,
) -> tuple[MoveStream, str | None]:
    from clayline.support_geometry import SupportRoutingError, route_supports

    try:
        if source.vase_wall is None:
            return route_supports(
                source.stream,
                sliced,
                pattern,
                profile,
                settings,
                foot_variant=foot_variant,
                reference_stream=source.reference_stream,
                flow_multiplier=flow_multiplier,
                curtain_stops=curtain_stops,
                base_may_stop=base_may_stop,
            ), None
        from clayline.support_split_routing import route_split_supports

        routed = route_split_supports(
            source.stream,
            sliced,
            pattern,
            profile,
            settings,
            primary_stream=source.helical_stream,
            primary_ring_indices=source.vase_wall.ring_indices,
            primary_sliced=source.vase_wall.sliced,
            foot_variant=foot_variant,
            reference_stream=source.reference_stream,
            reference_helical_stream=source.reference_helical_stream,
            flow_multiplier=flow_multiplier,
            curtain_stops=curtain_stops,
            base_may_stop=base_may_stop,
        )
        return routed, None
    except SupportRoutingError as error:
        return source.stream, str(error)


def _wall_tile_on_the_bed(stream: MoveStream, profile: Profile, sliced: SlicedForm) -> MoveStream:
    """``stream`` with its clay centred on the bed.

    Only for a wall tile Clayline stood on the bed itself, centred: its Weaves
    and Images move its face out from the wall on one side only, so a deep
    pattern on a deep tile ran off the bed's edge though the tile and its
    pattern fit the bed, and a shallower one left the start ring no room on
    that side (requested 2026-12-07).  The clay itself is centred, so it has
    the same room front and back for the ring.  A tile the potter moved by
    hand stays where they put it, and so does a tile whose clay stays within
    the tile as it was stood; a tile wider than the bed stays put too, and the
    bed check says by how much it is over.
    """

    from clayline.wall_pattern import on_a_wall

    offset = sliced.placement_offset
    if offset.x != 0.0 or offset.y != 0.0 or not on_a_wall(sliced):
        return stream
    placed = [
        (move.x, move.y)
        for move in stream.moves
        if move.kind is not MoveKind.MARKER and move.x is not None and move.y is not None
    ]
    if not placed:
        return stream
    xs = [float(x) for x, _y in placed]
    ys = [float(y) for _x, y in placed]
    form = sliced.bounds
    reach = sliced.bead_width
    if (
        min(xs) >= form.min_x - reach
        and max(xs) <= form.max_x + reach
        and min(ys) >= form.min_y - reach
        and max(ys) <= form.max_y + reach
    ):
        # Its clay stays within the tile as it was stood on the bed: a plain
        # tile, or a pattern that only presses the face in.  It stays put.
        return stream
    bounds = profile.work_bounds

    def across(low: float, high: float, least: float, most: float) -> float:
        if high - low > most - least:
            return 0.0
        return round((least + most) / 2.0 - (low + high) / 2.0, 6)

    dx = across(min(xs), max(xs), bounds.min_x, bounds.max_x)
    dy = across(min(ys), max(ys), bounds.min_y, bounds.max_y)
    if dx == 0.0 and dy == 0.0:
        return stream

    def moved(point: Point | None) -> Point | None:
        return None if point is None else Point(point.x + dx, point.y + dy)

    return replace(
        stream,
        moves=tuple(
            move
            if move.x is None and move.y is None
            else replace(
                move,
                x=None if move.x is None else move.x + dx,
                y=None if move.y is None else move.y + dy,
            )
            for move in stream.moves
        ),
        warnings=tuple(replace(warning, point=moved(warning.point)) for warning in stream.warnings),
        intersections=tuple(
            replace(crossing, point=moved(crossing.point)) for crossing in stream.intersections
        ),
    )


def _with_lead_in(
    stream: MoveStream,
    profile: Profile,
    lead_in: LeadInRing | None,
    sliced: SlicedForm,
    *,
    end_early_mm: float | None,
    keep_clay_flowing: bool,
) -> tuple[MoveStream, LaidLeadIn | None]:
    """``stream`` with its lead-in ring in front, saying so where the ring had to give.

    The second answer is what became of the ring, ``None`` where none was asked for.
    """

    # Every line ends this far before its end with the push stopped, unless
    # the clay is kept flowing, where no line does.
    coast_mm = (
        0.0
        if keep_clay_flowing
        else emission_defaults(profile).end_early_mm
        if end_early_mm is None
        else end_early_mm
    )
    try:
        laid = lay_lead_in(
            stream,
            profile,
            lead_in,
            bead_width=sliced.bead_width,
            layer_height=sliced.layer_height,
            coast_mm=coast_mm,
        )
    except LeadInError as error:
        raise WeaveWorkflowError(str(error)) from error
    if laid.note is None:
        return laid.stream, (laid if lead_in is not None else None)
    if not laid.laid:
        from clayline.wall_pattern import on_a_wall

        if on_a_wall(sliced):
            # A wall tile the ring cannot run into, such as one whose inside is
            # filled, starts on the plain pile and says nothing: every tile of
            # the wall would say it (requested 2026-12-08).
            return laid.stream, laid
    return replace(
        laid.stream,
        warnings=(
            *laid.stream.warnings,
            # A path warning, shaped as the form stack shapes its own: the
            # Weave taxonomy on the shared Warning the page already reads.
            Warning(
                code=FormWarningCode.LEAD_IN_RING,  # type: ignore[arg-type]
                severity=Severity.INFO if laid.laid else Severity.WARNING,
                message=laid.note,
                page_id="form",
            ),
        ),
    ), laid


def _support_candidates(attempt: PreparedWeaveResult) -> Iterator[PreparedWeaveResult]:
    """Keep the requested settings while trying the base's other ways of laying its rings.

    Only the base is laid again. A curtain has one shape; where it cannot
    stand it stops, and no other shape is tried for it.
    """
    from clayline.support_geometry import FOOT_ROUTE_VARIANT_COUNT

    settings = attempt.support_settings
    if settings is None or attempt.support_source is None or not settings.foot.enabled:
        return
    for foot_variant in range(FOOT_ROUTE_VARIANT_COUNT):
        if foot_variant == attempt.support_foot_variant:
            continue
        check_cancelled()
        candidate = _rerouted(attempt, foot_variant=foot_variant)
        if candidate is not None:
            yield candidate
    # Last, the base as first laid, ended below the layer it could not be
    # laid on. It says where it stops; the job is not refused over it. Only
    # where laying it was refused: a base laid whole has nowhere to stop.
    if attempt.support_error is not None and not attempt.support_base_may_stop:
        check_cancelled()
        candidate = _rerouted(attempt, base_may_stop=True)
        if candidate is not None:
            yield candidate


def _rerouted(
    attempt: PreparedWeaveResult,
    *,
    foot_variant: int | None = None,
    curtain_stops: Mapping[str, float] | None = None,
    base_may_stop: bool | None = None,
) -> PreparedWeaveResult | None:
    """Lay the supports again on the same wall; ``None`` when that route is refused."""
    settings = attempt.support_settings
    assert settings is not None and attempt.support_source is not None
    variant = attempt.support_foot_variant if foot_variant is None else foot_variant
    stops = attempt.support_curtain_stops if curtain_stops is None else curtain_stops
    may_stop = attempt.support_base_may_stop if base_may_stop is None else base_may_stop
    stream, error = _route_support_candidate(
        attempt.support_source,
        attempt.sliced,
        attempt.pattern,
        attempt.profile,
        settings,
        foot_variant=variant,
        flow_multiplier=attempt.settings.flow_multiplier,
        curtain_stops=stops,
        base_may_stop=may_stop,
    )
    if error is not None:
        return None
    # The supports moved, so the ring is laid round them afresh.
    stream, _ring = _with_lead_in(
        stream,
        attempt.profile,
        attempt.settings.lead_in,
        attempt.sliced,
        end_early_mm=attempt.settings.end_early_mm,
        keep_clay_flowing=attempt.settings.keep_clay_flowing,
    )
    trace = prepare_emission(stream, attempt.profile, settings=attempt.settings)
    return replace(
        attempt,
        stream=stream,
        prepared=trace,
        support_error=None,
        support_reference=None,
        support_reference_error=None,
        support_foot_variant=variant,
        support_curtain_stops=dict(stops),
        support_base_may_stop=may_stop,
    )


def _is_split(sliced: SlicedForm) -> bool:
    """Whether some layer of the form is in more than one piece."""
    return any(sum(not ring.is_hole for ring in layer.rings) > 1 for layer in sliced.layers)


def _curtains_without_footing(analysis: SupportAnalysis | None) -> dict[str, float]:
    """Where the standing check found curtain clay with nothing under it, by curtain.

    The height returned is the lowest such clay; that curtain is ended below it.
    """
    stops: dict[str, float] = {}
    if analysis is None:
        return stops
    for diagnostic in analysis.actual_generated_diagnostics:
        if diagnostic.reason != "missing_foundation" or diagnostic.support_id in (None, "foot"):
            continue
        if diagnostic.role not in ("support_curtain", "support_root"):
            continue
        stops[diagnostic.support_id] = min(
            stops.get(diagnostic.support_id, math.inf), diagnostic.min_z
        )
    return stops


def _rebuild_prepared_weave_result(
    recipe: WeaveRebuildRecipe,
    *,
    top_follow_slope_headroom: float,
) -> PreparedWeaveResult:
    """Replay one recipe with the rim relief eased by a measured climb."""

    return prepare_weave_result(
        recipe.sliced,
        recipe.pattern,
        profile=recipe.profile,
        profile_prime_mm=recipe.profile_prime_mm,
        profile_end_early_mm=recipe.profile_end_early_mm,
        flow_multiplier=recipe.flow_multiplier,
        wet_density_g_cm3=recipe.wet_density_g_cm3,
        prime_mm=recipe.prime_mm,
        end_early_mm=recipe.end_early_mm,
        start_charge_e=recipe.start_charge_e,
        reproducible=recipe.reproducible,
        job_id=recipe.job_id,
        layer_range=recipe.layer_range,
        top_follow_slope_headroom=top_follow_slope_headroom,
        keep_clay_flowing=recipe.keep_clay_flowing,
        support_settings=recipe.support_settings,
        lead_in=recipe.lead_in,
    )


def _first_deposited_stream_layer(
    stream: MoveStream,
    *,
    end_early_mm: float,
) -> int | None:
    """Return the first layer that survives the emitter's per-run tail.

    This scans the already-built exact MoveStream instead of preparing the
    full emission twice.  Its length thresholds mirror ``emit._print_run``:
    the total run owns the end-early subtraction, and sub-micron segments do
    not produce rendered motion or deposited clay.
    """

    runs: dict[tuple[object, ...], list[Move]] = {}
    order: list[tuple[object, ...]] = []
    for move in stream.moves:
        if move.kind is not MoveKind.PRINT:
            continue
        key = deposition_run_key(move)
        if key not in runs:
            runs[key] = []
            order.append(key)
        runs[key].append(move)

    for key in order:
        run = runs[key]
        distances = [
            math.dist(
                (previous.x, previous.y, previous.z),
                (current.x, current.y, current.z),
            )
            for previous, current in pairwise(run)
        ]
        deposit_until = max(0.0, math.fsum(distances) - end_early_mm)
        distance_before = 0.0
        for current, distance in zip(run[1:], distances, strict=True):
            segment_end = distance_before + distance
            if distance > 1e-6 and distance_before < deposit_until - 1e-12:
                return current.layer_index
            distance_before = segment_end
    return None


def _climb_repair_base_headroom(prepared_result: PreparedWeaveResult) -> float | None:
    """Climb this form must give back per rebuild, or ``None`` if it cannot.

    A form with no shaped rim has no relief to ease, and a trace with no
    recipe cannot be rebuilt at all; both refuse exactly as before.
    """

    path = prepared_result.zblend_path
    if prepared_result.rebuild is None or path is None or path.top_follow is None:
        return None
    base = top_follow_rounding_slope(
        path,
        layer_height=prepared_result.sliced.layer_height,
        bead_width=prepared_result.sliced.bead_width,
        slope_multiplier=prepared_result.pattern.settings.top_follow_slope_multiplier,
    )
    return base if math.isfinite(base) and base > 0.0 else None


def finalize_weave_result(prepared_result: PreparedWeaveResult) -> WeaveResult:
    """Finalize one prepared Weave trace through the audited artifact back half.

    When the final check's only complaint is that the written shaped rim climbs
    a shade too steeply, the relief is eased and the trace rebuilt rather than
    the job refused — at most ``MAX_CLIMB_REPAIR_REBUILDS`` times, each rebuild
    giving back twice the climb of the one before.  The climb given back starts
    from the rounding this very path pays (:func:`top_follow_rounding_slope`),
    which is also the whole size of the disagreement being repaired, so one
    rebuild settles it in practice.  A job that passes never enters this path
    and costs nothing.
    """

    attempt = prepared_result
    base_headroom: float | None = None
    rebuilds = 0
    shortenings = 0
    while True:
        check_cancelled()
        try:
            partial = None
            failure = None
            try:
                finalized = _finalize_once(attempt)
                partial = finalized
                if not _automatic_support_targets_met(finalized):
                    finalized = None
            except SupportPlanRefused as original:
                if not original.retryable:
                    raise
                failure = original
                finalized = None
                # A curtain the standing check will not pass is ended below the
                # clay it objected to, and the path laid again. Nothing is
                # refused over a curtain.
                stops = _curtains_without_footing(original.analysis)
                if stops:
                    # After the allowed shortenings, a curtain the check still
                    # objects to is left out altogether. Each such round takes
                    # at least one curtain away, so the rounds end.
                    last = shortenings >= MAX_CURTAIN_SHORTENINGS
                    wanted = {
                        **attempt.support_curtain_stops,
                        **{
                            identifier: 0.0
                            if last
                            else min(
                                height, attempt.support_curtain_stops.get(identifier, math.inf)
                            )
                            for identifier, height in stops.items()
                        },
                    }
                    if wanted == dict(attempt.support_curtain_stops):
                        # Already ended as low as the check asks, and it still
                        # objects: leave those curtains out now.
                        wanted = {**wanted, **dict.fromkeys(stops, 0.0)}
                    shortened = (
                        _rerouted(attempt, curtain_stops=wanted)
                        if wanted != dict(attempt.support_curtain_stops)
                        else None
                    )
                    if shortened is not None:
                        shortenings += 1
                        attempt = shortened
                        continue
                    if _is_split(attempt.sliced):
                        # There the support is the only way the line reaches a
                        # separate part; ended short, that part cannot print.
                        raise SupportPlanRefused(
                            "A support on this form cannot stand all the way up. A form "
                            "with a separate part is not printed with a support ended short, "
                            "because that could leave the part out. Move that support or "
                            "take it away.",
                            original.analysis,
                            draft=original.draft,
                        ) from original
            if finalized is None:
                for candidate in _support_candidates(attempt):
                    try:
                        checked = replace(
                            _finalize_once(candidate),
                            support_repair=replace(candidate, support_source=None),
                        )
                    except SupportPlanRefused as refused:
                        if refused.draft is not None:
                            failure = refused
                        continue
                    if partial is None or _support_target_score(checked) < _support_target_score(
                        partial
                    ):
                        partial = checked
                    if _automatic_support_targets_met(checked):
                        finalized = checked
                        break
                if finalized is None:
                    if partial is None:
                        assert failure is not None
                        raise failure
                    # No layout of the base holds the whole of what its number
                    # asks. The one that holds most is printed; what still
                    # leans out is shown, and the job is not refused.
                    finalized = partial
        except _ClimbRejected as rejection:
            if base_headroom is None:
                base_headroom = _climb_repair_base_headroom(attempt)
            if base_headroom is None or rebuilds >= MAX_CLIMB_REPAIR_REBUILDS:
                raise TopFollowClimbRefused(str(rejection)) from rejection
            rebuilds += 1
            assert attempt.rebuild is not None
            before = attempt
            attempt = replace(
                _rebuild_prepared_weave_result(
                    attempt.rebuild,
                    top_follow_slope_headroom=base_headroom * 2.0**rebuilds,
                ),
                supported_restore_body_sha256=attempt.supported_restore_body_sha256,
            )
            if attempt.support_source is not None and (
                before.support_curtain_stops or before.support_base_may_stop
            ):
                # The rebuild lays the supports afresh; end them where the
                # standing check had already ended them.
                kept = _rerouted(
                    attempt,
                    curtain_stops=before.support_curtain_stops,
                    base_may_stop=before.support_base_may_stop,
                )
                if kept is not None:
                    attempt = kept
                else:
                    # Laid afresh instead: let the standing check end them again.
                    shortenings = 0
            continue
        if rebuilds == 0:
            return finalized
        assert attempt.rebuild is not None
        return replace(
            finalized,
            climb_repair=ClimbRepair(
                rebuilds=rebuilds,
                slope_headroom=attempt.rebuild.top_follow_slope_headroom,
                prepared=attempt,
            ),
        )


class _ClimbRejected(WeaveWorkflowError):
    """The final check refused this attempt, and only over its written climb."""


def _automatic_support_targets_met(result: WeaveResult) -> bool:
    """Whether the automatic base holds its own allowable overhang.

    Curtains are not judged here. The allowable overhang says which parts of
    the piece get a curtain under them and how high it goes; whether a
    curtain's own clay stands is the standing check's question, and a curtain
    that reaches less than was asked is shown, never refused.
    """
    analysis = result.job_report.support_analysis
    if analysis is None:
        return True
    return all(peak <= limit + 1e-9 for peak, limit in _support_threshold_limits(result))


def _support_threshold_limits(result: WeaveResult) -> tuple[tuple[float, float], ...]:
    """Pair each automatic support family's measured peak with its own limit."""
    analysis = result.job_report.support_analysis
    settings = result.support_settings
    if analysis is None or settings is None or not settings.enabled:
        return ()
    automatic_base = settings.foot.enabled and settings.foot.extent_mode == "auto"
    if analysis.warning_basis == "original_mesh_external":
        if result.pattern != _support_reference_pattern(result.pattern):
            return ()
        limits = []
        if automatic_base and analysis.generated_base_max_unsupported_fraction is not None:
            limits.append(
                (analysis.generated_base_max_unsupported_fraction, settings.base_threshold)
            )
        return tuple(limits)
    # Retain historical analysis compatibility when reading older results.
    # There too the base answers for itself alone where it was measured apart.
    peak = analysis.generated_base_max_unsupported_fraction
    if peak is None:
        peak = _support_threshold_peak(analysis, pattern=result.pattern)
    return ((peak, analysis.threshold),) if automatic_base and peak is not None else ()


def _support_threshold_peak(analysis: SupportAnalysis, *, pattern: Pattern) -> float | None:
    # The user's overhang limit excludes intentional weave geometry. The
    # actual deposited foundation/contact audit remains a separate hard gate.
    if analysis.warning_basis == "original_mesh_external":
        # A wholly neutral print also provides a faithful check of the
        # support's own geometry. Surface decoration must not turn that
        # structural check into a new source of weave/image overhang demand.
        return (
            analysis.generated_max_unsupported_fraction
            if pattern == _support_reference_pattern(pattern)
            else None
        )
    return (
        analysis.reference_generated_max_unsupported_fraction
        if analysis.warning_basis == "underlying_form_without_weaves"
        else analysis.generated_max_unsupported_fraction
    )


def _support_target_score(result: WeaveResult) -> tuple[int, float, float, float]:
    analysis = result.job_report.support_analysis
    targets = () if analysis is None else analysis.target_results
    return (
        sum(target.unresolved for target in targets),
        sum(target.remaining_length_mm for target in targets),
        max(
            (max(0.0, peak - limit) for peak, limit in _support_threshold_limits(result)),
            default=0.0,
        ),
        max((target.max_unsupported_fraction or 0.0 for target in targets), default=0.0),
    )


def _check_vase_start(job: PreparedWeaveResult) -> None:
    """Check the actual level deposits under the first rise before allowing export.

    Walk back from the seam, matching the entire planned perimeter in order.
    This permits extra points from priming and detours to lay a floor or a
    support, but a missing arc, an elevated pass or a travel cannot stand in
    for the supporting clay. Tiles can be translated to centre them on the bed.
    """

    path = job.zblend_path
    if path is None:
        return
    layer = path.level_base_count
    lap = path.revolutions[layer]
    if lap.is_level_rim or lap.is_crown:
        return
    level = job.sliced.layers[layer].z
    tolerance = 2e-6
    deposits = []
    previous = job.prepared.initial_point
    for event in job.prepared.events:
        if not isinstance(event, EmissionMotion):
            continue
        start, previous = previous, event.point
        if event.layer != layer:
            deposits.clear()
            continue
        metadata = dict(event.source_move.metadata)
        if "vase_rise_flow" in metadata:
            break
        if (
            not event.extrude
            or event.area_mm2 <= 0
            or start is None
            or abs(start.z - level) > tolerance
            or abs(event.point.z - level) > tolerance
        ):
            deposits.clear()
            continue
        if not deposits:
            deposits.append(start)
        deposits.append(event.point)
        if not metadata.get("vase_base_end"):
            continue
        # Support routes can leave the seam before the climb starts.
        # Check the pass at its own endpoint, before any such detour.
        xy = vase_floor(job.sliced, path, layer, job.pattern).xy
        dx = event.point.x - xy[-1, 0]
        dy = event.point.y - xy[-1, 1]
        if job.sliced.layers[layer].rings[0].wall is None and math.hypot(dx, dy) > tolerance:
            continue
        i = len(xy) - 1
        for point in reversed(deposits):
            while (
                i >= 0 and math.hypot(point.x - dx - xy[i, 0], point.y - dy - xy[i, 1]) <= tolerance
            ):
                i -= 1
            if i < 0:
                return
    raise WeaveWorkflowError(
        f"The spiral on layer {layer + 1} is missing a complete level perimeter under it. "
        "Nothing was exported. Switch off Vase mode to use separate layers."
    )


def _finalize_once(prepared_result: PreparedWeaveResult) -> WeaveResult:
    """Finalize one attempt; raise :class:`_ClimbRejected` when only climb refused it."""

    stream = prepared_result.stream
    profile = prepared_result.profile
    settings = prepared_result.settings
    prepared = prepared_result.prepared
    supports = prepared_result.support_settings
    support_analysis = None
    if supports is not None:
        from clayline.support_analysis import SupportTarget, analyze_mesh_support
        from clayline.support_geometry import SupportRoutingError, curtain_targets

        targets = ()
        if supports.enabled:
            try:
                targets = curtain_targets(
                    prepared_result.support_source.reference_stream
                    if prepared_result.support_source is not None
                    and prepared_result.support_source.reference_stream is not None
                    else prepared_result.support_reference.source_stream
                    if prepared_result.support_reference is not None
                    else prepared_result.support_source.stream
                    if prepared_result.support_source is not None
                    else stream,
                    prepared_result.sliced,
                    profile,
                    supports,
                    pattern=prepared_result.pattern,
                    actual_stream=(
                        prepared_result.support_source.stream
                        if prepared_result.support_source is not None
                        and prepared_result.support_source.vase_wall is None
                        else None
                    ),
                )
            except SupportRoutingError:
                # A missing target is an unresolved request, never vacuous
                # evidence that the generated geometry supports the wall.
                targets = (SupportTarget("curtains", (), settings.bead_width / 2.0),)
        support_analysis = analyze_mesh_support(
            prepared_result.sliced,
            threshold=supports.overview_threshold,
            base_threshold=supports.base_threshold,
            curtain_threshold=supports.curtain_threshold,
            target_threshold=supports.curtain_threshold,
            threshold_scope=supports.threshold_scope,
            targets=targets,
            prepared=prepared,
            reference_wall=(
                prepared_result.support_source.reference_stream
                if prepared_result.support_source is not None
                else None
            ),
            actual_wall=(
                prepared_result.support_source.stream
                if prepared_result.support_source is not None
                else None
            ),
        )
        if prepared_result.support_error is not None:
            raise SupportPlanRefused(
                prepared_result.support_error, support_analysis, retryable=True
            )
        if prepared_result.support_reference_error is not None:
            raise SupportPlanRefused(
                "The underlying form's support route could not be completed: "
                + prepared_result.support_reference_error,
                support_analysis,
                retryable=True,
                draft=prepared_result,
            )
        if supports.enabled and support_analysis.generated_without_foundation:
            raise SupportPlanRefused(
                "Part of a support would be laid over nothing. Raise its allowable "
                "overhang, or turn its Weaves and Images off.",
                support_analysis,
                retryable=True,
                draft=prepared_result,
            )
        if supports.enabled and support_analysis.generated_unresolved:
            raise SupportPlanRefused(
                "This job is too large for Clayline to check that every support has "
                "clay under it. Use fewer or shorter supports.",
                support_analysis,
                draft=prepared_result,
            )
    _check_vase_start(prepared_result)
    check_cancelled()
    gcode, motion_line_numbers = emit_gcode_with_motion_lines(
        stream, profile, settings=settings, prepared=prepared
    )
    check_cancelled()
    lint_report = lint_gcode(gcode, profile)
    if not lint_report.ok:
        details = "; ".join(f"{item.code}: {item.message}" for item in lint_report.errors[:5])
        message = f"Weave emission failed lint: {details}"
        if all(item.code == TOP_FOLLOW_CLIMB_CODE for item in lint_report.errors):
            raise _ClimbRejected(message)
        if supports is not None and supports.enabled:
            finding = next(
                (
                    item.message
                    for item in lint_report.errors
                    if item.code.startswith("weave_support_")
                ),
                "Adjust the support placement or extent to pass the final toolpath check.",
            )
            raise SupportPlanRefused(
                finding, support_analysis, retryable=True, draft=prepared_result
            )
        raise WeaveWorkflowError(message)
    expected_body = prepared_result.supported_restore_body_sha256
    if expected_body is not None and lint_report.header.get("body_sha256") != expected_body:
        raise SupportPlanRefused(
            "This print file's supports were laid by an earlier version of Clayline "
            "and are laid differently now. Change any Supports setting to lay them again.",
            support_analysis,
        )
    check_cancelled()
    emission = WeaveEmission(stream, settings, prepared, gcode, lint_report, motion_line_numbers)
    report = build_report(
        stream,
        profile,
        settings=settings,
        prepared=prepared,
        gcode=gcode,
        lint_report=lint_report,
        # ``gcode`` was emitted immediately above from this exact immutable
        # prepared object.  The report still reconciles its independent lint
        # parse against the trace, without rendering the large file twice.
        verify_gcode_bytes=False,
        mesh_source_path=prepared_result.sliced.source_path,
        mesh_honesty=prepared_result.sliced.mesh_honesty,
    )
    if support_analysis is not None:
        report = replace(report, support_analysis=support_analysis)
    if report.prepared_trace is not prepared:
        raise WeaveWorkflowError("report did not retain the exact Weave prepared trace")
    return WeaveResult(
        prepared_result.sliced,
        prepared_result.pattern,
        profile,
        emission,
        report,
        prepared_result.zblend_path,
        support_settings=supports,
    )


def build_weave_result(
    sliced: SlicedForm,
    pattern: Pattern | str | Path = "flat",
    *,
    profile: str | Path | Profile | None = None,
    profile_prime_mm: float | None = None,
    profile_end_early_mm: float | None = None,
    flow_multiplier: float = 1.0,
    wet_density_g_cm3: float = DEFAULT_WET_DENSITY_G_CM3,
    prime_mm: float | None = None,
    end_early_mm: float | None = None,
    start_charge_e: float | None = None,
    reproducible: bool = False,
    job_id: str | None = None,
    layer_range: LayerRangeInput = None,
    keep_clay_flowing: bool = False,
    support_settings: SupportSettings | None = None,
    lead_in: LeadInRing | None = None,
) -> WeaveResult:
    """Build and finalize one Weave form through the audited shared back half."""

    return finalize_weave_result(
        prepare_weave_result(
            sliced,
            pattern,
            profile=profile,
            profile_prime_mm=profile_prime_mm,
            profile_end_early_mm=profile_end_early_mm,
            flow_multiplier=flow_multiplier,
            wet_density_g_cm3=wet_density_g_cm3,
            prime_mm=prime_mm,
            end_early_mm=end_early_mm,
            start_charge_e=start_charge_e,
            reproducible=reproducible,
            job_id=job_id,
            layer_range=layer_range,
            keep_clay_flowing=keep_clay_flowing,
            support_settings=support_settings,
            lead_in=lead_in,
        )
    )


def _resolve_profile(
    sliced: SlicedForm,
    profile: str | Path | Profile | None,
) -> Profile:
    resolved = (
        load_profile(sliced.profile_name)
        if profile is None
        else (profile if isinstance(profile, Profile) else load_profile(profile))
    )
    if resolved.name != sliced.profile_name:
        raise WeaveWorkflowError(
            f"slice profile {sliced.profile_name!r} does not match requested profile "
            f"{resolved.name!r}"
        )
    return resolved


def _first_layer_flow_factor() -> float:
    """Expose the inherited F5.5 factor in the reproducibility header."""

    from clayline.models import JobSettings

    return JobSettings().first_layer_flow_factor


__all__ = [
    "MAX_CLIMB_REPAIR_REBUILDS",
    "TOP_FOLLOW_CLIMB_CODE",
    "ClimbRepair",
    "PreparedWeaveResult",
    "TopFollowClimbRefused",
    "WeaveEmission",
    "WeaveRebuildRecipe",
    "WeaveResult",
    "WeaveWorkflowError",
    "build_weave_result",
    "finalize_weave_result",
    "prepare_weave_result",
]
