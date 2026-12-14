"""The same pattern on every tile (requested 2026-12-08).

Today a wall's Weaves and Images run across the whole wall, so every tile is
different and needs its own print file.  Laid "the same on every tile", the
pattern repeats every pitch of the wall's tiles: the tile and the gap beside
it, or a shape's own repeat along its two steps.  Each weave is nudged so a
whole number of its waves crosses each step, and a repeated Image so a whole
number of its copies does; then whole tiles of one size are the same, and the
pattern still meets across the joints.

Three things live here, each one function the rest of Clayline calls:

* :func:`lattice_of` reads a planned wall's two steps;
* :func:`nudge` turns the Weaves and Images as set into the ones laid;
* :func:`tile_shift` gives each tile its pattern frame: its place moved by
  whole steps into the wall's bottom-left cell, the cell standing in for the
  wall.  The note in a tile's file records that frame, so Mesh Mode, the clay
  count, the final check and the depth measure all follow it.

The potter's own numbers are never changed: the nudged pattern is carried as
the press share is, beside them (docs/plan-size-fields-and-outline-shapes.md,
section 13.5).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

# How a wall's Weaves and Images are laid: across the whole wall, as always,
# or the same on every tile (requested 2026-12-08).
LAYS = ("across", "same")
# How a Weave's or an Image's Skip layers and fades count on a wall
# (requested 2026-12-10): on each tile, from the edge it stands on, or along
# the whole wall, from the wall's edge.
SKIPS = ("tile", "wall")

# A count this near a half could as well have gone the other way: the
# tooltip names both.
_NEAR_HALF = 0.05
# Places on a wall closer than this are one place (printed millimetres).
_SAME_PLACE_MM = 1e-3
# Numbers this close are unchanged by a nudge.
_SAME_NUMBER = 1e-9


@dataclass(frozen=True)
class Lattice:
    """A wall's two steps, printed millimetres as it hangs.

    The first runs ``across`` to the right; the second runs ``up`` the wall
    and ``shift`` to the right as it does.  A plain grid's second step is
    straight up; rows that nest half a tile along shift half a step.
    """

    across: float
    shift: float
    up: float

    def __post_init__(self) -> None:
        if not (
            math.isfinite(self.across)
            and math.isfinite(self.shift)
            and math.isfinite(self.up)
            and self.across > 0.0
            and self.up > 0.0
        ):
            raise ValueError("a wall's steps are finite and run forward")

    def as_json(self) -> dict[str, float]:
        return {"across": float(self.across), "shift": float(self.shift), "up": float(self.up)}

    @classmethod
    def from_json(cls, sent: Any) -> Lattice:
        if not isinstance(sent, dict):
            raise ValueError("a wall's steps are an object")
        numbers = []
        for key in ("across", "shift", "up"):
            value = sent.get(key)
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise ValueError("a wall's steps are numbers")
            numbers.append(float(value))
        return cls(*numbers)

    def cell(self, left: float, bottom: float) -> tuple[int, int]:
        """How many whole steps along and up a place is from the bottom-left cell."""

        up = math.floor((bottom + _SAME_PLACE_MM) / self.up)
        along = math.floor((left - up * self.shift + _SAME_PLACE_MM) / self.across)
        return along, up

    def offset(self, along: int, up: int) -> tuple[float, float]:
        """Where whole steps take a place: so far across, so far up."""

        return along * self.across + up * self.shift, up * self.up


def lattice_of(plan: Any) -> Lattice | None:
    """A planned wall's two steps, or None for a wall that has no tiles.

    Rectangles, whole or in steps, cut by an outline or not, repeat every
    pitch across and up.  Every other shape's steps are read off its own
    tiles: the nearest whole tile the same as another along its row, and the
    nearest in the rows above, so each shape's own nesting is followed
    without a list of shapes to keep.  A wall with one tile across, or one
    row, steps once past its own edge that way: nothing repeats there.
    """

    if plan.problems:
        return None
    job = plan.job
    beyond_u = plan.wall_w + plan.joint
    beyond_v = plan.wall_h + plan.joint
    if job.shape == "rectangle":
        return Lattice(
            plan.pitch_u if job.columns > 1 else beyond_u,
            0.0,
            plan.pitch_v if job.rows > 1 else beyond_v,
        )
    if not plan.tiles:
        return None
    # The biggest whole tiles set the steps: on a wall in steps the smaller
    # ones repeat inside them.
    kinds: dict[tuple, list[tuple[float, float]]] = {}
    sizes: dict[tuple, float] = {}
    for tile in plan.tiles:
        if tile.part or tile.cut_from is not None or tile.angle is not None:
            continue
        left, bottom, width, height = tile.box
        key = (tile.edge, *_outline_key(tile.outline, left, bottom))
        kinds.setdefault(key, []).append((left, bottom))
        sizes[key] = width * height
    if not kinds:
        return None
    biggest = max(sizes.values())
    across, step = None, None
    for key, corners in kinds.items():
        if sizes[key] < biggest * (1.0 - 1e-9):
            continue
        for index, (left, bottom) in enumerate(corners):
            for other_left, other_bottom in corners[index + 1 :]:
                du, dv = other_left - left, other_bottom - bottom
                if dv < 0.0 or (abs(dv) <= _SAME_PLACE_MM and du < 0.0):
                    du, dv = -du, -dv
                if abs(dv) <= _SAME_PLACE_MM:
                    if du > _SAME_PLACE_MM and (across is None or du < across - _SAME_PLACE_MM):
                        across = du
                elif (
                    step is None
                    or dv < step[1] - _SAME_PLACE_MM
                    or (abs(dv - step[1]) <= _SAME_PLACE_MM and abs(du) < abs(step[0]))
                ):
                    step = (du, dv)
    across = beyond_u if across is None else across
    if step is None:
        return Lattice(across, 0.0, beyond_v)
    # The second step's shift, brought within half a step either way of
    # straight up.
    shift = step[0] - across * round(step[0] / across)
    if abs(shift) <= _SAME_PLACE_MM:
        shift = 0.0
    return Lattice(across, shift, step[1])


def _outline_key(outline: Any, left: float, bottom: float) -> tuple:
    return tuple((round(u - left, 4), round(v - bottom, 4)) for u, v in outline)


def frame_place(lattice: Lattice, left: float, bottom: float) -> tuple[float, float]:
    """A tile's corner in its pattern frame: its box's bottom-left corner moved
    by whole steps into the wall's bottom-left cell.

    Whole tiles of one size and edge land on the same place to the last bit:
    their corners are read to the micrometre, so the few millionths of a
    millimetre their own arithmetic leaves never tell two of them apart, and
    a corner a whisker short of the cell's own corner is on it.
    """

    along, up = lattice.cell(left, bottom)
    du, dv = lattice.offset(along, up)
    return max(0.0, round(left - du, 6)), max(0.0, round(bottom - dv, 6))


def tile_shift(lattice: Lattice, left: float, bottom: float) -> tuple[float, float]:
    """How far a tile whose box has its bottom-left corner here moves into its
    pattern frame (:func:`frame_place`): subtracted from any place on it."""

    placed_u, placed_v = frame_place(lattice, left, bottom)
    return left - placed_u, bottom - placed_v


def noted_shift(lattice: Lattice, left: float, bottom: float) -> tuple[float, float]:
    """:func:`tile_shift` as the tiles' files hold it, for Mesh Mode
    (``wall_lay``'s ``moved``): the place on the wall less the place in the
    cell, each as a file's note writes it, to the thousandth of a millimetre.
    So a face read from a file whose note holds the wall, moved back by it,
    is the face read from the file whose note holds the cell, but for the
    last digits that adding in another order leaves (well under a millionth
    of a micrometre).  So a tile opened in Mesh Mode prints as the save
    prints it where the wall's steps are no round number (found 2026-12-09
    on triangles), save that the lead-in ring's outline can turn on those
    last digits where the first layer's outermost points tie.  A note cut to
    fewer places, on a wall past about ten metres, is not followed here."""

    from clayline.wall_pattern import _number

    placed_u, placed_v = frame_place(lattice, left, bottom)
    return (
        float(_number(left)) - float(_number(placed_u)),
        float(_number(bottom)) - float(_number(placed_v)),
    )


# ------------------------------------------------------------------ nudging


@dataclass(frozen=True)
class WeaveNudge:
    """One weave's numbers as set and as laid on every tile.

    ``other`` is the next nearest whole-number nudge when a count was within
    a twentieth of a half, so it could as well have rounded the other way;
    otherwise None.  Each is (wavelength mm, Rotate degrees, Twist).
    """

    weave: int
    lays: bool
    was: tuple[float, float, float]
    now: tuple[float, float, float]
    other: tuple[float, float, float] | None
    # The waves on the wall, nudged: how far apart they are and the angle of
    # their ridges to level, rising to the right, in (-90, 90].
    spacing_mm: float
    ridge_deg: float
    # Laid the same on every tile (requested 2026-12-09); across the wall it
    # keeps its numbers, ``now`` being ``was``.
    same: bool = True
    refusal: str | None = None

    @property
    def moved(self) -> bool:
        return any(
            abs(a - b) > _SAME_NUMBER * max(1.0, abs(a))
            for a, b in zip(self.was, self.now, strict=True)
        )


@dataclass(frozen=True)
class ImageNudge:
    """One Image as set and as laid on every tile.

    ``kind`` is "across" for one laid across the wall, "repeat", "once",
    "turned" (a repeated Image turned aslant, whose copies can't repeat every
    step both ways) or "stepped" (one whose
    copies can't land on the part of a step the rows nest along).  For a
    repeat, the copies across each step and up it, and one copy's own width
    and height, as laid, printed; ``quarter`` when it is turned a quarter, so
    its width runs up the wall.
    """

    image: int
    kind: str
    lays: bool
    copies: tuple[int, int] | None = None
    size_mm: tuple[float, float] | None = None
    was_mm: tuple[float, float] | None = None
    quarter: bool = False
    # Laid once: the least box holding it on the wall, across and up,
    # printed, and whether it is bigger than a tile and the gap beside it
    # one way or the other, so only part of it is on each tile.
    box_mm: tuple[float, float] | None = None
    spills: bool = False
    # Chosen to be the same on every tile (requested 2026-12-09); kind
    # "across" for one laid across the wall.
    same: bool = True


@dataclass(frozen=True)
class Laid:
    """The Weaves and Images as laid the same on every tile."""

    pattern: Any
    weaves: tuple[WeaveNudge, ...]
    images: tuple[ImageNudge, ...]


TURNED_IMAGE = (
    "Turned, this Image can't repeat tile by tile, so it runs across the wall. "
    "Rotate at 0, 90, -90 or 180 brings it back."
)
STEPPED_IMAGE = (
    "On rows set this far along, this Image's copies can't repeat tile by tile, so it runs "
    "across the wall. Placement at Place once brings it back."
)


def _gradient(
    wavelength: float, rotate: float, twist: float, layer_mm: float, *, design: bool = False
) -> tuple[float, float]:
    """A weave's waves per millimetre up the wall and across it."""

    turn = math.radians(rotate)
    up = math.cos(turn) / wavelength
    if design:
        return (
            up + math.sin(turn) * twist / layer_mm,
            -math.sin(turn) / wavelength + math.cos(turn) * twist / layer_mm,
        )
    across = -math.sin(turn) / wavelength + twist / layer_mm
    return up, across


def _counts(gradient: tuple[float, float], lattice: Lattice) -> tuple[float, float]:
    up, across = gradient
    return across * lattice.across, up * lattice.up + across * lattice.shift


def _solved(
    counts: tuple[int, int],
    twist: float,
    layer_mm: float,
    lattice: Lattice,
    level: bool,
    design_angle: float | None = None,
) -> tuple[float, float, float] | None:
    """The weave that crosses each step a whole number of times, or None
    where those counts give no wave."""

    first, second = counts
    if first == 0 and second == 0:
        return None
    across = first / lattice.across
    up = (second - across * lattice.shift) / lattice.up
    if design_angle is not None:
        # Keep the rotated axes fixed, including the axes of the variations.
        # The whole-wave fit determines both spacing and layer shift in them.
        angle = math.radians(design_angle)
        c, s = math.cos(angle), math.sin(angle)
        rate = up * c - across * s
        if rate <= 1e-12:
            return None
        return 1.0 / rate, design_angle, (up * s + across * c) * layer_mm
    if level:
        # Unturned, the waves run up the wall and Twist alone steps them
        # across it: Twist is the number nudged.
        if up <= 0.0:
            return None
        return 1.0 / up, 0.0, across * layer_mm
    turned = across - twist / layer_mm
    reach = math.hypot(up, turned)
    if reach <= 1e-12:
        return None
    return 1.0 / reach, math.degrees(math.atan2(-turned, up)), twist


def _rows_line_up(lattice: Lattice) -> bool:
    """Whether each row of tiles sits straight above the one below, or a
    whole number of steps along, never part of a step."""

    steps = lattice.shift / lattice.across
    return abs(steps - round(steps)) * lattice.across < 1e-9


def _repeat_refusal(settings: Any, lattice: Lattice, angle: float) -> str | None:
    """Test the non-linear terms *after* the nearest whole-wave fit.

    The fit rounds the linear part of the phase on both lattice translations.
    Stretch adds a periodic difference measured along the turned height.
    That difference must also return to its starting value on both steps.
    A quarter turn on a square cell works, as do many cyclic fits.
    """

    design = settings.rotate_design and angle != 0.0
    radians = math.radians(angle)

    def repeats(across: bool, turns: int) -> bool:
        c, s = math.cos(radians), math.sin(radians)
        if across:
            scale = turns / lattice.across
            gradient = s * scale, c * scale
        else:
            scale = turns / lattice.up
            gradient = c * scale, -s * scale
        steps = _counts(gradient, lattice)
        return all(abs(step - round(step)) <= _SAME_NUMBER for step in steps)

    if settings.twirl_mode is not None:
        if design:
            turns = settings.twirl_repeats if settings.twirl_mode == "cyclic" else 1
            if not repeats(True, turns):
                return TURNED_CURVES
        elif not _rows_line_up(lattice):
            return TWIRLED_WEAVE
    if settings.stretch_mode is not None:
        turns = settings.stretch_repeats if settings.stretch_mode == "cyclic" else 1
        if not repeats(False, turns):
            return STRETCHED_WEAVE
    if settings.swell_mode is not None:
        if settings.swell_mode != "cyclic":
            return FADING_WEAVE
        if design:
            if not repeats(settings.swell_axis == "up", settings.swell_repeats):
                return TURNED_SWELL
        elif settings.swell_axis == "up":
            # This Swell runs across the wall. Offset rows must move it
            # by whole periods too. Two cycles can span a half-brick shift.
            steps_across = settings.swell_repeats * lattice.shift / lattice.across
            if abs(steps_across - round(steps_across)) > _SAME_NUMBER:
                return SHIFTED_SWELL
    return None


def _nudged_numbers(
    wavelength: float,
    rotate: float,
    twist: float,
    layer_mm: float,
    lattice: Lattice,
    *,
    design: bool = False,
) -> tuple[tuple[float, float, float], tuple[float, float, float] | None]:
    level = rotate == 0.0
    design_angle = rotate if design else None
    first, second = _counts(_gradient(wavelength, rotate, twist, layer_mm, design=design), lattice)
    tried: list[tuple[float, tuple[int, int]]] = []
    for a in range(math.floor(first) - 1, math.ceil(first) + 2):
        for b in range(math.floor(second) - 1, math.ceil(second) + 2):
            tried.append((math.hypot(a - first, b - second), (a, b)))
    tried.sort()
    best = None
    for _distance, counts in tried:
        found = _solved(counts, twist, layer_mm, lattice, level, design_angle)
        if found is not None:
            best = (counts, found)
            break
    if best is None:  # pragma: no cover - one of the nine always makes a wave
        return (wavelength, rotate, twist), None
    counts, found = best
    other = None
    for index, count in enumerate((first, second)):
        if abs(abs(count - math.floor(count)) - 0.5) < _NEAR_HALF:
            flipped = list(counts)
            flipped[index] = (
                math.ceil(count) if counts[index] == math.floor(count) else math.floor(count)
            )
            other = _solved((flipped[0], flipped[1]), twist, layer_mm, lattice, level, design_angle)
            if other is not None:
                break
    return found, other


def _ridges(
    now: tuple[float, float, float], layer_mm: float, *, design: bool = False
) -> tuple[float, float]:
    """How far apart a weave's waves are on the wall and its ridges' angle."""

    up, across = _gradient(*now, layer_mm, design=design)
    spacing = 1.0 / max(math.hypot(up, across), 1e-12)
    angle = math.degrees(math.atan2(-across, up))
    if angle <= -90.0:
        angle += 180.0
    elif angle > 90.0:
        angle -= 180.0
    return spacing, angle


def nudge(
    pattern: Any,
    lattice: Lattice,
    layer_mm: float,
    weaves: tuple[str, ...] | None = None,
    images: tuple[str, ...] | None = None,
) -> Laid:
    """The Weaves and Images of a wall with these steps, each laid as chosen.

    ``weaves`` and ``images`` are each one's choice (LAYS), Weave 1 first;
    None is the same on every tile for all of them, and a missing one is
    across the wall (requested 2026-12-09).  Each weave laid the same on every
    tile has its ridges cross each step some number of times, from its
    wavelength, Rotate and Twist; each count is rounded to the nearest whole
    number in one step. A weave that turns the whole design keeps Rotate
    and fits its wavelength and Twist, preserving the axes of its variations.
    An unturned weave keeps level. Older turned weaves fit their wavelength
    and Rotate, keeping Twist as typed. A repeated Image fits whole copies across
    each step and up it.  Weaves and Images whose counts are whole already
    keep their numbers to the last bit.  Each one laid the same on every tile
    is marked ``wall_cell``, so it reads every tile's face in its pattern cell;
    one laid across the wall keeps its numbers and its place on the wall, as
    does an Image that can't repeat tile by tile.
    """

    from clayline.wall_pattern import lays_anything
    from clayline.wave import twirl_mean

    def chosen(lays: tuple[str, ...] | None, index: int) -> bool:
        if lays is None:
            return True
        return index < len(lays) and lays[index] == "same"

    settings = pattern.settings
    nudged: list[WeaveNudge] = []
    views = pattern.weave_views()

    def one(
        index: int, wavelength: float, rotate: float, twist: float, on: bool, same: bool
    ) -> WeaveNudge:
        was = (wavelength, rotate, twist)
        view = views[index] if index < len(views) else pattern
        alone = replace(view, extra_weaves=(), images=())
        refusal = None
        design = view.settings.rotate_design and rotate != 0.0
        if same:
            if view.settings.twirl_mode is None:
                now, other = _nudged_numbers(
                    wavelength, rotate, twist, layer_mm, lattice, design=design
                )
            else:
                # Twirl turns the waves on by its own share across each step
                # (requested 2026-12-10): the step's whole turn is Twist's and
                # Twirl's together, so the nudge counts both and gives Twist.
                bend = twirl_mean(view.settings)
                now, other = _nudged_numbers(
                    wavelength, rotate, twist + bend, layer_mm, lattice, design=design
                )
                now = (now[0], now[1], now[2] - bend)
                if other is not None:
                    other = (other[0], other[1], other[2] - bend)
            if all(
                abs(a - b) <= _SAME_NUMBER * max(1.0, abs(a)) for a, b in zip(was, now, strict=True)
            ):
                now = was
            refusal = _repeat_refusal(view.settings, lattice, now[1])
            if refusal:
                same = False
        if not same:
            now, other = was, None
        spacing, angle = _ridges(now, layer_mm, design=design)
        return WeaveNudge(
            weave=index + 1,
            lays=bool(on and lays_anything(alone)),
            was=was,
            now=now,
            other=other,
            spacing_mm=spacing,
            ridge_deg=angle,
            same=same,
            refusal=refusal,
        )

    first = one(
        0,
        settings.wavelength,
        settings.rotate_deg,
        settings.twist,
        settings.wave_on,
        chosen(weaves, 0),
    )
    nudged.append(first)
    extras = []
    for index, extra in enumerate(pattern.extra_weaves, start=1):
        found = one(
            index,
            extra.wavelength,
            extra.rotate_deg,
            extra.twist,
            extra.wave_on,
            chosen(weaves, index),
        )
        nudged.append(found)
        if found.same:
            wavelength, rotate, twist = found.now
            extra = replace(
                extra, wavelength=wavelength, rotate_deg=rotate, twist=twist, wall_cell=True
            )
        extras.append(extra)
    laid = pattern
    if first.same:
        wavelength, rotate, twist = first.now
        laid = replace(
            laid,
            settings=replace(
                settings, wavelength=wavelength, rotate_deg=rotate, twist=twist, wall_cell=True
            ),
        )
    if any(found.same for found in nudged[1:]):
        laid = replace(laid, extra_weaves=tuple(extras))
    found_images = []
    placed = []
    for index, image in enumerate(pattern.images):
        if chosen(images, index):
            found, effect = _image(index, image, lattice)
            if found.kind in ("turned", "stepped"):
                # It can't repeat tile by tile: laid across the wall as set.
                effect = image
            else:
                effect = replace(effect, wall_cell=True)
        else:
            found = ImageNudge(
                index + 1,
                "across",
                bool(image.enabled and (image.source_id or image.data_base64)),
                same=False,
            )
            effect = image
        found_images.append(found)
        placed.append(effect)
    if any(found.same for found in found_images):
        laid = replace(laid, images=tuple(placed))
    return Laid(pattern=laid, weaves=tuple(nudged), images=tuple(found_images))


def laid_json(laid: Laid) -> dict[str, list[dict[str, Any]]]:
    """Each Weave's and Image's numbers as laid on a tile, printed, as Mesh
    Mode shows them beside its boxes (requested 2026-12-09): for a Weave its
    choice, whether it lays anything and was nudged, and its Wavelength,
    Rotate and Twist as set and as laid; for an Image its choice, kind, and a
    repeat's copies and size."""

    return {
        "weaves": [
            {
                "weave": weave.weave,
                "same": weave.same,
                "lays": weave.lays,
                "moved": bool(weave.same and weave.moved),
                "was": [float(value) for value in weave.was],
                "now": [float(value) for value in weave.now],
            }
            for weave in laid.weaves
        ],
        "images": [
            {
                "image": image.image,
                "same": image.same and image.kind not in ("turned", "stepped", "across"),
                "kind": image.kind,
                "lays": image.lays,
                "copies": None if image.copies is None else list(image.copies),
                "size_mm": (
                    None if image.size_mm is None else [float(value) for value in image.size_mm]
                ),
                "quarter": image.quarter,
            }
            for image in laid.images
        ],
    }


def _image(index: int, image: Any, lattice: Lattice) -> tuple[ImageNudge, Any]:
    """One Image laid the same on every tile, and how.

    A repeated Image's copies lie in rows and columns.  Upright or upside
    down, whole copies are fitted across each step by their width and up it
    by their height; turned a quarter either way, across it by their height
    and up it by their width.  Rows of tiles that nest part of a step along
    need a count across that lands on that part.  At any other turn the
    copies' rows run aslant, and no copy size makes them come round again on
    both steps at once: the wall keeps its pattern across.
    """

    from clayline.image_relief import fit_repeat

    lays = bool(image.enabled and (image.source_id or image.data_base64))
    if image.placement != "repeat":
        if not lays:
            return ImageNudge(index + 1, "once", lays), image
        box = _once_box(image)
        spills = box[0] > lattice.across + _SAME_PLACE_MM or box[1] > lattice.up + _SAME_PLACE_MM
        return ImageNudge(index + 1, "once", lays, box_mm=box, spills=spills), image
    fit = fit_repeat(image, lattice.across)
    if fit.n == 0 and fit.m != 0:
        quarter, counted, upward = False, abs(fit.m), fit.height_mm
    elif fit.m == 0 and fit.n != 0:
        # The fit lays it at a quarter turn: its height runs across the wall.
        quarter, counted, upward = True, abs(fit.n), fit.width_mm
    else:
        return ImageNudge(index + 1, "turned", lays), image
    across = counted
    # Rows that nest part of a step along need copies that land on the step.
    share = lattice.shift / lattice.across
    if share:
        whole = None
        for count in sorted(range(1, 4 * across + 8), key=lambda c: (abs(c - across), -c)):
            if abs(count * share - round(count * share)) <= 1e-6:
                whole = count
                break
        if whole is None:
            return ImageNudge(index + 1, "stepped", lays), image
        across = whole
    up = max(1, round(lattice.up / upward))
    # One copy's own width and height: upright, its width runs across the
    # wall; turned a quarter, up it.
    if quarter:
        width, height = lattice.up / up, lattice.across / across
    else:
        width, height = lattice.across / across, lattice.up / up
    was = (float(fit.width_mm), float(fit.height_mm))
    effect = image
    if (
        across != counted
        or abs(height - fit.height_mm) > _SAME_NUMBER * height
        or abs(width - fit.width_mm) > _SAME_NUMBER * width
    ):
        # Held as a copy whose width is a whole share of the step, at its
        # own height: the fit then lays it at exactly that size, whatever the
        # cell's width is read to.  It keeps its turn, square to the wall.
        if quarter:
            effect = replace(
                image,
                repeat_size_mode="manual",
                repeat_reference_width_ratio=width / lattice.across,
                height_mm=height,
                rotation_deg=90.0 if fit.n < 0 else -90.0,
            )
        else:
            effect = replace(
                image,
                repeat_size_mode="manual",
                repeat_reference_width_ratio=1.0 / across,
                height_mm=height,
                rotation_deg=0.0 if fit.m > 0 else 180.0,
            )
        check = fit_repeat(effect, lattice.across)
        if (abs(check.n), abs(check.m)) != ((across, 0) if quarter else (0, across)):
            return ImageNudge(index + 1, "turned", lays), image  # pragma: no cover - guarded above
    return (
        ImageNudge(
            index + 1,
            "repeat",
            lays,
            copies=(across, up),
            size_mm=(width, height),
            was_mm=was,
            quarter=quarter,
        ),
        effect,
    )


def _once_box(image: Any) -> tuple[float, float]:
    """The least box holding an Image laid once, as it lies on the wall:
    across and up, printed, turned and leaned as it is laid."""

    from clayline.image_relief import single_image_height_mm

    height = single_image_height_mm(image)
    turn = math.radians(image.rotation_deg)
    c, s = math.cos(turn), math.sin(turn)
    lean = math.tan(math.radians(image.skew_deg)) if image.skew_deg else 0.0
    across, up = [], []
    for u, v in ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0)):
        a, b = (u - 0.5) * image.width_mm, (v - 0.5) * height
        x, vertical = c * a - s * b, s * a + c * b
        across.append(x - lean * vertical)
        up.append(vertical)
    return max(across) - min(across), max(up) - min(up)


