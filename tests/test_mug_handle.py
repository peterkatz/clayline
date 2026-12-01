"""A mug with a handle slices (Pete's mug, 2026-12-01).

Two things stopped it.  The file held the handle twice: once as part of the
mug and once more as its own object lying on top, so the layers read a second
handle laid over the first.  And the handle's foot met the base through a neck
narrower than a coil, so the floor came apart at its first inset and the whole
job was refused.  Overlapping objects are now one piece of clay on a layer, and
a pinched floor fills each lobe on its own.
"""

from __future__ import annotations

import dataclasses
from itertools import pairwise
from pathlib import Path

import numpy as np
import pytest
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box

import clayline as cl
from clayline.mesh import load_mesh_form
from clayline.slice_form import slice_mesh_form
from clayline.weave_bottom import build_bottom_plan, takes_turns
from clayline.weave_fill import pinched_lobes, slice_fill_regions

BEAD = 3.5
LAYER = 1.05


def _mug_foot() -> Polygon:
    """A base with a handle's foot joined on through a 3 mm neck, under one coil."""

    disc = Point(0.0, 0.0).buffer(30.0, quad_segs=32)
    neck = box(29.0, -1.5, 34.0, 1.5)
    foot = Polygon([(33.0, -6.0), (45.0, 0.0), (33.0, 6.0)])
    return disc.union(neck).union(foot)


def _handle_copy() -> Polygon:
    """The handle's foot again, reaching into the base the way a joined handle does."""

    return box(24.0, -1.5, 34.0, 1.5).union(Polygon([(33.0, -6.0), (45.0, 0.0), (33.0, 6.0)]))


def _write_obj(path: Path, objects: list[tuple[str, Polygon]], height: float = 8.0) -> Path:
    """Each polygon stood straight up as its own OBJ object.

    Only the sides are ever cut (no layer lies on a cap), so each cap is a
    plain fan from its first corner.
    """

    lines: list[str] = []
    offset = 0
    for name, polygon in objects:
        ring = np.asarray(polygon.exterior.coords, dtype=np.float64)[:-1]
        count = len(ring)
        lines.append(f"o {name}")
        for z in (0.0, height):
            lines.extend(f"v {x:.9f} {y:.9f} {z:.9f}" for x, y in ring)
        for index in range(count):
            a = offset + index + 1
            b = offset + (index + 1) % count + 1
            lines.append(f"f {a} {b} {b + count}")
            lines.append(f"f {a} {b + count} {a + count}")
        for index in range(1, count - 1):
            lines.append(f"f {offset + 1} {offset + index + 2} {offset + index + 1}")
            top = offset + count
            lines.append(f"f {top + 1} {top + index + 1} {top + index + 2}")
        offset += 2 * count
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _slice(path: Path):
    form = load_mesh_form(path, scale=1.0)
    return form, slice_mesh_form(form, layer_height=LAYER, bead_width=BEAD, sample_spacing=1.0)


def test_a_handle_left_on_top_of_its_mug_prints_once(tmp_path: Path) -> None:
    path = _write_obj(tmp_path / "cup.obj", [("mug", _mug_foot()), ("handle", _handle_copy())])
    form, sliced = _slice(path)
    assert form.face_bodies is not None and set(form.face_bodies.tolist()) == {0, 1}
    for layer in sliced.layers:
        assert len(layer.rings) == 1
        ring = Polygon(layer.rings[0].points[:, :2])
        assert ring.is_valid
        assert abs(ring.area - _mug_foot().area) < 0.01 * _mug_foot().area
    # Cut together as before, the copy was a second outline on every layer.
    old = slice_mesh_form(
        dataclasses.replace(form, face_bodies=None),
        layer_height=LAYER,
        bead_width=BEAD,
        sample_spacing=1.0,
    )
    assert any(len(layer.rings) != 1 for layer in old.layers)


def test_objects_standing_apart_are_cut_exactly_as_before(tmp_path: Path) -> None:
    apart = Point(100.0, 0.0).buffer(20.0, quad_segs=24)
    path = _write_obj(tmp_path / "two.obj", [("a", _mug_foot()), ("b", apart)])
    form, sliced = _slice(path)
    assert form.face_bodies is not None
    old = slice_mesh_form(
        dataclasses.replace(form, face_bodies=None),
        layer_height=LAYER,
        bead_width=BEAD,
        sample_spacing=1.0,
    )
    assert sliced.id == old.id
    for new_layer, old_layer in zip(sliced.layers, old.layers, strict=True):
        assert len(new_layer.rings) == len(old_layer.rings) == 2
        for new_ring, old_ring in zip(new_layer.rings, old_layer.rings, strict=True):
            np.testing.assert_array_equal(new_ring.points, old_ring.points)


