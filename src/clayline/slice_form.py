"""Planar mesh sections, resampled rings, and wall-band correspondence (W2)."""

from __future__ import annotations

import hashlib
import itertools
import json
import math
from collections.abc import Callable
from dataclasses import dataclass, replace

import numpy as np
import shapely
from shapely.errors import GEOSException, ShapelyError
from shapely.geometry import LineString, Polygon
from shapely.geometry import Point as ShapelyPoint
from shapely.geometry.base import BaseGeometry

from clayline.models import Point, Severity
from clayline.weave_models import (
    HOLLOWS_IGNORE,
    HOLLOWS_KEEP,
    HOLLOWS_RULES,
    TOP_LAYER_BELOW,
    TOP_LAYER_NEAREST,
    TOP_LAYER_RULES,
    FormWarning,
    FormWarningCode,
    LayerSpan,
    MeshForm,
    Ring,
    RingProvenance,
    SlicedForm,
    SliceLayer,
    WallBand,
    WallTrack,
)


@dataclass(slots=True)
class _RawRing:
    points: np.ndarray
    closed: bool
    is_hole: bool
    length: float
    area: float
    centroid: np.ndarray
    tip_finish: bool = False
    tip_scale: float = 1.0


@dataclass(slots=True)
class _RawLayer:
    index: int
    z: float
    rings: list[_RawRing]
    section_failed: bool


@dataclass(frozen=True, slots=True)
class _BandRange:
    start: int
    end: int


# A ring this short is print-motion noise, not a feature -- distinct from
# the bead-width-relative closed-ring floor below, which is a print-quality
# judgement (can a loop this small even hold shape), not a numerical one.
_DEGENERATE_OPEN_RING_LENGTH_MM = 1e-3

# Across a band break, one piece carries a part on through a split or a merge
# only when it encloses at least this many times the area of the next largest
# piece there (docs/plan-steady-wave-count.md §2).  Twice: a handle root or a
# lug beside a wall is far past it, twin prongs and the legs of a torus are
# nowhere near, so no near-tie is ever settled by rounding.
_CARRY_ON_AREA_RATIO = 2.0

# Loose ends of a layer's outline this close together, in bead widths, are
# joined into one line.  A model with a hairline crack in its wall slices
# into open pieces on every layer the crack crosses; Pete's DripperWarp3.obj
# (2026-11-17) has two cracks 0.1 to 0.6 mm wide from 2 mm up to its top,
# so it stopped after its first layer and Vase mode was refused, where Cura
# sliced it whole.  Half a bead is a gap the bead itself covers.
_LOOSE_END_JOIN_BEADS = 0.5
# Two objects of one file overlap on a layer when the clay they enclose there
# shares more than this, in square millimetres; touching along an edge is not
# overlapping, and each keeps its own outline.
_OBJECT_OVERLAP_MM2 = 1e-6
# A joined edge keeps an object's own outline when the two enclose the same
# area to within this share of it: the same edge, cut from the same faces.
_OWN_OUTLINE_SHARE = 1e-6
# An object stands upright when its faces' up-or-down lean, area-weighted,
# is no more than this share of their area: an outline pulled straight up in
# CAD with no top and no bottom.  It is a wall, not a solid (Pete's
# wheel, 2026-12-06: a rim, a hub and five petals, each its own
# upright object; read as solids, the rim's disc swallowed the other six and
# the wheel sliced as a plain circle).  Every object of his mug with a handle leans
# 2% or more.
_UPRIGHT_LEAN_SHARE = 1e-4


