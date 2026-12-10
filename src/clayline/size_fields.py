"""Places on a wall where its tiles are biggest (requested 2026-12-08:
docs/plan-size-fields-and-outline-shapes.md, sections 1, 2, 4 and 11).

With Tile sizes In steps or Smoothly the potter puts one or more places on the
wall.  Each is a dot, an oval, a box, an even-sided shape ("polygon") or a
shape drawn point by point.  Tiles are biggest inside each place and get
smaller out to its Reach, a distance from the place's edge.

A place is kept as shares of the wall, so it stretches with the wall when its
width or height is retyped, as a drawn outline does.  The job carries a list
of them, each one a mapping:

- ``kind``: ``"point"``, ``"oval"``, ``"box"``, ``"polygon"`` or ``"shape"``;
- ``x``, ``y``: the centre, as shares of the wall's width and height from its
  bottom left;
- ``w``, ``h``: full size across and up, as shares of the wall's width and
  height (oval, box and polygon only);
- ``turn``: degrees counter-clockwise about the centre;
- ``sides``: a polygon's sides, 3 to 12, its first corner to the right of its
  centre before it is turned, its corners on the oval ``w`` by ``h``;
- ``round``: a box's or polygon's corner rounding, 0 to 1 of the most that fits;
- ``points``: a shape's closed line, as shares of the wall from its bottom left;
- ``smooth``: a shape's line curved through its points, the drawn outline's
  own curve (:func:`clayline.wall_outlines.smooth_points`);
- ``reach``: how far out from the place's edge sizes fall to the smallest, as a
  share of the wall's width.

Every outline is worked out at the wall's fired size and then grown to the
printed one, so the page, which works in fired millimetres, lays the same
corners.  A place's line is a drawn outline shape's line, from the same dict
(:func:`clayline.wall_outlines.shape_points`): an oval and a rounded corner
are laid within a tenth of a millimetre of the true curve.

Only a place's part on the wall counts.  Places whose parts on the wall touch
or overlap are one place (:func:`places`): In steps that changes nothing, as
the smallest step any place asks is taken, but Smoothly their pushes would
add, and every place on the wall grow its tiles less so that none between
them is bigger than the tile asked (ruled 2026-12-09,
:func:`clayline.smooth_tiles._eased`).

A job whose places are exactly one dot is the wall of one point and its ring
as it was before places came (:func:`normal`), so it is built byte for byte as
before.
"""

# Words for the potter give sizes with a multiplication sign.
# ruff: noqa: RUF001, RUF002

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
import shapely

KINDS = ("point", "oval", "box", "polygon", "shape")
# A polygon's sides.
LEAST_SIDES = 3
MOST_SIDES = 12
# A shape needs this many points.
LEAST_POINTS = 3
# A share past which the step asked moves on is rounded this close, so a
# cell's middle exactly on a ring is read the same every time
# (clayline.graded_tiles).
_ON_A_RING = 1e-9
# A part on the wall with less area than this, in square millimetres, is none.
_NO_AREA = 1e-6

_KEYS = ("kind", "x", "y", "w", "h", "turn", "sides", "round", "points", "smooth", "reach")


@dataclass(frozen=True)
class GrowField:
    """One place where tiles are biggest, as shares of the wall (module docstring)."""

    kind: str
    x: float
    y: float
    reach: float
    w: float | None = None
    h: float | None = None
    turn: float = 0.0
    sides: int | None = None
    round: float = 0.0
    points: tuple[tuple[float, float], ...] | None = None
    smooth: bool = False

    def as_dict(self) -> dict[str, Any]:
        """The place as the job carries it: only the keys its kind reads."""

        out: dict[str, Any] = {"kind": self.kind, "x": self.x, "y": self.y}
        if self.kind in ("oval", "box", "polygon"):
            out.update(w=self.w, h=self.h)
        if self.kind != "point":
            out["turn"] = self.turn
        if self.kind == "polygon":
            out["sides"] = self.sides
        if self.kind in ("box", "polygon"):
            out["round"] = self.round
        if self.kind == "shape":
            out["points"] = [list(point) for point in self.points or ()]
            out["smooth"] = self.smooth
        out["reach"] = self.reach
        return out


