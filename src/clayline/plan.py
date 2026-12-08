"""Pure-geometry continuity planning, placement, and printability analysis.

This module deliberately has no file I/O or emitter dependency.  It
turns the flattened, provenance-bearing polylines from :mod:`clayline.ingest`
into the same ``Plan`` contract consumed by later stacking and preview stages.
"""

from __future__ import annotations

import heapq
import math
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from itertools import pairwise

import networkx as nx
import numpy as np
import shapely
from shapely import LineString, STRtree, box
from shapely import distance as shapely_distance
from shapely import points as shapely_points

from clayline.models import (
    Bounds,
    Design,
    Intersection,
    IntersectionKind,
    Plan,
    Point,
    Polyline,
    Provenance,
    Severity,
    Stroke,
    Travel,
    Warning,
    WarningCode,
    ZMode,
)

DEFAULT_WELD_TOL = 0.25
DEFAULT_NOZZLE_DIAMETER = 5.0
DEFAULT_LAYER_HEIGHT = 2.0
DEFAULT_OVERLAP_FRACTION = 0.2
_EPSILON = 1e-9
_ORIGIN = Point(0.0, 0.0)


class PlanningError(ValueError):
    """Raised when planner controls are invalid or geometry is non-finite."""


@dataclass(frozen=True, slots=True)
class _Endpoint:
    edge_index: int
    is_end: bool
    point: Point


@dataclass(frozen=True, slots=True)
class _Edge:
    index: int
    edge_id: str
    polyline: Polyline
    start_node: int
    end_node: int
    points: tuple[Point, ...]


@dataclass(frozen=True, slots=True)
class _Traversal:
    edge_index: int | None
    start_node: int
    end_node: int
    sort_index: int


@dataclass(frozen=True, slots=True)
class _PlannedStroke:
    points: tuple[Point, ...]
    segment_provenance: tuple[Provenance, ...]
    provenance: tuple[Provenance, ...]
    source_edge_ids: tuple[str, ...]
    closed: bool
    # One count per segment, empty when every segment is laid once (Pete,
    # 2026-12-03: lines drawn on top of each other become one line, and the
    # way back over a shared stretch is laid twice).
    times_laid: tuple[int, ...] = ()
    # True when this line was routed through a drawing with shared stretches.
    merged: bool = False

    def __post_init__(self) -> None:
        if len(self.points) < 2:
            raise PlanningError("a planned stroke needs at least two points")
        if len(self.segment_provenance) != len(self.points) - 1:
            raise PlanningError("segment provenance must align with stroke segments")
        if self.times_laid and len(self.times_laid) != len(self.points) - 1:
            raise PlanningError("times laid must align with stroke segments")

    @property
    def length(self) -> float:
        return sum(a.distance_to(b) for a, b in pairwise(self.points))


@dataclass(frozen=True, slots=True)
class _Segment:
    stroke_index: int
    segment_index: int
    start: Point
    end: Point
    provenance: Provenance
    stroke_closed: bool
    stroke_segment_count: int
    times_laid: int = 1
    # Where the stretch this segment belongs to is first laid in its stroke,
    # for a stretch laid more than once; -1 for every other segment.
    repeat_slot: int = -1
    repeat_along: float = 0.0


@dataclass(frozen=True, slots=True)
class _Weld:
    point: Point
    provenance_keys: frozenset[_ProvenanceKey]


_ProvenanceKey = tuple[str, str, int, int]
_ProvenancePair = tuple[_ProvenanceKey, _ProvenanceKey]
_CrossingLocations = dict[_ProvenancePair, tuple[Point, ...]]


@dataclass(frozen=True, slots=True)
class _LoopLocation:
    segment_index: int
    point: Point


@dataclass(frozen=True, slots=True)
class _KissEdge:
    left_stroke: int
    right_stroke: int
    distance: float
    left_location: _LoopLocation
    right_location: _LoopLocation


@dataclass(frozen=True, slots=True)
class _SpatialFeature:
    index: int
    owner: int
    start: Point
    end: Point


@dataclass(slots=True)
class _SpatialNode:
    index: int
    min_x: float
    max_x: float
    min_y: float
    max_y: float
    active_count: int
    parent: _SpatialNode | None = None
    left: _SpatialNode | None = None
    right: _SpatialNode | None = None
    feature_indices: tuple[int, ...] = ()


class _MutableSpatialIndex:
    """Exact deterministic nearest-feature queries with lazy owner removal.

    Shapely's static STRtree is ideal for range candidates but cannot delete a
    stroke after the greedy planner consumes it.  This small balanced AABB tree
    keeps exact Clayline distance predicates and decrements active counts along
    each removed feature's ancestor path, so later nearest queries never scan a
    growing graveyard of already-selected strokes.
    """

    _LEAF_SIZE = 8

    def __init__(self, features: tuple[_SpatialFeature, ...]) -> None:
        if not features:
            raise PlanningError("a spatial index needs at least one feature")
        if any(feature.index != index for index, feature in enumerate(features)):
            raise PlanningError("spatial feature indices must be contiguous")
        self.features = features
        self.active = [True] * len(features)
        owner_features: dict[int, list[int]] = defaultdict(list)
        for feature in features:
            owner_features[feature.owner].append(feature.index)
        self.owner_features = {owner: tuple(indices) for owner, indices in owner_features.items()}
        self.feature_leaves: list[_SpatialNode | None] = [None] * len(features)
        self._next_node_index = 0
        self.root = self._build(tuple(range(len(features))), None)

    def _build(self, feature_indices: tuple[int, ...], parent: _SpatialNode | None) -> _SpatialNode:
        min_x = min(
            min(self.features[index].start.x, self.features[index].end.x)
            for index in feature_indices
        )
        max_x = max(
            max(self.features[index].start.x, self.features[index].end.x)
            for index in feature_indices
        )
        min_y = min(
            min(self.features[index].start.y, self.features[index].end.y)
            for index in feature_indices
        )
        max_y = max(
            max(self.features[index].start.y, self.features[index].end.y)
            for index in feature_indices
        )
        node = _SpatialNode(
            index=self._next_node_index,
            min_x=min_x,
            max_x=max_x,
            min_y=min_y,
            max_y=max_y,
            active_count=len(feature_indices),
            parent=parent,
        )
        self._next_node_index += 1
        if len(feature_indices) <= self._LEAF_SIZE:
            node.feature_indices = feature_indices
            for feature_index in feature_indices:
                self.feature_leaves[feature_index] = node
            return node

        split_x = max_x - min_x >= max_y - min_y

        def feature_key(index: int) -> tuple[float, float, int, int]:
            feature = self.features[index]
            center_x = (feature.start.x + feature.end.x) / 2.0
            center_y = (feature.start.y + feature.end.y) / 2.0
            primary, secondary = (center_x, center_y) if split_x else (center_y, center_x)
            return primary, secondary, feature.owner, feature.index

        ordered = tuple(sorted(feature_indices, key=feature_key))
        midpoint = len(ordered) // 2
        node.left = self._build(ordered[:midpoint], node)
        node.right = self._build(ordered[midpoint:], node)
        return node

    def remove_owner(self, owner: int) -> None:
        """Remove every feature belonging to one stroke or graph node."""

        for feature_index in self.owner_features.get(owner, ()):
            if not self.active[feature_index]:
                continue
            self.active[feature_index] = False
            node = self.feature_leaves[feature_index]
            if node is None:
                raise PlanningError("spatial feature is missing its leaf")
            while node is not None:
                node.active_count -= 1
                node = node.parent

    def nearest_owner(
        self,
        target: Point,
        *,
        exclude_owner: int | None = None,
        pair_owner: int | None = None,
    ) -> tuple[float, int]:
        """Return the exact nearest active owner using the legacy tie key.

        Normal stroke selection is ordered by ``(distance, stable_index)``.
        Odd-node matching passes ``pair_owner`` and is ordered by the legacy
        global key ``(distance, min_node, max_node)``.
        """

        best_key: tuple[float, ...] | None = None
        best_owner: int | None = None
        pending: list[tuple[float, int, _SpatialNode]] = [
            (self._bounds_distance(self.root, target), self.root.index, self.root)
        ]
        while pending:
            lower_bound, _, node = heapq.heappop(pending)
            if best_key is not None and lower_bound > best_key[0] + _EPSILON:
                break
            if node.active_count == 0:
                continue
            if node.feature_indices:
                for feature_index in node.feature_indices:
                    if not self.active[feature_index]:
                        continue
                    feature = self.features[feature_index]
                    if feature.owner == exclude_owner:
                        continue
                    projected = _project_point(target, feature.start, feature.end)
                    distance = target.distance_to(projected)
                    if pair_owner is None:
                        candidate_key: tuple[float, ...] = (distance, feature.owner)
                    else:
                        candidate_key = (
                            distance,
                            min(pair_owner, feature.owner),
                            max(pair_owner, feature.owner),
                        )
                    if best_key is None or candidate_key < best_key:
                        best_key = candidate_key
                        best_owner = feature.owner
                continue
            for child in (node.left, node.right):
                if child is None or child.active_count == 0:
                    continue
                heapq.heappush(
                    pending,
                    (self._bounds_distance(child, target), child.index, child),
                )
        if best_key is None or best_owner is None:
            raise PlanningError("spatial nearest query has no active candidate")
        return best_key[0], best_owner

    @staticmethod
    def _bounds_distance(node: _SpatialNode, target: Point) -> float:
        dx = (
            node.min_x - target.x
            if target.x < node.min_x
            else target.x - node.max_x
            if target.x > node.max_x
            else 0.0
        )
        dy = (
            node.min_y - target.y
            if target.y < node.min_y
            else target.y - node.max_y
            if target.y > node.max_y
            else 0.0
        )
        return math.hypot(dx, dy)


class _WeldIndex:
    """Local exact lookup for warning suppression at authored welds."""

    def __init__(self, welds: tuple[_Weld, ...], weld_tol: float) -> None:
        self.radius = weld_tol + _EPSILON
        self.welds = welds
        buckets: dict[tuple[int, int], list[_Weld]] = defaultdict(list)
        for weld in welds:
            buckets[self._bucket(weld.point)].append(weld)
        self.buckets = {key: tuple(values) for key, values in buckets.items()}

    def _bucket(self, point: Point) -> tuple[int, int]:
        return math.floor(point.x / self.radius), math.floor(point.y / self.radius)

    def contains(
        self,
        point: Point,
        left_key: _ProvenanceKey,
        right_key: _ProvenanceKey,
    ) -> bool:
        bucket_x, bucket_y = self._bucket(point)
        return any(
            point.distance_to(weld.point) <= self.radius
            and left_key in weld.provenance_keys
            and right_key in weld.provenance_keys
            for dx in (-1, 0, 1)
            for dy in (-1, 0, 1)
            for weld in self.buckets.get((bucket_x + dx, bucket_y + dy), ())
        )

    def near_both(
        self,
        left_point: Point,
        right_point: Point,
        left_key: _ProvenanceKey,
        right_key: _ProvenanceKey,
        radius: float,
    ) -> bool:
        """Return whether one authored weld lies within ``radius`` of both points."""

        return any(
            left_point.distance_to(weld.point) <= radius
            and right_point.distance_to(weld.point) <= radius
            and left_key in weld.provenance_keys
            and right_key in weld.provenance_keys
            for weld in self.welds
        )

    def contains_both(
        self,
        left_point: Point,
        right_point: Point,
        left_key: _ProvenanceKey,
        right_key: _ProvenanceKey,
    ) -> bool:
        """Return whether the same authored weld anchors both closest points."""

        bucket_x, bucket_y = self._bucket(left_point)
        return any(
            left_point.distance_to(weld.point) <= self.radius
            and right_point.distance_to(weld.point) <= self.radius
            and left_key in weld.provenance_keys
            and right_key in weld.provenance_keys
            for dx in (-1, 0, 1)
            for dy in (-1, 0, 1)
            for weld in self.buckets.get((bucket_x + dx, bucket_y + dy), ())
        )


class _UnionFind:
    def __init__(self, size: int) -> None:
        self.parent = list(range(size))
        self.rank = [0] * size

    def find(self, value: int) -> int:
        parent = self.parent[value]
        while parent != value:
            self.parent[value] = self.parent[parent]
            value = self.parent[value]
            parent = self.parent[value]
        return value

    def union(self, left: int, right: int) -> None:
        left_root = self.find(left)
        right_root = self.find(right)
        if left_root == right_root:
            return
        if self.rank[left_root] < self.rank[right_root]:
            left_root, right_root = right_root, left_root
        self.parent[right_root] = left_root
        if self.rank[left_root] == self.rank[right_root]:
            self.rank[left_root] += 1


def plan_design(
    design: Design,
    *,
    nozzle_diameter: float = DEFAULT_NOZZLE_DIAMETER,
    bead_width: float | None = None,
    weld_tol: float = DEFAULT_WELD_TOL,
    kiss: bool = False,
    kiss_tol: float | None = None,
    overlap_fraction: float = DEFAULT_OVERLAP_FRACTION,
    layer_height: float = DEFAULT_LAYER_HEIGHT,
    travel_lift: float | None = None,
    start_point: Point | None = None,
    work_bounds: Bounds | None = None,
    auto_center: bool = True,
    offset: Point = _ORIGIN,
    z_mode: ZMode = ZMode.CALIBRATED,
) -> Plan:
    """Plan one flattened design through F3 stages A/B/C and F4 placement.

    ``work_bounds`` is supplied by the selected printer profile.  Auto-centering
    is intentionally a no-op when no bounds are supplied; this keeps the
    geometry function independent of profile loading and machine I/O.  ``offset``
    is an additive nudge after auto-centering. Kiss-hop stage B is opt-in so the
    frozen stage-A behavior remains the default.
    """

    nozzle_diameter = _positive_finite(nozzle_diameter, "nozzle_diameter")
    resolved_bead_width = (
        nozzle_diameter if bead_width is None else _positive_finite(bead_width, "bead_width")
    )
    weld_tol = _nonnegative_finite(weld_tol, "weld_tol")
    overlap_fraction = _nonnegative_finite(overlap_fraction, "overlap_fraction")
    resolved_kiss_tol = (
        resolved_bead_width * overlap_fraction
        if kiss_tol is None
        else _nonnegative_finite(kiss_tol, "kiss_tol")
    )
    layer_height = _positive_finite(layer_height, "layer_height")
    resolved_travel_lift = (
        2.0 * layer_height
        if travel_lift is None
        else _nonnegative_finite(travel_lift, "travel_lift")
    )
    _finite_point(offset, "offset")
    if start_point is not None:
        _finite_point(start_point, "start_point")
    try:
        z_mode = ZMode(z_mode)
    except ValueError as exc:
        raise PlanningError(f"unsupported z_mode: {z_mode!r}") from exc

    polylines, shared_polylines = _merge_shared_lines(design.polylines, resolved_bead_width)
    edges, node_points, weld_points = _build_weld_graph(polylines, weld_tol)
    strokes = _chain_components(edges, node_points, shared_polylines)
    translation = _placement_translation(strokes, work_bounds, auto_center, offset)
    strokes = tuple(_translate_stroke(stroke, translation) for stroke in strokes)
    weld_points = tuple(
        replace(weld, point=_translate(weld.point, translation)) for weld in weld_points
    )
    inherited_warnings = tuple(
        _translate_warning(warning, translation) for warning in design.warnings
    )

    stage_a_ordered = _order_strokes(strokes, start_point)
    if kiss:
        kissed_strokes, kiss_merged_pairs = _kiss_hop_strokes(strokes, resolved_kiss_tol)
        ordered = _order_strokes(kissed_strokes, start_point)
        # Analyze the authored stage-A geometry so deliberate hops cannot hide
        # genuine crossing/tight/open/out-of-bed findings. Only under-spacing
        # for directly detected kiss pairs is intentionally suppressed.
        warning_strokes = stage_a_ordered
    else:
        ordered = stage_a_ordered
        warning_strokes = ordered
        kiss_merged_pairs = frozenset()
    travels = tuple(
        Travel(
            id=f"travel-{index:04d}",
            start=earlier.points[-1],
            end=later.points[0],
            lift=resolved_travel_lift,
            from_stroke_id=f"stroke-{index:04d}",
            to_stroke_id=f"stroke-{index + 1:04d}",
        )
        for index, (earlier, later) in enumerate(pairwise(ordered))
    )
    geometry_warnings, intersections = _geometry_warnings(
        warning_strokes,
        weld_points=weld_points,
        weld_tol=weld_tol,
        nozzle_diameter=nozzle_diameter,
        bead_width=resolved_bead_width,
        overlap_fraction=overlap_fraction,
        kiss_merged_pairs=kiss_merged_pairs,
        z_mode=z_mode,
        work_bounds=work_bounds,
    )
    warnings = (*inherited_warnings, *geometry_warnings)
    bounds = _stroke_bounds(ordered, fallback=_translate(Point(0.0, 0.0), translation))
    document_bounds = (
        None
        if design.document_bounds is None
        else Bounds(
            design.document_bounds.min_x + translation.x,
            design.document_bounds.max_x + translation.x,
            design.document_bounds.min_y + translation.y,
            design.document_bounds.max_y + translation.y,
            design.document_bounds.min_z,
            design.document_bounds.max_z,
        )
    )
    public_strokes = tuple(
        Stroke(
            id=f"stroke-{index:04d}",
            points=stroke.points,
            provenance=stroke.provenance,
            closed=stroke.closed,
            source_edge_ids=stroke.source_edge_ids,
            times_laid=stroke.times_laid,
        )
        for index, stroke in enumerate(ordered)
    )
    return Plan(
        id=f"{design.id}-plan",
        design_id=design.id,
        strokes=public_strokes,
        travels=travels,
        warnings=tuple(warnings),
        bounds=bounds,
        nozzle_diameter=nozzle_diameter,
        bead_width=bead_width,
        intersections=intersections,
        document_bounds=document_bounds,
    )