# ------------------------------------------------------------------ choices
#
# Each Weave and each Image has its own choice, and a tile may have settings
# of its own (requested 2026-12-09).  A tile's own settings are kept as the
# fields it changes, by Weave and Image number, named as a pattern's JSON
# names them, with ``lay`` for its own choice; so a tile keeps up with every
# change made to the wall that it has not made its own.

# What a weave owns, as its JSON names it: beside its settings, its wave and
# clay track, its name and its seed (clayline.weave_models.ExtraWeave).
WEAVE_PARTS = ("wave", "extrusion", "name", "seed")
# The most Weaves and Images a tile's own settings name.
_MOST_TERMS = 64


def weave_setting_keys() -> frozenset[str]:
    """The settings a weave owns, as its JSON names them: never the wall's."""

    from clayline import wave

    return frozenset(wave._EXTRA_WEAVE_SETTINGS_KEYS | wave._OPTIONAL_EXTRA_WEAVE_SETTINGS_KEYS)


def image_keys() -> frozenset[str]:
    """What an Image's JSON may hold."""

    from dataclasses import fields

    from clayline.image_relief import ImageEffect

    return frozenset(item.name for item in fields(ImageEffect)) - {"wall_cell", "wall_rhythm"}


def read_lays(sent: Any) -> tuple[str, ...]:
    """Each Weave's or Image's choice, as a job holds them; refused when unreadable."""

    if sent is None:
        return ()
    if not isinstance(sent, list | tuple) or len(sent) > _MOST_TERMS:
        raise ValueError("each choice is a list")
    if not all(isinstance(value, str) and value in LAYS for value in sent):
        raise ValueError("each choice is across or same")
    return tuple(sent)