def point_field(point: Sequence[float]) -> GrowField:
    """The one dot a wall's ``grow_point`` (across, up, reach) stands for."""

    x, y, reach = (float(value) for value in point)
    return GrowField("point", x, y, reach)


def _number(value: Any, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"A place's {what} must be a number.")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"A place's {what} must be a number.")
    return number


def read(sent: Any) -> tuple[GrowField, ...]:
    """The places a job sends, checked for their kind and numbers.

    Raises ValueError, in plain words, for anything that is not a list of
    places: a kind Clayline does not have, a number that is not one, a
    polygon's sides or a corner's rounding out of range.  A Reach of zero, a
    place with no size or a shape crossing itself are the potter's to fix:
    :func:`problems` says so."""

    if sent is None:
        return ()
    if not isinstance(sent, list | tuple):
        raise ValueError("The places must be a list.")
    found = []
    for each in sent:
        if isinstance(each, GrowField):
            found.append(each)
            continue
        if not isinstance(each, dict) or any(key not in _KEYS for key in each):
            raise ValueError("Each place must be a kind with its centre, size and reach.")
        kind = each.get("kind")
        if kind not in KINDS:
            raise ValueError(f"A place's kind must be one of {', '.join(KINDS)}.")
        values: dict[str, Any] = {
            "kind": kind,
            "x": _number(each.get("x"), "centre"),
            "y": _number(each.get("y"), "centre"),
            "reach": _number(each.get("reach"), "reach"),
        }
        if kind != "point":
            values["turn"] = _number(each.get("turn", 0.0), "turn")
        if kind in ("oval", "box", "polygon"):
            values["w"] = _number(each.get("w"), "width")
            values["h"] = _number(each.get("h"), "height")
        if kind == "polygon":
            sides = each.get("sides")
            if not (
                isinstance(sides, int)
                and not isinstance(sides, bool)
                and LEAST_SIDES <= sides <= MOST_SIDES
            ):
                raise ValueError(f"A polygon has {LEAST_SIDES} to {MOST_SIDES} sides.")
            values["sides"] = sides
        if kind in ("box", "polygon"):
            rounding = _number(each.get("round", 0.0), "corner rounding")
            if not 0.0 <= rounding <= 1.0:
                raise ValueError("A place's corner rounding runs from 0 to 1.")
            values["round"] = rounding
        if kind == "shape":
            points = each.get("points")
            smooth = each.get("smooth", False)
            if not isinstance(points, list | tuple) or not isinstance(smooth, bool):
                raise ValueError("A drawn place needs its points.")
            pairs = []
            for point in points:
                if not isinstance(point, list | tuple) or len(point) != 2:
                    raise ValueError("A drawn place's points are pairs, across and up.")
                pairs.append((_number(point[0], "point"), _number(point[1], "point")))
            values["points"] = tuple(pairs)
            values["smooth"] = smooth
        found.append(GrowField(**values))
    return tuple(found)


def problems(fields: Sequence[GrowField]) -> list[str]:
    """What the potter has to change before places can be worked out, in their
    words; empty when nothing.  A shape crossing itself is found by
    :func:`shape_mm` once the wall's size is known."""

    said: list[str] = []
    if any(not field.reach > 0.0 for field in fields):
        said.append("Give every place a Reach of more than zero.")
    if any(
        field.kind in ("oval", "box", "polygon") and not (field.w > 0.0 and field.h > 0.0)
        for field in fields
    ):
        said.append("Give every oval, box and polygon place a width and a height.")
    if any(
        field.kind == "shape" and len(set(field.points or ())) < LEAST_POINTS for field in fields
    ):
        said.append(f"A drawn place needs at least {LEAST_POINTS} points.")
    return said