def slice_mesh_form(
    form: MeshForm,
    *,
    layer_height: float = 2.0,
    first_layer_height: float | None = None,
    sample_spacing: float | None = None,
    bead_width: float = 5.0,
    top_layer: str = TOP_LAYER_NEAREST,
    hollows: str = HOLLOWS_KEEP,
) -> SlicedForm:
    """Slice a placed mesh into immutable, pattern-independent wall bands.

    sample_spacing is a maximum target, not a fixed vertex count. After
    correspondence is known, every ring track is resampled to the largest count
    needed anywhere in that band, preserving both the spacing bound and real
    index-wise correspondence for later z-blend.

    top_layer is how the form's top is read.  ``"nearest"`` (every new slice)
    puts one more layer on when half a layer or more of form stands above the
    last plane and that layer continues the wall below it (the same rings, the
    same holes, the same open outlines); ``"below"`` keeps only the planes under
    the top, which is how 0.5.1 and earlier sliced, and is what their saved
    print files restore with.

    hollows is what happens to the hollows inside the form.  ``"keep"`` (the
    default) walls every outline the form has, the inner ones too.
    ``"ignore"`` walls only the outside of each piece on a layer: every closed
    outline's area is joined into one, a self-crossing outline's too, and only
    the outer edge of each joined piece is kept.  Separate pieces stay
    separate, and an unclosed outline lying inside a piece goes with the
    hollow it stood in.  It is clay: the piece is printed as its outer skin,
    and its interior fills straight across where the hollows were.
    """

    import trimesh

    layer_height = _positive_finite(layer_height, "layer_height")
    resolved_first = (
        layer_height
        if first_layer_height is None
        else _positive_finite(first_layer_height, "first_layer_height")
    )
    bead_width = _positive_finite(bead_width, "bead_width")
    if top_layer not in TOP_LAYER_RULES:
        raise ValueError(
            f"top_layer must be one of {', '.join(TOP_LAYER_RULES)}, not {top_layer!r}"
        )
    if hollows not in HOLLOWS_RULES:
        raise ValueError(f"hollows must be one of {', '.join(HOLLOWS_RULES)}, not {hollows!r}")
    resolved_spacing = (
        min(bead_width / 2.0, 1.0)
        if sample_spacing is None
        else _positive_finite(sample_spacing, "sample_spacing")
    )
    heights = _slice_heights(
        maximum_z=form.bounds.max_z,
        first_layer_height=resolved_first,
        layer_height=layer_height,
    )
    # Layers print at ``print_heights``; the mesh is cut at ``section_heights``.
    # They are the same list except for a top layer the planes below skipped,
    # which prints one stride up but is cut through the form left above the
    # last plane.
    print_heights = list(heights)
    section_heights = list(heights)
    top_layer_planes = (
        None
        if top_layer == TOP_LAYER_BELOW
        else _top_layer_heights(
            maximum_z=form.bounds.max_z,
            last_height=float(heights[-1]),
            layer_height=layer_height,
        )
    )
    if top_layer_planes is not None:
        print_heights.append(top_layer_planes[0])
        section_heights.append(top_layer_planes[1])

    mesh = trimesh.Trimesh(
        vertices=form.vertices,
        faces=form.faces,
        process=False,
        validate=False,
    )
    segments_2d, transforms, face_indices = trimesh.intersections.mesh_multiplane(
        mesh,
        plane_origin=np.array([0.0, 0.0, 0.0]),
        plane_normal=np.array([0.0, 0.0, 1.0]),
        heights=np.array(section_heights, dtype=np.float64),
    )

    join_tolerance = max(
        1e-8,
        math.hypot(
            form.bounds.max_x - form.bounds.min_x,
            form.bounds.max_y - form.bounds.min_y,
        )
        * 1e-9,
    )
    upright = _upright_objects(form)
    raw_layers: list[_RawLayer] = []
    warnings = list(form.warnings)
    top_layer_index = len(heights)
    warnings_before_top_layer = 0
    for layer_index, (z, segments, transform, layer_faces) in enumerate(
        zip(print_heights, segments_2d, transforms, face_indices, strict=True)
    ):
        if top_layer_planes is not None and layer_index == top_layer_index:
            warnings_before_top_layer = len(warnings)
        world_segments = _segments_to_world_xy(segments, transform)
        joined_paths = (
            None
            if form.face_bodies is None or len(world_segments) == 0
            else _overlapping_objects_joined(
                world_segments,
                np.asarray(form.face_bodies)[np.asarray(layer_faces, dtype=np.int64)],
                tolerance=join_tolerance,
                bead_width=bead_width,
                upright=upright,
            )
        )
        if joined_paths is not None:
            raw_paths = joined_paths
        else:
            raw_paths = _assemble_section_paths(world_segments, tolerance=join_tolerance)
            raw_paths = _join_loose_ends(
                raw_paths,
                max_gap=bead_width * _LOOSE_END_JOIN_BEADS,
                min_length=bead_width,
                tolerance=join_tolerance,
            )
        if hollows == HOLLOWS_IGNORE:
            raw_paths = _outer_envelope_paths(
                raw_paths, stamp_area=math.pi * (bead_width / 2.0) ** 2
            )
        rings = _classify_rings(raw_paths)
        kept: list[_RawRing] = []
        for candidate_index, ring in enumerate(rings):
            degenerate, floor_text = _degenerate_ring_floor(ring, bead_width)
            if (
                not degenerate
                and layer_index == top_layer_index
                and not ring.closed
                and ring.length < bead_width
            ):
                # The added top layer is there to finish a flat top, not to
                # lay a dab: a broken tip's open scrap shorter than one coil
                # would otherwise become the form's last layer.
                degenerate = True
                floor_text = f"< {bead_width:.2f} mm bead width on the added top layer"
            if degenerate:
                shape = "around" if ring.closed else "long"
                # An area verdict must not read "is only N mm around" — the
                # loop can be long; smallness is what it ENCLOSES.  The length
                # floors keep their frozen wording.
                if floor_text.startswith("encloses"):
                    message = (
                        f"Layer {layer_index + 1} ring {candidate_index} {floor_text} "
                        f"({ring.length:.2f} mm around) and was dropped as a degenerate tip."
                    )
                else:
                    message = (
                        f"Layer {layer_index + 1} ring {candidate_index} is only "
                        f"{ring.length:.2f} mm {shape} ({floor_text}) and was dropped "
                        "as a degenerate tip."
                    )
                warnings.append(
                    FormWarning(
                        code=FormWarningCode.THIN_RING,
                        severity=Severity.WARNING,
                        message=message,
                        ring=RingProvenance(layer_index, candidate_index),
                        layer_span=LayerSpan(layer_index, layer_index),
                    )
                )
                continue
            kept.append(ring)
        raw_layers.append(
            _RawLayer(
                index=layer_index,
                z=float(z),
                rings=kept,
                section_failed=len(segments) == 0,
            )
        )

    if top_layer_planes is not None and (
        not raw_layers[-1].rings
        or not _matching_signatures(raw_layers[-2].rings, raw_layers[-1].rings)
    ):
        # A pointed tip has nothing left to print up there, and a top layer
        # that is not the wall below it carried on (a rim that splits in two,
        # an open outline that breaks into pieces) would be a new band of its
        # own, which costs the one continuous line on every layer under it.
        # The layer only goes on when it continues the wall that is there.
        # If it goes, so does anything it said while it was being tried, so
        # the form reads exactly as it always did.
        raw_layers.pop()
        del warnings[warnings_before_top_layer:]
    # The rule this stack needs to be cut again exactly.  A nearest slice that
    # put nothing on is the same stack as a below slice, and says so, so its id
    # and its saved print file stay what 0.5.1 wrote for the same form.
    effective_top_layer = (
        TOP_LAYER_NEAREST
        if top_layer_planes is not None and len(raw_layers) > len(heights)
        else TOP_LAYER_BELOW
    )

    if form.shape_maker_tip is not None:
        _finish_cone(raw_layers, warnings, form.shape_maker_tip, bead_width)
    band_ranges = _order_corresponding_rings(raw_layers)
    layers, bands = _resample_bands(
        raw_layers, band_ranges, resolved_spacing, layer_mm=layer_height
    )

    for raw_layer, layer in zip(raw_layers, layers, strict=True):
        if raw_layer.section_failed:
            warnings.append(
                FormWarning(
                    code=FormWarningCode.OPEN_RING,
                    severity=Severity.WARNING,
                    message=(
                        f"Layer {layer.index + 1} ({layer.z:.1f} mm up) has no outline; "
                        "the model may be open or in separate pieces at this height."
                    ),
                    layer_span=LayerSpan(layer.index, layer.index),
                )
            )
        for ring in layer.rings:
            if not ring.closed:
                warnings.append(
                    FormWarning(
                        code=FormWarningCode.OPEN_RING,
                        severity=Severity.WARNING,
                        message=(
                            f"Layer {layer.index + 1}: this outline is open, "
                            "so it prints as an open line."
                        ),
                        ring=ring.provenance,
                        layer_span=LayerSpan(layer.index, layer.index),
                        point=Point(float(ring.points[0, 0]), float(ring.points[0, 1])),
                    )
                )

    if any(
        previous.ring_count != current.ring_count for previous, current in itertools.pairwise(bands)
    ):
        summary = " · ".join(
            f"{band.ring_count} ring{'s' if band.ring_count != 1 else ''} "
            f"\N{MULTIPLICATION SIGN} layers {band.span.first_layer + 1}"
            f"\N{EN DASH}{band.span.last_layer + 1}"
            for band in bands
        )
        warnings.append(
            FormWarning(
                code=FormWarningCode.ISLAND_CHANGE,
                severity=Severity.INFO,
                message=f"Wall-band construction: {summary}.",
                layer_span=LayerSpan(bands[0].span.first_layer, bands[-1].span.last_layer),
            )
        )

    sliced_id = _slice_id(
        form.id,
        layer_height=layer_height,
        first_layer_height=resolved_first,
        sample_spacing=resolved_spacing,
        bead_width=bead_width,
        top_layer=effective_top_layer,
        hollows=hollows,
    )
    return SlicedForm(
        id=sliced_id,
        form_id=form.id,
        source_path=form.source_path,
        profile_name=form.profile_name,
        layers=layers,
        wall_bands=bands,
        warnings=tuple(warnings),
        bounds=form.bounds,
        layer_height=layer_height,
        first_layer_height=resolved_first,
        sample_spacing=resolved_spacing,
        bead_width=bead_width,
        mesh_honesty=form.honesty,
        source_sha256=form.source_sha256,
        up_axis=form.up_axis,
        scale=form.scale,
        placement_offset=form.placement_offset,
        rotation_deg=form.rotation_deg,
        rotation_x_deg=form.rotation_x_deg,
        rotation_y_deg=form.rotation_y_deg,
        scale_x=form.scale_x,
        scale_y=form.scale_y,
        scale_z=form.scale_z,
        source_layer_start=0,
        source_layer_total=len(layers),
        top_layer=effective_top_layer,
        hollows=hollows,
    )


def _slice_heights(
    *, maximum_z: float, first_layer_height: float, layer_height: float
) -> np.ndarray:
    if first_layer_height >= maximum_z:
        raise ValueError(
            f"First layer height ({first_layer_height:.1f} mm) must be below "
            f"the top of the model ({maximum_z:.1f} mm)."
        )
    epsilon = max(1e-12, abs(maximum_z) * 1e-12)
    count = math.floor((maximum_z - epsilon - first_layer_height) / layer_height) + 1
    if count < 1:
        raise ValueError("This model is too short for a layer at this layer height.")
    return first_layer_height + np.arange(count, dtype=np.float64) * layer_height


def _top_layer_heights(
    *, maximum_z: float, last_height: float, layer_height: float
) -> tuple[float, float] | None:
    """The extra top layer's (print height, section height), or None.

    ``_slice_heights`` only keeps planes strictly below the form's top, so the
    layer count always rounded down and a flat top was never printed: 30 mm at
    1.5 mm layers stopped at 28.5.  Round to the nearest instead: when half a
    layer or more of form is left above the last plane, one more layer goes on.
    It prints one normal stride up, so everything that reads
    ``first + k * layer`` stays right.

    It is cut through the middle of the form left above the last plane, not at
    the top.  A flat top's section there is the section below it.  A rim that
    rounds over in its last few tenths of a millimetre (Pete's SteelDrum2) gives
    its ordinary outer and inner rings there, where a cut just under the top
    caught two thin ragged loops and a cloud of crumbs.  A pointed tip is mostly
    too small there to print, and the layer is dropped.
    """

    tolerance = max(1e-9, abs(maximum_z) * 1e-9)
    leftover = maximum_z - last_height
    if leftover < 0.5 * layer_height - tolerance:
        return None
    return last_height + layer_height, last_height + 0.5 * leftover


def _segments_to_world_xy(segments: np.ndarray, transform: np.ndarray) -> np.ndarray:
    if len(segments) == 0:
        return np.empty((0, 2, 2), dtype=np.float64)
    points_2d = np.asarray(segments, dtype=np.float64).reshape((-1, 2))
    points_3d = np.column_stack((points_2d, np.zeros(len(points_2d))))
    world = points_3d @ transform[:3, :3].T + transform[:3, 3]
    return world[:, :2].reshape((-1, 2, 2))


