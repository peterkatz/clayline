"""Frozen contracts for Weave-mode mesh slicing and later modulation stages.

The existing SVG contracts in :mod:`clayline.models` remain untouched.  Large
geometry payloads use read-only NumPy arrays: copying a 500k-triangle mesh into
Python tuples would violate the Weave memory budget, while write-protected arrays
keep the public values immutable in normal use.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray

from clayline.models import Bounds, Point, Severity

if TYPE_CHECKING:
    from clayline.image_relief import ImageEffect

FloatArray = NDArray[np.float64]
IntArray = NDArray[np.int64]


class UpAxis(StrEnum):
    """Source-mesh vertical axis before placement."""

    Z = "z"
    Y = "y"


# How a slice reads the form's top (2026-10-02, Pete: "print objects with
# tops").  Nearest puts one more layer on when half a layer or more of form
# stands above the last plane; below keeps only the planes under the top, as
# 0.5.1 and earlier did, and is what their saved print files restore with.
TOP_LAYER_NEAREST = "nearest"
TOP_LAYER_BELOW = "below"
TOP_LAYER_RULES = (TOP_LAYER_NEAREST, TOP_LAYER_BELOW)

# What a slice does with the hollows inside a form (2026-10-03, Pete: "can we
# have a setting that ignores internal hollows? ... just treat the outer
# envelope as the skin").  Keep prints every wall the model has, inner ones
# too; ignore prints only each piece's outside, and the interior chosen for
# the piece fills straight across where the hollows were.
HOLLOWS_KEEP = "keep"
HOLLOWS_IGNORE = "ignore"
HOLLOWS_RULES = (HOLLOWS_KEEP, HOLLOWS_IGNORE)
# How far the nozzle sticks out below the first wider part, when the potter
# has not measured it (no maker publishes the length; 2026-10-06 research).
DEFAULT_NOZZLE_CLEARANCE_MM = 10.0
NOZZLE_CLEARANCE_MIN_MM = 3.0
NOZZLE_CLEARANCE_MAX_MM = 100.0
# Up to three weaves on one wall (2026-10-18, Pete: "at most I'd only want to
# apply three weaves to any object"): the pattern's own, and at most two more.
MAX_EXTRA_WEAVES = 2
TOO_MANY_EXTRA_WEAVES = "A pattern can carry at most two extra weaves (three in all)."


class SeamPolicy(StrEnum):
    """Artist-facing wall seam policy frozen for the Stage-B engine."""

    CHAINED = "chained"
    SCATTER = "scatter"
    PINNED = "pinned"


class FormWarningCode(StrEnum):
    """Weave-specific warning taxonomy with layer/ring provenance."""

    OPEN_RING = "open_ring"
    THIN_RING = "thin_ring"
    CONE_TIP = "cone_tip"
    OUT_OF_BED = "out_of_bed"
    OVERHANG = "overhang"
    PINCH = "pinch"
    ISLAND_CHANGE = "island_change"
    # The lead-in ring was pulled in, laid with fewer laps, or left out
    # (clayline.lead_in): the job prints, and this says what became of it.
    LEAD_IN_RING = "lead_in_ring"
    # 2026-07-18 (Pete chased a moiré at 0.05 mm wavelength): the wave can be
    # requested finer than the sampling can draw or the bead can show; the
    # app must say so instead of previewing an interference pattern silently.
    WAVE_UNDERSAMPLED = "wave_undersampled"
    WAVE_FINER_THAN_BEAD = "wave_finer_than_bead"
    TOP_FOLLOW_LIMIT = "top_follow_limit"
    TOP_FOLLOW_EXPERIMENTAL = "top_follow_experimental"
    # 2026-09-17 (Pete's tumbler was refused by a limit its own rounding
    # crossed): when the finished file still reads a hair over the climb
    # limit, the rim relief is eased and the path rebuilt rather than the job
    # refused. The artist is told, because the shape did change.
    TOP_FOLLOW_EASED = "top_follow_eased"
    # 2026-11-13 (Pete's saw vase would not export with strict curtains): a
    # curtain that cannot be carried higher ends where it is, and says so. The
    # print file is never refused over it.
    # The page heads a warning with its code, so the code reads as a heading.
    SUPPORT_STOPPED = "curtain_stops_short"
    # 2026-07-19 (Pete's Dripper1.stl): a form whose bottom tip slices smaller
    # than the bead has no printable ring on its first layer(s); printing
    # starts at the first real ring, rebased to the bed, and says so.
    START_REBASED = "start_rebased"
    # 2026-08-02 (interiors): infill ribs only stack into continuous walls when
    # each layer lands on the one below. Taper, twist, or wave phase can walk
    # them sideways, and a ramp step can ask a bead to bridge open air — both
    # are honest warnings, not refusals, because the wall's own slope rules
    # already governed whether the form is printable at all.
    INFILL_DRIFT = "infill_drift"
    INFILL_RAMP_BRIDGE = "infill_ramp_bridge"
    # 2026-08-02 (interiors, second pass): two more things a sparse interior has
    # to say out loud. A rib that never lands is not a rib that drifted, so a
    # skipped island gets its own code instead of riding INFILL_DRIFT. And base
    # plus cap can between them claim every layer of the form, which prints the
    # solid mass the artist chose ribs to avoid — silence there is the worst
    # answer of the three.
    INFILL_UNRIBBED_ISLAND = "infill_unribbed_island"
    INFILL_NO_RIBS = "infill_no_ribs"
    # 2026-08-02 (Pete's half2.obj steel-drum half): one island's refusal used
    # to refuse the whole print — layer 1's 30 mm2 fingertip on
    # handStand_ex3.obj held 58%-fillable form at 0% printable. An island the
    # fill cannot take now prints as wall alone and says so, banded by layer.
    # Named without "infill" because SOLID interiors skip the same way; a rib
    # the lattice missed keeps INFILL_UNRIBBED_ISLAND, its spacing-fixable code.
    INTERIOR_UNFILLED_ISLAND = "interior_unfilled_island"
    # 2026-08-02 (Pete, watching a real job's toolpath): a rib welds to its wall
    # by riding the region's inset boundary to the seam, so the seam has to be
    # where the ribs end. A scattered or pinned seam is the artist's own choice
    # and is not overridden — but the rib then cannot reach it without laying a
    # second wall along the way, so the layer lifts twice and a paste extruder
    # oozes at the extra stop. Said out loud rather than decided silently.
    INTERIOR_UNWELDED_SEAM = "interior_unwelded_seam"
    # 2026-08-03 (Pete's two-island bottom): a bottom skin joins its own wall by
    # a straight bead out from the last stroke, and until now nothing proved
    # that bead stayed in the clay — one measured job laid 51.5 mm of it across
    # the open bed between two separate lumps. The bottom now proves that step
    # against its own material region and lifts instead when it cannot. Its own
    # code, not INTERIOR_UNWELDED_SEAM: a floor meeting its wall is different
    # clay, a different cause and a different fix than a rib that cannot reach
    # a seam on a sparse lattice.
    BOTTOM_UNWELDED_WALL = "bottom_unwelded_wall"
    # 2026-11-11 (Pete asked, 2026-11-10, that no floor be laid outside the
    # wall it sits in): every floor is now filled inside its own wall as laid,
    # so it follows the weave in and out.  Where a wall line makes no clean
    # area to fill, that one layer keeps the outline it always had, and says
    # so.
    BOTTOM_ON_OUTLINE = "bottom_on_outline"
    # A base that would be laid taking turns, kept one layer at a
    # time by something it cannot lay over: said once, so the potter knows why
    # the base is not one line.
    BOTTOM_LAYER_BY_LAYER = "bottom_layer_by_layer"
    # 2026-08-04 (Pete's half1.obj steel-drum half): the continuous thread used
    # to decline in silence.  One layer it could not open handed the WHOLE form
    # back to the travelling route — 140 non-deposit moves over 47 layers — and
    # nothing anywhere said so; the potter read a travel count and no cause.
    # A layer the thread cannot open now breaks the thread at that layer only,
    # and says which layer, which gate, and by how much.
    INTERIOR_THREAD_BROKEN = "interior_thread_broken"
    # 2026-10-02 (Pete, printing forms with tops): a wall that steps inward
    # over a ribbed layer lands across the gaps between the ribs, not on clay.
    # Said out loud per band like INFILL_DRIFT, and measured on the route the
    # emitter actually took, because the welds below are clay it can land on.
    WALL_OVER_RIBS = "wall_over_ribs"
    PIECES_APART = "pieces_apart"
    # 2026-10-18 (multi-weave plan §2): an extra weave's clay track adds to the
    # wall's own clay, and two thinning tracks could ask for less than none.
    # The total is held inside a quarter to three times a plain coil, and the
    # potter is told which weave and which layers, because the clay changed.
    EXTRA_WEAVE_CLAY_HELD = "extra_weave_clay_held"


@dataclass(frozen=True, slots=True)
class RingProvenance:
    """Stable address of one sliced contour."""

    layer_index: int
    island_index: int

    def __post_init__(self) -> None:
        if self.layer_index < 0 or self.island_index < 0:
            raise ValueError("ring provenance indices cannot be negative")


@dataclass(frozen=True, slots=True)
class LayerSpan:
    """Inclusive layer span used by construction facts and warnings."""

    first_layer: int
    last_layer: int

    def __post_init__(self) -> None:
        if self.first_layer < 0 or self.last_layer < self.first_layer:
            raise ValueError("layer span must be non-negative and ordered")


@dataclass(frozen=True, slots=True)
class FormWarning:
    """One honest Weave warning with mesh-slice provenance."""

    code: FormWarningCode
    severity: Severity
    message: str
    ring: RingProvenance | None = None
    layer_span: LayerSpan | None = None
    point: Point | None = None

    def __post_init__(self) -> None:
        if not self.message.strip():
            raise ValueError("warning message cannot be blank")


@dataclass(frozen=True, slots=True)
class MeshHonesty:
    """Neutral mesh facts which are never cleaned up for presentation."""

    source_format: str
    assumed_units: str
    vertex_count_before_weld: int
    vertex_count: int
    duplicate_vertices_welded: int
    triangle_count: int
    watertight: bool
    hole_count: int

    def __post_init__(self) -> None:
        counts = (
            self.vertex_count_before_weld,
            self.vertex_count,
            self.duplicate_vertices_welded,
            self.triangle_count,
            self.hole_count,
        )
        if any(value < 0 for value in counts):
            raise ValueError("mesh honesty counts cannot be negative")
        if self.vertex_count > self.vertex_count_before_weld:
            raise ValueError("welding cannot increase the vertex count")
        if self.duplicate_vertices_welded != (self.vertex_count_before_weld - self.vertex_count):
            raise ValueError("duplicate weld count must match the vertex-count change")


@dataclass(frozen=True, slots=True)
class MeshForm:
    """Placed, millimetre-native triangle mesh ready for Stage-A slicing."""

    id: str
    source_path: Path
    vertices: FloatArray = field(repr=False, compare=False)
    faces: IntArray = field(repr=False, compare=False)
    bounds: Bounds
    honesty: MeshHonesty
    up_axis: UpAxis
    scale: float
    placement_offset: Point
    profile_name: str
    work_bounds: Bounds
    rotation_deg: float = 0.0
    rotation_x_deg: float = 0.0
    rotation_y_deg: float = 0.0
    warnings: tuple[FormWarning, ...] = ()
    source_sha256: str = ""
    # Bed-axis stretch factors (width, depth, height), 1.0 = none.
    scale_x: float = 1.0
    scale_y: float = 1.0
    scale_z: float = 1.0
    # Which of the file's objects each face came from, by its place in the
    # file, when the file has more than one; ``None`` for a file of one.  The
    # slicer joins objects that overlap into one piece of clay on a layer.
    face_bodies: IntArray | None = field(default=None, repr=False, compare=False)
    # The actual placed apex of an upright, closed Shape Maker cone.
    shape_maker_tip: Point | None = None

    def __post_init__(self) -> None:
        vertices = _readonly_float_array(self.vertices, columns=3, label="vertices")
        faces = _readonly_int_array(self.faces, columns=3, label="faces")
        if self.face_bodies is not None:
            bodies = np.array(self.face_bodies, dtype=np.int64, copy=True)
            if bodies.shape != (len(faces),) or (len(bodies) and int(bodies.min()) < 0):
                raise ValueError("mesh face_bodies must give one object number per face")
            bodies.setflags(write=False)
            object.__setattr__(self, "face_bodies", bodies)
        if len(vertices) == 0 or len(faces) == 0:
            raise ValueError("a mesh form needs vertices and triangle faces")
        if int(faces.min()) < 0 or int(faces.max()) >= len(vertices):
            raise ValueError("mesh faces contain an invalid vertex index")
        if not np.isfinite(vertices).all():
            raise ValueError("mesh vertices must be finite")
        if self.scale <= 0 or not np.isfinite(self.scale):
            raise ValueError("mesh scale must be finite and positive")
        for label, factor in (("x", self.scale_x), ("y", self.scale_y), ("z", self.scale_z)):
            if factor <= 0 or not np.isfinite(factor):
                raise ValueError(f"mesh scale_{label} must be finite and positive")
        if not np.isfinite((self.rotation_deg, self.rotation_x_deg, self.rotation_y_deg)).all():
            raise ValueError("mesh rotation must be finite")
        _validate_optional_sha256(self.source_sha256, "mesh source")
        object.__setattr__(self, "vertices", vertices)
        object.__setattr__(self, "faces", faces)
        object.__setattr__(self, "rotation_deg", float(self.rotation_deg))
        object.__setattr__(self, "rotation_x_deg", float(self.rotation_x_deg))
        object.__setattr__(self, "rotation_y_deg", float(self.rotation_y_deg))

    @property
    def triangle_count(self) -> int:
        return len(self.faces)


@dataclass(frozen=True, slots=True)
class WallFace:
    """Where one ring of a wall tile sits on its wall.

    A wall tile from Tessellations prints standing on its left edge: the coil
    runs up the wall and the layers step across it.  Weaves and Images are
    laid on the tile's face only, read at the wall's own coordinates, so they
    carry on from one tile to the next.  Lengths are printed millimetres.

    ``along_mm`` is each sample's height up the wall and ``across_mm`` this
    layer's place across it.  ``layer_offset`` is how many layers lie between
    the wall's left edge and the tile's, which need not be whole.  ``push`` is
    where one unit of pattern moves each sample: straight out from the wall on
    the face, less and less down the tile's two edges, and nowhere on its
    back.  ``weight`` is that share alone, for the clay.  ``room_mm`` is how
    far this ring's face can move in towards the wall before its coil meets
    the coil of the tile's own back.

    A tile can stand on another edge (requested 2026-12-07).  Standing on its
    bottom or top edge its layers run across the wall, so each sample has a
    place across the wall of its own: ``across_each_mm``, and
    ``layer_offset_each``, the layers between the wall's left edge and that
    place.  None on a tile whose layers each sit at one place across.
    ``one_line`` marks the ring of a one-line tile: a single open line with no
    back behind it, so nothing limits how far its face may move in.

    ``layer_mm`` is the layer height the tile is laid at.  A Weave turned by
    Rotate (requested 2026-12-07) reads each layer's place across the wall
    as its layers across times this, the very count its Twist reads, so the
    turn lines up from tile to tile as the Twist does.  0.0 on a face made
    without it, which no turned Weave can be laid on.
    """

    along_mm: FloatArray = field(repr=False, compare=False)
    push: FloatArray = field(repr=False, compare=False)
    weight: FloatArray = field(repr=False, compare=False)
    across_mm: float
    layer_offset: float
    wall_w: float
    wall_h: float
    room_mm: float = 0.0
    across_each_mm: FloatArray | None = field(default=None, repr=False, compare=False)
    layer_offset_each: FloatArray | None = field(default=None, repr=False, compare=False)
    one_line: bool = False
    layer_mm: float = 0.0
    # The same face read in its pattern cell, for the Weaves and Images laid
    # the same on every tile of a Tessellations wall (requested 2026-12-09,
    # clayline.same_pattern): one pitch of the wall's tiles, the tile's place
    # moved by whole steps into the wall's bottom-left cell.  A Weave or Image
    # marked ``wall_cell`` reads it; every other reads this face.  None off
    # such a wall.
    cell: WallFace | None = field(default=None, repr=False, compare=False)
    # Tiles stood at their own angles share one wall-wide X axis, even
    # when one of their edges happens to be exactly horizontal.
    project_across: bool = False

    def __post_init__(self) -> None:
        along = _readonly_float_vector(self.along_mm, label="wall-face height")
        push = _readonly_float_array(self.push, columns=2, label="wall-face push")
        weight = _readonly_float_vector(self.weight, label="wall-face weight")
        if not (len(along) == len(push) == len(weight)):
            raise ValueError("a wall face needs one height, push and weight per ring sample")
        if not (np.isfinite(along).all() and np.isfinite(push).all() and np.isfinite(weight).all()):
            raise ValueError("a wall face must be finite")
        if len(weight) and (float(weight.min()) < 0.0 or float(weight.max()) > 1.0):
            raise ValueError("wall-face weights must be in [0, 1]")
        numbers = (
            self.across_mm,
            self.layer_offset,
            self.wall_w,
            self.wall_h,
            self.room_mm,
            self.layer_mm,
        )
        if not np.isfinite(numbers).all() or self.wall_w <= 0 or self.wall_h <= 0:
            raise ValueError("a wall face needs a finite place on a wall of positive size")
        if self.layer_mm < 0.0:
            raise ValueError("a wall face's layer height cannot be negative")
        for name in ("across_each_mm", "layer_offset_each"):
            each = getattr(self, name)
            if each is None:
                continue
            each = _readonly_float_vector(each, label="wall-face place across")
            if len(each) != len(along) or not np.isfinite(each).all():
                raise ValueError("a wall face needs one finite place across per ring sample")
            object.__setattr__(self, name, each)
        if (self.across_each_mm is None) != (self.layer_offset_each is None):
            raise ValueError("a wall face's places across come with their layer offsets")
        if not isinstance(self.one_line, bool):
            raise ValueError("a wall face's one_line must be true or false")
        object.__setattr__(self, "along_mm", along)
        object.__setattr__(self, "push", push)
        object.__setattr__(self, "weight", weight)

    def wall_layer(self) -> tuple[int, int] | None:
        """This layer counted along the wall, the way the layers stack, for a
        Weave or Image whose Skip layers and fades run along the whole wall
        (requested 2026-12-10): which layer of the wall it is, from the wall's
        left edge where its layers step across the wall or from its bottom
        where they step up it, and how many layers the wall holds that way.

        Read from the place of the layer's coil middle, which the print and
        the picture of the wall share, so both count every layer alike.  A
        layer exactly on a whole layer's line counts as the layer above it,
        whatever the last digits say. None when a single print layer
        crosses multiple bands and must be sampled point by point.
        """

        layer = self.layer_mm
        if not layer > 0.0:
            return None
        flat = _WALL_LAYER_SAME_MM
        each = self.across_each_mm
        if each is None or (len(each) and float(np.ptp(each)) <= flat):
            place = self.across_mm if each is None or not len(each) else float(each.mean())
            size = self.wall_w
        elif (
            not self.project_across and len(self.along_mm) and float(np.ptp(self.along_mm)) <= flat
        ):
            place = float(self.along_mm.mean())
            size = self.wall_h
        else:
            return None
        count = max(1, round(size / layer))
        number = math.floor(place / layer + _WALL_LAYER_TIE)
        return min(max(number, 0), count - 1), count


# A wall layer's place is one place when its samples lie this close, in
# millimetres; and a place within this share of a layer below a whole
# layer's line counts as the layer above it (WallFace.wall_layer).
_WALL_LAYER_SAME_MM = 1e-6
_WALL_LAYER_TIE = 0.01


@dataclass(frozen=True, slots=True)
class Ring:
    """One resampled slice contour with exact closure and local normals.

    Closed rings repeat their first point exactly as the final row.  Open rings
    never do.  ``sample_count`` excludes the repeated closure row.

    ``hold_circumference`` is the length of the widest ring of the part of the
    form this ring belongs to, recorded when the form is sliced, so Keep the
    same number of waves fits one count there and holds it up the whole part.
    It is None on open rings and on rings not made by slicing a form.

    ``hold_u_offset`` is where on this ring, as a fraction of it from its own
    seam, its part's seam carries on: where the ring below it across a band
    break had its seam, plus that ring's own offset.  Every band of the form
    starts its seams afresh, so where a part carries on across a band break
    (a cup's floor, an ear beside the wall) the seam can land somewhere else
    round the ring; a weave that keeps the same number of waves counts its
    waves from here instead, so its crests carry straight on.  It is 0.0 on
    every ring of a part's first band, on open rings, and on rings not made by
    slicing a form, and only a weave that keeps the same number of waves
    reads it.

    ``wall`` is set only on the rings of a wall tile from Tessellations: where
    the ring sits on its wall, so the pattern is laid on the tile's face and
    lines up with its neighbours (:class:`WallFace`).  None on every other
    ring, which is then read exactly as before.

    ``layer_mm`` is the layer height the form was sliced at, and ``rise_mm``
    how far up the wall itself (``surface_height_mm``, round the ring) the
    ring above stands, the top ring of a part taking the rise below it; both
    are set on every ring a sliced form makes.  A Weave turned by Rotate
    (requested 2026-12-07) climbs round a pot by how far up its wall a ring
    sits (:func:`clayline.wave.turned_phase`), and over each lap of the
    spiral by the rise (:func:`clayline.wave.weave_climb`); a ring with no
    surface heights counts layers of ``layer_mm`` instead.  0.0 on a ring
    made by hand, which no turned Weave can be laid on.
    """

    provenance: RingProvenance
    z: float
    points: FloatArray = field(repr=False, compare=False)
    outward_normals: FloatArray = field(repr=False, compare=False)
    u: FloatArray = field(repr=False, compare=False)
    closed: bool
    is_hole: bool
    circumference: float
    signed_area: float
    centroid: Point
    hold_circumference: float | None = None
    hold_u_offset: float = 0.0
    # Coordinates on the undisplaced exterior.  Print-start policies only
    # reorder samples and never change this artwork registration.
    surface_height_mm: FloatArray | None = field(default=None, repr=False, compare=False)
    layer_count: int = 0
    wall: WallFace | None = field(default=None, repr=False, compare=False)
    layer_mm: float = field(default=0.0, compare=False)
    rise_mm: float = field(default=0.0, compare=False)
    # Where the printed layers start in the whole form and how many layers
    # the whole form has, for a print of chosen layers (weave_range): Swell
    # and Twirl run up the whole form, not the layers chosen (requested
    # 2026-12-10).  0 and 0 for a ring of a whole form: its own count.
    source_layer_start: int = field(default=0, compare=False)
    source_layer_total: int = field(default=0, compare=False)
    # The final turn and the supporting turn below it stay circular/plain.
    tip_finish: bool = field(default=False, compare=False)
    tip_scale: float = field(default=1.0, compare=False)

    def __post_init__(self) -> None:
        points = _readonly_float_array(self.points, columns=2, label="ring points")
        if self.wall is not None and len(self.wall.along_mm) != len(points):
            raise ValueError("a ring's wall face needs one entry per ring sample")
        normals = _readonly_float_array(
            self.outward_normals, columns=2, label="ring outward normals"
        )
        u = _readonly_float_vector(self.u, label="ring normalized arc length")
        if len(points) < (4 if self.closed else 2):
            raise ValueError("a ring has too few sampled points")
        if len(points) != len(normals) or len(points) != len(u):
            raise ValueError("every ring point needs an outward normal and arc coordinate")
        exactly_repeated = bool(np.array_equal(points[0], points[-1]))
        if self.closed != exactly_repeated:
            requirement = "repeat" if self.closed else "must not repeat"
            raise ValueError(f"ring closure endpoint {requirement} the first point")
        if self.circumference <= 0 or not np.isfinite(self.circumference):
            raise ValueError("ring circumference must be finite and positive")
        if self.hold_circumference is not None:
            if isinstance(self.hold_circumference, (bool, np.bool_)) or not isinstance(
                self.hold_circumference, (int, float, np.integer, np.floating)
            ):
                raise ValueError("ring hold_circumference must be a number or None")
            if not np.isfinite(self.hold_circumference) or self.hold_circumference <= 0:
                raise ValueError("ring hold_circumference must be finite and positive")
            object.__setattr__(self, "hold_circumference", float(self.hold_circumference))
        if isinstance(self.hold_u_offset, (bool, np.bool_)) or not isinstance(
            self.hold_u_offset, (int, float, np.integer, np.floating)
        ):
            raise ValueError("ring hold_u_offset must be a number")
        if not np.isfinite(self.hold_u_offset) or not 0.0 <= self.hold_u_offset < 1.0:
            raise ValueError("ring hold_u_offset must be finite and in [0, 1)")
        object.__setattr__(self, "hold_u_offset", float(self.hold_u_offset))
        if not np.isfinite(points).all() or not np.isfinite(normals).all():
            raise ValueError("ring geometry must be finite")
        if u[0] != 0.0 or u[-1] != 1.0 or np.any(np.diff(u) <= 0.0):
            raise ValueError(
                "ring normalized arc length must increase strictly and exactly from 0 to 1"
            )
        normal_lengths = np.linalg.norm(normals, axis=1)
        if not np.allclose(normal_lengths, 1.0, rtol=1e-10, atol=1e-10):
            raise ValueError("ring outward normals must have unit length")
        if self.closed and not np.array_equal(normals[0], normals[-1]):
            raise ValueError("a closed ring must repeat its first outward normal exactly")
        object.__setattr__(self, "points", points)
        object.__setattr__(self, "outward_normals", normals)
        object.__setattr__(self, "u", u)
        if self.surface_height_mm is not None:
            heights = _readonly_float_vector(self.surface_height_mm, label="surface height")
            if len(heights) != len(points) or not np.isfinite(heights).all():
                raise ValueError("every ring point needs a finite surface height")
            object.__setattr__(self, "surface_height_mm", heights)
        if isinstance(self.layer_count, bool) or not isinstance(self.layer_count, int):
            raise ValueError("ring layer_count must be an integer")
        if self.layer_count < 0:
            raise ValueError("ring layer_count cannot be negative")
        if isinstance(self.layer_mm, (bool, np.bool_)) or not isinstance(
            self.layer_mm, (int, float, np.integer, np.floating)
        ):
            raise ValueError("ring layer_mm must be a number")
        if not np.isfinite(self.layer_mm) or self.layer_mm < 0.0:
            raise ValueError("ring layer_mm must be finite and not negative")
        object.__setattr__(self, "layer_mm", float(self.layer_mm))
        if isinstance(self.rise_mm, (bool, np.bool_)) or not isinstance(
            self.rise_mm, (int, float, np.integer, np.floating)
        ):
            raise ValueError("ring rise_mm must be a number")
        if not np.isfinite(self.rise_mm):
            raise ValueError("ring rise_mm must be finite")
        object.__setattr__(self, "rise_mm", float(self.rise_mm))

    @property
    def sample_count(self) -> int:
        return len(self.points) - 1 if self.closed else len(self.points)


@dataclass(frozen=True, slots=True)
class SliceLayer:
    """All preserved rings at one planar slice height."""

    index: int
    z: float
    rings: tuple[Ring, ...]

    def __post_init__(self) -> None:
        if self.index < 0:
            raise ValueError("layer index cannot be negative")
        if not np.isfinite(self.z):
            raise ValueError("layer Z must be finite")
        if any(ring.provenance.layer_index != self.index for ring in self.rings):
            raise ValueError("every ring must carry its containing layer index")
        if tuple(ring.provenance.island_index for ring in self.rings) != tuple(
            range(len(self.rings))
        ):
            raise ValueError("layer island indices must be contiguous and zero-based")


@dataclass(frozen=True, slots=True)
class WallTrack:
    """Stable continuity-run identity through one wall band."""

    id: str
    index: int
    rings: tuple[RingProvenance, ...]

    def __post_init__(self) -> None:
        if not self.id.strip() or self.index < 0 or not self.rings:
            raise ValueError("wall tracks need an id, index, and at least one ring")


@dataclass(frozen=True, slots=True)
class WallBand:
    """Maximal consecutive layer run with stable one-to-one ring tracks."""

    index: int
    span: LayerSpan
    ring_count: int
    tracks: tuple[WallTrack, ...]

    def __post_init__(self) -> None:
        if self.index < 0 or self.ring_count < 0:
            raise ValueError("wall-band index and ring count cannot be negative")
        expected_layers = tuple(range(self.span.first_layer, self.span.last_layer + 1))
        if len(self.tracks) != self.ring_count:
            raise ValueError("wall-band track count must equal ring_count")
        if tuple(track.index for track in self.tracks) != tuple(range(self.ring_count)):
            raise ValueError("wall-track indices must be contiguous and zero-based")
        if len({track.id for track in self.tracks}) != len(self.tracks):
            raise ValueError("wall-track ids must be unique within a band")
        for track in self.tracks:
            if tuple(item.layer_index for item in track.rings) != expected_layers:
                raise ValueError("each wall-band track must cover every layer in order")
            if any(item.island_index != track.index for item in track.rings):
                raise ValueError("wall-track ring provenance must retain its track index")


@dataclass(frozen=True, slots=True)
class SlicedForm:
    """Cacheable immutable Stage-A result; pattern-independent by contract."""

    id: str
    form_id: str
    source_path: Path
    profile_name: str
    layers: tuple[SliceLayer, ...]
    wall_bands: tuple[WallBand, ...]
    warnings: tuple[FormWarning, ...]
    bounds: Bounds
    layer_height: float
    first_layer_height: float
    sample_spacing: float
    bead_width: float
    mesh_honesty: MeshHonesty
    source_sha256: str = ""
    up_axis: UpAxis = UpAxis.Z
    scale: float = 1.0
    placement_offset: Point = field(default_factory=lambda: Point(0.0, 0.0))
    rotation_deg: float = 0.0
    rotation_x_deg: float = 0.0
    rotation_y_deg: float = 0.0
    source_layer_start: int = 0
    source_layer_total: int | None = None
    scale_x: float = 1.0
    scale_y: float = 1.0
    scale_z: float = 1.0
    # The source layers ABOVE a print range cut short of the top, nearest
    # first.  A filled interior reads only their rings' XY, to tell a roof the
    # form really has from a top the range merely stops at.  Kept out of
    # equality and repr, and never part of an id or the restore codec: the
    # selected layers alone are what the form IS, and this is context for one
    # reading of it.
    layers_above: tuple[SliceLayer, ...] = field(default=(), compare=False, repr=False)
    # The top-layer rule this stack is cut again with, exactly.  "nearest" only
    # when that rule really put a top layer on; a stack it added nothing to is
    # the stack 0.5.1 cut and says "below", so its id and print file are the
    # ones 0.5.1 wrote.
    top_layer: str = TOP_LAYER_BELOW
    # What this stack did with the form's hollows: "keep" walls every one,
    # "ignore" walls only each piece's outside.  The potter's choice, cut again
    # exactly with it.
    hollows: str = HOLLOWS_KEEP

    def __post_init__(self) -> None:
        if not self.profile_name.strip():
            raise ValueError("a sliced form must retain its placement profile name")
        if self.top_layer not in TOP_LAYER_RULES:
            raise ValueError(f"sliced-form top_layer must be one of {', '.join(TOP_LAYER_RULES)}")
        if self.hollows not in HOLLOWS_RULES:
            raise ValueError(f"sliced-form hollows must be one of {', '.join(HOLLOWS_RULES)}")
        if not self.layers:
            raise ValueError("a sliced form needs at least one slice layer")
        if self.layer_height <= 0 or self.first_layer_height <= 0:
            raise ValueError("slice heights must be positive")
        if self.sample_spacing <= 0 or self.bead_width <= 0:
            raise ValueError("sample spacing and bead width must be positive")
        _validate_optional_sha256(self.source_sha256, "sliced-form source")
        if self.scale <= 0 or not np.isfinite(self.scale):
            raise ValueError("sliced-form source scale must be finite and positive")
        for label, factor in (("x", self.scale_x), ("y", self.scale_y), ("z", self.scale_z)):
            if factor <= 0 or not np.isfinite(factor):
                raise ValueError(f"sliced-form scale_{label} must be finite and positive")
        if not np.isfinite((self.placement_offset.x, self.placement_offset.y)).all():
            raise ValueError("sliced-form placement offset must be finite")
        if not np.isfinite((self.rotation_deg, self.rotation_x_deg, self.rotation_y_deg)).all():
            raise ValueError("sliced-form rotation must be finite")
        object.__setattr__(self, "rotation_deg", float(self.rotation_deg))
        object.__setattr__(self, "rotation_x_deg", float(self.rotation_x_deg))
        object.__setattr__(self, "rotation_y_deg", float(self.rotation_y_deg))
        if isinstance(self.source_layer_start, bool) or self.source_layer_start < 0:
            raise ValueError("source_layer_start must be a non-negative integer")
        total = len(self.layers) if self.source_layer_total is None else self.source_layer_total
        if isinstance(total, bool) or not isinstance(total, int):
            raise ValueError("source_layer_total must be an integer")
        if total < self.source_layer_start + len(self.layers):
            raise ValueError("source layer range exceeds source_layer_total")
        object.__setattr__(self, "source_layer_total", total)
        if tuple(layer.index for layer in self.layers) != tuple(range(len(self.layers))):
            raise ValueError("slice layer indices must be contiguous and zero-based")
        if tuple(band.index for band in self.wall_bands) != tuple(range(len(self.wall_bands))):
            raise ValueError("wall-band indices must be contiguous and zero-based")
        covered_layers = tuple(
            layer_index
            for band in self.wall_bands
            for layer_index in range(band.span.first_layer, band.span.last_layer + 1)
        )
        if covered_layers != tuple(range(len(self.layers))):
            raise ValueError("wall bands must partition every slice layer exactly once")
        for band in self.wall_bands:
            if any(
                len(self.layers[layer_index].rings) != band.ring_count
                for layer_index in range(band.span.first_layer, band.span.last_layer + 1)
            ):
                raise ValueError("wall-band ring_count must match every layer in its span")
        _validate_shared_track_counts(self.layers, self.wall_bands)

    @property
    def ring_count(self) -> int:
        return sum(len(layer.rings) for layer in self.layers)

    @property
    def point_count(self) -> int:
        return sum(len(ring.points) for layer in self.layers for ring in layer.rings)

    @property
    def layer_range(self) -> tuple[int, int]:
        """Artist-facing one-based inclusive source-layer range."""

        return (
            self.source_layer_start + 1,
            self.source_layer_start + len(self.layers),
        )

    @property
    def is_full_layer_range(self) -> bool:
        return self.layer_range == (1, self.source_layer_total)


@dataclass(frozen=True, slots=True, order=True)
class CurvePoint:
    """Editable periodic-curve control point in one normalized cycle."""

    u: float
    value: float

    def __post_init__(self) -> None:
        if not 0.0 <= self.u < 1.0:
            raise ValueError("curve-point u must be in [0, 1)")
        if not np.isfinite(self.value):
            raise ValueError("curve-point value must be finite")


STRETCH_MODES = ("linear", "log", "cyclic")


def _validate_stretch(mode: object, ratio: object, repeats: object) -> None:
    """Stretch's three settings, one weave's (requested 2026-12-10).

    Off (``mode`` None) keeps the other two at their defaults, so a weave
    without Stretch is the weave it always was.  On, the ratio is 0.25 to 4
    and never 1, Cyclic's at least 1, and the repeats a whole 1 to 12.
    """

    if isinstance(repeats, bool) or not isinstance(repeats, int):
        raise ValueError("stretch_repeats must be a whole number")
    if isinstance(ratio, bool) or not isinstance(ratio, (int, float, np.integer, np.floating)):
        raise ValueError("stretch_ratio must be a number")
    if mode is None:
        if float(ratio) != 2.0 or repeats != 1:
            raise ValueError("stretch_ratio and stretch_repeats are set only with stretch_mode")
        return
    if mode not in STRETCH_MODES:
        raise ValueError("stretch_mode must be linear, log or cyclic")
    if not 0.25 <= float(ratio) <= 4.0 or float(ratio) == 1.0:
        raise ValueError("stretch_ratio must be in [0.25, 4] and not 1")
    if mode == "cyclic" and float(ratio) < 1.0:
        raise ValueError("a cyclic stretch_ratio must be at least 1")
    if not 1 <= repeats <= 12:
        raise ValueError("stretch_repeats must be in [1, 12]")


SWELL_MODES = ("linear", "log", "cyclic")
SWELL_AXES = ("round", "up")


def _validate_swell(mode: object, axis: object, amount: object, repeats: object) -> None:
    """Swell's four settings, one weave's (requested 2026-12-10).

    Off (``mode`` None) keeps the other three at their defaults, so a weave
    without Swell is the weave it always was.  On, it runs round the layer
    or up the layers, its amount is -1 to 1 and never 0, and its repeats a
    whole 1 to 12.
    """

    if isinstance(repeats, bool) or not isinstance(repeats, int):
        raise ValueError("swell_repeats must be a whole number")
    if isinstance(amount, bool) or not isinstance(amount, (int, float, np.integer, np.floating)):
        raise ValueError("swell_amount must be a number")
    if mode is None:
        if axis != "up" or float(amount) != 0.6 or repeats != 1:
            raise ValueError(
                "swell_axis, swell_amount and swell_repeats are set only with swell_mode"
            )
        return
    if mode not in SWELL_MODES:
        raise ValueError("swell_mode must be linear, log or cyclic")
    if axis not in SWELL_AXES:
        raise ValueError("swell_axis must be round or up")
    if not -1.0 <= float(amount) <= 1.0 or float(amount) == 0.0:
        raise ValueError("swell_amount must be in [-1, 1] and not 0")
    if not 1 <= repeats <= 12:
        raise ValueError("swell_repeats must be in [1, 12]")


TWIRL_MODES = ("linear", "log", "cyclic")


def _validate_twirl(mode: object, amount: object, repeats: object) -> None:
    """Twirl's three settings, one weave's (requested 2026-12-10).

    Off (``mode`` None) keeps the other two at their defaults, so a weave
    without Twirl is the weave it always was.  On, its amount is -0.5 to 0.5
    cycles a layer and never 0, and its repeats a whole 1 to 12.
    """

    if isinstance(repeats, bool) or not isinstance(repeats, int):
        raise ValueError("twirl_repeats must be a whole number")
    if isinstance(amount, bool) or not isinstance(amount, (int, float, np.integer, np.floating)):
        raise ValueError("twirl_amount must be a number")
    if mode is None:
        if float(amount) != 0.1 or repeats != 1:
            raise ValueError("twirl_amount and twirl_repeats are set only with twirl_mode")
        return
    if mode not in TWIRL_MODES:
        raise ValueError("twirl_mode must be linear, log or cyclic")
    if not -0.5 <= float(amount) <= 0.5 or float(amount) == 0.0:
        raise ValueError("twirl_amount must be in [-0.5, 0.5] and not 0")
    if not 1 <= repeats <= 12:
        raise ValueError("twirl_repeats must be in [1, 12]")


@dataclass(frozen=True, slots=True)
class WeaveSettings:
    """Frozen artist settings consumed by the M11 Stage-B engine."""

    amplitude: float = 0.0
    wavelength: float = 18.0
    twist: float = 0.0
    extrusion_phase_offset: float = 0.0
    z_blend: bool = False
    # Vase mode (z_blend) is the seamless spiral. Following the form's wavy top
    # is a separate Z-contour morph: relief grows through the supporting wall
    # revolutions and reaches one terminal continuous path. It needs the
    # continuous-Z emission vase mode provides, so it only acts when z_blend is
    # on. Unsupported suffix geometry is display-only, never a crown-pass stack.
    follow_top_edge: bool = True
    # Expert override for the top-follow along-path slope ceiling. One
    # preserves the historical baseline; larger values are bounded and warned
    # because every value still needs physical clay calibration.
    top_follow_slope_multiplier: float = 1.0
    level_rim: bool = True
    bottom_layers: int = 0
    bottom_alternate: bool = False
    seam: SeamPolicy = SeamPolicy.CHAINED
    pinned_seam_angle: float = 0.0
    overlap_fraction: float = 0.2
    follow_lobes: float = 1.0
    follow_coves: float = 1.0
    flow_lobes: float = 1.0
    flow_coves: float = 1.0
    profile_blend: bool = False
    profile_flat_mm: float = 10.0
    profile_top_accent: float = 1.5
    profile_blend_curve: str = "ease"
    profile_custom_low: float = 0.25
    profile_custom_high: float = 0.75
    # Optional vertical rhythm for the wall pattern.  Phase always advances
    # through plain layers, so a resumed pattern stays registered to the form.
    layer_skip_enabled: bool = False
    layer_skip_start: int = 0
    layer_skip_on: int = 2
    layer_skip_off: int = 2
    layer_skip_end: int = 0
    fade_in_layers: int = 0
    fade_out_layers: int = 0
    # The artist chooses the interior explicitly; nothing switches on its own.
    # "hollow" is the frozen default and reproduces the historical behavior
    # byte for byte, so every existing golden and canonical pattern is safe.
    interior: str = "hollow"
    solid_pattern: str = "crossing"
    infill_pattern: str = "lines"
    # Rib spacing in bead widths — the same bead-relative convention as
    # overlap_fraction, so it survives a nozzle change.
    infill_spacing_beads: float = 3.0
    infill_angle_deg: float = 45.0
    infill_base_layers: int = 0
    infill_cap_layers: int = 0
    infill_ramp_layers: int = 3
    # Stack pieces (experimental, Pete 2026-10-06): where the form stands in
    # separate pieces, print a few layers of one piece before crossing to the
    # next, as far as the nozzle clears the taller piece.  Off is the frozen
    # default and writes exactly what 0.8.0 wrote.  ``nozzle_clearance_mm`` is
    # how far the nozzle sticks out below the first wider part (adapter, cap or
    # collar); no maker publishes it, so 10 mm stands until the potter measures.
    stack_pieces: bool = False
    nozzle_clearance_mm: float = DEFAULT_NOZZLE_CLEARANCE_MM
    # Use this weave (2026-10-18, multi-weave plan): off parks the weave
    # unprinted and keeps its settings.  On is the frozen default and writes
    # nothing, so every pattern from before it existed keeps its bytes.
    wave_on: bool = True
    # Keep the same number of waves (2026-10-18, docs/plan-steady-wave-count.md):
    # on, every closed ring of a part of the form takes the count fitted at that
    # part's widest ring, so the ridges stack up a taper instead of stepping.
    # Off is the frozen default and writes nothing: each ring rounds its own
    # count, the look Pete chose on 2026-07-17.
    hold_wave_count: bool = False
    # Rotate (requested 2026-12-07): turns the whole weave on a wall's face or
    # a pot's wall by this many degrees, counter-clockwise as it is faced, its
    # wavelength still measured across the crests (clayline.wave.ring_phase,
    # turned_wave_count, turned_phase).  Twist is different: it slides each
    # layer's wave along, which leans the crests and closes them up.  Zero is
    # the frozen default and writes nothing, so every pattern saved before
    # keeps its bytes.
    rotate_deg: float = 0.0
    # Older designs turned only the base wave. New edits turn the whole motif.
    rotate_design: bool = False
    # Optional spacing up a pot. Keep the original wavelength and turn so
    # switching horizontal bands off restores this weave's design.
    band_spacing_mm: float | None = field(default=None, kw_only=True)
    # Sharpness (requested 2026-12-10): 0 is the smooth curve through the
    # wave's points, 1 straight lines from point to point with a corner at
    # each, and between them a blend of the two (clayline.wave._curve).  Only
    # the wave is sharpened, never the clay track.  Zero is the frozen default
    # and writes nothing, so every pattern saved before keeps its bytes.
    wave_sharp: float = 0.0
    # Lean (requested 2026-12-10, suggested in the plan): pushes each crest
    # toward the front (above 0) or the back (below 0) of its own wave; the
    # phase p becomes p + lean * 0.9 * sin(2 pi p) / 2 pi, the clay track's
    # with it (clayline.wave.lean_phase).  Zero writes nothing.
    wave_lean: float = 0.0
    # Stretch (requested 2026-12-10): the waves grow longer along the layer,
    # linearly, by the same share, or swelling and narrowing stretch_repeats
    # times, the last (or widest) stretch_ratio times the first (or narrowest);
    # Wavelength becomes the average (clayline.wave.stretch_turns).  None is
    # off and writes none of the three.
    stretch_mode: str | None = None
    stretch_ratio: float = 2.0
    stretch_repeats: int = 1
    # Swell (requested 2026-12-10): the wave's depth changes along the wall,
    # round the layer or up the layers, between 1 - |swell_amount| of
    # Amplitude and all of it, never more (clayline.wave.swell_factor).  None
    # is off and writes none of the four.
    swell_mode: str | None = None
    swell_axis: str = "up"
    swell_amount: float = 0.6
    swell_repeats: int = 1
    # Twirl (requested 2026-12-10): Twist that changes up the pot, the extra
    # turn each layer twirl_amount cycles times a share that grows, settles
    # or swings from the bottom of the whole form to its top
    # (clayline.wave.twirl_turns).  None is off and writes none of the three.
    twirl_mode: str | None = None
    twirl_amount: float = 0.1
    twirl_repeats: int = 1
    # Laid the same on every tile of a Tessellations wall (requested
    # 2026-12-09): this weave reads each wall tile's face in its pattern cell
    # (WallFace.cell), not at its place on the wall.  Never written to a
    # pattern's JSON: the wall marks it on the server, weave by weave.
    wall_cell: bool = False
    # Skip layers and the fades counted along the whole wall of a
    # Tessellations wall, never tile by tile (requested 2026-12-10;
    # WallFace.wall_layer).  Never written to a pattern's JSON either.
    wall_rhythm: bool = False

    def __post_init__(self) -> None:
        numeric = {
            "amplitude": self.amplitude,
            "wavelength": self.wavelength,
            "twist": self.twist,
            "rotate_deg": self.rotate_deg,
            "wave_sharp": self.wave_sharp,
            "wave_lean": self.wave_lean,
            "stretch_ratio": self.stretch_ratio,
            "swell_amount": self.swell_amount,
            "twirl_amount": self.twirl_amount,
            "extrusion_phase_offset": self.extrusion_phase_offset,
            "pinned_seam_angle": self.pinned_seam_angle,
            "overlap_fraction": self.overlap_fraction,
            "follow_lobes": self.follow_lobes,
            "follow_coves": self.follow_coves,
            "flow_lobes": self.flow_lobes,
            "flow_coves": self.flow_coves,
            "top_follow_slope_multiplier": self.top_follow_slope_multiplier,
            "profile_flat_mm": self.profile_flat_mm,
            "profile_top_accent": self.profile_top_accent,
            "profile_custom_low": self.profile_custom_low,
            "profile_custom_high": self.profile_custom_high,
            "infill_spacing_beads": self.infill_spacing_beads,
            "infill_angle_deg": self.infill_angle_deg,
            "nozzle_clearance_mm": self.nozzle_clearance_mm,
        }
        if self.band_spacing_mm is not None:
            numeric["band_spacing_mm"] = self.band_spacing_mm
        if any(isinstance(value, (bool, np.bool_)) for value in numeric.values()):
            raise ValueError("Weave numeric settings cannot be booleans")
        if not all(
            isinstance(value, (int, float, np.integer, np.floating)) for value in numeric.values()
        ):
            raise ValueError("Weave numeric settings must be numbers")
        if not all(np.isfinite(value) for value in numeric.values()):
            raise ValueError("Weave settings must be finite")
        if (
            not isinstance(self.z_blend, bool)
            or not isinstance(self.follow_top_edge, bool)
            or not isinstance(self.level_rim, bool)
            or not isinstance(self.bottom_alternate, bool)
            or not isinstance(self.profile_blend, bool)
            or not isinstance(self.layer_skip_enabled, bool)
            or not isinstance(self.stack_pieces, bool)
        ):
            raise ValueError(
                "z_blend, follow_top_edge, level_rim, bottom_alternate, and "
                "profile_blend, layer_skip_enabled, and stack_pieces must be booleans"
            )
        if not isinstance(self.wave_on, bool):
            raise ValueError("wave_on must be a boolean")
        if not isinstance(self.rotate_design, bool):
            raise ValueError("rotate_design must be a boolean")
        if self.band_spacing_mm is not None:
            if not self.rotate_design or self.rotate_deg == 0:
                raise ValueError("band_spacing_mm requires rotate_design and a nonzero rotate_deg")
            if self.band_spacing_mm < 0.1:
                raise ValueError("band_spacing_mm must be at least 0.1 mm")
        if not isinstance(self.hold_wave_count, bool):
            raise ValueError("hold_wave_count must be a boolean")
        if isinstance(self.bottom_layers, bool) or not isinstance(self.bottom_layers, int):
            raise ValueError("bottom_layers must be an integer")
        layer_skip_counts = (
            self.layer_skip_start,
            self.layer_skip_on,
            self.layer_skip_off,
            self.layer_skip_end,
            self.fade_in_layers,
            self.fade_out_layers,
        )
        if any(
            isinstance(value, bool) or not isinstance(value, int) for value in layer_skip_counts
        ):
            raise ValueError("layer skip counts must be integers")
        infill_counts = (
            self.infill_base_layers,
            self.infill_cap_layers,
            self.infill_ramp_layers,
        )
        if any(isinstance(value, bool) or not isinstance(value, int) for value in infill_counts):
            raise ValueError("infill base, cap, and ramp layer counts must be integers")
        try:
            seam = self.seam if isinstance(self.seam, SeamPolicy) else SeamPolicy(self.seam)
        except (TypeError, ValueError) as exc:
            raise ValueError("seam must be chained, scatter, or pinned") from exc
        if self.amplitude < 0:
            raise ValueError("amplitude cannot be negative")
        if self.wavelength <= 0:
            raise ValueError("wavelength must be positive")
        if not 0.0 <= self.wave_sharp <= 1.0:
            raise ValueError("wave_sharp must be in [0, 1]")
        if not -1.0 <= self.wave_lean <= 1.0:
            raise ValueError("wave_lean must be in [-1, 1]")
        _validate_stretch(self.stretch_mode, self.stretch_ratio, self.stretch_repeats)
        _validate_swell(self.swell_mode, self.swell_axis, self.swell_amount, self.swell_repeats)
        _validate_twirl(self.twirl_mode, self.twirl_amount, self.twirl_repeats)
        if self.bottom_layers < 0:
            raise ValueError("bottom_layers cannot be negative")
        if self.layer_skip_start < 0 or self.layer_skip_end < 0:
            raise ValueError("plain start/end layer counts cannot be negative")
        if self.fade_in_layers < 0 or self.fade_out_layers < 0:
            raise ValueError("fade layer counts cannot be negative")
        if self.layer_skip_on < 1:
            raise ValueError("pattern on layer count must be at least one")
        if self.layer_skip_off < 0:
            raise ValueError("pattern off layer count cannot be negative")
        if not 0.0 <= self.overlap_fraction <= 1.0:
            raise ValueError("overlap_fraction must be in [0, 1]")
        if min(self.follow_lobes, self.follow_coves, self.flow_lobes, self.flow_coves) < 0.0:
            raise ValueError("curvature multipliers cannot be negative")
        if not 1.0 <= self.top_follow_slope_multiplier <= 3.0:
            raise ValueError("top_follow_slope_multiplier must be in [1, 3]")
        if self.profile_flat_mm < 0.0:
            raise ValueError("profile_flat_mm cannot be negative")
        if self.profile_top_accent < 0.0:
            raise ValueError("profile_top_accent cannot be negative")
        if self.profile_blend_curve not in {"linear", "ease", "custom"}:
            raise ValueError("profile_blend_curve must be linear, ease, or custom")
        if not 0.0 <= self.profile_custom_low <= self.profile_custom_high <= 1.0:
            raise ValueError("profile custom points must satisfy 0 <= low <= high <= 1")
        if self.interior not in {"hollow", "solid", "infill"}:
            raise ValueError("interior must be hollow, solid, or infill")
        if self.solid_pattern not in {"crossing", "spiral"}:
            raise ValueError("solid_pattern must be crossing or spiral")
        if self.infill_pattern not in {"lines", "concentric"}:
            raise ValueError("infill_pattern must be lines or concentric")
        # Rib spacing is validated whatever the interior is, because the value is
        # recorded even while it is unused.  The two refusals are deliberately
        # different: a non-positive spacing is a typo, while a positive spacing of
        # one bead or less describes ribs that touch — a dense fill under another
        # name.  Neither message tells a potter who already chose solid to choose
        # solid; both speak about the number they typed.
        if self.infill_spacing_beads <= 0.0:
            raise ValueError("Rib spacing must be a positive number of bead widths.")
        if self.infill_spacing_beads <= 1.0:
            raise ValueError(
                "Ribs spaced one bead width or less touch each other, which is a dense "
                "fill rather than ribs. Rib spacing must be more than 1 bead width."
            )
        if min(infill_counts) < 0:
            raise ValueError("infill base, cap, and ramp layer counts cannot be negative")
        if not (NOZZLE_CLEARANCE_MIN_MM <= self.nozzle_clearance_mm <= NOZZLE_CLEARANCE_MAX_MM):
            raise ValueError(
                f"Nozzle sticks out must be between {NOZZLE_CLEARANCE_MIN_MM:g} and "
                f"{NOZZLE_CLEARANCE_MAX_MM:g} mm: measure from the nozzle tip up to the "
                "bottom of the first wider part."
            )
        _validate_interior_exclusions(self)
        _validate_stack_exclusions(self)
        object.__setattr__(self, "amplitude", float(self.amplitude))
        object.__setattr__(self, "wavelength", float(self.wavelength))
        object.__setattr__(self, "twist", float(self.twist))
        # Any finite turn is kept as typed: 270 and -90 lay the same crests,
        # and wrapping it would rewrite what the potter set.
        object.__setattr__(self, "rotate_deg", float(self.rotate_deg))
        if self.band_spacing_mm is not None:
            object.__setattr__(self, "band_spacing_mm", float(self.band_spacing_mm))
        object.__setattr__(self, "wave_sharp", float(self.wave_sharp))
        object.__setattr__(self, "wave_lean", float(self.wave_lean))
        object.__setattr__(self, "stretch_ratio", float(self.stretch_ratio))
        object.__setattr__(self, "swell_amount", float(self.swell_amount))
        object.__setattr__(self, "twirl_amount", float(self.twirl_amount))
        object.__setattr__(self, "extrusion_phase_offset", float(self.extrusion_phase_offset) % 1.0)
        object.__setattr__(self, "pinned_seam_angle", float(self.pinned_seam_angle) % 360.0)
        object.__setattr__(self, "overlap_fraction", float(self.overlap_fraction))
        object.__setattr__(self, "follow_lobes", float(self.follow_lobes))
        object.__setattr__(self, "follow_coves", float(self.follow_coves))
        object.__setattr__(self, "flow_lobes", float(self.flow_lobes))
        object.__setattr__(self, "flow_coves", float(self.flow_coves))
        object.__setattr__(
            self,
            "top_follow_slope_multiplier",
            float(self.top_follow_slope_multiplier),
        )
        object.__setattr__(self, "profile_flat_mm", float(self.profile_flat_mm))
        object.__setattr__(self, "profile_top_accent", float(self.profile_top_accent))
        object.__setattr__(self, "profile_custom_low", float(self.profile_custom_low))
        object.__setattr__(self, "profile_custom_high", float(self.profile_custom_high))
        object.__setattr__(self, "infill_spacing_beads", float(self.infill_spacing_beads))
        # A raster angle is free to be any finite number of degrees: 405° and
        # 45° draw the same rib set, and wrapping it would silently rewrite an
        # artist's recorded value.
        object.__setattr__(self, "infill_angle_deg", float(self.infill_angle_deg))
        object.__setattr__(self, "nozzle_clearance_mm", float(self.nozzle_clearance_mm))
        object.__setattr__(self, "seam", seam)


def _validate_interior_exclusions(settings: WeaveSettings) -> None:
    """Refuse the v1 combinations a filled interior cannot honestly print.

    All three are fail-closed and liftable in a later round; each one has a
    physical reason, and the message tells the artist which knob to move.
    """

    if settings.interior == "hollow":
        return
    # "an infill interior", "a solid interior".  Interpolating the bare article
    # ships an artist a sentence that reads as a typo, so the article follows the
    # word it precedes.
    named = f"{'an' if settings.interior == 'infill' else 'a'} {settings.interior} interior"
    # Bottom is the floor of a hollow vessel. A filled interior already prints
    # material at the base, so the two would fight for the same layers.
    if settings.bottom_layers > 0:
        if settings.interior == "solid":
            raise ValueError("A solid form has no separate bottom — the interior owns the base.")
        raise ValueError(
            "An infill form has no separate bottom — use Base layers to close the base."
        )
    # Vase mode is one unbroken spiral. A fill pass has to leave the wall and
    # come back, so it would puncture that spiral once every revolution.
    if settings.z_blend:
        raise ValueError(
            f"Vase mode climbs in one unbroken coil, and {named} would break out of it "
            "once every turn. Keep the interior hollow, or turn vase mode off."
        )
    # Fill is planar; a Z-morphed wall undulates. Running a flat fill pass beside
    # a locally raised wall bead is a nozzle-drag risk we have not calibrated.
    if settings.profile_blend:
        raise ValueError(
            f"Profile blend rides the wall up and down in Z, and {named} lays its fill flat. "
            "A flat pass beside a raised wall bead can drag the nozzle. Keep the interior "
            "hollow, or turn profile blend off."
        )


def _validate_stack_exclusions(settings: WeaveSettings) -> None:
    """Refuse Stack pieces where there are no separate flat layers to stack.

    Vase mode (and its Z-blend top, the follow-top-edge morph that only acts
    under it) climbs in one unbroken coil, so there is no layer of one piece to
    print ahead of another.  Profile blend rides the wall up and down in Z, so
    a layer has no single height to measure the nozzle's clearance from.
    """

    if not settings.stack_pieces:
        return
    if settings.z_blend:
        raise ValueError(
            "Stack pieces prints a few flat layers of one piece at a time, and vase mode "
            "(with its Z-blend top) climbs in one unbroken coil, so there are no layers to "
            "stack. Turn vase mode off, or turn Stack pieces off."
        )
    if settings.profile_blend:
        raise ValueError(
            "Stack pieces measures how far the nozzle clears a taller piece from each "
            "layer's height, and profile blend rides the wall up and down in Z, so that "
            "height is not one number. Turn profile blend off, or turn Stack pieces off."
        )


def _flat_wave() -> tuple[CurvePoint, ...]:
    return (CurvePoint(0.0, 0.0), CurvePoint(0.5, 0.0))


def _flat_extrusion() -> tuple[CurvePoint, ...]:
    return (CurvePoint(0.0, 1.0), CurvePoint(0.5, 1.0))


@dataclass(frozen=True, slots=True)
class Pattern:
    """Versioned reproducibility unit for the later Stage-B wave engine."""

    wave: tuple[CurvePoint, ...] = field(default_factory=_flat_wave)
    extrusion: tuple[CurvePoint, ...] = field(default_factory=_flat_extrusion)
    settings: WeaveSettings = field(default_factory=WeaveSettings)
    interpolation: str = "monotone_cubic_periodic"
    version: int = 1
    name: str | None = None
    seed: int | None = None
    wavelength_follows_nozzle: bool | None = None
    # Weaves 2 and 3, in the potter's order (2026-10-18, Pete: "at most I'd
    # only want to apply three weaves to any object").  Empty is every
    # pattern from before them, and writes nothing.
    extra_weaves: tuple[ExtraWeave, ...] = ()
    images: tuple[ImageEffect, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.settings, WeaveSettings):
            raise ValueError("pattern settings must be WeaveSettings")
        if isinstance(self.version, bool) or not isinstance(self.version, int):
            raise ValueError("pattern version must be an integer")
        if self.name is not None and (not isinstance(self.name, str) or not self.name.strip()):
            raise ValueError("pattern name must be null or non-blank text")
        if self.seed is not None and (
            isinstance(self.seed, bool)
            or not isinstance(self.seed, int)
            or self.seed < 0
            or self.seed > (1 << 63) - 1
        ):
            raise ValueError("pattern seed must be an integer in [0, 2^63 - 1]")
        if self.wavelength_follows_nozzle is not None and not isinstance(
            self.wavelength_follows_nozzle, bool
        ):
            raise ValueError("wavelength_follows_nozzle must be true, false, or absent")
        try:
            wave = tuple(self.wave)
            extrusion = tuple(self.extrusion)
        except TypeError as exc:
            raise ValueError("pattern curves must be iterable CurvePoint values") from exc
        if any(not isinstance(point, CurvePoint) for point in (*wave, *extrusion)):
            raise ValueError("pattern curves must contain only CurvePoint values")
        _validate_curve(wave, "wave")
        _validate_curve(extrusion, "extrusion")
        if any(not -1.0 <= point.value <= 1.0 for point in wave):
            raise ValueError("wave values must stay in [-1, 1]")
        if any(not 0.25 <= point.value <= 3.0 for point in extrusion):
            raise ValueError("extrusion values must stay in [0.25, 3.0]")
        if self.interpolation != "monotone_cubic_periodic":
            raise ValueError("unsupported pattern interpolation")
        if self.version not in {1, 2, 3, 4}:
            raise ValueError("unsupported pattern version")
        if self.version == 1 and (
            self.settings.follow_lobes != 1.0 or self.settings.follow_coves != 1.0
        ):
            raise ValueError("pattern version 1 requires neutral follow_lobes=1 and follow_coves=1")
        if self.version < 3 and (
            self.settings.flow_lobes != 1.0 or self.settings.flow_coves != 1.0
        ):
            raise ValueError("pattern versions 1 and 2 require neutral curvature flow")
        if self.version < 4 and self.settings.profile_blend:
            raise ValueError("pattern versions 1 through 3 require profile_blend off")
        try:
            extra_weaves = tuple(self.extra_weaves)
        except TypeError as exc:
            raise ValueError("extra weaves must be iterable ExtraWeave values") from exc
        if any(not isinstance(extra, ExtraWeave) for extra in extra_weaves):
            raise ValueError("extra weaves must contain only ExtraWeave values")
        if len(extra_weaves) > MAX_EXTRA_WEAVES:
            raise ValueError(TOO_MANY_EXTRA_WEAVES)
        object.__setattr__(self, "wave", wave)
        object.__setattr__(self, "extrusion", extrusion)
        object.__setattr__(self, "extra_weaves", extra_weaves)
        images = tuple(self.images)
        if images:
            from clayline.image_relief import ImageEffect

            if len(images) > 3 or any(not isinstance(image, ImageEffect) for image in images):
                raise ValueError("a pattern supports up to three Images")
        object.__setattr__(self, "images", images)
        if self.name is not None:
            object.__setattr__(self, "name", self.name.strip())

    def weave_views(self) -> tuple[Pattern, ...]:
        """Every weave as a single-weave pattern, Weave 1 first.

        Weave 1 is this pattern itself.  Each extra weave stands on Weave 1's
        whole-wall settings with its own fields in place, its own Clay along
        the wall among them (2026-10-18, after Pete's question quoted in
        docs/plan-multi-weave.md).
        """

        if not self.extra_weaves:
            return (self,)
        return (self, *(extra.on_wall(self.settings) for extra in self.extra_weaves))


@dataclass(frozen=True, slots=True)
class ExtraWeave:
    """Weave 2 or 3: a wave of its own, summed onto the same wall.

    It holds only what a weave owns: its wave and clay track, amplitude,
    wavelength and its Auto switch, twist, rotate, Sharpness, the clay
    track's phase, Wave depth on lobes and coves, Clay along the wall (its
    flow on lobes and in coves),
    the Skip layers rhythm, Use this weave, and Keep the same number of
    waves.  The rest is the whole wall's and stays on the pattern's own
    settings.
    """

    wave: tuple[CurvePoint, ...] = field(default_factory=_flat_wave)
    extrusion: tuple[CurvePoint, ...] = field(default_factory=_flat_extrusion)
    amplitude: float = 0.0
    wavelength: float = 18.0
    twist: float = 0.0
    extrusion_phase_offset: float = 0.0
    follow_lobes: float = 1.0
    follow_coves: float = 1.0
    # Clay along the wall, this weave's own (2026-10-18, see the plan): more
    # or less clay on the form's lobes and in its coves, even with a flat
    # wave.  One is neutral and writes nothing, so every extra weave saved
    # before keeps its bytes.
    flow_lobes: float = 1.0
    flow_coves: float = 1.0
    layer_skip_enabled: bool = False
    layer_skip_start: int = 0
    layer_skip_on: int = 2
    layer_skip_off: int = 2
    layer_skip_end: int = 0
    fade_in_layers: int = 0
    fade_out_layers: int = 0
    wavelength_follows_nozzle: bool = False
    wave_on: bool = True
    # Keep the same number of waves, this weave's own: Weave 1's switch never
    # holds this weave's count, nor this one Weave 1's.
    hold_wave_count: bool = False
    # Rotate, this weave's own (requested 2026-12-07); zero writes nothing.
    rotate_deg: float = 0.0
    # Older designs turned only the base wave. New edits turn the whole motif.
    rotate_design: bool = False
    band_spacing_mm: float | None = field(default=None, kw_only=True)
    # Sharpness, this weave's own (requested 2026-12-10); zero writes nothing.
    wave_sharp: float = 0.0
    # Lean and Stretch, this weave's own (requested 2026-12-10).
    wave_lean: float = 0.0
    stretch_mode: str | None = None
    stretch_ratio: float = 2.0
    stretch_repeats: int = 1
    # Swell, this weave's own (requested 2026-12-10).
    swell_mode: str | None = None
    swell_axis: str = "up"
    swell_amount: float = 0.6
    swell_repeats: int = 1
    # Twirl, this weave's own (requested 2026-12-10).
    twirl_mode: str | None = None
    twirl_amount: float = 0.1
    twirl_repeats: int = 1
    # Laid the same on every tile of a wall (WeaveSettings.wall_cell).
    wall_cell: bool = False
    # Its Skip layers and fades counted along the wall (WeaveSettings.wall_rhythm).
    wall_rhythm: bool = False
    name: str | None = None
    seed: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.wavelength_follows_nozzle, bool):
            raise ValueError("an extra weave's wavelength_follows_nozzle must be true or false")
        if not isinstance(self.rotate_design, bool):
            raise ValueError("rotate_design must be a boolean")
        if not isinstance(self.hold_wave_count, bool):
            raise ValueError("an extra weave's hold_wave_count must be true or false")
        # Checked as a throwaway single-weave pattern on a default wall, so an
        # extra weave's limits are Weave 1's and can never drift from them.
        single = self.on_wall(WeaveSettings())
        object.__setattr__(self, "wave", single.wave)
        object.__setattr__(self, "extrusion", single.extrusion)
        object.__setattr__(self, "name", single.name)
        for key in (
            "amplitude",
            "wavelength",
            "twist",
            "rotate_deg",
            "band_spacing_mm",
            "wave_sharp",
            "wave_lean",
            "stretch_ratio",
            "swell_amount",
            "twirl_amount",
            "extrusion_phase_offset",
            "follow_lobes",
            "follow_coves",
            "flow_lobes",
            "flow_coves",
        ):
            object.__setattr__(self, key, getattr(single.settings, key))

    def on_wall(self, wall: WeaveSettings) -> Pattern:
        """This weave alone, on ``wall``'s whole-wall settings."""

        return Pattern(
            wave=self.wave,
            extrusion=self.extrusion,
            settings=replace(
                wall,
                amplitude=self.amplitude,
                wavelength=self.wavelength,
                twist=self.twist,
                rotate_deg=self.rotate_deg,
                rotate_design=self.rotate_design,
                band_spacing_mm=self.band_spacing_mm,
                wave_sharp=self.wave_sharp,
                wave_lean=self.wave_lean,
                stretch_mode=self.stretch_mode,
                stretch_ratio=self.stretch_ratio,
                stretch_repeats=self.stretch_repeats,
                swell_mode=self.swell_mode,
                swell_axis=self.swell_axis,
                swell_amount=self.swell_amount,
                swell_repeats=self.swell_repeats,
                twirl_mode=self.twirl_mode,
                twirl_amount=self.twirl_amount,
                twirl_repeats=self.twirl_repeats,
                extrusion_phase_offset=self.extrusion_phase_offset,
                follow_lobes=self.follow_lobes,
                follow_coves=self.follow_coves,
                flow_lobes=self.flow_lobes,
                flow_coves=self.flow_coves,
                layer_skip_enabled=self.layer_skip_enabled,
                layer_skip_start=self.layer_skip_start,
                layer_skip_on=self.layer_skip_on,
                layer_skip_off=self.layer_skip_off,
                layer_skip_end=self.layer_skip_end,
                fade_in_layers=self.fade_in_layers,
                fade_out_layers=self.fade_out_layers,
                wave_on=self.wave_on,
                hold_wave_count=self.hold_wave_count,
                wall_cell=self.wall_cell,
                wall_rhythm=self.wall_rhythm,
            ),
            version=4,
            name=self.name,
            seed=self.seed,
            wavelength_follows_nozzle=self.wavelength_follows_nozzle,
        )


