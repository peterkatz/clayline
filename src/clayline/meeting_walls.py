"""Walls that meet in one layer, laid as one line the way Draw lays a drawing.

Asked for by Pete on 2026-12-06 for his wheel: a rim, a hub and a flower of
five petals, each pulled straight up in CAD as its own wall.  The flower runs
along the rim at each petal's tip and touches the hub at each petal's waist,
so Mesh Mode laid three separate walls per layer, lifting between them and
laying the stretches beside the rim twice at full clay.  Draw lays the same
drawing as one unbroken line, and so now does Mesh Mode.

Nothing here is new routing: Draw's own pieces (``clayline.plan``) are called
unchanged on the walls as sliced, the drawing itself; the pattern moves the
line afterwards, point by point, as it moves the walls.

1. Lines lying on top of each other become one line (``_merge_shared_lines``):
   within half a coil for at least three coils, one copy is kept halfway.
2. Their ends weld into meetings (``_build_weld_graph``).
3. Each group of welded walls gets the Euler route that goes back over as
   little as possible (``_component_routes``).  Where the way back has to
   cover a stretch again, that stretch is laid twice.
4. The route is closed: the shortest way back from its end to its start is
   laid as well, so each layer ends where it began and the next layer climbs
   straight on from it.  At half clay and twice the speed for every stretch
   laid twice, closing costs neither clay nor time against an open route.
5. Walls that touch or cross are spliced into the line where they meet
   (``_kiss_hop_strokes``, Draw's touch reach of a fifth of a coil).

A wall modelled thinner than a coil (an outline with its inner outline less
than half a coil inside it all the way round, as Pete's ribbon of a wheel is)
is laid the same way: the two outlines lie on top of each other, so they
become one line along the middle of the wall, laid once.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

import networkx as nx
import numpy as np
import shapely
from shapely.errors import ShapelyError
from shapely.geometry import LineString

from clayline import plan
from clayline.models import Point, Polyline, Provenance

#: A stretch is never laid more than twice: two passes at half clay make one coil.
_MOST_PASSES = 2


@dataclass(frozen=True, slots=True)
class JoinedLine:
    """One closed line through two or more walls of a layer.

    ``points`` repeats its first point at its end.  ``owners`` names, per
    segment, the wall (an index into the walls given) whose clay the segment
    lays; ``times_laid`` says how many times the line passes over it.
    """

    points: np.ndarray
    owners: tuple[int, ...]
    times_laid: tuple[int, ...]
    walls: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class LayerJoin:
    """The lines a layer's meeting walls become, and the walls that meet nothing."""

    lines: tuple[JoinedLine, ...]
    alone: tuple[int, ...]


def join_meeting_walls(walls: Sequence[np.ndarray], bead_width: float) -> LayerJoin | None:
    """Join the closed walls of one layer that meet into closed lines.

    ``walls`` holds each wall's points as sliced, before any pattern moves
    them, without the repeated last point.  Returns None when no two walls
    meet, or when Draw's router cannot lay them as closed lines with no
    stretch laid more than twice: the layer then prints wall by wall exactly
    as before.
    """

    if len(walls) < 2 or not bead_width > 0.0:
        return None
    reach = max(bead_width / 2.0, plan.DEFAULT_OVERLAP_FRACTION * bead_width)
    if not _any_two_meet(walls, reach):
        return None
    polylines = tuple(
        Polyline(
            points=tuple(Point(float(x), float(y)) for x, y in points[:, :2]),
            provenance=Provenance(
                source_path="mesh-layer",
                element_id=f"wall-{index:03d}",
                element_index=index,
                subpath_index=0,
            ),
            closed=True,
        )
        for index, points in enumerate(walls)
    )
    try:
        merged, _shared = plan._merge_shared_lines(polylines, bead_width)
        edges, nodes, _welds = plan._build_weld_graph(merged, plan.DEFAULT_WELD_TOL)
        strokes = tuple(
            plan._route_to_stroke(
                _closed(routes[0], component, edges),
                edges,
                nodes,
                merged=True,
            )
            for component in _components(edges)
            for routes in (plan._component_routes(component, edges, nodes, merged=True),)
            if len(routes) == 1
        )
        kissed, _pairs = plan._kiss_hop_strokes(strokes, plan.DEFAULT_OVERLAP_FRACTION * bead_width)
    except (ValueError, nx.NetworkXException, ShapelyError):
        # Whatever Draw's router cannot lay, the layer prints wall by wall
        # exactly as before; it never stops the print.
        return None
    # Which walls each line lays: every point of a wall within half a coil of
    # it.  Draw names a stretch laid once for two walls after one of them, so
    # the names on the line alone would miss the other.
    covers = [_covered_walls(stroke, walls, bead_width / 2.0) for stroke in kissed]
    owners_of = [
        tuple(int(item.element_index) for item in stroke.segment_provenance) for stroke in kissed
    ]
    home: dict[int, int] = {}
    for wall in range(len(walls)):
        laying = [index for index, covered in enumerate(covers) if wall in covered]
        if not laying:
            return None
        named = [index for index in laying if wall in owners_of[index]]
        home[wall] = (named or laying)[0]
    lines: list[JoinedLine] = []
    joined: set[int] = set()
    for index, stroke in enumerate(kissed):
        members = tuple(wall for wall in range(len(walls)) if home[wall] == index)
        if len(members) < 2:
            continue
        owners = owners_of[index]
        if not stroke.closed or not set(owners) <= set(members):
            return None
        times = stroke.times_laid or (1,) * len(owners)
        if max(times) > _MOST_PASSES:
            return None
        lines.append(
            JoinedLine(
                points=np.array([(point.x, point.y) for point in stroke.points], dtype=np.float64),
                owners=owners,
                times_laid=tuple(int(value) for value in times),
                walls=members,
            )
        )
        joined.update(members)
    if not lines:
        return None
    return LayerJoin(
        lines=tuple(lines),
        alone=tuple(index for index in range(len(walls)) if index not in joined),
    )