def _assemble_section_paths(
    segments: np.ndarray, *, tolerance: float
) -> list[tuple[np.ndarray, bool]]:
    """Join trimesh's same-Z triangle fragments into deterministic paths."""

    if len(segments) == 0:
        return []
    segment_lengths = np.linalg.norm(segments[:, 1] - segments[:, 0], axis=1)
    segments = segments[segment_lengths > tolerance]
    if len(segments) == 0:
        return []

    # Dense meshes can contribute tens of thousands of triangle fragments to a
    # single geometric ring.  Quantize and cluster every endpoint in NumPy
    # rather than paying one Python dict lookup and dtype conversion per point.
    flat_points = np.ascontiguousarray(segments.reshape((-1, 2)), dtype=np.float64)
    quantized = np.rint(flat_points / tolerance).astype(np.int64)
    _keys, inverse = np.unique(quantized, axis=0, return_inverse=True)
    node_count = int(inverse.max()) + 1
    counts = np.bincount(inverse, minlength=node_count)
    coordinates = np.column_stack(
        (
            np.bincount(inverse, weights=flat_points[:, 0], minlength=node_count),
            np.bincount(inverse, weights=flat_points[:, 1], minlength=node_count),
        )
    )
    coordinates /= counts[:, np.newaxis]
    edges = inverse.reshape((-1, 2))
    edges = edges[edges[:, 0] != edges[:, 1]]
    if len(edges) == 0:
        return []

    degrees = np.bincount(edges.ravel(), minlength=node_count)
    if int(degrees.max()) <= 2:
        return _walk_nonbranching_paths(edges, coordinates, degrees, tolerance=tolerance)
    return _walk_branched_paths(edges, coordinates, tolerance=tolerance)


def _walk_nonbranching_paths(
    edges: np.ndarray,
    coordinates: np.ndarray,
    degrees: np.ndarray,
    *,
    tolerance: float,
) -> list[tuple[np.ndarray, bool]]:
    """Walk degree-one/two section graphs using compact NumPy adjacency."""

    edge_ids = np.arange(len(edges), dtype=np.int64)
    node_occurrences = np.concatenate((edges[:, 0], edges[:, 1]))
    other_nodes = np.concatenate((edges[:, 1], edges[:, 0]))
    occurrence_edges = np.concatenate((edge_ids, edge_ids))
    order = np.lexsort((occurrence_edges, node_occurrences))
    sorted_other = other_nodes[order]
    starts = np.concatenate(([0], np.cumsum(degrees[:-1], dtype=np.int64)))
    neighbors = np.full((len(coordinates), 2), -1, dtype=np.int64)
    active = degrees > 0
    neighbors[active, 0] = sorted_other[starts[active]]
    two = degrees == 2
    neighbors[two, 1] = sorted_other[starts[two] + 1]

    visited = np.zeros(len(coordinates), dtype=bool)
    paths: list[tuple[np.ndarray, bool]] = []
    candidate_starts = np.concatenate((np.flatnonzero(degrees == 1), np.flatnonzero(degrees == 2)))
    for start_value in candidate_starts:
        start = int(start_value)
        if visited[start]:
            continue
        node_path = [start]
        previous = -1
        current = start
        closed = False
        while True:
            visited[current] = True
            first = int(neighbors[current, 0])
            second = int(neighbors[current, 1])
            following = first if first != previous else second
            if following < 0:
                break
            node_path.append(following)
            if following == start:
                closed = True
                break
            if visited[following]:
                break
            previous, current = current, following
        points = coordinates[np.asarray(node_path, dtype=np.int64)]
        points = _remove_consecutive_duplicates(points, tolerance=tolerance)
        if len(points) < 2:
            continue
        if closed:
            points[-1] = points[0]
        paths.append((points, closed))
    return paths


def _walk_branched_paths(
    edges: np.ndarray, coordinates: np.ndarray, *, tolerance: float
) -> list[tuple[np.ndarray, bool]]:
    """Preserve honest non-manifold branches through the slower general walker."""

    adjacency: dict[int, list[int]] = {}
    for edge_index, (first, second) in enumerate(edges):
        adjacency.setdefault(int(first), []).append(edge_index)
        adjacency.setdefault(int(second), []).append(edge_index)
    unused = set(range(len(edges)))
    paths: list[tuple[np.ndarray, bool]] = []
    while unused:
        active_nodes = {int(node) for edge_index in unused for node in edges[edge_index]}
        open_starts = [
            node
            for node in active_nodes
            if sum(edge_index in unused for edge_index in adjacency[node]) == 1
        ]
        start = min(open_starts or active_nodes, key=lambda item: tuple(coordinates[item]))
        node_path = [start]
        current = start
        previous: int | None = None
        while True:
            candidates = [edge_index for edge_index in adjacency[current] if edge_index in unused]
            if not candidates:
                break
            edge_index = _choose_continuation(
                current=current,
                previous=previous,
                candidates=candidates,
                edges=edges,
                coordinates=coordinates,
            )
            unused.remove(edge_index)
            first, second = edges[edge_index]
            following = int(second if first == current else first)
            previous, current = current, following
            node_path.append(current)
            if current == start:
                break
        points = coordinates[np.asarray(node_path, dtype=np.int64)]
        points = _remove_consecutive_duplicates(points, tolerance=tolerance)
        if len(points) < 2:
            continue
        closed = node_path[0] == node_path[-1]
        if closed:
            points[-1] = points[0]
        paths.append((points, closed))
    return paths


def _choose_continuation(
    *,
    current: int,
    previous: int | None,
    candidates: list[int],
    edges: np.ndarray,
    coordinates: np.ndarray,
) -> int:
    if previous is None or len(candidates) == 1:
        return min(candidates)
    incoming = coordinates[current] - coordinates[previous]
    incoming_length = float(np.linalg.norm(incoming))
    if incoming_length == 0:
        return min(candidates)
    incoming /= incoming_length
    ranked: list[tuple[float, int]] = []
    for edge_index in candidates:
        first, second = edges[edge_index]
        following = second if first == current else first
        outgoing = coordinates[following] - coordinates[current]
        outgoing_length = float(np.linalg.norm(outgoing))
        score = (
            -1.0 if outgoing_length == 0 else float(np.dot(incoming, outgoing / outgoing_length))
        )
        ranked.append((-score, edge_index))
    return min(ranked)[1]