def fields_of(job: Any) -> tuple[GrowField, ...]:
    """A job's places: its list, or else the one dot its ``grow_point`` stands for."""

    if job.grow_fields:
        return read(job.grow_fields)
    if job.grow_point is not None:
        return (point_field(job.grow_point),)
    return ()


def normal(job: Any) -> Any:
    """A job with places that are exactly one dot as the job of one point and
    its ring, so it is planned by the code that has always planned it.  With
    places sent, a ``grow_point`` sent beside them is not read."""

    fields = read(job.grow_fields)
    if not fields:
        return job if job.grow_fields is None else replace(job, grow_fields=None)
    if len(fields) == 1 and fields[0].kind == "point":
        one = fields[0]
        return replace(job, grow_point=(one.x, one.y, one.reach), grow_fields=None)
    return replace(job, grow_point=None, grow_fields=fields)


def many(job: Any) -> bool:
    """Whether a job has more than one place, or a place that is not a dot."""

    return bool(job.grow_fields) and not (
        len(job.grow_fields) == 1 and job.grow_fields[0].kind == "point"
    )


def check(job: Any, wall_w: float, wall_h: float) -> None:
    """Raise, in the potter's words, what stops a job's places being worked out
    on its wall (``wall_w`` by ``wall_h``, printed): a Reach of zero, a place
    with no size, a dot off the wall, a drawn shape crossing itself, or no
    place on the wall at all."""

    fields = fields_of(job)
    said = problems(fields)
    if said:
        raise ValueError(said[0])
    if any(f.kind == "point" and not (0.0 <= f.x <= 1.0 and 0.0 <= f.y <= 1.0) for f in fields):
        raise ValueError("Every dot must be on the wall.")
    if not Sizer.of(job, wall_w, wall_h).counted:
        raise ValueError("No place for the biggest tiles is on the wall. Move one onto the wall.")


# ------------------------------------------------------------- the outlines


def _signed_area(points: np.ndarray) -> float:
    x, y = points[:, 0], points[:, 1]
    return float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y)) / 2.0


def outline(field: GrowField, wall_w: float, wall_h: float, grow: float = 1.0) -> np.ndarray | None:
    """A place's corners in the wall's millimetres (printed, if the wall's size
    is), counter-clockwise; None for a dot.  Worked out at the fired size,
    ``wall_w / grow`` by ``wall_h / grow``, then grown, as the page lays them.

    A place's line is a drawn outline's shape's line: one recipe,
    :func:`clayline.wall_outlines.shape_points`, which the page's
    ``shapePoints`` follows point for point (requested 2026-12-08: a place and
    an outline shape made from the same dict lie on the same line)."""

    if field.kind == "point":
        return None
    from clayline.wall_outlines import shape_points

    points = shape_points(field.as_dict(), wall_w / grow, wall_h / grow)
    if len(points) >= 3 and _signed_area(points) < 0.0:
        points = points[::-1]
    return np.asarray(points, dtype=np.float64) * grow


def shape_mm(field: GrowField, wall_w: float, wall_h: float, grow: float = 1.0) -> Any:
    """A place in the wall's millimetres: a shapely Point for a dot, a Polygon
    for every other kind.  A shape whose line crosses itself is refused."""

    if field.kind == "point":
        return shapely.Point(field.x * wall_w, field.y * wall_h)
    corners = outline(field, wall_w, wall_h, grow)
    assert corners is not None
    polygon = shapely.Polygon(corners) if len(corners) >= 3 else shapely.Polygon()
    if polygon.is_empty or not polygon.is_valid or not polygon.area > 0.0:
        if field.kind == "shape":
            raise ValueError(
                "A drawn place's line crosses itself. Move its points so the line doesn't "
                "cross itself."
            )
        raise ValueError("Give every oval, box and polygon place a width and a height.")
    return polygon