def read_skips(sent: Any) -> tuple[str, ...]:
    """Each Weave's or Image's Skip layers and fades choice, as a job holds
    them; refused when unreadable."""

    if sent is None:
        return ()
    if not isinstance(sent, list | tuple) or len(sent) > _MOST_TERMS:
        raise ValueError("each choice is a list")
    if not all(isinstance(value, str) and value in SKIPS for value in sent):
        raise ValueError("each choice is tile or wall")
    return tuple(sent)


def any_wall(weaves: tuple[str, ...], images: tuple[str, ...]) -> bool:
    return "wall" in weaves or "wall" in images


def counts_layers(settings: Any) -> bool:
    """Whether a Weave or an Image counts layers at all: Skip layers or a fade on."""

    return bool(settings.layer_skip_enabled or settings.fade_in_layers or settings.fade_out_layers)


def mark_skips(pattern: Any, weaves: tuple[str, ...], images: tuple[str, ...]) -> Any:
    """A pattern with each Weave and Image whose Skip layers and fades count
    along the wall marked ``wall_rhythm`` (requested 2026-12-10), Weave 1
    first; a missing one counts on each tile.  Only one with Skip layers or a
    fade on is marked: a choice left over from before counts nothing.  The
    pattern itself where none is marked."""

    def along(choices: tuple[str, ...], index: int, settings: Any) -> bool:
        return index < len(choices) and choices[index] == "wall" and counts_layers(settings)

    if not any_wall(weaves, images):
        return pattern
    marked = pattern
    if along(weaves, 0, pattern.settings):
        marked = replace(marked, settings=replace(marked.settings, wall_rhythm=True))
    extras = tuple(
        replace(extra, wall_rhythm=True) if along(weaves, index, extra) else extra
        for index, extra in enumerate(pattern.extra_weaves, start=1)
    )
    if any(extra.wall_rhythm for extra in extras):
        marked = replace(marked, extra_weaves=extras)
    placed = tuple(
        replace(image, wall_rhythm=True) if along(images, index, image) else image
        for index, image in enumerate(pattern.images)
    )
    if any(image.wall_rhythm for image in placed):
        marked = replace(marked, images=placed)
    return marked