def _join_loose_ends(
    paths: list[tuple[np.ndarray, bool]],
    *,
    max_gap: float,
    min_length: float,
    tolerance: float,
) -> list[tuple[np.ndarray, bool]]:
    """Join open outlines whose loose ends lie within ``max_gap`` of each other.

    The closest pair of free ends is joined first, then the next closest, so
    each end is joined at most once and the result does not depend on the
    order the pieces came in.  Two ends of one chain close it into a ring.
    Only pieces at least ``min_length`` long take part: a cracked wall comes
    apart in long pieces, while a scrap shorter than that is a tip the form
    ends in (a pineapple's leaf points on its last layer), left as it was.
    Closed outlines, and open ones with no end near another, come back as
    they were, so a layer with nothing to join is returned unchanged.
    """

    open_indices = [
        index
        for index, (points, closed) in enumerate(paths)
        if not closed and float(np.linalg.norm(np.diff(points, axis=0), axis=1).sum()) >= min_length
    ]
    if not open_indices or max_gap <= 0.0:
        return paths
    # End ``2 * k`` is the start of open piece ``k``, end ``2 * k + 1`` its finish.
    ends = np.array(
        [point for index in open_indices for point in (paths[index][0][0], paths[index][0][-1])],
        dtype=np.float64,
    )
    order = np.argsort(ends[:, 0], kind="stable")
    candidates: list[tuple[float, int, int]] = []
    for position, first in enumerate(order):
        first_x = ends[first, 0]
        for second in order[position + 1 :]:
            if ends[second, 0] - first_x > max_gap:
                break
            gap = float(np.hypot(*(ends[second] - ends[first])))
            if gap <= max_gap:
                low, high = (
                    (int(first), int(second)) if first < second else (int(second), int(first))
                )
                candidates.append((gap, low, high))
    if not candidates:
        return paths
    candidates.sort()

    partner = [-1] * len(ends)
    chain = list(range(len(open_indices)))

    def root(piece: int) -> int:
        while chain[piece] != piece:
            chain[piece] = chain[chain[piece]]
            piece = chain[piece]
        return piece

    for _gap, first, second in candidates:
        if partner[first] >= 0 or partner[second] >= 0:
            continue
        # Both ends free.  In one chain they are its two loose ends, and
        # joining them closes it; otherwise the two chains become one.
        first_chain, second_chain = root(first // 2), root(second // 2)
        if first_chain != second_chain:
            chain[second_chain] = first_chain
        partner[first] = second
        partner[second] = first
    if all(value < 0 for value in partner):
        return paths

    def walk(start_end: int) -> tuple[np.ndarray, bool]:
        pieces: list[np.ndarray] = []
        end = start_end
        while True:
            points = paths[open_indices[end // 2]][0]
            pieces.append(points if end % 2 == 0 else points[::-1])
            leaving = end ^ 1
            following = partner[leaving]
            if following < 0:
                closed = False
                break
            if following == start_end:
                closed = True
                break
            end = following
        joined = _remove_consecutive_duplicates(np.concatenate(pieces), tolerance=tolerance)
        if closed:
            if float(np.linalg.norm(joined[-1] - joined[0])) <= tolerance:
                joined[-1] = joined[0]
            else:
                joined = np.concatenate((joined, joined[:1]))
        return joined, closed

    groups: dict[int, list[int]] = {}
    for piece in range(len(open_indices)):
        groups.setdefault(root(piece), []).append(piece)
    first_of_group = {min(members): members for members in groups.values()}
    joined_paths: dict[int, tuple[np.ndarray, bool]] = {}
    for lowest, members in first_of_group.items():
        if len(members) == 1 and partner[2 * lowest] < 0 and partner[2 * lowest + 1] < 0:
            continue
        free = [end for piece in members for end in (2 * piece, 2 * piece + 1) if partner[end] < 0]
        joined_paths[lowest] = walk(min(free) if free else 2 * lowest)

    result: list[tuple[np.ndarray, bool]] = []
    piece_of = {index: piece for piece, index in enumerate(open_indices)}
    for index, path in enumerate(paths):
        piece = piece_of.get(index)
        if piece is None:
            result.append(path)
            continue
        # A chain goes where its first piece was; its other pieces are in it.
        if piece in first_of_group:
            result.append(joined_paths.get(piece, path))
    return result


def _remove_consecutive_duplicates(points: np.ndarray, *, tolerance: float) -> np.ndarray:
    if len(points) < 2:
        return points
    keep = np.ones(len(points), dtype=bool)
    keep[1:] = np.linalg.norm(np.diff(points, axis=0), axis=1) > tolerance
    return points[keep]


def _classify_rings(paths: list[tuple[np.ndarray, bool]]) -> list[_RawRing]:
    rings: list[_RawRing] = []
    polygons: list[BaseGeometry | None] = []
    for source_points, closed in paths:
        points = source_points.copy()
        virtual_area = _signed_area(points, close_open=True)
        if virtual_area < 0:
            points = points[::-1].copy()
            if closed:
                points[-1] = points[0]
            virtual_area = -virtual_area
        segment_lengths = np.linalg.norm(np.diff(points, axis=0), axis=1)
        length = float(segment_lengths.sum())
        if not closed:
            centroid = points.mean(axis=0)
            area = virtual_area
            polygons.append(None)
        else:
            area = _signed_area(points, close_open=False)
            centroid = _polygon_centroid(points, area)
            # A sliver section — a spike tip cut exactly at its point — can
            # leave fewer than 3 unique coordinates; shapely's constructor
            # THROWS on those rather than returning an invalid polygon
            # (Pete 2026-07-22, pineapple_cup: "A linearring requires at
            # least 4 coordinates" surfaced raw). Guard it so the ring falls
            # through to the same honest degenerate-tip handling as every
            # other unclassifiable ring.
            #
            # An outline that crosses itself (a model that is not closed
            # everywhere can cut that way, Pete's hollow head 2026-10-03) is
            # still the edge of the clay: it is judged by the area it really
            # encloses.  Left out of the count, the hollow standing inside it
            # had no outline around it and was read as a second piece of solid
            # clay, and the interior was laid straight across the hollow.
            polygons.append(_enclosed_area(points))
        rings.append(
            _RawRing(
                points=points,
                closed=closed,
                is_hole=False,
                length=length,
                area=float(area),
                centroid=np.asarray(centroid, dtype=np.float64),
            )
        )

    for index, polygon in enumerate(polygons):
        if polygon is None:
            continue
        depth = sum(
            1
            for other_index, other in enumerate(polygons)
            if other_index != index and other is not None and other.contains(polygon)
        )
        rings[index].is_hole = depth % 2 == 1
    rings.sort(
        key=lambda ring: (
            ring.is_hole,
            not ring.closed,
            -abs(ring.area),
            float(ring.centroid[0]),
            float(ring.centroid[1]),
        )
    )
    return rings


def _enclosed_area(points: np.ndarray) -> BaseGeometry | None:
    """The area one closed outline encloses, or None when it encloses none.

    ``points`` repeats its first point last.  An outline that crosses itself
    is repaired with ``make_valid``'s "structure" method, and only its
    polygonal parts are kept, however deeply they are nested.  Structure, not
    the default: the default reads a stretch the outline encloses twice — a
    bar drawn through a disc in one pass — as empty, and cut a measured 3230
    mm2 outline into five pieces totalling 2633, with walls inside the clay.
    """

    return _outline_area(points)[0]


def _outline_area(points: np.ndarray) -> tuple[BaseGeometry | None, bool]:
    """:func:`_enclosed_area`, and whether the outline had to be repaired for it."""

    if len(points) - 1 < 3:
        return None, False
    polygon = Polygon(points[:-1])
    if polygon.is_valid:
        return (None if polygon.is_empty else polygon), False
    parts = _polygon_parts(shapely.make_valid(polygon, method="structure"))
    if not parts:
        return None, True
    repaired = shapely.union_all(parts)
    return (None if repaired.is_empty or repaired.area <= 0.0 else repaired), True


def _polygon_parts(geometry: BaseGeometry) -> list[Polygon]:
    """Every polygon in ``geometry``, at any depth of collection."""

    if geometry.is_empty:
        return []
    if isinstance(geometry, Polygon):
        return [geometry]
    parts = getattr(geometry, "geoms", None)
    if parts is None:
        return []
    return [polygon for part in parts for polygon in _polygon_parts(part)]


def _outer_envelope_paths(
    paths: list[tuple[np.ndarray, bool]],
    *,
    stamp_area: float = 0.0,
) -> list[tuple[np.ndarray, bool]]:
    """One layer's outlines with its hollows left out: each piece's outside only.

    The areas every closed outline encloses, outer and hollow alike, are
    joined; each joined piece keeps only its outer edge.  A piece that is
    exactly one outline the layer already had keeps that outline's own points,
    so a wall with nothing inside it is cut exactly as ``"keep"`` cuts it; an
    outline that crosses itself never does, its repaired edge stands in.  An
    unclosed outline, or a closed one that encloses nothing, is dropped when at
    least half of it lies inside a piece (it belonged to a hollow) and kept as
    it is otherwise.

    A piece that only the REPAIR made — no outline the layer had — and that is
    smaller than one bead's stamp is a crumb of the crossing, a few microns
    across, and goes without a word.  Kept, each one was dropped downstream
    with "only 0.00 mm around" (20 of them on Pete's hollow head).  A small
    piece the model really has still goes through the thin-ring floor and is
    named there.
    """

    areas: list[BaseGeometry] = []
    simple: list[tuple[np.ndarray, Polygon]] = []
    loose: list[tuple[np.ndarray, bool]] = []
    for points, closed in paths:
        area, repaired = _outline_area(points) if closed else (None, False)
        if area is None:
            loose.append((points, closed))
            continue
        areas.append(area)
        if not repaired and isinstance(area, Polygon):
            simple.append((points, area))
    if not areas:
        return paths

    pieces = _filled_pieces(areas)
    kept: list[tuple[np.ndarray, bool]] = []
    for piece in pieces:
        own = next(
            (
                points
                for points, area in simple
                if math.isclose(area.area, piece.area, rel_tol=1e-9) and area.equals(piece)
            ),
            None,
        )
        if own is not None:
            kept.append((own, True))
        elif piece.area >= stamp_area:
            kept.append((np.asarray(piece.exterior.coords, dtype=np.float64)[:, :2].copy(), True))

    envelope = shapely.union_all(pieces)
    for points, closed in loose:
        if len(points) < 2:
            continue
        line = LineString(points)
        if line.length > 0.0:
            inside = line.intersection(envelope).length >= 0.5 * line.length
        else:
            inside = envelope.covers(ShapelyPoint(points[0]))
        if not inside:
            kept.append((points, closed))
    return kept


def _upright_objects(form: MeshForm) -> frozenset[int]:
    """The file's objects made only of upright faces: walls, not solids.

    An outline pulled straight up with no top and no bottom encloses no clay.
    Cut, it is a line of clay one bead wide, wherever it stands: inside
    another object, touching it, or crossing it.
    """

    if form.face_bodies is None:
        return frozenset()
    corners = np.asarray(form.vertices, dtype=np.float64)[np.asarray(form.faces)]
    normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    areas = np.linalg.norm(normals, axis=1)
    lean = np.abs(normals[:, 2])
    bodies = np.asarray(form.face_bodies)
    upright: set[int] = set()
    for label in np.unique(bodies):
        mine = bodies == label
        total = float(areas[mine].sum())
        if total > 0.0 and float(lean[mine].sum()) <= _UPRIGHT_LEAN_SHARE * total:
            upright.add(int(label))
    return frozenset(upright)


def _overlapping_objects_joined(
    segments: np.ndarray,
    bodies: np.ndarray,
    *,
    tolerance: float,
    bead_width: float,
    upright: frozenset[int] = frozenset(),
) -> list[tuple[np.ndarray, bool]] | None:
    """One layer's outlines with the file's overlapping objects joined as one piece.

    A file can hold the same clay twice: a handle left in the export on top of
    the mug it was already joined to (Pete's mug, 2026-12-01), or a handle
    made as its own object and pushed into the mug's wall.  Cut together, the
    two outlines cross and touch, and the layer read as a second handle laid
    on top of the first, or as one outline doubling back on itself.  Here each
    object is cut on its own and, where the clay of two of them overlaps, the
    layer's outlines are the edges of all that clay joined.  An edge an object
    already had keeps that outline's own points, so an object lying wholly
    inside another adds nothing at all.

    An upright object (``upright``) is a wall, not clay: no clay joins it and
    nothing swallows it.  Each is cut on its own, so walls that touch or
    cross keep their own outlines, and loose ends of upright walls that meet
    end to end are joined across objects into one outline.

    ``None`` when no two objects overlap on this layer and no upright wall
    meets another outline: the layer is then cut exactly as it always was,
    point for point.  Geometry that cannot be measured is no join either.
    """

    labels = [int(label) for label in np.unique(bodies)]
    if len(labels) < 2:
        return None
    try:
        per_object: list[list[tuple[np.ndarray, bool]]] = []
        for label in labels:
            paths = _assemble_section_paths(segments[bodies == label], tolerance=tolerance)
            per_object.append(
                _join_loose_ends(
                    paths,
                    max_gap=bead_width * _LOOSE_END_JOIN_BEADS,
                    min_length=bead_width,
                    tolerance=tolerance,
                )
            )
        walls = [label in upright for label in labels]
        clay = [
            None if wall else _object_clay(paths)
            for wall, paths in zip(walls, per_object, strict=True)
        ]
        if not any(
            first is not None
            and second is not None
            and first.intersection(second).area > _OBJECT_OVERLAP_MM2
            for first, second in itertools.combinations(clay, 2)
        ) and not _upright_walls_meet(per_object, walls, reach=bead_width * _LOOSE_END_JOIN_BEADS):
            return None
        solid = [area for area in clay if area is not None]
        joined = shapely.union_all(solid) if solid else Polygon()
        own: list[tuple[np.ndarray, Polygon]] = []
        for wall, paths in zip(walls, per_object, strict=True):
            if wall:
                continue
            for points, closed in paths:
                area = _enclosed_area(points) if closed else None
                if isinstance(area, Polygon) and not area.interiors:
                    own.append((points, area))
        # A piece the join alone made, smaller than one bead's stamp, is a
        # crumb of two outlines crossing, never clay the model has.
        stamp = math.pi * (bead_width / 2.0) ** 2
        kept: list[tuple[np.ndarray, bool]] = []
        for piece in _polygon_parts(joined):
            for edge in (piece.exterior, *piece.interiors):
                outline = Polygon(edge)
                points = _own_outline(outline, own)
                if points is not None:
                    kept.append((points, True))
                elif outline.area >= stamp:
                    kept.append((np.asarray(edge.coords, dtype=np.float64)[:, :2].copy(), True))
        wall_paths: list[tuple[np.ndarray, bool]] = []
        for index, paths in enumerate(per_object):
            if walls[index]:
                wall_paths.extend((points, closed) for points, closed in paths if len(points) >= 2)
                continue
            others = [
                area for other, area in enumerate(clay) if other != index and area is not None
            ]
            elsewhere = shapely.union_all(others) if others else None
            for points, closed in paths:
                if closed and _enclosed_area(points) is not None:
                    continue
                # An open edge buried in another object's clay is that
                # object's inside, not an outline of this layer.
                if elsewhere is None or not _mostly_inside(points, elsewhere):
                    kept.append((points, closed))
        # Upright walls drawn as separate pieces end to end (a flower's five
        # petals, each its own curve, meeting on the hub) are one outline.
        kept.extend(
            _join_loose_ends(
                wall_paths,
                max_gap=bead_width * _LOOSE_END_JOIN_BEADS,
                min_length=bead_width,
                tolerance=tolerance,
            )
        )
        return kept
    except (ShapelyError, ValueError):
        return None


def _upright_walls_meet(
    per_object: list[list[tuple[np.ndarray, bool]]],
    walls: list[bool],
    *,
    reach: float,
) -> bool:
    """Whether an upright object's outline comes within ``reach`` of another object's."""

    lines = [
        shapely.union_all([LineString(points) for points, _closed in paths if len(points) >= 2])
        for paths in per_object
    ]
    return any(
        (walls[first] or walls[second])
        and not lines[first].is_empty
        and not lines[second].is_empty
        and lines[first].distance(lines[second]) <= reach
        for first, second in itertools.combinations(range(len(lines)), 2)
    )


def _object_clay(paths: list[tuple[np.ndarray, bool]]) -> BaseGeometry | None:
    """The clay one object's closed outlines enclose on a layer, hollows left out."""

    clay: BaseGeometry | None = None
    for points, closed in paths:
        area = _enclosed_area(points) if closed else None
        if area is None:
            continue
        clay = area if clay is None else clay.symmetric_difference(area)
    return None if clay is None or clay.is_empty else clay


def _own_outline(outline: Polygon, own: list[tuple[np.ndarray, Polygon]]) -> np.ndarray | None:
    """The points of an object's own outline that encloses ``outline``'s area, if one does."""

    allowance = max(_OWN_OUTLINE_SHARE * outline.area, _OBJECT_OVERLAP_MM2)
    for points, area in own:
        if abs(area.area - outline.area) > allowance:
            continue
        if area.symmetric_difference(outline).area <= allowance:
            return points
    return None


def _mostly_inside(points: np.ndarray, region: BaseGeometry) -> bool:
    """Whether at least half of an open edge lies inside ``region``."""

    if len(points) < 2:
        return bool(region.covers(ShapelyPoint(points[0])))
    line = LineString(points)
    if line.length <= 0.0:
        return bool(region.covers(ShapelyPoint(points[0])))
    return bool(line.intersection(region).length >= 0.5 * line.length)


def _filled_pieces(areas: list[BaseGeometry]) -> list[Polygon]:
    """The separate pieces ``areas`` join into, each with its hollows filled.

    Filling one piece can swallow another standing in its hollow (a separate
    dish inside a ring), so the filled pieces are joined again until nothing
    more merges.
    """

    shape = shapely.union_all(areas)
    while True:
        pieces = [Polygon(part.exterior) for part in _polygon_parts(shape)]
        joined = shapely.union_all(pieces)
        if len(_polygon_parts(joined)) == len(pieces):
            return pieces
        shape = joined


def _finish_cone(
    layers: list[_RawLayer], warnings: list[FormWarning], tip: Point, bead_width: float
) -> None:
    """Close a taper with one supported turn instead of little empty layers.

    The usual four-bead circumference cutoff leaves an opening. Replace only
    the consecutive sub-bead sections at this particular apex, never an empty
    section, a branch or a different piece. No move goes to a zero radius.
    """
    first = len(layers)
    while first and not layers[first - 1].rings:
        first -= 1
    thin = {
        w.ring.layer_index
        for w in warnings
        if w.code == FormWarningCode.THIN_RING and w.ring is not None
    }
    if not 0 < first < len(layers) or any(
        layer.section_failed or layer.index not in thin for layer in layers[first:]
    ):
        return
    below = layers[first - 1].rings
    if len(below) != 1 or not below[0].closed or below[0].is_hole:
        return
    support = Polygon(below[0].points)
    if not support.is_valid or not support.contains(ShapelyPoint(tip.x, tip.y)):
        return
    # Radius just under half a bead closes the center with a small overlap.
    angles = np.linspace(0.0, math.tau, 65)
    circle = 0.48 * bead_width * np.column_stack((np.cos(angles), np.sin(angles)))
    circle += (tip.x, tip.y)
    circle[-1] = circle[0]
    if shapely.distance(shapely.points(circle), support.exterior).max() > bead_width * 0.5:
        warnings.append(
            FormWarning(
                code=FormWarningCode.CONE_TIP,
                severity=Severity.WARNING,
                message="This taper is too steep to close. Make the cone taller or narrower.",
            )
        )
        return
    finish = _classify_rings([(circle, True)])[0]
    finish.tip_finish = True
    finish.tip_scale = 0.0
    layers[first].rings = [finish]
    del layers[first + 1 :]
    # Ease the relief off the last few layers so a weave cannot pull the
    # finishing turn away from its support, or open it back up.
    for step, layer in enumerate(reversed(layers[max(0, first - 3) : first])):
        if len(layer.rings) != 1:
            break
        layer.rings[0].tip_scale = step / 3.0
    warnings[:] = [
        w
        for w in warnings
        if not (w.code == FormWarningCode.THIN_RING and w.ring and w.ring.layer_index >= first)
    ]
    warnings.append(
        FormWarning(
            code=FormWarningCode.CONE_TIP,
            severity=Severity.INFO,
            message=(
                f"The cone closes with one plain turn at {layers[-1].z:.2f} mm. "
                "The coil rounds the point and the texture fades just below it."
            ),
        )
    )


def _degenerate_ring_floor(ring: _RawRing, bead_width: float) -> tuple[bool, str]:
    """Return whether ``ring`` is too small to keep, and the floor it failed.

    A closed loop has a print-quality floor (can a loop this small even hold
    shape at this bead width) -- real geometry, like a sphere's polar cap,
    can still fail it. An open ring has no such minimum-loop-size reasoning:
    a short but real open stroke (the tumbler's ~6-18 mm open top segments,
    tests/fixtures/reference/tumbler.obj) is still worth printing, so only
    genuine numerical noise is dropped -- a cross-section plane grazing a
    single vertex/edge can hand back a near-coincident-point path far below
    any print-motion resolution (Pete's pineapple, 2026-07-22:
    pineapple_cup.obj, nozzle 4.13/layer 1.24: a 2.4e-7 mm "ring" survived
    the old closed-only filter, became an empty print stroke with zero
    motion, and desynced the header's motion-counted stroke_count from the
    body's marker-counted one -- while leaving the *next* run's paste-safe
    travel computed from a phantom sub-micron XY drift, since the nozzle
    never physically moved off this ring's first point).
    """

    if ring.closed:
        floor = 4.0 * bead_width
        if ring.length < floor:
            return True, f"< 4 x {bead_width:.2f} mm bead width"
        # The circumference floor alone is a cliff a mesh shard can ride: on
        # Pete's half2.obj at a 3.50 mm bead, a 1 x 7 mm sliver of the shell's
        # open edge measured 15.29 mm around against the 14.00 mm floor,
        # survived it, was counted as the form "splitting into 2
        # islands", and the emergence stop cut the top two layers of a
        # smoothly circular form.  (The same shard at a 4.13 mm bead fell
        # under the 16.52 mm floor and printed fine — a smaller nozzle gave a
        # worse print.)  A long skinny loop is as unprintable as a short one:
        # if the AREA it encloses cannot hold even one stationary bead's
        # stamp, pi * (bead/2)^2, no wall this bead lays can trace it.
        footprint = math.pi * (bead_width / 2.0) ** 2
        if abs(ring.area) < footprint:
            # The signed area alone condemns the wrong rings: a figure-eight's
            # lobes carry opposite signs and CANCEL, so the upright torus's
            # crossed waist ring — two 266 mm2 lobes of real wall — summed to
            # nearly nothing and lost its wall silently.  The occupied area is
            # what the clay sees, so it gets the verdict; the shapely cost is
            # paid only on rings the cheap sum already suspects.  ``.area`` and
            # not a hand-rolled lobe walk: ``make_valid`` may hand back a
            # GeometryCollection holding a MULTIpolygon, which a one-level
            # ``geom_type == "Polygon"`` filter reads as nothing at all —
            # measured, two 15 mm2 lobes of real wall summing to zero — while
            # shapely's own ``.area`` sums polygonal area at every depth and
            # counts lines as the nothing they are.
            occupied = shapely.make_valid(Polygon(ring.points)).area
            if occupied < footprint:
                return (
                    True,
                    f"encloses less area than one {bead_width:.2f} mm bead can stamp",
                )
        return False, ""
    floor = _DEGENERATE_OPEN_RING_LENGTH_MM
    return ring.length < floor, f"< {floor:g} mm numerical-noise floor"


def _order_corresponding_rings(layers: list[_RawLayer]) -> list[_BandRange]:
    ranges: list[_BandRange] = []
    band_start = 0
    for layer_index in range(1, len(layers)):
        previous = layers[layer_index - 1].rings
        current = layers[layer_index].rings
        if not _matching_signatures(previous, current):
            ranges.append(_BandRange(band_start, layer_index - 1))
            band_start = layer_index
            continue
        layers[layer_index].rings = _matched_order(previous, current)
    ranges.append(_BandRange(band_start, len(layers) - 1))
    return ranges


def _matching_signatures(previous: list[_RawRing], current: list[_RawRing]) -> bool:
    return sorted((ring.closed, ring.is_hole) for ring in previous) == sorted(
        (ring.closed, ring.is_hole) for ring in current
    )


def _matched_order(previous: list[_RawRing], current: list[_RawRing]) -> list[_RawRing]:
    if not previous:
        return []
    pair_costs: list[tuple[float, int, int]] = []
    for previous_index, first in enumerate(previous):
        characteristic = max(
            math.sqrt(abs(first.area) / math.pi),
            first.length / (2 * math.pi),
            1.0,
        )
        for current_index, second in enumerate(current):
            if first.closed != second.closed or first.is_hole != second.is_hole:
                continue
            distance = float(np.linalg.norm(first.centroid - second.centroid)) / characteristic
            area_ratio = abs(math.log((abs(second.area) + 1e-12) / (abs(first.area) + 1e-12)))
            pair_costs.append((distance + area_ratio, previous_index, current_index))
    assignment: dict[int, int] = {}
    used_current: set[int] = set()
    for _cost, previous_index, current_index in sorted(pair_costs):
        if previous_index in assignment or current_index in used_current:
            continue
        assignment[previous_index] = current_index
        used_current.add(current_index)
    if len(assignment) != len(previous):
        raise ValueError("could not establish one-to-one ring correspondence")
    return [current[assignment[index]] for index in range(len(previous))]


def _part_hold_circumferences(
    raw_layers: list[_RawLayer], ranges: list[_BandRange]
) -> tuple[list[list[float | None]], list[dict[int, int]]]:
    """The widest closed ring of each track's part of the form, band by band.

    A part follows one piece of wall all the way up, across every band break:
    the floor of a hollow, an ear appearing beside the wall, a split into
    prongs.  Inside a band each track is already one run of rings; across a
    break each track that starts the new band carries on the part of the ring
    it pairs with on the layer below (:func:`_cross_band_pairs`), and a track
    that pairs with nothing starts a part of its own.  Every closed ring of a
    part records the length of the part's widest ring, so Keep the same number
    of waves fits its count there and holds it up the whole part.  An open
    ring has no whole count to hold and records None.

    Also returns each band's pairs, ``{track: track on the layer below}``
    (none for the first band), so the seams can be carried across too.
    """

    widest: list[float] = []
    parts_by_band: list[list[int]] = []
    pairs_by_band: list[dict[int, int]] = []
    for band_index, band_range in enumerate(ranges):
        first_rings = raw_layers[band_range.start].rings
        carried_on = (
            {}
            if band_index == 0
            else _cross_band_pairs(raw_layers[ranges[band_index - 1].end].rings, first_rings)
        )
        pairs_by_band.append(carried_on)
        parts: list[int] = []
        for track_index in range(len(first_rings)):
            if track_index in carried_on:
                part = parts_by_band[band_index - 1][carried_on[track_index]]
            else:
                part = len(widest)
                widest.append(0.0)
            longest = max(
                raw_layers[layer_index].rings[track_index].length
                for layer_index in range(band_range.start, band_range.end + 1)
            )
            widest[part] = max(widest[part], longest)
            parts.append(part)
        parts_by_band.append(parts)
    holds = [
        [
            widest[part] if raw_layers[band_range.start].rings[track_index].closed else None
            for track_index, part in enumerate(parts)
        ]
        for band_range, parts in zip(ranges, parts_by_band, strict=True)
    ]
    return holds, pairs_by_band


def _cross_band_pairs(previous: list[_RawRing], current: list[_RawRing]) -> dict[int, int]:
    """Pair the rings that start a band with the rings of the layer below it.

    Returns ``{current index: previous index}``.  Two rings touch across the
    break only when they are the same kind (closed or open, wall or hollow)
    and overlap in plan view.  Then (R4, docs/plan-steady-wave-count.md §2),
    one piece "dominates" others when it encloses at least twice the plan area
    of the next largest of them:

    - A ring below that touches one ring above hands its part on to it.
    - A ring below that touches two or more rings above has split.  When the
      largest of them dominates (a wall with a handle root, a lug or a spout
      growing out of it), that one is handed the part and the others start
      parts of their own.  Otherwise (twin prongs, the legs of a torus) none
      is: every piece starts a part of its own and fits its own count, so
      twins hold the same count whatever order they come in.
    - A ring above handed one part carries it on.
    - A ring above handed parts by two or more rings below is a merge.  When
      the largest of those dominates (a big body taking in a small lug), it
      carries that one's part on; otherwise it starts a part of its own.
      Rings below that split without handing it their part do not count here.

    A ring that is handed nothing starts a part of its own.  Each ring below
    hands its part to at most one ring above, so it is carried on at most
    once.  A dominant piece is strictly the largest, so nothing is decided by
    the order the rings come in, nor by a hair's breadth of area.  Unlike the
    band matcher this never raises.
    """

    if not previous or not current:
        return {}
    previous_boxes = [_plan_box(ring) for ring in previous]
    current_boxes = [_plan_box(ring) for ring in current]
    areas: dict[tuple[bool, int], BaseGeometry | None] = {}

    def enclosed(below: bool, index: int, ring: _RawRing) -> BaseGeometry | None:
        key = (below, index)
        if key not in areas:
            areas[key] = _enclosed_area(ring.points)
        return areas[key]

    children: list[list[int]] = [[] for _ in previous]
    for previous_index, first in enumerate(previous):
        for current_index, second in enumerate(current):
            if first.closed != second.closed or first.is_hole != second.is_hole:
                continue
            # Open rings overlap when their bounding boxes do; closed rings
            # only when the areas they enclose share some area.
            if not _boxes_overlap(previous_boxes[previous_index], current_boxes[current_index]):
                continue
            if first.closed and not _areas_overlap(
                enclosed(True, previous_index, first), enclosed(False, current_index, second)
            ):
                continue
            children[previous_index].append(current_index)

    def plan_area(below: bool, index: int) -> float:
        # A closed ring that touches another already has the area it encloses
        # worked out (a self-crossing outline's repaired one); an open ring is
        # measured as if closed straight across its ends.
        ring = previous[index] if below else current[index]
        geometry = areas.get((below, index)) if ring.closed else None
        return float(geometry.area) if geometry is not None else abs(ring.area)

    # Each ring below hands its part to at most one ring above.
    handed: list[list[int]] = [[] for _ in current]
    for previous_index, above in enumerate(children):
        heir = _dominant_piece(above, lambda index: plan_area(False, index))
        if heir is not None:
            handed[heir].append(previous_index)

    pairs: dict[int, int] = {}
    for current_index, givers in enumerate(handed):
        carried = _dominant_piece(givers, lambda index: plan_area(True, index))
        if carried is not None:
            pairs[current_index] = carried
    return pairs


def _dominant_piece(indices: list[int], area: Callable[[int], float]) -> int | None:
    """The one piece that carries a part on among ``indices``, or None.

    A lone piece always does.  Among several, the largest does when it
    encloses at least :data:`_CARRY_ON_AREA_RATIO` times the area of the next
    largest; otherwise none does.  Only areas decide, never the order given.
    """

    if len(indices) == 1:
        return indices[0]
    if not indices:
        return None
    ranked = sorted((area(index), index) for index in indices)
    (largest, index), (next_largest, _other) = ranked[-1], ranked[-2]
    if largest > 0.0 and largest >= _CARRY_ON_AREA_RATIO * next_largest:
        return index
    return None


def _seam_u_on(points: np.ndarray, u: np.ndarray, seam: np.ndarray) -> float:
    """Where on a closed resampled ring, as arc ``u`` in [0, 1), ``seam`` lies nearest."""

    starts = points[:-1]
    vectors = points[1:] - starts
    lengths_squared = np.einsum("ij,ij->i", vectors, vectors)
    offsets = seam - starts
    fractions = np.divide(
        np.einsum("ij,ij->i", offsets, vectors),
        lengths_squared,
        out=np.zeros_like(lengths_squared),
        where=lengths_squared > 1e-18,
    )
    fractions = np.clip(fractions, 0.0, 1.0)
    projections = starts + fractions[:, None] * vectors
    gaps = seam - projections
    segment = int(np.argmin(np.einsum("ij,ij->i", gaps, gaps)))
    return _wrapped_u(float(u[segment] + fractions[segment] * (u[segment + 1] - u[segment])))


def _wrapped_u(value: float) -> float:
    """``value`` (never negative) taken round a closed ring into [0, 1)."""

    wrapped = value % 1.0
    return 0.0 if wrapped >= 1.0 else wrapped


def _plan_box(ring: _RawRing) -> tuple[float, float, float, float]:
    """A ring's bounding box in plan view: ``(min x, min y, max x, max y)``."""

    low = ring.points.min(axis=0)
    high = ring.points.max(axis=0)
    return (float(low[0]), float(low[1]), float(high[0]), float(high[1]))


def _boxes_overlap(
    first: tuple[float, float, float, float], second: tuple[float, float, float, float]
) -> bool:
    return (
        first[0] <= second[2]
        and second[0] <= first[2]
        and first[1] <= second[3]
        and second[1] <= first[3]
    )


def _areas_overlap(first: BaseGeometry | None, second: BaseGeometry | None) -> bool:
    if first is None or second is None:
        return False
    try:
        # Two enclosed areas share some area exactly when their insides meet,
        # which the geometry library answers without building the shared shape:
        # this runs on every slice, switch on or off.
        return bool(first.relate_pattern(second, "T********"))
    except GEOSException:
        # Slicing never fails over this: two outlines the geometry library
        # cannot intersect are judged by their bounding boxes alone.
        return True


def _resample_bands(
    raw_layers: list[_RawLayer],
    ranges: list[_BandRange],
    spacing: float,
    *,
    layer_mm: float = 0.0,
) -> tuple[tuple[SliceLayer, ...], tuple[WallBand, ...]]:
    sampled_by_layer: list[list[Ring | None]] = [[None] * len(layer.rings) for layer in raw_layers]
    wall_bands: list[WallBand] = []
    hold_circumferences, carried_on = _part_hold_circumferences(raw_layers, ranges)
    # Each band's tracks' seam offsets (Ring.hold_u_offset), for the band above.
    u_offsets: list[list[float]] = []
    for band_index, band_range in enumerate(ranges):
        ring_count = len(raw_layers[band_range.start].rings)
        wall_tracks: list[WallTrack] = []
        band_offsets = [0.0] * ring_count
        for track_index in range(ring_count):
            track_raw = [
                raw_layers[layer_index].rings[track_index]
                for layer_index in range(band_range.start, band_range.end + 1)
            ]
            if track_raw[0].closed:
                shared_count = max(3, max(math.ceil(ring.length / spacing) for ring in track_raw))
            else:
                shared_count = max(
                    2, max(math.ceil(ring.length / spacing) + 1 for ring in track_raw)
                )
            previous_seam: np.ndarray | None = None
            previous_surface: Ring | None = None
            addresses: list[RingProvenance] = []
            below = carried_on[band_index].get(track_index)
            for layer_index, raw in zip(
                range(band_range.start, band_range.end + 1), track_raw, strict=True
            ):
                points, u = _resample_ring(raw, shared_count)
                if raw.closed:
                    points = _align_closed_seam(points, previous_seam)
                    if previous_seam is None and below is not None:
                        # Every band starts its seam afresh, and no seam
                        # moves.  A ring carrying a part on across the
                        # break records instead where on it the ring below
                        # had its seam, added to that ring's own offset, so
                        # a held weave's crests carry straight on
                        # (R1, docs/plan-steady-wave-count.md §2).  Nothing
                        # unheld reads it.
                        last_below = sampled_by_layer[ranges[band_index - 1].end][below]
                        if last_below is None:
                            raise AssertionError("the band below must be resampled first")
                        band_offsets[track_index] = _wrapped_u(
                            _seam_u_on(points, u, last_below.points[0])
                            + u_offsets[band_index - 1][below]
                        )
                    previous_seam = points[0].copy()
                normals = _outward_normals(points, closed=raw.closed)
                provenance = RingProvenance(layer_index, track_index)
                if previous_surface is None and below is not None:
                    previous_surface = sampled_by_layer[ranges[band_index - 1].end][below]
                if previous_surface is None:
                    surface_height = np.zeros(len(points), dtype=np.float64)
                else:
                    prior = previous_surface
                    # Read the preceding original contour at the same carried
                    # arc coordinate, including across a resampling band.
                    prior_u = u - band_offsets[track_index] + prior.hold_u_offset
                    if raw.closed and prior.closed:
                        prior_u = prior_u % 1.0
                    prior_xy = np.column_stack(
                        [np.interp(prior_u, prior.u, prior.points[:, axis]) for axis in (0, 1)]
                    )
                    prior_height = np.interp(
                        prior_u,
                        prior.u,
                        prior.surface_height_mm
                        if prior.surface_height_mm is not None
                        else np.zeros(len(prior.u)),
                    )
                    dz = raw_layers[layer_index].z - prior.z
                    surface_height = prior_height + np.sqrt(
                        np.sum((points - prior_xy) ** 2, axis=1) + dz * dz
                    )
                    if raw.closed:
                        surface_height[-1] = surface_height[0]
                addresses.append(provenance)
                sampled_by_layer[layer_index][track_index] = Ring(
                    provenance=provenance,
                    z=raw_layers[layer_index].z,
                    points=points,
                    outward_normals=normals,
                    u=u,
                    closed=raw.closed,
                    is_hole=raw.is_hole,
                    circumference=raw.length,
                    signed_area=raw.area if raw.closed else 0.0,
                    centroid=Point(float(raw.centroid[0]), float(raw.centroid[1])),
                    hold_circumference=hold_circumferences[band_index][track_index],
                    hold_u_offset=band_offsets[track_index],
                    surface_height_mm=surface_height,
                    layer_count=len(raw_layers),
                    tip_finish=raw.tip_finish,
                    tip_scale=raw.tip_scale,
                    # A turned Weave climbs round the pot by it (Rotate,
                    # requested 2026-12-07).
                    layer_mm=layer_mm,
                )
                previous_surface = sampled_by_layer[layer_index][track_index]
            _record_rises(
                sampled_by_layer, range(band_range.start, band_range.end + 1), track_index
            )
            wall_tracks.append(
                WallTrack(
                    id=f"band-{band_index:03d}-track-{track_index:03d}",
                    index=track_index,
                    rings=tuple(addresses),
                )
            )
        wall_bands.append(
            WallBand(
                index=band_index,
                span=LayerSpan(band_range.start, band_range.end),
                ring_count=ring_count,
                tracks=tuple(wall_tracks),
            )
        )
        u_offsets.append(band_offsets)

    layers: list[SliceLayer] = []
    for raw, sampled in zip(raw_layers, sampled_by_layer, strict=True):
        if any(ring is None for ring in sampled):
            raise AssertionError("every preserved raw ring must be resampled")
        layers.append(
            SliceLayer(
                index=raw.index,
                z=raw.z,
                rings=tuple(ring for ring in sampled if ring is not None),
            )
        )
    return tuple(layers), tuple(wall_bands)


def _record_rises(
    sampled_by_layer: list[list[Ring | None]], layers: range, track_index: int
) -> None:
    """Record on each ring of one track how far up the wall the ring above stands.

    Measured on ``surface_height_mm``, round the ring; the track's top ring
    takes the rise below it, and a track of one ring its layer height.  A
    Weave turned by Rotate (requested 2026-12-07) climbs by it over a lap of
    the spiral (:func:`clayline.wave.weave_climb`); nothing else reads it.
    """

    rings = [sampled_by_layer[index][track_index] for index in layers]
    if any(ring is None for ring in rings):
        raise AssertionError("every ring of a track must be resampled first")
    heights = []
    for ring in rings:
        assert ring is not None and ring.surface_height_mm is not None
        samples = ring.surface_height_mm[:-1] if ring.closed else ring.surface_height_mm
        heights.append(float(np.mean(samples)))
    rises = [above - below for below, above in itertools.pairwise(heights)]
    if rises:
        rises.append(rises[-1])
    for index, ring, rise in zip(layers, rings, rises, strict=False):
        sampled_by_layer[index][track_index] = replace(ring, rise_mm=rise)
    if not rises:
        only = rings[0]
        assert only is not None
        sampled_by_layer[layers[0]][track_index] = replace(only, rise_mm=only.layer_mm)


def _resample_ring(raw: _RawRing, sample_count: int) -> tuple[np.ndarray, np.ndarray]:
    segment_lengths = np.linalg.norm(np.diff(raw.points, axis=0), axis=1)
    cumulative = np.concatenate(([0.0], np.cumsum(segment_lengths)))
    if raw.closed:
        distances = np.linspace(0.0, raw.length, sample_count, endpoint=False)
    else:
        distances = np.linspace(0.0, raw.length, sample_count, endpoint=True)
    x = np.interp(distances, cumulative, raw.points[:, 0])
    y = np.interp(distances, cumulative, raw.points[:, 1])
    points = np.column_stack((x, y))
    if raw.closed:
        points = np.vstack((points, points[0]))
        u = np.linspace(0.0, 1.0, sample_count + 1, endpoint=True)
    else:
        u = np.linspace(0.0, 1.0, sample_count, endpoint=True)
    return points, u


def _align_closed_seam(points: np.ndarray, previous_seam: np.ndarray | None) -> np.ndarray:
    unique = points[:-1]
    if previous_seam is None:
        start = int(np.lexsort((unique[:, 1], -unique[:, 0]))[0])
    else:
        start = int(np.argmin(np.linalg.norm(unique - previous_seam, axis=1)))
    aligned = np.roll(unique, -start, axis=0)
    return np.vstack((aligned, aligned[0]))


def _outward_normals(points: np.ndarray, *, closed: bool) -> np.ndarray:
    if closed:
        unique = points[:-1]
        incoming = unique - np.roll(unique, 1, axis=0)
        outgoing = np.roll(unique, -1, axis=0) - unique
        tangents = _unit_rows(incoming) + _unit_rows(outgoing)
        fallback = _unit_rows(outgoing)
        small = np.linalg.norm(tangents, axis=1) <= 1e-12
        tangents[small] = fallback[small]
        tangents = _unit_rows(tangents)
        normals = np.column_stack((tangents[:, 1], -tangents[:, 0]))
        return np.vstack((normals, normals[0]))

    segments = _unit_rows(np.diff(points, axis=0))
    tangents = np.empty_like(points)
    tangents[0] = segments[0]
    tangents[-1] = segments[-1]
    if len(points) > 2:
        tangents[1:-1] = _unit_rows(segments[:-1] + segments[1:])
    return np.column_stack((tangents[:, 1], -tangents[:, 0]))


def _unit_rows(vectors: np.ndarray) -> np.ndarray:
    lengths = np.linalg.norm(vectors, axis=1)
    result = np.zeros_like(vectors)
    valid = lengths > 1e-15
    result[valid] = vectors[valid] / lengths[valid, np.newaxis]
    return result


def _signed_area(points: np.ndarray, *, close_open: bool) -> float:
    sequence = points
    if close_open and not np.array_equal(points[0], points[-1]):
        sequence = np.vstack((points, points[0]))
    return float(
        0.5 * np.sum(sequence[:-1, 0] * sequence[1:, 1] - sequence[1:, 0] * sequence[:-1, 1])
    )


def _polygon_centroid(points: np.ndarray, signed_area: float) -> np.ndarray:
    if abs(signed_area) <= 1e-15:
        return points[:-1].mean(axis=0)
    cross = points[:-1, 0] * points[1:, 1] - points[1:, 0] * points[:-1, 1]
    x = np.sum((points[:-1, 0] + points[1:, 0]) * cross) / (6.0 * signed_area)
    y = np.sum((points[:-1, 1] + points[1:, 1]) * cross) / (6.0 * signed_area)
    return np.array([x, y], dtype=np.float64)


def _positive_finite(value: float, label: str) -> float:
    numeric = float(value)
    if not math.isfinite(numeric) or numeric <= 0:
        raise ValueError(f"{label} must be finite and positive")
    return numeric


def _slice_id(
    form_id: str,
    *,
    layer_height: float,
    first_layer_height: float,
    sample_spacing: float,
    bead_width: float,
    top_layer: str = TOP_LAYER_BELOW,
    hollows: str = HOLLOWS_KEEP,
) -> str:
    payload = {
        "form_id": form_id,
        "layer_height": format(layer_height, ".17g"),
        "first_layer_height": format(first_layer_height, ".17g"),
        "sample_spacing": format(sample_spacing, ".17g"),
        "bead_width": format(bead_width, ".17g"),
    }
    # Named only when the top layer is on, so a stack 0.5.1 would have cut the
    # same keeps the id it had.
    if top_layer != TOP_LAYER_BELOW:
        payload["top_layer"] = top_layer
    # Likewise named only when the hollows are left out, so every stack that
    # keeps them keeps the id 0.6.0 gave it.
    if hollows != HOLLOWS_KEEP:
        payload["hollows"] = hollows
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return f"slice-{digest[:20]}"


__all__ = ["slice_mesh_form"]