def _positive_finite(value: float, label: str) -> float:
    value = float(value)
    if not math.isfinite(value) or value <= 0:
        raise PlanningError(f"{label} must be finite and positive")
    return value


def _nonnegative_finite(value: float, label: str) -> float:
    value = float(value)
    if not math.isfinite(value) or value < 0:
        raise PlanningError(f"{label} must be finite and nonnegative")
    return value


def _finite_point(point: Point, label: str) -> None:
    if not math.isfinite(point.x) or not math.isfinite(point.y):
        raise PlanningError(f"{label} coordinates must be finite")


def _build_weld_graph(
    polylines: tuple[Polyline, ...], weld_tol: float
) -> tuple[tuple[_Edge, ...], dict[int, Point], tuple[_Weld, ...]]:
    endpoints: list[_Endpoint] = []
    for edge_index, polyline in enumerate(polylines):
        if any(
            not math.isfinite(value) for point in polyline.points for value in (point.x, point.y)
        ):
            raise PlanningError(f"polyline {edge_index} contains non-finite coordinates")
        end_point = polyline.points[0] if polyline.closed else polyline.points[-1]
        endpoints.extend(
            (
                _Endpoint(edge_index, False, polyline.points[0]),
                _Endpoint(edge_index, True, end_point),
            )
        )
    union = _UnionFind(len(endpoints))
    if weld_tol == 0:
        exact: dict[tuple[float, float], int] = {}
        for index, endpoint in enumerate(endpoints):
            key = (endpoint.point.x, endpoint.point.y)
            if key in exact:
                union.union(index, exact[key])
            else:
                exact[key] = index
    elif endpoints:
        buckets: dict[tuple[int, int], list[int]] = defaultdict(list)
        for index, endpoint in enumerate(endpoints):
            bucket = (
                math.floor(endpoint.point.x / weld_tol),
                math.floor(endpoint.point.y / weld_tol),
            )
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for other in buckets.get((bucket[0] + dx, bucket[1] + dy), ()):
                        if (
                            endpoint.point.distance_to(endpoints[other].point)
                            <= weld_tol + _EPSILON
                        ):
                            union.union(index, other)
            buckets[bucket].append(index)

    grouped: dict[int, list[int]] = defaultdict(list)
    for index in range(len(endpoints)):
        grouped[union.find(index)].append(index)
    ordered_groups = sorted(grouped.values(), key=min)
    endpoint_node: dict[int, int] = {}
    node_points: dict[int, Point] = {}
    for node_index, members in enumerate(ordered_groups):
        node_points[node_index] = Point(
            sum(endpoints[index].point.x for index in members) / len(members),
            sum(endpoints[index].point.y for index in members) / len(members),
        )
        for endpoint_index in members:
            endpoint_node[endpoint_index] = node_index

    edges: list[_Edge] = []
    node_source_edges: dict[int, set[int]] = defaultdict(set)
    for index, polyline in enumerate(polylines):
        start_node = endpoint_node[index * 2]
        end_node = endpoint_node[index * 2 + 1]
        points = list(polyline.points)
        if polyline.closed and points[-1].distance_to(points[0]) > _EPSILON:
            points.append(points[0])
        points[0] = node_points[start_node]
        points[-1] = node_points[end_node]
        edge = _Edge(
            index=index,
            edge_id=f"edge-{index:06d}",
            polyline=polyline,
            start_node=start_node,
            end_node=end_node,
            points=tuple(points),
        )
        edges.append(edge)
        node_source_edges[start_node].add(index)
        node_source_edges[end_node].add(index)
    # A closed polyline's arbitrary SVG seam is not a junction.  Only points
    # shared by distinct authored edges are true welds for crossing suppression.
    weld_points = tuple(
        _Weld(
            node_points[node],
            frozenset(
                _provenance_key(polylines[index].provenance) for index in node_source_edges[node]
            ),
        )
        for node in sorted(node_source_edges)
        if len(node_source_edges[node]) >= 2
    )
    return tuple(edges), node_points, weld_points


# ---------------------------------------------------------------------------
# Lines drawn on top of each other become one line (Pete, 2026-12-03)
# ---------------------------------------------------------------------------

_SHARE_STEP = 0.5
_SHARE_ALIGN = 0.5
_SHARE_STUB = 1.0
_SHARE_MAX_PASSES = 400


@dataclass(slots=True)
class _Piece:
    """One drawn line, or part of one, while shared stretches are being found."""

    points: tuple[Point, ...]
    provenance: Provenance
    closed: bool
    owner: int
    shared: bool
    source: Polyline | None


class _PieceGeometry:
    """A piece sampled along its length, vertices included."""

    def __init__(self, piece: _Piece) -> None:
        xy = np.array([(p.x, p.y) for p in piece.points], dtype=float)
        if piece.closed and np.hypot(*(xy[0] - xy[-1])) > _EPSILON:
            xy = np.vstack([xy, xy[:1]])
        steps = np.hypot(*np.diff(xy, axis=0).T)
        cum = np.concatenate([[0.0], np.cumsum(steps)])
        self.xy = xy
        self.cum = cum
        self.total = float(cum[-1])
        self.closed = piece.closed
        if self.total <= _EPSILON:
            self.s = np.zeros(0)
            self.dense = np.zeros((0, 2))
            self.leaving = np.zeros((0, 2))
            self.arriving = np.zeros((0, 2))
            return
        grid = np.arange(0.0, self.total, _SHARE_STEP)
        arcs = np.sort(np.concatenate([grid, cum[:-1] if piece.closed else cum]))
        keep = np.concatenate([[True], np.diff(arcs) > 1e-9])
        arcs = arcs[keep]
        if piece.closed:
            arcs = arcs[arcs < self.total - 1e-9]
        self.s = arcs
        self.dense = self.at(arcs)
        ahead = np.roll(self.dense, -1, axis=0)
        behind = np.roll(self.dense, 1, axis=0)
        if not piece.closed:
            ahead[-1] = self.dense[-1]
            behind[0] = self.dense[0]
        # The direction the line leaves each sample, and the one it arrived by:
        # at a corner they differ, and either may run alongside a neighbour.
        self.leaving = self._unit(ahead - self.dense, self.dense - behind)
        self.arriving = self._unit(self.dense - behind, ahead - self.dense)

    @staticmethod
    def _unit(vector: np.ndarray, fallback: np.ndarray) -> np.ndarray:
        norm = np.hypot(vector[:, 0], vector[:, 1])
        empty = norm <= _EPSILON
        vector = np.where(empty[:, None], fallback, vector)
        norm = np.hypot(vector[:, 0], vector[:, 1])
        norm[norm <= _EPSILON] = 1.0
        return vector / norm[:, None]

    def at(self, arcs: np.ndarray) -> np.ndarray:
        if self.closed:
            arcs = np.mod(arcs, self.total)
        return np.column_stack(
            [np.interp(arcs, self.cum, self.xy[:, 0]), np.interp(arcs, self.cum, self.xy[:, 1])]
        )

    def path(self, start: float, end: float) -> list[Point]:
        """The line between two arc positions, original vertices kept."""

        if self.closed:
            laps = (0.0, self.total)
            vertex_arcs, vertex_xy = self.cum[:-1], self.xy[:-1]
        else:
            laps = (0.0,)
            vertex_arcs, vertex_xy = self.cum[1:-1], self.xy[1:-1]
        # The vertices strictly inside the stretch, each lap of a loop in turn,
        # picked out with whole arrays rather than one vertex at a time; the
        # same sums and tests, and the same order (by arc, then by index).
        found_arcs: list[np.ndarray] = []
        found_indices: list[np.ndarray] = []
        for lap in laps:
            lapped = vertex_arcs + lap
            within = np.flatnonzero((start + 1e-9 < lapped) & (lapped < end - 1e-9))
            found_arcs.append(lapped[within])
            found_indices.append(within)
        all_arcs = np.concatenate(found_arcs)
        all_indices = np.concatenate(found_indices)
        order = np.lexsort((all_indices, all_arcs))
        all_arcs, all_indices = all_arcs[order], all_indices[order]
        first = self.at(np.array([start]))[0]
        last_point = self.at(np.array([end]))[0]
        if np.all(np.diff(np.concatenate([[start], all_arcs])) > 1e-9):
            # No vertex sits on the one before it, so the walk below would keep
            # every one of them.
            kept = all_indices
        else:
            kept_list: list[int] = []
            last = start
            for arc, index in zip(all_arcs.tolist(), all_indices.tolist(), strict=True):
                if arc - last > 1e-9:
                    kept_list.append(index)
                    last = arc
            kept = np.array(kept_list, dtype=np.int64)
        return [
            Point(x, y)
            for x, y in (
                (float(first[0]), float(first[1])),
                *vertex_xy[kept].tolist(),
                (float(last_point[0]), float(last_point[1])),
            )
        ]


@dataclass(slots=True)
class _PieceMemo:
    """What one merge has worked out for one piece so far."""

    piece: _Piece
    geometry: _PieceGeometry | None = None
    line: shapely.Geometry | None = None
    band: shapely.Geometry | None = None
    band_area: float | None = None


class _MergeMemo:
    """What one merge of shared lines works out for each piece, kept per piece.

    A piece no stretch touched is carried into the next pass as the very same
    object, so its samples, its line, its band and how much of another piece
    lies in its band are what they were, and are not worked out again
    (requested 2026-12-06: the wheel took a minute).  Each entry keeps its
    piece and is matched by identity, so a new piece never reads an old one's.
    """

    def __init__(self, near: float) -> None:
        self.near = near
        self._pieces: dict[int, _PieceMemo] = {}
        self._overlaps: dict[tuple[int, int], tuple[_Piece, _Piece, float]] = {}

    def keep_only(self, pieces: list[_Piece]) -> None:
        """Forget every piece the merge no longer has."""

        live = {id(piece) for piece in pieces}
        self._pieces = {key: memo for key, memo in self._pieces.items() if key in live}
        self._overlaps = {
            key: value for key, value in self._overlaps.items() if key[0] in live and key[1] in live
        }

    def of(self, piece: _Piece) -> _PieceMemo:
        memo = self._pieces.get(id(piece))
        if memo is None or memo.piece is not piece:
            memo = _PieceMemo(piece)
            self._pieces[id(piece)] = memo
        return memo

    def geometry(self, piece: _Piece) -> _PieceGeometry:
        memo = self.of(piece)
        if memo.geometry is None:
            memo.geometry = _PieceGeometry(piece)
        return memo.geometry

    def overlap(self, one: _Piece, other: _Piece) -> float | None:
        found = self._overlaps.get((id(one), id(other)))
        if found is None or found[0] is not one or found[1] is not other:
            return None
        return found[2]

    def remember_overlap(self, one: _Piece, other: _Piece, length: float) -> None:
        self._overlaps[(id(one), id(other))] = (one, other, length)


def _merge_shared_lines(
    polylines: tuple[Polyline, ...], bead_width: float
) -> tuple[tuple[Polyline, ...], frozenset[int]]:
    """Make lines drawn on top of each other one line.

    A shared stretch is a run where one line's centre stays within half a bead
    of another line (or of itself, more than three beads away along the line)
    for at least three beads of length. One copy is kept, halfway between the
    two, both lines are cut at the ends of the stretch, and every remaining
    piece ends exactly on the shared piece's end points so they weld into
    three-way meetings (Pete, 2026-12-03).

    Returns the lines to plan and the indexes of the shared pieces among them.
    A drawing with no shared stretch comes back unchanged, the same objects.
    """

    near = bead_width / 2.0
    least = 3.0 * bead_width
    if not polylines or sum(line.length for line in polylines) < least:
        return polylines, frozenset()
    if any(
        not math.isfinite(value) for line in polylines for p in line.points for value in (p.x, p.y)
    ):
        return polylines, frozenset()
    pieces = [
        _Piece(line.points, line.provenance, line.closed, index, False, line)
        for index, line in enumerate(polylines)
    ]
    changed = False
    memo = _MergeMemo(near)
    for _ in range(_SHARE_MAX_PASSES):
        memo.keep_only(pieces)
        stretches = _find_shared_stretches(pieces, near, least, memo)
        if not stretches:
            break
        pieces, applied = _apply_shared_stretches(pieces, stretches, memo)
        if not applied:
            break
        changed = True
    if not changed:
        return polylines, frozenset()
    pieces = _drop_leftover_crumbs(pieces, near, least)
    output: list[Polyline] = []
    shared: set[int] = set()
    for piece in pieces:
        if piece.shared:
            shared.add(len(output))
        output.append(
            piece.source
            if piece.source is not None
            else Polyline(piece.points, piece.provenance, piece.closed)
        )
    return tuple(output), frozenset(shared)