def _readonly_float_array(value: FloatArray, *, columns: int, label: str) -> FloatArray:
    contiguous = np.ascontiguousarray(value, dtype=np.float64)
    array = np.frombuffer(contiguous.tobytes(), dtype=np.float64)
    if contiguous.ndim == 2:
        array = array.reshape(contiguous.shape)
    if array.ndim != 2 or array.shape[1] != columns:
        raise ValueError(f"{label} must have shape (n, {columns})")
    return array


def _readonly_int_array(value: IntArray, *, columns: int, label: str) -> IntArray:
    contiguous = np.ascontiguousarray(value, dtype=np.int64)
    array = np.frombuffer(contiguous.tobytes(), dtype=np.int64)
    if contiguous.ndim == 2:
        array = array.reshape(contiguous.shape)
    if array.ndim != 2 or array.shape[1] != columns:
        raise ValueError(f"{label} must have shape (n, {columns})")
    return array


def _readonly_float_vector(value: FloatArray, *, label: str) -> FloatArray:
    contiguous = np.ascontiguousarray(value, dtype=np.float64)
    array = np.frombuffer(contiguous.tobytes(), dtype=np.float64)
    if array.ndim != 1:
        raise ValueError(f"{label} must have shape (n,)")
    if not np.isfinite(array).all():
        raise ValueError(f"{label} must be finite")
    return array