def read_tile_settings(sent: Any) -> dict[str, dict[str, list[dict[str, Any] | None]]] | None:
    """Each tile's own settings as a job holds them, checked, or None for none.

    Each tile's name holds ``weaves`` and ``images``: for each by number, null
    or the fields the tile changes.  Refused when they can't be read, so a
    tile never prints with settings that were never asked for.
    """

    if sent is None:
        return None
    if not isinstance(sent, dict) or len(sent) > 10_000:
        raise ValueError("a wall's tile settings are an object")
    weave_keys = weave_setting_keys() | set(WEAVE_PARTS) | {"lay", "local"}
    picture_keys = image_keys() | {"lay", "local"}
    found: dict[str, dict[str, list[dict[str, Any] | None]]] = {}
    for name, own in sent.items():
        if not isinstance(name, str) or not isinstance(own, dict):
            raise ValueError("a tile's own settings are an object by its name")
        if set(own) - {"weaves", "images"}:
            raise ValueError("a tile's own settings name Weaves and Images")
        kept: dict[str, list[dict[str, Any] | None]] = {}
        for part, allowed in (("weaves", weave_keys), ("images", picture_keys)):
            entries = own.get(part)
            if entries is None:
                continue
            if not isinstance(entries, list) or len(entries) > _MOST_TERMS:
                raise ValueError("a tile's own Weaves and Images are lists")
            changes: list[dict[str, Any] | None] = []
            for entry in entries:
                if entry is None or entry == {}:
                    changes.append(None)
                    continue
                if not isinstance(entry, dict) or set(entry) - allowed:
                    raise ValueError("a tile's own Weave or Image changes what it owns")
                if "lay" in entry and entry["lay"] not in LAYS:
                    raise ValueError("a tile's own choice is across or same")
                if "local" in entry and not isinstance(entry["local"], bool):
                    raise ValueError("a tile's local layer flag must be true or false")
                changes.append(dict(entry))
            while changes and changes[-1] is None:
                changes.pop()
            if changes:
                kept[part] = changes
        if kept:
            found[name] = kept
    return found or None


def apply_own(sent: dict[str, Any], own: Any) -> dict[str, Any]:
    """A wall's pattern, as its JSON holds it, with one tile's own changes made.

    ``sent`` is not changed. Only complete layers explicitly added on a tile
    may extend the stack. Stale edits to deleted wall layers are ignored.
    """

    import copy

    if not own:
        return sent
    pattern = copy.deepcopy(sent)
    keys = weave_setting_keys()
    extras = pattern.get("extra_weaves") or []
    for index, change in enumerate(own.get("weaves") or ()):
        if not change:
            continue
        if index == 0:
            top = pattern
        elif index - 1 < len(extras):
            top = extras[index - 1]
        elif change.get("local") and index == len(extras) + 1:
            top = {"settings": {}, "seed": None}
            extras.append(top)
            pattern["extra_weaves"] = extras
        else:
            continue
        settings = top.setdefault("settings", {})
        for key, value in change.items():
            if key not in WEAVE_PARTS and key not in keys:
                continue
            target = top if key in WEAVE_PARTS else settings
            if value is None and key in keys:
                target.pop(key, None)
            else:
                target[key] = copy.deepcopy(value)
        if index == 0:
            # A tile can be the first place a project uses either feature.
            version = pattern.get("version", 1)
            for number, prefix in ((3, "flow"), (2, "follow")):
                pair = (f"{prefix}_lobes", f"{prefix}_coves")
                if any(key in settings for key in pair):
                    version = max(number, version)
                if version >= number:
                    for key in pair:
                        settings.setdefault(key, 1.0)
            if version > 1:
                pattern["version"] = version
    images = pattern.get("images") or []
    for index, change in enumerate(own.get("images") or ()):
        if not change:
            continue
        if change.get("local") and index == len(images):
            images.append({})
            pattern["images"] = images
        if index >= len(images):
            continue
        for key, value in change.items():
            if key not in ("lay", "local"):
                images[index][key] = copy.deepcopy(value)
    return pattern