def test_a_one_object_file_has_no_object_numbers(tmp_path: Path) -> None:
    form, _sliced = _slice(_write_obj(tmp_path / "one.obj", [("mug", _mug_foot())]))
    assert form.face_bodies is None


def test_a_floor_pinched_at_a_handle_foot_fills_each_lobe(tmp_path: Path) -> None:
    _form, sliced = _slice(_write_obj(tmp_path / "foot.obj", [("mug", _mug_foot())]))
    region = slice_fill_regions(sliced, 0)[0].polygon
    lobes = pinched_lobes(region, first_inset=BEAD / 2.0, spacing=BEAD * 0.8)
    assert len(lobes) == 2
    assert abs(sum(lobe.area for lobe in lobes) - region.area) < 1e-6 * region.area
    assert lobes[0].area < lobes[1].area  # the foot, then the floor

    plan = build_bottom_plan(sliced, bottom_layers=2, overlap_fraction=0.2)
    for layer_index in range(2):
        strokes = [item for item in plan.strokes if item.spiral.bottom_layer_index == layer_index]
        assert [item.side_lobe for item in strokes] == [True, False]
        foot, floor = strokes
        assert foot.area is not None and floor.area is not None
        assert foot.area.area < floor.area.area
        for item in strokes:
            assert item.region.equals(slice_fill_regions(sliced, layer_index)[0].polygon)
            assert item.filled.buffer(1e-6).covers(LineString(item.spiral.points))
    assert not takes_turns(sliced, bottom_layers=2, bottom_alternate=False, overlap_fraction=0.2)


def test_a_round_floor_is_not_pinched() -> None:
    disc = Point(0.0, 0.0).buffer(30.0, quad_segs=32)
    assert pinched_lobes(disc, first_inset=BEAD / 2.0, spacing=BEAD * 0.8) == ()


def test_the_mug_with_its_handle_makes_a_print_file(tmp_path: Path) -> None:
    path = _write_obj(tmp_path / "cup.obj", [("mug", _mug_foot()), ("handle", _handle_copy())])
    sliced = cl.load_mesh(path, scale=1.0).slice(
        layer_height=LAYER, first_layer_height=LAYER, bead_width=BEAD, sample_spacing=1.0
    )
    result = sliced.modulate(bottom_layers=2, reproducible=True)
    written = result.write_gcode(tmp_path / "mug.gcode")
    assert written.stat().st_size > 0


# The floor and its wall as one line (Pete, 2026-12-01: the mug sliced, but
# its floor crossed itself with travels and supports were refused).  A
# chained wall starts at its ring's rightmost point, which on these mugs is
# the handle, out where no floor ring reaches.


def _stub_mug() -> Polygon:
    """A base with a sliver of handle on it, thinner than a coil, its tip the rightmost point."""

    disc = Point(0.0, 0.0).buffer(30.0, quad_segs=32)
    stub = Polygon([(29.0, -1.2), (40.0, 0.0), (29.0, 1.2)])
    return disc.union(stub)


def _layered(bottom_layers: int = 3) -> cl.Pattern:
    pattern = cl.preset_pattern("flat")
    return dataclasses.replace(
        pattern,
        settings=dataclasses.replace(pattern.settings, bottom_layers=bottom_layers, z_blend=False),
    )


def _one_line(
    tmp_path: Path, outline: Polygon, bottom_layers: int = 3, **modulate: object
) -> cl.WeaveResult:
    path = _write_obj(tmp_path / "piece.obj", [("mug", outline)])
    sliced = cl.load_mesh(path, scale=1.0).slice(
        layer_height=LAYER, first_layer_height=LAYER, bead_width=BEAD, sample_spacing=1.0
    )
    return sliced.modulate(_layered(bottom_layers), reproducible=True, **modulate)


def _lifts(result: cl.WeaveResult) -> int:
    return result.emission.gcode.count("kind=travel_lift")


def test_a_mug_floor_and_wall_are_one_line_with_the_seam_on_the_handle(tmp_path: Path) -> None:
    result = _one_line(tmp_path, _mug_foot())
    assert _lifts(result) == 0
    assert not [w for w in result.warnings if w.code.value == "bottom_unwelded_wall"]
    moves = [move for move in result.emission.stream.moves if move.kind.value == "print"]
    assert len({move.stroke_id for move in moves}) == 1
    # The piece is placed on the bed; its foot's tip is the rightmost point.
    tip = max(moves, key=lambda move: move.x)
    foot = affinity.translate(
        Polygon([(33.0, -6.0), (45.0, 0.0), (33.0, 6.0)]), tip.x - 45.0, tip.y
    )
    for layer_index in range(3):
        floor = [
            move
            for move in moves
            if move.layer_index == layer_index and (move.comment or "").startswith("bottom")
        ]
        assert floor, f"layer {layer_index + 1} has no floor"
        # The handle's foot is laid too, as its own ring off the wall.
        assert any(foot.contains(Point(m.x, m.y)) for m in floor)