def _drop_leftover_crumbs(pieces: list[_Piece], near: float, least: float) -> list[_Piece]:
    """Leave out the crumbs that cutting two lines apart leaves behind.

    Where both lines turn a corner a little apart, each leaves a short piece
    joining the same two points.  Two such pieces lying within half a bead of
    each other are one stretch, too short for the three-bead rule only because
    they are short, and they cannot be a crossing since they share both ends;
    one is kept.  A leftover shorter than a millimetre that runs off a shared
    end to nothing is the two lines' ends a fraction apart; it is left out.
    Pieces as drawn are never touched (Pete, 2026-12-03).
    """

    def key(point: Point) -> tuple[float, float]:
        return (round(point.x, 6), round(point.y, 6))

    ends: dict[tuple[float, float], int] = defaultdict(int)
    for piece in pieces:
        if not piece.closed:
            ends[key(piece.points[0])] += 1
            ends[key(piece.points[-1])] += 1
    kept: list[_Piece] = []
    seen: list[_Piece] = []
    for piece in pieces:
        leftover = piece.source is None and not piece.shared and not piece.closed
        length = sum(a.distance_to(b) for a, b in pairwise(piece.points))
        if leftover and length < least:
            first, last = key(piece.points[0]), key(piece.points[-1])
            line = LineString([(point.x, point.y) for point in piece.points])
            if any(
                {first, last} == {key(other.points[0]), key(other.points[-1])}
                and line.hausdorff_distance(
                    LineString([(point.x, point.y) for point in other.points])
                )
                <= near + 1e-9
                for other in seen
            ):
                continue
            if length < _SHARE_STUB and min(ends[first], ends[last]) == 1 < max(
                ends[first], ends[last]
            ):
                continue
            seen.append(piece)
        kept.append(piece)
    return kept


@dataclass(slots=True)
class _Stretch:
    piece: int
    other: int
    start: float
    length: float
    mids: np.ndarray
    first_match: float
    last_match: float
    full_loop: bool
    # How far, and which way, the match moves along the other line from the
    # stretch's first sample to its last.  On a closed line the two end
    # positions alone cannot say which way round it ran, and a match longer
    # than half the loop would be read the short way round, cutting the
    # wrong part of the loop away.
    match_travel: float


def _possibly_shared(
    pieces: list[_Piece], near: float, least: float, memo: _MergeMemo | None = None
) -> tuple[list[int], list[int]]:
    """The pieces that could take part in a shared stretch, found cheaply.

    A run of ``least`` along another line needs that much of the line inside
    the other's band, so most drawings are ruled out without sampling anything.
    Returns the pieces worth searching from, and the pieces a search may land
    on: every piece long enough to fold back is one of the latter, so the
    nearest line found beside a searched one is the same as when every such
    piece is searched.
    """

    if not pieces:
        return [], []
    if memo is None:
        memo = _MergeMemo(near)
    memos = [memo.of(piece) for piece in pieces]
    lines = np.empty(len(pieces), dtype=object)
    for index, (piece, piece_memo) in enumerate(zip(pieces, memos, strict=True)):
        if piece_memo.line is None:
            ring = (*piece.points, piece.points[0]) if piece.closed else piece.points
            piece_memo.line = shapely.linestrings([(p.x, p.y) for p in ring])
        lines[index] = piece_memo.line
    lengths = shapely.length(lines)
    # A line can only run alongside itself when it is long enough to fold back,
    # and then its own band overlaps itself: two runs of it within ``near`` of
    # each other for ``least`` share a strip at least ``near`` wide and
    # ``least`` long, so its band falls short of a plain band (length x 2 near,
    # plus round end caps on an open line) by at least near x least.  Corners
    # lose a little too, so anything short by half that is looked at closely;
    # a line short by less cannot run along itself and is left out here.
    long_enough = np.flatnonzero(lengths >= 2.0 * least - 1e-6)
    chosen: set[int] = set()
    landing: set[int] = {int(i) for i in long_enough}
    if len(long_enough):
        _remember_bands(memos, lines, long_enough, near)
        bands = np.array([memos[i].band_area for i in long_enough], dtype=np.float64)
        caps = np.array([0.0 if pieces[i].closed else math.pi * near * near for i in long_enough])
        short_by = lengths[long_enough] * 2.0 * near + caps - bands
        chosen = {
            int(i)
            for i, lost in zip(long_enough, short_by, strict=True)
            if lost >= 0.5 * near * least
        }
    sources = np.flatnonzero(lengths >= least - 1e-6)
    if len(sources) and len(pieces) > 1:
        hits = STRtree(lines).query(lines[sources], predicate="dwithin", distance=near)
        first = sources[hits[0]]
        second = hits[1]
        apart = first != second
        first, second = first[apart], second[apart]
        if len(first):
            overlap = _band_overlaps(pieces, memos, memo, lines, first, second, near)
            for one, other in zip(
                first[overlap >= least - 1e-6], second[overlap >= least - 1e-6], strict=True
            ):
                chosen.update((int(one), int(other)))
                landing.update((int(one), int(other)))
    if not chosen:
        return [], []
    # Only a piece within reach of a searched one can be landed on.
    searched = np.array(sorted(chosen))
    candidates = np.array(sorted(landing | chosen))
    reach = STRtree(lines[candidates]).query(lines[searched], predicate="dwithin", distance=near)
    landing = {int(i) for i in candidates[reach[1]]} | chosen
    return sorted(chosen), sorted(landing)


def _remember_bands(
    memos: list[_PieceMemo], lines: np.ndarray, which: np.ndarray, near: float
) -> None:
    """Give each piece in ``which`` its band, half a bead round it, and its area.

    The ones not yet worked out are buffered together in one call; a buffer is
    worked out line by line, so each comes out as it would alone.
    """

    missing = [int(i) for i in which if memos[int(i)].band is None]
    if not missing:
        return
    bands = shapely.buffer(lines[missing], near)
    areas = shapely.area(bands)
    for index, band, area in zip(missing, bands, areas, strict=True):
        memos[index].band = band
        memos[index].band_area = float(area)


def _band_overlaps(
    pieces: list[_Piece],
    memos: list[_PieceMemo],
    memo: _MergeMemo,
    lines: np.ndarray,
    first: np.ndarray,
    second: np.ndarray,
    near: float,
) -> np.ndarray:
    """How long a stretch of each ``first`` piece lies in the ``second`` one's band."""

    overlap = np.empty(len(first), dtype=np.float64)
    missing: list[int] = []
    for row, (one, other) in enumerate(zip(first.tolist(), second.tolist(), strict=True)):
        known = memo.overlap(pieces[one], pieces[other])
        if known is None:
            missing.append(row)
        else:
            overlap[row] = known
    if missing:
        ones = first[missing]
        others = second[missing]
        _remember_bands(memos, lines, np.unique(others), near)
        bands = np.empty(len(missing), dtype=object)
        for row, other in enumerate(others.tolist()):
            bands[row] = memos[other].band
        lengths = shapely.length(shapely.intersection(lines[ones], bands))
        for row, one, other, length in zip(
            missing, ones.tolist(), others.tolist(), lengths.tolist(), strict=True
        ):
            overlap[row] = length
            memo.remember_overlap(pieces[one], pieces[other], length)
    return overlap


def _find_shared_stretches(
    pieces: list[_Piece], near: float, least: float, memo: _MergeMemo | None = None
) -> list[_Stretch]:
    if memo is None:
        memo = _MergeMemo(near)
    searched, active = _possibly_shared(pieces, near, least, memo)
    if not searched:
        return []
    geoms = {index: memo.geometry(pieces[index]) for index in active}
    seg_start: list[np.ndarray] = []
    seg_end: list[np.ndarray] = []
    seg_arc0: list[np.ndarray] = []
    seg_arc1: list[np.ndarray] = []
    seg_piece: list[np.ndarray] = []
    for index, geom in geoms.items():
        count = len(geom.s)
        if count < 2:
            continue
        ends = np.roll(geom.dense, -1, axis=0) if geom.closed else geom.dense[1:]
        starts = geom.dense if geom.closed else geom.dense[:-1]
        arcs_end = np.append(geom.s[1:], geom.total) if geom.closed else geom.s[1:]
        arcs_start = geom.s if geom.closed else geom.s[:-1]
        seg_start.append(starts)
        seg_end.append(ends)
        seg_arc0.append(arcs_start)
        seg_arc1.append(arcs_end)
        seg_piece.append(np.full(len(starts), index))
    if not seg_start:
        return []
    p0 = np.vstack(seg_start)
    p1 = np.vstack(seg_end)
    arc0 = np.concatenate(seg_arc0)
    arc1 = np.concatenate(seg_arc1)
    owner_of = np.concatenate(seg_piece)
    segments = shapely.linestrings(np.stack([p0, p1], axis=1))
    tree = STRtree(segments)

    wanted = set(searched)
    sources = [i for i, g in geoms.items() if i in wanted and g.total >= least and len(g.s)]
    if not sources:
        return []
    src_xy = np.vstack([geoms[i].dense for i in sources])
    src_piece = np.concatenate([np.full(len(geoms[i].s), i) for i in sources])
    src_arc = np.concatenate([geoms[i].s for i in sources])
    src_leaving = np.vstack([geoms[i].leaving for i in sources])
    src_arriving = np.vstack([geoms[i].arriving for i in sources])
    totals = np.zeros(len(pieces))
    closed = np.zeros(len(pieces), dtype=bool)
    for index, geom in geoms.items():
        totals[index] = geom.total
        closed[index] = geom.closed

    # Every sample is paired with each segment within half a bead of it, in
    # the order the tree's own dwithin query gives.  That query asks the tree
    # for the segments whose boxes meet the sample's box grown by half a bead,
    # in the tree's order, and keeps those within reach; asking for the same
    # boxes here gives the same candidates in the same order, and the reach is
    # then decided below.  This was the slowest step of joining a layer's walls
    # (requested 2026-12-06: the wheel took a minute).
    hits = tree.query(
        shapely.box(
            src_xy[:, 0] - near, src_xy[:, 1] - near, src_xy[:, 0] + near, src_xy[:, 1] + near
        )
    )
    si, gi = hits[0], hits[1]
    # Most candidates are the sample's own neighbours along its line, which
    # the test below always drops: a segment of the same piece whose two ends
    # are both within ``least`` along the line of the sample is dropped
    # wherever on it the match falls.  Those are left out first, on their arc
    # positions alone, so the work below is done for the rest only.
    arc_here = src_arc[si]
    neighbour = (src_piece[si] == owner_of[gi]) & (
        np.maximum(np.abs(arc_here - arc0[gi]), np.abs(arc_here - arc1[gi])) <= least
    )
    si, gi = si[~neighbour], gi[~neighbour]
    origin = p0[gi]
    delta = p1[gi] - origin
    length_sq = (delta * delta).sum(axis=1)
    u = np.where(
        length_sq > 0,
        ((src_xy[si] - origin) * delta).sum(axis=1) / np.where(length_sq > 0, length_sq, 1.0),
        0.0,
    )
    u = np.clip(u, 0.0, 1.0)
    match_arc = arc0[gi] + u * (arc1[gi] - arc0[gi])
    match_piece = owner_of[gi]
    same = src_piece[si] == match_piece
    gap = np.abs(src_arc[si] - match_arc)
    gap = np.where(closed[match_piece], np.minimum(gap, totals[match_piece] - gap), gap)
    # A line's own samples close along it are never kept, so they are left out
    # before anything else is worked out for them.  Each value is worked out
    # pair by pair, so leaving pairs out changes none of the others.
    apart = ~(same & (gap <= least + 1e-9))
    si, gi, u, origin, delta, match_arc, match_piece = (
        si[apart],
        gi[apart],
        u[apart],
        origin[apart],
        delta[apart],
        match_arc[apart],
        match_piece[apart],
    )
    foot = origin + u[:, None] * delta
    offset = foot - src_xy[si]
    dist = np.hypot(offset[:, 0], offset[:, 1])
    # Within reach as the tree's query decides it.  The distance here and the
    # one the query measures each differ from the true distance by far less
    # than ``margin``, so they can only disagree on a pair within ``margin``
    # of the reach itself; for those few the query's own test is asked.
    margin = 1e-9 * (1.0 + near + float(np.abs(p0).max()))
    keep = (dist <= near + margin) & (dist <= near + 1e-9)
    close = np.flatnonzero(keep & (dist >= near - margin))
    if len(close):
        keep[close] = shapely.dwithin(shapely.points(src_xy[si[close]]), segments[gi[close]], near)
    si, gi, offset, dist, match_arc, match_piece, foot = (
        si[keep],
        gi[keep],
        offset[keep],
        dist[keep],
        match_arc[keep],
        match_piece[keep],
        foot[keep],
    )
    if not len(si):
        return []
    order = np.lexsort((match_arc, match_piece, np.round(dist, 9), si))
    si, offset, dist, match_arc, match_piece, foot = (
        si[order],
        offset[order],
        dist[order],
        match_arc[order],
        match_piece[order],
        foot[order],
    )
    first = np.concatenate([[True], si[1:] != si[:-1]])
    si, offset, dist, match_arc, match_piece, foot = (
        si[first],
        offset[first],
        dist[first],
        match_arc[first],
        match_piece[first],
        foot[first],
    )
    # Only a neighbour alongside counts, not one the line merely runs up to.
    along = np.minimum(
        np.abs((offset * src_leaving[si]).sum(axis=1)),
        np.abs((offset * src_arriving[si]).sum(axis=1)),
    )
    side_by_side = (dist <= 0.05) | (along <= _SHARE_ALIGN * dist)
    si, dist, match_arc, match_piece, foot = (
        si[side_by_side],
        dist[side_by_side],
        match_arc[side_by_side],
        match_piece[side_by_side],
        foot[side_by_side],
    )

    matched = np.full(len(src_xy), False)
    other = np.full(len(src_xy), -1)
    where = np.zeros(len(src_xy))
    foot_all = np.zeros((len(src_xy), 2))
    matched[si] = True
    other[si] = match_piece
    where[si] = match_arc
    foot_all[si] = foot

    stretches: list[_Stretch] = []
    cursor = 0
    for piece_index in sources:
        geom = geoms[piece_index]
        count = len(geom.s)
        block = slice(cursor, cursor + count)
        cursor += count
        ok = matched[block]
        if not ok.any():
            continue
        own = other[block]
        arcs_b = where[block]
        feet = foot_all[block]
        jump_limit = 2.0 * near + 2.0 * _SHARE_STEP
        move = np.abs(np.roll(arcs_b, -1) - arcs_b)
        safe = np.where(own >= 0, own, 0)
        move = np.where(closed[safe], np.minimum(move, totals[safe] - move), move)
        link = ok & np.roll(ok, -1) & (own == np.roll(own, -1)) & (move <= jump_limit)
        if not geom.closed:
            link[-1] = False
        if geom.closed and link.all():
            runs = [(list(range(count)), True)]
        else:
            if geom.closed:
                broken = np.flatnonzero(~link)
                begin = (int(broken[0]) + 1) % count
                sequence = [(begin + k) % count for k in range(count)]
            else:
                sequence = list(range(count))
            runs = []
            current: list[int] = []
            for k in sequence:
                if not ok[k]:
                    if current:
                        runs.append((current, False))
                    current = []
                    continue
                if current and not link[current[-1]]:
                    runs.append((current, False))
                    current = []
                current.append(k)
            if current:
                runs.append((current, False))
        for members, full in runs:
            members_arr = np.array(members)
            if full:
                span = geom.total
                start = float(geom.s[0])
            else:
                arcs = geom.s[members_arr].copy()
                arcs[arcs < arcs[0] - 1e-9] += geom.total
                span = float(arcs[-1] - arcs[0])
                start = float(geom.s[members_arr[0]])
            if not full and span < least - 1e-9:
                continue
            mids = (geom.dense[members_arr] + feet[members_arr]) / 2.0
            other_index = int(own[members_arr[0]])
            steps = np.diff(arcs_b[members_arr])
            if closed[other_index]:
                loop = totals[other_index]
                steps = (steps + loop / 2.0) % loop - loop / 2.0
            stretches.append(
                _Stretch(
                    piece=piece_index,
                    other=other_index,
                    start=start,
                    length=span,
                    mids=mids,
                    first_match=float(arcs_b[members_arr[0]]),
                    last_match=float(arcs_b[members_arr[-1]]),
                    full_loop=full,
                    match_travel=float(steps.sum()),
                )
            )
    return stretches