def own_lays(lays: tuple[str, ...], count: int, changes: Any) -> tuple[str, ...]:
    """Each of ``count`` Weaves or Images' choice, with a tile's own in place."""

    chosen = [lays[index] if index < len(lays) else "across" for index in range(count)]
    for index, change in enumerate(changes or ()):
        if change and index < count and change.get("lay") in LAYS:
            chosen[index] = change["lay"]
    return tuple(chosen)


def own_skips(skips: tuple[str, ...], count: int) -> list[str]:
    """Each of ``count`` Weaves or Images' Skip layers and fades choice."""

    return [skips[index] if index < len(skips) else "tile" for index in range(count)]


def any_same(weaves: tuple[str, ...], images: tuple[str, ...]) -> bool:
    return "same" in weaves or "same" in images


def split_laid(pattern: Any) -> tuple[Any, Any]:
    """A pattern's Weaves and Images laid across the wall, and those laid the
    same on every tile (marked ``wall_cell``), each as a pattern of its own with
    the others switched off: each part is measured in its own frame."""

    settings = pattern.settings

    def keep(marked: bool) -> Any:
        return replace(
            pattern,
            settings=replace(settings, wave_on=settings.wave_on and settings.wall_cell == marked),
            extra_weaves=tuple(
                replace(extra, wave_on=extra.wave_on and extra.wall_cell == marked)
                for extra in pattern.extra_weaves
            ),
            images=tuple(
                replace(image, enabled=image.enabled and image.wall_cell == marked)
                for image in pattern.images
            ),
        )

    return keep(False), keep(True)


def marks_any(pattern: Any) -> bool:
    """Whether any Weave or Image of a pattern is laid the same on every tile."""

    return (
        pattern.settings.wall_cell
        or any(extra.wall_cell for extra in pattern.extra_weaves)
        or any(image.wall_cell for image in pattern.images)
    )


@dataclass(frozen=True)
class TileLaid:
    """One tile's Weaves and Images as it prints them (requested 2026-12-09).

    ``asked`` is its pattern as its JSON holds it, the potter's numbers with
    the tile's own changes made and pressed to Stands out at most: what Mesh
    Mode is asked to print, with ``weaves`` and ``images``, each one's choice.
    ``pattern`` is that laid: pressed, nudged and marked.  ``cell_note`` is
    whether every Weave and Image that lays anything on it is the same on
    every tile, its Skip layers and fades counted on each tile, so its file's
    note holds its pattern cell and tiles of one size share a file.  ``own``
    is whether it has settings of its own.  ``key`` is what two tiles must
    share to print the same.
    """

    asked: dict[str, Any]
    pattern: Any
    laid: Laid | None
    weaves: tuple[str, ...]
    images: tuple[str, ...]
    cell_note: bool
    own: bool
    key: str


@dataclass(frozen=True)
class Laying:
    """How a wall lays its Weaves and Images, tile by tile (requested 2026-12-09).

    ``steps`` are the wall's two steps, or None where the tiles change size
    smoothly and nothing repeats.  ``sent`` is the wall's pattern as its JSON
    holds it, the potter's numbers; ``share`` what Stands out at most keeps of
    the Amplitudes; ``weaves`` and ``images`` the wall's own choices; ``own``
    each tile's own settings by name, only names on the wall.
    """

    steps: Lattice | None
    sent: dict[str, Any]
    share: float
    weaves: tuple[str, ...]
    images: tuple[str, ...]
    own: dict[str, Any]
    layer_mm: float
    wall_w: float
    wall_h: float
    # Each Weave's and Image's Skip layers and fades choice (SKIPS), the
    # wall's own: a tile has none of its own (requested 2026-12-10).
    weave_skips: tuple[str, ...] = ()
    image_skips: tuple[str, ...] = ()
    # Extra face depth, in printed mm, only on tiles whose own artwork needs
    # more room than the wall base provides. The shared back stays in place.
    lifts: dict[str, float] = field(default_factory=dict)
    front_reach: float = 0.0
    _seen: dict[str, TileLaid] = field(default_factory=dict, compare=False, repr=False)

    def wall(self) -> TileLaid:
        """The wall's own Weaves and Images, as every tile without its own lays them."""

        return self._laid(None)

    def of(self, name: str) -> TileLaid:
        """One tile's Weaves and Images, as it prints them."""

        return self._laid(self.own.get(str(name)))

    def _laid(self, own: Any) -> TileLaid:
        import hashlib
        import json

        key = json.dumps(own, sort_keys=True)
        found = self._seen.get(key)
        if found is not None:
            return found
        from clayline.wall_pattern import lays_anything, pressed
        from clayline.wave import pattern_to_json
        from clayline.webui.weave_payload import resolve_pattern

        asked = apply_own(self.sent, own)
        try:
            pattern = resolve_pattern({"pattern": asked})
        except ValueError:
            # Settings of its own that no longer read on this wall's pattern
            # are let go: the tile lays the wall's.
            if own is None:
                raise
            return self._laid(None)
        weaves = own_lays(self.weaves, 1 + len(pattern.extra_weaves), (own or {}).get("weaves"))
        images = own_lays(self.images, len(pattern.images), (own or {}).get("images"))
        pattern = pressed(pattern, self.share)
        if self.share != 1.0:
            asked = json.loads(pattern_to_json(pattern))
        laid = None
        if self.steps is not None and any_same(weaves, images):
            laid = nudge(pattern, self.steps, self.layer_mm, weaves, images)
            pattern = laid.pattern
        pattern = mark_skips(pattern, self.weave_skips, self.image_skips)
        # Only Weaves and Images that lay anything decide its frame.
        cell_note = self.steps is not None
        if cell_note:
            for view in pattern.weave_views():
                alone = replace(view, extra_weaves=(), images=())
                if alone.settings.wave_on and not alone.settings.wall_cell and lays_anything(alone):
                    cell_note = False
                    break
        if cell_note:
            base = replace(pattern, extra_weaves=(), images=())
            base = replace(base, settings=replace(base.settings, wave_on=False))
            for image in pattern.images:
                if (
                    image.enabled
                    and (not image.wall_cell or image.wall_rhythm)
                    and lays_anything(replace(base, images=(image,)))
                ):
                    cell_note = False
                    break
        if cell_note:
            # Skip layers and fades counted along the wall make every tile
            # its own (requested 2026-12-10): its note holds its place.
            for view in pattern.weave_views():
                alone = replace(view, extra_weaves=(), images=())
                if alone.settings.wave_on and alone.settings.wall_rhythm and lays_anything(alone):
                    cell_note = False
                    break
        marks = (
            [pattern.settings.wall_cell]
            + [extra.wall_cell for extra in pattern.extra_weaves]
            + [image.wall_cell for image in pattern.images]
            + [pattern.settings.wall_rhythm]
            + [extra.wall_rhythm for extra in pattern.extra_weaves]
            + [image.wall_rhythm for image in pattern.images]
        )
        # A digest, never the pattern itself: an Image's picture rides in its
        # JSON, and the save keeps a key for every tile it groups.
        printed = hashlib.sha256((pattern_to_json(pattern) + json.dumps(marks)).encode())
        tile = TileLaid(
            asked=asked,
            pattern=pattern,
            laid=laid,
            weaves=weaves,
            images=images,
            cell_note=cell_note,
            own=own is not None,
            key=printed.hexdigest(),
        )
        self._seen[key] = tile
        return tile

    def lay_request(self, name: str, left: float, bottom: float) -> dict[str, Any]:
        """What Mesh Mode is handed with a tile whose box's bottom-left corner
        is here, as ``wall_lay``: the wall's steps and size, the whole steps
        from its place to its cell, which of the two its file's note holds,
        and each Weave's and Image's choice for it."""

        tile = self.of(name)
        answer: dict[str, Any] = {
            "weaves": list(tile.weaves),
            "images": list(tile.images),
            "wall": [float(self.wall_w), float(self.wall_h)],
            "note": "cell" if tile.cell_note else "wall",
        }
        if any_wall(self.weave_skips, self.image_skips):
            # Each one's Skip layers and fades, counted along the wall or on
            # each tile (requested 2026-12-10).
            answer["skips"] = {
                "weaves": own_skips(self.weave_skips, len(tile.weaves)),
                "images": own_skips(self.image_skips, len(tile.images)),
            }
        if self.steps is not None:
            du, dv = noted_shift(self.steps, left, bottom)
            answer.update(self.steps.as_json())
            answer["moved"] = [float(du), float(dv)]
        return answer