def _validate_curve(points: tuple[CurvePoint, ...], label: str) -> None:
    if len(points) < 2:
        raise ValueError(f"{label} needs at least two control points")
    positions = tuple(point.u for point in points)
    if positions != tuple(sorted(positions)) or len(set(positions)) != len(positions):
        raise ValueError(f"{label} control points must have unique ascending u values")


def _validate_shared_track_counts(
    layers: tuple[SliceLayer, ...], bands: tuple[WallBand, ...]
) -> None:
    by_address = {ring.provenance: ring for layer in layers for ring in layer.rings}
    for band in bands:
        for track in band.tracks:
            counts = {by_address[address].sample_count for address in track.rings}
            if len(counts) > 1:
                raise ValueError("corresponding rings in a wall-band track need one sample count")


def _validate_optional_sha256(value: str, label: str) -> None:
    invalid_character = any(character not in "0123456789abcdef" for character in value)
    if value and (len(value) != 64 or invalid_character):
        raise ValueError(f"{label} SHA-256 must be 64 lowercase hexadecimal characters")


__all__ = [
    "HOLLOWS_IGNORE",
    "HOLLOWS_KEEP",
    "HOLLOWS_RULES",
    "MAX_EXTRA_WEAVES",
    "TOO_MANY_EXTRA_WEAVES",
    "TOP_LAYER_BELOW",
    "TOP_LAYER_NEAREST",
    "TOP_LAYER_RULES",
    "CurvePoint",
    "ExtraWeave",
    "FormWarning",
    "FormWarningCode",
    "LayerSpan",
    "MeshForm",
    "MeshHonesty",
    "Pattern",
    "Ring",
    "RingProvenance",
    "SeamPolicy",
    "SliceLayer",
    "SlicedForm",
    "UpAxis",
    "WallBand",
    "WallFace",
    "WallTrack",
    "WeaveSettings",
]