def _cut_piece(
    piece: _Piece,
    geom: _PieceGeometry,
    intervals: list[tuple[float, float, Point, Point]],
) -> list[_Piece] | None:
    """What is left of a piece once the given stretches are taken out.

    Each interval is ``(start, end, point_at_start, point_at_end)`` in arc
    length; the first and last points of a remaining piece are moved onto the
    shared piece's end points. Returns ``None`` when the intervals overlap.
    """

    ordered = sorted(intervals, key=lambda item: item[0])
    for earlier, later in pairwise(ordered):
        if earlier[1] > later[0] + 1e-9:
            return None
    pieces: list[_Piece] = []

    def keep(path: list[Point], first: Point | None, last: Point | None) -> None:
        if first is not None:
            path[0] = first
        if last is not None:
            path[-1] = last
        # A corner of the drawn line left right beside the shared piece's end
        # would be a stub of a fraction of a millimetre: leave it out.
        while len(path) > 2 and path[0].distance_to(path[1]) < _SHARE_STUB:
            del path[1]
        while len(path) > 2 and path[-1].distance_to(path[-2]) < _SHARE_STUB:
            del path[-2]
        pieces.append(_Piece(tuple(path), piece.provenance, False, piece.owner, piece.shared, None))

    if geom.closed:
        count = len(ordered)
        if ordered[-1][1] > ordered[0][0] + geom.total + 1e-9:
            return None
        for index, (_, end, _, end_point) in enumerate(ordered):
            following = ordered[(index + 1) % count]
            begin = following[0] + (geom.total if index == count - 1 else 0.0)
            if begin - end > 1e-6:
                keep(geom.path(end, begin), end_point, following[2])
        return pieces
    if ordered[0][0] > 1e-6:
        keep(geom.path(0.0, ordered[0][0]), None, ordered[0][2])
    for (_, end, _, end_point), following in pairwise(ordered):
        if following[0] - end > 1e-6:
            keep(geom.path(end, following[0]), end_point, following[2])
    if geom.total - ordered[-1][1] > 1e-6:
        keep(geom.path(ordered[-1][1], geom.total), ordered[-1][3], None)
    return pieces


def _apply_shared_stretches(
    pieces: list[_Piece], stretches: list[_Stretch], memo: _MergeMemo | None = None
) -> tuple[list[_Piece], int]:
    """Replace the stretches found in one pass by shared pieces; each line once."""

    geometry = _PieceGeometry if memo is None else memo.geometry

    replacement: dict[int, list[_Piece]] = {}
    applied = 0
    for stretch in sorted(
        stretches,
        key=lambda item: (
            min(item.piece, item.other),
            max(item.piece, item.other),
            item.start,
        ),
    ):
        a, b = stretch.piece, stretch.other
        if a in replacement or b in replacement:
            continue
        mids = stretch.mids
        keep_rows = np.concatenate([[True], np.hypot(*np.diff(mids, axis=0).T) > 1e-9])
        mids = mids[keep_rows]
        if len(mids) < 2:
            continue
        # The samples are only there to place the line halfway; drop the ones
        # that sit on a straight run so the shared piece is no denser than need be.
        trimmed = shapely.get_coordinates(LineString(mids).simplify(0.05, preserve_topology=False))
        shared_points = [Point(float(x), float(y)) for x, y in trimmed]
        geom_a = geometry(pieces[a])
        lower = min(a, b)
        if stretch.full_loop:
            other_piece = pieces[b]
            geom_b = geometry(other_piece)
            if (
                a == b
                or not geom_b.closed
                or not 0.5 * geom_a.total <= geom_b.total <= (1.5 * geom_a.total)
            ):
                continue
            body = _Piece(
                tuple(shared_points),
                pieces[lower].provenance,
                True,
                pieces[lower].owner,
                True,
                None,
            )
            replacement[lower] = [body]
            replacement[max(a, b)] = []
            applied += 1
            continue
        start_point, end_point = shared_points[0], shared_points[-1]
        interval_a = (stretch.start, stretch.start + stretch.length, start_point, end_point)
        geom_b = geom_a if a == b else geometry(pieces[b])
        first, last = stretch.first_match, stretch.last_match
        if geom_b.closed:
            forward = stretch.match_travel >= 0
            span = min(abs(stretch.match_travel), geom_b.total)
            low = first if forward else last
        else:
            forward = last >= first
            span = abs(last - first)
            low = min(first, last)
        if span < 0.25 * stretch.length or span > 4.0 * stretch.length + 10.0:
            continue
        interval_b = (
            low % geom_b.total if geom_b.closed else low,
            (low % geom_b.total if geom_b.closed else low) + span,
            start_point if forward else end_point,
            end_point if forward else start_point,
        )
        if a == b:
            left = _cut_piece(pieces[a], geom_a, [interval_a, interval_b])
            right: list[_Piece] | None = []
        else:
            left = _cut_piece(pieces[a], geom_a, [interval_a])
            right = _cut_piece(pieces[b], geom_b, [interval_b])
        if left is None or right is None:
            continue
        if lower == b and not forward:
            shared_points = shared_points[::-1]
        body = _Piece(
            tuple(shared_points), pieces[lower].provenance, False, pieces[lower].owner, True, None
        )
        if a == b:
            replacement[a] = [body, *left]
        elif lower == a:
            replacement[a] = [body, *left]
            replacement[b] = right
        else:
            replacement[b] = [body, *right]
            replacement[a] = left
        applied += 1
    if not applied:
        return pieces, 0
    output: list[_Piece] = []
    for index, piece in enumerate(pieces):
        output.extend(replacement.get(index, [piece]))
    return output, applied


def _chain_components(
    edges: tuple[_Edge, ...],
    node_points: dict[int, Point],
    shared_edges: frozenset[int] = frozenset(),
) -> tuple[_PlannedStroke, ...]:
    if not edges:
        return ()
    incident: dict[int, list[int]] = defaultdict(list)
    for edge in edges:
        incident[edge.start_node].append(edge.index)
        if edge.end_node != edge.start_node:
            incident[edge.end_node].append(edge.index)
    unassigned = set(range(len(edges)))
    output: list[_PlannedStroke] = []
    while unassigned:
        seed = min(unassigned)
        component_edges: set[int] = set()
        pending = [seed]
        while pending:
            edge_index = pending.pop()
            if edge_index in component_edges:
                continue
            component_edges.add(edge_index)
            edge = edges[edge_index]
            for node in (edge.start_node, edge.end_node):
                pending.extend(other for other in incident[node] if other not in component_edges)
        unassigned.difference_update(component_edges)
        merged = not shared_edges.isdisjoint(component_edges)
        for route in _component_routes(component_edges, edges, node_points, merged=merged):
            output.append(_route_to_stroke(route, edges, node_points, merged=merged))
    return tuple(output)


def _kiss_hop_strokes(
    strokes: tuple[_PlannedStroke, ...], kiss_tol: float
) -> tuple[tuple[_PlannedStroke, ...], frozenset[_ProvenancePair]]:
    """Merge each connected closed-loop kiss cluster through a deterministic MST."""

    closed_count = sum(stroke.closed for stroke in strokes)
    open_parents = {index for index, stroke in enumerate(strokes) if _is_open_parent(stroke)}
    if closed_count < 2 and not (closed_count and open_parents):
        return strokes, frozenset()
    kiss_edges, merged_pairs = _detect_kiss_edges(strokes, kiss_tol)
    if not kiss_edges:
        return strokes, frozenset()

    spanning_union = _UnionFind(len(strokes))
    # A routed shared-line drawing can only be a parent, so no cluster may
    # hold two of them: neither could be the one that is hopped into.
    has_open_parent = {index: index in open_parents for index in range(len(strokes))}
    tree_edges: list[_KissEdge] = []
    for edge in sorted(kiss_edges, key=_kiss_edge_key):
        left_root = spanning_union.find(edge.left_stroke)
        right_root = spanning_union.find(edge.right_stroke)
        if left_root == right_root:
            continue
        if has_open_parent[left_root] and has_open_parent[right_root]:
            continue
        spanning_union.union(left_root, right_root)
        has_open_parent[spanning_union.find(left_root)] = (
            has_open_parent[left_root] or has_open_parent[right_root]
        )
        tree_edges.append(edge)

    adjacency: dict[int, list[_KissEdge]] = defaultdict(list)
    for edge in tree_edges:
        adjacency[edge.left_stroke].append(edge)
        adjacency[edge.right_stroke].append(edge)
    tree = {
        stroke_index: tuple(sorted(edges, key=_kiss_edge_key))
        for stroke_index, edges in adjacency.items()
    }

    components: dict[int, list[int]] = defaultdict(list)
    for stroke_index in sorted(adjacency):
        components[spanning_union.find(stroke_index)].append(stroke_index)

    merged_at: dict[int, _PlannedStroke] = {}
    clustered: set[int] = set()
    for members in components.values():
        parents = [member for member in members if member in open_parents]
        root = parents[0] if parents else min(members)
        clustered.update(members)
        merged_at[min(members)] = _splice_kiss_tree(
            root,
            parent=None,
            entry=_LoopLocation(0, strokes[root].points[0]),
            strokes=strokes,
            tree=tree,
        )

    output: list[_PlannedStroke] = []
    for stroke_index, stroke in enumerate(strokes):
        if stroke_index not in clustered:
            output.append(stroke)
        elif stroke_index in merged_at:
            output.append(merged_at[stroke_index])
    return tuple(output), merged_pairs


def _is_open_parent(stroke: _PlannedStroke) -> bool:
    """Whether an open line may be hopped into: only a routed shared-line drawing."""

    return stroke.merged and not stroke.closed


def _detect_kiss_edges(
    strokes: tuple[_PlannedStroke, ...], kiss_tol: float
) -> tuple[tuple[_KissEdge, ...], frozenset[_ProvenancePair]]:
    closed_segments = tuple(
        segment
        for segment in _segments(strokes)
        if strokes[segment.stroke_index].closed or _is_open_parent(strokes[segment.stroke_index])
    )
    best: dict[tuple[int, int], tuple[tuple[object, ...], _KissEdge]] = {}
    merged_pairs: set[_ProvenancePair] = set()
    stroke_of = np.array([segment.stroke_index for segment in closed_segments], dtype=np.int64)
    for lefts, rights in _nearby_segment_index_pairs(closed_segments, kiss_tol + _EPSILON):
        # Two segments of one stroke never kiss.  Most candidate pairs are
        # such neighbours along a line, so they are passed over a block at a
        # time; the pairs left keep their order.
        other = stroke_of[lefts] != stroke_of[rights]
        for left_index, right_index in zip(
            lefts[other].tolist(), rights[other].tolist(), strict=True
        ):
            first, second = closed_segments[left_index], closed_segments[right_index]
            if not (strokes[first.stroke_index].closed or strokes[second.stroke_index].closed):
                continue
            distance, on_first, on_second = _segment_distance(
                first.start,
                first.end,
                second.start,
                second.end,
            )
            if distance > kiss_tol + _EPSILON:
                continue
            if first.stroke_index < second.stroke_index:
                left, right = first, second
                on_left, on_right = on_first, on_second
            else:
                left, right = second, first
                on_left, on_right = on_second, on_first
            provenance_pair: _ProvenancePair = tuple(
                sorted((_provenance_key(left.provenance), _provenance_key(right.provenance)))
            )
            merged_pairs.add(provenance_pair)
            edge = _KissEdge(
                left.stroke_index,
                right.stroke_index,
                distance,
                _LoopLocation(left.segment_index, on_left),
                _LoopLocation(right.segment_index, on_right),
            )
            candidate_key: tuple[object, ...] = (
                distance,
                left.segment_index,
                right.segment_index,
                on_left.x,
                on_left.y,
                on_right.x,
                on_right.y,
                _provenance_key(left.provenance),
                _provenance_key(right.provenance),
            )
            pair = (left.stroke_index, right.stroke_index)
            if pair not in best or candidate_key < best[pair][0]:
                best[pair] = candidate_key, edge
    return tuple(value[1] for _, value in sorted(best.items())), frozenset(merged_pairs)


def _kiss_edge_key(edge: _KissEdge) -> tuple[object, ...]:
    return (
        edge.distance,
        edge.left_stroke,
        edge.right_stroke,
        edge.left_location.segment_index,
        edge.right_location.segment_index,
        edge.left_location.point.x,
        edge.left_location.point.y,
        edge.right_location.point.x,
        edge.right_location.point.y,
    )


def _splice_kiss_tree(
    stroke_index: int,
    *,
    parent: int | None,
    entry: _LoopLocation,
    strokes: tuple[_PlannedStroke, ...],
    tree: dict[int, tuple[_KissEdge, ...]],
) -> _PlannedStroke:
    stroke = strokes[stroke_index]
    cumulative = _loop_cumulative(stroke)
    total = cumulative[-1]
    if total <= _EPSILON:
        raise PlanningError("a kiss-merged closed loop must have positive length")
    # Only a routed shared-line drawing can be entered at its start and left
    # at its far end; every other parent is a loop (Pete, 2026-12-03).
    open_root = not stroke.closed
    if open_root:
        if parent is not None:
            raise PlanningError("an open line can only be the parent of a kiss hop")
        entry = _LoopLocation(0, stroke.points[0])
        entry_offset = 0.0
    else:
        entry_offset = _loop_location_offset(stroke, entry, cumulative)

    events: list[tuple[tuple[object, ...], _LoopLocation, _LoopLocation, int, _KissEdge]] = []
    for edge in tree.get(stroke_index, ()):
        child = edge.right_stroke if edge.left_stroke == stroke_index else edge.left_stroke
        if child == parent:
            continue
        if edge.left_stroke == stroke_index:
            parent_location = edge.left_location
            child_location = edge.right_location
        else:
            parent_location = edge.right_location
            child_location = edge.left_location
        if open_root:
            parent_offset = min(
                total,
                cumulative[parent_location.segment_index]
                + stroke.points[parent_location.segment_index].distance_to(parent_location.point),
            )
            delta = parent_offset
        else:
            parent_offset = _loop_location_offset(stroke, parent_location, cumulative)
            delta = (parent_offset - entry_offset) % total
            if delta <= _EPSILON or total - delta <= _EPSILON:
                delta = 0.0
        event_key = (delta, *_kiss_edge_key(edge), child)
        events.append((event_key, parent_location, child_location, child, edge))
    events.sort(key=lambda event: event[0])

    points: list[Point] = [entry.point]
    segment_provenance: list[Provenance] = []
    times: list[int] = []
    provenance: list[Provenance] = list(stroke.provenance)
    source_edge_ids: list[str] = list(stroke.source_edge_ids)
    cursor = entry_offset
    for event_key, parent_location, child_location, child, edge in events:
        event_offset = entry_offset + float(event_key[0])
        _append_loop_arc(
            points,
            segment_provenance,
            times,
            stroke,
            cumulative,
            total,
            cursor,
            event_offset,
            parent_location.point,
        )
        child_stroke = _splice_kiss_tree(
            child,
            parent=stroke_index,
            entry=child_location,
            strokes=strokes,
            tree=tree,
        )
        if child_stroke.points[0].distance_to(child_location.point) > _EPSILON:
            raise PlanningError("kiss child traversal did not start at its tree location")
        hop_distance = parent_location.point.distance_to(child_location.point)
        if hop_distance > edge.distance + _EPSILON:
            raise PlanningError("kiss hop exceeds its detected nearest-point distance")
        if hop_distance > _EPSILON:
            _append_planned_segment(
                points,
                segment_provenance,
                times,
                child_location.point,
                strokes[child].segment_provenance[child_location.segment_index],
            )
        for child_index, (child_point, child_provenance) in enumerate(
            zip(child_stroke.points[1:], child_stroke.segment_provenance, strict=True)
        ):
            _append_planned_segment(
                points,
                segment_provenance,
                times,
                child_point,
                child_provenance,
                _times_at(child_stroke, child_index),
            )
        if hop_distance > _EPSILON:
            _append_planned_segment(
                points,
                segment_provenance,
                times,
                parent_location.point,
                stroke.segment_provenance[parent_location.segment_index],
            )
        provenance.extend(child_stroke.provenance)
        source_edge_ids.extend(child_stroke.source_edge_ids)
        cursor = event_offset

    _append_loop_arc(
        points,
        segment_provenance,
        times,
        stroke,
        cumulative,
        total,
        cursor,
        total if open_root else entry_offset + total,
        stroke.points[-1] if open_root else entry.point,
    )
    if not open_root:
        if points[-1].distance_to(points[0]) > _EPSILON:
            raise PlanningError("kiss tree splice did not return to its root entry")
        points[-1] = points[0]
    return _PlannedStroke(
        tuple(points),
        tuple(segment_provenance),
        tuple(provenance),
        tuple(source_edge_ids),
        not open_root,
        times_laid=_times_tuple(times),
        merged=stroke.merged,
    )


