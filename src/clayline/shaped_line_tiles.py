"""The one-line tile on every tile shape (requested 2026-12-07).

A one-line tile is one open line of clay on every layer, laid along the
tile's face, with a wire-off bracket at each end unless Brackets is off
(:func:`clayline.relief_tiles._line_sheet`).  On a rectangle or a level brick
every layer has the same chord, so one row of places along a layer serves
them all.  On a leaning brick, a triangle, a hexagon, a diamond or a fish
scale each level of the piece has its own chord through the outline
(:func:`clayline.shaped_tiles.build_piece`), so here each level's line runs
along its own chord, and each bracket stands at that level's own end: it
leans with the piece's side, stepping from layer to layer exactly as the
chord's end does.  The shapes already hold every side within Most a layer
may lean, so every bracket stands on the one below within it too.

Every chord a shape makes is at least four coils long: the flats a piece
stands on and its cut tips are held to that, and a chord between them is
never shorter (plan, section 1).  The brackets run back behind the face and
take nothing from the chord, so a one-line piece needs nothing more along
its layers than the same four coils a rectangle's one-line tile does.
"""

from __future__ import annotations

import numpy as np

from clayline import relief_tiles as rt

FloatArray = np.ndarray


def line_sheet(
    plan: rt.WallPlan, xs: FloatArray, front: FloatArray, levels: FloatArray
) -> tuple[FloatArray, np.ndarray]:
    """A one-line piece's mesh: the middle of its one coil, as an open sheet.

    ``xs`` are each level's places along its own chord and ``front`` the
    coil's middle there, both indexed [level, place]; ``levels`` are the
    levels' heights up the print.  Each layer runs from the far end of its
    chord to the near one, so the sheet faces out from the wall, as
    :func:`clayline.relief_tiles._line_sheet` lays a rectangle's.

    With brackets, the line turns at each end of its own chord and runs
    straight back to one plane behind the piece: the face's point nearest
    the wall, less as far as the Weaves and Images can press it in, less the
    bracket length.  Each bracket is a flat wall standing on that level's
    end, so from layer to layer it steps with the piece's side.  Answers the
    vertices, indexed [level, point, axis], and the triangles.
    """

    count, places = front.shape
    bracket = plan.bracket_printed
    ring = places + (2 if bracket is not None else 0)
    vertices = np.empty((count, ring, 3), dtype=np.float64)
    face = slice(1, -1) if bracket is not None else slice(None)
    vertices[:, face, 0] = xs[:, ::-1]
    vertices[:, face, 1] = front[:, ::-1]
    if bracket is not None:
        back = float(front.min()) - max(0.0, plan.job.swing_in_mm) - bracket
        vertices[:, 0, 0] = xs[:, -1]
        vertices[:, -1, 0] = xs[:, 0]
        vertices[:, 0, 1] = vertices[:, -1, 1] = back
    vertices[:, :, 2] = levels[:, None]

    here = np.arange(ring - 1)
    base = (np.arange(count - 1) * ring)[:, None]
    a = base + here
    b = base + here + 1
    c = base + ring + here + 1
    d = base + ring + here
    faces = np.concatenate(
        (np.stack((a, b, c), axis=2).reshape(-1, 3), np.stack((a, c, d), axis=2).reshape(-1, 3))
    ).astype(np.int64)
    return vertices, faces


def held_ends(line: FloatArray, along: FloatArray, low: FloatArray, high: FloatArray) -> FloatArray:
    """``line`` [level, tile, place] with each level held past its own chord at
    the values of its two ends.

    A shaped piece is read on one fixed row of places over its whole box, so
    a level whose chord is shorter than the box has places beyond its ends
    where no clay is laid.  Held at the ends' values, how far the line steps
    past the lean from one layer to the next is measured on the clay laid
    and nothing else, and a level that steps out past the one below is
    measured against that level's end.  A level whose chord covers every
    place, as every level of a rectangle or a level brick does, is left as
    it is.
    """

    out = line.copy()
    for level in range(line.shape[0]):
        before = along < low[level] - 1e-9
        after = along > high[level] + 1e-9
        if not (before.any() or after.any()):
            continue
        for tile in range(line.shape[1]):
            row = out[level, tile]
            start = np.interp(low[level], along, line[level, tile])
            end = np.interp(high[level], along, line[level, tile])
            row[before] = start
            row[after] = end
    return out


def chord_line_breaks(
    line: FloatArray, along: FloatArray, low: FloatArray, high: FloatArray, coil: float
) -> int:
    """:func:`clayline.relief_tiles._line_breaks` read at each level's own chord
    ends: on how many layers, at most on any one tile, the line starts more
    than a coil from where the layer below ended.

    Every odd layer starts at its chord's first end and every even one at
    its last, as a rectangle's do (:func:`line_sheet` lays them the same way).
    """

    if line.shape[0] < 2:
        return 0
    starts = np.empty(line.shape[:2])
    ends = np.empty(line.shape[:2])
    for level in range(line.shape[0]):
        for tile in range(line.shape[1]):
            starts[level, tile] = np.interp(low[level], along, line[level, tile])
            ends[level, tile] = np.interp(high[level], along, line[level, tile])
    odd = (np.arange(1, line.shape[0]) % 2 == 1)[:, None]
    step = np.where(odd, starts[1:] - starts[:-1], ends[1:] - ends[:-1])
    return int((np.abs(step) > coil).sum(axis=0).max())


__all__ = ["chord_line_breaks", "held_ends", "line_sheet"]