def _covered_walls(
    stroke: plan._PlannedStroke, walls: Sequence[np.ndarray], reach: float
) -> frozenset[int]:
    line = LineString([(point.x, point.y) for point in stroke.points])
    return frozenset(
        index
        for index, points in enumerate(walls)
        if _every_point_within(points[:, :2], line, reach + 1e-6)
    )


def _every_point_within(xy: np.ndarray, line: LineString, limit: float) -> bool:
    """Whether the farthest of the points is within ``limit`` of the line.

    The same answer as measuring every point against the whole line, found by
    measuring each point against only the segments of the line near it
    (requested 2026-12-06: the wheel took a minute).  Those distances and the
    whole-line ones each differ from the true distance by far less than
    ``margin``, so they can only disagree for a point within ``margin`` of the
    limit itself; those few are measured against the whole line as before.
    """

    ends = shapely.get_coordinates(line)
    if len(xy) == 0 or not (
        np.isfinite(limit) and np.isfinite(ends).all() and np.isfinite(xy).all()
    ):
        # No points, or a number that is not finite: measured against the
        # whole line as before, which gives the same answer (or the same error).
        return float(np.max(shapely.distance(shapely.points(xy), line))) <= limit
    starts, finishes = ends[:-1], ends[1:]
    margin = 1e-9 * (1.0 + limit + float(max(np.abs(ends).max(), np.abs(xy).max())))
    grow = limit + margin
    tree = shapely.STRtree(shapely.linestrings(np.stack([starts, finishes], axis=1)))
    near_point, near_segment = tree.query(
        shapely.box(xy[:, 0] - grow, xy[:, 1] - grow, xy[:, 0] + grow, xy[:, 1] + grow)
    )
    origin = starts[near_segment]
    delta = finishes[near_segment] - origin
    length_sq = (delta * delta).sum(axis=1)
    along = np.where(
        length_sq > 0,
        ((xy[near_point] - origin) * delta).sum(axis=1) / np.where(length_sq > 0, length_sq, 1.0),
        0.0,
    )
    foot = origin + np.clip(along, 0.0, 1.0)[:, None] * delta
    distance = np.hypot(*(xy[near_point] - foot).T)
    # A point with no segment near enough to be found is farther than the limit.
    nearest = np.full(len(xy), np.inf)
    np.minimum.at(nearest, near_point, distance)
    if np.any(nearest > limit + margin):
        return False
    close = np.flatnonzero(nearest >= limit - margin)
    if len(close):
        return bool(np.all(shapely.distance(shapely.points(xy[close]), line) <= limit))
    return True


def _any_two_meet(walls: Sequence[np.ndarray], reach: float) -> bool:
    lines = [LineString(np.vstack((points[:, :2], points[:1, :2]))) for points in walls]
    tree = shapely.STRtree(lines)
    left, right = tree.query(lines, predicate="dwithin", distance=reach)
    return bool(np.any(left != right))


def _components(edges: tuple[plan._Edge, ...]) -> list[set[int]]:
    incident: dict[int, list[int]] = defaultdict(list)
    for edge in edges:
        incident[edge.start_node].append(edge.index)
        if edge.end_node != edge.start_node:
            incident[edge.end_node].append(edge.index)
    unassigned = set(range(len(edges)))
    components: list[set[int]] = []
    while unassigned:
        seed = min(unassigned)
        component: set[int] = set()
        pending = [seed]
        while pending:
            edge_index = pending.pop()
            if edge_index in component:
                continue
            component.add(edge_index)
            edge = edges[edge_index]
            for node in (edge.start_node, edge.end_node):
                pending.extend(other for other in incident[node] if other not in component)
        unassigned -= component
        components.append(component)
    return components


def _closed(
    route: tuple[plan._Traversal, ...],
    component: set[int],
    edges: tuple[plan._Edge, ...],
) -> tuple[plan._Traversal, ...]:
    """The route with the shortest way back from its end to its start added."""

    if not route or route[0].start_node == route[-1].end_node:
        return route
    best_edge: dict[tuple[int, int], int] = {}
    graph = nx.Graph()
    for edge_index in sorted(component):
        edge = edges[edge_index]
        if edge.start_node == edge.end_node:
            continue
        key = (min(edge.start_node, edge.end_node), max(edge.start_node, edge.end_node))
        length = plan._points_length(edge.points)
        if key not in best_edge or length < graph[key[0]][key[1]]["length"] - 1e-9:
            best_edge[key] = edge_index
            graph.add_edge(key[0], key[1], length=length)
    way_back = nx.dijkstra_path(graph, route[-1].end_node, route[0].start_node, weight="length")
    sort_index = max(item.sort_index for item in route) + 1
    added: list[plan._Traversal] = []
    for left, right in pairwise(way_back):
        edge_index = best_edge[(min(left, right), max(left, right))]
        added.append(plan._Traversal(edge_index, left, right, sort_index))
        sort_index += 1
    return (*route, *added)