def _loop_cumulative(stroke: _PlannedStroke) -> tuple[float, ...]:
    cumulative = [0.0]
    for start, end in pairwise(stroke.points):
        cumulative.append(cumulative[-1] + start.distance_to(end))
    return tuple(cumulative)


def _loop_location_offset(
    stroke: _PlannedStroke,
    location: _LoopLocation,
    cumulative: tuple[float, ...],
) -> float:
    offset = cumulative[location.segment_index] + stroke.points[location.segment_index].distance_to(
        location.point
    )
    total = cumulative[-1]
    return 0.0 if total - offset <= _EPSILON else offset


def _append_loop_arc(
    points: list[Point],
    segment_provenance: list[Provenance],
    times: list[int],
    stroke: _PlannedStroke,
    cumulative: tuple[float, ...],
    total: float,
    start_offset: float,
    end_offset: float,
    end_point: Point,
) -> None:
    if end_offset <= start_offset + _EPSILON:
        return
    boundaries: list[tuple[float, int]] = []
    first_lap = math.floor(start_offset / total) - 1
    final_lap = math.ceil(end_offset / total) + 1
    for lap in range(first_lap, final_lap + 1):
        for vertex_index in range(1, len(cumulative)):
            boundary = lap * total + cumulative[vertex_index]
            if start_offset + _EPSILON < boundary < end_offset - _EPSILON:
                boundaries.append((boundary, vertex_index))
    boundaries.sort()

    cursor = start_offset
    for target_offset, vertex_index in (
        *boundaries,
        (end_offset, -1),
    ):
        if target_offset <= cursor + _EPSILON:
            continue
        midpoint = (cursor + target_offset) / 2.0
        normalized = midpoint % total
        segment_index = min(
            bisect_right(cumulative, normalized) - 1,
            len(stroke.segment_provenance) - 1,
        )
        target = end_point if vertex_index < 0 else stroke.points[vertex_index]
        _append_planned_segment(
            points,
            segment_provenance,
            times,
            target,
            stroke.segment_provenance[segment_index],
            _times_at(stroke, segment_index),
        )
        cursor = target_offset


def _append_planned_segment(
    points: list[Point],
    segment_provenance: list[Provenance],
    times: list[int],
    end: Point,
    provenance: Provenance,
    times_laid: int = 1,
) -> None:
    if points[-1].distance_to(end) <= _EPSILON:
        return
    points.append(end)
    segment_provenance.append(provenance)
    times.append(times_laid)


def _component_routes(
    component: set[int],
    edges: tuple[_Edge, ...],
    node_points: dict[int, Point],
    *,
    merged: bool = False,
) -> tuple[tuple[_Traversal, ...], ...]:
    degree: dict[int, int] = defaultdict(int)
    adjacency: dict[int, list[_Traversal]] = defaultdict(list)
    for edge_index in sorted(component):
        edge = edges[edge_index]
        traversal = _Traversal(edge_index, edge.start_node, edge.end_node, edge_index)
        adjacency[edge.start_node].append(traversal)
        if edge.end_node != edge.start_node:
            adjacency[edge.end_node].append(traversal)
            degree[edge.start_node] += 1
            degree[edge.end_node] += 1
        else:
            degree[edge.start_node] += 2

    odd = sorted(node for node, value in degree.items() if value % 2)
    virtual: list[_Traversal] = []
    virtual_index = len(edges)
    open_ends: tuple[int, ...] = ()
    if merged:
        # A drawing with a shared stretch is laid as one unbroken line that
        # goes back over as little as possible (Pete, 2026-12-03): the way
        # back is laid again, never cut.
        repeats, open_ends = _shared_component_repeats(component, edges, odd)
        for edge_index, left, right in repeats:
            traversal = _Traversal(edge_index, left, right, virtual_index)
            virtual_index += 1
            virtual.append(traversal)
            adjacency[left].append(traversal)
            if right != left:
                adjacency[right].append(traversal)
    else:
        for left, right in _greedy_odd_node_pairs(tuple(odd), node_points):
            traversal = _Traversal(None, left, right, virtual_index)
            virtual_index += 1
            virtual.append(traversal)
            adjacency[left].append(traversal)
            adjacency[right].append(traversal)

    for node in adjacency:
        adjacency[node].sort(
            key=lambda item: (
                item.edge_index is None,
                item.sort_index,
                min(item.start_node, item.end_node),
                max(item.start_node, item.end_node),
            ),
            reverse=True,
        )
    start = min(open_ends) if open_ends else min(adjacency)
    used: set[int] = set()
    vertex_stack = [start]
    edge_stack: list[_Traversal] = []
    circuit: list[_Traversal] = []
    while vertex_stack:
        node = vertex_stack[-1]
        while adjacency[node] and adjacency[node][-1].sort_index in used:
            adjacency[node].pop()
        if adjacency[node]:
            base = adjacency[node].pop()
            if base.sort_index in used:
                continue
            used.add(base.sort_index)
            other = base.end_node if node == base.start_node else base.start_node
            edge_stack.append(_Traversal(base.edge_index, node, other, base.sort_index))
            vertex_stack.append(other)
        else:
            vertex_stack.pop()
            if edge_stack:
                circuit.append(edge_stack.pop())
    circuit.reverse()
    if len(used) != len(component) + len(virtual):
        raise PlanningError("Euler traversal failed to cover a connected component")
    if merged or not virtual:
        return (tuple(circuit),)

    first_virtual = next(index for index, item in enumerate(circuit) if item.edge_index is None)
    rotated = circuit[first_virtual + 1 :] + circuit[: first_virtual + 1]
    routes: list[tuple[_Traversal, ...]] = []
    current: list[_Traversal] = []
    for item in rotated:
        if item.edge_index is None:
            if current:
                routes.append(tuple(current))
                current = []
        else:
            current.append(item)
    if current:
        routes.append(tuple(current))
    if sum(len(route) for route in routes) != len(component):
        raise PlanningError("Euler splitting dropped an authored edge")
    return tuple(routes)


def _shared_component_repeats(
    component: set[int], edges: tuple[_Edge, ...], odd: list[int]
) -> tuple[tuple[tuple[int, int, int], ...], tuple[int, ...]]:
    """The stretches to lay a second time so one unbroken line covers the drawing.

    Pairs the odd meeting points by the least total length along the lines,
    leaving exactly two unpaired: they become the start and the end of the
    route. Returns ``(edge_index, from_node, to_node)`` per stretch to lay
    again, and the two nodes the route starts and ends at (empty when the
    drawing closes on itself).
    """

    if not odd:
        return (), ()
    best_edge: dict[tuple[int, int], int] = {}
    graph = nx.Graph()
    for node in sorted({n for i in component for n in (edges[i].start_node, edges[i].end_node)}):
        graph.add_node(node)
    for edge_index in sorted(component):
        edge = edges[edge_index]
        if edge.start_node == edge.end_node:
            continue
        key = (min(edge.start_node, edge.end_node), max(edge.start_node, edge.end_node))
        length = _points_length(edge.points)
        if key not in best_edge or length < graph[key[0]][key[1]]["length"] - _EPSILON:
            best_edge[key] = edge_index
            graph.add_edge(key[0], key[1], length=length)
    total = sum(_points_length(edges[index].points) for index in component)
    far = 2.0 * total + 1.0
    distances: dict[int, dict[int, float]] = {}
    paths: dict[int, dict[int, list[int]]] = {}
    for node in odd:
        distances[node], paths[node] = nx.single_source_dijkstra(graph, node, weight="length")
    # Two stand-in nodes join every odd node for free, so the matching leaves
    # exactly two of them unpaired; joining the stand-ins to each other costs
    # more than any saving, so they never pair together.
    dummies = (-1, -2)
    pairing = nx.Graph()
    members = (*odd, *dummies)
    pairing.add_nodes_from(members)
    for left_position, left in enumerate(members):
        for right in members[left_position + 1 :]:
            if left in dummies and right in dummies:
                cost = far
            elif left in dummies or right in dummies:
                cost = 0.0
            else:
                cost = distances[left][right]
            pairing.add_edge(left, right, weight=far + 1.0 - cost)
    matching = nx.max_weight_matching(pairing, maxcardinality=True)
    repeats: list[tuple[int, int, int]] = []
    open_ends: list[int] = []
    for pair in sorted(tuple(sorted(item)) for item in matching):
        left, right = pair
        if left in dummies and right in dummies:
            raise PlanningError("shared-line matching paired its stand-in nodes")
        if left in dummies or right in dummies:
            open_ends.append(right if left in dummies else left)
            continue
        path = paths[left][right]
        for from_node, to_node in pairwise(path):
            key = (min(from_node, to_node), max(from_node, to_node))
            repeats.append((best_edge[key], from_node, to_node))
    if len(open_ends) != 2:
        raise PlanningError("shared-line matching did not leave exactly two open ends")
    return tuple(repeats), tuple(sorted(open_ends))


def _points_length(points: tuple[Point, ...]) -> float:
    return sum(a.distance_to(b) for a, b in pairwise(points))


def _greedy_odd_node_pairs(
    odd: tuple[int, ...], node_points: dict[int, Point]
) -> tuple[tuple[int, int], ...]:
    """Match odd nodes with the exact legacy global-nearest greedy order.

    Every active node caches its nearest active neighbor in a heap. Removing
    nodes cannot make a surviving cached neighbor worse relative to another
    survivor; when a cached neighbor disappears, the stale heap entry is
    recomputed lazily before any larger candidate can win. This preserves the
    legacy ``(distance, left, right)`` sequence without rebuilding all O(n^2)
    pairs after every match.
    """

    if not odd:
        return ()
    if len(odd) % 2:
        raise PlanningError("a graph component cannot have an odd count of odd nodes")
    features = tuple(
        _SpatialFeature(index, node, node_points[node], node_points[node])
        for index, node in enumerate(odd)
    )
    index = _MutableSpatialIndex(features)
    active = set(odd)
    candidates: list[tuple[float, int, int, int, int]] = []

    def push_nearest(owner: int) -> None:
        distance, neighbor = index.nearest_owner(
            node_points[owner],
            exclude_owner=owner,
            pair_owner=owner,
        )
        left, right = sorted((owner, neighbor))
        heapq.heappush(candidates, (distance, left, right, owner, neighbor))

    for owner in odd:
        push_nearest(owner)

    pairs: list[tuple[int, int]] = []
    while active:
        while candidates:
            _, left, right, owner, neighbor = heapq.heappop(candidates)
            if owner not in active:
                continue
            if neighbor not in active:
                push_nearest(owner)
                continue
            break
        else:
            raise PlanningError("odd-node matching exhausted its nearest-pair heap")
        pairs.append((left, right))
        active.remove(left)
        active.remove(right)
        index.remove_owner(left)
        index.remove_owner(right)
    return tuple(pairs)


def _route_to_stroke(
    route: tuple[_Traversal, ...],
    edges: tuple[_Edge, ...],
    node_points: dict[int, Point],
    *,
    merged: bool = False,
) -> _PlannedStroke:
    points: list[Point] = []
    segment_provenance: list[Provenance] = []
    times: list[int] = []
    walked: dict[int, int] = defaultdict(int)
    for traversal in route:
        assert traversal.edge_index is not None
        walked[traversal.edge_index] += 1
    provenance: list[Provenance] = []
    source_edge_ids: list[str] = []
    for traversal in route:
        assert traversal.edge_index is not None
        edge = edges[traversal.edge_index]
        oriented = (
            edge.points
            if traversal.start_node == edge.start_node and traversal.end_node == edge.end_node
            else tuple(reversed(edge.points))
        )
        if not points:
            points.extend(oriented)
        else:
            if points[-1].distance_to(oriented[0]) > _EPSILON:
                raise PlanningError("welded Euler edges do not share their snapped node")
            points.extend(oriented[1:])
        segment_provenance.extend([edge.polyline.provenance] * (len(oriented) - 1))
        times.extend([walked[traversal.edge_index]] * (len(oriented) - 1))
        provenance.append(edge.polyline.provenance)
        source_edge_ids.append(edge.edge_id)
    closed = route[0].start_node == route[-1].end_node
    if closed:
        points[0] = node_points[route[0].start_node]
        points[-1] = points[0]
    return _PlannedStroke(
        points=tuple(points),
        segment_provenance=tuple(segment_provenance),
        provenance=tuple(provenance),
        source_edge_ids=tuple(source_edge_ids),
        closed=closed,
        times_laid=_times_tuple(times),
        merged=merged,
    )


def _times_tuple(times: Iterable[int]) -> tuple[int, ...]:
    """The per-segment counts, or empty when every segment is laid once."""

    counts = tuple(times)
    return counts if any(count != 1 for count in counts) else ()


def _times_at(stroke: _PlannedStroke, segment_index: int) -> int:
    return stroke.times_laid[segment_index] if stroke.times_laid else 1


def _placement_translation(
    strokes: tuple[_PlannedStroke, ...],
    work_bounds: Bounds | None,
    auto_center: bool,
    offset: Point,
) -> Point:
    x = offset.x
    y = offset.y
    if strokes and work_bounds is not None and auto_center:
        bounds = _stroke_bounds(strokes)
        x += work_bounds.center.x - bounds.center.x
        y += work_bounds.center.y - bounds.center.y
    return Point(x, y)


def _translate(point: Point, translation: Point) -> Point:
    return Point(point.x + translation.x, point.y + translation.y)


def _translate_stroke(stroke: _PlannedStroke, translation: Point) -> _PlannedStroke:
    return replace(stroke, points=tuple(_translate(point, translation) for point in stroke.points))


def _translate_warning(warning: Warning, translation: Point) -> Warning:
    if warning.point is None:
        return warning
    return replace(warning, point=_translate(warning.point, translation))


