"""Relief sculpture in, wall tiles out: the engine behind Tessellations.

A relief (a mesh with one sculpted face, or a height picture) is read as
heights over a wall.  The wall is cut into a grid, and each tile is written as
a mesh for Mesh Mode: a closed shape whose every level slice is one loop, so a
tile prints as one unbroken coil.  The front of the loop carries the relief.
The back is flat, or carries a groove that hangs the tile on a rail: a French
cleat's, whose top edge is cut at 45 degrees, or a square notch that sits on a
plain strip with square edges.  A hook that does not fit the tile is left off
and the tile is made flat, with a warning that says so.

Frames.  The wall: ``u`` to the right, ``v`` up, ``d`` out of the wall toward
the viewer.  A tile's file: X is the wall's ``v``, Y is ``d`` and Z is ``u``,
so the layers stack along the wall's width and the cleat groove is the same on
every layer.  A tile prints standing on its left edge and is turned a quarter
turn to hang.

Sizes.  The potter gives fired sizes.  The files hold printed (wet) sizes:
fired / (1 - shrinkage).  Coil width and layer height belong to the printer
and are never scaled.  The wall's size is the clay's own, from the outer edge
of the first tile to the outer edge of the last: the gaps lie between tiles
and there is none around them.

The coil.  Mesh Mode runs the middle of the coil along the mesh, so the clay
stands half a coil outside it.  Every face of a tile's mesh is therefore drawn
half a coil inside the clay it stands for, and a set of files is made for one
coil width.
"""

from __future__ import annotations

import math
import struct
import zlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np

from clayline import size_fields
from clayline.size_fields import GrowField

FloatArray = np.ndarray


class WallNotice(str):
    """Tag a note at its source. Printed sheets and saved facts still get plain text."""

    kind: str

    def __new__(cls, words: str, kind: str = "wall") -> WallNotice:
        result = super().__new__(cls, words)
        result.kind = kind
        return result


class GridLimit(str):
    """A printer limit that can be addressed by adding rows or columns.

    Keep the unrounded measurement alongside the existing message. Only the
    length on the bed and the height of the print depend on the tile count.
    """

    axis: str
    span_mm: float
    limit_mm: float

    def needed(self, plan: WallPlan) -> int:
        """The pitch includes one joint. Exact for rectangles, a first
        estimate for shapes that nest or have sloping edges."""

        job = plan.job
        count = job.columns if self.axis == "columns" else job.rows
        pitch = self.limit_mm + plan.joint
        if (
            self.axis == "rows"
            and job.shape == "diamond"
            and job.diamond_kind == "tall"
            and not is_smooth(job)
        ):
            # Tall diamonds have half rows at both ends. The wall comprises
            # rows - 1 climbs of half a pitch each (six_sided_tiles._diamond_rows).
            return max(count + 1, 1 + math.ceil(2.0 * plan.wall_h / pitch))
        return max(count + 1, math.ceil(count * (self.span_mm + plan.joint) / pitch))


# How a tile hangs: a French cleat, a square ledge on a plain strip, or a flat
# back (requested 2026-12-06: more than one kind of hanger).  A one-line tile
# is a single open line of clay along the tile's face on every layer, laid
# back and forth with no break between layers (requested 2026-12-06, and
# tried as an experiment): no back, no hanger, nothing checks that it stands.
DESIGNS = ("cleat", "ledge", "flat", "line")
# The designs that hang on a rail, and so have the rail's sizes.
HANGERS = ("cleat", "ledge")
# The edge of the tile, as it hangs, that stands on the bed while it prints
# (requested 2026-12-07).  The left edge is the one every tile stood on before.
EDGES = ("left", "bottom", "right", "top")
# A hanger's groove runs along the layers, so a cleat or ledge tile stands on
# its left or right edge only: on its bottom or top the groove would be laid
# over nothing.
HANGER_EDGES = ("left", "right")
# Alternate the edge it stands on (requested 2026-12-08): off, every other
# tile, or every other row stands on the edge a quarter turn from the one
# chosen, so its coil lines run the other way on the wall.  Offered on
# rectangles and level bricks, Flat and One-line tiles only (see
# :func:`alternate_refusal`).
ALTERNATES = ("off", "tiles", "rows")
# The edge a quarter turn from each: left with bottom, right with top.
TURNED_EDGE = {"left": "bottom", "bottom": "left", "right": "top", "top": "right"}
FILE_TYPES = ("obj", "stl")
# The shapes a wall is cut into (requested 2026-12-07, docs/plan-shaped-tiles.md).
# Rectangles keep their own path here; every other shape is a list of tiles
# worked out in clayline.shaped_tiles.  Only the shapes built are listed.
SHAPES = ("rectangle", "brick", "triangle", "hexagon", "diamond", "fish_scale")
# Level bricks: every other row moved half a tile along.  Leaning bricks: their
# end joints slanted, like the angled bricks in the dollar bill's pyramid.
BRICK_KINDS = ("level", "leaning")
# Tall diamonds stand on a flat at their top or bottom point; wide ones are the
# same blunt diamond turned a quarter, standing on a flat at a side (requested
# 2026-12-07).
DIAMOND_KINDS = ("tall", "wide")
# Tile sizes (requested 2026-12-07, docs/plan-shaped-tiles.md, section 9): all
# the same; in steps, the tiles near a point on the wall whole and those
# further out split into four smaller tiles, and four again; or smoothly, the
# tiles biggest at the point and smaller further out, each at its own angle.
TILE_SIZES = ("same", "steps", "smooth")
# The shapes whose tiles can come in steps: rectangles and level bricks, which
# split into smaller ones of themselves (requested 2026-12-07), and
# hexagons, triangles and leaning bricks, laid at the biggest size with each
# smaller size cut to its own part of the wall (requested 2026-12-08,
# clayline.graded_shapes).  Diamonds and fish scales stay one size: where
# the sizes meet some of their pieces stand on no edge, even joined.
GRADED_SHAPES = ("rectangle", "brick", "triangle", "hexagon")
# The shapes whose tiles can change size smoothly: rectangles and bricks, and
# hexagons, triangles and tall diamonds on a grid of their own (requested
# 2026-12-08).  Wide diamonds and fish scales stay one size, see
# :func:`smooths`.
SMOOTH_SHAPES = ("rectangle", "brick", "hexagon", "triangle", "diamond")
# The wall's outline (requested 2026-12-07, docs/plan-wall-outlines.md): the
# rectangle every wall had before, an oval filling the wall, the sculpture's
# own footprint, or one drawn by hand.  Every tile is cut by it.
OUTLINES = ("rectangle", "oval", "relief", "drawn")
# What a wall's print files lay inside each tile, in Mesh Mode's own words:
# nothing, ribs, or clay all through (requested 2026-12-08).
INTERIORS = ("hollow", "infill", "solid")
# Every tile, as it stands to print, is kept at least an inch shorter than the
# printer's bed both ways (requested 2026-12-07).
BED_MARGIN_MM = 25.4
MAX_FIELD_CELLS = 4_000_000
# A model is never read coarser than this, however large its faces are drawn.
LEAST_FIELD_CELLS = 1_000_000
# A picture has no depth of its own; this many coil widths stands in until the
# potter gives one.
PICTURE_DEPTH_COILS = 3.0
_SMALL_SPAN = 48
# The longest start of a file name, in bytes: Mesh Mode opens names of up to
# 120, and the longest ending a tile adds is the 15 of "-r001c001.gcode".
_STEM_BYTES = 105
# Tiles in steps add a suffix for each split, at most three of them: the
# longest ending is the 21 of "-r001c001-1-2-3.gcode".
_GRADED_STEM_BYTES = 99
# A tile an outline cuts in two or more has its second piece and on named
# with "-2" and so on: room is kept for three bytes more.
_CUT_STEM_BYTES = 3


@dataclass(frozen=True, eq=False)
class Relief:
    """Heights over the wall: 0 at the lowest point, 1 at the highest.

    ``heights[row, column]`` has row 0 at the bottom of the wall and column 0
    at its left.  Each value is the height at the middle of its cell.
    """

    heights: FloatArray
    aspect: float
    depth_per_width: float | None
    source: str
    name: str
    facts: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class TileJob:
    """What the potter chose.  Lengths are fired sizes unless they say printed."""

    wall_width_mm: float
    columns: int
    rows: int
    design: str = "cleat"
    joint_mm: float = 3.0
    shrinkage_percent: float = 0.0
    relief_depth_mm: float | None = None
    body_depth_mm: float | None = None
    coil_mm: float = 5.0  # printed
    layer_mm: float = 1.5  # printed
    lean_coils: float = 0.4
    rail_thickness_mm: float = 19.0
    rail_height_mm: float = 38.0
    rail_clearance_mm: float = 2.0
    profile: str = "potterbot-xl"
    # Which of the tile's edges, as it hangs, stands on the bed (EDGES).
    stand_on: str = "left"
    # Every other tile or row standing on the edge a quarter turn from
    # ``stand_on`` (ALTERNATES, requested 2026-12-08).  Read only where it is
    # offered: anywhere else it is off.
    alternate: str = "off"
    # A one-line tile's brackets: at each end of every layer the line turns
    # and runs straight back this far behind the face, so the tile stands
    # while it prints.  They are wired off once it is firm.  Read for the
    # one-line tile only.
    brackets: bool = True
    bracket_mm: float = 30.0
    # The most the wall's Weaves and Images move a tile's face in towards the
    # wall and out from it, printed (clayline.wall_pattern.pattern_swing).
    swing_in_mm: float = 0.0  # printed
    swing_out_mm: float = 0.0  # printed
    # The shape of the tiles (SHAPES), and for bricks which kind (BRICK_KINDS)
    # and a leaning brick's lean in degrees from upright: positive leans right,
    # negative left, None for the 30 it starts at.  A rectangle wall never
    # reads the last two.
    shape: str = "rectangle"
    brick_kind: str = "level"
    brick_angle_deg: float | None = None
    # The flat a triangle's tips or a diamond's top and bottom points are
    # cut to, fired; None for the least that prints, four coils (requested
    # 2026-12-07: blunt diamonds, triangles with flat tips).
    point_flat_mm: float | None = None
    # For diamonds, which kind (DIAMOND_KINDS); every other shape never reads it.
    diamond_kind: str = "tall"
    # Tile sizes (TILE_SIZES), the point the biggest tiles grow around and
    # how far out the smallest start, as shares of the wall (across, up, and
    # the ring's reach as a share of the wall's width), and how many sizes,
    # 1 to 4, or None for the most that print.  Read only for tiles in steps
    # with a point placed: every other wall is built as before.
    tile_sizes: str = "same"
    grow_point: tuple[float, float, float] | None = None
    # Places where the tiles are biggest, any number and any kind
    # (clayline.size_fields, requested 2026-12-08).  Sent, they are read in
    # place of the point; places that are exactly one dot are that point.
    grow_fields: tuple[GrowField, ...] | None = None
    sizes: int | None = None
    # The wall's outline (OUTLINES).  A drawn one's points are (across, up)
    # pairs, fired mm from the wall's bottom left, and the line between them
    # is straight or smoothly curved.  Read only for a drawn outline.
    outline: str = "rectangle"
    outline_points: tuple[tuple[float, float], ...] | None = None
    outline_smooth: bool = False
    # A drawn outline's shapes, made with Draw in Clay's shape tools in the
    # Outline view (requested 2026-12-08): each a dict as a place for big
    # tiles is (docs/plan-size-fields-and-outline-shapes.md, section 1,
    # without its reach), in shares of the wall's width and height, joined
    # with the points where they overlap (clayline.wall_outlines.shape_points).
    # None for none, as on every outline but a drawn one.
    outline_shapes: tuple[dict[str, Any], ...] | None = None
    # Openings in the wall (requested 2026-12-08: switches, sockets, mirrors
    # and windows; clayline.wall_openings): each a dict with its kind (box,
    # oval or polygon), its left, bottom, width, height and turn in fired
    # millimetres from the wall's bottom left, its sides and its round.  They
    # never stretch, and are read with every outline.  None for none.
    openings: tuple[dict[str, Any], ...] | None = None
    # Tiles left out (requested 2026-12-08): one (across, up) point each, in
    # shares of the wall's width and height; the tile within half a joint of
    # it is left out once every cut and join is made.  None for none.
    gaps: tuple[tuple[float, float], ...] | None = None
    # Tiles that change size smoothly (requested 2026-12-07): the smallest
    # tile's width, fired, or None for half the biggest.  Read only then.
    smallest_mm: float | None = None
    # Up the tile (requested 2026-12-08): how far up each tile, from its
    # lowest edge as it hangs, the top edge of its rail sits, fired; None for
    # auto, where each row's rail sits where the most of its tiles and part
    # tiles keep a groove.  Read only for a cleat or ledge.
    rail_up_mm: float | None = None
    # The wall's own Inside for its print files, kept apart from a pot's in
    # Mesh Mode (requested 2026-12-08: tiles print no bottom unless asked;
    # docs/plan-size-fields-and-outline-shapes.md, 7b): how many layers close
    # the edge each tile stands on, what is laid inside it (INTERIORS), how
    # many close its last edge under ribs, supports, and one unbroken line up
    # each tile.  The tile maker never reads them; the save and the clay count
    # do.
    bottom_layers: int = 0
    interior: str = "hollow"
    roof_layers: int = 0
    supports: bool = False
    vase: bool = False
    # How each Weave and each Image is laid (clayline.same_pattern.LAYS), Weave
    # 1 first: across the whole wall, or the same on every tile, nudged to
    # repeat every pitch (requested 2026-12-08; each its own, 2026-12-09).  A
    # missing one is across.  Never read where the tiles change size smoothly.
    weave_lays: tuple[str, ...] = ()
    image_lays: tuple[str, ...] = ()
    # How each Weave's and each Image's Skip layers and fades count
    # (clayline.same_pattern.SKIPS), Weave 1 first: on each tile, from the
    # edge it stands on, or along the whole wall, from the wall's edge
    # (requested 2026-12-10).  A missing one counts on each tile.  Never read
    # where the tiles change size smoothly, nor in Vase mode.
    weave_skips: tuple[str, ...] = ()
    image_skips: tuple[str, ...] = ()
    # Each tile's own settings, by tile name (requested 2026-12-09): for each
    # Weave and Image by number, the fields the tile changes, as a pattern's
    # JSON names them, and ``lay`` for its own choice
    # (clayline.same_pattern.read_tile_settings).  None for none.  The tile
    # maker reads only which frame each tile's note holds.
    tile_settings: dict[str, Any] | None = None
    # The most the wall may stand out from the wall it hangs on, fired, or
    # None to stand out as far as its Weaves and Images ask (requested
    # 2026-12-08: Stands out at most).  The tile maker never reads it: the
    # wall's Weaves and Images are pressed in proportion to fit it before the
    # wall is planned, and ``pressed`` is the share of their Amplitudes kept,
    # 1 where nothing was pressed.  Worked out, never sent.
    stand_out_mm: float | None = None
    pressed: float = 1.0
    # New Smooth layouts can fit the smallest tiles to the actual outline.
    # Older projects with no explicit width keep their original grid.
    smooth_fit: bool = False


@dataclass(frozen=True, slots=True)
class EdgeChannel:
    """The span covered by a rail on a cropped tile, in printed mm.

    A channel can clear a rail even where it no longer has both lips. The
    last layers may need to slope away from the wall as the edge runs out.
    """

    left: float
    right: float
    taper_at: float | None
    refill_at: float
    supported: bool


@dataclass(frozen=True)
class Tile:
    """One tile of a shaped wall: its name, row and column counted along its row,
    its outline on the wall (printed mm from the wall's bottom left, counter-
    clockwise), the edge it stands on to print, and whether it is a part tile
    cut at the wall's side."""

    name: str
    row: int
    column: int
    outline: tuple[tuple[float, float], ...]
    edge: str
    part: bool = False
    # On a wall of tiles in steps, how many times the tile was split from a
    # tile of the big grid: 0 for a whole one.
    size: int = 0
    # A piece the wall's outline cut: the outline of the whole tile it was
    # cut from, whose groove it keeps when it holds it.  None for a tile the
    # outline did not cut (clayline.wall_outlines).
    cut_from: tuple[tuple[float, float], ...] | None = None
    # On a wall whose tiles change size smoothly, the turn from the print to
    # the wall, in degrees: the way the layers run on the wall, counter-
    # clockwise from its right, so the left edge is 90, the bottom 180, the
    # right 270 and the top 0 (docs/plan-shaped-tiles.md, section 5).  So too
    # for a piece in steps, cut to fit where sizes meet, that stands on a
    # slanted side of its own (clayline.graded_shapes).  None for every other
    # tile, standing on ``edge`` as a quarter turn.
    angle: float | None = None
    # Uniform shaped rows can slide their rail within the shared straight
    # band. These are results of the outline cut, never project settings.
    rail_shift: float = 0.0
    edge_channel: EdgeChannel | None = None

    @property
    def box(self) -> tuple[float, float, float, float]:
        """Its left, bottom, width and height on the wall."""

        us = [point[0] for point in self.outline]
        vs = [point[1] for point in self.outline]
        return min(us), min(vs), max(us) - min(us), max(vs) - min(vs)


@dataclass(frozen=True, eq=False)
class WallPlan:
    """A job worked out in printed millimetres, with what stops it, if anything.

    ``job`` is the job as it is built.  A hanger that does not fit the tiles
    is left off and they are made flat: ``design_asked`` keeps the design that
    was chosen and ``warnings`` say why it was left off.  ``hanger_needs`` is
    what the cleat or ledge asked for needs from the tiles, printed: the least
    tile height, the least tile depth and the thinnest rail it can bear on.
    None when Flat or the one-line tile was asked for.

    The sizes are the wall's as it hangs.  ``back`` is the tile's back as the
    tile is built, standing on the edge the job chose (:func:`print_frame`).
    """

    job: TileJob
    relief: Relief
    grow: float
    wall_w: float
    wall_h: float
    pitch_u: float
    pitch_v: float
    joint: float
    tile_w: float
    tile_h: float
    relief_depth: float
    body: float
    floor: float
    back: FloatArray
    rail_seat: float | None
    heights: FloatArray
    problems: tuple[str, ...]
    warnings: tuple[str, ...] = ()
    design_asked: str = ""
    hanger_needs: tuple[float, float, float] | None = None
    # A shaped wall's tiles (clayline.shaped_tiles).  Empty for rectangles,
    # which keep their grid.
    tiles: tuple[Tile, ...] = ()
    # A whole tile's width and height on the wall, printed, for a shaped wall.
    whole: tuple[float, float] | None = None
    # On a cleat or ledge wall of tiles in steps, each size's own back and rail
    # seat, the biggest first, as a wall of only that size would have them;
    # None for a size too short for the hanger, which has a flat back
    # (requested 2026-12-07: each tile hangs on a short rail of its own).
    # Empty on every other wall, whose tiles share ``back`` and ``rail_seat``.
    backs: tuple[FloatArray | None, ...] = ()
    rail_seats: tuple[float | None, ...] = ()
    # On a cleat or ledge wall cut by an outline, each row's own back and rail
    # seat where its rail sits lower than the wall's, so more of its part
    # tiles keep a groove (requested 2026-12-08); None for a row whose tiles
    # share ``back`` and ``rail_seat``.  Empty when every row shares them.
    row_backs: tuple[FloatArray | None, ...] = ()
    row_seats: tuple[float | None, ...] = ()
    # What is said beside Up the tile about a height typed there: why the
    # tiles cannot hold it (the wall is then built with its rails where auto
    # puts them), or which smaller tiles in steps keep auto's.  Empty for none.
    rail_up_note: str = ""
    # The wall's outline, printed, counter-clockwise; None for the rectangle.
    # The tiles whose pieces it left out, and those joined to a neighbour.
    outline: FloatArray | None = None
    left_out: tuple[str, ...] = ()
    joined: tuple[str, ...] = ()
    # Every part of an outline of drawn shapes that don't touch, each
    # counter-clockwise, bottom first, the first being ``outline``
    # (requested 2026-12-08); empty for an outline of one part.
    outline_parts: tuple[FloatArray, ...] = ()
    # With Alternate on (requested 2026-12-08): the whole tiles too small to
    # print on their place's edge, which stand on the chosen edge, and the
    # sentence that says so; and on a plain grid, the wall planned wholly on
    # each edge its tiles stand on, which builds each of them.
    kept: tuple[str, ...] = ()
    kept_says: str = ""
    edge_plans: tuple[tuple[str, WallPlan], ...] = ()
    # With the Weaves and Images the same on every tile (requested
    # 2026-12-08), the wall's two steps as it hangs
    # (clayline.same_pattern.Lattice): each tile's pattern frame is one cell
    # of them.  None while they run across the wall.
    lay: Any = None
    # How the wall lays its Weaves and Images tile by tile, with the pattern
    # sent (clayline.same_pattern.Laying, requested 2026-12-09), or None where
    # every one is across the wall and no tile has settings of its own.
    laying: Any = None
    # The wall's openings as they cut it, joined where they overlap, printed,
    # counter-clockwise, each with the numbers of the openings in it, from 1
    # (requested 2026-12-08); the tiles split round them, the strips joined to
    # a tile beside them (each strip's tile and the tile that took it), the
    # tiles wholly inside them, and the words said beside each opening by its
    # number.  Empty for none.
    holes: tuple[tuple[FloatArray, tuple[int, ...]], ...] = ()
    opening_split: tuple[str, ...] = ()
    opening_joined: tuple[tuple[str, str], ...] = ()
    opening_covered: tuple[str, ...] = ()
    opening_says: tuple[tuple[int, str], ...] = ()
    # The tiles the potter left out (requested 2026-12-08), kept for the Wall
    # view and the sheet but never built or counted, and the gap points no
    # tile holds any more, by their place in the job's list.
    gap_tiles: tuple[Tile, ...] = ()
    gap_numbers: tuple[int, ...] = ()
    gaps_gone: tuple[int, ...] = ()
    # Every gap point each tile left out holds, by its place in the job's list.
    gap_held: tuple[tuple[int, ...], ...] = ()
    smooth_smallest_mm: float | None = None

    @property
    def ok(self) -> bool:
        return not self.problems

    @property
    def one_line(self) -> bool:
        return self.job.design == "line"

    @property
    def bracket_printed(self) -> float | None:
        """How far a one-line tile's brackets run back behind its face, printed;
        None for any tile without them."""

        if not (self.one_line and self.job.brackets):
            return None
        return self.job.bracket_mm * self.grow

    @property
    def print_size(self) -> tuple[float, float]:
        """A tile's length along each layer and its height up the print, printed."""

        if self.job.stand_on in ("bottom", "top"):
            return self.tile_w, self.tile_h
        return self.tile_h, self.tile_w

    def fired(self, printed_mm: float) -> float:
        # Growing a size and shrinking it back leaves it a hair off, and a tile
        # exactly 123.5 mm wide must read the same whatever shrinkage is typed.
        return round(float(printed_mm) / self.grow, 9)

    def tile_left(self, column: int) -> float:
        return column * self.pitch_u

    def tile_bottom(self, row: int) -> float:
        return row * self.pitch_v

    def tile_at(self, row: int, column: int) -> Tile:
        """A shaped wall's tile at ``row`` and ``column``, counted along its row."""

        for tile in self.tiles:
            if tile.row == row and tile.column == column:
                return tile
        raise ValueError("That tile is not on this wall.")

    def tile_name(self, row: int, column: int) -> str:
        if self.tiles:
            return self.tile_at(row, column).name
        digits = max(2, len(str(max(self.job.rows, self.job.columns))))
        return f"r{row + 1:0{digits}d}c{column + 1:0{digits}d}"


@dataclass(frozen=True, eq=False)
class TileMesh:
    """One tile as its file will hold it, standing on the edge it prints on."""

    row: int
    column: int
    name: str
    vertices: FloatArray
    faces: np.ndarray
    facts: dict[str, Any]
    # Where the tile sits on its wall, as its file says it
    # (clayline.wall_pattern.frame_note).
    note: str = ""
    # The edge of the tile, as it hangs, that stands on the bed.
    edge: str = "left"


# ------------------------------------------------------------ reading a relief


def relief_from_mesh(
    path: str | Path,
    *,
    flip: bool = False,
    turns: int = 0,
    max_cells: int = MAX_FIELD_CELLS,
) -> Relief:
    """Read a relief sculpture's mesh as heights over its own back.

    The thinnest way through the model is taken as its depth, and its flat
    side as its back.  ``flip`` faces it the other way; ``turns`` are quarter
    turns to the left as the viewer sees them.
    """

    source = Path(path).expanduser().resolve()
    triangles = _mesh_triangles(source)
    wall, facts = _stand_on_wall(triangles, flip=flip, turns=turns)
    width = float(wall[:, :, 0].max())
    height = float(wall[:, :, 1].max())
    if width <= 0.0 or height <= 0.0:
        raise ValueError("This model is flat on its edge: there is no face to read a relief from.")

    # As fine as the model's own triangles, and never coarse: a model drawn
    # with a few large faces still has narrow shapes on it, and a cell takes
    # its height from its middle alone.  A small wall averages it back down.
    edges = np.linalg.norm(wall[:, 1, :2] - wall[:, 0, :2], axis=1)
    detail = float(np.median(edges[edges > 0.0])) if np.any(edges > 0.0) else width
    cells = (width / (detail / 4.0)) * (height / (detail / 4.0))
    cells = min(float(max_cells), max(cells, float(LEAST_FIELD_CELLS)))
    columns = max(16, round(math.sqrt(cells * width / height)))
    rows = max(16, round(columns * height / width))

    highest = _highest(wall, columns, rows, width, height)
    covered = np.isfinite(highest)
    # A back is flat when most of the model's own outline lies on it, whatever
    # shape that outline has.
    outline = float(covered.mean()) * width * height
    facts["flat_back"] = bool(facts.pop("flat_area") > 0.5 * outline)
    # The model's own footprint on its back, for a wall that follows it
    # (requested 2026-12-07); None when it is the model's box.
    from clayline.wall_outlines import footprint

    facts["footprint"] = footprint(covered)
    # Outside the model's own outline there is only the wall.
    highest = np.where(covered, highest, 0.0)
    low = float(highest.min())
    high = float(highest.max())
    span = high - low
    if span <= 1e-9 * width:
        raise ValueError(
            "This model is flat: nothing on it stands out from the rest, "
            "so there is no relief to read."
        )
    heights = ((highest - low) / span).astype(np.float32)
    heights.setflags(write=False)
    facts.update(
        {
            "triangles": len(triangles),
            "cells": [int(columns), int(rows)],
            "covered": float(covered.mean()),
            "size_as_modelled": [width, height, high],
            "under_lowest_as_modelled": low,
        }
    )
    return Relief(
        heights=heights,
        aspect=height / width,
        depth_per_width=span / width,
        source="mesh",
        name=source.stem,
        facts=facts,
    )


def relief_from_image(data: bytes, *, name: str = "picture") -> Relief:
    """Read a picture as heights: its darkest is the lowest, its lightest the highest."""

    import base64

    from clayline.image_relief import MAX_SOURCE_BYTES, SOURCE_TOO_LARGE, _source_data

    if len(data) > MAX_SOURCE_BYTES:
        raise ValueError(SOURCE_TOO_LARGE)
    if not data:
        raise ValueError("That picture is empty.")
    # Read here and now, past the shelf Mesh Mode keeps its own Images on: a
    # relief is read once, and would push a pattern's pictures off it.
    signed, alpha = _source_data.__wrapped__(None, base64.b64encode(data).decode("ascii"))
    # ``signed`` runs -1 (black) to 1 (white) and is already faded by ``alpha``.
    level = (np.asarray(signed, dtype=np.float64) + np.asarray(alpha, dtype=np.float64)) / 2.0
    level = level[::-1]
    while level.size > MAX_FIELD_CELLS:
        if min(level.shape) < 2:
            # One pixel across cannot be halved, and is no relief.
            raise ValueError("That picture is too narrow to read as a relief.")
        level = _shrunk(level, 2)
    low = float(level.min())
    span = float(level.max()) - low
    heights = (
        ((level - low) / span).astype(np.float32)
        if span > 0.0
        else np.zeros(level.shape, dtype=np.float32)
    )
    heights.setflags(write=False)
    rows, columns = heights.shape
    return Relief(
        heights=heights,
        aspect=rows / columns,
        depth_per_width=None,
        source="image",
        name=name,
        facts={"cells": [int(columns), int(rows)]},
    )


def blank_relief(aspect: float, *, name: str = "wall") -> Relief:
    """A flat relief, ``aspect`` times as tall as it is wide: a wall with nothing on it yet.

    Its tiles are plain until the wall is given Weaves or Images.
    """

    if not (math.isfinite(aspect) and aspect > 0.0):
        raise ValueError("A wall needs a width and a height of more than zero.")
    return Relief(
        heights=np.zeros((8, 8), dtype=np.float64),
        aspect=float(aspect),
        depth_per_width=0.0,
        source="blank",
        name=name,
    )


def _mesh_triangles(source: Path) -> FloatArray:
    import trimesh

    from clayline.mesh import MAX_TRIANGLES, SUPPORTED_MESH_FORMATS

    if not source.is_file():
        raise ValueError(f"mesh file does not exist: {source}")
    kind = source.suffix.lower().removeprefix(".")
    if kind not in SUPPORTED_MESH_FORMATS:
        choices = ", ".join(sorted(SUPPORTED_MESH_FORMATS))
        raise ValueError(f"unsupported mesh format '.{kind}'; use {choices}")
    try:
        scene = trimesh.load_scene(source, process=False)
        for geometry in scene.geometry.values():
            geometry.visual = trimesh.visual.color.ColorVisuals(mesh=geometry)
        parts = [part for part in scene.dump() if isinstance(part, trimesh.Trimesh)]
        blocks = [
            np.asarray(part.vertices, dtype=np.float64)[np.asarray(part.faces, dtype=np.int64)]
            for part in parts
            if len(part.faces)
        ]
    except Exception as exc:
        raise ValueError(f"could not parse {source.name} as {kind.upper()}: {exc}") from exc
    if not blocks:
        raise ValueError(f"mesh contains no triangle faces: {source}")
    triangles = np.concatenate(blocks)
    if len(triangles) > MAX_TRIANGLES:
        raise ValueError(
            f"mesh has {len(triangles):,} triangles; Clayline accepts up to {MAX_TRIANGLES:,}."
        )
    if not np.isfinite(triangles).all():
        raise ValueError("mesh contains NaN or infinite vertex coordinates")
    return triangles


# Which model axis becomes the wall's u, v and d, and its sign, for a relief
# that is thinnest along the keyed axis and faces its + (True) or - side.
# Every row is a turn of the model, never a mirror image.
_WALL_AXES: dict[tuple[int, bool], tuple[tuple[int, float], ...]] = {
    (2, True): ((0, 1.0), (1, 1.0), (2, 1.0)),
    (2, False): ((0, -1.0), (1, 1.0), (2, -1.0)),
    (1, True): ((0, -1.0), (2, 1.0), (1, 1.0)),
    (1, False): ((0, 1.0), (2, 1.0), (1, -1.0)),
    (0, True): ((1, 1.0), (2, 1.0), (0, 1.0)),
    (0, False): ((1, -1.0), (2, 1.0), (0, -1.0)),
}


def _stand_on_wall(
    triangles: FloatArray, *, flip: bool, turns: int
) -> tuple[FloatArray, dict[str, Any]]:
    """Turn the model so its back is the wall: u right, v up, d toward the viewer."""

    points = triangles.reshape(-1, 3)
    low = points.min(axis=0)
    high = points.max(axis=0)
    extent = high - low
    if float(extent.max()) <= 0.0:
        raise ValueError("This model has no size.")
    axis = int(np.argmin(extent))
    edge_a = triangles[:, 1] - triangles[:, 0]
    edge_b = triangles[:, 2] - triangles[:, 0]
    area = 0.5 * np.linalg.norm(np.cross(edge_a, edge_b), axis=1)
    near = 1e-4 * float(extent.max())
    depth = triangles[:, :, axis]
    flat_low = float(area[np.abs(depth - low[axis]).max(axis=1) <= near].sum())
    flat_high = float(area[np.abs(depth - high[axis]).max(axis=1) <= near].sum())
    # The flatter side is the back, so the relief faces the other one.
    faces_plus = flat_low >= flat_high
    if flip:
        faces_plus = not faces_plus
    (iu, su), (iv, sv), (idp, sd) = _WALL_AXES[(axis, faces_plus)]
    wall = np.stack(
        (su * triangles[:, :, iu], sv * triangles[:, :, iv], sd * triangles[:, :, idp]), axis=2
    )
    for _ in range(int(turns) % 4):
        wall = np.stack((-wall[:, :, 1], wall[:, :, 0], wall[:, :, 2]), axis=2)
    wall -= wall.reshape(-1, 3).min(axis=0)
    facts = {
        "thin_axis": "xyz"[axis],
        "faces_plus": bool(faces_plus),
        # How much of the flatter side lies flat, for the reader to hold
        # against the model's outline once it has one.
        "flat_area": max(flat_low, flat_high),
    }
    return wall, facts