def across_lay_request(plan: Any, sent: Any, left: float, bottom: float) -> dict[str, Any] | None:
    """What Mesh Mode is handed with a tile of a wall whose every Weave and
    Image is laid across the wall and no tile has settings of its own
    (requested 2026-12-09), so Mesh Mode can show each one's choice and lay
    one the same on every tile for this tile alone; or None where the wall
    has no steps (its tiles change size smoothly, or it has no whole tile).

    Such a wall's files hold each tile's place on the wall, so the note is
    always "wall", whatever the Weaves and Images lay.  The steps are worked
    out here, when a tile is opened, and never for the plan: every such wall
    is planned and saved exactly as before.
    """

    laying = plan.laying
    if (
        not isinstance(sent, dict)
        or plan.problems
        or (laying is not None and (any_same(laying.weaves, laying.images) or laying.own))
    ):
        # A wall laid tile by tile hands its tiles over from its plan.  One
        # laid as it is only to count Skip layers and fades along the wall
        # (requested 2026-12-10) is across the wall all the same.
        return None
    from clayline import relief_tiles

    if relief_tiles.is_smooth(plan.job):
        return None
    steps = plan.lay if plan.lay is not None else lattice_of(plan)
    if steps is None:
        return None
    extras = sent.get("extra_weaves")
    images = sent.get("images")
    du, dv = noted_shift(steps, left, bottom)
    weaves = 1 + (len(extras) if isinstance(extras, list) else 0)
    pictures = len(images) if isinstance(images, list) else 0
    answer: dict[str, Any] = {
        "weaves": ["across"] * weaves,
        "images": ["across"] * pictures,
        "wall": [float(plan.wall_w), float(plan.wall_h)],
        "note": "wall",
        **steps.as_json(),
        "moved": [float(du), float(dv)],
    }
    if laying is not None and any_wall(laying.weave_skips, laying.image_skips):
        answer["skips"] = {
            "weaves": own_skips(laying.weave_skips, weaves),
            "images": own_skips(laying.image_skips, pictures),
        }
    return answer


def laying_of(plan: Any, sent: dict[str, Any] | None) -> Laying | None:
    """How a planned wall lays the pattern sent with it, or None where every
    Weave and Image is across the wall and no tile has settings of its own:
    then every tile is laid as it always was."""

    if sent is None:
        return None
    job = plan.job
    own = job.tile_settings or {}
    if (
        not any_same(job.weave_lays, job.image_lays)
        and not own
        and not any_wall(job.weave_skips, job.image_skips)
    ):
        return None
    names = {tile.name for tile in _wall_tiles(plan)}
    return Laying(
        steps=plan.lay,
        sent=sent,
        share=float(job.pressed),
        weaves=tuple(job.weave_lays),
        images=tuple(job.image_lays),
        own={name: value for name, value in own.items() if name in names},
        layer_mm=float(job.layer_mm),
        wall_w=float(plan.wall_w),
        wall_h=float(plan.wall_h),
        weave_skips=tuple(job.weave_skips),
        image_skips=tuple(job.image_skips),
    )


def _wall_tiles(plan: Any) -> list[Any]:
    from clayline import relief_tiles

    return relief_tiles.wall_tiles(plan)


def add_cells(sliced: Any, lay: Any) -> Any:
    """A seated wall tile with each ring's face read in its pattern cell too,
    from what Mesh Mode is handed with it (``wall_lay``, requested 2026-12-09).

    A file whose note holds its cell has its faces read there already: those
    are the cells, and the faces are moved back by its whole steps onto the
    wall, for any Weave or Image laid across it.  Any other file's faces are
    at their place on the wall, and the cells are moved by its whole steps.
    Without the wall's steps nothing repeats: the faces stay as they are.
    """

    from clayline.weave_models import WallFace

    if not isinstance(lay, dict) or "across" not in lay:
        return sliced
    steps = Lattice.from_json(lay)
    moved = lay.get("moved")
    wall = lay.get("wall")
    if not (
        isinstance(moved, list)
        and len(moved) == 2
        and isinstance(wall, list)
        and len(wall) == 2
        and all(isinstance(v, int | float) and not isinstance(v, bool) for v in (*moved, *wall))
    ):
        raise ValueError("a wall tile is handed its whole steps and its wall")
    du, dv = float(moved[0]), float(moved[1])
    in_cell = lay.get("note") == "cell"

    def shifted(face: WallFace, by_u: float, by_v: float, size: tuple[float, float]) -> WallFace:
        layer = face.layer_mm or sliced.layer_height
        each = face.across_each_mm
        return replace(
            face,
            along_mm=face.along_mm + by_v,
            across_mm=face.across_mm + by_u,
            layer_offset=face.layer_offset + by_u / layer,
            across_each_mm=None if each is None else each + by_u,
            layer_offset_each=(
                None if face.layer_offset_each is None else face.layer_offset_each + by_u / layer
            ),
            wall_w=size[0],
            wall_h=size[1],
            cell=None,
        )

    # Each size as a file's note writes it, so the frame made here is the one
    # the other file's note holds (found 2026-12-09).
    from clayline.wall_pattern import _number

    whole_size = (float(_number(float(wall[0]))), float(_number(float(wall[1]))))
    cell_size = (float(_number(steps.across)), float(_number(steps.up)))
    layers = []
    for layer in sliced.layers:
        rings = []
        for ring in layer.rings:
            face = ring.wall
            if face is None:
                rings.append(ring)
                continue
            if in_cell:
                whole = shifted(face, du, dv, whole_size)
                rings.append(replace(ring, wall=replace(whole, cell=face)))
            else:
                cell = shifted(face, -du, -dv, cell_size)
                rings.append(replace(ring, wall=replace(face, cell=cell)))
        layers.append(replace(layer, rings=tuple(rings)))
    return replace(sliced, layers=tuple(layers))


# ------------------------------------------------------------------ frames


def cell_frame(
    lattice: Lattice,
    left: float,
    bottom: float,
    corner: tuple[float, float] | None = None,
) -> tuple[float, float, float, float]:
    """A tile's pattern cell: its place moved by whole steps into the wall's
    bottom-left cell, and the cell's size, as (left, bottom, wall_w, wall_h),
    printed millimetres.

    ``left`` and ``bottom`` are the tile's place on the wall as it hangs: its
    box's bottom-left corner, or for a piece at its own angle the corner it
    is built from, whose box corner is then ``corner``.  Rotate turns about
    the cell's middle, an Image laid once sits at its Position in it, and a
    repeated Image fits whole copies across it.  A part tile keeps its place
    in the whole tile it was cut from.
    """

    if corner is None:
        placed_u, placed_v = frame_place(lattice, left, bottom)
    else:
        du, dv = tile_shift(lattice, *corner)
        placed_u, placed_v = left - du, bottom - dv
    return placed_u, placed_v, lattice.across, lattice.up


def pattern_frame(
    plan: Any,
    name: str,
    left: float,
    bottom: float,
    corner: tuple[float, float] | None = None,
) -> tuple[float, float, float, float]:
    """The frame a tile's file's note holds: its pattern cell
    (:func:`cell_frame`) when every Weave and Image that lays anything on it
    is the same on every tile, so whole tiles of one size are the same file;
    its place on the whole wall otherwise, as always."""

    laying = getattr(plan, "laying", None)
    if laying is not None and plan.lay is not None and laying.of(name).cell_note:
        return cell_frame(plan.lay, left, bottom, corner)
    return left, bottom, plan.wall_w, plan.wall_h


def frame_wall(plan: Any) -> tuple[float, float]:
    """The size of a wall's pattern cell, or the whole wall where nothing repeats."""

    lay = plan.lay
    return (plan.wall_w, plan.wall_h) if lay is None else (lay.across, lay.up)


def piece_shift(plan: Any, tile: Any) -> tuple[float, float]:
    """How far a tile's places move into its pattern cell: nothing where
    nothing repeats, whole steps otherwise."""

    if plan.lay is None:
        return 0.0, 0.0
    left, bottom, _width, _height = tile.box
    return tile_shift(plan.lay, left, bottom)