def _segment_bounds_overlap(a: Point, b: Point, bounds: Bounds) -> tuple[float, float] | None:
    """Parametric [t0, t1] of segment A→B inside ``bounds``, or None if it misses."""

    delta_x = b.x - a.x
    delta_y = b.y - a.y
    t0, t1 = 0.0, 1.0
    for delta, low, high, origin in (
        (delta_x, bounds.min_x, bounds.max_x, a.x),
        (delta_y, bounds.min_y, bounds.max_y, a.y),
    ):
        if abs(delta) <= _EPSILON:
            if origin < low - _EPSILON or origin > high + _EPSILON:
                return None
            continue
        ta = (low - origin) / delta
        tb = (high - origin) / delta
        if ta > tb:
            ta, tb = tb, ta
        t0 = max(t0, ta)
        t1 = min(t1, tb)
        if t0 > t1:
            return None
    return (t0, t1)


def _clamped(x: float, y: float, bounds: Bounds) -> Point:
    return Point(
        min(max(x, bounds.min_x), bounds.max_x),
        min(max(y, bounds.min_y), bounds.max_y),
    )


def _lerp_clamped(a: Point, b: Point, t: float, bounds: Bounds) -> Point:
    return _clamped(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t, bounds)


def _perimeter_walk(start: Point, end: Point, bounds: Bounds) -> tuple[Point, ...]:
    """Corners turned through on the SHORTER run of the bed edge start→end.

    Both points lie on the rectangle's boundary. The returned corners are
    strictly between them in walking order; start and end are excluded.
    """

    width = bounds.max_x - bounds.min_x
    height = bounds.max_y - bounds.min_y
    total = 2.0 * (width + height)
    if total <= _EPSILON:
        return ()

    def along(p: Point) -> float:
        # Arc length counter-clockwise from the (min_x, min_y) corner, with
        # the point snapped to whichever edge it is nearest (crossing points
        # sit exactly on one edge up to float rounding).
        bottom = p.y - bounds.min_y
        right = bounds.max_x - p.x
        top = bounds.max_y - p.y
        left = p.x - bounds.min_x
        nearest = min(bottom, right, top, left)
        if nearest == bottom:
            return left
        if nearest == right:
            return width + bottom
        if nearest == top:
            return width + height + right
        return 2.0 * width + height + top

    corner_arcs = (
        (0.0, Point(bounds.min_x, bounds.min_y)),
        (width, Point(bounds.max_x, bounds.min_y)),
        (width + height, Point(bounds.max_x, bounds.max_y)),
        (2.0 * width + height, Point(bounds.min_x, bounds.max_y)),
    )
    s0 = along(start)
    forward = (along(end) - s0) % total
    if forward <= total - forward:
        steps = sorted(((arc - s0) % total, corner) for arc, corner in corner_arcs)
        span = forward
    else:
        steps = sorted(((s0 - arc) % total, corner) for arc, corner in corner_arcs)
        span = total - forward
    return tuple(corner for gap, corner in steps if _EPSILON < gap < span - _EPSILON)


def clip_path_to_bounds(
    points: tuple[Point, ...],
    closed: bool,
    bounds: Bounds,
) -> tuple[tuple[Point, ...], tuple[int, ...], tuple[tuple[Point, Point | None], ...]]:
    """Clip one path to the printable rectangle, following the bed edge.

    Where the path leaves the work area, the clipped path runs along the
    boundary — through corners, the shorter way round — to the point where
    the original path comes back in, then continues tracing it (Pete
    2026-07-31: an out-of-bounds design, drawn or imported, slices as-is and
    never errors out). A run that never returns simply ends at the edge, and
    closed loops stay closed because the edge walk completes the ring.

    Returns ``(points, segment_sources, excursions)``: the clipped path with
    every coordinate clamped inside ``bounds``; for each emitted segment the
    index of the source segment it derives from (edge walks inherit the
    segment that left); and one ``(exit, re-entry | None)`` pair per boundary
    excursion. Empty points means nothing of the path lies on the bed.
    """

    if not points:
        return (), (), ()
    inside = [bounds.contains_xy(point) for point in points]
    if all(inside):
        return points, tuple(range(len(points) - 1)), ()

    # Pass 1: the in-bounds pieces, in traversal order, with exact edge
    # crossings as their endpoints.
    pieces: list[dict[str, object]] = []
    current: dict[str, object] | None = None

    def add_point(piece: dict[str, object], point: Point, source: int) -> None:
        piece_points: list[Point] = piece["points"]  # type: ignore[assignment]
        last = piece_points[-1]
        if abs(point.x - last.x) <= _EPSILON and abs(point.y - last.y) <= _EPSILON:
            return
        piece_points.append(point)
        piece["sources"].append(source)  # type: ignore[union-attr]

    if inside[0]:
        current = {
            "points": [_clamped(points[0].x, points[0].y, bounds)],
            "sources": [],
            "entry": None,
            "exit": None,
            "exit_source": 0,
        }
    for index in range(len(points) - 1):
        a = points[index]
        b = points[index + 1]
        if inside[index] and inside[index + 1]:
            assert current is not None
            add_point(current, _clamped(b.x, b.y, bounds), index)
        elif inside[index]:
            assert current is not None
            span = _segment_bounds_overlap(a, b, bounds)
            add_point(current, _lerp_clamped(a, b, span[1] if span else 0.0, bounds), index)
            current["exit"] = current["points"][-1]  # type: ignore[index]
            current["exit_source"] = index
            pieces.append(current)
            current = None
        elif inside[index + 1]:
            span = _segment_bounds_overlap(a, b, bounds)
            entry = _lerp_clamped(a, b, span[0] if span else 1.0, bounds)
            current = {
                "points": [entry],
                "sources": [],
                "entry": entry,
                "exit": None,
                "exit_source": index,
            }
            add_point(current, _clamped(b.x, b.y, bounds), index)
        else:
            span = _segment_bounds_overlap(a, b, bounds)
            if span is not None and span[1] - span[0] > _EPSILON:
                # The segment dips across the bed without either endpoint
                # landing on it: a piece of its own.
                entry = _lerp_clamped(a, b, span[0], bounds)
                current = {
                    "points": [entry],
                    "sources": [],
                    "entry": entry,
                    "exit": None,
                    "exit_source": index,
                }
                add_point(current, _lerp_clamped(a, b, span[1], bounds), index)
                current["exit"] = current["points"][-1]  # type: ignore[index]
                current["exit_source"] = index
                pieces.append(current)
                current = None
    if current is not None:
        pieces.append(current)
    if not pieces:
        return (), (), ()

    # Pass 2: join the pieces with walks along the bed edge.
    out_points: list[Point] = list(pieces[0]["points"])  # type: ignore[arg-type]
    out_sources: list[int] = list(pieces[0]["sources"])  # type: ignore[arg-type]
    excursions: list[tuple[Point, Point | None]] = []

    def walk(exit_point: Point, exit_source: int, entry_point: Point) -> None:
        excursions.append((exit_point, entry_point))
        for corner in _perimeter_walk(exit_point, entry_point, bounds):
            out_points.append(corner)
            out_sources.append(exit_source)
        last = out_points[-1]
        if abs(entry_point.x - last.x) > _EPSILON or abs(entry_point.y - last.y) > _EPSILON:
            out_points.append(entry_point)
            out_sources.append(exit_source)

    for previous, piece in pairwise(pieces):
        walk(previous["exit"], previous["exit_source"], piece["entry"])  # type: ignore[arg-type]
        piece_points: list[Point] = piece["points"]  # type: ignore[assignment]
        piece_sources: list[int] = piece["sources"]  # type: ignore[assignment]
        for offset, point in enumerate(piece_points[1:]):
            out_points.append(point)
            out_sources.append(piece_sources[offset])
    last_piece = pieces[-1]
    first_piece = pieces[0]
    if closed and last_piece["exit"] is not None and first_piece["entry"] is not None:
        # The loop's seam lies off the bed: the edge walk closes the ring.
        walk(last_piece["exit"], last_piece["exit_source"], first_piece["entry"])  # type: ignore[arg-type]
    if not closed:
        if last_piece["exit"] is not None:
            excursions.append((last_piece["exit"], None))  # type: ignore[arg-type]
        if first_piece["entry"] is not None:
            excursions.append((first_piece["entry"], None))  # type: ignore[arg-type]
    return tuple(out_points), tuple(out_sources), tuple(excursions)


def _stroke_bounds(strokes: tuple[_PlannedStroke, ...], fallback: Point = _ORIGIN) -> Bounds:
    points = tuple(point for stroke in strokes for point in stroke.points)
    if not points:
        return Bounds(fallback.x, fallback.x, fallback.y, fallback.y)
    return Bounds(
        min(point.x for point in points),
        max(point.x for point in points),
        min(point.y for point in points),
        max(point.y for point in points),
    )


def _order_strokes(
    strokes: tuple[_PlannedStroke, ...], start_point: Point | None
) -> tuple[_PlannedStroke, ...]:
    if not strokes:
        return ()
    if start_point is None:
        bounds = _stroke_bounds(strokes)
        center = bounds.center
        candidates = []
        for stroke_index, stroke in enumerate(strokes):
            point_indices = (
                range(len(stroke.points) - 1) if stroke.closed else (0, len(stroke.points) - 1)
            )
            candidates.extend(
                (
                    -(
                        (stroke.points[index].x - center.x) ** 2
                        + (stroke.points[index].y - center.y) ** 2
                    ),
                    stroke.points[index].x,
                    stroke.points[index].y,
                    stroke_index,
                    index,
                )
                for index in point_indices
            )
        _, _, _, selected_index, selected_point_index = min(candidates)
        position = strokes[selected_index].points[selected_point_index]
    else:
        # Pins are interpreted in final bed coordinates, after placement.
        nearest = []
        for stroke_index, stroke in enumerate(strokes):
            segment_index, projected, distance = _nearest_start_on_stroke(stroke, start_point)
            nearest.append((distance, stroke_index, segment_index, projected))
        _, selected_index, selected_segment, position = min(nearest)
        selected_point_index = selected_segment

    selected = strokes[selected_index]
    if selected.closed:
        if start_point is None:
            selected = _rotate_closed_vertex(selected, selected_point_index)
        else:
            selected = _rotate_closed_projection(selected, selected_segment, position)
    elif selected.points[-1].distance_to(position) < selected.points[0].distance_to(position):
        selected = _reverse_stroke(selected)
    ordered = [selected]
    if len(strokes) == 1:
        return tuple(ordered)

    spatial_index = _stroke_order_index(strokes)
    spatial_index.remove_owner(selected_index)
    for _ in range(len(strokes) - 1):
        current = ordered[-1].points[-1]
        _, stable_index = spatial_index.nearest_owner(current)
        selected = strokes[stable_index]
        if selected.closed:
            segment_index, projected, _ = _nearest_point_on_stroke(selected, current)
            selected = _rotate_closed_projection(selected, segment_index, projected)
        elif current.distance_to(selected.points[-1]) < current.distance_to(selected.points[0]):
            selected = _reverse_stroke(selected)
        ordered.append(selected)
        spatial_index.remove_owner(stable_index)
    return tuple(ordered)


def _stroke_order_index(strokes: tuple[_PlannedStroke, ...]) -> _MutableSpatialIndex:
    """Index exactly the geometry considered by the legacy stage-C chooser."""

    features: list[_SpatialFeature] = []
    for stroke_index, stroke in enumerate(strokes):
        if stroke.closed:
            geometry = pairwise(stroke.points)
        else:
            geometry = (
                (stroke.points[0], stroke.points[0]),
                (stroke.points[-1], stroke.points[-1]),
            )
        for start, end in geometry:
            features.append(
                _SpatialFeature(
                    index=len(features),
                    owner=stroke_index,
                    start=start,
                    end=end,
                )
            )
    return _MutableSpatialIndex(tuple(features))


def _reverse_stroke(stroke: _PlannedStroke) -> _PlannedStroke:
    return replace(
        stroke,
        points=tuple(reversed(stroke.points)),
        segment_provenance=tuple(reversed(stroke.segment_provenance)),
        provenance=tuple(reversed(stroke.provenance)),
        source_edge_ids=tuple(reversed(stroke.source_edge_ids)),
        times_laid=tuple(reversed(stroke.times_laid)),
    )


def _rotate_closed_vertex(stroke: _PlannedStroke, vertex_index: int) -> _PlannedStroke:
    unique = stroke.points[:-1]
    vertex_index %= len(unique)
    points = unique[vertex_index:] + unique[:vertex_index]
    provenance = stroke.segment_provenance[vertex_index:] + stroke.segment_provenance[:vertex_index]
    times = stroke.times_laid[vertex_index:] + stroke.times_laid[:vertex_index]
    return replace(
        stroke, points=(*points, points[0]), segment_provenance=provenance, times_laid=times
    )


def _rotate_closed_projection(
    stroke: _PlannedStroke, segment_index: int, projected: Point
) -> _PlannedStroke:
    start = stroke.points[segment_index]
    end = stroke.points[segment_index + 1]
    if projected.distance_to(start) <= _EPSILON:
        return _rotate_closed_vertex(stroke, segment_index)
    if projected.distance_to(end) <= _EPSILON:
        return _rotate_closed_vertex(stroke, segment_index + 1)
    unique = stroke.points[:-1]
    points = (
        projected,
        *unique[segment_index + 1 :],
        *unique[: segment_index + 1],
        projected,
    )
    segment_provenance = (
        stroke.segment_provenance[segment_index],
        *stroke.segment_provenance[segment_index + 1 :],
        *stroke.segment_provenance[:segment_index],
        stroke.segment_provenance[segment_index],
    )
    times = stroke.times_laid
    if times:
        times = (
            times[segment_index],
            *times[segment_index + 1 :],
            *times[:segment_index],
            times[segment_index],
        )
    return replace(stroke, points=points, segment_provenance=segment_provenance, times_laid=times)


def _nearest_point_on_stroke(stroke: _PlannedStroke, target: Point) -> tuple[int, Point, float]:
    return min(
        (
            (segment_index, projected, target.distance_to(projected))
            for segment_index, (start, end) in enumerate(pairwise(stroke.points))
            for projected in (_project_point(target, start, end),)
        ),
        key=lambda item: (item[2], item[0]),
    )


def _nearest_start_on_stroke(stroke: _PlannedStroke, target: Point) -> tuple[int, Point, float]:
    # Select the nearest authored stroke by its complete centerline. Open
    # strokes are then oriented toward the nearer endpoint without splitting.
    return _nearest_point_on_stroke(stroke, target)


def _project_point(point: Point, start: Point, end: Point) -> Point:
    dx = end.x - start.x
    dy = end.y - start.y
    length_squared = dx * dx + dy * dy
    if length_squared <= _EPSILON**2:
        return start
    position = ((point.x - start.x) * dx + (point.y - start.y) * dy) / length_squared
    position = min(1.0, max(0.0, position))
    return Point(start.x + position * dx, start.y + position * dy)


def _geometry_warnings(
    strokes: tuple[_PlannedStroke, ...],
    *,
    weld_points: tuple[_Weld, ...],
    weld_tol: float,
    nozzle_diameter: float,
    bead_width: float,
    overlap_fraction: float,
    kiss_merged_pairs: frozenset[_ProvenancePair],
    z_mode: ZMode,
    work_bounds: Bounds | None,
) -> tuple[tuple[Warning, ...], tuple[Intersection, ...]]:
    segments = _segments(strokes)
    weld_index = _WeldIndex(weld_points, weld_tol)
    lap_warnings, intersections, crossing_locations = _classified_intersections(
        segments,
        strokes,
        weld_index,
        bead_width=bead_width,
        overlap_fraction=overlap_fraction,
        z_mode=z_mode,
    )
    warnings = (
        *lap_warnings,
        *_tight_radius_warnings(strokes, nozzle_diameter),
        *_under_spaced_warnings(
            segments,
            strokes,
            bead_width * 0.6,
            crossing_locations,
            weld_index,
            kiss_merged_pairs,
        ),
        *_open_end_warnings(strokes, segments, weld_tol),
        *_out_of_bed_warnings(strokes, work_bounds),
    )
    return warnings, intersections