def _wall(wall_w: float, wall_h: float) -> Any:
    return shapely.box(0.0, 0.0, wall_w, wall_h)


def on_wall(field: GrowField, wall_w: float, wall_h: float, grow: float = 1.0) -> Any:
    """The part of a place on the wall, or an empty geometry when none of it is."""

    shape = shape_mm(field, wall_w, wall_h, grow)
    wall = _wall(wall_w, wall_h)
    if field.kind == "point":
        return shape if wall.covers(shape) else shapely.Point()
    part = shape.intersection(wall)
    if part.is_empty or part.area < _NO_AREA:
        return shapely.Polygon()
    return part


class Sizer:
    """Places worked out once on one wall, for asking the step at many spots."""

    def __init__(
        self, fields: Sequence[GrowField], wall_w: float, wall_h: float, grow: float = 1.0
    ):
        self.fields = tuple(fields)
        self.wall_w, self.wall_h, self.grow = wall_w, wall_h, grow
        self.parts = [on_wall(field, wall_w, wall_h, grow) for field in self.fields]
        self.reaches = [field.reach * wall_w for field in self.fields]
        for part in self.parts:
            if not part.is_empty and part.geom_type != "Point":
                shapely.prepare(part)

    @classmethod
    def of(cls, job: Any, wall_w: float, wall_h: float) -> Sizer:
        """The places of a job on its wall, ``wall_w`` by ``wall_h`` printed."""

        grow = 1.0 / (1.0 - job.shrinkage_percent / 100.0)
        return cls(fields_of(job), wall_w, wall_h, grow)

    @property
    def counted(self) -> list[int]:
        """The places with some part on the wall, by their number in the list."""

        return [k for k, part in enumerate(self.parts) if not part.is_empty]

    def distance(self, k: int, x: Any, y: Any) -> np.ndarray:
        """How far spots are from place ``k``'s part on the wall: 0 inside it."""

        field, part = self.fields[k], self.parts[k]
        if part.is_empty:
            return np.full(np.broadcast(x, y).shape, np.inf)
        if field.kind == "point":
            return np.hypot(x - field.x * self.wall_w, y - field.y * self.wall_h)
        xs, ys = np.broadcast_arrays(np.asarray(x, dtype=np.float64), np.asarray(y, np.float64))
        return np.asarray(shapely.distance(shapely.points(xs, ys), part), dtype=np.float64)

    def asked(self, x: Any, y: Any, deepest: int) -> np.ndarray:
        """The step asked at spots: the smallest any place asks (section 2)."""

        shape = np.broadcast(x, y).shape
        least = np.full(shape, float(deepest))
        for k in self.counted:
            far = self.distance(k, x, y)
            here = np.minimum(deepest, np.floor(far * deepest / self.reaches[k] + _ON_A_RING))
            least = np.minimum(least, here)
        return least

    def inside(self, x: Any, y: Any) -> np.ndarray:
        """Whether spots are inside a place that is not a dot, its edge included."""

        found = np.zeros(np.broadcast(x, y).shape, dtype=bool)
        for k in self.counted:
            if self.fields[k].kind != "point":
                found |= self.distance(k, x, y) <= 0.0
        return found

    def dots(self) -> list[tuple[float, float]]:
        """Each dot on the wall, in the wall's millimetres."""

        return [
            (self.fields[k].x * self.wall_w, self.fields[k].y * self.wall_h)
            for k in self.counted
            if self.fields[k].kind == "point"
        ]


def distance_mm(
    fields: Sequence[GrowField], x: Any, y: Any, wall_w: float, wall_h: float, grow: float = 1.0
) -> np.ndarray:
    """How far spots are from each place's edge, 0 inside it: one row a place,
    infinite for a place with no part on the wall."""

    sizer = Sizer(fields, wall_w, wall_h, grow)
    return np.stack([sizer.distance(k, x, y) for k in range(len(sizer.fields))])