def read_region(plan: Any) -> tuple[float, float, float, float]:
    """Where a wall's tiles lie in their pattern cells, all of them together:
    across from, across to, up from, up to, printed millimetres.  The depth
    the Weaves and Images laid the same on every tile need is measured there
    (requested 2026-12-08)."""

    lay = plan.lay
    if plan.tiles:
        boxes = [tile.box for tile in plan.tiles]
    else:
        boxes = [
            (plan.tile_left(column), plan.tile_bottom(row), plan.tile_w, plan.tile_h)
            for row in range(plan.job.rows)
            for column in range(plan.job.columns)
        ]
    a0 = u0 = math.inf
    a1 = u1 = -math.inf
    seen: set[tuple[float, float, float, float]] = set()
    for left, bottom, width, height in boxes:
        u, v = frame_place(lay, left, bottom)
        key = (u, v, round(width, 6), round(height, 6))
        if key in seen:
            continue
        seen.add(key)
        a0, a1 = min(a0, u), max(a1, u + width)
        u0, u1 = min(u0, v), max(u1, v + height)
    return a0, a1, u0, u1


def tile_patterns(plan: Any, names: list[str], pattern: Any) -> list[Any] | None:
    """Each named tile's Weaves and Images as it prints them, for the
    picture, the 3D view and the clay count, or None where every tile lays
    ``pattern`` itself (requested 2026-12-09)."""

    laying = getattr(plan, "laying", None)
    if laying is None:
        return None
    return [laying.of(name).pattern for name in names]


# ------------------------------------------------------------------ groups


def letter(index: int) -> str:
    """A group's letter, counted from 0: A to Z, then AA, AB and on."""

    letters = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(ord("A") + rest) + letters
    return letters


def group_label(index: int, count: int) -> str:
    """What a group's shared files are named after the wall's stem: "A-print-12"."""

    return f"{letter(index)}-print-{count}"


_NAME_LINES = (b"# Clayline wall tile ", b"o tile-")


def model_key(content: bytes, file_type: str) -> bytes:
    """What two tiles' files must share to be one print file: every byte but
    the lines naming the tile.  An STL names no tile: its heading is the note."""

    import hashlib

    if file_type == "obj":
        lines = content.split(b"\n")
        content = b"\n".join(line for line in lines if not line.startswith(_NAME_LINES))
    return hashlib.sha256(content).digest()


def renamed(content: bytes, file_type: str, name: str) -> bytes:
    """A tile's file with its name lines saying ``name`` instead."""

    if file_type != "obj":
        return content
    lines = content.split(b"\n")
    for index, line in enumerate(lines):
        if line.startswith(_NAME_LINES[0]):
            _head, _old, title = line.partition(b" of ")
            lines[index] = _NAME_LINES[0] + name.encode("utf-8") + b" of " + title
        elif line.startswith(_NAME_LINES[1]):
            lines[index] = _NAME_LINES[1] + name.encode("utf-8")
    return b"\n".join(lines)


class TileNotDrawn(Exception):
    """A tile that could not be drawn while a wall laid the same on every tile
    was written; ``tile`` is its name, for the line that says so."""

    def __init__(self, tile: str) -> None:
        super().__init__(tile)
        self.tile = tile


def write_groups(
    plan: Any,
    target: Any,
    places: list[tuple[int, int]],
    *,
    file_type: str,
    progress: Any = None,
    print_file: Any = None,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, float]], list[dict[str, Any]]]:
    """Write a wall's tiles laid the same on every tile, one file for each
    group of tiles that are the same (requested 2026-12-08).

    Tiles are grouped by their built file, every byte but its name, and the
    Weaves and Images laid on them (requested 2026-12-09): so only tiles that
    would print the same, on the same edge, at the same depth, with the same
    inside and the same pattern, share one.  Each group's file and print file are
    written once, named for its letter in the order its first tile comes and
    how many tiles it prints: "<stem>-A-print-12.obj" and ".gcode".  A tile
    alone in its group keeps its own name and carries no letter.
    ``print_file`` is asked once for each group, with ``tiles=`` the names it
    prints, ``pattern=`` the Weaves and Images it prints with as their JSON
    holds them and ``wall_lay=`` what Mesh Mode is handed with its tile
    (:meth:`Laying.lay_request`).

    Answers with every tile (as :func:`clayline.relief_tiles.export_tiles`
    lists them, with its group's letter and count), each tile's print file's
    figures by name, a group's on each of its tiles, and the groups in order.
    """

    from pathlib import Path

    from clayline import relief_tiles as rt

    target = Path(target)
    stem = rt.file_stem(plan)
    title = plan.relief.name
    total = len(places)
    laying = plan.laying
    found: dict[bytes, dict[str, Any]] = {}
    order: list[bytes] = []
    members: list[tuple[bytes, rt.TileMesh]] = []
    boxes = {tile.name: tile.box for tile in rt.wall_tiles(plan)}
    for row, column in places:
        try:
            tile = rt.build_tile(plan, row, column)
        except Exception as exc:
            # Every tile is drawn before any is printed, so the save names
            # the tile itself rather than counting tiles done.
            raise TileNotDrawn(plan.tile_name(row, column)) from exc
        if file_type == "obj":
            content = rt.obj_text(tile, title=title).encode("utf-8")
        else:
            content = rt.stl_bytes(tile, title=title)
        key = model_key(content, file_type)
        laid = None if laying is None else laying.of(tile.name)
        if laid is not None:
            key += laid.key.encode("utf-8")
        if key not in found:
            path = target / f"{stem}-{tile.name}.{file_type}"
            path.write_bytes(content)
            found[key] = {"first": tile.name, "path": path, "tiles": [], "laid": laid}
            order.append(key)
        found[key]["tiles"].append(tile.name)
        # Only what the list of tiles keeps: the mesh itself is let go of.
        members.append((key, replace(tile, vertices=tile.vertices[:0], faces=tile.faces[:0])))
        if progress is not None:
            # Nothing is printed yet; a stop asked for is heard all the same.
            progress(0, total)
    groups: list[dict[str, Any]] = []
    figures: dict[str, dict[str, float]] = {}
    by_key: dict[bytes, dict[str, Any]] = {}
    done = 0
    shared_count = 0
    for key in order:
        group = found[key]
        names = group["tiles"]
        path = group["path"]
        content = path.read_bytes()
        mark = None
        if len(names) > 1:
            # Only files shared by tiles carry a letter, so the letters on
            # the map run A, B, C with none missing.
            mark = letter(shared_count)
            label = group_label(shared_count, len(names))
            shared_count += 1
            content = renamed(content, file_type, label)
            shared = target / f"{stem}-{label}.{file_type}"
            shared.write_bytes(content)
            path.unlink()
            path = shared
        else:
            label = names[0]
        printed, warnings, stats = None, 0, None
        if print_file is not None:
            stand_in = rt.TileMesh(
                row=0,
                column=0,
                name=label,
                vertices=np.empty((0, 3)),
                faces=np.empty((0, 3), dtype=np.int64),
                facts={},
            )
            laid = group["laid"]
            more: dict[str, Any] = {}
            if laid is not None:
                left, bottom, _width, _height = boxes[group["first"]]
                more = {
                    "pattern": laid.asked,
                    "wall_lay": laying.lay_request(group["first"], left, bottom),
                }
            made = print_file(stand_in, path.name, content, tiles=list(names), **more)
            if made is not None:
                printed = f"{path.stem}.gcode"
                (target / printed).write_bytes(made[0])
                warnings = int(made[1])
                stats = rt.print_stats(made[0])
        if stats is not None:
            for name in names:
                figures[name] = stats
        record = {
            "letter": mark,
            "count": len(names),
            "tiles": list(names),
            "file": path.name,
            "print_file": printed,
            "print_warnings": warnings,
        }
        groups.append(record)
        by_key[key] = record
        done += len(names)
        if progress is not None:
            progress(done, total)
    written = []
    for (key, tile), (row, column) in zip(members, places, strict=True):
        record = by_key[key]
        written.append(
            {
                "name": tile.name,
                "row": row,
                "column": column,
                "file": record["file"],
                "print_file": record["print_file"],
                "print_warnings": record["print_warnings"],
                "group": record["letter"],
                "copies": record["count"],
                **tile.facts,
            }
        )
    return written, figures, groups