def _segments(strokes: tuple[_PlannedStroke, ...]) -> tuple[_Segment, ...]:
    output: list[_Segment] = []
    for stroke_index, stroke in enumerate(strokes):
        first_laid: dict[tuple[tuple[float, float], tuple[float, float]], tuple[int, float]] = {}
        travelled = 0.0
        for segment_index, (start, end) in enumerate(pairwise(stroke.points)):
            length = start.distance_to(end)
            here = travelled
            travelled += length
            if length <= _EPSILON:
                continue
            count = _times_at(stroke, segment_index)
            slot, along = -1, 0.0
            if count > 1:
                ends = sorted(
                    ((round(start.x, 6), round(start.y, 6)), (round(end.x, 6), round(end.y, 6)))
                )
                slot, along = first_laid.setdefault(
                    (ends[0], ends[1]), (segment_index, here + length / 2.0)
                )
            output.append(
                _Segment(
                    stroke_index,
                    segment_index,
                    start,
                    end,
                    stroke.segment_provenance[segment_index],
                    stroke.closed,
                    len(stroke.points) - 1,
                    count,
                    slot,
                    along,
                )
            )
    return tuple(output)


def _provenance_key(provenance: Provenance) -> tuple[str, str, int, int]:
    return (
        provenance.source_path,
        provenance.element_id or "",
        provenance.element_index,
        provenance.subpath_index,
    )


def _provenance_label(provenance: Provenance) -> str:
    return provenance.element_id or f"element[{provenance.element_index}]"


def _segments_are_local(left: _Segment, right: _Segment, *, neighborhood: int = 1) -> bool:
    if left.stroke_index != right.stroke_index:
        return False
    delta = abs(left.segment_index - right.segment_index)
    if left.stroke_closed:
        delta = min(delta, left.stroke_segment_count - delta)
    return delta <= neighborhood


def _planned_repeat(left: _Segment, right: _Segment, gap: float) -> bool:
    """Whether two segments belong to a stretch the route deliberately lays twice.

    The two times over one stretch are the same piece of line walked twice, so
    they are no crossing and no crowding, and neither are pieces of it whose
    ends lie within ``gap`` of each other along it: they are judged as one pass
    over the stretch (Pete, 2026-12-03). The gap is measured end to end, not
    middle to middle, so two long pieces either side of a short one still
    count as neighbours. A stretch laid once never counts, so a real crossing
    with it is still found.
    """

    if left.repeat_slot < 0 or right.repeat_slot < 0 or left.stroke_index != right.stroke_index:
        return False
    half_lengths = (left.start.distance_to(left.end) + right.start.distance_to(right.end)) / 2.0
    return abs(left.repeat_along - right.repeat_along) - half_lengths <= gap + _EPSILON


# Artist-language primary text for a calibrated-mode lap warning (F3.5/F9.6).
# Provenance stays in the warning's detail fields, never in this sentence.
LAP_WARNING_MESSAGE = "Line passes over another here — clay stacks double height."


@dataclass(frozen=True, slots=True)
class _IntersectionEvent:
    point: Point
    left: _Segment
    right: _Segment
    # Collinear ride length (mm): two beads sharing one centerline stack
    # double height along the whole ride, so it counts as penetration.
    ride_mm: float


def _classified_intersections(
    segments: tuple[_Segment, ...],
    strokes: tuple[_PlannedStroke, ...],
    weld_index: _WeldIndex,
    *,
    bead_width: float,
    overlap_fraction: float,
    z_mode: ZMode,
) -> tuple[tuple[Warning, ...], tuple[Intersection, ...], _CrossingLocations]:
    """Detect and classify every centerline-intersection event (F3.5 re-cut).

    Each event is a construction fact: ``fuse`` when the shallower crossing
    excursion penetrates at most ``1.5 x overlap_fraction x bead_width`` past
    the other centerline (the designed weld overlap), else ``lap``.  Fuses are
    never warnings.  Laps become warnings only in calibrated mode, where the
    nozzle physically hits the doubled bead on later passes.
    """

    events: list[_IntersectionEvent] = []
    seen: set[tuple[object, ...]] = set()
    crossing_locations: dict[_ProvenancePair, list[Point]] = defaultdict(list)
    for left, right in _nearby_segment_pairs(segments):
        if _segments_are_local(left, right) or _planned_repeat(left, right, 0.0):
            continue
        result = _proper_intersection(left.start, left.end, right.start, right.end)
        if result is None:
            continue
        intersection, ride_mm = result
        left_key = _provenance_key(left.provenance)
        right_key = _provenance_key(right.provenance)
        if weld_index.contains(intersection, left_key, right_key):
            continue
        pair = tuple(sorted((left_key, right_key)))
        key = (*pair, round(intersection.x, 5), round(intersection.y, 5))
        if key in seen:
            continue
        seen.add(key)
        crossing_locations[pair].append(intersection)
        events.append(_IntersectionEvent(intersection, left, right, ride_mm))

    threshold = 1.5 * overlap_fraction * bead_width
    walkers = _StrokeWalkers(strokes, bead_width=bead_width, threshold=threshold)
    intersections: list[Intersection] = []
    for event in events:
        penetration = max(walkers.penetration(event), event.ride_mm)
        kind = (
            IntersectionKind.FUSE if penetration <= threshold + _EPSILON else IntersectionKind.LAP
        )
        intersections.append(
            Intersection(
                kind=kind,
                point=event.point,
                penetration_mm=penetration,
                provenance=event.left.provenance,
                other_provenance=event.right.provenance,
            )
        )
    deduplicated = _deduplicate_intersections(tuple(intersections), bead_width)
    # Laps are construction facts in every mode: drape drapes over them and
    # calibrated rides over them with a Z hop (F5.7) — nothing to warn about.
    warnings: tuple[Warning, ...] = ()
    locations = {pair: tuple(points) for pair, points in crossing_locations.items()}
    return warnings, deduplicated, locations


def _deduplicate_intersections(
    intersections: tuple[Intersection, ...],
    bead_width: float,
) -> tuple[Intersection, ...]:
    """Keep the first event of each kind within one bead width (F3.5)."""

    kept: list[Intersection] = []
    kept_by_kind: dict[IntersectionKind, list[Point]] = defaultdict(list)
    for item in intersections:
        anchors = kept_by_kind[item.kind]
        if any(item.point.distance_to(anchor) <= bead_width for anchor in anchors):
            continue
        anchors.append(item.point)
        kept.append(item)
    return tuple(kept)


class _StrokeWalkers:
    """Penetration measurement for intersection events over planned strokes.

    The measured quantity is the maximum distance one centerline reaches past
    the other within the *shallowest* crossing excursion at the event: for each
    of the four walks (two directions on each stroke) the walk records its peak
    distance to the other centerline until the excursion closes (the walk
    re-touches the other line) or the window ends.  A tangential graze closes
    quickly at the designed overlap depth; a transversal pass never closes and
    peaks at the window bound.
    """

    def __init__(
        self,
        strokes: tuple[_PlannedStroke, ...],
        *,
        bead_width: float,
        threshold: float,
    ) -> None:
        self._strokes = strokes
        # The walk step bounds the sampling error; the re-touch tolerance must
        # exceed half a step so a genuine re-crossing cannot be missed between
        # samples, while staying below any classifiable penetration depth.
        self._step = max(min(bead_width / 8.0, max(threshold, _EPSILON) / 2.0), 0.02)
        self._re_touch = 0.6 * self._step
        # The window must contain a full fuse excursion (tangent arcs re-cross
        # within a few bead widths on all provided fixtures) without scanning
        # whole strokes for every transversal lap.
        self._window = max(8.0 * bead_width, 24.0 * max(threshold, _EPSILON))
        self._cumulative: dict[int, tuple[float, ...]] = {}

    def penetration(self, event: _IntersectionEvent) -> float:
        depth_left = self._excursion_depth(event.left, event.right, event.point)
        depth_right = self._excursion_depth(event.right, event.left, event.point)
        return min(depth_left, depth_right)

    def _arcs(self, stroke_index: int) -> tuple[float, ...]:
        cached = self._cumulative.get(stroke_index)
        if cached is None:
            points = self._strokes[stroke_index].points
            arcs = [0.0]
            for start, end in pairwise(points):
                arcs.append(arcs[-1] + start.distance_to(end))
            cached = tuple(arcs)
            self._cumulative[stroke_index] = cached
        return cached

    def _position(self, segment: _Segment, point: Point) -> float:
        arcs = self._arcs(segment.stroke_index)
        return arcs[segment.segment_index] + segment.start.distance_to(point)

    def _excursion_depth(self, moving: _Segment, other: _Segment, point: Point) -> float:
        window = self._window
        move_pos = self._position(moving, point)
        other_pos = self._position(other, point)
        moving_stroke = self._strokes[moving.stroke_index]
        arcs = self._arcs(moving.stroke_index)
        total = arcs[-1]
        closed = moving_stroke.closed

        if moving.stroke_index == other.stroke_index:
            # Split each arc gap between the walk and the target window so a
            # self-crossing walk can never sample the target's own segments.
            # Walking forward from the event approaches the target through the
            # forward arc gap, which the target window enters from its
            # *backward* side (and vice versa).
            if closed:
                forward_gap = (other_pos - move_pos) % total
                forward_limit = min(window, forward_gap / 2.0)
                backward_limit = min(window, (total - forward_gap) / 2.0)
                target_backward = forward_limit
                target_forward = backward_limit
            elif other_pos >= move_pos:
                forward_limit = min(window, (other_pos - move_pos) / 2.0)
                backward_limit = window
                target_backward = forward_limit
                target_forward = window
            else:
                forward_limit = window
                backward_limit = min(window, (move_pos - other_pos) / 2.0)
                target_backward = window
                target_forward = backward_limit
            target = self._sub_polyline(
                other.stroke_index,
                other_pos,
                backward=target_backward,
                forward=target_forward,
            )
        else:
            forward_limit = window
            backward_limit = window
            target = self._sub_polyline(
                other.stroke_index, other_pos, backward=window, forward=window
            )
        if target is None:
            return math.inf

        forward = self._walk_depth(moving.stroke_index, move_pos, +1.0, forward_limit, target)
        backward = self._walk_depth(moving.stroke_index, move_pos, -1.0, backward_limit, target)
        return min(forward, backward)

    def _walk_depth(
        self,
        stroke_index: int,
        start_pos: float,
        direction: float,
        limit: float,
        target: LineString,
    ) -> float:
        offsets = np.arange(self._step / 2.0, limit + self._step / 2.0, self._step)
        if offsets.size == 0:
            return 0.0
        coords = self._sample(stroke_index, start_pos, direction, offsets)
        if coords.size == 0:
            return 0.0
        distances = shapely_distance(target, shapely_points(coords))
        peak = 0.0
        exceeded = False
        for value in np.asarray(distances, dtype=float):
            peak = max(peak, float(value))
            if not exceeded and value > self._re_touch:
                exceeded = True
            elif exceeded and value <= self._re_touch:
                # The excursion closed: the line came back to the other bead.
                return peak
        return peak

    def _sample(
        self,
        stroke_index: int,
        start_pos: float,
        direction: float,
        offsets: np.ndarray,
    ) -> np.ndarray:
        arcs = self._arcs(stroke_index)
        stroke = self._strokes[stroke_index]
        total = arcs[-1]
        positions = start_pos + direction * offsets
        if stroke.closed and total > _EPSILON:
            positions = positions % total
        else:
            positions = positions[(positions >= 0.0) & (positions <= total)]
        if positions.size == 0:
            return np.empty((0, 2))
        indices = np.searchsorted(arcs, positions, side="right") - 1
        indices = np.clip(indices, 0, len(arcs) - 2)
        coords = np.empty((positions.size, 2))
        for row, (position, index) in enumerate(zip(positions, indices, strict=True)):
            start = stroke.points[index]
            end = stroke.points[index + 1]
            span = arcs[index + 1] - arcs[index]
            fraction = 0.0 if span <= _EPSILON else (position - arcs[index]) / span
            coords[row, 0] = start.x + fraction * (end.x - start.x)
            coords[row, 1] = start.y + fraction * (end.y - start.y)
        return coords

    def _sub_polyline(
        self,
        stroke_index: int,
        center_pos: float,
        *,
        backward: float,
        forward: float,
    ) -> LineString | None:
        arcs = self._arcs(stroke_index)
        stroke = self._strokes[stroke_index]
        total = arcs[-1]
        if total <= _EPSILON:
            return None
        step = self._step
        span = backward + forward
        if span <= step:
            return None
        offsets = np.arange(-backward, forward + step, step)
        positions = center_pos + offsets
        positions = positions % total if stroke.closed else np.clip(positions, 0.0, total)
        coords = self._sample_at(stroke, arcs, positions)
        if len(coords) < 2:
            return None
        return LineString(coords)

    @staticmethod
    def _sample_at(
        stroke: _PlannedStroke,
        arcs: tuple[float, ...],
        positions: np.ndarray,
    ) -> list[tuple[float, float]]:
        coords: list[tuple[float, float]] = []
        for position in positions:
            index = min(max(bisect_right(arcs, position) - 1, 0), len(arcs) - 2)
            start = stroke.points[index]
            end = stroke.points[index + 1]
            span = arcs[index + 1] - arcs[index]
            fraction = 0.0 if span <= _EPSILON else (position - arcs[index]) / span
            coords.append(
                (start.x + fraction * (end.x - start.x), start.y + fraction * (end.y - start.y))
            )
        return coords


def _nearby_segment_pairs(
    segments: tuple[_Segment, ...], max_distance: float = 0.0
) -> Iterator[tuple[_Segment, _Segment]]:
    """Yield deterministic spatial-index candidates instead of every O(n^2) pair."""

    for lefts, rights in _nearby_segment_index_pairs(segments, max_distance):
        for left_index, right_index in zip(lefts.tolist(), rights.tolist(), strict=True):
            yield segments[left_index], segments[right_index]


# How many segments are looked up in the tree at once: enough that the lookup
# is one call per block, few enough that a big drawing's pairs never all sit
# in memory together.
_NEARBY_BLOCK = 4096


def _nearby_segment_index_pairs(
    segments: tuple[_Segment, ...], max_distance: float = 0.0
) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """The candidate pairs of ``_nearby_segment_pairs`` as blocks of index arrays.

    Each segment is paired with every later segment whose box meets its own
    box, grown by ``max_distance``: by left index, then right index, the order
    the pairs have always come in.  The tree is asked for a block of segments
    in one call rather than one segment at a time (requested 2026-12-06: the
    wheel took a minute); it finds the same boxes either way, and the pairs are
    sorted after, so neither the pairs nor their order change.
    """

    if len(segments) < 2:
        return
    ends = np.array(
        [((s.start.x, s.start.y), (s.end.x, s.end.y)) for s in segments], dtype=np.float64
    )
    geometries = shapely.linestrings(ends)
    tree = STRtree(geometries)
    if max_distance > 0:
        bounds = shapely.bounds(geometries)
        queries = box(
            bounds[:, 0] - max_distance,
            bounds[:, 1] - max_distance,
            bounds[:, 2] + max_distance,
            bounds[:, 3] + max_distance,
        )
    else:
        queries = geometries
    for first in range(0, len(segments), _NEARBY_BLOCK):
        found = tree.query(queries[first : first + _NEARBY_BLOCK])
        lefts = found[0] + first
        rights = found[1]
        later = rights > lefts
        lefts, rights = lefts[later], rights[later]
        order = np.lexsort((rights, lefts))
        yield lefts[order], rights[order]