def step_asked(
    fields: Sequence[GrowField],
    x: Any,
    y: Any,
    deepest: int,
    wall_w: float,
    wall_h: float,
    grow: float = 1.0,
) -> np.ndarray:
    """The step asked at spots on a wall in steps (plan, section 2): the
    smallest any place asks, ``min(deepest, floor(d * deepest / F))`` with
    ``d`` the distance to its part on the wall and ``F`` its Reach.  For many
    asks on one wall, :class:`Sizer` keeps the places worked out."""

    return Sizer(fields, wall_w, wall_h, grow).asked(x, y, deepest)


# ------------------------------------------------------- places joined into one


@dataclass(frozen=True)
class Place:
    """Places whose parts on the wall touch or overlap, as one: the numbers of
    the places in it, its part on the wall, the corners of that part made
    round-out (convex), counter-clockwise (one corner for a dot alone), its
    middle and its Reach, the longest of theirs, in the wall's millimetres."""

    members: tuple[int, ...]
    part: Any
    hull: np.ndarray
    middle: tuple[float, float]
    reach: float

    @property
    def dot(self) -> bool:
        return self.part.geom_type == "Point"

    @property
    def dented(self) -> bool:
        """Whether its part on the wall dents in, so Smoothly pushes it as its hull."""

        if self.dot:
            return False
        hull = self.part.convex_hull
        return bool(hull.area - self.part.area > 1e-6 * max(hull.area, 1.0))


def places(fields: Sequence[GrowField], wall_w: float, wall_h: float, grow: float = 1.0):
    """The places on the wall, those touching or overlapping joined into one, in
    the order of their first place; and the numbers of the places with no part
    on the wall."""

    sizer = Sizer(fields, wall_w, wall_h, grow)
    counted = sizer.counted
    off = [k for k in range(len(sizer.fields)) if k not in counted]
    owner = {k: k for k in counted}

    def root(k: int) -> int:
        while owner[k] != k:
            owner[k] = owner[owner[k]]
            k = owner[k]
        return k

    for a_index, a in enumerate(counted):
        for b in counted[a_index + 1 :]:
            if sizer.parts[a].intersects(sizer.parts[b]):
                owner[root(b)] = root(a)
    groups: dict[int, list[int]] = {}
    for k in counted:
        groups.setdefault(root(k), []).append(k)
    found = []
    for members in sorted(groups.values(), key=lambda group: group[0]):
        part = shapely.union_all([sizer.parts[k] for k in members])
        hull = part.convex_hull
        if hull.geom_type == "Point":
            corners = np.array([[hull.x, hull.y]])
        elif hull.geom_type == "LineString":
            corners = np.asarray(hull.coords, dtype=np.float64)[[0, -1]]
        else:
            hull = shapely.orient_polygons(hull, exterior_cw=False)
            corners = np.asarray(hull.exterior.coords[:-1], dtype=np.float64)
        middle = hull.centroid
        found.append(
            Place(
                members=tuple(members),
                part=part,
                hull=corners,
                middle=(float(middle.x), float(middle.y)),
                reach=max(sizer.reaches[k] for k in members),
            )
        )
    return found, off


# ------------------------------------------------------------------ words


_KIND_WORDS = {"point": "a dot", "oval": "an oval", "box": "a box", "shape": "a drawn shape"}
_SIDE_WORDS = {
    3: "three",
    4: "four",
    5: "five",
    6: "six",
    7: "seven",
    8: "eight",
    9: "nine",
    10: "ten",
    11: "eleven",
    12: "twelve",
}


def _mm(value: float) -> str:
    return f"{value:,.0f}"