def test_supports_build_on_a_mug_with_a_floor(tmp_path: Path) -> None:
    from clayline.support_models import RepeatedCurtainSettings, SupportSettings

    supports = SupportSettings(
        enabled=True,
        repeated_curtains=RepeatedCurtainSettings(enabled=True, count=1, distribution="angular"),
    )
    result = _one_line(tmp_path, _mug_foot(), support_settings=supports)
    assert _lifts(result) == 0


def test_one_floor_layer_reaches_a_seam_at_the_tip_of_a_thin_stub(tmp_path: Path) -> None:
    # One bottom layer takes turns: the floor from its middle out, then the
    # wall, which starts at the stub's tip where no ring reaches.
    result = _one_line(tmp_path, _stub_mug(), bottom_layers=1)
    assert _lifts(result) == 0
    assert not [w for w in result.warnings if w.code.value == "bottom_unwelded_wall"]


def test_a_floor_whose_rings_end_in_a_sliver_still_goes_in_and_comes_back_out() -> None:
    from clayline.weave_bottom import _evened_overlap
    from clayline.weave_fill import FillError, fill_region

    disc = Point(0.0, 0.0).buffer(30.0, quad_segs=64)  # rings end 0.25 mm from the middle
    seat = (30.0, 0.0)
    try:
        fill_region(
            disc,
            fill_kind="spiral",
            first_inset=BEAD / 2.0,
            spacing=BEAD * 0.8,
            island_index=0,
            start_near=seat,
            returning=True,
            cover=BEAD / 2.0,
        )
        raise AssertionError("the plain spacing should leave the middle unclosed")
    except FillError:
        pass
    evened = _evened_overlap(disc, bead_width=BEAD, overlap_fraction=0.2)
    assert evened is not None and 0.2 < evened <= 1.0 - 0.9 * 0.8
    (points,) = fill_region(
        disc,
        fill_kind="spiral",
        first_inset=BEAD / 2.0,
        spacing=BEAD * (1.0 - evened),
        island_index=0,
        start_near=seat,
        returning=True,
        cover=BEAD / 2.0,
    )
    assert LineString(points).is_simple


def test_one_ring_laid_off_the_wall_opens_beside_it_and_never_crosses_itself() -> None:
    from clayline.weave_fill import one_ring_from_the_wall

    sliver = box(0.0, 0.0, 14.0, 7.0)  # room for one 3.5 mm ring only
    seat = (7.0, 7.0)
    points = one_ring_from_the_wall(
        sliver,
        first_inset=BEAD / 2.0,
        spacing=BEAD * 0.8,
        island_index=0,
        tolerance=None,
        seat=seat,
        onward=(10.0, 7.0),
        wall=np.asarray(sliver.exterior.coords),
    )
    line = LineString(points)
    assert line.is_simple
    assert sliver.covers(line)
    start, end = Point(points[0]), Point(points[-1])
    assert start.distance(Point(seat)) <= BEAD / 2.0 + 1e-6
    assert 0.5 < start.distance(end) <= 2.0 * BEAD * 0.8 + 1e-6  # left open, not closed
    for step in (LineString((seat, points[0])), LineString((points[-1], seat))):
        met = step.intersection(line)
        assert met.geom_type in ("Point", "MultiPoint")


def test_a_vase_mode_mug_floor_is_one_line_and_its_turns_still_climb(tmp_path: Path) -> None:
    # Pete asked for Vase mode too (2026-12-01).  Each bottom turn is held at
    # its floor's height up to the last place a piece of floor is laid off it,
    # then makes its whole climb over the rest of its lap.
    path = _write_obj(tmp_path / "piece.obj", [("mug", _mug_foot())])
    sliced = cl.load_mesh(path, scale=1.0).slice(
        layer_height=LAYER, first_layer_height=LAYER, bead_width=BEAD, sample_spacing=1.0
    )
    pattern = _layered()
    pattern = dataclasses.replace(
        pattern, settings=dataclasses.replace(pattern.settings, z_blend=True)
    )
    result = sliced.modulate(pattern, reproducible=True)
    assert _lifts(result) == 0
    assert not [w for w in result.warnings if w.code.value == "bottom_unwelded_wall"]
    walls = [
        move
        for move in result.emission.stream.moves
        if move.kind.value == "print" and "wall" in (move.comment or "")
    ]
    heights = [move.z for move in walls]
    assert all(b >= a - 1e-9 for a, b in pairwise(heights))
    for layer_index in range(3):
        turn = [move.z for move in walls if move.layer_index == layer_index]
        assert turn[0] == pytest.approx(sliced.layers[layer_index].z)
        assert max(turn) > turn[0] + 0.5 * LAYER