def _proper_intersection(a: Point, b: Point, c: Point, d: Point) -> tuple[Point, float] | None:
    """Return the intersection point and the collinear ride length in mm.

    A transversal cross reports a zero ride; a collinear overlap reports the
    length both centerlines share (two beads on one centerline stack double
    height along the entire ride, so classification treats it as penetration).
    """

    rx = b.x - a.x
    ry = b.y - a.y
    sx = d.x - c.x
    sy = d.y - c.y
    denominator = rx * sy - ry * sx
    qpx = c.x - a.x
    qpy = c.y - a.y
    if abs(denominator) <= _EPSILON:
        if abs(qpx * ry - qpy * rx) > _EPSILON:
            return None
        length_squared = rx * rx + ry * ry
        if length_squared <= _EPSILON**2:
            return None
        first = (qpx * rx + qpy * ry) / length_squared
        second = first + (sx * rx + sy * ry) / length_squared
        overlap_start = max(0.0, min(first, second))
        overlap_end = min(1.0, max(first, second))
        if overlap_end < overlap_start - _EPSILON:
            return None
        midpoint = (overlap_start + overlap_end) / 2.0
        ride_mm = max(overlap_end - overlap_start, 0.0) * math.sqrt(length_squared)
        return Point(a.x + midpoint * rx, a.y + midpoint * ry), ride_mm
    t = (qpx * sy - qpy * sx) / denominator
    u = (qpx * ry - qpy * rx) / denominator
    if -_EPSILON <= t <= 1 + _EPSILON and -_EPSILON <= u <= 1 + _EPSILON:
        return Point(a.x + t * rx, a.y + t * ry), 0.0
    return None


def _tight_radius_warnings(
    strokes: tuple[_PlannedStroke, ...], nozzle_diameter: float
) -> tuple[Warning, ...]:
    best: dict[tuple[str, str, int, int], tuple[float, Point, Provenance]] = {}
    limit = 2.0 * nozzle_diameter
    for stroke in strokes:
        if stroke.closed:
            vertices = stroke.points[:-1]
            candidates = (
                (
                    vertices[vertex_index - 1],
                    vertices[vertex_index],
                    vertices[(vertex_index + 1) % len(vertices)],
                    stroke.segment_provenance[vertex_index],
                )
                for vertex_index in range(len(vertices))
                if len(vertices) >= 2
            )
        else:
            candidates = (
                (
                    stroke.points[vertex_index - 1],
                    stroke.points[vertex_index],
                    stroke.points[vertex_index + 1],
                    stroke.segment_provenance[
                        min(vertex_index, len(stroke.segment_provenance) - 1)
                    ],
                )
                for vertex_index in range(1, len(stroke.points) - 1)
            )
        for before, vertex, after, provenance in candidates:
            radius = _circumradius(before, vertex, after)
            if radius >= limit - _EPSILON:
                continue
            key = _provenance_key(provenance)
            if key not in best or radius < best[key][0]:
                best[key] = (radius, vertex, provenance)
    return tuple(
        Warning(
            code=WarningCode.TIGHT_RADIUS,
            severity=Severity.WARNING,
            message=(
                f"Local radius {radius:.3f} mm on {_provenance_label(provenance)} is below "
                f"2 x nozzle diameter ({limit:.3f} mm)."
            ),
            point=point,
            provenance=provenance,
        )
        for radius, point, provenance in (best[key] for key in sorted(best))
    )


def _circumradius(a: Point, b: Point, c: Point) -> float:
    ab = a.distance_to(b)
    bc = b.distance_to(c)
    ca = c.distance_to(a)
    twice_area = abs((b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x))
    if twice_area <= _EPSILON:
        incoming_x = a.x - b.x
        incoming_y = a.y - b.y
        outgoing_x = c.x - b.x
        outgoing_y = c.y - b.y
        # Collinear continuation has opposing vectors from the vertex and no
        # turn. Same-direction vectors mean the path doubles back: a zero-radius
        # hairpin, not an infinite-radius straight line.
        dot = incoming_x * outgoing_x + incoming_y * outgoing_y
        return 0.0 if dot > _EPSILON else math.inf
    return ab * bc * ca / (2.0 * twice_area)


def _under_spaced_warnings(
    segments: tuple[_Segment, ...],
    strokes: tuple[_PlannedStroke, ...],
    threshold: float,
    crossing_locations: _CrossingLocations,
    weld_index: _WeldIndex,
    kiss_merged_pairs: frozenset[_ProvenancePair],
) -> tuple[Warning, ...]:
    best: dict[
        tuple[tuple[str, str, int, int], tuple[str, str, int, int]],
        tuple[float, Point, Provenance, Provenance],
    ] = {}
    for left, right in _nearby_segment_pairs(segments, threshold):
        if _segments_are_local(left, right, neighborhood=2) or _planned_repeat(
            left, right, 3.0 * threshold
        ):
            continue
        pair = tuple(sorted((_provenance_key(left.provenance), _provenance_key(right.provenance))))
        if pair in kiss_merged_pairs:
            continue
        distance, on_left, on_right = _segment_distance(
            left.start, left.end, right.start, right.end
        )
        if distance >= threshold - _EPSILON:
            continue
        midpoint = Point((on_left.x + on_right.x) / 2.0, (on_left.y + on_right.y) / 2.0)
        if any(
            midpoint.distance_to(crossing) <= threshold + _EPSILON
            for crossing in crossing_locations.get(pair, ())
        ):
            continue
        if weld_index.contains_both(
            on_left,
            on_right,
            _provenance_key(left.provenance),
            _provenance_key(right.provenance),
        ):
            continue
        # Lines cut apart where a shared stretch ends meet there and then run on
        # side by side for a moment, as any lines do at a junction (Pete,
        # 2026-12-03); that is no crowding. Where they part at a shallow angle
        # they can stay close for nearly a whole stretch length (three coils)
        # before they are a full coil apart, so that is the reach.
        if (
            strokes[left.stroke_index].merged
            and strokes[right.stroke_index].merged
            and weld_index.near_both(
                on_left,
                on_right,
                _provenance_key(left.provenance),
                _provenance_key(right.provenance),
                5.0 * threshold,  # threshold is 0.6 coil, so this is 3 coils
            )
        ):
            continue
        if pair not in best or distance < best[pair][0]:
            best[pair] = (distance, midpoint, left.provenance, right.provenance)
    return tuple(
        Warning(
            code=WarningCode.UNDER_SPACED,
            severity=Severity.WARNING,
            message=(
                f"Bead centerlines {_provenance_label(left)} and {_provenance_label(right)} "
                f"are {distance:.3f} mm apart, below the {threshold:.3f} mm spacing threshold; "
                "they were not kiss-merged."
            ),
            point=point,
            provenance=left,
        )
        for distance, point, left, right in (best[key] for key in sorted(best))
    )


def _segment_distance(a: Point, b: Point, c: Point, d: Point) -> tuple[float, Point, Point]:
    result = _proper_intersection(a, b, c, d)
    if result is not None:
        intersection = result[0]
        return 0.0, intersection, intersection
    candidates = (
        (a.distance_to(projected), a, projected)
        for a, projected in (
            (a, _project_point(a, c, d)),
            (b, _project_point(b, c, d)),
        )
    )
    reverse_candidates = (
        (c.distance_to(projected), projected, c)
        for c, projected in (
            (c, _project_point(c, a, b)),
            (d, _project_point(d, a, b)),
        )
    )
    return min((*candidates, *reverse_candidates), key=lambda item: item[0])


def _open_end_warnings(
    strokes: tuple[_PlannedStroke, ...], segments: tuple[_Segment, ...], weld_tol: float
) -> tuple[Warning, ...]:
    geometries = tuple(
        LineString(((segment.start.x, segment.start.y), (segment.end.x, segment.end.y)))
        for segment in segments
    )
    tree = STRtree(geometries) if geometries else None
    search_tolerance = weld_tol + _EPSILON
    warnings: list[Warning] = []
    for stroke_index, stroke in enumerate(strokes):
        if stroke.closed:
            continue
        endpoints = (
            (stroke.points[0], stroke.segment_provenance[0], 0),
            (stroke.points[-1], stroke.segment_provenance[-1], len(stroke.points) - 2),
        )
        for point, provenance, incident_index in endpoints:
            matches = (
                ()
                if tree is None
                else sorted(
                    int(index)
                    for index in tree.query(
                        box(
                            point.x - search_tolerance,
                            point.y - search_tolerance,
                            point.x + search_tolerance,
                            point.y + search_tolerance,
                        )
                    )
                )
            )
            anchored = False
            for segment_tuple_index in matches:
                segment = segments[segment_tuple_index]
                if segment.stroke_index == stroke_index and segment.segment_index == incident_index:
                    continue
                if (
                    point.distance_to(_project_point(point, segment.start, segment.end))
                    <= weld_tol + _EPSILON
                ):
                    anchored = True
                    break
            if anchored:
                continue
            warnings.append(
                Warning(
                    code=WarningCode.OPEN_END,
                    severity=Severity.WARNING,
                    message=(
                        f"Open endpoint on {_provenance_label(provenance)} is not anchored to "
                        "another bead; freestanding coil ends can crack while drying."
                    ),
                    point=point,
                    provenance=provenance,
                )
            )
    return tuple(warnings)


def _out_of_bed_warnings(
    strokes: tuple[_PlannedStroke, ...], work_bounds: Bounds | None
) -> tuple[Warning, ...]:
    if work_bounds is None:
        return ()
    warnings: list[Warning] = []
    seen: set[tuple[str, str, int, int]] = set()
    for stroke in strokes:
        for point_index, point in enumerate(stroke.points):
            if work_bounds.contains_xy(point):
                continue
            segment_index = min(point_index, len(stroke.segment_provenance) - 1)
            provenance = stroke.segment_provenance[segment_index]
            key = _provenance_key(provenance)
            if key in seen:
                continue
            seen.add(key)
            warnings.append(
                Warning(
                    code=WarningCode.OUT_OF_BED,
                    severity=Severity.ERROR,
                    message=(
                        f"Placed geometry {_provenance_label(provenance)} lies outside printable "
                        f"bounds X{work_bounds.min_x:g}..{work_bounds.max_x:g}, "
                        f"Y{work_bounds.min_y:g}..{work_bounds.max_y:g}."
                    ),
                    point=point,
                    provenance=provenance,
                )
            )
    return tuple(warnings)


__all__ = [
    "DEFAULT_LAYER_HEIGHT",
    "DEFAULT_NOZZLE_DIAMETER",
    "DEFAULT_OVERLAP_FRACTION",
    "DEFAULT_WELD_TOL",
    "PlanningError",
    "clip_path_to_bounds",
    "plan_design",
]


def welded_lines(
    polylines: tuple[Polyline, ...], weld_tol: float
) -> tuple[tuple[tuple[Point, ...], Provenance, str], ...]:
    """Each authored line with its ends welded exactly as the planner welds them.

    Returns ``(points, provenance, edge_id)`` per line, in authored order.  A
    Draw area fill (:mod:`clayline.draw_fill`) finds its closed areas from
    these, so an area closes exactly when the planner joins its ends and the
    two can never disagree about which gap is a gap.
    """

    edges, _node_points, _weld_points = _build_weld_graph(
        polylines, _nonnegative_finite(weld_tol, "weld_tol")
    )
    return tuple((edge.points, edge.polyline.provenance, edge.edge_id) for edge in edges)


def plan_point_transform(
    plan: Plan, *, rotation_deg: float = 0.0, scale: float = 1.0
) -> Callable[[Point], Point] | None:
    """Return the point map :func:`transform_plan` applies, or ``None`` when it moves nothing.

    Shared rather than restated: :func:`transform_plan` moves the lines with it
    and a Draw area fill finds its area through the very same map, so a fill
    cannot drift from the lines that bound it under the pass's turn and size.

    It moves nothing at identity, and nothing on a plan with no lines: such a
    pass has nothing to turn or size, so it goes on exactly as it would without
    them and the slice says what it says of any pass with nothing to print.
    """

    if not math.isfinite(rotation_deg):
        raise ValueError("rotation_deg must be finite")
    if not math.isfinite(scale) or scale <= 0:
        raise ValueError("scale must be finite and positive")
    if scale == 1.0 and rotation_deg % 360.0 == 0.0:
        return None
    if not plan.strokes:
        return None

    transform_frame = plan.document_bounds or plan.bounds
    center_x = (transform_frame.min_x + transform_frame.max_x) / 2.0
    center_y = (transform_frame.min_y + transform_frame.max_y) / 2.0
    angle = math.radians(rotation_deg)
    cos_a = math.cos(angle)
    sin_a = math.sin(angle)

    def moved(point: Point) -> Point:
        dx = (point.x - center_x) * scale
        dy = (point.y - center_y) * scale
        return Point(center_x + dx * cos_a - dy * sin_a, center_y + dx * sin_a + dy * cos_a)

    return moved


def transform_plan(plan: Plan, *, rotation_deg: float = 0.0, scale: float = 1.0) -> Plan:
    """Rotate and uniformly scale one page's planned geometry about its center.

    The artist's arrange controls (rotate / resize / move, 2026-07-19) are
    real geometry: strokes, travels, warning spots, and construction facts
    all transform together; placement nudges apply later at layout. Bead
    width is the nozzle's physics and is deliberately NOT scaled.
    """

    from dataclasses import replace as _replace

    moved = plan_point_transform(plan, rotation_deg=rotation_deg, scale=scale)
    if moved is None:
        return plan

    strokes = tuple(
        _replace(stroke, points=tuple(moved(point) for point in stroke.points))
        for stroke in plan.strokes
    )
    travels = tuple(
        _replace(travel, start=moved(travel.start), end=moved(travel.end))
        for travel in plan.travels
    )
    warnings = tuple(
        _replace(warning, point=None if warning.point is None else moved(warning.point))
        for warning in plan.warnings
    )
    intersections = tuple(
        _replace(item, point=moved(item.point), penetration_mm=item.penetration_mm * scale)
        for item in plan.intersections
    )
    document_bounds = None
    if plan.document_bounds is not None:
        frame_corners = tuple(
            moved(Point(x, y))
            for x in (plan.document_bounds.min_x, plan.document_bounds.max_x)
            for y in (plan.document_bounds.min_y, plan.document_bounds.max_y)
        )
        document_bounds = Bounds(
            min(point.x for point in frame_corners),
            max(point.x for point in frame_corners),
            min(point.y for point in frame_corners),
            max(point.y for point in frame_corners),
            plan.document_bounds.min_z,
            plan.document_bounds.max_z,
        )
    xs = [point.x for stroke in strokes for point in stroke.points]
    ys = [point.y for stroke in strokes for point in stroke.points]
    bounds = Bounds(
        min_x=min(xs),
        max_x=max(xs),
        min_y=min(ys),
        max_y=max(ys),
        min_z=plan.bounds.min_z,
        max_z=plan.bounds.max_z,
    )
    return _replace(
        plan,
        strokes=strokes,
        travels=travels,
        warnings=warnings,
        intersections=intersections,
        bounds=bounds,
        document_bounds=document_bounds,
    )