def place_words(field: GrowField, wall_w: float, wall_h: float) -> str:
    """One place in a potter's words, sizes fired: "a dot at 300 × 150 mm", "an
    oval 200 × 120 mm at 100 × 80 mm".  ``wall_w`` and ``wall_h`` are fired."""

    at = f"{_mm(field.x * wall_w)} × {_mm(field.y * wall_h)} mm"
    if field.kind == "point":
        return f"a dot at {at}"
    if field.kind == "shape":
        return f"a drawn shape around {at}"
    size = f"{_mm(float(field.w) * wall_w)} × {_mm(float(field.h) * wall_h)} mm"
    kind = (
        f"a {_SIDE_WORDS.get(int(field.sides or 0), str(field.sides))}-sided shape"
        if field.kind == "polygon"
        else _KIND_WORDS[field.kind]
    )
    return f"{kind} {size} at {at}"


def _listed(words: Sequence[str], oxford: bool = False) -> str:
    if len(words) <= 1:
        return "".join(words)
    return ", ".join(words[:-1]) + (", and " if oxford else " and ") + words[-1]


def places_sentence(fields: Sequence[GrowField], found: Sequence[Place], wall_w, wall_h) -> str:
    """The places a wall's biggest tiles are in, as the sheet and the page say
    it, sizes fired across and up from the wall's bottom left.  Places joined
    into one are said together."""

    said = []
    for place in found:
        members = [place_words(fields[k], wall_w, wall_h) for k in place.members]
        said.append(
            members[0]
            if len(members) == 1
            else f"{members[0]} with {_listed(members[1:])} touching it"
        )
    count = len(found)
    joined = any(len(place.members) > 1 for place in found)
    return (
        f"Biggest tiles in {count} place{'' if count == 1 else 's'}: {_listed(said, joined)} "
        "(across and up from the wall's bottom left)."
    )


TOO_SMALL = "Too small to hold a tile here. Make it bigger or the tiles smaller."
OFF_WALL = "This place is off the wall. Move it onto the wall."


def report(
    fields: Sequence[GrowField],
    wall_w: float,
    wall_h: float,
    grow: float,
    middles: Any,
) -> dict[str, Any]:
    """What the facts say of a wall's places (requested 2026-12-08), fired:
    the places as sent; each place on the wall, joined where they touch, with
    the numbers of the places in it, its middle, its words, whether it dents
    in, and the words to say beside it when it holds none of ``middles``
    (printed (across, up) pairs: the tiles whose middles a place keeps
    biggest); the places with no part on the wall; and the sentence naming
    them all.  A dot always holds the tile it is on.  With ``middles`` None
    (a refused wall, which has no tiles) no place is judged too small."""

    found, off = places(fields, wall_w, wall_h, grow)
    wide, tall = wall_w / grow, wall_h / grow
    judged = middles is not None
    middles = np.asarray(middles if judged else (), dtype=np.float64).reshape(-1, 2)
    points = shapely.points(middles[:, 0], middles[:, 1]) if len(middles) else []
    listed = []
    for place in found:
        holds = not judged or place.dot or any(fields[k].kind == "point" for k in place.members)
        if not holds and len(points):
            holds = bool(np.any(shapely.covers(place.part, points)))
        listed.append(
            {
                "members": list(place.members),
                "middle_fired": [place.middle[0] / grow, place.middle[1] / grow],
                "reach_fired": place.reach / grow,
                "words": [place_words(fields[k], wide, tall) for k in place.members],
                "dented": place.dented,
                "says": "" if holds else TOO_SMALL,
            }
        )
    return {
        "grow_fields": [field.as_dict() for field in fields],
        "places": listed,
        "places_off": off,
        "places_words": places_sentence(fields, found, wide, tall) if found else "",
    }


__all__ = [
    "KINDS",
    "OFF_WALL",
    "TOO_SMALL",
    "GrowField",
    "Place",
    "Sizer",
    "check",
    "distance_mm",
    "fields_of",
    "many",
    "normal",
    "on_wall",
    "outline",
    "place_words",
    "places",
    "places_sentence",
    "point_field",
    "problems",
    "read",
    "report",
    "shape_mm",
    "step_asked",
]