def predicted_groups(plan: Any) -> list[list[str]]:
    """The tiles that will share a file, worked out from the plan before any
    tile is built (requested 2026-12-08): each group's tile names, in the
    order their first tiles come.  The save groups tiles by their built files
    and confirms it.

    Tiles go together when they stand on the same edge at the same angle, are
    the same outline, sit at the same place in their frames, hang on rails at
    the same height up them, carry the same relief, and lay the same Weaves
    and Images (requested 2026-12-09).  A tile whose note holds its place on
    the wall shares with no other: that place is its own.
    """

    from clayline import relief_tiles as rt

    lay = plan.lay
    laying = plan.laying
    heights = np.asarray(plan.heights)
    flat = heights.size == 0 or float(np.ptp(heights)) == 0.0
    rows, columns = heights.shape if heights.ndim == 2 else (0, 0)

    def relief_of(left: float, bottom: float, width: float, height: float) -> bytes:
        if flat or not rows or not columns:
            return b""
        x0 = max(0, math.floor(left / plan.wall_w * columns))
        x1 = min(columns, math.ceil((left + width) / plan.wall_w * columns))
        top = plan.wall_h - bottom - height
        y0 = max(0, math.floor(top / plan.wall_h * rows))
        y1 = min(rows, math.ceil((top + height) / plan.wall_h * rows))
        return heights[y0:y1, x0:x1].tobytes() + bytes(f"{x1 - x0}x{y1 - y0}", "ascii")

    def seat(row: int) -> float | None:
        if plan.row_seats and row < len(plan.row_seats) and plan.row_seats[row] is not None:
            return round(float(plan.row_seats[row]), 4)
        return None

    found: dict[tuple, list[str]] = {}
    for tile in rt.wall_tiles(plan):
        left, bottom, width, height = tile.box
        laid = None if laying is None else laying.of(tile.name)
        if lay is not None and laid is not None and laid.cell_note:
            u, v = frame_place(lay, left, bottom)
        else:
            u, v = left, bottom
        key = (
            None if laid is None else laid.key,
            tile.edge,
            None if tile.angle is None else round(float(tile.angle), 4),
            bool(tile.part),
            tile.cut_from is None,
            _outline_key(tile.outline, left, bottom),
            round(u, 4),
            round(v, 4),
            seat(tile.row),
            tile.rail_shift,
            tile.edge_channel,
            relief_of(left, bottom, width, height),
        )
        found.setdefault(key, []).append(tile.name)
    return list(found.values())


# ------------------------------------------------------------------ words


SMOOTH_LINE = (
    "Smoothly makes every tile its own size, so the pattern can't repeat tile by tile. "
    "All the same or In steps under Tile sizes brings it back."
)
# A twirled weave on rows set along by part of a tile (requested 2026-12-10):
# its turn bends across the wall, so it can't meet the row above tile by tile.
TWIRLED_WEAVE = (
    "On rows set this far along, a weave with Twirl can't repeat tile by tile, so it runs "
    "across the wall. Twirl at Off brings it back."
)
TURNED_CURVES = (
    "At this angle, Twirl would leave mismatched ridges at the joints. "
    "The weave runs across the wall."
)
TURNED_SWELL = "The rotated Swell would change depth at the joints. The weave runs across the wall."
STRETCHED_WEAVE = (
    "Stretch and this rotation would leave mismatched ridges at the joints. "
    "The weave runs across the wall."
)
FADING_WEAVE = (
    "This Swell ends at a different depth than it starts. "
    "The weave runs across the wall so the depth stays continuous."
)
SHIFTED_SWELL = (
    "The rows shift this Swell by part of a repeat. "
    "The weave runs across the wall so the depth stays continuous."
)
RELIEF_LINE = "Your relief makes every tile different, so each still has its own print file."
ONCE_LINE = "It is laid once on each tile, so it doesn't run across the joints."
ONCE_SPILLS_LINE = "It is laid once on each tile, and only part of it fits on a tile."


def _mm(value: float) -> str:
    return f"{value:.1f} mm"


def _deg(value: float) -> str:
    text = f"{value:.1f}"
    return "0" if text in ("0.0", "-0.0") else text.removesuffix(".0")


def _runs(nudged: WeaveNudge) -> str:
    angle = nudged.ridge_deg
    if abs(abs(angle) - 90.0) < 0.05:
        way = "runs straight up"
    elif abs(angle) < 0.05:
        way = "runs level"
    else:
        way = f"runs at {_deg(angle)}°"
    return f"Weave {nudged.weave} now {way}, its waves {_mm(nudged.spacing_mm)} apart."


def _as(numbers: tuple[float, float, float]) -> str:
    wavelength, rotate, twist = numbers
    said = f"{_mm(wavelength)} at {_deg(rotate)}°"
    if twist:
        said += f", Twist {twist:.4g}"
    return said


def _tail(along: bool = False) -> str:
    if along:
        # Counted along the wall (requested 2026-12-10), the bands differ
        # from tile to tile.
        return (
            "It repeats every tile and the gap beside it, but its Skip layers and fades run "
            "along the wall, so every tile comes out different and has its own print file. "
            "Your own numbers stay in the boxes."
        )
    return (
        "It repeats every tile and the gap beside it, so whole tiles of one size come out the "
        "same and share one print file. The fades and Skip layers start again on every tile. "
        "Your own numbers stay in the boxes."
    )


def weave_words(
    nudged: WeaveNudge | None, choice: str, smooth: bool, along: bool = False
) -> tuple[str, str, str | None]:
    """The short line beside one Weave's choice, its tooltip, and why it
    can't be the same on every tile, or None (requested 2026-12-08; each its
    own choice, 2026-12-09).  Nothing beside one laid across the wall.
    ``along`` is whether its Skip layers and fades run along the wall
    (requested 2026-12-10)."""

    if choice != "same":
        return "", "", None
    if smooth:
        return SMOOTH_LINE, "", SMOOTH_LINE
    if nudged is None or not nudged.lays:
        return "", "", None
    if not nudged.same:
        reason = nudged.refusal or TWIRLED_WEAVE
        return reason, "", reason
    if not nudged.moved:
        return "It meets at the joints as it is.", _tail(along), None
    title = f"{_as(nudged.was)} as set, {_as(nudged.now)} on each tile."
    if nudged.other is not None:
        title += f" {_as(nudged.other)} is almost as near."
    return "Nudged to meet at the joints. " + _runs(nudged), title + " " + _tail(along), None


def image_words(
    nudged: ImageNudge | None, choice: str, smooth: bool, along: bool = False
) -> tuple[str, str, str | None]:
    """The short line beside one Image's choice, its tooltip, and why it
    can't be the same on every tile, or None (requested 2026-12-08; each its
    own choice, 2026-12-09).  An Image that can't is laid across the wall
    alone, the others keeping their own choices."""

    if choice != "same":
        return "", "", None
    if smooth:
        return SMOOTH_LINE, "", SMOOTH_LINE
    if nudged is None or not nudged.lays:
        return "", "", None
    if nudged.kind == "turned":
        return TURNED_IMAGE, "", TURNED_IMAGE
    if nudged.kind == "stepped":
        return STEPPED_IMAGE, "", STEPPED_IMAGE
    if nudged.kind == "once":
        if nudged.spills:
            wide, tall = nudged.box_mm or (0.0, 0.0)
            return (
                ONCE_SPILLS_LINE,
                f"It is {_mm(wide)} wide and {_mm(tall)} tall on the wall, and each tile reads "
                "it within one tile and the gap beside it, so each carries the part of it that "
                "falls there. Make it smaller to see it whole on every tile, or lay it Across "
                "the wall.",
                None,
            )
        return ONCE_LINE, _tail(along), None
    across, up = nudged.copies or (1, 1)
    width, height = nudged.size_mm or (0.0, 0.0)
    resized = (
        nudged.was_mm is not None
        and nudged.size_mm is not None
        and any(abs(a - b) > 1e-6 for a, b in zip(nudged.was_mm, nudged.size_mm, strict=True))
    )
    turned = " before it is turned" if nudged.quarter else ""
    title = (
        f"{across} across and {up} up each tile, each copy {_mm(width)} wide and "
        f"{_mm(height)} tall{turned}. " + _tail(along)
    )
    if not resized:
        return "It meets at the joints as it is.", title, None
    # How tall a copy stands on the wall: turned a quarter, its width.
    tall = _mm(width if nudged.quarter else height)
    return f"Nudged to meet at the joints. Its copies are now {tall} tall.", title, None


def files_line(groups: list[list[str]], relief: bool) -> str:
    """How many print files the wall's tiles take, before any save."""

    tiles = sum(len(group) for group in groups)
    if len(groups) == 1:
        return f"{tiles} tiles from 1 print file" if tiles != 1 else "1 tile from 1 print file"
    shared = [len(group) for group in groups if len(group) > 1]
    alone = len(groups) - len(shared)
    if not shared and relief:
        return RELIEF_LINE
    said = [f"print {count}" for count in shared]
    if alone:
        said.append(f"{alone} for one tile each" if alone > 1 else "1 for one tile")
    if len(said) > 1 and alone:
        said[-1] = "and " + said[-1]
    return f"{len(groups)} print files: " + ", ".join(said)