def _highest(wall: FloatArray, columns: int, rows: int, width: float, height: float) -> FloatArray:
    """The highest surface over the middle of each cell; ``-inf`` where there is none."""

    x = wall[:, :, 0] * (columns / width) - 0.5
    y = wall[:, :, 1] * (rows / height) - 0.5
    z = wall[:, :, 2]
    i0 = np.maximum(np.ceil(x.min(axis=1) - 1e-9), 0).astype(np.int64)
    i1 = np.minimum(np.floor(x.max(axis=1) + 1e-9), columns - 1).astype(np.int64)
    j0 = np.maximum(np.ceil(y.min(axis=1) - 1e-9), 0).astype(np.int64)
    j1 = np.minimum(np.floor(y.max(axis=1) + 1e-9), rows - 1).astype(np.int64)
    den = (y[:, 1] - y[:, 2]) * (x[:, 0] - x[:, 2]) + (x[:, 2] - x[:, 1]) * (y[:, 0] - y[:, 2])
    usable = (i1 >= i0) & (j1 >= j0) & (np.abs(den) > 1e-12)
    span = np.maximum(i1 - i0, j1 - j0) + 1
    out = np.full(rows * columns, -np.inf)

    def splat(pick: np.ndarray, px: np.ndarray, py: np.ndarray, *, alone: bool = False) -> None:
        def corner(values: np.ndarray, k: int) -> np.ndarray:
            return values[pick, k][:, None, None]

        x0, x1, x2 = (corner(x, k) for k in range(3))
        y0, y1, y2 = (corner(y, k) for k in range(3))
        scale = 1.0 / den[pick][:, None, None]
        a = ((y1 - y2) * (px - x2) + (x2 - x1) * (py - y2)) * scale
        b = ((y2 - y0) * (px - x2) + (x0 - x2) * (py - y2)) * scale
        c = 1.0 - a - b
        inside = (
            (a >= -1e-7)
            & (b >= -1e-7)
            & (c >= -1e-7)
            & (px <= i1[pick][:, None, None])
            & (py <= j1[pick][:, None, None])
        )
        level = a * corner(z, 0) + b * corner(z, 1) + c * corner(z, 2)
        cell = np.broadcast_to(py * columns + px, inside.shape)[inside]
        if alone:
            # One triangle names each cell once, so the plain way is the quick one.
            out[cell] = np.maximum(out[cell], level[inside])
        else:
            np.maximum.at(out, cell, level[inside])

    previous = 0
    for size in (1, 2, 4, 8, 16, _SMALL_SPAN):
        group = np.flatnonzero(usable & (span <= size) & (span > previous))
        previous = size
        step = max(1, 1_500_000 // (size * size))
        reach = np.arange(size)
        for start in range(0, len(group), step):
            pick = group[start : start + step]
            splat(
                pick,
                i0[pick][:, None, None] + reach[None, None, :],
                j0[pick][:, None, None] + reach[None, :, None],
            )
    for one in np.flatnonzero(usable & (span > _SMALL_SPAN)):
        pick = np.array([one])
        splat(
            pick,
            np.arange(i0[one], i1[one] + 1)[None, None, :],
            np.arange(j0[one], j1[one] + 1)[None, :, None],
            alone=True,
        )
    return out.reshape(rows, columns)


def _shrunk(grid: FloatArray, factor: int) -> FloatArray:
    """The grid at 1/``factor`` the detail, each new cell the mean of the old ones."""

    rows = (grid.shape[0] // factor) * factor
    columns = (grid.shape[1] // factor) * factor
    if rows < factor or columns < factor:
        return grid
    cut = grid[:rows, :columns]
    return cut.reshape(rows // factor, factor, columns // factor, factor).mean(axis=(1, 3))


def _sample(grid: FloatArray, across: FloatArray, up: FloatArray) -> FloatArray:
    """Heights at fractions ``across`` and ``up`` of the wall, blended between cells."""

    rows, columns = grid.shape
    x = np.clip(across * columns - 0.5, 0.0, columns - 1.0)
    y = np.clip(up * rows - 0.5, 0.0, rows - 1.0)
    x0 = np.floor(x).astype(np.intp)
    y0 = np.floor(y).astype(np.intp)
    x1 = np.minimum(x0 + 1, columns - 1)
    y1 = np.minimum(y0 + 1, rows - 1)
    fx = x - x0
    fy = y - y0
    lower = grid[y0, x0] * (1.0 - fx) + grid[y0, x1] * fx
    upper = grid[y1, x0] * (1.0 - fx) + grid[y1, x1] * fx
    return lower * (1.0 - fy) + upper * fy


# ------------------------------------------------------------ planning a wall


def grid_for_tile_size(
    wall_width_mm: float,
    wall_height_mm: float,
    tile_width_mm: float,
    tile_height_mm: float,
    joint_mm: float = 0.0,
) -> tuple[int, int]:
    """The whole number of tiles across and up that comes nearest a wanted tile size.

    A wall of n tiles has n - 1 gaps, so it is one gap short of n tiles each
    with a gap beside it.
    """

    if min(wall_width_mm, wall_height_mm, tile_width_mm, tile_height_mm) <= 0.0:
        raise ValueError("Sizes must be more than zero.")
    if joint_mm < 0.0:
        raise ValueError("The gap between tiles cannot be less than zero.")
    return (
        max(1, round((wall_width_mm + joint_mm) / (tile_width_mm + joint_mm))),
        max(1, round((wall_height_mm + joint_mm) / (tile_height_mm + joint_mm))),
    )


def _and(words: Sequence[str]) -> str:
    """Words said as a list: "a", "a and b", "a, b and c"."""

    if len(words) < 2:
        return "".join(words)
    return ", ".join(words[:-1]) + " and " + words[-1]


def _turned(back: _Back, height: float) -> _Back:
    """A back read the other way up a tile ``height`` tall: a tile standing on
    its right edge is built from its top edge down."""

    turned = back.points[::-1].copy()
    turned[:, 0] = height - turned[:, 0]
    return replace(back, points=turned)


def step_heights(pitch_v: float, joint: float, tiles: Sequence[Tile]) -> list[float]:
    """Each size's height on a wall of tiles in steps, printed, the biggest
    first: split once, a tile is half as tall, less the gap kept between."""

    deepest = max((tile.size for tile in tiles), default=0)
    return [pitch_v / 2.0**size - joint for size in range(deepest + 1)]


def back_for(plan: WallPlan, tile: Tile) -> FloatArray | None:
    """The back a cleat or ledge tile is built with, as it stands to print;
    None for a tile with a plain straight back, half a coil out.

    A tile in steps has its own size's back, or a straight one where its size
    is too short for the hanger; every other hanger tile shares the plan's."""

    if plan.one_line or plan.job.design not in HANGERS:
        return None
    if plan.backs:
        return plan.backs[tile.size]
    if plan.row_backs and plan.row_backs[tile.row] is not None:
        return plan.row_backs[tile.row]
    return plan.back


def seat_for(plan: WallPlan, tile: Tile) -> float | None:
    """How far up its whole tile, from the whole tile's bottom, the top edge of
    a tile's rail sits, printed: its size's on a wall of tiles in steps, its
    row's where that row's rail was moved, else the wall's.  None for a tile
    with no hanger."""

    if plan.rail_seats:
        return plan.rail_seats[tile.size]
    if plan.row_seats and plan.row_seats[tile.row] is not None:
        return plan.row_seats[tile.row]
    return plan.rail_seat


def _least(mm: float) -> str:
    """A least size as a sentence names it: rounded up to the half millimetre
    the page's boxes step by, so the number named is one that is taken."""

    return f"{math.ceil(mm * 2.0 - 1e-6) / 2.0:g}"


def _short(mm: float) -> str:
    """A size that fell short, rounded down the same way, so it never reads as enough."""

    return f"{math.floor(max(mm, 0.0) * 2.0 + 1e-6) / 2.0:g}"


def _over(mm: float) -> str:
    """A size that is too large, rounded up, so it never reads as one that fits."""

    return f"{math.ceil(mm - 1e-6):.0f}"


@dataclass(frozen=True)
class _Back:
    """A tile's back, printed: the coil's middle up it, bottom corner to top
    corner; how deep it is cut into the tile; the depth a one-line tile is
    given (every other tile left to follow is as deep as the least that
    prints); and how far up the tile its rail's top edge sits."""

    points: FloatArray
    depth: float
    body: float
    seat: float | None = None


@dataclass(frozen=True)
class _Hook:
    """A hanger's sizes, printed, worked out from its rail and the coil width.

    ``groove`` is how deep the groove is cut into the tile's back and
    ``opening`` how tall it is; ``thinnest`` the thinnest rail a cleat's
    sloped hook bears on (none for a ledge); ``notch`` whether the back has a
    square notch instead, as a ledge has and as a cleat has on a rail too thin
    for its hook; and ``need`` the least tile height that holds the groove
    with a coil of clay below and above it.  ``top`` and
    ``lip`` are the bands of clay a tile tall enough gets above and below the
    groove; a shorter tile keeps its hanger with thinner bands, down to a coil
    each (requested 2026-12-07: a tile a millimetre short kept no cleat).  The
    rest are the parts the back is drawn from.
    """

    thickness: float
    rail: float
    slack: float
    groove: float
    top: float
    lip: float
    tip: float
    thinnest: float
    need: float
    opening: float
    notch: bool


def _hook(job: TileJob, grow: float) -> _Hook:
    """What a cleat or a ledge on this rail asks of its tiles, printed.

    The tile maker reads its sizes here, and so does the line on the page that
    says what the hanger needs (requested 2026-12-06), so the two always agree.
    """

    coil = job.coil_mm
    thickness = job.rail_thickness_mm * grow
    rail = job.rail_height_mm * grow
    slack = job.rail_clearance_mm * grow
    top = 2.5 * coil
    lip = 2.0 * coil
    tip = 2.0 * coil
    # A cleat's sloped face starts where its blunt tip ends, so the rail bears
    # on it only by what it is thicker than the tip.  The room left around the
    # rail is no part of that.
    thinnest = tip + 0.5 * coil if job.design == "cleat" else 0.0
    notch = job.design != "cleat" or thickness < thinnest - 1e-9
    if notch:
        # A square notch whose flat top rests on the rail's top edge: a
        # ledge's, and a cleat's on a rail too thin for its sloped hook, so a
        # cleat is never left off for its rail (requested 2026-12-07).  It is
        # cut at least a coil deep and a coil tall, so the coil can turn into
        # it and out again however small the rail; room over the rail does no
        # harm, as the tile hangs by the notch's top.
        groove = max(thickness + slack, coil)
        opening = max(rail + slack, coil)
        need = coil + opening + coil
    else:
        groove = thickness + slack
        opening = rail + slack
        need = coil + opening + (groove - tip) + coil
    return _Hook(thickness, rail, slack, groove, top, lip, tip, thinnest, need, opening, notch)


# The least a groove's lip and the band above it are laid past one coil,
# printed: a hair, far finer than any coil, so the coil's run down to the wall
# and its run back out are never one line (:func:`_hanger`).
_FOLD_MM = 0.01


def _hanger(job: TileJob, tile_h: float, grow: float) -> tuple[_Back | None, str]:
    """The back that hangs a tile ``tile_h`` tall on its rail, or why it does not fit.

    Every length is printed.  A cleat's groove hooks over a rail whose top
    edge is cut at 45 degrees; a ledge's square notch sits on a plain strip
    with square edges, and so does a cleat's on a rail too thin for its hook.
    Both have a lip below the groove, so the tile's foot stands on the wall,
    and a band of clay above it.  Answers with the back
    and no words, or with no back and a sentence for the page that says what
    keeps the hanger.
    """

    design = job.design
    coil = job.coil_mm
    half = coil / 2.0
    hook = _hook(job, grow)
    thickness = hook.thickness
    groove = hook.groove
    top = hook.top
    tip = hook.tip
    need = hook.need
    if tile_h < need - 1e-9:
        return None, (
            f"A {design} on this rail needs tiles at least {_least(need / grow)} mm tall, and "
            f"these are {_short(tile_h / grow)} mm, so they are flat for now. Fewer rows or "
            f"a shorter rail brings the {design} back."
        )
    height = max(tile_h, need)
    # The band above the groove gives way first to a tile short of the full
    # bands, down to a coil, and the lip below takes what is left.
    full = need - 2.0 * coil + hook.lip + top
    opening = hook.opening
    if height < full - 1e-9:
        spare = height - need
        # A lip or a band exactly a coil long would lay the coil's run down to
        # the wall and its run back out into the groove on one line, which
        # cannot be drawn.  A tile exactly as tall as its hanger needs takes
        # the hair they need from the room round the rail instead (requested
        # 2026-12-07: such a tile planned but could not be drawn).
        short = max(0.0, _FOLD_MM - spare)
        opening -= short
        spare += short
        top = coil + spare * (top - coil) / (top - coil + hook.lip - coil)
    body = groove + 3.0 * coil
    if not hook.notch:
        hook_top = height - top
        tip_at = hook_top - (groove - tip)
        groove_bottom = tip_at - opening
        points = _cleat_back(height, half, groove, tip, hook_top, groove_bottom)
        return _Back(points, depth=groove, body=body, seat=tip_at + (thickness - tip)), ""
    hook_bottom = height - top
    groove_bottom = hook_bottom - opening
    points = _ledge_back(height, half, groove, hook_bottom, groove_bottom)
    # The notch's top rests on the strip's top edge.
    return _Back(points, depth=groove, body=body, seat=hook_bottom), ""


# ------------------------------------------- where the groove sits up the tile
#
# Requested 2026-12-08 (docs/plan-size-fields-and-outline-shapes.md, section
# 12): the groove need not sit high on every tile.  Each row's rail goes where
# the most of its tiles and part tiles keep a groove, and Up the tile moves
# every row's.  A height here is the top edge of the rail, up the tile from its
# bottom edge as it hangs, printed.


def _placed(job: TileJob, tile_h: float, grow: float, seat: float) -> _Back:
    """The back of a tile ``tile_h`` tall whose rail's top edge sits ``seat`` up
    it, printed.  The caller keeps ``seat`` inside :func:`seat_span`."""

    coil = job.coil_mm
    half = coil / 2.0
    hook = _hook(job, grow)
    body = hook.groove + 3.0 * coil
    if not hook.notch:
        tip_at = seat - (hook.thickness - hook.tip)
        hook_top = tip_at + (hook.groove - hook.tip)
        points = _cleat_back(tile_h, half, hook.groove, hook.tip, hook_top, tip_at - hook.opening)
        return _Back(points, depth=hook.groove, body=body, seat=seat)
    points = _ledge_back(tile_h, half, hook.groove, seat, seat - hook.opening)
    return _Back(points, depth=hook.groove, body=body, seat=seat)


def seat_span(
    job: TileJob, tile_h: float, grow: float, *, lip_coils: float = 1.0
) -> tuple[float, float]:
    """The lowest and the highest a rail's top edge can sit up a tile ``tile_h``
    tall, printed: ``lip_coils`` coils of clay under the groove at the lowest
    (never less than a coil, and a hair more so the coil's run down to the wall
    and back out are never one line, as :func:`_hanger` keeps them), and a
    coil and that hair above the hook at the highest.  The highest is less
    than the lowest when the tile is too short for the hanger."""

    coil = job.coil_mm
    hook = _hook(job, grow)
    # A cleat's rail bears on the hook's slope above its tip; a notch's top
    # rests on the rail's top edge.  The hook's top is above the rail's top
    # edge by the room left over the rail's front.
    rise = 0.0 if hook.notch else hook.thickness - hook.tip
    above = 0.0 if hook.notch else hook.groove - hook.thickness
    least = coil + _FOLD_MM
    return (
        max(lip_coils * coil, least) + hook.opening + rise,
        tile_h - least - above,
    )


def balance_out(back: FloatArray, height: float, deepest: float, half: float) -> float:
    """How far out from the wall a tile's weight sits, printed: as if it were
    solid clay from the wall out to its furthest point ``deepest``, less the
    groove (section 12 of the plan: further out than a hollow tile's, and a
    face that dips below its furthest point only brings it nearer).

    ``back`` is the coil's middle up the back (:func:`hung_back` or the back
    as built, either way up): the groove is the room between the wall and the
    coil's outside, half a coil nearer the wall.  Where the groove sits up the
    tile does not change the answer, only its shape and the tile's height."""

    points = np.asarray(back, dtype=np.float64)
    outside = np.column_stack((points[:, 0], np.maximum(points[:, 1] - half, 0.0)))
    groove_edge = np.vstack((outside, [(points[-1, 0], 0.0), (points[0, 0], 0.0)]))
    x, y = groove_edge[:, 0], groove_edge[:, 1]
    xn, yn = np.roll(x, -1), np.roll(y, -1)
    cross = x * yn - xn * y
    area = cross.sum() / 2.0
    moment = ((y + yn) * cross).sum() / 6.0
    if area < 0.0:
        area, moment = -area, -moment
    solid = height * deepest
    return float((solid * deepest / 2.0 - moment) / max(solid - area, 1e-9))


def tips_below(job: TileJob, grow: float, back: FloatArray, height: float, deepest: float) -> float:
    """The lowest a rail's top edge can sit above a tile's lowest point on the
    wall without the tile rolling forward off a cleat's sloped hook, printed:
    its weight's distance out from the wall less the rail's thickness (section
    12 of the plan).  0 for a square-topped hook, which the lip under its
    groove keeps on the rail whatever its height."""

    hook = _hook(job, grow)
    if hook.notch:
        return 0.0
    out = balance_out(back, height, deepest, job.coil_mm / 2.0)
    return max(0.0, out - hook.thickness)


def _typed_seat(
    job: TileJob,
    tile_h: float,
    grow: float,
    deepest: float,
    back: _Back,
    words: str = "These tiles",
) -> tuple[float | None, str]:
    """Up the tile as typed, printed, when tiles ``tile_h`` tall hold it; else
    None and the sentence said beside the box, with what brings it back."""

    assert job.rail_up_mm is not None
    seat = job.rail_up_mm * grow
    low, high = seat_span(job, tile_h, grow)
    tipping = tips_below(job, grow, back.points, tile_h, deepest)
    if seat > high + 1e-9:
        return None, (
            f"{words} hold the top edge of their rail at most {_short(high / grow)} mm up: "
            "higher leaves less than a coil of clay above the hook. A lower height, or auto, "
            "puts it back on the tiles."
        )
    if tipping > low and seat < tipping - 1e-9:
        out = balance_out(back.points, tile_h, deepest, job.coil_mm / 2.0)
        return None, (
            f"Lower than {_least(tipping / grow)} mm up, a tile would roll forward off the rail: "
            f"its weight sits {out / grow:.0f} mm out from the wall. A higher height, a thicker "
            "rail, or auto, puts it back on the tiles."
        )
    if seat < low - 1e-9:
        return None, (
            f"{words} hold the top edge of their rail at least {_least(low / grow)} mm up: "
            "lower leaves less than a coil of clay under the groove. A higher height, or auto, "
            "puts it back on the tiles."
        )
    return seat, ""


def plan_wall(relief: Relief, job: TileJob) -> WallPlan:
    """Work a job out in printed millimetres and say what, if anything, stops it.

    Wide diamonds with a cleat or a ledge whose flat at the points is left to
    Clayline get the flat their groove needs, so the hanger chosen is the one
    built (requested 2026-12-07).  When the wall has no room for that flat, or
    the hanger is left off for a reason of its own, the tiles are the ones a
    flat tile has, and the warning says why.
    """

    plan = _plan_asked(relief, job)
    if not plan.ok and job.openings and is_smooth(job):
        # Where tiles that change size smoothly leave a piece by an opening
        # that can't stand, the words offer In steps too, once the wall is
        # planned so and stands (requested 2026-12-08: say what brings it
        # back; measured 2026-12-09, In steps planned at every one of 74
        # such places on a 600 x 400 mm wall).
        from clayline import wall_openings

        plan = wall_openings.with_steps_offered(plan, lambda asked: _plan_asked(relief, asked).ok)
    return plan


def _plan_asked(relief: Relief, job: TileJob) -> WallPlan:
    """:func:`plan_wall` with nothing offered in place of what can't be done."""

    from clayline.shaped_hangers import flat_for_hanger

    # Places that are exactly one dot are the wall of one point, planned as
    # it always was (requested 2026-12-08).
    job = size_fields.normal(job)
    if job.smooth_fit and job.smallest_mm is None and is_smooth(job):
        from clayline.smooth_tiles import fit_smallest

        return fit_smallest(relief, job)
    longer = flat_for_hanger(job)
    if longer is None:
        return _plan_wall(relief, job)
    hung = _plan_wall(relief, longer)
    if hung.ok and hung.job.design == job.design:
        return hung
    plain = _plan_wall(relief, job)
    if hung.ok and plain.job.design != job.design and hung.warnings and plain.warnings:
        # Left off for its own reason, such as a thin rail or a shallow tile:
        # that reason, not the flat's.  A hanger left off is said in a plan's
        # first warning (_plan_wall).
        plain = replace(plain, warnings=(hung.warnings[0], *plain.warnings[1:]))
    return plain


def printed_wall_size(relief: Relief, job: TileJob) -> tuple[float, float]:
    """A wall's width and height as it hangs, printed: grown for the clay's shrinkage."""

    wall_w = job.wall_width_mm * (1.0 / (1.0 - job.shrinkage_percent / 100.0))
    return wall_w, wall_w * relief.aspect


def face_has_curves(relief: Relief, job: TileJob) -> bool:
    """Whether a wall's face has curves for Wave depth on curves to follow.

    A blank wall's face, or a relief laid at no depth, is flat on every tile,
    so Mesh Mode lays every Weave and Image there at its own depth whatever
    Wave depth on curves is set to (clayline.wave.wall_face_has_curves), and
    the wall is measured that way (requested 2026-12-08: the shallowest wall
    covering possible).

    A wall cut to an outline is taken to have curves whatever its relief: a
    piece cut from a cleat or ledge tile can end a layer on a slant that Mesh
    Mode reads as a curve beside its corner (found 2026-12-09 on a blank
    oval wall), and lays Wave depth on curves there.
    """

    if job.outline != "rectangle":
        return True
    heights = np.asarray(relief.heights, dtype=np.float64)
    if not heights.size or float(np.ptp(heights)) <= 0.0:
        return False
    if job.relief_depth_mm is not None:
        return job.relief_depth_mm > 0.0
    return relief.depth_per_width is None or relief.depth_per_width > 0.0


def _plan_wall(relief: Relief, job: TileJob) -> WallPlan:
    """:func:`plan_wall` for the job exactly as it is asked."""

    if job.design not in DESIGNS:
        raise ValueError(f"unknown tile design {job.design!r}; use one of {', '.join(DESIGNS)}")
    if job.columns < 1 or job.rows < 1:
        raise ValueError("A wall needs at least one tile across and one up.")
    if not (math.isfinite(job.wall_width_mm) and job.wall_width_mm > 0.0):
        raise ValueError("The wall's width must be more than zero.")
    if not 0.0 <= job.shrinkage_percent < 50.0:
        raise ValueError("Shrinkage must be from 0 to under 50 percent.")
    if job.joint_mm < 0.0:
        raise ValueError("The gap between tiles cannot be less than zero.")
    if job.coil_mm <= 0.0 or job.layer_mm <= 0.0 or job.lean_coils <= 0.0:
        raise ValueError("Coil width, layer height and lean must be more than zero.")
    if job.stand_on not in EDGES:
        raise ValueError(f"unknown edge {job.stand_on!r}; use one of {', '.join(EDGES)}")
    if job.shape not in SHAPES:
        raise ValueError(f"unknown tile shape {job.shape!r}; use one of {', '.join(SHAPES)}")
    if job.tile_sizes not in TILE_SIZES:
        raise ValueError(
            f"unknown tile sizes {job.tile_sizes!r}; use one of {', '.join(TILE_SIZES)}"
        )
    if job.outline not in OUTLINES:
        raise ValueError(f"unknown outline {job.outline!r}; use one of {', '.join(OUTLINES)}")
    if job.outline_shapes:
        from clayline.wall_outlines import SHAPE_KINDS

        for drawn in job.outline_shapes:
            if drawn.get("kind") not in SHAPE_KINDS:
                raise ValueError(
                    f"unknown outline shape {drawn.get('kind')!r}; use one of "
                    f"{', '.join(SHAPE_KINDS)}"
                )
    if job.alternate not in ALTERNATES:
        raise ValueError(f"unknown alternate {job.alternate!r}; use one of {', '.join(ALTERNATES)}")
    if job.shape == "triangle" and job.stand_on != "bottom":
        # Each triangle stands on its own long side; the wall reads as standing on its bottom edge.
        job = replace(job, stand_on="bottom")
    if job.alternate != "off" and alternate_refusal(job) is not None:
        # Settled on the design asked, before a hanger that does not fit is
        # left off: a cleat wall made flat still stands on one edge.
        job = replace(job, alternate="off")
    if (
        job.design == "line"
        and job.brackets
        and not (math.isfinite(job.bracket_mm) and job.bracket_mm > 0.0)
    ):
        raise ValueError("A bracket must be longer than zero.")

    coil = job.coil_mm
    half = coil / 2.0
    grow = 1.0 / (1.0 - job.shrinkage_percent / 100.0)
    wall_w, wall_h = printed_wall_size(relief, job)
    joint = job.joint_mm * grow
    # The wall's size is the clay's, outer edge to outer edge: n tiles and the
    # n - 1 gaps between them.
    pitch_u = (wall_w + joint) / job.columns
    pitch_v = (wall_h + joint) / job.rows
    tile_w = pitch_u - joint
    tile_h = pitch_v - joint
    problems: list[str] = []
    # Standing on its left or right edge a tile's layers run up it and stack
    # across it; on its bottom or top edge they run across it and stack up it.
    upright = job.stand_on in ("bottom", "top")
    length, rise = (tile_w, tile_h) if upright else (tile_h, tile_w)
    shaped = None
    graded = is_graded(job)
    # Every shape but rectangles and level bricks, in steps (requested
    # 2026-12-08): each tile hangs by its own band, as a wall of them all the
    # same hangs (clayline.graded_shapes).
    from clayline.graded_shapes import own_path

    own_steps = graded and own_path(job)
    smooth = is_smooth(job)
    # Every shape but rectangles and level bricks in steps, and every shape
    # changing size smoothly, is cut to the wall's outline as its tiles are
    # laid (sizes inside outlines, requested 2026-12-08; plan, section 6),
    # so the outline's own cut below is theirs already.
    cut_first = job.outline != "rectangle" and (own_steps or smooth)
    early_outline: tuple[Any, str | None] | None = None
    region = None
    if cut_first:
        from clayline import wall_outlines

        early_outline = wall_outlines.outline_points(relief, job, wall_w, wall_h, grow)
        if early_outline[1] is None:
            region = wall_outlines.outline_region(early_outline[0])
    # Cut by an outline or by openings (requested 2026-12-08).  An opening
    # wholly past the wall's edge cuts nothing: the wall is as with none.
    from clayline.wall_openings import reach

    opens = reach(job, wall_w, wall_h, grow)
    cut_now = job.outline != "rectangle" or opens
    # Cut once its whole tiles are planned and hung: by openings, or by an
    # outline its tiles were not already cut to as they were laid.  Tiles cut
    # to their outline as they were laid are cut again only by an opening
    # that reaches inside it: one outside it leaves the wall as with none.
    cut_later = (job.outline != "rectangle" and not cut_first) or bool(
        opens and (region is None or reach(job, wall_w, wall_h, grow, within=region))
    )
    if smooth:
        from clayline.smooth_tiles import plan_smooth

        shaped = plan_smooth(
            job,
            wall_w=wall_w,
            wall_h=wall_h,
            pitch_u=pitch_u,
            pitch_v=pitch_v,
            joint=joint,
            grow=grow,
            outline=region,
        )
        # The printer's size is checked on the longest tile as it stands.
        length, rise = shaped.length, shaped.rise
        problems.extend(shaped.problems)
    elif graded:
        from clayline.graded_tiles import plan_graded

        shaped = plan_graded(
            job,
            wall_w=wall_w,
            wall_h=wall_h,
            pitch_u=pitch_u,
            pitch_v=pitch_v,
            joint=joint,
            grow=grow,
            outline=region,
        )
        # The printer's size is checked on the biggest tile, a whole one.
        length, rise = shaped.length, shaped.rise
        problems.extend(shaped.problems)
    elif job.shape != "rectangle":
        from clayline.shaped_tiles import plan_shaped

        shaped = plan_shaped(
            job,
            wall_w=wall_w,
            wall_h=wall_h,
            pitch_u=pitch_u,
            pitch_v=pitch_v,
            joint=joint,
            tile_w=tile_w,
            tile_h=tile_h,
            grow=grow,
        )
        # The printer's size is checked on the longest tile as it stands.
        length, rise = shaped.length, shaped.rise
        problems.extend(shaped.problems)
    elif needs_tile_list(job):
        # A wall of rectangles cut by an outline is a list of tiles, the grid's
        # own, so each can be cut (requested 2026-12-07); so is one whose tiles
        # stand on more than one edge (requested 2026-12-08).
        from clayline.shaped_tiles import ShapedPlan
        from clayline.wall_outlines import grid_tiles

        shaped = ShapedPlan(
            tiles=grid_tiles(job, pitch_u, pitch_v, tile_w, tile_h),
            problems=(),
            warnings=(),
            length=length,
            rise=rise,
            whole=(tile_w, tile_h),
            flat_only=False,
        )
    # With Alternate on (requested 2026-12-08), each whole tile is judged on its
    # own edge: one too small to print there stands on the chosen edge, and is
    # named.  The layout stays the one planned on the chosen edge.
    kept_why: tuple[tuple[str, str, float], ...] = ()
    if shaped is not None and alternates(job) and not shaped.problems:
        judged, kept_why = _own_edges(job, shaped.tiles)
        shaped = replace(shaped, tiles=judged)
    # The edge is checked first: a hanger standing on an edge it cannot print
    # on is refused for that alone, never also made flat with a warning
    # (requested 2026-12-07).
    edge_refused = job.design in HANGERS and job.stand_on not in HANGER_EDGES
    if shaped is not None and shaped.flat_only and job.design in HANGERS:
        # The shape's own sentence says so; the hanger is never worked out.
        edge_refused = True
    elif edge_refused:
        problems.append(
            f"A {job.design} tile prints standing on its left or right edge, so its groove "
            "runs along the layers. Stand it on its left or right edge, or choose the flat tile."
        )

    if job.relief_depth_mm is not None:
        relief_depth = max(0.0, job.relief_depth_mm) * grow
    elif relief.depth_per_width is not None:
        relief_depth = relief.depth_per_width * wall_w
    else:
        relief_depth = PICTURE_DEPTH_COILS * coil

    # A weave's troughs and an image's dark parts press the face in towards the
    # wall.  The tile is that much deeper, so none of them reaches its back.
    swing_in = max(0.0, job.swing_in_mm)
    swing_out = max(0.0, job.swing_out_mm)
    typed_body = None if job.body_depth_mm is None else job.body_depth_mm * grow
    # The least depth of a tile with a flat back: two coils, and the swing.
    flat_least = 2.0 * coil + swing_in

    # A hanger that does not fit these tiles is left off and the tiles are
    # made flat, with a warning that says what keeps it (requested 2026-12-06:
    # build without it rather than refuse the wall).
    design_asked = job.design
    warnings: list[str] = []
    backs: tuple[FloatArray | None, ...] = ()
    rail_seats: tuple[float | None, ...] = ()
    # What the hanger asked for needs from the tiles: the least tile height
    # and the least tile depth, printed.  Worked out before a hanger that does
    # not fit is left off, so the page can say what it would take.
    hanger_needs: tuple[float, float, float] | None = None
    # On a wall cut by an outline, the line naming the tiles in steps too
    # short for the hanger, said once the cut tiles are known.
    graded_flat_later: Callable[[Sequence[Tile]], str] | None = None
    if job.design in HANGERS:
        hook = _hook(job, grow)
        # The thinnest rail is the wood's own size, never grown for shrinkage
        # (requested 2026-12-07): wall_facts gives it back as typed.
        hanger_needs = (hook.need, hook.groove + flat_least, hook.thinnest)
    back: _Back | None = None
    # A wall of rectangles or level bricks keeps its whole tiles' back the
    # right way up, so its rows' rails can be placed once the outline has cut
    # it, and says beside Up the tile why a height typed there is not taken
    # (requested 2026-12-08).
    upright_back: _Back | None = None
    rail_up_note = ""
    # Too short along its layers, a tile has no room for the coil to turn.
    too_short = (
        f"These tiles are {_short(tile_w / grow)} mm wide, too small to print "
        f"with a {coil:g} mm coil. Use fewer tiles across."
        if upright
        else f"These tiles are {_short(tile_h / grow)} mm tall, too small to print "
        f"with a {coil:g} mm coil. Use fewer rows."
    )
    if job.design == "line":
        # One line of clay on each layer, with nothing behind it: the front of
        # the clay stands one coil out from the wall where the relief is at
        # its lowest, and as far again as the Weaves and Images press it in,
        # so the back of the line never goes behind the wall.
        back = _Back(np.zeros((0, 2), dtype=np.float64), depth=0.0, body=coil)
        if length < 4.0 * coil - 1e-9:
            problems.append(too_short)
    elif job.design in HANGERS and not edge_refused:
        notes: tuple[str, ...] = ()
        from clayline.shaped_hangers import shaped_hanger, takes_hanger

        if smooth and shaped is not None:
            # Each tile has its own angle. Fit the groove in wall coordinates.
            from clayline.shaped_hangers import smooth_hanger

            back, why, notes = smooth_hanger(job, shaped, grow, tile_h)
        elif shaped is not None and takes_hanger(job):
            # Hung by the band every layer of a hexagon, fish scale or wide
            # diamond shares (requested 2026-12-07).
            if own_steps:
                # In steps (requested 2026-12-08), each tile whose band holds
                # the groove hangs on a short rail of its own.
                from clayline.graded_shapes import stepped_hanger
                from clayline.shaped_tiles import plan_shaped

                big = plan_shaped(
                    job,
                    wall_w=wall_w,
                    wall_h=wall_h,
                    pitch_u=pitch_u,
                    pitch_v=pitch_v,
                    joint=joint,
                    tile_w=tile_w,
                    tile_h=tile_h,
                    grow=grow,
                )
                back, why, tall, notes = stepped_hanger(job, shaped, grow, big)
            else:
                back, why, tall, notes = shaped_hanger(job, shaped, grow)
            hanger_needs = (tall, hook.groove + flat_least, hook.thinnest)
        else:
            back, why = _hanger(job, tile_h, grow)
            if back is not None and job.rail_up_mm is not None:
                # Up the tile, typed: every tile's rail at that height, when
                # the tiles hold it there (requested 2026-12-08).
                deepest = (
                    max(
                        back.body + swing_in if typed_body is None else typed_body,
                        back.depth + flat_least,
                    )
                    + relief_depth
                    + swing_out
                )
                seat, rail_up_note = _typed_seat(job, tile_h, grow, deepest, back)
                if seat is not None:
                    back = _placed(job, tile_h, grow, seat)
            upright_back = back
        if back is not None and typed_body is not None:
            least = back.depth + flat_least
            # A depth too shallow for the hanger, where a flat tile is fine.
            # One too shallow for a flat tile too stays a problem below.
            if flat_least - 1e-9 <= typed_body < least - 1e-9:
                back = None
                why = (
                    f"A {job.design} needs a tile depth of at least "
                    f"{_least(least / grow)} mm"
                    + (" with these Weaves and Images" if swing_in > 0.0 else "")
                    + f", so these tiles are flat for now. Deeper tiles bring the "
                    f"{job.design} back."
                )
        if back is not None and not cut_later:
            # A wall cut by an outline or by openings names its part tiles
            # too short for the groove once they are cut (below), but for one
            # whose tiles were cut to its outline as they were laid.
            warnings.extend(WallNotice(note, "partial") for note in notes)
        if back is None:
            warnings.append(WallNotice(why, "backing"))
            job = replace(job, design="flat")
        elif graded and shaped is not None and not own_steps:
            # Tiles in steps each hang on a short rail of their own, as wide as
            # the tile and at its own height (requested 2026-12-07).  Each
            # size gets the back a wall of only that size would have; a size
            # too short for the hanger keeps that wall's rule and is flat,
            # said once for all of them.  The biggest is the wall's own back.
            heights = step_heights(pitch_v, joint, shaped.tiles)
            sized = [back] + [_hanger(job, height, grow)[0] for height in heights[1:]]
            if job.rail_up_mm is not None and not rail_up_note:
                # Up the tile on the smaller sizes too, each where it holds
                # it; a size that cannot keeps the height auto gives it, and
                # the line beside the box says so (requested 2026-12-08).
                kept: list[str] = []
                for size in range(1, len(sized)):
                    own = sized[size]
                    if own is None:
                        continue
                    deepest = max(own.body + swing_in, own.depth + flat_least)
                    if typed_body is not None:
                        deepest = max(typed_body, own.depth + flat_least)
                    seat, _why = _typed_seat(
                        job, heights[size], grow, deepest + relief_depth + swing_out, own
                    )
                    if seat is None:
                        kept.append(_short(heights[size] / grow))
                    else:
                        sized[size] = _placed(job, heights[size], grow, seat)
                if kept:
                    rail_up_note = (
                        f"The smaller tiles, {_and(kept)} mm tall, cannot hold their rail "
                        f"{job.rail_up_mm:g} mm up, so theirs sits where auto puts it."
                    )
            short = [size for size, own in enumerate(sized) if own is None]
            if short:
                tall = _and([_short(heights[size] / grow) for size in short])
                need = _hook(job, grow).need
                design = job.design

                def graded_flat(tiles: Sequence[Tile]) -> str:
                    count = sum(1 for tile in tiles if tile.size in short)
                    return (
                        f"A {design} on this rail needs tiles at least {_least(need / grow)} mm "
                        f"tall, so the {count:,} smaller tiles, {tall} mm tall, are flat for "
                        f"now. Fewer sizes, fewer rows or a shorter rail brings the {design} "
                        "back on them."
                    )

                if not cut_now:
                    warnings.append(WallNotice(graded_flat(shaped.tiles), "partial"))
                else:
                    # Counted once the outline has cut the tiles, so the
                    # count is of the tiles the wall has (requested 2026-12-07).
                    graded_flat_later = graded_flat
            if job.stand_on == "right":
                sized = [
                    None if own is None else _turned(own, height)
                    for own, height in zip(sized, heights, strict=True)
                ]
            back = sized[0]
            backs = tuple(None if own is None else own.points for own in sized)
            rail_seats = tuple(None if own is None else own.seat for own in sized)
        elif job.stand_on == "right":
            # Standing on its right edge a tile is built from its top edge
            # down: the back is the same back, read the other way up it.
            back = _turned(back, tile_h)
    if back is None:
        back = _Back(
            np.array([(half, half), (max(length, 2.0 * coil) - half, half)], dtype=np.float64),
            depth=0.0,
            body=4.0 * coil,
        )
        if length < 4.0 * coil - 1e-9:
            problems.append(too_short)
    rail_seat = back.seat
    # Ribs, Solid or a closed edge inside a flat tile need a coil's room
    # between the face's coil and the back's: side by side, the two leave no
    # room inside to lay them, and the print file is refused (tried
    # 2026-12-08: refused at two coils, laid at three).  A hanger's groove
    # leaves them room beside it.  A flat wall cut by an outline needs two
    # coils' room: a cut tile narrows to a tip, and too shallow its last
    # layers are too small for a ring of clay and are left out (tried
    # 2026-12-08: an oval wall's corner pieces lost layers at two coils, a
    # drawn outline's sharp corner still lost one at three; both whole at
    # four, the depth the outlines were built at).  Hexagons, triangles and
    # leaning bricks in steps are cut to fit where the sizes meet, and their
    # pieces narrow to tips the same way (2026-12-09: at two coils deep a
    # triangle's and a leaning brick's cut pieces lost their last five
    # layers; whole at four), so they keep the same room.
    filled = job.interior != "hollow" or job.bottom_layers > 0
    # Openings cut the wall as an outline does, and their pieces narrow to
    # tips the same way (requested 2026-12-08), so they keep the same room.
    outlined = cut_now or own_steps
    roomed = job.design != "line" and back.depth == 0.0
    inside_room = (2.0 * coil if outlined else coil if filled else 0.0) if roomed else 0.0
    least_body = back.depth + flat_least + inside_room
    # Left to follow, a tile is as deep as the least that prints: the back's
    # coil and the face's side by side, behind the hanger's groove when it has
    # one, and the Weaves' and Images' deepest press (requested 2026-12-08:
    # the shallowest wall covering possible).  A one-line tile is its one
    # coil and that press.
    own_body = back.body + swing_in if job.design == "line" else least_body
    if typed_body is None or job.design == "line":
        # A one-line tile has no depth of its own to type.
        body = own_body
    else:
        body = typed_body
        if body < least_body - 1e-9:
            least = _least(least_body / grow)
            problems.append(
                f"A flat tile with its edge closed, or Ribs or Solid inside, needs a depth of "
                f"at least {least} mm, for a coil between its face and its back."
                if inside_room and not outlined
                else f"A wall cut to an outline needs a depth of at least {least} mm, so the "
                "narrow tips of its cut tiles have room for a ring of clay."
                if inside_room and job.outline != "rectangle"
                else f"A wall with openings needs a depth of at least {least} mm, so the narrow "
                "tips of the pieces cut round them have room for a ring of clay."
                if inside_room and opens
                else f"These tiles in steps need a depth of at least {least} mm, so the narrow "
                "tips of the pieces cut to fit where the sizes meet have room for a ring of clay."
                if inside_room
                else f"With these Weaves and Images a tile needs a depth of at least {least} mm."
                if swing_in > 0.0
                else f"This tile design needs a depth of at least {least} mm."
            )
            body = least_body
    # The least the middle of the face's coil comes out from the wall.  A
    # one-line tile's is half a coil, and as far again as the Weaves and
    # Images press its line in.  A tile kept a coil deeper for its inside or
    # its cut tips keeps that coil clear of the face too, so the Weaves and
    # Images never press into it.
    floor = half + swing_in if job.design == "line" else back.depth + half + coil + inside_room

    if rise < 4.0 * job.layer_mm - 1e-9:
        problems.append(
            f"These tiles are {_short(tile_h / grow)} mm tall, too small to print. Use fewer rows."
            if upright
            else f"These tiles are {_short(tile_w / grow)} mm wide, too small to print. "
            "Use fewer tiles across."
        )

    from clayline.profiles import load_profile

    bounds = load_profile(job.profile).work_bounds
    bed_x = bounds.max_x - bounds.min_x
    bed_y = bounds.max_y - bounds.min_y
    if alternates(job) and shaped is not None and shaped.tiles:
        # The bed is checked on every edge a tile stands on (requested
        # 2026-12-08): a tile that is not square is a different length on its
        # other edge, and the refusal names the edge that doesn't fit.
        problems.extend(_bed_on_edges(shaped.tiles, bounds.max_z, bed_x, job.stand_on))
    else:
        problems.extend(_grid_limits(job.stand_on, length, rise, bounds.max_z, bed_x))
    # A one-line tile's brackets run back behind its face on the bed too.
    on_bed = body + relief_depth + swing_out
    if job.design == "line" and job.brackets:
        on_bed += job.bracket_mm * grow
    if on_bed > bed_y - BED_MARGIN_MM + 1e-6:
        problems.append(
            f"A tile is {_over(on_bed)} mm deep on the bed. Keep it at least an inch "
            f"(25.4 mm) shorter than this printer's {bed_y:.0f} mm. "
            + (
                "Make the relief shallower or the brackets shorter."
                if job.design == "line" and job.brackets
                else "Make the relief shallower."
            )
        )

    outline = None
    outline_parts: tuple[FloatArray, ...] = ()
    left_out: tuple[str, ...] = ()
    joined: tuple[str, ...] = ()
    noted = False
    row_backs: tuple[FloatArray | None, ...] = ()
    row_seats: tuple[float | None, ...] = ()
    # The wall's openings as they cut it, and what was said of them; the tiles
    # left out (requested 2026-12-08, clayline.wall_openings).
    holes_cut: tuple[tuple[FloatArray, tuple[int, ...]], ...] = ()
    opening_cut = None
    opening_says: dict[int, str] = {}
    gapped = None

    def take_gaps() -> None:
        # The potter's gaps, last, once every cut and join is made, and before
        # each row's rail is placed: a tile left out leaves every count.
        nonlocal shaped, gapped
        if job.gaps and shaped is not None and not problems:
            from clayline import wall_openings

            gapped = wall_openings.leave_out(shaped.tiles, job.gaps, wall_w, wall_h, joint)
            if not gapped.tiles:
                # Every tile left out leaves nothing to save: said in place.
                problems.append(wall_openings.ALL_LEFT_OUT)
                return
            shaped = replace(shaped, tiles=gapped.tiles)

    if cut_now and shaped is not None:
        # Every tile cut by the wall's outline, once the whole tiles are known
        # to print and their hanger is worked out (docs/plan-wall-outlines.md),
        # and then by its openings (requested 2026-12-08).
        from clayline import wall_outlines

        why = None
        if job.outline != "rectangle":
            parts, why = (
                early_outline
                if early_outline is not None
                else wall_outlines.outline_points(relief, job, wall_w, wall_h, grow)
            )
            if why is not None:
                problems.append(why)
            else:
                assert parts is not None
                outline = parts[0]
                # An outline of shapes that don't touch is in parts: each part's
                # tiles are cut by it (requested 2026-12-08).
                outline_parts = parts if len(parts) > 1 else ()
        if why is None and not problems:
            bed_pair = (bed_x - BED_MARGIN_MM, bounds.max_z)
            said: list[str] = []
            if cut_first:
                # Cut as they were laid: the pieces the planner left out at the
                # outline and joined there.
                left_out, joined = shaped.left_out, shaped.joined
            elif job.outline != "rectangle":
                cut = wall_outlines.cut_wall(
                    job,
                    shaped.tiles,
                    outline_parts or outline,
                    joint=joint,
                    grow=grow,
                    bed=bed_pair,
                )
                problems.extend(cut.problems)
                said.extend(cut.warnings)
                shaped = replace(shaped, tiles=cut.tiles)
                left_out, joined = cut.left_out, cut.joined
            if job.openings and not problems:
                import shapely
                from shapely.geometry.polygon import orient

                from clayline import wall_openings

                wall_shape = (
                    shapely.box(0.0, 0.0, wall_w, wall_h)
                    if outline is None
                    else shapely.union_all(
                        [shapely.Polygon(ring) for ring in (outline_parts or (outline,))]
                    )
                )
                walls = wall_openings.opened(job, wall_shape, wall_w, wall_h, grow)
                problems.extend(walls.problems)
                said.extend(walls.warnings)
                opening_says.update(walls.says)
                if not walls.problems and walls.holes:
                    opening_cut = wall_openings.cut(
                        job,
                        shaped.tiles,
                        walls,
                        joint=joint,
                        grow=grow,
                        bed=bed_pair,
                        hollow=wall_openings.hollow(job, body),
                    )
                    problems.extend(opening_cut.problems)
                    said.extend(opening_cut.warnings)
                    for number, words in opening_cut.says.items():
                        opening_says.setdefault(number, words)
                    if not opening_cut.tiles and not opening_cut.problems:
                        problems.append(wall_openings.NO_WALL)
                    shaped = replace(shaped, tiles=opening_cut.tiles)
                    holes_cut = tuple(
                        (
                            np.asarray(orient(part, 1.0).exterior.coords, dtype=np.float64)[:-1],
                            hole.members,
                        )
                        for hole in walls.holes
                        for part in getattr(
                            hole.shape.intersection(wall_shape),
                            "geoms",
                            [hole.shape.intersection(wall_shape)],
                        )
                        if part.geom_type == "Polygon" and part.area > 1e-3
                    )
            if graded_flat_later is not None and any(
                tile.size and backs[tile.size] is None for tile in shaped.tiles
            ):
                warnings.append(WallNotice(graded_flat_later(shaped.tiles), "partial"))
            warnings.extend(said)
            take_gaps()
            # The part tiles too short for the groove are named once the
            # rows' rails are placed and the plan is made (below); a wall cut
            # to its outline as it was laid, and by no opening, named them
            # with its hanger (above).
            noted = cut_later and job.design in HANGERS
            cut_tiles = shaped.tiles
            if kept_why and cut_later:
                # Only the tiles the outline keeps whole are named as kept on
                # the chosen edge: a piece stands where the piece rules put it.
                whole_kept = {tile.name for tile in cut_tiles if tile.cut_from is None}
                kept_why = tuple(item for item in kept_why if item[0] in whole_kept)
            if (
                cut_later
                and job.design in HANGERS
                and upright_back is not None
                and upright_back.seat is not None
                and job.rail_up_mm is None
                and not backs
            ):
                # Each row's rail where the most of its tiles and part tiles
                # keep a groove: lower in a row the outline cuts from above,
                # where it stays where nothing is cut (requested 2026-12-08).
                seats = wall_outlines.rail_rows(
                    job,
                    cut_tiles,
                    grow,
                    upright_back,
                    tile_h,
                    body + relief_depth + swing_out,
                    bed=(bed_x - BED_MARGIN_MM, bounds.max_z),
                )
                if any(seat is not None for seat in seats):
                    row_seats = seats
                    row_backs = tuple(
                        None
                        if seat is None
                        else (
                            _turned(_placed(job, tile_h, grow, seat), tile_h)
                            if job.stand_on == "right"
                            else _placed(job, tile_h, grow, seat)
                        ).points
                        for seat in seats
                    )

    if not cut_now:
        if job.openings:
            # Openings that miss the wall cut nothing, and say where they are
            # beside them and in the list (requested 2026-12-08).
            import shapely

            from clayline import wall_openings

            missed = wall_openings.opened(
                job, shapely.box(0.0, 0.0, wall_w, wall_h), wall_w, wall_h, grow
            )
            warnings.extend(missed.warnings)
            opening_says.update(missed.says)
        take_gaps()

    # No finer than the tiles are sampled, so a small wall reads means, not single cells.
    heights = np.asarray(relief.heights, dtype=np.float64)
    cell = wall_w / heights.shape[1]
    while cell < 0.2 and min(heights.shape) >= 64:
        heights = _shrunk(heights, 2)
        cell = wall_w / heights.shape[1]

    later = shaped.warnings if shaped is not None else ()
    plan = WallPlan(
        job=job,
        relief=relief,
        grow=grow,
        wall_w=wall_w,
        wall_h=wall_h,
        pitch_u=pitch_u,
        pitch_v=pitch_v,
        joint=joint,
        tile_w=tile_w,
        tile_h=tile_h,
        relief_depth=relief_depth,
        body=body,
        floor=floor,
        back=back.points,
        rail_seat=rail_seat,
        heights=heights,
        problems=tuple(problems),
        warnings=tuple(warnings) + later,
        design_asked=design_asked,
        hanger_needs=hanger_needs,
        tiles=shaped.tiles if shaped is not None and not problems else (),
        whole=shaped.whole if shaped is not None else None,
        backs=backs,
        rail_seats=rail_seats,
        row_backs=row_backs,
        row_seats=row_seats,
        rail_up_note=rail_up_note,
        outline=outline,
        left_out=left_out,
        joined=joined,
        outline_parts=outline_parts,
        kept=tuple(name for name, _kind, _side in kept_why),
        kept_says=_kept_says(job, kept_why, grow),
        holes=holes_cut,
        opening_split=opening_cut.split if opening_cut is not None else (),
        opening_joined=opening_cut.joined if opening_cut is not None else (),
        opening_covered=opening_cut.covered if opening_cut is not None else (),
        opening_says=tuple(sorted(opening_says.items())),
        gap_tiles=gapped.gaps if gapped is not None and not problems else (),
        gap_numbers=gapped.numbers if gapped is not None and not problems else (),
        gaps_gone=gapped.gone if gapped is not None else (),
        gap_held=gapped.held if gapped is not None and not problems else (),
    )
    if (
        plan.tiles
        and alternates(job)
        and not graded
        and job.shape == "rectangle"
        and job.outline == "rectangle"
        and not plan.holes
        and not job.gaps
    ):
        # A plain grid's tiles are each built as the wall stood wholly on the
        # tile's own edge builds it, so each is byte for byte that wall's tile
        # (requested 2026-12-08).
        own = {
            edge: _plan_wall(relief, replace(job, stand_on=edge, alternate="off"))
            for edge in sorted({tile.edge for tile in plan.tiles})
        }
        plan = replace(plan, edge_plans=tuple(own.items()))
    if noted:
        from clayline import wall_outlines

        # Each cut piece on the upright edge it hangs from, once each row's
        # rail is placed (requested 2026-12-08).
        plan = replace(
            plan, tiles=wall_outlines.restand(plan, (bed_x - BED_MARGIN_MM, bounds.max_z))
        )
        from clayline import edge_rails

        plan = edge_rails.fit(plan)
        # The part tiles at the outline too short for the groove, once each
        # row's rail is placed (requested 2026-12-07 and 2026-12-08).
        note = wall_outlines.flat_note(
            job, plan.tiles, lambda tile: wall_outlines.keeps_groove(plan, tile)
        )
        if note and job.openings:
            # The pieces an opening cut are "at the openings", never "at the
            # outline", and a rectangle wall's own part tiles are at its
            # edges (requested 2026-12-08).
            from clayline import wall_openings

            note = wall_openings.flat_notes(
                plan, lambda tile: wall_outlines.keeps_groove(plan, tile)
            )
        if note:
            plan = replace(plan, warnings=(*warnings, WallNotice(note, "partial"), *later))
    asks_steps = "same" in job.weave_lays or "same" in job.image_lays or bool(job.tile_settings)
    if asks_steps and not smooth and not plan.problems:
        from clayline.same_pattern import lattice_of

        lay = lattice_of(plan)
        plan = replace(plan, lay=lay)
        if plan.edge_plans:
            # Every tile reads the pattern on the wall's one pair of steps, the
            # ones it was nudged to, whichever edge it is built standing on
            # (requested 2026-12-08).
            plan = replace(
                plan,
                edge_plans=tuple((edge, replace(own, lay=lay)) for edge, own in plan.edge_plans),
            )
    return _softened_said(plan)


# How far, fired, the relief near a slanted side must be moved as it prints
# before the wall says it is softened: the half millimetre the sheet counts
# as a change when it says how much the relief was eased.
_SOFTENED_MM = 0.5
# What every line saying so has in it, whichever planner said it.
_SOFTENED_WORDS = "softened as they print"


def _softened_said(plan: WallPlan) -> WallPlan:
    """The plan with each line saying the relief near the tiles' slanted sides
    is softened kept only where it is true of the print (requested 2026-12-09:
    no false warnings).  The planners say it wherever a side leans past the
    free share of what a layer can step; it is true only where the relief
    near such a side is moved by the lean as it prints, so a blank wall or a
    flat relief never says it.  The pieces where the tile sizes meet, and
    the part tiles at an outline, are measured for their own lines; every
    other line is the whole wall's."""

    said = [line for line in plan.warnings if _SOFTENED_WORDS in line]
    if not said:
        return plan
    if plan.relief_depth <= 0.0 or not float(np.ptp(plan.heights)) > 0.0:
        # Nothing on a blank wall or a flat relief to soften, refused or not.
        return replace(plan, warnings=tuple(line for line in plan.warnings if line not in said))
    if plan.problems or not plan.tiles:
        # A refused wall prints nothing to measure; its lines stand as said.
        return plan
    from clayline import shaped_tiles as st

    # The lines speak of the sides that lean past the free share of what a
    # layer can step, as the planners say them; only such a side stepping out
    # past the layer below holds the relief near it back.  The steepest are
    # measured first, and a line is kept at the first piece found softened.
    free = st._FREE_SHARE * st.lean_reach(plan.job) + 1e-9
    steps = {k: st.outward_step(plan, tile) for k, tile in enumerate(plan.tiles)}
    found: dict[int, bool] = {}

    def softened(index: int) -> bool:
        if index not in found:
            found[index] = steps[index] > free and (
                plan.fired(st.side_softened(plan, plan.tiles[index])) > _SOFTENED_MM + 1e-9
            )
        return found[index]

    def true_of(line: str) -> bool:
        if line.startswith(("Some pieces where the tile sizes meet", "Some pieces at the outline")):
            # A wall in steps of a shape cut to fit (clayline.graded_shapes).
            measured = [k for k, tile in enumerate(plan.tiles) if tile.cut_from is not None]
        elif line.startswith("Some part tiles at the outline"):
            # The pieces an outline cut (clayline.wall_outlines.cut_wall).
            measured = [
                k for k, tile in enumerate(plan.tiles) if tile.part or tile.cut_from is not None
            ]
        else:
            measured = list(range(len(plan.tiles)))
        return any(softened(k) for k in sorted(measured, key=lambda k: (-steps[k], k)))

    kept = tuple(line for line in plan.warnings if line not in said or true_of(line))
    return plan if kept == plan.warnings else replace(plan, warnings=kept)


def _fits_edge(job: TileJob, edge: str, width: float, height: float) -> tuple[bool, bool]:
    """Whether a tile this size, standing on ``edge``, has four coils along its
    layers and four layers up, as every tile needs to print."""

    along, rise = (width, height) if edge in ("bottom", "top") else (height, width)
    return along >= 4.0 * job.coil_mm - 1e-9, rise >= 4.0 * job.layer_mm - 1e-9


def _own_edges(
    job: TileJob, tiles: Sequence[Tile]
) -> tuple[tuple[Tile, ...], tuple[tuple[str, str, float], ...]]:
    """The tiles with every whole tile too small to print on its place's edge
    standing on the chosen edge instead, and for each of those its name, which
    rule it fails (``coil`` along its layers, ``rise`` up them) and the size
    that fails it (requested 2026-12-08).  Part tiles were stood by the piece
    rules."""

    judged = []
    kept: list[tuple[str, str, float]] = []
    for tile in tiles:
        if tile.edge != job.stand_on and not tile.part:
            _left, _bottom, width, height = tile.box
            along_ok, rise_ok = _fits_edge(job, tile.edge, width, height)
            if not (along_ok and rise_ok):
                upright = tile.edge in ("bottom", "top")
                if not along_ok:
                    kept.append((tile.name, "coil", width if upright else height))
                else:
                    kept.append((tile.name, "rise", height if upright else width))
                tile = replace(tile, edge=job.stand_on)
        judged.append(tile)
    return tuple(judged), tuple(kept)


def _kept_says(job: TileJob, kept: Sequence[tuple[str, str, float]], grow: float) -> str:
    """The sentence naming how many whole tiles stand on the chosen edge too,
    and why, or empty for none (requested 2026-12-08)."""

    if not kept:
        return ""
    turned = TURNED_EDGE[job.stand_on]
    upright = turned in ("bottom", "top")
    count = len(kept)
    many = "tiles stand" if count != 1 else "tile stands"
    them = "they are" if count != 1 else "it is"
    kinds = {kind for _name, kind, _side in kept}
    sides = sorted({round(side / grow, 6) for _name, _kind, side in kept})
    if kinds == {"coil"}:
        words = "wide" if upright else "tall"
        size = f"{_short(sides[0])} mm {words}, " if len(sides) == 1 else ""
        why = f"{them} {size}too small to print with a {job.coil_mm:g} mm coil"
    elif kinds == {"rise"}:
        words = "tall" if upright else "wide"
        size = f"{_short(sides[0])} mm {words}, " if len(sides) == 1 else ""
        why = f"{them} {size}too short to stand four layers tall"
    else:
        why = f"{them} too small to print"
    return (
        f"{count:,} {many} on {'their' if count != 1 else 'its'} {job.stand_on} edge too: on "
        f"{'their' if count != 1 else 'its'} {turned} edge {why}."
    )


def _grid_limits(
    edge: str, length: float, rise: float, max_z: float, bed_x: float, chosen: str | None = None
) -> list[str]:
    """Check one print orientation, identifying the wall axis of each excess."""

    upright = edge in ("bottom", "top")
    off = ", or turn Alternate off" if chosen and edge != chosen else ""
    problems: list[str] = []

    def report(span: float, limit: float, across: bool, words: str) -> None:
        more = "tiles across" if across else "rows"
        problem = GridLimit(f"{words} Use more {more}{off}.")
        problem.axis = "columns" if across else "rows"
        problem.span_mm = span
        problem.limit_mm = limit + 1e-6
        problems.append(problem)

    if rise > max_z + 1e-6:
        standing = f"On their {edge} edge the tiles print" if chosen else "A tile prints"
        report(
            rise,
            max_z,
            not upright,
            f"{standing} standing {_over(rise)} mm tall, more than this printer's {max_z:.0f} mm.",
        )
    if length > bed_x - BED_MARGIN_MM + 1e-6:
        along = f"On their {edge} edge the tiles are" if chosen else "A tile is"
        report(
            length,
            bed_x - BED_MARGIN_MM,
            upright,
            f"{along} {_over(length)} mm long on the bed. Keep every tile at least an inch "
            f"(25.4 mm) shorter than this printer's {bed_x:.0f} mm bed.",
        )
    return problems


def _bed_on_edges(tiles: Sequence[Tile], max_z: float, bed_x: float, chosen: str) -> list[str]:
    """Each edge's refusal when a tile standing on it does not fit the printer,
    naming the edge (requested 2026-12-08).  On the edge a quarter turn from
    the ``chosen`` one, the tiles stand there only for Alternate, so the
    refusal offers turning it off too."""

    problems = []
    for edge in EDGES:
        on = [tile.box for tile in tiles if tile.edge == edge]
        if not on:
            continue
        upright = edge in ("bottom", "top")
        length = max(width if upright else height for _l, _b, width, height in on)
        rise = max(height if upright else width for _l, _b, width, height in on)
        problems.extend(_grid_limits(edge, length, rise, max_z, bed_x, chosen))
    return problems


def wall_tiles(plan: WallPlan) -> tuple[Tile, ...]:
    """Every tile of a wall, bottom row first, each row from the left.

    A shaped wall's own list; for rectangles, the grid's tiles drawn the same
    way, so a caller can read any wall's outlines (requested 2026-12-07).
    """

    if plan.tiles:
        return plan.tiles
    tiles = []
    for row in range(plan.job.rows):
        for column in range(plan.job.columns):
            left, bottom = plan.tile_left(column), plan.tile_bottom(row)
            right, top = left + plan.tile_w, bottom + plan.tile_h
            tiles.append(
                Tile(
                    plan.tile_name(row, column),
                    row,
                    column,
                    ((left, bottom), (right, bottom), (right, top), (left, top)),
                    plan.job.stand_on,
                )
            )
    return tuple(tiles)


def print_frame(plan: WallPlan) -> WallPlan:
    """The wall turned so that the edge each tile stands on is every tile's left edge.

    A tile is built standing on its left edge (X up the tile, Z across the
    wall).  Turning the whole wall a quarter, half or three quarters of a turn
    first lets a tile standing on any other edge be built the same way: its
    relief leans as it prints and its layers run the way the turned wall's
    do.  Never a mirror image.  For the left edge this is the plan itself.

    Places on the turned wall from places on the wall as it hangs (``u`` from
    its left edge, ``v`` up from its bottom, ``W`` and ``H`` its size):
    right edge ``(W - u, H - v)``, bottom ``(v, W - u)``, top ``(H - v, u)``.
    """

    edge = plan.job.stand_on
    if edge == "left":
        return plan
    job = plan.job
    if edge == "right":
        return replace(
            plan,
            job=replace(job, stand_on="left"),
            heights=plan.heights[::-1, ::-1],
            problems=(),
        )
    heights = plan.heights.T[::-1] if edge == "bottom" else plan.heights.T[:, ::-1]
    return replace(
        plan,
        job=replace(job, columns=job.rows, rows=job.columns, stand_on="left"),
        wall_w=plan.wall_h,
        wall_h=plan.wall_w,
        pitch_u=plan.pitch_v,
        pitch_v=plan.pitch_u,
        tile_w=plan.tile_h,
        tile_h=plan.tile_w,
        heights=heights,
        problems=(),
    )


def _turned_place(plan: WallPlan, row: int, column: int) -> tuple[int, int]:
    """Where tile (``row``, ``column``) of a wall sits on :func:`print_frame`'s wall."""

    rows, columns = plan.job.rows, plan.job.columns
    edge = plan.job.stand_on
    if edge == "right":
        return rows - 1 - row, columns - 1 - column
    if edge == "bottom":
        return columns - 1 - column, row
    if edge == "top":
        return column, rows - 1 - row
    return row, column


def _arc(centre: tuple[float, float], radius: float, start: float, end: float) -> list:
    """Points round ``centre`` from ``start`` to ``end`` degrees, both ends included."""

    count = max(2, math.ceil(abs(end - start) / 15.0) + 1)
    return [
        (
            centre[0] + radius * math.cos(math.radians(angle)),
            centre[1] + radius * math.sin(math.radians(angle)),
        )
        for angle in np.linspace(start, end, count)
    ]


def _cleat_back(
    tile_h: float, half: float, groove: float, tip: float, hook_top: float, groove_bottom: float
) -> FloatArray:
    """The middle of the coil up a cleat tile's back, bottom corner to top corner.

    X runs up the tile and Y out from the wall.  The clay's own outside is the
    wall plane (Y 0); a lip at the bottom; a groove ``groove`` deep for the
    rail; and above it the hook, whose face slopes at 45 degrees from a blunt
    tip ``tip`` thick up to the top of the groove at ``hook_top``.  The coil
    turns round both inside corners of the groove on its own radius, so its
    outside meets them exactly, and the tip is blunt so the coil never lies
    on itself.
    """

    tip_at = hook_top - (groove - tip)
    points: list[tuple[float, float]] = [(half, half), (groove_bottom - half, half)]
    points += _arc((groove_bottom, groove), half, 180.0, 90.0)
    points += _arc((hook_top, groove), half, 90.0, -45.0)
    points.append((tip_at + half, tip - (math.sqrt(2.0) - 1.0) * half))
    points.append((tip_at + half, half))
    points.append((tile_h - half, half))
    return np.asarray(points, dtype=np.float64)


def _ledge_back(
    tile_h: float, half: float, groove: float, hook_bottom: float, groove_bottom: float
) -> FloatArray:
    """The middle of the coil up a ledge tile's back, bottom corner to top corner.

    As :func:`_cleat_back`, with the hook's face square instead of sloped: a
    lip at the bottom, then a notch ``groove`` deep from ``groove_bottom`` up
    to ``hook_bottom``, whose flat top rests on the top edge of a plain strip,
    then the wall plane again to the top.  The coil turns round both inside
    corners of the notch on its own radius, so its outside meets them
    exactly.  ``groove`` must be more than ``half``.
    """

    points: list[tuple[float, float]] = [(half, half), (groove_bottom - half, half)]
    points += _arc((groove_bottom, groove), half, 180.0, 90.0)
    points += _arc((hook_bottom, groove), half, 90.0, 0.0)
    points.append((hook_bottom + half, half))
    points.append((tile_h - half, half))
    return np.asarray(points, dtype=np.float64)


# ------------------------------------------------- from design to coil centre


def _ball(radius: float, step: float) -> tuple[tuple[float, float], ...]:
    """A round section of ``radius`` as shifts along a row (in samples) and the rise at each."""

    if radius <= 0.0:
        return ((0.0, 0.0),)
    count = max(3, math.ceil(radius / step))
    out = []
    for k in range(-count, count + 1):
        reach = radius * k / count
        out.append((reach / step, math.sqrt(max(radius * radius - reach * reach, 0.0))))
    return tuple(out)


def _roll(
    values: FloatArray,
    ball: tuple[tuple[float, float], ...],
    *,
    over: bool,
    beyond: float | None = None,
) -> FloatArray:
    """Roll ``ball`` along the last axis: over the values (the outside of a coil
    whose middle they are) or under them (the middle of a coil that stays below).

    Past either end the values carry on level, or stand at ``beyond`` if given.
    """

    count = values.shape[-1]
    pad = math.ceil(max(abs(shift) for shift, _ in ball)) + 1
    widths = [(0, 0)] * (values.ndim - 1) + [(pad, pad)]
    if beyond is None:
        padded = np.pad(values, widths, mode="edge")
    else:
        padded = np.pad(values, widths, mode="constant", constant_values=beyond)
    out: FloatArray | None = None
    for shift, rise in ball:
        whole = math.floor(shift)
        part = shift - whole
        here = padded[..., pad + whole : pad + whole + count]
        if part > 1e-9:
            after = padded[..., pad + whole + 1 : pad + whole + 1 + count]
            here = here + (after - here) * part
        if over:
            here = here + rise
            out = here if out is None else np.maximum(out, here)
        else:
            here = here - rise
            out = here if out is None else np.minimum(out, here)
    assert out is not None
    return out


def _coil_centre(face: FloatArray, step: float, half: float) -> FloatArray:
    """Where the middle of the coil runs so that its outside makes ``face``.

    Along the last axis (up the tile, within one layer).  The coil is rolled
    under the face, so raised shapes print at their true size instead of half
    a coil fat on each side.  A ridge too thin for the coil to get under would
    vanish that way; those are put back, and print one coil wide.
    """

    ball = _ball(half, step)
    under = _roll(face, ball, over=False)
    reachable = _roll(under, ball, over=True)
    # Everything the coil reaches part of, it keeps whole: flood ``reachable``
    # up to ``face`` without ever flowing down.
    kept = reachable.copy()
    last = kept.shape[-1] - 1
    for j in range(1, last + 1):
        np.minimum(face[..., j], np.maximum(kept[..., j], kept[..., j - 1]), out=kept[..., j])
    for j in range(last - 1, -1, -1):
        np.minimum(face[..., j], np.maximum(kept[..., j], kept[..., j + 1]), out=kept[..., j])
    return under + (face - kept)


# Past a tile's top and bottom edges there is no clay: the loop turns back there.
_NO_CLAY = -1.0e6
# The lean is held inside its limit.  The slicer cuts the mesh between the
# levels it was eased at and joins its samples with straight lines, which
# bridge the bottom of a narrow valley; measured on sliced tiles, that adds up
# to a quarter of the reach.
_LEAN_MARGIN = 0.8
# How far past the lean a one-line tile's Weaves and Images may carry its line
# before the potter is told: the slicer's own rounding, and no more.
_LEAN_SLACK_MM = 0.05


def lean_warning(plan: WallPlan, overstep_printed: float) -> str | None:
    """The sentence that tells the potter a one-line tile's Weaves and Images step
    its line past the lean, or None when they do not (:func:`lean_overstep`)."""

    if not plan.one_line or overstep_printed <= _LEAN_SLACK_MM:
        return None
    # Rounded up to the tenth, so a step past the lean never reads as none.
    tenths = math.ceil(plan.fired(overstep_printed) * 10.0 - 1e-6) / 10.0
    return (
        f"These Weaves and Images move each tile's line up to {tenths:g} mm further to the "
        "side from one layer to the next than Most a layer may lean allows, so some of the "
        "line may be laid with little under it. Make them shallower, or their waves longer."
    )


def line_break_warning(plan: WallPlan, breaks: int) -> str | None:
    """The sentence that tells the potter a one-line tile's line breaks between
    layers, or None when it is not known to (:func:`wall_look`'s ``line_breaks``).

    Each layer of a one-line tile carries on from where the layer below
    ended.  Where the Weaves and Images move the line's end more than a coil
    from one layer to the next it starts again instead (requested 2026-12-07).
    How many layers is for each tile's print file to say: the picture reads
    an Image half a layer from where the print lays it.
    """

    if not plan.one_line or breaks <= 0:
        return None
    one = plan.job.rows * plan.job.columns == 1
    return (
        "In places the line's end moves too far from one layer to the next to carry on, so "
        + ("the tile prints" if one else "the tiles print")
        + " as separate lines there. Turn Brackets to wire off on, or choose a gentler Weave "
        "or Image, to keep " + ("it" if one else "each") + " one line."
    )


def _ease_lean(centre: FloatArray, radius: float, step: float) -> FloatArray:
    """Ease the surface until every layer's coil has the layer below within reach.

    The first axis is the levels up the print, the last runs up the tile inside
    one level, and ``radius`` is how far a level's line may sit from the line
    below it, measured any way across the layer.  A point of a new layer that
    is further than that from the whole of the layer below has no clay under
    it, whether it has stepped out over the air or back over the hollow.

    A wall that leans too far is eased about its own middle: filled under at
    twice the lean, then cut back at the lean, so a cliff becomes a ramp that
    crosses it at mid-height.  A last pass in print order holds each level to
    the one below exactly.
    """

    levels = centre.shape[0]
    if radius <= 0.0 or levels < 2:
        return centre.copy()
    ball = _ball(radius, step)

    def held(
        values: FloatArray, reach: tuple[tuple[float, float], ...], *, over: bool
    ) -> FloatArray:
        out = values.copy()
        for below, order in ((-1, range(1, levels)), (1, range(levels - 2, -1, -1))):
            for i in order:
                limit = _roll(out[i + below], reach, over=over, beyond=_NO_CLAY)
                if over:
                    np.minimum(out[i], limit, out=out[i])
                else:
                    np.maximum(out[i], limit, out=out[i])
        return out

    out = held(held(centre, _ball(2.0 * radius, step), over=False), ball, over=True)
    for i in range(1, levels):
        np.clip(
            out[i],
            _roll(out[i - 1], ball, over=False, beyond=_NO_CLAY),
            _roll(out[i - 1], ball, over=True, beyond=_NO_CLAY),
            out=out[i],
        )
    return out


def _band(
    plan: WallPlan,
    row: int,
    lefts: FloatArray,
    levels: FloatArray,
    radius: float,
    *,
    preview: bool = False,
) -> tuple[FloatArray, FloatArray, FloatArray]:
    """The coil's middle across one row of tiles.

    ``lefts`` are the left edges of the tiles wanted and ``levels`` the heights
    up the print, from a tile's left edge, at which to work it out; ``radius``
    is how far one level's line may sit from the one below.  Returns the
    positions up the tile from its bottom edge, then the middle of the coil as
    designed and as eased for the lean, both indexed [level, tile, position].
    Each tile is eased on its own, as it prints.
    """

    job = plan.job
    half = job.coil_mm / 2.0
    run = plan.tile_h - job.coil_mm
    spans = max(2, math.ceil(run / 1.0))
    fine = 2 * spans + 1
    dx = run / (fine - 1)
    along = half + np.arange(spans + 1) * 2.0 * dx
    if preview and plan.relief_depth == 0.0:
        # As for shaped tiles, a blank wall needs neither sampling nor
        # lean correction. Its coil is a radius under the flat face.
        centre = np.full((len(levels), len(lefts), len(along)), max(plan.body - half, plan.floor))
        return along, centre, centre
    pad = math.ceil(2.0 * job.coil_mm / dx)
    up = plan.tile_bottom(row) + half + np.arange(-pad, fine + pad) * dx
    across = lefts[None, :] + levels[:, None]
    face = plan.body + plan.relief_depth * _sample(
        plan.heights, (across / plan.wall_w)[:, :, None], (up / plan.wall_h)[None, None, :]
    )
    centre = _coil_centre(face, dx, half)[:, :, pad : pad + fine : 2]
    centre = np.maximum(centre, plan.floor)
    eased = _ease_lean(centre, radius, 2.0 * dx)
    return along, centre, eased


# ------------------------------------------------------------- building tiles


def build_tile(plan: WallPlan, row: int, column: int) -> TileMesh:
    """One tile's mesh, standing on the edge its job chose: X along each layer, Y out
    from the wall, Z up the print.

    On its left edge, the one every tile stood on before, X runs up the tile and
    Z along the wall.  A one-line tile is an open sheet, the middle of its one
    coil, with its brackets if it has them (:func:`_line_sheet`).
    """

    if plan.problems:
        raise ValueError(plan.problems[0])
    if plan.laying is not None and plan.laying.lifts:
        lift = plan.laying.lifts.get(plan.tile_name(row, column), 0.0)
        if lift:
            job = replace(plan.job, swing_in_mm=plan.job.swing_in_mm + lift)
            plan = replace(
                plan,
                body=plan.body + lift,
                job=job,
                floor=plan.floor + lift if plan.one_line else plan.floor,
            )
    if plan.tiles:
        from clayline.shaped_tiles import build_piece

        tile = plan.tile_at(row, column)
        own = dict(plan.edge_plans).get(tile.edge)
        if own is not None:
            # A plain grid with Alternate on: the tile as the wall stood wholly
            # on its edge builds it (requested 2026-12-08).
            return build_tile(own, row, column)
        return build_piece(plan, tile)
    job = plan.job
    if not (0 <= row < job.rows and 0 <= column < job.columns):
        raise ValueError("That tile is not on this wall.")
    half = job.coil_mm / 2.0
    # Built as a tile on its left edge of the wall turned so that its own
    # edge is the left one.  For a tile on its left edge, the wall itself.
    frame = print_frame(plan)
    frame_row, frame_column = _turned_place(plan, row, column)

    levels = max(2, math.ceil(frame.tile_w / (0.47 * job.layer_mm))) + 1
    dz = frame.tile_w / (levels - 1)
    reach = _LEAN_MARGIN * job.lean_coils * job.coil_mm * dz / job.layer_mm
    up, designed, eased = _band(
        frame, frame_row, np.array([frame.tile_left(frame_column)]), np.arange(levels) * dz, reach
    )
    front = eased[:, 0, :]
    moved = float(np.abs(front - designed[:, 0, :]).max())
    from clayline.wall_pattern import WallTileFrame, frame_note

    left, bottom = plan.tile_left(column), plan.tile_bottom(row)
    wall_w, wall_h = plan.wall_w, plan.wall_h
    if plan.laying is not None:
        # The same pattern on every tile (requested 2026-12-08): its cell,
        # when all it lays is the same on every tile (2026-12-09).
        from clayline.same_pattern import pattern_frame

        left, bottom, wall_w, wall_h = pattern_frame(
            plan, plan.tile_name(row, column), left, bottom
        )
    note = frame_note(
        WallTileFrame(
            left=left,
            bottom=bottom,
            wall_w=wall_w,
            wall_h=wall_h,
            floor=plan.floor,
            coil=job.coil_mm,
            edge=job.stand_on,
            kind=("uline" if job.brackets else "line") if plan.one_line else "loop",
        )
    )
    if plan.one_line:
        vertices, faces = _line_sheet(plan, up, front, dz)
        return TileMesh(
            row=row,
            column=column,
            name=plan.tile_name(row, column),
            note=note,
            edge=job.stand_on,
            vertices=vertices.reshape(-1, 3),
            faces=faces,
            facts={
                # The tile as it hangs, its brackets wired off: one coil of clay
                # round the line its middle runs along.
                "size_printed": [
                    float(frame.tile_h),
                    float(front.max() - front.min() + job.coil_mm),
                    float(frame.tile_w),
                ],
                "eased_mm": moved,
                "deepest_printed": float(front.max() + half),
            },
        )

    back = frame.back
    front_x = up[::-1]
    ring = len(back) + len(front_x)
    vertices = np.empty((levels, ring, 3), dtype=np.float64)
    vertices[:, : len(back), 0] = back[:, 0]
    vertices[:, : len(back), 1] = back[:, 1]
    vertices[:, len(back) :, 0] = front_x
    vertices[:, len(back) :, 1] = front[:, ::-1]
    vertices[:, :, 2] = (np.arange(levels) * dz)[:, None]

    import shapely

    for level in (0, levels // 2, levels - 1):
        outline = shapely.Polygon(vertices[level, :, :2])
        if not outline.is_valid or outline.exterior.is_ccw is False:
            raise ValueError(f"Tile {plan.tile_name(row, column)} could not be drawn cleanly.")

    here = np.arange(ring)
    after = (here + 1) % ring
    base = (np.arange(levels - 1) * ring)[:, None]
    a = base + here
    b = base + after
    c = base + ring + after
    d = base + ring + here
    sides = np.concatenate(
        (np.stack((a, b, c), axis=2).reshape(-1, 3), np.stack((a, c, d), axis=2).reshape(-1, 3))
    )
    caps = [
        _cap(vertices[0, :, :2], 0, upward=False),
        _cap(vertices[-1, :, :2], (levels - 1) * ring, upward=True),
    ]
    faces = np.concatenate((sides, *caps)).astype(np.int64)
    points = vertices.reshape(-1, 3)

    return TileMesh(
        row=row,
        column=column,
        name=plan.tile_name(row, column),
        note=note,
        edge=job.stand_on,
        vertices=points,
        faces=faces,
        facts={
            "size_printed": [
                float(frame.tile_h),
                float(points[:, 1].max() + half),
                float(frame.tile_w),
            ],
            "eased_mm": moved,
            "deepest_printed": float(points[:, 1].max() + half),
        },
    )


def _line_sheet(
    plan: WallPlan, up: FloatArray, front: FloatArray, dz: float
) -> tuple[FloatArray, np.ndarray]:
    """A one-line tile's mesh: the middle of its one coil, as an open sheet.

    Mesh Mode runs the middle of the coil along the mesh, and a sheet open at
    both ends slices into one open line on every layer.  ``up`` are the
    places along a layer and ``front`` the coil's middle there, indexed
    [level, place]; levels are ``dz`` apart.  Each layer runs from the far end
    to the near one, so the sheet faces out from the wall.

    With brackets, the line turns at each end and runs straight back to one
    plane behind the tile: the face's point nearest the wall, less as far as
    the Weaves and Images can press the face in, less the bracket length.  So
    both brackets are flat upright walls with straight back edges, and
    neither is shorter than its length.  Answers the vertices, indexed
    [level, point, axis], and the triangles.
    """

    levels, count = front.shape
    bracket = plan.bracket_printed
    ring = count + (2 if bracket is not None else 0)
    vertices = np.empty((levels, ring, 3), dtype=np.float64)
    face = slice(1, -1) if bracket is not None else slice(None)
    vertices[:, face, 0] = up[::-1]
    vertices[:, face, 1] = front[:, ::-1]
    if bracket is not None:
        back = float(front.min()) - max(0.0, plan.job.swing_in_mm) - bracket
        vertices[:, 0, :2] = (up[-1], back)
        vertices[:, -1, :2] = (up[0], back)
    vertices[:, :, 2] = (np.arange(levels) * dz)[:, None]

    here = np.arange(ring - 1)
    base = (np.arange(levels - 1) * ring)[:, None]
    a = base + here
    b = base + here + 1
    c = base + ring + here + 1
    d = base + ring + here
    faces = np.concatenate(
        (np.stack((a, b, c), axis=2).reshape(-1, 3), np.stack((a, c, d), axis=2).reshape(-1, 3))
    ).astype(np.int64)
    return vertices, faces


def _cap(outline: FloatArray, base: int, *, upward: bool) -> np.ndarray:
    """A flat end over one outline, facing out, using only the outline's own points."""

    import shapely

    index = {(float(px), float(py)): base + k for k, (px, py) in enumerate(outline)}
    faces: list[tuple[int, int, int]] = []
    for triangle in shapely.constrained_delaunay_triangles(shapely.Polygon(outline)).geoms:
        corners = list(triangle.exterior.coords)[:3]
        ids = [index[(float(px), float(py))] for px, py in corners]
        (x0, y0), (x1, y1), (x2, y2) = corners
        turns_left = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0) > 0.0
        if turns_left != upward:
            ids.reverse()
        faces.append((ids[0], ids[1], ids[2]))
    return np.asarray(faces, dtype=np.int64).reshape(-1, 3)


# --------------------------------------------------------------- writing files


def obj_text(tile: TileMesh, *, title: str) -> str:
    safe = " ".join(str(title).split()) or "a wall"
    lines = [
        f"# Clayline wall tile {tile.name} of {safe}",
        f"# millimetres, Z up: prints standing on its {tile.edge} edge",
    ]
    if tile.note:
        # Where the tile sits on its wall, so Mesh Mode lays Weaves and Images
        # on its face in line with its neighbours.
        lines.append(f"# {tile.note}")
    lines.append(f"o tile-{tile.name}")
    lines.extend(f"v {x:.4f} {y:.4f} {z:.4f}" for x, y, z in tile.vertices.tolist())
    lines.extend(f"f {a + 1} {b + 1} {c + 1}" for a, b, c in tile.faces.tolist())
    return "\n".join(lines) + "\n"


def stl_bytes(tile: TileMesh, *, title: str) -> bytes:
    corners = tile.vertices[tile.faces].astype(np.float32)
    normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    length = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, length, out=np.zeros_like(normals), where=length > 0.0)
    records = np.zeros(len(corners), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    records["n"] = normals
    records["v"] = corners
    # An STL has room for 80 letters and no more.  They say where the tile sits
    # on its wall, which Mesh Mode reads; a tile with no such note says its name.
    words = tile.note or f"Clayline wall tile {tile.name} of {title}"
    header = words.encode("ascii", "replace")[:80]
    return header.ljust(80, b" ") + struct.pack("<I", len(corners)) + records.tobytes()


# The three figures every print file's header gives (emit.py), as named here.
_PRINT_STATS = (
    ("volume_mm3", "; stats.body_volume_mm3="),
    ("wet_weight_g", "; stats.wet_weight_g="),
    ("print_seconds", "; stats.estimated_print_time_seconds="),
)
# The header is read no further than this.
_STATS_BYTES = 32 * 1024


def print_stats(gcode: Any) -> dict[str, float] | None:
    """A print file's clay and printing time, read from its header: ``volume_mm3``,
    ``wet_weight_g`` and ``print_seconds``, or None if any is missing.  Never
    raises, whatever it is handed (requested 2026-12-07)."""

    try:
        head = bytes(gcode[:_STATS_BYTES]).decode("utf-8", "replace")
        found: dict[str, float] = {}
        for line in head.splitlines():
            for key, start in _PRINT_STATS:
                if key not in found and line.startswith(start):
                    number = float(line[len(start) :].strip())
                    if math.isfinite(number) and number >= 0.0:
                        found[key] = number
        return found if len(found) == len(_PRINT_STATS) else None
    except Exception:
        return None


def clay_totals(per_tile: Mapping[str, Mapping[str, float]]) -> dict[str, Any] | None:
    """The clay and printing time of the tiles named, added up, and the heaviest
    tile (on a tie, the one named first).  None when no tile is named."""

    if not per_tile:
        return None
    heaviest: dict[str, Any] | None = None
    for name, stats in per_tile.items():
        if heaviest is None or stats["wet_weight_g"] > heaviest["wet_weight_g"]:
            heaviest = {"name": name, **{key: float(stats[key]) for key, _ in _PRINT_STATS}}
    return {
        "tiles": len(per_tile),
        **{key: float(sum(stats[key] for stats in per_tile.values())) for key, _ in _PRINT_STATS},
        "heaviest": heaviest,
    }


def export_tiles(
    plan: WallPlan,
    folder: str | Path,
    *,
    file_type: str = "obj",
    progress: Callable[[int, int], None] | None = None,
    print_file: Callable[[TileMesh, str, bytes], tuple[bytes, int] | None] | None = None,
    pattern: Any | None = None,
    counter: Any | None = None,
    wall_file: Callable[[], str | None] | None = None,
) -> dict[str, Any]:
    """Write every tile of the wall into ``folder``, with a sheet that maps them.

    ``print_file``, when given, is asked for each tile's print file as soon as
    the tile's own file is written: it is handed the tile, that file's name and
    its bytes, and answers with the print file and how many warnings it
    carries, or ``None`` for a tile that has none.  A print file is written
    beside the tile's file under the same name, ending ``.gcode``.  This module
    does not slice; the caller does.

    ``pattern`` is the wall's Weaves and Images, if it has any.  They are laid
    as the coil is laid, so they are in the print files alone: a tile's own
    file is the plain tile.  The picture shows them, and the sheet says so.

    ``counter``, a :class:`clayline.wall_clay.ClayCounter` for this wall, is
    filled while the picture is drawn, so every tile's clay and printing time
    is known even with no print file; the sheet's list of tiles gives them as
    about so much (requested 2026-12-08).

    ``wall_file``, when given, is asked once the tiles are written for the
    name of the wall's project file in ``folder``, or ``None`` when it is not
    there; the sheet names it, so the folder is enough to make any tile again
    (requested 2026-12-08).

    Returns the folder, the tiles written (name, row, column, file, print file,
    its warnings and facts), and the names of the sheet and of the picture of
    the wall.  ``clay`` is the print files' clay and printing time added up
    (:func:`clay_totals`), or None when no print file gave them; ``counted``
    is ``counter``'s figures (each tile's by name), or None without one.
    """

    if file_type not in FILE_TYPES:
        raise ValueError(f"unknown file type {file_type!r}; use one of {', '.join(FILE_TYPES)}")
    if plan.problems:
        raise ValueError(plan.problems[0])
    target = Path(folder)
    target.mkdir(parents=True, exist_ok=True)
    job = plan.job
    title = plan.relief.name
    stem = file_stem(plan)
    written: list[dict[str, Any]] = []
    figures: dict[str, dict[str, float]] = {}
    places = (
        [(tile.row, tile.column) for tile in plan.tiles]
        if plan.tiles
        else [(row, column) for row in range(job.rows) for column in range(job.columns)]
    )
    total = len(places)
    groups: list[dict[str, Any]] | None = None
    if plan.laying is not None:
        # The same pattern on every tile (requested 2026-12-08), or tiles with
        # settings of their own (2026-12-09): tiles that are the same share one
        # file and one print file, and each prints with its own pattern.
        from clayline.same_pattern import write_groups

        written, figures, groups = write_groups(
            plan, target, places, file_type=file_type, progress=progress, print_file=print_file
        )
        places = []
    for row, column in places:
        tile = build_tile(plan, row, column)
        path = target / f"{stem}-{tile.name}.{file_type}"
        if file_type == "obj":
            content = obj_text(tile, title=title).encode("utf-8")
        else:
            content = stl_bytes(tile, title=title)
        path.write_bytes(content)
        printed, warnings = None, 0
        if print_file is not None:
            made = print_file(tile, path.name, content)
            if made is not None:
                printed = f"{path.stem}.gcode"
                (target / printed).write_bytes(made[0])
                warnings = int(made[1])
                stats = print_stats(made[0])
                if stats is not None:
                    figures[tile.name] = stats
        written.append(
            {
                "name": tile.name,
                "row": row,
                "column": column,
                "file": path.name,
                "print_file": printed,
                "print_warnings": warnings,
                **tile.facts,
            }
        )
        if progress is not None:
            progress(len(written), total)
    look = wall_look(plan, pattern=pattern, clay=counter)
    picture = png_bytes(shaded(look["surface"], look["cell"], look["lines"]))
    clay = clay_totals(figures)
    counted = None if counter is None else counter.totals()
    picture_name = f"{stem}-wall.png"
    sheet_name = f"{stem}-tile-sheet.html"
    (target / picture_name).write_bytes(picture)
    (target / sheet_name).write_text(
        tile_sheet_html(
            plan,
            look,
            picture,
            file_type=file_type,
            unprinted=(
                None
                if print_file is None
                else [tile["name"] for tile in written if tile["print_file"] is None]
            ),
            warned=[tile["name"] for tile in written if tile["print_warnings"]],
            patterned=pattern is not None,
            clay=clay,
            per_tile=figures,
            counted=counted,
            wall_file=None if wall_file is None else wall_file(),
            groups=groups,
        ),
        encoding="utf-8",
    )
    answer = {
        "folder": str(target),
        "tiles": written,
        "sheet": sheet_name,
        "picture": picture_name,
        "eased_mm": look["eased"],
        "eased_share": look["eased_share"],
        "clay": clay,
        "counted": counted,
    }
    if groups is not None:
        answer["groups"] = groups
    return answer


def _length(mm: float) -> str:
    """A length a potter reads either way: millimetres, then inches."""

    if mm >= 100.0:
        return f"{mm:,.0f} mm ({mm / 25.4:.1f} in)"
    return f"{mm:.1f} mm ({mm / 25.4:.2f} in)"


def pattern_room(plan: WallPlan) -> tuple[float | None, float | None, float | None]:
    """How far a wall's Weaves and Images may press its face in, push it out, and both.

    Printed millimetres, read from the same sums :func:`plan_wall` checks a
    tile's depth with (requested 2026-12-07: Amplitude's far end fills the
    tile).  With Tile depth typed, the face may go in until it meets the
    back's two coils and its hanger, and out until the tile is as deep as the
    printer's bed allows.  With Tile depth left to follow, or on a one-line
    tile, the tile grows with the swing, so the bed limits the two together.
    """

    from clayline.profiles import load_profile

    job = plan.job
    swing_in = max(0.0, job.swing_in_mm)
    bounds = load_profile(job.profile).work_bounds
    bed = bounds.max_y - bounds.min_y - BED_MARGIN_MM
    if job.design == "line" or job.body_depth_mm is None:
        brackets = job.bracket_mm * plan.grow if job.design == "line" and job.brackets else 0.0
        return None, None, max(0.0, bed - brackets - (plan.body - swing_in) - plan.relief_depth)
    # The back's two coils, and the hanger's groove while one is asked for;
    # on a flat tile, the coil kept for its inside or its cut tips too.
    needs = plan.hanger_needs
    back = needs[1] - swing_in if needs is not None else plan.floor + 0.5 * job.coil_mm
    return (
        max(0.0, plan.body - back),
        max(0.0, bed - plan.body - plan.relief_depth),
        None,
    )


def _sheet_inside(job: TileJob) -> str:
    """What the sheet says of a tile's inside: the wall's own, as Inside each
    tile has it (requested 2026-12-08), and how to set Mesh Mode to match for
    a tile's file loaded there by hand."""

    def layers(count: int) -> str:
        return f"{count} layer" + ("" if count == 1 else "s")

    if job.interior == "solid":
        laid, mesh = "solid clay all through", "Interior to Solid"
    elif job.interior == "infill":
        closed = (
            f"{layers(job.bottom_layers)} closing the edge it stands on and "
            f"{layers(job.roof_layers)} its last edge"
            if job.bottom_layers or job.roof_layers
            else "open at both edges"
        )
        laid = f"laid with ribs inside, {closed}"
        mesh = (
            f"Interior to Infill, Base layers to {job.bottom_layers} and Roof layers to "
            f"{job.roof_layers}"
        )
    else:
        closed = (
            f"{layers(job.bottom_layers)} closing the edge it stands on"
            if job.bottom_layers
            else "open at both edges"
        )
        laid = f"hollow, {closed}"
        mesh = f"Interior to Hollow and Bottom layers to {job.bottom_layers}"
    more = ""
    if job.vase and job.interior == "hollow":
        more += " It prints as one unbroken line up the tile."
        mesh += ", with Vase mode on"
    if job.supports:
        more += " Supports are built round it."
        mesh += ", with Supports on"
    return (
        f"<li>Each tile is {laid}, as Inside each tile is set on the wall.{more} Opened with "
        f"Open in Mesh Mode, a tile takes these settings with it; loaded there by hand, set "
        f"{mesh}.</li>"
    )


def stand_off_printed(plan: WallPlan) -> dict[str, float]:
    """How far a wall stands out from the wall it hangs on, and what makes that up.

    Printed millimetres.  ``stands_out`` is the wall to the furthest point of
    a tile's face.  It is ``back``, everything behind the face's deepest
    press (the hanger's groove, which ``hanger`` gives alone, the back's
    coils, any room kept inside, and the depth typed past the least), then
    ``trough`` and ``crest``, how far the Weaves and Images press the face in
    and push it out, and ``relief``, the relief's own depth.  ``least`` is the
    shallowest Tile depth that prints on this wall, and ``least_back`` the
    back's share of it.  ``flat_back`` and ``line_back`` are what the back
    takes on a flat tile and on a one-line tile (requested 2026-12-08: the
    shallowest wall covering possible).
    """

    job = plan.job
    coil = job.coil_mm
    trough = max(0.0, job.swing_in_mm)
    crest = max(0.0, job.swing_out_mm)
    if plan.laying is not None:
        crest = max(crest, plan.laying.front_reach)
    # A flat tile with its edge closed, or Ribs or Solid inside, keeps a coil
    # more; one cut to an outline, or cut to fit where sizes meet, keeps two
    # (plan_wall).
    filled = job.interior != "hollow" or job.bottom_layers > 0
    from clayline.graded_shapes import own_path
    from clayline.wall_openings import reach

    outlined = (
        job.outline != "rectangle"
        or reach(job, plan.wall_w, plan.wall_h, plan.grow)
        or (is_graded(job) and own_path(job))
    )
    flat_back = 2.0 * coil + (2.0 * coil if outlined else coil if filled else 0.0)
    if plan.one_line:
        least_back = plan.body - trough
        hanger = 0.0
    else:
        least_back = plan.floor + 0.5 * coil
        hanger = max(0.0, least_back - 2.0 * coil) if job.design in HANGERS else 0.0
    return {
        "stands_out": plan.body + plan.relief_depth + crest,
        "back": plan.body - trough,
        "hanger": hanger,
        "trough": trough,
        "crest": crest,
        "relief": plan.relief_depth,
        "least": least_back + trough,
        "least_back": least_back,
        "flat_back": flat_back,
        "line_back": coil,
    }


def stand_off(plan: WallPlan) -> dict[str, float]:
    """:func:`stand_off_printed`, fired."""

    return {key: plan.fired(value) for key, value in stand_off_printed(plan).items()}


def printed_across(job: TileJob, extent: float) -> float:
    """A tile's size across its layers as it prints, printed: whole layers, the
    first one layer up, and one more where half a layer or more of the tile
    is left above the last (clayline.slice_form._top_layer_heights)."""

    layer = job.layer_mm
    count = math.floor(extent / layer + 1e-9)
    if extent - count * layer >= 0.5 * layer - max(1e-9, abs(extent) * 1e-9):
        count += 1
    return count * layer


def _printed_box(job: TileJob, tile: Tile) -> tuple[float, float, float, float]:
    """A tile's left, bottom, right and top on the wall as it prints, printed:
    its size across its layers rounds to whole layers from the edge on the bed."""

    left, bottom, width, height = tile.box
    if tile.edge in ("left", "right"):
        across = printed_across(job, width)
        if tile.edge == "right":
            left += width - across
        return left, bottom, left + across, bottom + height
    across = printed_across(job, height)
    if tile.edge == "top":
        bottom += height - across
    return left, bottom, left + width, bottom + across


def turned_joints(plan: WallPlan) -> dict[str, Any] | None:
    """With Alternate on (requested 2026-12-08): how much taller and wider the
    turned tiles print than the tiles on the chosen edge, and the narrowest and
    widest joints beside them, fired; None with Alternate off or no tile turned.

    A tile's size across its layers rounds to whole layers, so a tile turned a
    quarter rounds the other way.  Read from the sizes the slicer prints at,
    the first layer one layer up."""

    job = plan.job
    if not alternates(job) or not plan.tiles:
        return None
    turned = TURNED_EDGE[job.stand_on]
    on_turned = [tile for tile in plan.tiles if tile.edge == turned and tile.cut_from is None]
    if not on_turned:
        return None
    taller = wider = 0.0
    for tile in on_turned:
        _left, _bottom, width, height = tile.box
        if turned in ("bottom", "top"):
            tall, wide = printed_across(job, height) - height, width - printed_across(job, width)
        else:
            tall, wide = height - printed_across(job, height), printed_across(job, width) - width
        taller = tall if abs(tall) > abs(taller) else taller
        wider = wide if abs(wide) > abs(wider) else wider
    boxes = {id(tile): _printed_box(job, tile) for tile in plan.tiles}
    by_left: dict[float, list[Tile]] = {}
    by_bottom: dict[float, list[Tile]] = {}
    for tile in plan.tiles:
        left, bottom, _width, _height = tile.box
        by_left.setdefault(round(left, 5), []).append(tile)
        by_bottom.setdefault(round(bottom, 5), []).append(tile)
    gaps = []
    for tile in plan.tiles:
        left, bottom, width, height = tile.box
        mine = boxes[id(tile)]
        for other in by_left.get(round(left + width + plan.joint, 5), ()):
            o_left, o_bottom, _w, o_height = other.box
            if (tile.edge == turned or other.edge == turned) and (
                min(bottom + height, o_bottom + o_height) - max(bottom, o_bottom) > 1e-6
            ):
                gaps.append(boxes[id(other)][0] - mine[2])
        for other in by_bottom.get(round(bottom + height + plan.joint, 5), ()):
            o_left, o_bottom, o_width, _h = other.box
            if (tile.edge == turned or other.edge == turned) and (
                min(left + width, o_left + o_width) - max(left, o_left) > 1e-6
            ):
                gaps.append(boxes[id(other)][1] - mine[3])
    if not gaps:
        return None
    return {
        "taller_fired": plan.fired(taller),
        "wider_fired": plan.fired(wider),
        "joints_fired": [plan.fired(min(gaps)), plan.fired(max(gaps))],
    }


def joint_words(joints: Mapping[str, Any] | None) -> str:
    """The line beside Alternate about the joints at the turned tiles, or empty
    when the turned tiles print the size of the rest (requested 2026-12-08)."""

    if joints is None:
        return ""
    parts = []
    taller, wider = joints["taller_fired"], joints["wider_fired"]
    if abs(taller) >= 0.05:
        parts.append(f"{abs(taller):.1f} mm {'taller' if taller > 0 else 'shorter'}")
    if abs(wider) >= 0.05:
        parts.append(f"{abs(wider):.1f} mm {'wider' if wider > 0 else 'narrower'}")
    if not parts:
        return ""
    low, high = joints["joints_fired"]
    if low < 0.05:
        return (
            f"The turned tiles come out {' and '.join(parts)}, so some of them meet the tile "
            "beside them with no joint. A wider gap between tiles keeps a joint."
        )
    between = f"{low:.1f} mm" if f"{low:.1f}" == f"{high:.1f}" else f"{low:.1f} to {high:.1f} mm"
    return (
        f"The turned tiles come out {' and '.join(parts)}, so the joints beside them are {between}."
    )


def alternate_facts(plan: WallPlan) -> dict[str, Any]:
    """What Alternate the edge it stands on does to a wall (requested 2026-12-08):
    the choice, the edges, the tiles on each, those kept on the chosen edge and
    why, and the joints beside the turned tiles."""

    job = plan.job
    turned = TURNED_EDGE[job.stand_on]
    tiles = wall_tiles(plan)
    joints = turned_joints(plan)
    return {
        "choice": job.alternate,
        "edge": job.stand_on,
        "turned_edge": turned,
        "turned": [tile.name for tile in tiles if tile.edge == turned],
        "kept": list(plan.kept),
        "kept_says": plan.kept_says,
        "joints": joints,
        "joint_says": joint_words(joints),
    }


def wall_facts(plan: WallPlan) -> dict[str, Any]:
    """The sizes of a planned wall, fired and as printed, in millimetres."""

    job = plan.job
    reach = max(0.0, job.swing_out_mm, plan.laying.front_reach if plan.laying else 0.0)
    deepest = plan.body + plan.relief_depth + reach
    facts: dict[str, Any] = {
        "tiles": len(plan.tiles) if plan.tiles else job.rows * job.columns,
        "columns": job.columns,
        "rows": job.rows,
        # The design built, and the one chosen: a hanger that does not fit is
        # left off, and ``warnings`` say why.
        "design": job.design,
        "design_asked": plan.design_asked or job.design,
        "shrinkage_percent": job.shrinkage_percent,
        "wall_fired": [plan.fired(plan.wall_w), plan.fired(plan.wall_h)],
        "wall_printed": [plan.wall_w, plan.wall_h],
        "tile_fired": [plan.fired(plan.tile_w), plan.fired(plan.tile_h)],
        "tile_printed": [plan.tile_w, plan.tile_h],
        "joint_fired": job.joint_mm,
        "relief_depth_fired": plan.fired(plan.relief_depth),
        "relief_depth_printed": plan.relief_depth,
        "tile_depth_fired": [plan.fired(plan.body), plan.fired(deepest)],
        "tile_depth_printed": [plan.body, deepest],
        "layers": max(1, round(plan.print_size[1] / job.layer_mm)),
        "coil_mm": job.coil_mm,
        "layer_mm": job.layer_mm,
        "step_mm": job.lean_coils * job.coil_mm,
        "lean_degrees": math.degrees(math.atan(job.lean_coils * job.coil_mm / job.layer_mm)),
        "problems": list(plan.problems),
        "warnings": list(plan.warnings),
        # What the cleat or ledge chosen needs from the tiles, fired: the least
        # tile height and the least tile depth.  Said for the design asked, so
        # tiles made flat still say what would keep the hanger (requested
        # 2026-12-06).  None for a flat tile.
        "hanger_needs": (
            None
            if plan.hanger_needs is None
            else {
                "tile_height_fired": plan.fired(plan.hanger_needs[0]),
                "tile_depth_fired": plan.fired(plan.hanger_needs[1]),
                # The thinnest rail the hook can bear on, as the wood is cut:
                # a rail is never fired (requested 2026-12-07).
                "rail_thickness": plan.fired(plan.hanger_needs[2]),
            }
        ),
        # The edge of each tile, as it hangs, that stands on the bed to print.
        "stand_on": job.stand_on,
        # A one-line tile's brackets, wired off once it is firm.  None for
        # every other tile.
        "brackets": (
            {"on": bool(job.brackets), "length_fired": float(job.bracket_mm)}
            if plan.one_line
            else None
        ),
    }
    if plan.rail_seat is not None:
        pitch = plan.fired(plan.pitch_v)
        seat = plan.fired(plan.rail_seat)
        rail: dict[str, Any] = {
            "thickness": job.rail_thickness_mm,
            "height": job.rail_height_mm,
            "clearance": job.rail_clearance_mm,
        }
        if plan.backs:
            # Tiles in steps each hang on a short rail of their own
            # (requested 2026-12-07), so the list has every piece.
            rail["pieces"] = rail_pieces(plan)
        elif (is_smooth(job) or _cut_to_fit(job)) and plan.tiles:
            # So does each Smooth tile that fits a level groove; the rest
            # are flat, and the sheet counts them
            # (requested 2026-12-07).  So does each tile of every other shape
            # in steps whose band holds the groove (requested 2026-12-08).
            rail["pieces"] = rail_pieces(plan)
            rail["flat_tiles"] = len(plan.tiles) - len(rail["pieces"])
        else:
            # A row whose rail was placed lower has its own height up its
            # tiles (requested 2026-12-08).
            rail["top_edges_fired"] = [
                row * pitch
                + (
                    plan.fired(plan.row_seats[row])
                    if plan.row_seats and plan.row_seats[row] is not None
                    else seat
                )
                for row in range(job.rows)
            ]
        # A cleat tile is offered up with its rail in the groove, then
        # lowered: the tip of its hook, two coils thick, starts above the
        # rail's top edge and ends this far below it.  A ledge's square
        # notch goes straight on and is not lowered past the strip.
        rail["lift_fired"] = (
            max(0.0, job.rail_thickness_mm - plan.fired(2.0 * job.coil_mm))
            if job.design == "cleat"
            else 0.0
        )
        # Up the tile (requested 2026-12-08): how far up a whole tile, from
        # its bottom edge, its rail's top edge sits, fired: the height typed
        # when the tiles hold it, else auto's for the whole tiles (the
        # biggest, on a wall of tiles in steps); each row's own where rows
        # differ; and what is said beside the box, if anything.
        rail["up_fired"] = seat
        if plan.row_seats:
            rail["rows_up_fired"] = [
                plan.fired(own) if own is not None else seat for own in plan.row_seats
            ]
        if plan.rail_up_note:
            rail["up_note"] = plan.rail_up_note
        # The tallest rail every tile that hangs keeps its hook on, as the
        # wood is cut (requested 2026-12-08): the line under the rail's boxes
        # says it.
        tallest = tallest_rail(plan)
        if tallest is not None:
            rail["tallest"] = tallest
        facts["rail"] = rail
    if job.shape != "rectangle":
        # Said for shaped walls only, so a wall of rectangles says what it said.
        facts["shape"] = job.shape
        facts["brick_kind"] = job.brick_kind
        facts["parts"] = sum(1 for tile in plan.tiles if tile.part)
        if plan.tiles:
            # The tallest tile as it stands, whatever its shape.
            from clayline.shaped_tiles import printed_rise

            tallest = max(printed_rise(plan, tile) for tile in plan.tiles)
            facts["layers"] = max(1, round(tallest / job.layer_mm))
        if plan.whole is not None:
            facts["tile_fired"] = [plan.fired(plan.whole[0]), plan.fired(plan.whole[1])]
            facts["tile_printed"] = [plan.whole[0], plan.whole[1]]
        if job.brick_kind == "leaning":
            from clayline.shaped_tiles import lean_of

            facts["lean_degrees_asked"] = lean_of(job)
        if job.shape in ("triangle", "diamond"):
            from clayline.triangle_tiles import point_flat

            facts["point_flat_fired"] = plan.fired(point_flat(job, plan.grow))
        if job.shape == "diamond":
            facts["diamond_kind"] = job.diamond_kind
        from clayline.shaped_hangers import flat_need, rail_tops, takes_hanger

        if (
            "rail" in facts
            and plan.tiles
            and takes_hanger(job)
            and not is_smooth(job)
            and not _cut_to_fit(job)
        ):
            # Each row's rail at its own band's top (requested 2026-12-07).
            # None for a row made flat all along: it needs no rail.
            facts["rail"]["top_edges_fired"] = [
                None if top is None else plan.fired(top) for top in rail_tops(plan)
            ]
        if (
            facts["hanger_needs"] is not None
            and job.shape == "diamond"
            and takes_hanger(job)
            and not is_smooth(job)
        ):
            # A wide diamond's groove runs along its flat at the points, so
            # the page's line names the flat it needs (requested 2026-12-07).
            asked = replace(job, design=plan.design_asked or job.design)
            facts["hanger_needs"]["point_flat_fired"] = plan.fired(flat_need(asked, plan.grow))
    if alternates(job):
        # Alternate the edge it stands on (requested 2026-12-08), said only
        # when it is on, so every other wall says what it said.
        facts["alternate"] = alternate_facts(plan)
        if plan.tiles:
            from clayline.shaped_tiles import printed_rise

            tallest = max(printed_rise(plan, tile) for tile in plan.tiles)
            facts["layers"] = max(1, round(tallest / job.layer_mm))
    if job.openings or job.gaps:
        # Said for a wall with openings or tiles left out only (requested
        # 2026-12-08), so every other wall says what it said.
        from clayline import wall_openings

        facts.update(wall_openings.facts(plan))
    if job.outline != "rectangle" or plan.holes:
        # Said for a wall cut by an outline only (requested 2026-12-07), or
        # by openings (requested 2026-12-08), so every other wall says what
        # it said.
        # In the order they were said before openings, so an outline's facts
        # answer byte for byte as they did.
        if job.outline != "rectangle":
            facts["outline"] = job.outline
        facts["parts"] = sum(1 for tile in plan.tiles if tile.part)
        if job.outline != "rectangle":
            facts["left_out"] = list(plan.left_out)
            facts["joined"] = list(plan.joined)
        if plan.outline_parts:
            # An outline of shapes that don't touch (requested 2026-12-08):
            # where each part sits, fired from the wall's bottom left, and
            # how many tiles it has.
            from clayline.wall_outlines import parts_of

            facts["outline_parts"] = [
                {"across_fired": across, "up_fired": up, "tiles": len(names)}
                for across, up, names in parts_of(plan)
            ]
        # Tiles that change size smoothly, and every other shape in steps,
        # cut as they were laid (requested 2026-12-08): each stands at its
        # own angle or on its own edge, read as it prints.
        cut_first = is_smooth(job) or _cut_to_fit(job)
        if plan.tiles and cut_first:
            from clayline.shaped_tiles import printed_rise

            tallest = max(printed_rise(plan, tile) for tile in plan.tiles)
            facts["layers"] = max(1, round(tallest / job.layer_mm))
        elif plan.tiles:
            from clayline.shaped_tiles import print_size

            tallest = max(print_size(tile.edge, tile.box)[1] for tile in plan.tiles)
            facts["layers"] = max(1, round(tallest / job.layer_mm))
        from clayline.shaped_hangers import takes_hanger

        if (
            "rail" in facts
            and plan.tiles
            and not plan.backs
            and not takes_hanger(job)
            and not cut_first
        ):
            # A row whose every piece hangs without its groove needs no rail.
            # (Hexagons, fish scales and wide diamonds say so by rail_tops.)
            from clayline.wall_outlines import keeps_groove

            hung = {tile.row for tile in plan.tiles if keeps_groove(plan, tile)}
            facts["rail"]["top_edges_fired"] = [
                top if row in hung else None
                for row, top in enumerate(facts["rail"]["top_edges_fired"])
            ]
        from clayline.shaped_hangers import takes_hanger as whole_rows

        if (
            "rail" in facts
            and "top_edges_fired" in facts["rail"]
            and (job.outline != "rectangle" or not whole_rows(job))
        ):
            # Hexagons, fish scales and wide diamonds cut by openings alone
            # keep their whole-row rails, and the sheet says the rail shows
            # through the openings (requested 2026-12-08).
            # Each row's rail stops short of the outline, behind the layers
            # that hold the whole groove (requested 2026-12-08): each
            # stretch's left end from the wall's left edge, and its length.
            # On every shape, so no rail runs behind a part tile with a flat
            # back.
            from clayline.wall_outlines import rail_runs

            facts["rail"]["runs_fired"] = [
                None
                if spans is None
                else [[plan.fired(start), plan.fired(end - start)] for start, end in spans]
                for spans in rail_runs(plan)
            ]
        if "rail" in facts and plan.tiles and not cut_first:
            # Part tiles hung by a hook shorter than they are wide take a dab
            # of adhesive as well (requested 2026-12-08).
            from clayline.wall_outlines import short_hooks

            shorts = short_hooks(plan)
            if shorts:
                facts["rail"]["short_hooks"] = shorts
            if any(t.edge_channel is not None for t in plan.tiles):
                from clayline.wall_outlines import keeps_groove

                # A rail can pass through a short corner without supporting
                # the whole piece. Never present clearance alone as support.
                rail = facts["rail"]
                rail["no_groove"] = [t.name for t in plan.tiles if not keeps_groove(plan, t)]
                rail["partial_support"] = [
                    t.name for t in plan.tiles if t.edge_channel and not t.edge_channel.supported
                ]
    if is_graded(job):
        # Said for tiles in steps only (requested 2026-12-07), so every other
        # wall says what it said.  ``tile_fired`` stays the biggest tile.
        facts["tile_sizes"] = job.tile_sizes
        facts["grow_point"] = [float(value) for value in job.grow_point or ()]
        facts["sizes_asked"] = job.sizes
        # The most sizes whose smallest still prints: what Sizes follows.
        from clayline import graded_shapes
        from clayline.graded_tiles import most_sizes

        cut_to_fit = graded_shapes.own_path(job)
        # Every other shape in steps reads the job the wall was planned with,
        # its hanger as asked, so Sizes on auto gives the number planned.
        planned = replace(job, design=plan.design_asked or job.design) if cut_to_fit else job
        if cut_to_fit and plan.outline is not None:
            # Inside an outline (requested 2026-12-08), the number the wall
            # was planned with there.
            from clayline.wall_outlines import outline_region

            facts["sizes_most"] = graded_shapes.sizes_most(
                planned,
                plan.pitch_u,
                plan.pitch_v,
                plan.joint,
                outline_region(plan.outline_parts or (plan.outline,)),
            )
        else:
            facts["sizes_most"] = most_sizes(planned, plan.pitch_u, plan.pitch_v, plan.joint)
        facts["sizes"] = graded_sizes(plan)
        if cut_to_fit:
            # The big tiles every other shape is laid from (requested
            # 2026-12-08), so the page works out the steps while a place moves.
            facts["steps_big"] = graded_shapes.big_facts(plan)
        if size_fields.many(job):
            # Any number of places of any kind (requested 2026-12-08); a wall
            # of one dot says what it said.  A place keeps biggest the big
            # tiles whose middles it holds.
            from clayline.graded_tiles import big_middles

            middles = (
                graded_shapes.big_middles(plan)
                if cut_to_fit
                else big_middles(job, plan.pitch_u, plan.pitch_v, plan.joint)
            )
            facts.update(
                size_fields.report(
                    size_fields.fields_of(job), plan.wall_w, plan.wall_h, plan.grow, middles
                )
            )
    if is_smooth(job):
        # Said for tiles that change size smoothly only (requested
        # 2026-12-07).  ``tile_fired`` stays the biggest tile asked for.
        from clayline.smooth_tiles import smooth_facts

        facts.update(smooth_facts(plan))
        if size_fields.many(job):
            # The tiles' middles are where their names go.  A refused wall
            # has no tiles, so no place is judged too small on it.
            middles = (
                [
                    (
                        sum(point[0] for point in tile.outline) / len(tile.outline),
                        sum(point[1] for point in tile.outline) / len(tile.outline),
                    )
                    for tile in plan.tiles
                ]
                if plan.tiles
                else None
            )
            facts.update(
                size_fields.report(
                    size_fields.fields_of(job), plan.wall_w, plan.wall_h, plan.grow, middles
                )
            )
    if plan.holes and "places" in facts:
        # A place whose middle an opening covers says so beside it
        # (requested 2026-12-08).
        from clayline import wall_openings

        wall_openings.mark_places(plan, facts["places"])
    return facts


def tallest_rail(plan: WallPlan) -> float | None:
    """The tallest rail, as the wood is cut, on which every tile and part tile
    of a wall of rectangles or level bricks that hangs now still keeps its hook
    (requested 2026-12-08, plan section 12, part 3): a taller rail asks a taller
    groove, reaching further down from the hook, and the tiles' height pays for
    it.

    A whole tile keeps its hook while it is as tall as the hanger needs
    (:func:`_hanger`).  A part tile keeps it while its layers still hang with
    the groove reaching that much further down (clayline.wall_outlines.lip_room),
    its row's rail where it is: so while a row's own rail keeps the clay under
    its groove that auto leaves (:func:`seat_span`), the wall's own rail stays
    where it is (its tiles keep the full band above the hook), and a height
    typed in Up the tile is still taken.  A taller rail never lets more pieces
    hang at any height, so each row's rail then stays where it is.

    Hexagons, fish scales and wide diamonds hang by the band their layers
    share, the hook at the band's top whatever the rail: a tile that is not
    cut keeps its hook while its band is as tall as the hanger needs, and a
    part tile as above.  None for tiles that change size smoothly, and when
    nothing hangs."""

    job = plan.job
    if plan.rail_seat is None or job.design not in HANGERS or plan.one_line:
        return None
    from clayline.shaped_hangers import takes_hanger
    from clayline.wall_outlines import keeps_groove, lip_room, piece_groove

    if is_smooth(job) or _cut_to_fit(job):
        # Not worked out for every other shape in steps (requested
        # 2026-12-08), so the line says nothing rather than name a rail too short.
        return None
    banded = takes_hanger(job)
    if banded and (
        job.shape == "diamond"
        or (job.shape == "fish_scale" and any(tile.cut_from is not None for tile in plan.tiles))
    ):
        # Not worked out (checked 2026-12-08): fish scales cut by an outline
        # still all hang 8 mm above the figure the band gives, and a wide
        # diamond's flat is made as long as the hanger needs, so the line
        # says nothing rather than name a rail too short.
        return None
    grow = plan.grow
    coil = job.coil_mm
    hook = _hook(job, grow)
    rise = 0.0 if hook.notch else hook.thickness - hook.tip
    if banded:
        # Each tile's own band, the hanger laid in it as in a tile that tall
        # (clayline.shaped_hangers.shaped_hanger), for every tile not cut by
        # the outline that hangs now (requested 2026-12-08).
        from clayline.shaped_hangers import band

        heights = [
            band(tile)[1] - band(tile)[0]
            for tile in plan.tiles
            if tile.cut_from is None and keeps_groove(plan, tile)
        ]
    elif plan.rail_seats:
        # Each size that hangs, the biggest first (:func:`step_heights`).
        heights = [
            plan.pitch_v / 2.0**size - plan.joint
            for size, seat in enumerate(plan.rail_seats)
            if seat is not None
        ]
    else:
        heights = [plan.tile_h]
    # A whole tile's groove is the rail and the room over it, and the hook's
    # slope below its top; a coil of clay above and below at the least.
    below_hook = hook.need - 2.0 * coil - hook.opening
    most = [(height - 2.0 * coil - hook.slack - below_hook) / grow for height in heights]
    if banded and most and any(t.edge_channel is not None for t in plan.tiles):
        from clayline import edge_rails

        return edge_rails.tallest(plan, min(most))
    parts = []
    for tile in plan.tiles:
        if tile.cut_from is None:
            continue
        groove = piece_groove(plan, tile)
        if groove is not None:
            parts.append(job.rail_height_mm + lip_room(job, tile, groove) / grow)
    if not most and not parts:
        return None
    # A height typed in Up the tile, and taken, stays taken: a coil of clay
    # under the groove, whether or not the outline cuts any tile.
    typed = (
        not banded
        and job.rail_up_mm is not None
        and abs(plan.rail_seat - job.rail_up_mm * grow) < 1e-6
    )
    if typed:
        most.append((plan.rail_seat - rise - hook.slack - coil - _FOLD_MM) / grow)
    if parts and not banded and job.rail_up_mm is None and not plan.rail_seats:
        # On auto a taller rail places each row's rail again where the most of
        # its tiles keep a groove, so the tallest is found by placing them
        # again, not by holding them where they are now, which named a rail
        # 25 mm too short on the oval wall (checked 2026-12-08).
        return max(job.rail_height_mm, _tallest_placed(plan, min(most)))
    most += parts
    return max(job.rail_height_mm, min(most))


def _tallest_placed(plan: WallPlan, highest: float) -> float:
    """The tallest rail, as the wood is cut, no taller than ``highest`` (what
    the whole tiles allow), on which each row's rail placed again on auto
    (clayline.wall_outlines.placed_rows) still hangs every part tile that
    hangs now.  Halved to within a tenth of a millimetre or so, and only ever
    a rail found to hang them all."""

    from clayline import wall_outlines

    job = plan.job
    names = {
        tile.name
        for tile in plan.tiles
        if tile.cut_from is not None and wall_outlines.piece_groove(plan, tile) is not None
    }
    layers = wall_outlines.piece_layers(job, plan.tiles, wall_outlines._bed(job))
    furthest = wall_outlines.deepest(plan)

    def holds(rail: float) -> bool:
        asked = replace(job, rail_height_mm=rail)
        back, _why = _hanger(asked, plan.tile_h, plan.grow)
        if back is None or back.seat is None:
            return False
        _seats, hanging = wall_outlines.placed_rows(
            asked, plan.tiles, plan.grow, back, plan.tile_h, furthest, layers
        )
        return names <= hanging

    low = job.rail_height_mm
    high = max(low, highest)
    if holds(high):
        return high
    for _step in range(10):
        middle = (low + high) / 2.0
        if holds(middle):
            low = middle
        else:
            high = middle
    return low


def rail_pieces(plan: WallPlan) -> list[dict[str, Any]]:
    """Each short rail on a cleat or ledge wall of tiles in steps, or of tiles
    that change size smoothly, fired: one behind every tile that hangs, as
    long as the groove allows and at its own height (requested 2026-12-07).
    The tile's name, where the rail's left end is from the wall's left edge,
    how long it is, and where its top edge is up from the wall's bottom edge;
    the bottom one first, each height from the left.  Empty on every other
    wall."""

    from clayline.shaped_hangers import own_rail_top, smooth_rail

    smooth = is_smooth(plan.job)
    cut_to_fit = _cut_to_fit(plan.job)
    pieces = []
    for tile in plan.tiles:
        if cut_to_fit and tile.angle is not None:
            # A piece standing on a slanted side of its own has a flat back.
            continue
        if tile.cut_from is not None:
            # A piece the wall's outline cut hangs on its whole tile's rail
            # only where it keeps that tile's groove (requested 2026-12-07).
            from clayline.wall_outlines import piece_groove

            if piece_groove(plan, tile) is None:
                continue
        left, bottom, width, _height = tile.box
        if tile.cut_from is not None:
            # A cut piece keeps its whole tile's groove where the whole tile
            # had it, so its rail is measured from the whole tile's bottom,
            # and runs only behind the layers that hold the whole groove, so
            # it stops short of the outline (requested 2026-12-08).
            bottom = min(v for _u, v in tile.cut_from)
            from clayline.wall_outlines import hook_run, piece_groove

            run = hook_run(plan.job, tile, piece_groove(plan, tile))
            if run is not None:
                left, width = run[0], run[1] - run[0]
        if smooth:
            fitted = smooth_rail(plan, tile)
            if fitted is None:
                continue
            left, width, top = fitted
        elif cut_to_fit:
            # Every other shape in steps hangs by its band, a cut piece by
            # its whole tile's (requested 2026-12-08).
            whole = (
                tile
                if tile.cut_from is None
                else replace(tile, outline=tile.cut_from, edge=plan.job.stand_on, cut_from=None)
            )
            top = own_rail_top(plan, whole)
        else:
            seat = plan.rail_seats[tile.size] if plan.rail_seats else None
            top = None if seat is None else bottom + seat
        if top is None:
            continue
        pieces.append(
            {
                "tile": tile.name,
                "left_fired": plan.fired(left),
                "width_fired": plan.fired(width),
                "top_edge_fired": plan.fired(top),
            }
        )
    pieces.sort(key=lambda piece: (round(piece["top_edge_fired"], 6), piece["left_fired"]))
    return pieces


def graded_sizes(plan: WallPlan) -> list[dict[str, Any]]:
    """Each size of tile on a wall in steps, biggest first: how many times it was
    split, how many tiles there are of it, and its size fired and as printed.
    On a cleat or ledge wall, also whether it hangs on rails of its own and how
    far up the tile each rail's top edge is, fired (None for a flat size).

    On a wall of level bricks, ``count`` holds the half bricks of that size
    too: ``halves`` says how many, and ``half_fired`` and ``half_printed`` their
    own size (requested 2026-12-07: each brick said at its own length)."""

    from clayline.graded_shapes import own_path, sizes_of

    counts: dict[int, int] = {}
    halves: dict[int, int] = {}
    # Shapes cut to fit where sizes meet (requested 2026-12-08) say each size
    # by its whole tile; level bricks keep their halves.
    cut_to_fit = own_path(plan.job)
    boxes = {step: (wide, tall) for step, wide, tall in sizes_of(plan)} if cut_to_fit else {}
    bricks = plan.job.shape == "brick" and not cut_to_fit
    for tile in plan.tiles:
        counts[tile.size] = counts.get(tile.size, 0) + 1
        if bricks and tile.part:
            halves[tile.size] = halves.get(tile.size, 0) + 1
    sizes = []
    for level in sorted(counts):
        share = 2.0**level
        width = plan.pitch_u / share - plan.joint
        height = plan.pitch_v / share - plan.joint
        if cut_to_fit:
            width, height = boxes[level]
        size: dict[str, Any] = {
            "splits": level,
            "count": counts[level],
            "tile_fired": [plan.fired(width), plan.fired(height)],
            "tile_printed": [width, height],
        }
        if bricks:
            half = plan.pitch_u / share / 2.0 - plan.joint
            size["halves"] = halves.get(level, 0)
            size["half_fired"] = [plan.fired(half), plan.fired(height)]
            size["half_printed"] = [half, height]
        if plan.rail_seats and level < len(plan.rail_seats):
            seat = plan.rail_seats[level]
            size["hung"] = seat is not None
            size["rail_up_fired"] = None if seat is None else plan.fired(seat)
        sizes.append(size)
    return sizes


def _rail_rows(rail: Mapping[str, Any]) -> str:
    """The sheet's table of where the rails go: a row of tiles' rail a line, or
    on a wall of tiles in steps each tile's own short rail."""

    from html import escape

    if "pieces" in rail:
        return "".join(
            f"<tr><th>{escape(piece['tile'])}</th>"
            f"<td>{escape(_length(piece['top_edge_fired']))} up</td>"
            f"<td>{escape(_length(piece['left_fired']))} from the left, "
            f"{escape(_length(piece['width_fired']))} long</td></tr>"
            for piece in rail["pieces"]
        )
    # A row made flat all along hangs on no rail, and its line says so
    # (requested 2026-12-07).  A row whose rail sits lower than the rest says
    # how far up its tiles (requested 2026-12-08).
    ups = rail.get("rows_up_fired", ())

    def own(row: int, edge: float | None) -> str:
        if edge is None or row >= len(ups) or abs(ups[row] - rail["up_fired"]) < 1e-6:
            return ""
        return f"<td>{escape(_length(ups[row]))} up its tiles</td>"

    # On a wall cut by an outline each row's rail stops short of it
    # (requested 2026-12-08), in one stretch or more.
    runs = rail.get("runs_fired")

    def cut(row: int, edge: float | None) -> str:
        if edge is None or runs is None or row >= len(runs) or not runs[row]:
            return ""
        said = "; ".join(
            f"{_length(left)} from the left, {_length(length)} long" for left, length in runs[row]
        )
        pieces = len(runs[row])
        return f"<td>{escape(said if pieces == 1 else f'in {pieces} pieces: {said}')}</td>"

    return "".join(
        f"<tr><th>Row {row + 1}</th><td>"
        f"{escape('Needs no rail' if edge is None else _length(edge))}</td>"
        f"{own(row, edge)}{cut(row, edge)}</tr>"
        for row, edge in enumerate(rail["top_edges_fired"])
    )


def _short_hooks(rail: Mapping[str, Any]) -> str:
    """The sheet's line naming the part tiles whose hook is shorter than they
    are wide, which take a dab of adhesive as well (requested 2026-12-08)."""

    from html import escape

    names = list(rail.get("short_hooks", ()))
    if not names:
        return ""
    if "partial_support" in rail:
        partial = rail["partial_support"]
        note = ""
        if partial:
            note = (
                f"<p>Provide separate support for {escape(_and(partial))}. "
                "The rail passes behind these tiles, but the remaining hook is too short "
                "to rely on alone.</p>"
            )
        return (
            f"<p>The outline shortens the grooves on {escape(_and(names))}. "
            "Check each fit before installing the wall.</p>" + note
        )
    if len(names) == 1:
        return (
            f"<p>Part tile {escape(names[0])} hangs by a hook shorter than it is wide: "
            "give it a dab of adhesive on the back as well.</p>"
        )
    return (
        f"<p>Part tiles {escape(_and(names))} hang by a hook shorter than they are wide: "
        "give each a dab of adhesive on the back as well.</p>"
    )


def _rail_words(facts: Mapping[str, Any], wood: str) -> tuple[str, str]:
    """What one piece of wood carries, and the line before the table of where
    each goes, for the sheet's Hanging part."""

    if "pieces" not in facts["rail"]:
        if facts["rail"].get("runs_fired") is not None:
            # A wall cut by an outline: each row's rail stops short of it
            # (requested 2026-12-08).
            # Or by openings (requested 2026-12-08).
            short = (
                "the outline"
                if "outline" not in facts or "openings" not in facts
                else "the outline and the openings"
            )
            if "outline" not in facts and "openings" in facts:
                short = "the openings"
            return (
                f"Each row's {wood} stops short of {short}.",
                f"<p>Where the top edge of each {wood} goes, measured up from the bottom edge "
                f"of the bottom row of tiles, and where its left end goes, measured from the "
                "left edge of the wall:</p>",
            )
        return (
            f"One {wood} carries a whole row.",
            f"<p>Where the top edge of each {wood} goes, measured up from the bottom edge of "
            "the bottom row of tiles:</p>",
        )
    if "flat_tiles" in facts["rail"]:
        hung = len(facts["rail"]["pieces"])
        flat = int(facts["rail"]["flat_tiles"])
        carries = (
            f"{hung:,} tiles hang, each on a short {wood} of its own."
            if hung > 1
            else f"One tile hangs on a short {wood} of its own."
        )
        if facts.get("tile_sizes") == "smooth":
            carries += " Cut each to the length listed so it fits inside the groove."
        if flat:
            carries += (
                f" The other {flat:,} {'have flat backs' if flat > 1 else 'has a flat back'}, "
                "for magnets or adhesive."
            )
        where = (
            f"<p>Where each {wood} goes: its top edge measured up from the bottom edge of the "
            "wall, and its left end measured from the left edge of the wall:</p>"
        )
        return carries, where
    carries = f"Each tile hangs on a short {wood} of its own, as long as the tile is wide."
    if "outline" in facts:
        # A part tile's runs only behind the layers that hold the whole
        # groove (requested 2026-12-08).
        carries = carries[:-1] + f"; a part tile's {wood} stops short of the outline."
    flat = [size for size in facts.get("sizes", ()) if size.get("hung") is False]
    if flat:
        count = sum(size["count"] for size in flat)
        tall = _and([_short(size["tile_fired"][1]) for size in flat])
        carries += (
            f" The {count:,} smaller tiles, {tall} mm tall, have flat backs, for magnets "
            "or adhesive."
        )
    where = (
        f"<p>Where each {wood} goes: its top edge measured up from the bottom edge of the "
        "bottom row of tiles, and its left end measured from the left edge of the wall:</p>"
    )
    return carries, where


def _fitted_tile_by_tile(laying: Any) -> bool:
    """Whether a wall's own Weaves and Images really lay something tile by
    tile: one is the same on every tile and not run across the wall because
    it can't (requested 2026-12-09).  Tiles with settings of their own are
    the sheet's other case."""

    from clayline.wall_pattern import lays_anything

    pattern = laying.wall().pattern
    for view in pattern.weave_views():
        alone = replace(view, extra_weaves=(), images=())
        if alone.settings.wave_on and alone.settings.wall_cell and lays_anything(alone):
            return True
    base = replace(pattern, extra_weaves=(), images=())
    base = replace(base, settings=replace(base.settings, wave_on=False))
    return any(
        image.enabled and image.wall_cell and lays_anything(replace(base, images=(image,)))
        for image in pattern.images
    )


def tile_sheet_html(
    plan: WallPlan,
    look: dict[str, Any],
    picture: bytes,
    *,
    file_type: str = "obj",
    unprinted: Sequence[str] | None = None,
    warned: Sequence[str] = (),
    patterned: bool = False,
    clay: Mapping[str, Any] | None = None,
    per_tile: Mapping[str, Mapping[str, float]] | None = None,
    counted: Mapping[str, Any] | None = None,
    wall_file: str | None = None,
    groups: Sequence[Mapping[str, Any]] | None = None,
) -> str:
    """One page to print and keep with the tiles: the map, the sizes, how to hang them.

    ``unprinted`` is ``None`` for a wall saved without print files.  Otherwise
    it names the tiles that got none, and the sheet's printing steps start from
    the print file beside each tile.  ``warned`` names the tiles whose print
    file Mesh Mode has a warning about, so they are looked at before printing.
    ``patterned`` says the wall carries Weaves or Images: they are in the print
    files alone, and the sheet says where they are and where they are not.
    ``clay`` is the print files' clay and printing time added up
    (:func:`clay_totals`): given, the sheet lists them after the sizes.
    ``per_tile`` is each print file's own figures by its tile's name, and
    ``counted`` the wall's clay count (:class:`clayline.wall_clay.ClayCounter`'s
    totals, each tile's by name): the sheet's list of every tile gives a
    tile's print file's figures, or else the count's as about so much, and
    with no print file's figures the count's totals stand in for ``clay``
    (requested 2026-12-08).  ``wall_file`` is the name of the wall's project
    file saved beside the tiles, when it is there: the sheet says to open it
    to make a tile again (requested 2026-12-08).  ``groups`` are the files
    tiles share when the pattern is the same on every tile
    (:func:`clayline.same_pattern.write_groups`): the map marks each tile with
    its file's letter, and the list of tiles is one row for each print file,
    with a box for each tile it prints.
    """

    import base64
    from html import escape

    job = plan.job
    facts = wall_facts(plan)
    # The letter of the file each tile shares, by tile name (requested 2026-12-08).
    marks = {
        name: str(group["letter"])
        for group in groups or ()
        if group.get("letter")
        for name in group["tiles"]
    }
    shared = [group for group in groups or () if group.get("letter")]

    def marked(tile_name: str) -> str:
        mark = marks.get(tile_name)
        return tile_name if mark is None else f"{tile_name} <b>{mark}</b>"

    name = escape(plan.relief.name)
    stem = escape(file_stem(plan))
    edge = job.stand_on
    if plan.one_line:
        standing = (
            f"<li>The tile prints standing on its {edge} edge, about {facts['layers']} layers "
            f"tall. The edge on the bed is the tile's {edge} edge on the wall. Each layer is one "
            "line of clay along the tile's face, and the next layer starts where it ended and "
            "runs back the other way, so the whole tile is one line with no break."
            + (
                " At each end of every layer the line turns and runs straight back into a "
                "bracket that holds the tile up while it prints."
                if job.brackets
                else ""
            )
            + "</li>"
        )
        # One open line has no inside to fill.
        ribs = ""
    else:
        standing = (
            f"<li>The tile prints standing on its {edge} edge, about {facts['layers']} layers "
            f"tall. The edge on the bed is the tile's {edge} edge on the wall, and each layer is "
            "one loop of clay.</li>"
        )
        ribs = _sheet_inside(job)
    # The pieces an opening cut are named on their own lines (requested
    # 2026-12-08), never as pieces at the outline.
    from clayline import wall_openings

    opened = wall_openings.at_openings(plan)
    own_tiles = [tile for tile in plan.tiles if tile.name not in opened]
    if alternates(job):
        # Every other tile or row stands on the edge a quarter turn from the
        # chosen one (requested 2026-12-08); the map marks each.
        standing = _alternate_standing(plan, facts["layers"])
    elif (
        plan.tiles
        and job.openings
        and job.outline == "rectangle"
        and job.shape == "rectangle"
        and not is_smooth(job)
    ):
        # Rectangles cut by openings alone: only their pieces stand otherwise.
        pass
    elif plan.tiles and is_smooth(job):
        # Tiles that change size smoothly each stand on one of their own
        # straight edges, a few degrees off upright or level on the wall
        # (requested 2026-12-07).
        standing = _smooth_standing(plan, facts["layers"])
    elif plan.tiles and _cut_to_fit(job):
        # Hexagons, triangles and leaning bricks in steps (requested
        # 2026-12-08): whole tiles stand as a wall of them all the same does,
        # and each piece cut to fit where sizes meet on a straight side of its
        # own, by edge, or on a slanted side at its own angle.
        whole = [t for t in plan.tiles if t.cut_from is None and t.angle is None and t.edge != edge]
        if whole:
            turned = ", ".join(f"<b>{escape(tile.name)}</b>" for tile in whole)
            if job.shape == "triangle":
                standing += (
                    f"<li>These triangles point down and stand on their {whole[0].edge} edge "
                    f"instead, their long side: {turned}.</li>"
                )
            elif job.shape == "brick":
                standing += (
                    f"<li>These part bricks stand on their {whole[0].edge} edge instead, the "
                    f"longer of their two level sides: {turned}.</li>"
                )
            else:
                standing += f"<li>These tiles stand on another edge instead: {turned}.</li>"
        # Inside an outline (requested 2026-12-08) the outline cuts pieces too.
        where = (
            "where sizes meet"
            if job.outline == "rectangle"
            else "where sizes meet or at the outline"
        )
        # The pieces an opening cut have lines of their own (below).
        for side in EDGES:
            other = [
                tile
                for tile in own_tiles
                if tile.cut_from is not None
                and tile.angle is None
                and tile.edge != edge
                and tile.edge == side
            ]
            if other:
                turned = ", ".join(f"<b>{escape(tile.name)}</b>" for tile in other)
                standing += (
                    f"<li>These pieces cut to fit {where} stand on their {side} edge "
                    f"instead, a straight side of their own: {turned}.</li>"
                )
        slanted = [tile for tile in own_tiles if tile.angle is not None]
        if slanted:
            turned = ", ".join(f"<b>{escape(tile.name)}</b>" for tile in slanted)
            standing += (
                f"<li>These pieces cut to fit {where} stand on a slanted side of their "
                f"own, so their layers lean their own way on the wall and their top is level: "
                f"{turned}.</li>"
            )
    elif plan.tiles and job.outline != "rectangle":
        # Each piece the outline cut stands on a straight side of its own
        # (requested 2026-12-07), which can be any edge.
        for side in EDGES:
            other = [tile for tile in own_tiles if tile.edge != edge and tile.edge == side]
            if other:
                turned = ", ".join(f"<b>{escape(tile.name)}</b>" for tile in other)
                standing += (
                    f"<li>These part tiles at the outline stand on their {side} edge instead, "
                    f"a straight side of their own: {turned}.</li>"
                )
    elif plan.tiles:
        # A leaning wall's pieces at its sides stand on their longer level side,
        # which can be the other edge.
        other = [tile for tile in own_tiles if tile.edge != edge]
        if other:
            turned = ", ".join(f"<b>{escape(tile.name)}</b>" for tile in other)
            standing += (
                f"<li>These triangles point down and stand on their {other[0].edge} edge "
                f"instead, their long side: {turned}.</li>"
                if job.shape == "triangle"
                else f"<li>These part bricks stand on their {other[0].edge} edge instead, the "
                f"longer of their two level sides: {turned}.</li>"
            )
    if opened and not alternates(job) and not is_smooth(job):
        # Tiles that change size smoothly each lean their own way already, as
        # the lines above say of them all.
        standing += wall_openings.standing_words(plan)
    # Only Open in Mesh Mode clears what the last model left behind there.  A
    # tile's file loaded by hand is read with all of it, so the sheet says
    # what has to be put back first.
    by_hand = (
        "<li>Mesh Mode keeps the settings of the last model it held. Before you slice a "
        "tile you loaded there yourself, set Up axis to Z up and Scale factor to 1, take out "
        "any typed height, stretch, turn or nudge, turn Print selected layers off, and "
        + (
            # One open line takes no bottom, no infill and no supports, named
            # as Mesh Mode names them (requested 2026-12-07).
            "set Bottom layers to 0 and Interior to Hollow, and turn Supports and Vase mode off"
            + (
                ". Then set the Weaves and Images as this wall has them: they land on the "
                "tile's face where the wall has them. "
                if patterned
                else ". Switch every Weave and Image off too. "
            )
            if plan.one_line
            else "set the Weaves and Images as this wall has them: they land on the tile's "
            "face where the wall has them. "
            if patterned
            else "switch every Weave and Image off. "
        )
        + "While this wall is still open in Tessellations, pick the "
        "tile and choose Open in Mesh Mode instead: that does all of it for you.</li>"
    )
    fitted = patterned and plan.laying is not None and _fitted_tile_by_tile(plan.laying)
    own = patterned and plan.laying is not None and bool(plan.laying.own)
    if fitted or own:
        # Laid tile by tile, or a tile with settings of its own (requested
        # 2026-12-09): only the hand-over fits them, so the sheet says what a
        # tile loaded by hand prints instead.  A tile whose own is a Weave
        # switched off is printed with it on, which is no matter of joints.
        if fitted and own:
            what = (
                "some Weaves and Images are fitted tile by tile, and some tiles have "
                "settings of their own"
            )
            instead = "with the wall's settings and numbers, so they may not meet at the joints"
        elif fitted:
            what = "some Weaves and Images are fitted tile by tile"
            instead = "with the wall's own numbers, so they may not meet at the joints"
        else:
            what = "some tiles have settings of their own"
            instead = "with the wall's settings instead"
        by_hand += (
            f"<li>On this wall {what}. Only Open in Mesh Mode lays them that way: a tile "
            f"loaded by hand prints {instead}.</li>"
        )
    no_print_files = unprinted is None or len(unprinted) >= facts["tiles"]
    # A Weave or an Image is laid as the coil is laid, never drawn into a model.
    laid = ""
    if patterned and no_print_files:
        laid = (
            "<li>This wall has Weaves and Images. They are laid as the coil is laid, so they "
            f"are not in these files: a tile's {file_type} file is the plain tile. To print "
            "them, save the wall again with Print files on, or pick a tile in Tessellations and "
            "choose Open in Mesh Mode while the wall's Weaves and Images are on.</li>"
        )
    elif patterned:
        laid = (
            "<li>This wall's Weaves and Images are laid as the coil is laid, so they are in "
            f"the print files. A tile's {file_type} file is the plain tile.</li>"
        )
    if no_print_files:
        printing = (
            "<li>Open the tile's file in Mesh Mode and leave its size alone.</li>"
            f"{laid}{by_hand}"
            f"<li>Keep Coil width at {job.coil_mm:g} mm. The files are drawn for that coil, "
            f"so the clay lands on the tile's true size. Keep Layer height at {job.layer_mm:g} mm "
            "too: the steep edges were eased for it.</li>"
            f"{standing}{ribs}"
        )
    else:
        missing = ""
        if unprinted:
            names = ", ".join(f"<b>{escape(tile)}</b>" for tile in unprinted)
            missing = (
                f"<li>This tile has no print file: {names}. Open its {file_type} file in "
                "Mesh Mode to see why.</li>"
                if len(unprinted) == 1
                else f"<li>These tiles have no print file: {names}. Open one's {file_type} "
                "file in Mesh Mode to see why.</li>"
            )
        if warned:
            names = ", ".join(f"<b>{escape(tile)}</b>" for tile in warned)
            missing += (
                f"<li>Mesh Mode has a warning about this tile's print file: {names}. Open its "
                f"{file_type} file in Mesh Mode, slice it and read the warning before you "
                "print it.</li>"
                if len(warned) == 1
                else f"<li>Mesh Mode has a warning about these tiles' print files: {names}. "
                f"Open each one's {file_type} file in Mesh Mode, slice it and read the warning "
                "before you print it.</li>"
            )
        # The example is a tile that has its print file.
        without = set(unprinted)
        places = (tile.name for tile in wall_tiles(plan))
        example = next(place for place in places if place not in without)
        beside = (
            "<li>Each tile's print file sits beside it, with the same name ending in .gcode: "
            f"<b>{stem}-{example}.gcode</b>. That is the file to print.</li>"
        )
        printed_shared = [group for group in shared if group.get("print_file")]
        if printed_shared:
            # Tiles that are the same share one print file (requested 2026-12-08).
            first_shared = printed_shared[0]
            beside = (
                "<li>Tiles that are the same share one print file, which sits beside their "
                "file with the same name ending in .gcode: "
                f"<b>{escape(str(first_shared['print_file']))}</b> prints the "
                f"{first_shared['count']} tiles marked {first_shared['letter']} on the map. "
                "Print it once for each of them: the number after print says how many.</li>"
            )
        printing = (
            f"{beside}"
            f"{laid}{missing}{standing}"
            f"<li>To print a tile another way, open its {file_type} file in Mesh Mode and leave "
            f"its size alone. Keep Coil width at {job.coil_mm:g} mm, the coil the files are "
            "drawn for, so the clay lands on the tile's true size. Keep Layer height at "
            f"{job.layer_mm:g} mm too: the steep edges were eased for it.</li>"
            f"{by_hand}{ribs}"
        )
    labels = ""
    graded = is_graded(job) and bool(plan.tiles)
    smooth = is_smooth(job) and bool(plan.tiles)
    if plan.tiles and len(plan.tiles) <= 900:
        # A shaped wall's names each sit at the middle of their own tile.
        spans = []
        for tile in plan.tiles:
            us = [point[0] for point in tile.outline]
            vs = [point[1] for point in tile.outline]
            across = 100.0 * (sum(us) / len(us)) / plan.wall_w
            up = 100.0 * (sum(vs) / len(vs)) / plan.wall_h
            # Tiles in steps, or changing size smoothly, are of many sizes:
            # each name is sized to fit its own tile, as a share of the
            # wall's width on the sheet.
            fit = ""
            if graded or smooth:
                share = 100.0 * tile.box[2] / plan.wall_w / (0.62 * max(len(tile.name), 1))
                fit = f";font-size:min(.62rem,{share:.3f}cqw)"
            spans.append(
                f'<span style="left:{across:.3f}%;top:{100.0 - up:.3f}%{fit}">'
                f"{marked(tile.name)}</span>"
            )
        labels = f'<div class="names shaped">{"".join(spans)}</div>'
    if plan.outline is not None:
        # The outline the tiles were cut by, drawn over the picture
        # (requested 2026-12-07), every part of it (requested 2026-12-08).
        polygons = "".join(
            '<polygon points="'
            + " ".join(f"{u:.2f},{plan.wall_h - v:.2f}" for u, v in ring)
            + '"/>'
            for ring in (plan.outline_parts or (plan.outline,))
        )
        labels = (
            f'<svg class="outline" viewBox="0 0 {plan.wall_w:.2f} {plan.wall_h:.2f}" '
            f'preserveAspectRatio="none">{polygons}</svg>' + labels
        )
    elif not plan.tiles and job.columns <= 30 and job.rows <= 30:
        cells = "".join(
            f"<span>{marked(plan.tile_name(row, column))}</span>"
            for row in range(job.rows - 1, -1, -1)
            for column in range(job.columns)
        )
        # Each name sits on its own tile: the gaps between tiles are the grid's own.
        labels = (
            f'<div class="names" style="grid-template-columns:repeat({job.columns},1fr);'
            f"grid-template-rows:repeat({job.rows},1fr);"
            f"column-gap:{100.0 * plan.joint / plan.wall_w:.4f}%;"
            f'row-gap:{100.0 * plan.joint / plan.wall_h:.4f}%">{cells}</div>'
        )
    if plan.holes or plan.gap_tiles:
        # The openings, and the tiles left out dashed, over the picture
        # (requested 2026-12-08).
        holes = "".join(
            '<polygon class="hole" points="'
            + " ".join(f"{u:.2f},{plan.wall_h - v:.2f}" for u, v in ring)
            + '"/>'
            for ring, _numbers in plan.holes
        )
        gaps = "".join(
            '<polygon class="gap" points="'
            + " ".join(f"{u:.2f},{plan.wall_h - v:.2f}" for u, v in tile.outline)
            + '"/>'
            for tile in plan.gap_tiles
        )
        labels = (
            f'<svg class="openings" viewBox="0 0 {plan.wall_w:.2f} {plan.wall_h:.2f}" '
            f'preserveAspectRatio="none">{holes}{gaps}</svg>' + labels
        )
    if alternates(job):
        # The edge each tile stands on, marked on the map (requested 2026-12-08).
        labels = _edge_marks(plan) + labels
    shrink = (
        f"{job.shrinkage_percent:g}%"
        if job.shrinkage_percent > 0.0
        else "none yet: the fired piece will come out smaller by your clay's shrinkage"
    )
    if graded:
        # One row for each size, with how many tiles there are of it.
        one_tile = []
        for each in facts["sizes"]:
            if "halves" in each:
                # A brick wall's bricks, and its half bricks each at their
                # own length (requested 2026-12-07).
                whole, halved = each["count"] - each["halves"], each["halves"]
                if whole:
                    many = f"{whole:,} brick{'' if whole == 1 else 's'}"
                    one_tile.append((f"{many}, each fired", _size(each["tile_fired"])))
                    one_tile.append((f"{many}, each as printed", _size(each["tile_printed"])))
                if halved:
                    many = f"{halved:,} half brick{'' if halved == 1 else 's'}"
                    one_tile.append((f"{many}, each fired", _size(each["half_fired"])))
                    one_tile.append((f"{many}, each as printed", _size(each["half_printed"])))
                continue
            many = f"{each['count']:,} tile{'' if each['count'] == 1 else 's'}"
            one_tile.append((f"{many}, each fired", _size(each["tile_fired"])))
            one_tile.append((f"{many}, each as printed", _size(each["tile_printed"])))
    elif smooth:
        # Every tile its own size (requested 2026-12-07): the biggest and the
        # smallest on the wall, each as it stands to print.
        one_tile = [
            (
                f"{len(plan.tiles):,} tiles, the biggest fired",
                _standing(facts["biggest_on_wall"]),
            ),
            (
                # A small wall may be all part tiles.
                "The smallest whole tile, fired"
                if facts["parts"] < len(plan.tiles)
                else "The smallest tile, fired",
                _standing(facts["smallest_on_wall"]),
            ),
        ]
    else:
        one_tile = [
            ("One tile, fired", _size(facts["tile_fired"])),
            ("One tile, as printed", _size(facts["tile_printed"])),
        ]
    rows = [
        ("The whole piece, fired", _size(facts["wall_fired"])),
        ("The whole piece, as printed", _size(facts["wall_printed"])),
        *one_tile,
        ("Gap between tiles, fired", _length(job.joint_mm)),
        ("Relief, lowest point to highest, fired", _length(facts["relief_depth_fired"])),
        (
            "Tile depth, wall to face, fired",
            f"{_length(facts['tile_depth_fired'][0])} to {_length(facts['tile_depth_fired'][1])}",
        ),
        ("Clay shrinkage allowed for", shrink),
        ("Drawn for", f"a {job.coil_mm:g} mm coil and {job.layer_mm:g} mm layers"),
    ]
    if plan.one_line and job.brackets:
        rows.append(("Brackets, fired", f"{_length(job.bracket_mm)} back from the face"))
    sizes = "".join(f"<tr><th>{escape(a)}</th><td>{escape(b)}</td></tr>" for a, b in rows)
    # On a wall of tiles that change size smoothly only some tiles hang
    # (requested 2026-12-07).
    each = "Each tile that hangs" if "flat_tiles" in facts.get("rail", {}) else "Each tile"
    if "rail" in facts and hangs_by_a_notch(job):
        # A ledge's strip, or a cleat's rail too thin for its sloped hook: the
        # notch rests on a square top edge either way.
        wood = "strip" if job.design == "ledge" else "rail"
        rail = facts["rail"]
        heights = _rail_rows(rail)
        carries, where = _rail_words(facts, wood)
        # The notch is the strip and its clearance tall, so held flat to the
        # wall a tile goes on at one height.
        mouth = (
            f" The notch is only {rail['clearance']:g} mm taller than the {wood}, "
            f"so the {wood} goes in at one height."
            if rail["clearance"] >= 0.5
            else ""
        )
        hanging = (
            "<h2>Hanging</h2>"
            f"<p>{each} has a square notch along its back that sits on a plain {wood} of wood "
            f"{rail['thickness']:g} mm thick and {rail['height']:g} mm tall, with square edges: "
            f"no cut is needed. Fix each {wood} level. {carries}</p>"
            f"<p>Hang the bottom row first and work up. Offer a tile up so the {wood} goes into "
            f"the notch, press it flat to the wall, then let it down onto the {wood}.{mouth}</p>"
            f"{where}"
            f"<table>{heights}</table>"
            f"{_short_hooks(rail)}"
        )
    elif "rail" in facts:
        rail = facts["rail"]
        heights = _rail_rows(rail)
        carries, where = _rail_words(facts, "rail")
        lift = math.ceil(rail["lift_fired"])
        # The groove's mouth is the rail and its clearance tall, so held flat
        # to the wall a tile goes on at one height.
        mouth = (
            f" The groove is only {rail['clearance']:g} mm taller than the rail, "
            "so the rail goes in at one height."
            if rail["clearance"] >= 0.5
            else ""
        )
        # With a gap narrower than the lift, a row in place blocks the one under it.
        order = (
            " A tile cannot go on under a row that is already up, and to take one down, "
            "the tiles above it come off first."
            if facts["joint_fired"] < lift
            else ""
        )
        hanging = (
            "<h2>Hanging</h2>"
            f"<p>{each} has a groove along its back for a rail {rail['thickness']:g} mm thick "
            f"and {rail['height']:g} mm tall, its top edge cut at 45 degrees. Fix each rail "
            f"level, with the cut sloping down toward the wall. {carries}</p>"
            "<p>Hang the bottom row first and work up. Offer a tile up so its rail goes into "
            f"the groove, press it flat to the wall, then lower it about {lift} mm until it "
            f"sits on the cut.{mouth}{order}</p>"
            f"{where}"
            f"<table>{heights}</table>"
            f"{_short_hooks(rail)}"
        )
    elif plan.one_line:
        hanging = (
            "<h2>Hanging</h2><p>Each tile is one line of clay, open at the back. Fix it to the "
            "wall with adhesive along the back of the line.</p>"
        )
        if job.brackets:
            hanging += (
                "<p>Each tile prints with a bracket at both ends to hold it up. Once the tile is "
                "firm enough to handle, wire both brackets off close to the face.</p>"
            )
    else:
        hanging = (
            "<h2>Hanging</h2><p>These tiles have flat backs, for magnets or adhesive. "
            "Each is hollow, so fix to the back wall of the tile.</p>"
        )
    # Told as the page tells it: the share of the wall, and the most it moved as fired.
    share = 100.0 * look["eased_share"]
    most = plan.fired(look["eased"])
    eased = (
        f"<p>On this wall that changed {'less than 1%' if share < 1.0 else f'about {share:.0f}%'} "
        f"of the surface, by up to {escape(_length(most))} after firing. The picture above "
        "shows the wall after it. A shallower relief needs less of it.</p>"
        if most > 0.5
        else "<p>Nothing on this wall needed it.</p>"
    )
    overstep = plan.fired(float(look.get("lean_overstep", 0.0)))
    if plan.one_line and overstep > _LEAN_SLACK_MM:
        eased += (
            "<p>The Weaves and Images move each tile's line after that, and carry it up to "
            f"{escape(_length(overstep))} further to the side than that from one layer to the "
            "next, so some of the line may be laid with little under it. Shallower Weaves and "
            "Images, or longer waves, step less.</p>"
        )
    # The bottom left tile; on a wall cut by an outline, the first tile of its
    # lowest row, whatever its column was.
    first = (
        plan.tiles[0].name
        if plan.tiles and (plan.outline is not None or job.openings or job.gaps)
        else plan.tile_name(0, 0)
    )
    if smooth:
        # Rows bend around the big tiles, so the first tile of the bottom row
        # need not be at the wall's corner (requested 2026-12-07).
        opening = (
            "Rows are counted from the bottom and columns from the left, so "
            f"<b>{first}</b> is the leftmost tile of the bottom row. Each file is named for its "
            f"tile: <b>{stem}-{first}.{file_type}</b>."
        )
    else:
        opening = (
            "Row 1 is the bottom row and column 1 is the left\n"
            f"column, so <b>{first}</b> is the bottom left tile. Each file is named for its\n"
            f"place: <b>{stem}-{first}.{file_type}</b>."
        )
    if shared:
        # Tiles that are the same share one file (requested 2026-12-08).
        alone = [group for group in groups or () if not group.get("letter")]
        opening = opening.rsplit("Each file is named", 1)[0] + (
            "Tiles that are the same share one file, named for the letter each carries on the "
            "map and how many tiles it prints: "
            f"<b>{escape(str(shared[0]['file']))}</b>."
        )
        if alone:
            opening += (
                " A tile with a file of its own is named for its place: "
                f"<b>{escape(str(alone[0]['file']))}</b>."
            )
    if wall_file:
        # The wall kept in a file beside its tiles (requested 2026-12-08).
        opening += f" To make a tile again, open <b>{escape(wall_file)}</b> in Clayline."
    # Every tile, one row each, in the order the files sort in the folder,
    # with a box to tick once it is printed (requested 2026-12-08).
    each_tile = (
        _group_list(plan, groups, per_tile, counted)
        if shared
        else _tile_list(plan, per_tile, counted)
    )
    encoded = base64.b64encode(picture).decode("ascii")
    if clay is not None:
        clay_part = _clay_section(plan, clay)
    elif counted is not None:
        # No print file gave its figures: the wall's own count, said as about
        # so much (requested 2026-12-08).
        clay_part = _clay_section(plan, counted, about=_about(counted))
    else:
        clay_part = ""
    shaped_css = (
        (_SHAPED_NAMES + _GRADED_NAMES if graded or smooth else _SHAPED_NAMES) if plan.tiles else ""
    )
    opened_words = wall_openings.layout_words(plan)
    opened_words += " " if opened_words else ""
    if plan.outline is not None:
        shaped_css += _OUTLINE_CSS
    if plan.holes or plan.gap_tiles:
        shaped_css += _OPENING_CSS
    if alternates(job):
        shaped_css += _EDGE_CSS
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>{name}: wall tiles</title>
<style>
body{{font:15px/1.5 -apple-system,"Helvetica Neue",Arial,sans-serif;color:#2b2622;
background:#f6f1e7;margin:2rem auto;max-width:1100px;padding:0 1.25rem}}
h1{{font-size:1.6rem;margin:0 0 .25rem}} h2{{font-size:1.1rem;margin:1.6rem 0 .4rem}}
.wall{{position:relative;margin:1rem 0;border:1px solid #cdbfa8}}
.wall img{{display:block;width:100%;height:auto}}
.names{{position:absolute;inset:0;display:grid}}
.names span{{display:flex;align-items:flex-end;justify-content:center;font-size:.62rem;
color:#fff;text-shadow:0 0 3px #000,0 0 2px #000;padding-bottom:2px}}{shaped_css}
table{{border-collapse:collapse}}
th{{text-align:left;font-weight:500;padding:.15rem 1.5rem .15rem 0}}
td{{padding:.15rem 0}} ol{{padding-left:1.2rem}}
.tiles td{{padding:.15rem 1.25rem .15rem 0;vertical-align:top}} .tiles .head th{{font-weight:600}}
.tick{{display:inline-block;width:.85rem;height:.85rem;
border:1.5px solid #2b2622;border-radius:2px}}
@media print{{body{{background:#fff;margin:0}}}}
</style></head><body>
<h1>{name}: {facts["tiles"]} wall tiles</h1>
<p>{_layout_words(plan)} {opened_words}{opening}</p>
<div class="wall"><img alt="The wall as it will print" src="data:image/png;base64,{encoded}">
{labels}</div>{_parts_section(plan)}{wall_openings.sheet_section(plan, facts)}
<h2>Sizes</h2>
<table>{sizes}</table>{each_tile}{clay_part}
<h2>Printing a tile</h2>
<ol>
{printing}
</ol>
{hanging}
<h2>Steep edges</h2>
<p>A layer of clay can sit at most {facts["step_mm"]:g} mm to the side of the layer below it.
Where the relief climbs faster than that from one layer to the next, it has been eased into
a slope, so no coil is laid over nothing.</p>
{eased}
</body></html>
"""


# The edge each tile stands on, a dark bar along it on the map (requested
# 2026-12-08).
_EDGE_CSS = (
    "\n.edges{position:absolute;inset:0;width:100%;height:100%}"
    " .edges line{stroke:#2b2622;stroke-width:4;stroke-linecap:butt;"
    "vector-effect:non-scaling-stroke}"
)


def _edge_marks(plan: WallPlan) -> str:
    """The map's mark of the edge each tile stands on: a bar along that edge,
    drawn just inside the tile (requested 2026-12-08)."""

    inset = 0.04 * min(plan.pitch_u, plan.pitch_v)
    bars = []
    for tile in wall_tiles(plan):
        left, bottom, width, height = tile.box
        right, top = left + width, bottom + height
        # Up the wall is down the picture.
        low, high = plan.wall_h - bottom - inset, plan.wall_h - top + inset
        u0, u1 = left + inset, right - inset
        ends = {
            "left": (u0, low, u0, high),
            "right": (u1, low, u1, high),
            "bottom": (u0, low, u1, low),
            "top": (u0, high, u1, high),
        }[tile.edge]
        bars.append('<line x1="{:.2f}" y1="{:.2f}" x2="{:.2f}" y2="{:.2f}"/>'.format(*ends))
    return (
        f'<svg class="edges" viewBox="0 0 {plan.wall_w:.2f} {plan.wall_h:.2f}" '
        f'preserveAspectRatio="none">{"".join(bars)}</svg>'
    )


def _alternate_standing(plan: WallPlan, layers: int) -> str:
    """The sheet's lines on the edges an alternating wall's tiles stand on
    (requested 2026-12-08)."""

    from html import escape

    job = plan.job
    edge, turned = job.stand_on, TURNED_EDGE[job.stand_on]
    runs = {"left": "up", "right": "up", "bottom": "across", "top": "across"}
    which = "tile" if job.alternate == "tiles" else "row"
    each = (
        "Each layer is one line of clay along the tile's face, and the next layer starts "
        "where it ended and runs back the other way, so the whole tile is one line with no "
        "break."
        + (
            " At each end of every layer the line turns and runs straight back into a "
            "bracket that holds the tile up while it prints."
            if job.brackets
            else ""
        )
        if plan.one_line
        else "Each layer is one loop of clay."
    )
    # Said as the tiles stand, never as the choice reads: tiles kept on the
    # chosen edge, or in steps only the smallest turning, are counted.
    tiles = wall_tiles(plan)
    on_turned = [tile for tile in tiles if tile.edge == turned]
    count = len(on_turned)
    if not on_turned:
        standing = (
            f"Every tile stands on its {edge} edge, so its coil lines run {runs[edge]} the wall."
        )
    elif not plan.kept and not is_graded(job):
        standing = (
            f"Every other {which} stands on its {turned} edge, so its coil lines run "
            f"{runs[turned]} the wall; the rest stand on their {edge} edge."
        )
    else:
        standing = (
            f"{count:,} of the {len(tiles):,} tiles "
            + (
                f"stands on its {turned} edge, so its coil lines run"
                if count == 1
                else f"stand on their {turned} edge, so their coil lines run"
            )
            + f" {runs[turned]} the wall; the rest stand on their {edge} edge."
        )
    lines = (
        f"<li>{standing} The map marks each with a dark bar along the edge that goes on the "
        f"bed. The tallest prints about {layers} layers tall. {each}</li>"
    )
    if plan.kept:
        names = ", ".join(f"<b>{escape(name)}</b>" for name in plan.kept)
        lines += f"<li>{escape(plan.kept_says)} These are {names}.</li>"
    parts = [tile for tile in wall_tiles(plan) if tile.part]
    if parts:
        on = []
        for side in EDGES:
            here = [f"<b>{escape(tile.name)}</b>" for tile in parts if tile.edge == side]
            if here:
                on.append(f"on their {side} edge {', '.join(here)}")
        lines += (
            "<li>Part tiles stand on a straight side of their own, as the map marks: "
            + "; ".join(on)
            + ".</li>"
        )
    return lines


# A shaped wall's names are placed one by one, each at its own tile's middle.
_SHAPED_NAMES = (
    "\n.names.shaped{display:block}"
    " .names.shaped span{position:absolute;transform:translate(-50%,-50%);padding:0}"
)
# Tiles in steps size each name to its tile, as a share of the wall's width.
_GRADED_NAMES = "\n.wall{container-type:inline-size}"
# The outline a wall's tiles were cut by, drawn over its picture.
_OUTLINE_CSS = (
    "\n.outline{position:absolute;inset:0;width:100%;height:100%;overflow:visible}"
    " .outline polygon{fill:none;stroke:#b0412e;stroke-width:2;"
    "vector-effect:non-scaling-stroke}"
)
# The openings drawn solid and the tiles left out dashed (requested 2026-12-08).
_OPENING_CSS = (
    "\n.openings{position:absolute;inset:0;width:100%;height:100%;overflow:visible}"
    " .openings polygon{fill:none;stroke:#2b2622;stroke-width:1.5;"
    "vector-effect:non-scaling-stroke} .openings .hole{fill:#f6f1e7}"
    " .openings .gap{stroke-dasharray:5 4}"
)


def _places_words(plan: WallPlan) -> str:
    """The sentence naming a wall's places, sizes fired (requested 2026-12-08)."""

    fields = size_fields.fields_of(plan.job)
    found, _off = size_fields.places(fields, plan.wall_w, plan.wall_h, plan.grow)
    if not found:
        return ""
    wide, tall = plan.fired(plan.wall_w), plan.fired(plan.wall_h)
    return size_fields.places_sentence(fields, found, wide, tall)


def _parts_section(plan: WallPlan) -> str:
    """Where each part of an outline in parts goes on the wall (requested
    2026-12-08); nothing for an outline of one part."""

    from html import escape

    from clayline.wall_outlines import parts_of

    parts = parts_of(plan)
    if not parts:
        return ""
    rows = "".join(
        f"<li>Part {number}: {escape(_length(across))} across and {escape(_length(up))} up. "
        + (
            f"{len(names)} tile{'' if len(names) == 1 else 's'}: "
            + ", ".join(f"<b>{escape(name)}</b>" for name in names)
            + "."
            if names
            else "It holds no piece that prints, so it has no tiles."
        )
        + "</li>"
        for number, (across, up, names) in enumerate(parts, 1)
    )
    return (
        f"\n<h2>Parts</h2>\n<p>The outline is in {len(parts)} parts, with bare wall between "
        "them. Each part is measured from the wall's bottom left corner to the bottom left "
        "corner of the part, as if a box were drawn round it.</p>\n<ol>" + rows + "</ol>"
    )


def _cut_to_words(plan: WallPlan) -> str:
    """What a wall's outline is, as the sheet names it: "an oval", "a drawn
    outline in 2 parts"."""

    cut_to = {
        "oval": "an oval",
        "relief": "the sculpture's own outline",
        "drawn": "a drawn outline",
    }[plan.job.outline]
    if plan.outline_parts:
        cut_to += f" in {len(plan.outline_parts)} parts"
    return cut_to


def _cut_to_fit_words(plan: WallPlan, cut_to: str | None) -> str:
    """How a wall of hexagons, triangles or leaning bricks in steps is laid, as
    the sheet opens with it (requested 2026-12-08): laid smaller and cut to
    fit where the sizes meet, each small tile named after the big tile its
    middle is in; ``cut_to`` names the outline it is cut to, if any."""

    job = plan.job
    many = size_fields.many(job)
    origin = "the places" if many else "the point"
    named = f" {_places_words(plan)}" if many else ""
    count = len(graded_sizes(plan))
    kind = {
        "brick": "leaning bricks",
        "triangle": "triangles pointing up and down in turn",
        "hexagon": "hexagons",
    }[job.shape]
    cut = sum(1 for tile in plan.tiles if tile.cut_from is not None)
    where = "where sizes meet" if cut_to is None else "where sizes meet or at the outline"
    pieces = f", and {cut} piece{'' if cut == 1 else 's'} cut to fit {where}"
    turned = sum(1 for tile in plan.tiles if tile.angle is not None)
    leaning_words = (
        f" {turned} of those pieces {'stand' if turned > 1 else 'stands'} to print on a "
        f"slanted side of {'their' if turned > 1 else 'its'} own, so "
        f"{'their' if turned > 1 else 'its'} layers lean {'their' if turned > 1 else 'its'} "
        "own way on the wall."
        if turned
        else ""
    )
    return (
        f"{job.rows} rows of {kind}, with those further from {origin} laid smaller, "
        f"{count} size{'' if count == 1 else 's'} in all"
        + ("" if cut_to is None else f", cut to {cut_to}")
        + (pieces if cut else "")
        + "."
        f"{leaning_words}{named} A smaller tile has the name of the big tile its middle is "
        "in, with a letter on its end, read from the left along each row and from the "
        "bottom row up: a, b, c, and after z, aa, ab."
        + (
            ""
            if cut_to is None
            else " Each big tile keeps the name of its place on the whole wall, so a row the "
            "outline cuts short can start past column 1, and a second piece of a big tile the "
            "outline cut in two has a name ending in a dash and a number, such as -2."
        )
    )


def _layout_words(plan: WallPlan) -> str:
    """How the wall is cut, as the sheet opens with it."""

    job = plan.job
    if not plan.tiles or (
        # A grid of rectangles with Alternate on (requested 2026-12-08) is
        # laid as the grid.
        job.shape == "rectangle"
        and job.outline == "rectangle"
        and not is_graded(job)
        and not is_smooth(job)
    ):
        return f"{job.columns} across and {job.rows} up."
    if job.outline != "rectangle" and _cut_to_fit(job):
        # Every other shape in steps inside an outline (requested
        # 2026-12-08): laid smaller, then cut to the outline as it is laid.
        return _cut_to_fit_words(plan, _cut_to_words(plan))
    if job.outline != "rectangle" and not is_smooth(job):
        # A wall cut by an outline (requested 2026-12-07): how it is laid,
        # then how it is cut.
        kinds = {
            "brick": "leaning bricks" if job.brick_kind == "leaning" else "bricks",
            "triangle": "triangles pointing up and down in turn",
            "hexagon": "hexagons",
            "diamond": "wide diamonds" if job.diamond_kind == "wide" else "diamonds",
            "fish_scale": "fish scales",
        }
        laid = (
            f"{job.rows} rows of {kinds[job.shape]}"
            if job.shape in kinds
            else f"{job.columns} across and {job.rows} up"
        )
        many = size_fields.many(job)
        if is_graded(job) and job.shape == "brick":
            # Level bricks in steps inside an outline (requested 2026-12-08;
            # plan, section 6): split as on a whole wall, then cut.
            laid += (
                f", with the bricks further from {'the places' if many else 'the point'} split "
                "into two courses of smaller bricks (a name with -1 to -5 on its end was cut "
                "from the brick named before it: -1 and -2 along the bottom course, -3 to -5 "
                "along the top from the left; a -5 brick runs on across the brick to its right)"
            )
        elif is_graded(job):
            laid += (
                f", with the tiles further from {'the places' if many else 'the point'} split "
                "into smaller tiles (a name with -1 to -4 on its end is a quarter of the tile "
                "named before it: -1 bottom left, -2 bottom right, -3 top left, -4 top right)"
            )
        cut_to = _cut_to_words(plan)
        parts = sum(1 for tile in plan.tiles if tile.part)
        # A wall of places (requested 2026-12-08) names them after the cut.
        named = f" {_places_words(plan)}" if many and is_graded(job) else ""
        return (
            f"{laid}, cut to {cut_to}, with {parts} part tile{'' if parts == 1 else 's'} at the "
            f"outline.{named} Each tile keeps the name of its place on the whole wall, so a row "
            "the outline cuts short can start past column 1, and a second piece of a tile the "
            "outline cut in two has a name ending in a dash and a number, such as -2."
        )
    # A wall of places (requested 2026-12-08) names them; a wall of one dot
    # says what it said.
    many = size_fields.many(job)
    origin = "the places" if many else "the point"
    named = f" {_places_words(plan)}" if many else ""
    if _cut_to_fit(job):
        return _cut_to_fit_words(plan, None)
    if is_graded(job) and job.shape == "brick":
        count = len(graded_sizes(plan))
        parts = sum(1 for tile in plan.tiles if tile.part)
        halves = f", and {parts} half bricks where sizes change and at the wall's sides"
        return (
            f"{job.rows} rows of bricks, with the bricks further from {origin} split into "
            f"two courses of smaller bricks, {count} size{'' if count == 1 else 's'} in all"
            + (halves if parts else "")
            + f".{named} A name with -1 to -5 on its end was cut from the brick named before "
            "it: -1 and -2 along the bottom course, -3 to -5 along the top from the left. A -5 "
            "brick runs on across the brick to its right."
        )
    if is_graded(job):
        count = len(graded_sizes(plan))
        return (
            f"{job.columns} across and {job.rows} up, with the tiles further from {origin} "
            f"split into smaller tiles, {count} size{'' if count == 1 else 's'} in all.{named} "
            "A name with -1 to -4 on its end is a quarter of the tile named before it: -1 bottom "
            "left, -2 bottom right, -3 top left, -4 top right."
        )
    # Inside an outline (requested 2026-12-08; plan, section 6) the tiles
    # that change size smoothly are cut to it as they are laid.
    cut_to = _cut_to_words(plan) if job.outline != "rectangle" else None
    # A brick's halves are -1 and -2, so a brick's second piece starts at -3
    # (smooth_tiles names them so).
    second = "-3" if job.shape == "brick" else "-2"
    missing = "A name that is missing was pushed off the wall" + (
        " or left out at the outline, and a second piece of a tile the outline cut in two "
        f"has a name ending in a dash and a number, such as {second}."
        if cut_to
        else "."
    )
    if is_smooth(job) and job.shape == "brick":
        # Bricks changing size smoothly (requested 2026-12-08): rows are
        # courses, and a brick that could not print whole is built as halves.
        parts = sum(1 for tile in plan.tiles if tile.part)
        cut = f", with {parts} part bricks at the wall's edges or built as halves" if parts else ""
        if cut_to:
            cut = f", cut to {cut_to}, with {parts} part bricks at the outline or built as halves"
        halves = any(tile.name.endswith(("-1", "-2")) for tile in plan.tiles)
        # Where courses bend, two bricks can stand at one place in a course;
        # the second has -3 on its end (smooth_tiles names them so, found
        # 2026-12-10), and on a wall with no outline nothing else does.
        ends = [tile.name.rsplit("-", 1) for tile in plan.tiles if "-" in tile.name]
        shared = not cut_to and any(end.isdigit() and int(end) >= 3 for _name, end in ends)
        inside = "in the places" if many else "at the point"
        return (
            f"{len(plan.tiles):,} bricks that change size smoothly, the biggest {inside} and "
            f"smaller further from {'them' if many else 'it'}{cut}.{named} Each brick stands to "
            "print on one of its straight edges and leans its own way on the wall. Courses bend "
            f"around the big bricks. {missing}"
            + (
                " A name with -1 or -2 on its end is the left or right half of the brick named "
                "before it, built as two halves because it could not print whole."
                if halves
                else ""
            )
            + (
                " A name with -3 on its end is a second brick at the same place in its course "
                "as the brick named before it, where the courses bend."
                if shared
                else ""
            )
        )
    if is_smooth(job):
        parts = sum(1 for tile in plan.tiles if tile.part)
        cut = f", with {parts} part tiles cut at the wall's edges" if parts else ""
        if cut_to:
            cut = f", cut to {cut_to}, with {parts} part tiles at the outline"
        inside = "in the places" if many else "at the point"
        # Hexagons, triangles and diamonds are named as the wall's own shape
        # (requested 2026-12-08).
        kind = {"hexagon": "hexagons", "triangle": "triangles", "diamond": "diamonds"}.get(
            job.shape, "tiles"
        )
        if job.shape == "diamond" and job.diamond_kind == "wide":
            kind = "wide diamonds"
        return (
            f"{len(plan.tiles):,} {kind} that change size smoothly, the biggest {inside} and "
            f"smaller further from {'them' if many else 'it'}{cut}.{named} Each tile stands to "
            "print on one of its straight edges and leans its own way on the wall. Rows bend "
            f"around the big tiles. {missing}"
        )
    kind = "leaning bricks" if job.brick_kind == "leaning" else "bricks"
    piece = "part bricks"
    if job.shape == "triangle":
        kind, piece = "triangles pointing up and down in turn", "part triangles"
    parts = sum(1 for tile in plan.tiles if tile.part)
    cut = f", with {parts} {piece} cut at the wall's sides" if parts else ""
    if job.shape in ("hexagon", "diamond"):
        kind = f"{job.shape}s"
        cut = f", with {parts} part tiles cut at the wall's edges" if parts else ""
        if job.shape == "diamond" and job.diamond_kind == "wide":
            kind = "wide diamonds"
    if job.shape == "fish_scale":
        kind = "fish scales"
        cut = f", with {parts} part scales cut at the wall's edges" if parts else ""
    return f"{job.rows} rows of {kind}{cut}. Each row counts its own tiles from the left."


def _size(pair: list[float]) -> str:
    return f"{_length(pair[0])} wide by {_length(pair[1])} tall"


def _smooth_standing(plan: WallPlan, layers: int) -> str:
    """How the tiles of a wall that change size smoothly stand to print, as the
    sheet's printing steps say it: each on one of its own straight edges, the
    one nearest the potter's chosen side where it prints, and the tiles that
    stand nearer another side named (requested 2026-12-07)."""

    from html import escape

    job = plan.job
    edge = job.stand_on
    if plan.one_line:
        laid = (
            "Each layer is one line of clay along the tile's face, and the next layer starts "
            "where it ended and runs back the other way, so the whole tile is one line with no "
            "break."
            + (
                " At each end of every layer the line turns and runs straight back into a "
                "bracket that holds the tile up while it prints."
                if job.brackets
                else ""
            )
        )
    else:
        laid = "Each layer is one loop of clay."
    triangles = job.shape == "triangle"
    if triangles:
        stands = (
            "Each triangle prints standing on its long side, the bottom of one pointing up and "
            "the top of one pointing down"
        )
    else:
        stands = (
            "Each tile prints standing on one of its own straight edges, the one nearest its "
            f"{edge} side on the wall"
        )
    said = (
        f"<li>{stands}, so its layers lean a little its own way on the wall. The tallest is "
        f"about {layers} layers. {laid}</li>"
    )

    def asked(tile: Tile) -> str:
        # A triangle stands on its long side (requested 2026-12-08): its
        # bottom if that side faces down on the wall, its top if up.
        if not triangles:
            return edge
        points = np.asarray(tile.outline, dtype=np.float64)
        sides = np.roll(points, -1, axis=0) - points
        longest = sides[int(np.argmax(np.hypot(sides[:, 0], sides[:, 1])))]
        # Going round anticlockwise, the outside of a side is to its right.
        after = np.roll(points, -1, axis=0)
        clockwise = float(np.sum(points[:, 0] * after[:, 1] - after[:, 0] * points[:, 1])) < 0.0
        facing_down = (longest[0] < 0.0) == clockwise
        return "bottom" if facing_down else "top"

    others: dict[str, list[str]] = {}
    for tile in plan.tiles:
        if tile.edge != asked(tile):
            others.setdefault(tile.edge, []).append(tile.name)
    for side in EDGES:
        if side in others:
            names = ", ".join(f"<b>{escape(name)}</b>" for name in others[side])
            said += (
                f"<li>These stand on the edge nearest their {side} side instead, which their "
                f"shape prints better on: {names}.</li>"
            )
    # A sloping top is printed level (requested 2026-12-08), and the sheet
    # says what that does to the gap, as the wall's warning does.
    from clayline.smooth_tiles import level_tops, level_tops_said

    words = ("brick", "bricks") if job.shape == "brick" else ("tile", "tiles")
    level = level_tops_said(level_tops(plan), plan.grow, *words)
    if level is not None:
        said += f"<li>{escape(level)}</li>"
    return said


def _about(counted: Mapping[str, Any]) -> str:
    """How the wall's own count is said: at least so much with a solid inside,
    which the print files can exceed (clayline.wall_clay), about so much else."""

    return "at least" if counted.get("solid_inside") else "about"


def _tile_list(
    plan: WallPlan,
    per_tile: Mapping[str, Mapping[str, float]] | None,
    counted: Mapping[str, Any] | None,
) -> str:
    """The sheet's one table of every tile on every wall (requested 2026-12-08).

    Bottom row first, each row from the left (:func:`wall_tiles`), the order
    the files are written in and sort in the folder.  Each row: the tile's
    name, its size fired, on a wall whose tiles change size smoothly the edge
    it stands on, then its printing time and wet clay, and a box to tick once
    it is printed.  The time and clay are its print file's (``per_tile``), or
    else the wall's own count (``counted``) said as about so much; a wall with
    neither has no such columns.
    """

    from html import escape

    from clayline.shaped_tiles import tile_print_size

    smooth = is_smooth(plan.job) and bool(plan.tiles)
    exact = per_tile or {}
    counts = (counted or {}).get("per_tile") or {}
    about = _about(counted) if counted else "about"
    figured = bool(exact) or bool(counts)
    lines = []
    estimated = False
    for tile in wall_tiles(plan):
        cells = [escape(tile.name)]
        if smooth:
            length, rise = tile_print_size(tile)
            cells.append(
                f"{_length(plan.fired(length))} along its layers by {_length(plan.fired(rise))} up"
            )
            angle = 0.0 if tile.angle is None else float(tile.angle)
            off = abs(angle - 90.0 * round(angle / 90.0))
            way = "upright" if tile.edge in ("left", "right") else "level"
            stands = f"on the edge nearest its {tile.edge} side"
            if off >= 0.5:
                stands += f", {off:.0f}° off {way}"
            if tile.part:
                stands += ", a part tile"
            cells.append(stands)
        else:
            _left, _bottom, width, height = tile.box
            cells.append(
                f"{_length(plan.fired(width))} wide by {_length(plan.fired(height))} tall"
                + (", a part tile" if tile.part else "")
            )
        if figured:
            figures = exact.get(tile.name)
            said = ""
            if figures is None and tile.name in counts:
                figures, said = counts[tile.name], f"{about} "
                estimated = True
            if figures is None:
                cells += ["—", "—"]
            else:
                cells += [
                    said + _hours(figures["print_seconds"]),
                    said + _weight(figures["wet_weight_g"]),
                ]
        cells.append('<span class="tick"></span>')
        lines.append(
            "<tr><th>"
            + cells[0]
            + "</th>"
            + "".join(f"<td>{cell}</td>" for cell in cells[1:])
            + "</tr>"
        )
    # A smoothly changing tile's size says its own way: along its layers by up.
    heads = ["Tile", "Size, fired"]
    if smooth:
        heads.append("Stands")
    if figured:
        heads += ["Printing time", "Wet clay"]
    heads.append("Printed")
    head = '<tr class="head">' + "".join(f"<th>{escape(word)}</th>" for word in heads) + "</tr>"
    said = (
        "Bottom row first, each row from the left: the order the files sort in the folder. "
        "Tick each tile once it is printed."
    )
    if estimated:
        said += (
            f" A time or a weight that says {about} is worked out from the wall, not read from "
            "a print file."
        )
    return (
        f'\n<h2>Each tile</h2>\n<p>{said}</p>\n<table class="tiles">{head}'
        + "".join(lines)
        + "</table>"
    )


def _group_list(
    plan: WallPlan,
    groups: Sequence[Mapping[str, Any]] | None,
    per_tile: Mapping[str, Mapping[str, float]] | None,
    counted: Mapping[str, Any] | None,
) -> str:
    """The sheet's table of print files on a wall whose tiles share them
    (requested 2026-12-08): one row for each, the tiles it prints, one print's
    time and wet clay, and a box to tick for each tile it prints."""

    from html import escape

    exact = per_tile or {}
    counts = (counted or {}).get("per_tile") or {}
    about = _about(counted) if counted else "about"
    figured = bool(exact) or bool(counts)
    estimated = False
    lines = []
    for group in groups or ():
        names = list(group["tiles"])
        file_name = group.get("print_file") or group["file"]
        head = escape(str(file_name))
        if group.get("letter"):
            head = f"{escape(str(group['letter']))}: {head}"
        cells = [head, escape(", ".join(names))]
        if figured:
            figures = exact.get(names[0])
            said = ""
            if figures is None and names[0] in counts:
                figures, said = counts[names[0]], f"{about} "
                estimated = True
            if figures is None:
                cells += ["—", "—"]
            else:
                cells += [
                    said + _hours(figures["print_seconds"]),
                    said + _weight(figures["wet_weight_g"]),
                ]
        cells.append(" ".join('<span class="tick"></span>' for _name in names))
        lines.append(
            "<tr><th>"
            + cells[0]
            + "</th>"
            + "".join(f"<td>{cell}</td>" for cell in cells[1:])
            + "</tr>"
        )
    heads = ["Print file", "Tiles it prints"]
    if figured:
        heads += ["Printing time, each", "Wet clay, each"]
    heads.append("Printed")
    head_row = '<tr class="head">' + "".join(f"<th>{escape(word)}</th>" for word in heads) + "</tr>"
    said = (
        "One row for each print file, in the order the tiles come, bottom row first and each "
        "row from the left. Tiles that are the same share one: it has a box for each tile it "
        "prints, to tick each time you print it."
    )
    if estimated:
        said += (
            f" A time or a weight that says {about} is worked out from the wall, not read from "
            "a print file."
        )
    return (
        f'\n<h2>Each print file</h2>\n<p>{said}</p>\n<table class="tiles">{head_row}'
        + "".join(lines)
        + "</table>"
    )


def _standing(tile: Mapping[str, Any]) -> str:
    """A tile that leans its own way, as it stands to print, and its name."""

    length, rise = tile["size_fired"]
    return f"{_length(length)} along its layers by {_length(rise)} up, {tile['tile']}"


def _weight(grams: float) -> str:
    """A weight of wet clay a potter reads either way: kilograms, then pounds."""

    if grams >= 1000.0:
        return f"{grams / 1000.0:,.1f} kg ({grams / 453.59237:,.1f} lb)"
    return f"{grams:,.0f} g ({grams / 28.349523:,.1f} oz)"


def _volume(mm3: float) -> str:
    """A volume of clay either way: litres, then US quarts."""

    ml = mm3 / 1000.0
    if ml >= 1000.0:
        return f"{ml / 1000.0:,.1f} litres ({ml / 946.352946:,.1f} quarts)"
    return f"{ml:,.0f} ml ({ml / 29.573530:,.1f} fl oz)"


def _hours(seconds: float) -> str:
    """A printing time in whole minutes: "38 hours 20 minutes", "1 hour", "45 minutes"."""

    minutes = round(seconds / 60.0)
    if minutes < 1:
        return "less than a minute"
    hours, minutes = divmod(minutes, 60)
    parts = []
    if hours:
        parts.append(f"{hours:,} hour{'' if hours == 1 else 's'}")
    if minutes:
        parts.append(f"{minutes} minute{'' if minutes == 1 else 's'}")
    return " ".join(parts)


def _clay_section(plan: WallPlan, clay: Mapping[str, Any], about: str = "") -> str:
    """The sheet's "Clay and printing time" table, from the print files' figures
    added up (requested 2026-12-07), or with ``about`` ("about" or "at least")
    from the wall's own count when no print file gave them (requested
    2026-12-08)."""

    from html import escape

    job = plan.job
    tiles = int(clay["tiles"])
    every = len(wall_tiles(plan))
    label = "Wet clay, every tile"
    if tiles < every and not about:
        label = (
            f"Wet clay, the {tiles} tile{'' if tiles == 1 else 's'} that "
            f"{'has' if tiles == 1 else 'have'} a print file"
        )
    said = f"{about} " if about else ""
    heaviest = clay["heaviest"]
    rows = [
        (label, f"{said}{_weight(clay['wet_weight_g'])}, {_volume(clay['volume_mm3'])}"),
        ("Printing time, one tile after another", said + _hours(clay["print_seconds"])),
        (
            "The heaviest tile",
            f"{heaviest['name']}: {said}{_weight(heaviest['wet_weight_g'])}, "
            f"{said}{_hours(heaviest['print_seconds'])}",
        ),
    ]
    table = "".join(f"<tr><th>{escape(a)}</th><td>{escape(b)}</td></tr>" for a, b in rows)
    note = (
        "Added up from the print files, with wet clay at 1.8 g per cm³. "
        "The time between tiles is not counted."
    )
    if about:
        note = (
            "Worked out from the wall, with wet clay at 1.8 g per cm³: save the tiles with "
            "Print files on and the print files give their own. The time between tiles is not "
            "counted."
        )
        if about == "at least":
            note += " With a solid inside, the print files can hold up to about 30% more."
    if plan.one_line and job.brackets:
        note += " The brackets count: they are printed, then wired off."
    return f"\n<h2>Clay and printing time</h2>\n<table>{table}</table>\n<p>{note}</p>"


def smooths(job: TileJob) -> bool:
    """Whether a job's shape can change size smoothly (requested 2026-12-08),
    on any wall, inside an outline too (plan, section 6): every shape but wide
    diamonds, whose pieces cut at the wall's top and bottom edges mostly can't
    stand whole once they change size (on the starting wall no start a click
    can place plans them cleanly; docs/plan-size-fields-and-outline-shapes.md,
    section 5), and fish scales, whose curved sides already lean as far as the
    clay holds."""

    return job.shape in SMOOTH_SHAPES and not (
        job.shape == "diamond" and job.diamond_kind == "wide"
    )


def is_smooth(job: TileJob) -> bool:
    """Whether a job's tiles change size smoothly: chosen, with a point placed, on
    a shape that can.  Inside an outline the tiles are cut by it as they are
    laid (requested 2026-12-08).  Every other job is built exactly as before."""

    return (
        job.tile_sizes == "smooth"
        and (bool(job.grow_fields) or job.grow_point is not None)
        and smooths(job)
    )


def tile_rows(plan: WallPlan) -> int:
    """How many rows a wall's tiles are named in: Up, or on a wall whose tiles
    change size smoothly the rows its tiles bend into (requested 2026-12-07),
    which are counted from the lowest on the wall."""

    if plan.tiles and is_smooth(plan.job):
        return 1 + max(tile.row for tile in plan.tiles)
    return plan.job.rows


def grades(job: TileJob) -> bool:
    """Whether a job's shape can come in steps, on any wall: rectangles and
    bricks, triangles and hexagons (requested 2026-12-08).  Inside an outline
    rectangles and level bricks are split first and cut by the outline after;
    the other shapes are cut to it as each size is laid
    (docs/plan-size-fields-and-outline-shapes.md, section 6)."""

    return job.shape in GRADED_SHAPES


def _cut_to_fit(job: TileJob) -> bool:
    """Whether a job's tiles come in steps of a shape cut to fit where sizes
    meet (requested 2026-12-08; clayline.graded_shapes)."""

    from clayline.graded_shapes import own_path

    return is_graded(job) and own_path(job)


def is_graded(job: TileJob) -> bool:
    """Whether a job's tiles come in steps: chosen, with a point placed, on a shape
    that grades.  Every other job is built exactly as before."""

    return (
        job.tile_sizes == "steps"
        and (bool(job.grow_fields) or job.grow_point is not None)
        and grades(job)
    )


# Why Alternate the edge it stands on is greyed, in the words its tooltip
# says (docs/plan-size-fields-and-outline-shapes.md, section 13.2).
ALTERNATE_GREYED = {
    "hanger": (
        "A cleat or ledge tile stands on its left or right edge so its groove runs along the "
        "layers, so every tile's coil lines run up the wall. Choose Flat tile to alternate."
    ),
    "hexagon": "A quarter turn would stand a hexagon on a point.",
    "triangle": (
        "Each triangle stands on its own long side, and a quarter turn would stand it on a point."
    ),
    "diamond": (
        "A diamond stands on the flat at its top or bottom point, and a quarter turn would "
        "stand it on a side point."
    ),
    "wide_diamond": (
        "A wide diamond stands on the flat at a side point, and a quarter turn would stand it "
        "on its top or bottom point."
    ),
    "leaning": (
        "A leaning brick stands on a long side, and a quarter turn would stand it on a slanted end."
    ),
    "fish_scale": "A fish scale has one straight side to stand on.",
    "smooth": "Each tile already stands on the edge its shape prints best on.",
}


def alternate_refusal(job: TileJob) -> str | None:
    """Why a job's tiles can't alternate the edge they stand on, in words, or
    None where they can: rectangles and level bricks, whole or in steps, as
    Flat or One-line tiles (requested 2026-12-08)."""

    if job.design in HANGERS:
        return ALTERNATE_GREYED["hanger"]
    if job.shape == "diamond":
        return ALTERNATE_GREYED["wide_diamond" if job.diamond_kind == "wide" else "diamond"]
    if job.shape == "brick" and job.brick_kind == "leaning":
        return ALTERNATE_GREYED["leaning"]
    if job.shape in ALTERNATE_GREYED:
        return ALTERNATE_GREYED[job.shape]
    if job.tile_sizes == "smooth" and smooths(job):
        return ALTERNATE_GREYED["smooth"]
    return None


def alternates(job: TileJob) -> bool:
    """Whether a job's tiles alternate the edge they stand on: chosen, where it
    is offered.  Every other job is built exactly as before."""

    return job.alternate in ALTERNATES[1:] and alternate_refusal(job) is None


def place_edge(job: TileJob, row: int, column: int) -> str:
    """The edge a tile at this place on the wall stands on: the chosen edge, or
    with Alternate on the one a quarter turn from it on every other tile or
    row (requested 2026-12-08).  Goes by place, never by count, so a tile left
    out turns no other."""

    if not alternates(job):
        return job.stand_on
    turned = (row + column) % 2 == 1 if job.alternate == "tiles" else row % 2 == 1
    return TURNED_EDGE[job.stand_on] if turned else job.stand_on


def needs_tile_list(job: TileJob) -> bool:
    """Whether a wall of rectangles is a list of tiles rather than the plain
    grid: cut by an outline, with tiles standing on more than one edge, cut by
    openings or with tiles left out (requested 2026-12-08).  The one test, so
    every reader agrees."""

    return job.outline != "rectangle" or alternates(job) or bool(job.openings) or bool(job.gaps)


def file_stem(plan: WallPlan) -> str:
    """The start of every file name of a planned wall."""

    return _file_stem(
        plan.relief.name,
        graded=is_graded(plan.job) or is_smooth(plan.job),
        cut=plan.job.outline != "rectangle" or bool(plan.job.openings),
    )


def _file_stem(name: str, *, graded: bool = False, cut: bool = False) -> str:
    """A relief's name as the start of its files' names.

    Its letters are composed first, so an accent that arrived as a mark of its
    own stays on its letter.  It is kept short enough, in bytes, that every
    file named from it is one Mesh Mode will open: a little shorter on a wall
    of tiles in steps, whose names are longer.
    """

    import unicodedata

    most = (_GRADED_STEM_BYTES if graded else _STEM_BYTES) - (_CUT_STEM_BYTES if cut else 0)
    name = unicodedata.normalize("NFC", name.strip())
    kept = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in name)
    kept = "-".join(part for part in kept.split("-") if part)
    while len(kept.encode("utf-8")) > most:
        kept = kept[:-1]
    return kept.rstrip("-") or "wall"


# ------------------------------------------------------ the wall as it prints


def _look_counts(plan: WallPlan, max_cells: int) -> tuple[float, int, int]:
    """The cell ``wall_look`` draws a wall at, printed mm, and its samples across and up.

    Each count is rounded on its own, so the two together can come to a few
    more than ``max_cells``.
    """

    cell = max(0.5, math.sqrt(plan.wall_w * plan.wall_h / max_cells))
    return cell, max(8, round(plan.wall_w / cell)), max(8, round(plan.wall_h / cell))


# How wide, in cells, the stretch is that one sample of a coarse picture of a
# patterned wall shows the layers of (_layer_shares): wide enough that a Twist
# stepping every layer half a wave on is drawn smoothed, not as ridges that
# lean the wrong way (found 2026-12-10, a 600 x 300 mm wall's 3D view).
_SPREAD_CELLS = 2.0


def _hat_area(x: FloatArray, layer: float) -> FloatArray:
    """How much of a layer's share, rising from nothing a layer below its
    middle to all of it there and falling to nothing a layer above, lies
    below ``x`` (from its middle): its area, a layer at the most."""

    x = np.clip(x, -layer, layer)
    below = (x + layer) ** 2 / (2.0 * layer)
    above = layer - (layer - x) ** 2 / (2.0 * layer)
    return np.where(x < 0.0, below, above)


def layer_shares(
    height: FloatArray, layers: int, layer: float, width: float
) -> tuple[np.ndarray, FloatArray]:
    """Which layers a picture's sample ``height`` up the print shows, and how
    much of each, when it shows the face averaged over ``width`` about it.

    The face between two layers' middles is drawn running straight from one
    to the other, and held at the first and last layers' middles beyond them,
    as the picture always drew it; this is that face averaged over the
    stretch.  Answers each sample's layers (``(len(height), k)`` indices, each
    within the tile's) and their shares, which add to one.  A ``width`` of 0
    is the face at ``height`` itself.
    """

    height = np.asarray(height, dtype=np.float64)
    first_middle, last_middle = 0.5 * layer, (layers - 0.5) * layer
    low, high = height - width / 2.0, height + width / 2.0
    count = math.ceil(width / layer) + 3
    # Never so far up that the tile's last layer is left out.
    start = np.floor((low - first_middle) / layer).astype(np.intp) - 1
    start = np.clip(start, 0, max(0, layers - count))
    index = start[:, None] + np.arange(count)[None, :]
    middles = (index + 0.5) * layer
    if width <= 0.0:
        at = np.clip(height, first_middle, last_middle)
        shares = np.clip(1.0 - np.abs(at[:, None] - middles) / layer, 0.0, 1.0)
    else:
        inside_low = np.clip(low, first_middle, last_middle)[:, None]
        inside_high = np.clip(high, first_middle, last_middle)[:, None]
        shares = _hat_area(inside_high - middles, layer) - _hat_area(inside_low - middles, layer)
        # Beyond the first and last layers' middles the face is theirs.
        shares = shares + np.where(
            index == 0, np.clip(np.minimum(high, first_middle) - low, 0.0, None)[:, None], 0.0
        )
        shares = shares + np.where(
            index == layers - 1,
            np.clip(high - np.maximum(low, last_middle), 0.0, None)[:, None],
            0.0,
        )
        shares = shares / width
    # Layers past the tile's last take no share; read them as its last.
    return np.minimum(index, layers - 1), np.where(index < layers, shares, 0.0)


def _on_tiles(
    places: FloatArray, pitch: float, size: float, count: int
) -> tuple[np.ndarray, FloatArray, np.ndarray]:
    """For places along one direction of a wall: the tile each is on, how far into
    that tile, and whether it is on the tile's clay rather than in the gap after it.

    Each tile has its gap after it; the last has none, for the wall ends there.
    """

    index = np.clip(np.floor(places / pitch).astype(np.intp), 0, count - 1)
    local = places - index * pitch
    return index, local, (local >= 0.0) & (local <= size)


def wall_look(
    plan: WallPlan,
    *,
    max_cells: int = 2_500_000,
    pattern: Any | None = None,
    clay: Any | None = None,
    sag: float | None = None,
) -> dict[str, Any]:
    """The whole wall as the printer will leave it: coil by coil, layer by layer.

    ``pattern`` is the wall's Weaves and Images, if it has any: each layer of
    each tile is moved by them exactly as its print file is.

    Returns ``surface`` (printed mm out from the wall, row 0 at the bottom,
    0 in the gaps between tiles), ``cell`` (printed mm per cell),
    ``eased`` (how far the lean rule moved the surface, at most, in mm) and
    ``lines``, which dims the layer lines: whole columns of the picture where
    the tiles stand on their left or right edge to print, whole rows (an
    array one column wide) where they stand on their bottom or top edge.
    ``lean_overstep`` is how far, at most, a one-line tile's Weaves and Images
    carry its line past the lean from one layer to the next, in printed mm:
    they move the line after the lean is eased.  0 for any other wall.
    ``line_breaks`` is on how many layers, at most on any one tile, a one-line
    tile without brackets standing on its left edge cannot carry its line on
    from the layer below; 0 for any other wall.

    ``clay``, a :class:`clayline.wall_clay.ClayCounter`, is filled with the
    wall's clay and print time on the way (requested 2026-12-07).  It changes
    nothing that is returned.

    ``sag``, when given, is how far, printed, a coil may sit from the nearest
    clay of the coil below (:func:`clayline.tile_sag.sag_limit`).  Every
    tile is then measured against it, layer by layer with the pattern laid,
    and ``sag`` is returned too: a :class:`clayline.tile_sag.Sag` for each
    tile by (row, column) on the wall as it hangs (requested 2026-12-07).
    Left out, nothing is measured and nothing more is returned.
    """

    if plan.problems:
        raise ValueError(plan.problems[0])
    if plan.tiles:
        from clayline.shaped_tiles import shaped_look

        return shaped_look(plan, max_cells, pattern, clay, sag)
    if plan.job.stand_on == "left":
        return _look(plan, max_cells, pattern, None, clay, sag)
    # Worked out on the wall turned so that the edge the tiles stand on is
    # the left one, then turned back.  The pattern is read where each sample
    # sits on the wall as it hangs.
    look = _look(print_frame(plan), max_cells, pattern, plan, clay, sag)
    surface, lines = look["surface"], look["lines"]
    edge = plan.job.stand_on
    if edge == "right":
        surface, lines = surface[::-1, ::-1], lines[::-1]
    elif edge == "bottom":
        surface, lines = surface[::-1].T, lines[:, None]
    else:
        surface, lines = surface[:, ::-1].T, lines[::-1, None]
    return {
        **look,
        "surface": np.ascontiguousarray(surface),
        "lines": np.ascontiguousarray(lines),
    }


# The fewest samples a picture of a wall is drawn at: enough to work out the
# numbers that go beside a picture without drawing one (:func:`wall_numbers`).
NUMBERS_CELLS = 64
# What wall_look says about a wall beside its picture.
_LOOK_NUMBERS = ("eased", "eased_share", "lean_overstep", "line_breaks")


def lean_overstep(plan: WallPlan, pattern: Any) -> float:
    """How far, at most, a one-line tile's Weaves and Images carry its line past
    the lean from one layer to the next, in printed mm (:func:`wall_look`)."""

    if plan.problems or not plan.one_line or pattern is None:
        return 0.0
    return float(wall_look(plan, max_cells=NUMBERS_CELLS, pattern=pattern)["lean_overstep"])


def wall_numbers(
    plan: WallPlan, pattern: Any | None = None, clay: Any | None = None, sag: float | None = None
) -> dict[str, Any]:
    """What :func:`wall_look` says beside its picture, without drawing one:
    ``eased``, ``eased_share``, ``lean_overstep`` and ``line_breaks``.

    Each is worked out layer by layer at the coil's own places along the
    layer, never at the picture's, so the numbers are the same however finely
    the picture is drawn.  The 3D view's plans come without a picture
    (requested 2026-12-07) and still give the same warnings.  ``pattern``
    moves only a one-line tile's numbers, so for any other tile it is not
    laid at all.  ``clay`` is filled as :func:`wall_look` fills it, with the
    pattern the counter was made with.

    ``sag``, when given, adds :func:`wall_look`'s ``sag``: the pattern is
    then laid on every tile, as the picture lays it, so a plan without a
    picture names the same tiles (requested 2026-12-07: the 3D view's plans
    give the same warnings).  It moves none of the numbers.
    """

    look = wall_look(
        plan,
        max_cells=NUMBERS_CELLS,
        pattern=pattern if plan.one_line or sag is not None else None,
        clay=clay,
        sag=sag,
    )
    numbers: dict[str, Any] = {key: float(look[key]) for key in _LOOK_NUMBERS}
    if sag is not None:
        numbers["sag"] = look["sag"]
    return numbers


def _past_the_lean(line: FloatArray, radius: float, step: float) -> float:
    """How far, at most, any layer of ``line`` [layer, tile, place] stands past
    ``radius`` from the whole of the layer below it, measured any way across
    the layer, as :func:`_ease_lean` measures it."""

    ball = _ball(radius, step)
    worst = 0.0
    for level in range(1, line.shape[0]):
        below = line[level - 1]
        over = _roll(below, ball, over=True, beyond=_NO_CLAY)
        under = _roll(below, ball, over=False, beyond=_NO_CLAY)
        worst = max(
            worst,
            float((line[level] - over).max()),
            float((under - line[level]).max()),
        )
    return worst


def _line_breaks(line: FloatArray, coil: float) -> int:
    """On how many layers, at most on any one tile, a one-line tile's line
    [layer, tile, place] starts more than a coil from where the layer below
    ended, so it cannot carry on.

    Each layer runs back the way the layer below came (:func:`_line_sheet`):
    the first runs to the tile's first place, so every odd layer starts there
    and every even one at its last place.
    """

    if line.shape[0] < 2:
        return 0
    odd = (np.arange(1, line.shape[0]) % 2 == 1)[:, None]
    step = np.where(odd, line[1:, :, 0] - line[:-1, :, 0], line[1:, :, -1] - line[:-1, :, -1])
    return int((np.abs(step) > coil).sum(axis=0).max())


def _hung_places(
    hung: WallPlan,
    band: int,
    count: int,
    up: FloatArray,
    levels: FloatArray,
    cell: bool = False,
    tiles: Sequence[int] | None = None,
) -> tuple[FloatArray, FloatArray]:
    """Where the samples of one row of tiles of :func:`print_frame`'s wall sit
    on the wall as it hangs: across it and up it, indexed [level, tile, place].

    ``cell`` gives their places in each tile's pattern cell instead, for the
    Weaves and Images laid the same on every tile (requested 2026-12-08).
    ``tiles``, when given, are which tiles of the row the ``count`` are, in
    order (a part of the wall, :func:`wall_part`); left out, the first
    ``count`` of the row."""

    from clayline.wall_pattern import wall_places

    job = hung.job
    edge = job.stand_on
    across = np.empty((len(levels), count, len(up)))
    upward = np.empty_like(across)
    for index, each in enumerate(range(count) if tiles is None else tiles):
        tile = int(each)
        if edge == "right":
            row, column = job.rows - 1 - band, job.columns - 1 - tile
        elif edge == "bottom":
            row, column = tile, job.columns - 1 - band
        else:
            row, column = job.rows - 1 - tile, band
        left, bottom = hung.tile_left(column), hung.tile_bottom(row)
        if cell:
            from clayline.same_pattern import cell_frame

            left, bottom, _wall_w, _wall_h = cell_frame(hung.lay, left, bottom)
        across[:, index], upward[:, index] = wall_places(
            edge,
            left,
            bottom,
            hung.tile_w,
            hung.tile_h,
            up[None, :],
            levels[:, None],
        )
    return across, upward


def hung_names(
    hung: WallPlan, band: int, count: int, tiles: Sequence[int] | None = None
) -> list[str]:
    """The names of one row of tiles of :func:`print_frame`'s wall, in the
    order :func:`_hung_places` gives them.  ``tiles``, when given, are which
    tiles of the row the ``count`` are, as :func:`_hung_places` takes them."""

    job = hung.job
    names = []
    for each in range(count) if tiles is None else tiles:
        tile = int(each)
        if job.stand_on == "right":
            row, column = job.rows - 1 - band, job.columns - 1 - tile
        elif job.stand_on == "bottom":
            row, column = tile, job.columns - 1 - band
        else:
            row, column = job.rows - 1 - tile, band
        names.append(hung.tile_name(row, column))
    return names


def row_cells(plan: WallPlan, band: int) -> tuple[FloatArray, FloatArray]:
    """Each tile of a row standing on its left edge, in its pattern cell: its
    left edge and its bottom edge there (requested 2026-12-08)."""

    from clayline.same_pattern import cell_frame

    bottom = plan.tile_bottom(band)
    placed = [
        cell_frame(plan.lay, float(left), bottom)
        for left in np.arange(plan.job.columns) * plan.pitch_u
    ]
    return np.array([place[0] for place in placed]), np.array([place[1] for place in placed])


def repeats_tile_by_tile(plan: WallPlan) -> bool:
    """Whether a wall lays any of its Weaves and Images tile by tile, on steps
    that repeat (requested 2026-12-09)."""

    return plan.laying is not None and plan.lay is not None


def laid_row(
    plan: WallPlan,
    names: list[str],
    pattern: Any,
    cells: dict[str, Any],
) -> dict[str, Any]:
    """What :func:`clayline.wall_pattern.wall_field` is handed for one row of a
    wall whose Weaves and Images are laid tile by tile (requested 2026-12-09):
    each tile's own pattern and, where the wall repeats, its pattern cell
    (``cells``, worked out only where :func:`repeats_tile_by_tile`).  Nothing
    for a wall laid across as always."""

    if plan.laying is None:
        return {}
    from clayline.same_pattern import frame_wall, tile_patterns

    handed: dict[str, Any] = {"patterns": tile_patterns(plan, names, pattern)}
    if plan.laying.lifts:
        handed["face_lifts"] = [plan.laying.lifts.get(name, 0.0) for name in names]
    if plan.lay is not None:
        handed["cell_size"] = frame_wall(plan)
        handed.update(cells)
    return handed


def _look(
    plan: WallPlan,
    max_cells: int,
    pattern: Any | None,
    hung: WallPlan | None,
    clay: Any | None = None,
    sag: float | None = None,
) -> dict[str, Any]:
    """:func:`wall_look` for a wall whose tiles stand on their left edges.

    ``hung`` is the wall as it hangs when ``plan`` is that wall turned
    (:func:`print_frame`), and None when ``plan`` is the wall itself.
    ``clay`` is :func:`wall_look`'s clay counter, or None, and ``sag`` its
    limit to measure every tile against, or None.
    """

    job = plan.job
    half = job.coil_mm / 2.0
    cell, count_u, count_v = _look_counts(plan, max_cells)
    u = (np.arange(count_u) + 0.5) * plan.wall_w / count_u
    v = (np.arange(count_v) + 0.5) * plan.wall_h / count_v

    # Which tile and which of its layers each column of the picture shows.
    column, local_u, in_tile_u = _on_tiles(u, plan.pitch_u, plan.tile_w, job.columns)
    layers = max(1, round(plan.tile_w / job.layer_mm))
    row, local_v, in_tile_v = _on_tiles(v, plan.pitch_v, plan.tile_h, job.rows)

    lefts = np.arange(job.columns) * plan.pitch_u
    levels = (np.arange(layers) + 0.5) * job.layer_mm
    # Read between one layer's middle and the next, so the picture is lit as a
    # surface and the layers are drawn on it as lines.
    between = np.clip(local_u / job.layer_mm - 0.5, 0.0, layers - 1.0)
    layer_a = np.floor(between).astype(np.intp)
    layer_b = np.minimum(layer_a + 1, layers - 1)
    layer_part = (between - layer_a)[:, None]
    # A picture coarser than half a layer shows a patterned face averaged over
    # the layers about each sample, never read between two layers alone: so a
    # Twist that steps the wave on a lot each layer is drawn smoothed, not as
    # ridges leaning the wrong way (found 2026-12-10).  The print files, the
    # clay count and every check read each layer as it is.
    spread = None
    if pattern is not None and cell > job.layer_mm / 2.0:
        spread = layer_shares(local_u, layers, job.layer_mm, _SPREAD_CELLS * cell)
    surface = np.zeros((count_v, count_u), dtype=np.float64)
    moved = 0.0
    moved_cells = 0
    total = 0
    reach = _LEAN_MARGIN * job.lean_coils * job.coil_mm
    # A one-line tile's Weaves and Images move its line after the lean is
    # eased, so how far they carry it past the lean is measured here.
    measure_lean = plan.one_line and pattern is not None
    overstep = 0.0
    # Without brackets the ends of a one-line tile's line move with its
    # Weaves and Images too, and a layer that starts too far from where the
    # one below ended breaks the line there (requested 2026-12-07).  Only a
    # tile on its left edge is read here as its print file lays it: on any
    # other edge the picture lays each layer's pattern half a layer from the
    # print, which is too far to count its breaks by.
    measure_breaks = measure_lean and not job.brackets and hung is None
    breaks = 0
    meter = None
    if sag is not None:
        from clayline.tile_sag import SagMeter

        meter = SagMeter(sag)
    if clay is not None:
        clay.start(plan, levels, lefts)
    for band in range(job.rows):
        up, designed, eased = _band(plan, band, lefts, levels, reach, preview=True)
        change = np.abs(eased - designed)
        moved = max(moved, float(change.max()))
        moved_cells += int((change > 0.5).sum())
        total += change.size
        if clay is not None and not measure_lean:
            # Every row of tiles is counted, pictured or not.  A one-line
            # tile's row is counted below, with the pattern laid here.
            clay.band(band, up, eased)
        rows_here = np.flatnonzero((row == band) & in_tile_v)
        if not len(rows_here) and not measure_lean and meter is None:
            continue
        if pattern is not None:
            from clayline.wall_pattern import wall_field

            counted = clay is not None and measure_lean
            # Laid tile by tile (requested 2026-12-09): each tile's own
            # pattern, and its pattern cell where the wall repeats.
            if hung is None:
                cells = {}
                if repeats_tile_by_tile(plan):
                    cells["cell_lefts"], cells["cell_bottoms"] = row_cells(plan, band)
                handed = laid_row(
                    plan,
                    [plan.tile_name(band, column) for column in range(job.columns)],
                    pattern,
                    cells,
                )
            else:
                cells = {}
                if repeats_tile_by_tile(hung):
                    cells["cell_places"] = _hung_places(
                        hung, band, len(lefts), up, levels, cell=True
                    )
                handed = laid_row(hung, hung_names(hung, band, len(lefts)), pattern, cells)
            field = wall_field(
                pattern,
                up=up,
                surface=eased,
                levels=levels,
                lefts=lefts,
                bottom=plan.tile_bottom(band),
                layer_mm=job.layer_mm,
                # An Image is laid over the wall as it hangs, whichever way the
                # wall was turned to work its tiles out.
                wall_w=plan.wall_w if hung is None else hung.wall_w,
                wall_h=plan.wall_h if hung is None else hung.wall_h,
                places=(None if hung is None else _hung_places(hung, band, len(lefts), up, levels)),
                flow=counted,
                **handed,
            )
            if counted:
                clay.band(band, up, eased, laid=field)
                field = field[0]
            eased = eased + field
            if measure_lean:
                overstep = max(
                    overstep,
                    _past_the_lean(eased, job.lean_coils * job.coil_mm, float(up[1] - up[0])),
                )
            if measure_breaks:
                breaks = max(breaks, _line_breaks(eased, job.coil_mm))
        if meter is not None:
            # Each tile of the row as it prints, its pattern laid, measured
            # under its own place on the wall as it hangs, from all the clay
            # of the layer below: its face, its back and the turns between.
            for tile in range(len(lefts)):
                meter.loop(
                    _hung_tile(plan, hung, band, tile),
                    eased[:, tile, :],
                    None if plan.one_line else plan.back - np.array((up[0], 0.0)),
                    spacing=float(up[1] - up[0]),
                )
        if not len(rows_here):
            continue
        outside = _roll(eased, _ball(half, float(up[1] - up[0])), over=True)
        # Between the coil's first and last pass the outside is read off; the
        # coil's own round ends carry it to the tile's edges.
        at = np.clip((local_v[rows_here] - up[0]) / (up[1] - up[0]), 0.0, len(up) - 1.0)
        lower = np.floor(at).astype(np.intp)
        upper = np.minimum(lower + 1, len(up) - 1)
        part = at - lower
        if spread is None:
            shown = outside[layer_a, column] * (1.0 - layer_part) + outside[layer_b, column] * (
                layer_part
            )
        else:
            shown = np.einsum("ck,ckj->cj", spread[1], outside[spread[0], column[:, None]])
        strip = shown[:, lower] * (1.0 - part) + shown[:, upper] * part
        surface[rows_here] = np.where(in_tile_u[:, None], strip, 0.0).T
    lines = np.ones(count_u)
    if cell <= job.layer_mm / 2.0:
        lines[in_tile_u & (np.abs((local_u / job.layer_mm) % 1.0 - 0.5) > 0.3)] = 0.93
    look = {
        "surface": surface,
        "cell": float(cell),
        "lines": lines,
        "eased": moved,
        "eased_share": moved_cells / max(total, 1),
        "lean_overstep": overstep,
        "line_breaks": breaks,
    }
    if meter is not None:
        look["sag"] = meter.found()
    return look


def _hung_tile(plan: WallPlan, hung: WallPlan | None, band: int, tile: int) -> tuple[int, int]:
    """Which tile of the wall as it hangs is tile ``tile`` of ``plan``'s row ``band``:
    ``plan`` is the wall itself when ``hung`` is None, or that wall turned
    (:func:`print_frame`) to stand on the left edge (as :func:`_hung_places`)."""

    if hung is None:
        return band, tile
    job = hung.job
    edge = job.stand_on
    if edge == "right":
        return job.rows - 1 - band, job.columns - 1 - tile
    if edge == "bottom":
        return tile, job.columns - 1 - band
    return job.rows - 1 - tile, band


def _gaps(count: int, length: float, pitch: float, size: float, tiles: int) -> np.ndarray:
    """Which of ``count`` samples along one direction of a wall ``length`` long
    fall in a gap between tiles.

    Each sample sits at the middle of its cell, where ``wall_look`` reads it.
    A gap no sample's middle falls in, narrower than a cell, still gets the
    sample whose cell holds the gap's middle, so every gap shows however
    coarse the samples are.
    """

    places = (np.arange(count) + 0.5) * length / count
    _index, _local, on_clay = _on_tiles(places, pitch, size, tiles)
    gap = ~on_clay
    width = pitch - size
    if width > 1e-9 and tiles > 1:
        middles = np.arange(tiles - 1) * pitch + size + width / 2.0
        cells = np.floor(middles * count / length).astype(np.intp)
        gap[np.clip(cells, 0, count - 1)] = True
    return gap


def hung_back(plan: WallPlan, size: int = 0) -> FloatArray | None:
    """The middle of the coil up a tile's back as the tile hangs, printed; None for
    a one-line tile, which has no back of its own.

    Read from the very back :func:`build_tile` lays (``plan.back``, which
    :func:`print_frame` keeps) and turned back from the edge the tile stands
    on, so the 3D view and the tile's file can never disagree (requested
    2026-12-07: the 3D view shows the backs).  Each point is how far up the
    tile from its bottom edge, then how far out from the wall, from the
    bottom edge to the top.  A tile standing on its right edge is built from
    its top edge down; one standing on its bottom or top edge has a flat back
    laid across it, the same all the way up.

    On a cleat or ledge wall of tiles in steps, ``size`` is how many times the
    tile was split: each size has its own back, and one too short for the
    hanger a flat back up its own height (requested 2026-12-07).
    """

    if plan.one_line:
        return None
    half = plan.job.coil_mm / 2.0
    tile_h = plan.tile_h
    back = np.asarray(plan.back, dtype=np.float64)
    if plan.backs:
        tile_h = plan.pitch_v / 2.0**size - plan.joint
        own = plan.backs[size]
        if own is None:
            return np.array([(half, half), (tile_h - half, half)], dtype=np.float64)
        back = np.asarray(own, dtype=np.float64)
    edge = plan.job.stand_on
    if edge == "left":
        return back.copy()
    if edge == "right":
        hung = back[::-1].copy()
        hung[:, 0] = tile_h - hung[:, 0]
        return hung
    return np.array([(half, back[0, 1]), (tile_h - half, back[-1, 1])], dtype=np.float64)


def back_face(line: FloatArray, half: float, tile_h: float) -> FloatArray:
    """The clay's own back up a tile: the coil's outside, half a coil nearer the
    wall than :func:`hung_back`'s middle.

    Round where the coil turns away from the wall and sharp where it turns in,
    as a coil lays it, and carried out to the tile's bottom and top edges.
    Printed mm, up the tile and out from the wall, bottom edge to top.  Should
    the offset ever not come out as one clean line, the middle moved straight
    toward the wall stands in, so the 3D view is never lost for it.
    """

    import shapely

    line = np.asarray(line, dtype=np.float64)
    face = None
    try:
        moved = shapely.line_merge(
            shapely.offset_curve(shapely.LineString(line), -half, quad_segs=6, join_style="round")
        )
        if moved.geom_type == "LineString" and not moved.is_empty:
            points = np.asarray(moved.coords, dtype=np.float64)
            if points[0, 0] > points[-1, 0]:
                points = points[::-1]
            first = (line[0, 0], line[0, 1] - half)
            last = (line[-1, 0], line[-1, 1] - half)
            ends = np.array([points[0], points[-1]])
            if np.allclose(ends, [first, last], atol=1e-6):
                face = points
    except (ValueError, shapely.errors.ShapelyError):
        face = None
    if face is None:
        face = np.column_stack((line[:, 0], np.maximum(line[:, 1] - half, 0.0)))
    face = np.vstack(((0.0, face[0, 1]), face, (tile_h, face[-1, 1])))
    face[:, 1] = np.where(np.abs(face[:, 1]) < 1e-9, 0.0, face[:, 1])
    # One point where two fall together.
    keep = np.ones(len(face), dtype=bool)
    keep[1:] = np.hypot(*(face[1:] - face[:-1]).T) > 1e-9
    return face[keep]


def hangs_by_a_notch(job: TileJob) -> bool:
    """Whether the tiles hang by a square notch on a square-edged rail: a
    ledge's, or a cleat's on a rail too thin for its sloped hook."""

    if job.design not in HANGERS:
        return False
    return _hook(job, 1.0 / (1.0 - job.shrinkage_percent / 100.0)).notch


def rail_section(job: TileJob) -> FloatArray | None:
    """The end of the rail a row of tiles hangs on, as the wood is cut, in mm (a
    rail is never fired): up from its bottom edge, then out from the wall,
    going round counter-clockwise with up to the right.  None when the tiles
    hang on no rail.

    A ledge's strip is square, and so is a cleat's rail too thin for its
    sloped hook.  A cleat's rail has its top edge cut at 45 degrees, highest
    at its front, so the hook drops in behind it.
    """

    if job.design not in HANGERS:
        return None
    thick = float(job.rail_thickness_mm)
    tall = float(job.rail_height_mm)
    if hangs_by_a_notch(job):
        points = [(0.0, 0.0), (tall, 0.0), (tall, thick), (0.0, thick)]
    elif tall > thick:
        points = [(0.0, 0.0), (tall - thick, 0.0), (tall, thick), (0.0, thick)]
    else:
        # A rail no taller than it is thick is all slope.
        points = [(0.0, thick - tall), (tall, thick), (0.0, thick)]
    return np.asarray(points, dtype=np.float64)


def wall_surface(
    plan: WallPlan, *, max_cells: int = 60_000, pattern: Any | None = None
) -> dict[str, Any]:
    """The whole wall's face as a light grid of heights, for a 3D view of it as it hangs.

    The surface the wall view is drawn from (``wall_look``), drawn coarser: no
    more than ``max_cells`` samples (requested 2026-12-06).  ``pattern`` is
    the wall's Weaves and Images, if it has any.

    Returns ``heights`` (printed mm the front of the clay stands out from the
    wall, row 0 at the bottom and column 0 at the left, 0 in the gaps),
    ``joint`` (True for a sample in a gap between tiles) and ``step`` (printed
    mm from one sample to the next across, then up).  Each sample sits at the
    middle of its cell.

    So that the view can draw each tile whole, back and all (requested
    2026-12-07), it also gives ``back_line``, the middle of the coil up a
    tile's back as it hangs (:func:`hung_back`), and ``back``, the clay's own
    back there (:func:`back_face`): printed mm, up from the tile's bottom edge
    then out from the wall, the same for every tile; both None for a one-line
    tile.  A cleat or ledge wall of tiles in steps also gives ``backs``, the
    clay's own back for each size, the biggest first.
    """

    if max_cells < 64:
        raise ValueError("A wall's surface needs at least 64 samples.")
    job = plan.job
    # wall_look rounds its counts across and up each on its own, which can
    # come to a few over what it is asked for: ask for fewer until it does not.
    ask = max_cells
    while ask > 64:
        _cell, count_u, count_v = _look_counts(plan, ask)
        if count_u * count_v <= max_cells:
            break
        ask = max(64, min(ask - 1, int(ask * max_cells / (count_u * count_v))))
    look = wall_look(plan, max_cells=ask, pattern=pattern)
    surface = np.asarray(look["surface"], dtype=np.float64)
    count_v, count_u = surface.shape
    if plan.tiles:
        from clayline.shaped_tiles import shaped_joints

        joint = shaped_joints(plan, count_u, count_v)
    else:
        gap_u = _gaps(count_u, plan.wall_w, plan.pitch_u, plan.tile_w, job.columns)
        gap_v = _gaps(count_v, plan.wall_h, plan.pitch_v, plan.tile_h, job.rows)
        joint = gap_v[:, None] | gap_u[None, :]
    line = hung_back(plan)
    # A hexagon's or fish scale's hung back runs up a whole tile (requested 2026-12-07).
    tall = plan.whole[1] if job.shape in ("hexagon", "fish_scale") and plan.whole else plan.tile_h
    drawn = {
        "heights": np.where(joint, 0.0, surface),
        "joint": joint,
        "step": (float(plan.wall_w / count_u), float(plan.wall_h / count_v)),
        "back_line": line,
        "back": None if line is None else back_face(line, job.coil_mm / 2.0, tall),
    }
    if plan.backs:
        drawn["backs"] = [
            back_face(
                hung_back(plan, size), job.coil_mm / 2.0, plan.pitch_v / 2.0**size - plan.joint
            )
            for size in range(len(plan.backs))
        ]
    return drawn


# ------------------------------------------------- a part of the wall, layer by layer


def part_stack(plan: WallPlan) -> str | None:
    """Which way the layers lie on the wall as it hangs, for :func:`wall_part`:
    ``"u"`` where every tile's layers run up the wall (each stands on its
    left or right edge, so its layers follow one another across the wall),
    ``"v"`` where every tile's run across it, and None where the tiles stand
    different ways or at angles of their own."""

    return _stack_of(plan.tiles or (Tile("", 0, 0, (), plan.job.stand_on),))


def _stack_of(tiles: Sequence[Tile]) -> str | None:
    """:func:`part_stack` for these tiles."""

    ways = set()
    for tile in tiles:
        if tile.angle is None:
            ways.add("u" if tile.edge in ("left", "right") else "v")
            continue
        turn = tile.angle % 180.0
        if abs(turn - 90.0) < 1e-6:
            ways.add("u")
        elif min(turn, 180.0 - turn) < 1e-6:
            ways.add("v")
        else:
            return None
    return ways.pop() if len(ways) == 1 else None


def _part_box(
    plan: WallPlan,
    box: tuple[float, float, float, float],
    focus: tuple[float, float] | None,
    max_cells: int,
) -> tuple[float, float, float, float, int, int]:
    """Where a part of the wall is sampled: the first cell's left and bottom
    edges, the step across and up, and how many samples each way.

    The part asked for, kept on the wall, is grown to hold every tile it
    touches whole.  Where the layers all lie one way, the samples step one
    layer at a time across the layers and as finely along them as the
    samples allow, never coarser than a coil nor finer than half a layer;
    elsewhere one layer each way.  Half a layer apart instead, a way some
    tile's last layer would otherwise fall between two samples.  A part that
    cannot be held at a coil along the layers is cut down to whole tiles
    about ``focus``.  The samples sit as far from every tile's layer edges
    as they can, on each layer's middle when the tiles' layers are all in
    step.
    """

    job = plan.job
    layer = job.layer_mm
    left, bottom, right, top = box
    left, right = max(0.0, min(left, right)), min(plan.wall_w, max(left, right))
    bottom, top = max(0.0, min(bottom, top)), min(plan.wall_h, max(bottom, top))
    if right - left <= 1e-9 or top - bottom <= 1e-9:
        raise ValueError("That part is not on the wall.")
    tiles = wall_tiles(plan)
    touched = []
    for tile in tiles:
        t_left, t_bottom, width, height = tile.box
        if (
            t_left < right - 1e-9
            and t_left + width > left + 1e-9
            and t_bottom < top - 1e-9
            and t_bottom + height > bottom + 1e-9
        ):
            touched.append(tile)
    if touched:
        left = max(0.0, min(tile.box[0] for tile in touched))
        bottom = max(0.0, min(tile.box[1] for tile in touched))
        right = min(plan.wall_w, max(tile.box[0] + tile.box[2] for tile in touched))
        top = min(plan.wall_h, max(tile.box[1] + tile.box[3] for tile in touched))
    if focus is None:
        focus = ((left + right) / 2.0, (bottom + top) / 2.0)
    fx = min(max(float(focus[0]), left), right)
    fy = min(max(float(focus[1]), bottom), top)
    stack = part_stack(plan)
    grown = (left, bottom, right, top)

    def cut(pitch: dict[str, float]) -> tuple[float, float, float, float]:
        # The grown part, cut down about the focus when it holds more than
        # ``max_cells`` samples ``pitch`` apart across the layers each way
        # and a coil apart along them.
        g_left, g_bottom, g_right, g_top = grown
        coarse_u = pitch["u"] if stack in ("u", None) else job.coil_mm
        coarse_v = pitch["v"] if stack in ("v", None) else job.coil_mm

        def count(width: float, height: float) -> int:
            # One more each way for the first sample moved off the layers' edges.
            return (math.ceil(width / coarse_u) + 1) * (math.ceil(height / coarse_v) + 1)

        width, height = g_right - g_left, g_top - g_bottom
        if count(width, height) <= max_cells:
            return grown

        # Cut down to whole tiles, the nearest the focus first, as many as
        # the samples allow: the 3D view draws only a part's whole tiles from
        # it, and a part cut across every tile would hold none of a few big
        # ones.
        def apart(tile: Tile) -> tuple[float, float]:
            t_left, t_bottom, t_width, t_height = tile.box
            off_u = max(t_left - fx, 0.0, fx - t_left - t_width)
            off_v = max(t_bottom - fy, 0.0, fy - t_bottom - t_height)
            middle = math.hypot(t_left + t_width / 2.0 - fx, t_bottom + t_height / 2.0 - fy)
            return math.hypot(off_u, off_v), middle

        held: tuple[float, float, float, float] | None = None
        for tile in sorted(touched, key=apart):
            t_left, t_bottom, t_width, t_height = tile.box
            box = (t_left, t_bottom, t_left + t_width, t_bottom + t_height)
            if held is not None:
                box = (
                    min(held[0], box[0]),
                    min(held[1], box[1]),
                    max(held[2], box[2]),
                    max(held[3], box[3]),
                )
            box = (
                max(box[0], g_left),
                max(box[1], g_bottom),
                min(box[2], g_right),
                min(box[3], g_top),
            )
            if count(box[2] - box[0], box[3] - box[1]) <= max_cells:
                held = box
            elif held is None:
                # The tile looked at is too big for one ask alone: never a
                # smaller one further off in its place.
                break
        if held is not None:
            return held
        # A single tile too big for one ask: cut across it about the focus.
        shrink = math.sqrt(max_cells * coarse_u * coarse_v / (width * height))
        while shrink > 1e-6 and count(width * shrink, height * shrink) > max_cells:
            shrink *= 0.98
        width, height = width * shrink, height * shrink
        c_left = min(max(fx - width / 2.0, g_left), g_right - width)
        c_bottom = min(max(fy - height / 2.0, g_bottom), g_top - height)
        return c_left, c_bottom, c_left + width, c_bottom + height

    def runs(part: tuple[float, float, float, float]) -> list[tuple[str, float, int, int, float]]:
        # Each tile in the part whose layers run across the wall or up it:
        # which way they follow one another ("u" across, "v" up), where its
        # first layer starts that way, which way its layers go (1 or -1),
        # how many it prints and how tall it prints.  Tiles at angles of
        # their own are left out.  Every tile on the wall that the part
        # reaches counts, not only those the box asked for touched: grown to
        # hold those whole, a part of tiles of mixed sizes holds others too,
        # and its samples must miss none of their layers.
        from clayline.shaped_tiles import printed_rise, tile_to_print

        p_left, p_bottom, p_right, p_top = part
        found = []
        for tile in tiles:
            t_left, t_bottom, t_width, t_height = tile.box
            if not (
                t_left < p_right - 1e-9
                and t_left + t_width > p_left + 1e-9
                and t_bottom < p_top - 1e-9
                and t_bottom + t_height > p_bottom + 1e-9
            ):
                continue
            own = _stack_of((tile,))
            if own is None or (stack is not None and own != stack):
                continue
            rise = printed_rise(plan, tile)
            # Its rise at both ends of its box, the other way through its middle.
            if own == "u":
                low, high = t_left, t_left + t_width
                ends = (np.array([low, high]), np.full(2, t_bottom + t_height / 2.0))
            else:
                low, high = t_bottom, t_bottom + t_height
                ends = (np.full(2, t_left + t_width / 2.0), np.array([low, high]))
            _along, risen = tile_to_print(tile, *ends)
            way = 1 if float(risen[1]) >= float(risen[0]) else -1
            start = low - way * float(risen[0])
            found.append((own, start, way, print_layers(rise, layer), rise))
        return found

    def lined_up(start: float, anchors: list[float], pitch: float) -> float:
        # The first cell's edge at or below ``start`` whose samples, ``pitch``
        # apart, sit in the middle of the widest gap between the anchors.
        if not anchors:
            return start
        phases = sorted({round(anchor % pitch, 9) % pitch for anchor in anchors})
        gaps = [
            ((phases[(k + 1) % len(phases)] - phases[k]) % pitch or pitch, phases[k])
            for k in range(len(phases))
        ]
        gap, after = max(gaps)
        centre = (after + gap / 2.0) % pitch
        return start - (start + pitch / 2.0 - centre) % pitch

    def placed(
        part: tuple[float, float, float, float], pitch: dict[str, float]
    ) -> tuple[dict[str, float], set[str]]:
        # The first cell's left and bottom edges for samples ``pitch`` apart
        # across the layers, each way, and which ways leave some tile's last
        # layer with no sample.  Every tile's layers have their own edges,
        # and tiles of other sizes, or set a part of a layer apart, have them
        # out of step: the samples are lined up as far from all of them as
        # they can be, so none lies on the edge between two layers and every
        # whole layer has its own, on each layer's middle when the tiles are
        # in step.  A last layer laid over less than a whole layer of its
        # tile can still fall between two samples a layer apart.
        p_left, p_bottom, p_right, p_top = part
        found = runs(part)
        anchors: dict[str, list[float]] = {"u": [], "v": []}
        for own, start, way, _layers, rise in found:
            anchors[own] += [start, start + way * rise]
        first = {
            "u": lined_up(p_left, anchors["u"], pitch["u"]),
            "v": lined_up(p_bottom, anchors["v"], pitch["v"]),
        }
        short: set[str] = set()
        for own, start, way, layers, rise in found:
            if own in short or layers * layer <= rise + 1e-9:
                continue
            # The last layer, from the top plane below it to the tile's end.
            ends = sorted((start + way * (layers - 1) * layer, start + way * rise))
            low_end, high_end = (p_left, p_right) if own == "u" else (p_bottom, p_top)
            if ends[0] < low_end - 1e-9 or ends[1] > high_end + 1e-9:
                continue
            # The first sample past the layer's lower edge.
            index = math.ceil((ends[0] - first[own]) / pitch[own] - 0.5)
            sample = first[own] + (index + 0.5) * pitch[own]
            if not ends[0] + 1e-9 < sample < ends[1] - 1e-9:
                short.add(own)
        return first, short

    def holds_whole(box: tuple[float, float, float, float]) -> bool:
        return any(
            tile.box[0] >= box[0] - 1e-6
            and tile.box[0] + tile.box[2] <= box[2] + 1e-6
            and tile.box[1] >= box[1] - 1e-6
            and tile.box[1] + tile.box[3] <= box[3] + 1e-6
            for tile in tiles
        )

    # One sample to each printed layer; two, the way the layers follow one
    # another, where one to a layer would leave a tile's last layer, laid
    # over half a layer or more of tile, between two of them (tiles of one
    # size are set a joint apart, so neighbours' layers are often out of
    # step): half a layer apart, every layer of every tile has a sample of
    # its own.  A part that would then hold no tile whole, where one to a
    # layer holds one, keeps one to a layer: the 3D view draws only whole
    # tiles from a part (a tile over about 410 mm tall along the largest
    # bed, at a layer of 1.5 mm and a coil of 5 mm).
    pitch = {"u": layer, "v": layer}
    part = cut(pitch)
    first, short = placed(part, pitch)
    while short:
        finer = {way: step / 2.0 if way in short else step for way, step in pitch.items()}
        box = cut(finer)
        if not (holds_whole(box) or not holds_whole(part)):
            break
        pitch, part = finer, box
        first, short = placed(part, pitch)
        # Half a layer apart, every layer of half a layer or more has a sample.
        short = {way for way in short if pitch[way] >= layer}
    _left, _bottom, right, top = part
    left, bottom = first["u"], first["v"]
    width, height = right - left, top - bottom
    if stack == "u":
        step_u = pitch["u"]
        count_u = max(2, math.ceil(width / step_u - 1e-9))
        step_v = min(job.coil_mm, max(layer / 2.0, height / max(1, max_cells // count_u)))
        count_v = max(2, math.ceil(height / step_v - 1e-9))
    elif stack == "v":
        step_v = pitch["v"]
        count_v = max(2, math.ceil(height / step_v - 1e-9))
        step_u = min(job.coil_mm, max(layer / 2.0, width / max(1, max_cells // count_v)))
        count_u = max(2, math.ceil(width / step_u - 1e-9))
    else:
        step_u, step_v = pitch["u"], pitch["v"]
        count_u = max(2, math.ceil(width / step_u - 1e-9))
        count_v = max(2, math.ceil(height / step_v - 1e-9))
    return left, bottom, step_u, step_v, count_u, count_v


def _part_gaps(
    places: FloatArray, step: float, pitch: float, size: float, tiles: int, length: float
) -> np.ndarray:
    """:func:`_gaps` for samples ``step`` apart at ``places``, on the wall or past it."""

    _index, _local, on_clay = _on_tiles(places, pitch, size, tiles)
    gap = ~on_clay | (places < 0.0) | (places > length)
    width = pitch - size
    if width > 1e-9 and tiles > 1:
        middles = np.arange(tiles - 1) * pitch + size + width / 2.0
        cells = np.floor((middles - (places[0] - step / 2.0)) / step).astype(np.intp)
        gap[cells[(cells >= 0) & (cells < len(places))]] = True
    return gap


def print_layers(rise: float, layer: float) -> int:
    """How many layers a tile ``rise`` tall prints in: one to each plane below
    its top, and one more when half a layer or more of it is left above the
    last plane (clayline.slice_form), so 58.5 layers' worth prints 59."""

    planes = max(0, math.floor((rise - max(1e-12, abs(rise) * 1e-12) - layer) / layer) + 1)
    left = rise - planes * layer
    more = 1 if left >= 0.5 * layer - max(1e-9, abs(rise) * 1e-9) else 0
    return max(1, planes + more)


def print_levels(rise: float, layers: int, layer: float) -> tuple[FloatArray, FloatArray]:
    """Where a tile's print file cuts each of its ``layers`` through the tile,
    and the height it lays each at, up from the edge it stands on.

    Mesh Mode slices at every layer's top, so a layer shows the tile as it
    stands at its top; a last layer the planes below leave over, when half a
    layer or more of the tile is left above them, is laid one layer up but
    cut through the middle of what is left (clayline.slice_form).  The
    picture of the whole wall reads each layer at its middle instead, and a
    print file reads its Weaves and Images there too, half a layer below the
    height it lays the layer at.
    """

    printed = (np.arange(layers) + 1.0) * layer
    cut = printed.copy()
    planes = math.floor((rise - max(1e-12, abs(rise) * 1e-12) - layer) / layer) + 1
    if 1 <= planes < layers:
        cut[-1] = planes * layer + 0.5 * (rise - planes * layer)
    return cut, printed


def _part_look(
    plan: WallPlan, u: FloatArray, v: FloatArray, pattern: Any | None, hung: WallPlan | None
) -> FloatArray:
    """:func:`_look`'s surface at the places ``u`` across and ``v`` up a wall whose
    tiles stand on their left edges, each sample showing the one layer it lies
    in as its tile's print file lays it (:func:`print_levels`), never between
    two.  Only the tiles the samples fall on are worked out, each over every
    one of its layers, so the Skip layers, fades and plain starts and ends
    count from the tile's own first layer exactly as its print file does."""

    from clayline.wall_pattern import wall_field

    job = plan.job
    half = job.coil_mm / 2.0
    column, local_u, in_tile_u = _on_tiles(u, plan.pitch_u, plan.tile_w, job.columns)
    row, local_v, in_tile_v = _on_tiles(v, plan.pitch_v, plan.tile_h, job.rows)
    layers = print_layers(plan.tile_w, job.layer_mm)
    # Each layer as its print file has it: cut through the tile at its top,
    # and its pattern read at its coil's middle, as the print file reads it.
    cut, printed = print_levels(plan.tile_w, layers, job.layer_mm)
    levels = printed - 0.5 * job.layer_mm
    layer = np.clip(np.floor(local_u / job.layer_mm).astype(np.intp), 0, layers - 1)
    surface = np.zeros((len(v), len(u)), dtype=np.float64)
    wanted = np.unique(column[in_tile_u])
    if not len(wanted):
        return surface
    lefts = wanted * plan.pitch_u
    which = np.clip(np.searchsorted(wanted, column), 0, len(wanted) - 1)
    reach = _LEAN_MARGIN * job.lean_coils * job.coil_mm
    for band in (int(each) for each in np.unique(row[in_tile_v])):
        rows_here = np.flatnonzero((row == band) & in_tile_v)
        up, _designed, eased = _band(plan, band, lefts, cut, reach, preview=True)
        if pattern is not None:
            # Laid tile by tile as :func:`_look` and the print files lay them
            # (requested 2026-12-09): each tile's own pattern, and its pattern
            # cell where the wall repeats, for the tiles worked out here.
            cells: dict[str, Any] = {}
            if hung is None:
                if repeats_tile_by_tile(plan):
                    cell_lefts, cell_bottoms = row_cells(plan, band)
                    cells["cell_lefts"] = cell_lefts[wanted]
                    cells["cell_bottoms"] = cell_bottoms[wanted]
                handed = laid_row(
                    plan, [plan.tile_name(band, int(column)) for column in wanted], pattern, cells
                )
            else:
                if repeats_tile_by_tile(hung):
                    cells["cell_places"] = _hung_places(
                        hung, band, len(lefts), up, levels, cell=True, tiles=wanted
                    )
                handed = laid_row(
                    hung, hung_names(hung, band, len(lefts), tiles=wanted), pattern, cells
                )
            field = wall_field(
                pattern,
                up=up,
                surface=eased,
                levels=levels,
                lefts=lefts,
                bottom=plan.tile_bottom(band),
                layer_mm=job.layer_mm,
                wall_w=plan.wall_w if hung is None else hung.wall_w,
                wall_h=plan.wall_h if hung is None else hung.wall_h,
                places=(
                    None
                    if hung is None
                    else _hung_places(hung, band, len(lefts), up, levels, tiles=wanted)
                ),
                **handed,
            )
            eased = eased + field
        outside = _roll(eased, _ball(half, float(up[1] - up[0])), over=True)
        at = np.clip((local_v[rows_here] - up[0]) / (up[1] - up[0]), 0.0, len(up) - 1.0)
        lower = np.floor(at).astype(np.intp)
        upper = np.minimum(lower + 1, len(up) - 1)
        part = at - lower
        shown = outside[layer, which]
        strip = shown[:, lower] * (1.0 - part) + shown[:, upper] * part
        surface[rows_here] = np.where(in_tile_u[:, None], strip, 0.0).T
    return surface


def wall_part(
    plan: WallPlan,
    box: tuple[float, float, float, float],
    *,
    max_cells: int,
    pattern: Any | None = None,
    focus: tuple[float, float] | None = None,
) -> dict[str, Any]:
    """A part of the wall's face, one sample to each printed layer, for the
    views zoomed in close (requested 2026-12-09: Skip layers showed nothing on
    a wall four feet wide, whose whole grid is coarser than a layer).

    ``box`` is the part wanted, (left, bottom, right, top), and ``focus`` the
    place it is cut down about when it holds more than ``max_cells`` samples,
    both printed mm on the wall as it hangs.  The part is grown to hold every
    tile it touches whole (:func:`_part_box`).  Each sample shows the one layer
    of its tile it lies in, laid as that tile's print file lays it, so the
    layers Skip layers leaves plain, the fades and Start and End plain show
    as they print.

    Returns ``heights`` (printed mm out from the wall, row 0 at the bottom,
    0 in the gaps), ``joint`` (True for a sample in a gap), ``origin`` (the
    first cell's left and bottom edges), ``step`` (printed mm from one sample
    to the next across, then up; each sample at the middle of its cell) and
    ``inside``, the tiles (as :func:`wall_tiles` lists them) the part holds
    whole.
    """

    if plan.problems:
        raise ValueError(plan.problems[0])
    if max_cells < 64:
        raise ValueError("A part of a wall needs at least 64 samples.")
    left, bottom, step_u, step_v, count_u, count_v = _part_box(plan, box, focus, max_cells)
    u = left + (np.arange(count_u) + 0.5) * step_u
    v = bottom + (np.arange(count_v) + 0.5) * step_v
    job = plan.job
    if plan.tiles:
        from clayline.shaped_tiles import shaped_part, shaped_part_joints

        surface = shaped_part(plan, u, v, pattern)
        joint = shaped_part_joints(plan, u, v, step_u, step_v)
    else:
        edge = job.stand_on
        wide, tall = plan.wall_w, plan.wall_h
        if edge == "left":
            surface = _part_look(plan, u, v, pattern, None)
        else:
            # Worked out on the wall turned so the edge the tiles stand on is
            # the left one, then turned back, as :func:`wall_look` is.
            turned = print_frame(plan)
            if edge == "right":
                surface = _part_look(turned, wide - u[::-1], tall - v[::-1], pattern, plan)
                surface = surface[::-1, ::-1]
            elif edge == "bottom":
                surface = _part_look(turned, v, wide - u[::-1], pattern, plan)[::-1].T
            else:
                surface = _part_look(turned, tall - v[::-1], u, pattern, plan)[:, ::-1].T
        gap_u = _part_gaps(u, step_u, plan.pitch_u, plan.tile_w, job.columns, wide)
        gap_v = _part_gaps(v, step_v, plan.pitch_v, plan.tile_h, job.rows, tall)
        joint = gap_v[:, None] | gap_u[None, :]
    right, top = left + count_u * step_u, bottom + count_v * step_v
    inside = [
        index
        for index, tile in enumerate(wall_tiles(plan))
        if tile.box[0] >= left - 1e-6
        and tile.box[0] + tile.box[2] <= right + 1e-6
        and tile.box[1] >= bottom - 1e-6
        and tile.box[1] + tile.box[3] <= top + 1e-6
    ]
    return {
        "heights": np.where(joint, 0.0, np.ascontiguousarray(surface)),
        "joint": joint,
        "origin": (float(left), float(bottom)),
        "step": (float(step_u), float(step_v)),
        "inside": inside,
    }


def shaded(
    surface: FloatArray, cell: float | tuple[float, float], lines: FloatArray | None = None
) -> np.ndarray:
    """A lit picture of a surface (row 0 at the bottom), as 8-bit grey with the top row first.

    ``cell`` is the printed mm from one sample to the next, or (up, across)
    where the two differ.

    ``lines`` dims whole columns of it, for the layer lines, or whole rows
    when it is one column wide.
    """

    # A part of the wall laid one row to a layer has cells of its own size
    # each way (:func:`wall_part`): up, then across.
    rise_v, rise_u = (
        np.gradient(surface, *cell) if isinstance(cell, tuple) else np.gradient(surface, cell)
    )
    light = np.array([-0.45, 0.55, 0.70])
    light = light / np.linalg.norm(light)
    lit = (-rise_u * light[0] - rise_v * light[1] + light[2]) / np.sqrt(
        rise_u * rise_u + rise_v * rise_v + 1.0
    )
    span = float(surface.max() - surface.min()) or 1.0
    tone = 0.62 + 0.38 * (surface - surface.min()) / span
    grey = (np.clip(lit, 0.0, 1.0) * 0.82 + 0.18) * tone
    if lines is not None:
        # One value a column, or a column of one value a row.
        grey = grey * (lines if lines.ndim == 2 else lines[None, :])
    return np.clip(255.0 * grey, 0, 255).astype(np.uint8)[::-1]


def png_bytes(grey: np.ndarray) -> bytes:
    """An 8-bit grey picture as a PNG file."""

    height, width = grey.shape
    raw = np.concatenate((np.zeros((height, 1), dtype=np.uint8), grey), axis=1).tobytes()

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    head = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", head)
        + chunk(b"IDAT", zlib.compress(raw, 6))
        + chunk(b"IEND", b"")
    )
