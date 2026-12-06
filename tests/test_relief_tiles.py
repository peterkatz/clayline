"""The tile maker behind Tessellations keeps the promises its docstrings make.

A relief goes in and a wall of tiles comes out, each tile a mesh the potter
prints standing on its left edge in Mesh Mode.  These tests guard the reading
(which way is up, nothing mirrored), the plan in printed millimetres, the tile
names, each tile as a closed shape drawn half a coil inside its clay, the lean
rule, the back, the seams between neighbours, and the files written for a wall.
Every relief is small and made here.
"""

from __future__ import annotations

import io
import re
import struct

import numpy as np
import pytest
import shapely
import trimesh

from clayline import relief_tiles as rt
from clayline.weave_api import load_mesh

COIL = 5.0
HALF = COIL / 2.0
LAYER = 1.5


def _relief(heights, *, aspect: float | None = None, depth_per_width: float = 0.05, name="wall"):
    heights = np.asarray(heights, dtype=np.float64)
    if aspect is None:
        aspect = heights.shape[0] / heights.shape[1]
    return rt.Relief(
        heights=heights,
        aspect=aspect,
        depth_per_width=depth_per_width,
        source="test",
        name=name,
    )


def _job(**changes) -> rt.TileJob:
    values = {"wall_width_mm": 200.0, "columns": 2, "rows": 2, "design": "flat"}
    values.update(changes)
    return rt.TileJob(**values)


def _box(x0, x1, y0, y1, z0, z1) -> list:
    """The twelve triangles of a box, wound outward."""

    p = [(x, y, z) for z in (z0, z1) for y in (y0, y1) for x in (x0, x1)]
    quads = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    out = []
    for a, b, c, d in quads:
        out += [(p[a], p[b], p[c]), (p[a], p[c], p[d])]
    return out


def _write_obj(path, triangles) -> None:
    lines = [f"v {x:.6f} {y:.6f} {z:.6f}" for triangle in triangles for x, y, z in triangle]
    lines += [f"f {3 * k + 1} {3 * k + 2} {3 * k + 3}" for k in range(len(triangles))]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_stl(path, triangles) -> None:
    corners = np.asarray(triangles, dtype=np.float32)
    records = np.zeros(len(corners), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    records["v"] = corners
    path.write_bytes(b" " * 80 + struct.pack("<I", len(corners)) + records.tobytes())


def _slab_with_block() -> list:
    """A 100 x 60 slab 4 deep, flat back at Z 0, a block 3 high near its top right."""

    return _box(0, 100, 0, 60, 0, 4) + _box(70, 90, 40, 55, 4, 7)


def _turned(triangles, order) -> list:
    """The same model with its axes renamed; ``order`` maps each new axis to (old axis, sign)."""

    return [
        tuple(tuple(sign * point[axis] for axis, sign in order) for point in triangle)
        for triangle in triangles
    ]


def _where_high(heights) -> tuple[float, float]:
    """Where the highest part sits: (fraction up the wall, fraction across), from bottom left."""

    heights = np.asarray(heights)
    rows, columns = np.nonzero(heights >= heights.max() - 1e-6)
    return (rows.mean() + 0.5) / heights.shape[0], (columns.mean() + 0.5) / heights.shape[1]


def _levels(plan, tile) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The tile's front by level: Z of each level, X up the tile (rising), Y out."""

    count = len(np.unique(tile.vertices[:, 2]))
    rings = tile.vertices.reshape(count, -1, 3)
    front = rings[:, len(plan.back) :, :][:, ::-1, :]
    return rings[:, 0, 2], front[0, :, 0], front[:, :, 1]


def _png_size(data: bytes) -> tuple[int, int]:
    width, height = struct.unpack(">II", data[16:24])
    return width, height


# ------------------------------------------------------------------ reading


def test_a_picture_reads_light_as_high_with_its_top_row_at_the_top_of_the_wall() -> None:
    grey = np.tile(np.linspace(0, 200, 10).astype(np.uint8), (6, 1))
    grey[0, -1] = 255  # the picture's top right corner

    relief = rt.relief_from_image(rt.png_bytes(grey), name="corner")

    heights = np.asarray(relief.heights)
    assert heights.shape == (6, 10)
    assert relief.aspect == pytest.approx(0.6)
    assert relief.depth_per_width is None
    # Row 0 is the bottom of the wall, so the light corner is the last row.
    assert heights[-1, -1] == pytest.approx(1.0)
    assert heights[0, -1] < 1.0
    assert heights[:, 0].max() == pytest.approx(0.0)
    # Darker to the left, lighter to the right.
    assert np.all(np.diff(heights[0]) > 0.0)


def test_a_model_reads_its_block_at_the_matching_corner_whichever_way_it_lies(tmp_path) -> None:
    slab = _slab_with_block()
    lying = {
        "facing up": (slab, ".obj"),
        "facing up, as STL": (slab, ".stl"),
        # Thinnest along Y, the relief toward +Y: the viewer's right is -X.
        "facing +Y": (_turned(slab, ((0, -1.0), (2, 1.0), (1, 1.0))), ".obj"),
        # Thinnest along X, the relief toward +X: the viewer's right is +Y.
        "facing +X": (_turned(slab, ((2, 1.0), (0, 1.0), (1, 1.0))), ".obj"),
    }
    for index, (label, (triangles, suffix)) in enumerate(lying.items()):
        path = tmp_path / f"slab-{index}{suffix}"
        if suffix == ".obj":
            _write_obj(path, triangles)
        else:
            _write_stl(path, triangles)

        relief = rt.relief_from_mesh(path)

        up, across = _where_high(relief.heights)
        assert up == pytest.approx(47.5 / 60.0, abs=0.04), label
        assert across == pytest.approx(80.0 / 100.0, abs=0.04), label
        assert relief.aspect == pytest.approx(0.6, abs=0.01), label
        # The lowest height read is the slab's face, so the depth is the block's rise.
        assert relief.depth_per_width == pytest.approx(3.0 / 100.0, abs=1e-6), label
        assert relief.facts["flat_back"] is True, label
        assert np.asarray(relief.heights).min() == pytest.approx(0.0)
        assert np.asarray(relief.heights).max() == pytest.approx(1.0)


def test_quarter_turns_go_to_the_left_as_the_viewer_sees_them(tmp_path) -> None:
    path = tmp_path / "slab.obj"
    _write_obj(path, _slab_with_block())
    up, across = 47.5 / 60.0, 0.8
    expected = {
        0: ((up, across), 0.6),
        1: ((across, 1.0 - up), 100.0 / 60.0),  # top right goes to top left
        2: ((1.0 - up, 1.0 - across), 0.6),
        3: ((1.0 - across, up), 100.0 / 60.0),
    }
    for turns, (place, aspect) in expected.items():
        relief = rt.relief_from_mesh(path, turns=turns)

        assert _where_high(relief.heights) == pytest.approx(place, abs=0.04), turns
        assert relief.aspect == pytest.approx(aspect, abs=0.02), turns
    assert _where_high(rt.relief_from_mesh(path, turns=5).heights) == pytest.approx(
        expected[1][0], abs=0.04
    )


def test_flip_reads_the_back_as_seen_from_behind_never_mirrored(tmp_path) -> None:
    # The slab's bottom right corner is cut away, so its outline shows from either side.
    plate = _box(0, 100, 20, 60, 0, 4) + _box(0, 75, 0, 20, 0, 4)
    notched = plate + _box(70, 90, 40, 55, 4, 7)
    lying = {
        "facing up": notched,
        "facing +Y": _turned(notched, ((0, -1.0), (2, 1.0), (1, 1.0))),
        "facing +X": _turned(notched, ((2, 1.0), (0, 1.0), (1, 1.0))),
    }
    for index, (label, triangles) in enumerate(lying.items()):
        path = tmp_path / f"notched-{index}.obj"
        _write_obj(path, triangles)

        front = np.asarray(rt.relief_from_mesh(path).heights)
        back = np.asarray(rt.relief_from_mesh(path, flip=True).heights)

        rows, columns = front.shape
        low, high = slice(0, rows // 4), slice(rows - rows // 4, rows)
        left, right = slice(0, columns // 6), slice(columns - columns // 6, columns)
        # From the front: the cut corner is bare wall at the bottom right.
        assert front[low, right].max() == pytest.approx(0.0), label
        assert front[low, left].min() > 0.0, label
        assert _where_high(front) == pytest.approx((47.5 / 60.0, 0.8), abs=0.04), label
        # From behind: the same corner is at the bottom left, the top stays the
        # top, and the flat back is all one height.
        assert back.shape == front.shape, label
        assert back[low, left].max() == pytest.approx(0.0), label
        assert back[low, right].min() == pytest.approx(1.0), label
        assert back[high, :].min() == pytest.approx(1.0), label


def test_a_model_with_no_thickness_is_refused_in_a_plain_sentence(tmp_path) -> None:
    path = tmp_path / "sheet.obj"
    _write_obj(
        path, [((0, 0, 0), (100, 0, 0), (100, 60, 0)), ((0, 0, 0), (100, 60, 0), (0, 60, 0))]
    )

    with pytest.raises(ValueError) as refused:
        rt.relief_from_mesh(path)

    message = str(refused.value)
    assert message[0].isupper() and message.endswith(".")
    assert str(tmp_path) not in message


def test_a_model_with_no_face_is_refused_in_a_plain_sentence(tmp_path) -> None:
    path = tmp_path / "edge.obj"
    _write_obj(path, [((0, 0, 0), (100, 0, 0), (50, 0, 0))])

    with pytest.raises(ValueError, match="no face to read a relief from"):
        rt.relief_from_mesh(path)


def test_a_narrow_bar_on_a_model_of_large_faces_is_read(tmp_path) -> None:
    # Review 2026-12-06: a model drawn with a few large faces was read on about
    # 4,000 heights, and a bar that fell between them left the model "flat".
    path = tmp_path / "bar.obj"
    _write_obj(path, _box(0, 300, 0, 200, 0, 10) + _box(148.5, 151.5, 0, 200, 10, 15))

    relief = rt.relief_from_mesh(path)

    heights = np.asarray(relief.heights)
    assert heights.size >= 0.9 * rt.LEAST_FIELD_CELLS
    high = heights >= 0.5
    # The bar runs the wall's full height, 3 mm of its 300 mm width, at its middle.
    assert high.all(axis=0).any()
    assert high.mean() == pytest.approx(3.0 / 300.0, abs=0.002)
    columns = np.flatnonzero(high.any(axis=0))
    assert (columns.mean() + 0.5) / heights.shape[1] == pytest.approx(0.5, abs=0.005)
    assert relief.depth_per_width == pytest.approx(5.0 / 300.0, abs=1e-6)
    # A caller's own smaller limit still holds.
    small = rt.relief_from_mesh(path, max_cells=10_000)
    assert np.asarray(small.heights).size <= 11_000


def test_a_flat_backed_model_that_is_not_a_rectangle_has_a_flat_back(tmp_path) -> None:
    # Review 2026-12-06: the flat side was held against the model's bounding
    # rectangle, so an L-shaped plaque was told it had no flat back.
    path = tmp_path / "ell.obj"
    _write_obj(
        path,
        _box(0, 100, 0, 20, 0, 4) + _box(0, 20, 20, 100, 0, 4) + _box(5, 15, 5, 15, 4, 7),
    )

    relief = rt.relief_from_mesh(path)

    assert relief.facts["flat_back"] is True
    assert relief.facts["covered"] == pytest.approx(0.36, abs=0.01)
    assert "flat_area" not in relief.facts


def test_a_picture_one_pixel_high_is_refused_and_never_spins(monkeypatch) -> None:
    # Review 2026-12-06: a picture one pixel high with more pixels than the
    # reader keeps cannot be halved, and the reader went round for ever.
    monkeypatch.setattr(rt, "MAX_FIELD_CELLS", 16)
    strip = np.arange(64, dtype=np.uint8)[None, :]
    with pytest.raises(ValueError, match="too narrow"):
        rt.relief_from_image(rt.png_bytes(strip), name="strip")
    # An ordinary picture over the limit is averaged down as before.
    wide = rt.relief_from_image(rt.png_bytes(np.tile(np.arange(64, dtype=np.uint8), (8, 1))))
    assert np.asarray(wide.heights).size <= 16


def test_reading_a_picture_as_a_relief_leaves_mesh_modes_pictures_on_their_shelf() -> None:
    # Review 2026-12-06: Mesh Mode keeps the last twelve pictures it decoded;
    # a relief is read once and must not push one of them off.
    from clayline.image_relief import _source_data

    before = _source_data.cache_info()
    rt.relief_from_image(rt.png_bytes(np.arange(48, dtype=np.uint8).reshape(6, 8)), name="grey")
    after = _source_data.cache_info()
    assert (after.currsize, after.misses) == (before.currsize, before.misses)


def test_file_names_keep_their_accents_and_stay_short_enough_to_open() -> None:
    # Review 2026-12-06.  An accent that arrives as a mark of its own stays on its letter.
    assert rt._file_stem("Blüte") == "Blüte"
    assert rt._file_stem("  My wall, v2  ") == "My-wall-v2"
    assert rt._file_stem("...") == "wall"
    # Mesh Mode opens a file whose name is at most 120 bytes long.  The longest
    # name made from a relief's is its tile's print file on a wall of 100 rows.
    for name in ("壁" * 80, "ж" * 90, "wall " * 40):
        stem = rt._file_stem(name)
        assert stem and not stem.endswith("-")
        assert len(f"{stem}-r001c001.gcode".encode()) <= 120, name
        # Cut on a whole letter, so the name still reads.
        assert stem == stem.encode("utf-8").decode("utf-8")
        assert len(stem.encode("utf-8")) > 90, name


# ------------------------------------------------------------------ planning


def test_printed_sizes_are_fired_sizes_grown_by_the_shrinkage() -> None:
    relief = _relief(np.zeros((20, 20)))
    for shrinkage, grow in ((0.0, 1.0), (20.0, 1.25)):
        plan = rt.plan_wall(relief, _job(shrinkage_percent=shrinkage))

        assert plan.ok, plan.problems
        assert plan.grow == pytest.approx(grow)
        assert plan.wall_w == pytest.approx(200.0 * grow)
        assert plan.wall_h == pytest.approx(200.0 * grow)
        assert plan.joint == pytest.approx(3.0 * grow)
        # Two tiles and the one gap between them make the wall, edge to edge.
        assert plan.pitch_u == pytest.approx(101.5 * grow)
        assert plan.tile_w == pytest.approx(98.5 * grow)
        assert plan.tile_h == pytest.approx(98.5 * grow)
        assert 2 * plan.tile_w + plan.joint == pytest.approx(plan.wall_w)
        assert plan.tile_left(0) == 0.0 and plan.tile_bottom(0) == 0.0
        assert plan.tile_left(1) + plan.tile_w == pytest.approx(plan.wall_w)
        assert plan.tile_bottom(1) + plan.tile_h == pytest.approx(plan.wall_h)
        assert plan.relief_depth == pytest.approx(0.05 * 200.0 * grow)
        assert plan.fired(plan.tile_w) == pytest.approx(98.5)


def test_a_fired_size_reads_the_same_whatever_shrinkage_is_typed() -> None:
    # A tile exactly 123.5 mm wide: grown for the kiln and shrunk back it came
    # out a hair under, and the panel read 124 with no shrinkage and 123 with 10%.
    relief = _relief(np.zeros((30, 50)), depth_per_width=0.0)
    for shrinkage in (0.0, 5.0, 10.0, 12.5, 13.0, 17.0):
        plan = rt.plan_wall(
            relief, _job(wall_width_mm=250.0, columns=2, rows=3, shrinkage_percent=shrinkage)
        )
        assert plan.ok, plan.problems
        facts = rt.wall_facts(plan)
        assert facts["tile_fired"] == [123.5, 48.0], shrinkage
        assert facts["wall_fired"] == [250.0, 150.0], shrinkage


def test_the_walls_size_is_the_clays_own_edge_to_edge() -> None:
    # Review 2026-12-06: the size given ran half a gap past the clay on every
    # side, so a wall of one tile typed 300 wide made a 297 mm tile.
    relief = _relief(np.zeros((20, 30)), depth_per_width=0.0)
    one = rt.plan_wall(relief, _job(wall_width_mm=300.0, columns=1, rows=1))
    assert one.ok, one.problems
    assert one.tile_w == pytest.approx(300.0) and one.tile_h == pytest.approx(200.0)
    assert rt.wall_facts(one)["tile_fired"] == pytest.approx([300.0, 200.0])

    # The picture shows clay at both outer edges and nothing in the gap between.
    two = rt.plan_wall(relief, _job(wall_width_mm=300.0, columns=2, rows=1, joint_mm=10.0))
    surface = rt.wall_look(two)["surface"]
    middle = surface[surface.shape[0] // 2]
    assert middle[0] > 0.0 and middle[-1] > 0.0
    assert middle[len(middle) // 2] == 0.0
    assert surface[0].max() > 0.0 and surface[-1].max() > 0.0


def test_a_wanted_tile_size_gives_the_nearest_whole_grid() -> None:
    assert rt.grid_for_tile_size(1000.0, 500.0, 240.0, 260.0) == (4, 2)
    assert rt.grid_for_tile_size(100.0, 100.0, 400.0, 400.0) == (1, 1)
    # Four tiles of 97 with three 4 mm gaps between them are 400 across.
    assert rt.grid_for_tile_size(400.0, 198.0, 97.0, 97.0, 4.0) == (4, 2)
    for sizes in ((0.0, 500.0, 240.0, 260.0), (1000.0, 500.0, -1.0, 260.0)):
        with pytest.raises(ValueError):
            rt.grid_for_tile_size(*sizes)
    with pytest.raises(ValueError):
        rt.grid_for_tile_size(400.0, 200.0, 97.0, 97.0, -1.0)


def test_cleat_rows_too_short_for_the_rail_name_the_height_needed() -> None:
    relief = _relief(np.zeros((20, 20)))
    plan = rt.plan_wall(relief, _job(design="cleat", rows=4, shrinkage_percent=20.0))

    # Rail 38 + clearance 2 + groove (19 + 2), and two and a half coils above,
    # grown by 1.25 then given back fired: 71 mm.  These rows are
    # (200 + 3) / 4 - 3 = 47.75 mm, told rounded down so it never reads as enough.
    assert not plan.ok
    assert any(
        "at least 71 mm tall" in problem and "these are 47.5 mm" in problem
        for problem in plan.problems
    )

    # The height the sentence names is one that is taken (review 2026-12-06).
    exact = rt.plan_wall(
        _relief(np.zeros((20, 20)), aspect=71.0 / 200.0),
        _job(design="cleat", rows=1, shrinkage_percent=20.0),
    )
    assert exact.ok, exact.problems


def test_a_rail_must_be_thicker_than_the_hook_it_carries() -> None:
    # Review 2026-12-06: the room left around the rail was counted as rail, so
    # a rail no thicker than the hook's tip passed and the tile hung on nothing.
    relief = _relief(np.zeros((20, 20)))

    def problems(**changes) -> tuple[str, ...]:
        return rt.plan_wall(relief, _job(design="cleat", rows=1, **changes)).problems

    thin = problems(coil_mm=4.0, rail_thickness_mm=8.0)
    assert any("a rail at least 10 mm thick" in problem for problem in thin), thin
    assert not problems(coil_mm=4.0, rail_thickness_mm=10.0)
    # More room around the rail does not make up for a thin one.
    roomy = problems(rail_thickness_mm=9.5, rail_clearance_mm=3.0)
    assert any("a rail at least 12.5 mm thick" in problem for problem in roomy), roomy
    # The thickness named is one that is taken, shrinkage and all.
    assert not problems(rail_thickness_mm=12.5)
    shrunk = problems(rail_thickness_mm=10.0, shrinkage_percent=12.0)
    assert any("a rail at least 11 mm thick" in problem for problem in shrunk), shrunk
    assert not problems(rail_thickness_mm=11.0, shrinkage_percent=12.0)


def test_a_tile_bigger_than_the_printer_is_a_problem() -> None:
    tall = rt.plan_wall(
        _relief(np.zeros((10, 50)), aspect=0.2, depth_per_width=0.0),
        _job(wall_width_mm=1500.0, rows=1),
    )
    assert any("710 mm" in problem for problem in tall.problems), tall.problems

    long = rt.plan_wall(_relief(np.zeros((20, 20)), depth_per_width=0.0), _job(wall_width_mm=900.0))
    assert any("381 mm" in problem for problem in long.problems), long.problems


def test_nonsense_is_refused() -> None:
    relief = _relief(np.zeros((20, 20)))
    for changes in (
        {"columns": 0},
        {"rows": 0},
        {"joint_mm": -1.0},
        {"wall_width_mm": 0.0},
        {"wall_width_mm": float("nan")},
        {"shrinkage_percent": 60.0},
        {"shrinkage_percent": -1.0},
        {"coil_mm": 0.0},
        {"layer_mm": 0.0},
        {"lean_coils": 0.0},
        {"design": "round"},
    ):
        with pytest.raises(ValueError):
            rt.plan_wall(relief, _job(**changes))


# ------------------------------------------------------------------ names and places


def test_the_raised_top_right_lands_on_the_last_row_and_column_named_for_it() -> None:
    heights = np.zeros((40, 60))
    heights[30:, 45:] = 1.0
    plan = rt.plan_wall(_relief(heights), _job(wall_width_mm=300.0, columns=3, rows=2))
    assert plan.ok, plan.problems

    depth = {}
    for row in range(2):
        for column in range(3):
            tile = rt.build_tile(plan, row, column)
            assert tile.name == f"r{row + 1:02d}c{column + 1:02d}"
            depth[tile.name] = float(tile.vertices[:, 1].max())

    assert max(depth, key=depth.get) == "r02c03"
    assert depth["r02c03"] > max(value for name, value in depth.items() if name != "r02c03") + 5.0


def test_names_carry_as_many_digits_as_the_larger_count_needs() -> None:
    small = rt.plan_wall(_relief(np.zeros((20, 20))), _job())
    assert small.tile_name(0, 0) == "r01c01"
    assert small.tile_name(1, 1) == "r02c02"

    wide = rt.plan_wall(
        _relief(np.zeros((10, 100)), aspect=0.1), _job(wall_width_mm=1000.0, columns=100, rows=1)
    )
    assert wide.tile_name(0, 0) == "r001c001"
    assert wide.tile_name(0, 99) == "r001c100"


# ------------------------------------------------------------------ one tile


def test_a_tile_is_one_closed_shape_half_a_coil_inside_its_clay() -> None:
    heights = np.add.outer(np.linspace(0, 1, 20) ** 2, np.linspace(0, 1, 20)) / 2.0
    for design in ("flat", "cleat"):
        plan = rt.plan_wall(_relief(heights), _job(design=design, shrinkage_percent=20.0))
        assert plan.ok, plan.problems
        tile = rt.build_tile(plan, 1, 0)
        v, f = tile.vertices, tile.faces

        directed = {}
        for a, b, c in f.tolist():
            for edge in ((a, b), (b, c), (c, a)):
                directed[edge] = directed.get(edge, 0) + 1
        assert set(directed.values()) == {1}, design
        assert all((b, a) in directed for a, b in directed), design

        corners = v[f]
        volume = np.einsum("ij,ij->i", corners[:, 0], np.cross(corners[:, 1], corners[:, 2])).sum()
        assert volume / 6.0 > 0.0, design

        assert v[:, 0].min() == pytest.approx(HALF)
        assert v[:, 0].max() == pytest.approx(plan.tile_h - HALF)
        assert v[:, 0].max() - v[:, 0].min() == pytest.approx(plan.tile_h - COIL)
        assert v[:, 2].min() == pytest.approx(0.0)
        assert v[:, 2].max() == pytest.approx(plan.tile_w)
        assert v[:, 1].min() == pytest.approx(HALF)


def test_both_ends_of_a_tile_are_flat_and_cover_its_whole_outline() -> None:
    plan = rt.plan_wall(_relief(np.zeros((20, 20))), _job(design="cleat"))
    tile = rt.build_tile(plan, 0, 0)
    v, f = tile.vertices, tile.faces
    count = len(np.unique(v[:, 2]))
    rings = v.reshape(count, -1, 3)
    for level, z in ((0, 0.0), (-1, plan.tile_w)):
        at = np.all(np.isclose(v[f][:, :, 2], z), axis=1)
        corners = v[f[at]]
        a = corners[:, 1, :2] - corners[:, 0, :2]
        b = corners[:, 2, :2] - corners[:, 0, :2]
        area = 0.5 * np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum()
        assert area == pytest.approx(shapely.Polygon(rings[level, :, :2]).area, rel=1e-9)
        assert np.allclose(rings[level, :, 2], z)


def test_a_tile_reads_back_whole_from_its_obj_and_its_stl() -> None:
    plan = rt.plan_wall(_relief(np.eye(20)), _job(design="cleat"))
    tile = rt.build_tile(plan, 0, 1)
    low, high = tile.vertices.min(axis=0), tile.vertices.max(axis=0)

    obj = io.StringIO(rt.obj_text(tile, title="a test"))
    stl = io.BytesIO(rt.stl_bytes(tile, title="a test"))
    from_obj = trimesh.load(obj, file_type="obj", force="mesh")
    from_stl = trimesh.load(stl, file_type="stl", force="mesh")

    for mesh in (from_obj, from_stl):
        assert mesh.is_watertight
        assert mesh.is_winding_consistent
        assert mesh.volume > 0.0
        assert np.allclose(mesh.bounds, [low, high], atol=1e-3)
    assert from_obj.volume == pytest.approx(from_stl.volume, rel=1e-4)


# ------------------------------------------------------------------ the lean rule


def test_no_layer_steps_further_sideways_than_the_lean_allows() -> None:
    # A raised band with sheer sides, running up the wall: the front changes
    # only from layer to layer, so the step sideways is the change in depth at
    # one place.  The band steps out over the air and back over the hollow.
    heights = np.zeros((40, 40))
    heights[:, 14:26] = 1.0
    plan = rt.plan_wall(_relief(heights, depth_per_width=0.1), _job(columns=1, rows=1))
    tile = rt.build_tile(plan, 0, 0)
    z, _, y = _levels(plan, tile)
    limit = plan.job.lean_coils * plan.job.coil_mm

    at = np.linspace(0.0, z[-1] - LAYER, 600)
    worst = 0.0
    for k in range(y.shape[1]):
        below = np.interp(at, z, y[:, k])
        above = np.interp(at + LAYER, z, y[:, k])
        worst = max(worst, float(np.abs(above - below).max()))

    assert worst <= limit + 0.03
    assert tile.facts["eased_mm"] > 0.0
    # The band is still there, its sides eased into slopes.
    assert y[len(y) // 2].mean() - y[0].mean() > 0.9 * plan.relief_depth
    assert y[-1].mean() == pytest.approx(y[0].mean(), abs=0.01)


def test_a_gentle_slope_is_left_as_it_is() -> None:
    heights = np.tile(np.linspace(0.0, 1.0, 40), (40, 1))
    plan = rt.plan_wall(_relief(heights, depth_per_width=0.05), _job(columns=1, rows=1))
    tile = rt.build_tile(plan, 0, 0)

    assert tile.facts["eased_mm"] == pytest.approx(0.0, abs=1e-9)


# ------------------------------------------------------------------ the back


def test_the_cleat_groove_is_the_rail_and_its_clearance_grown_by_the_shrinkage() -> None:
    plan = rt.plan_wall(_relief(np.zeros((20, 20))), _job(design="cleat", shrinkage_percent=20.0))
    tile = rt.build_tile(plan, 0, 0)
    count = len(np.unique(tile.vertices[:, 2]))
    backs = tile.vertices.reshape(count, -1, 3)[:, : len(plan.back), :]

    groove = (19.0 + 2.0) / (1.0 - 0.20)
    for back in backs:
        assert back[:, 1].min() == pytest.approx(HALF)
        assert back[:, 1].max() - HALF == pytest.approx(groove)
        assert np.allclose(back[:, :2], plan.back)
    # The groove is cut into the back, inside the tile's top and bottom edges.
    deep = plan.back[np.isclose(plan.back[:, 1], HALF + groove)]
    assert len(deep)
    assert deep[:, 0].min() > HALF
    assert deep[:, 0].max() < plan.tile_h - HALF
    # Its mouth, from the top of the lip below it to the tip of the hook above
    # it, is the rail and its clearance tall: the rail goes in at one height.
    lip_top = plan.back[1, 0] + HALF
    tip_at = plan.back[-2, 0] - HALF
    assert plan.back[1, 1] == pytest.approx(HALF) and plan.back[-2, 1] == pytest.approx(HALF)
    assert tip_at - lip_top == pytest.approx((38.0 + 2.0) / (1.0 - 0.20))
    # Seated, the rail's top edge stands above the hook's tip by the rail's
    # thickness less the tip (two coils printed, 8 mm fired): the tile is
    # lowered that far to hang.
    rail = rt.wall_facts(plan)["rail"]
    assert rail["lift_fired"] == pytest.approx(19.0 - 8.0)
    assert rail["clearance"] == pytest.approx(2.0)
    assert rail["top_edges_fired"][0] - plan.fired(tip_at) == pytest.approx(rail["lift_fired"])


def test_the_flat_tile_has_one_straight_back() -> None:
    plan = rt.plan_wall(_relief(np.eye(20)), _job(design="flat", shrinkage_percent=20.0))
    tile = rt.build_tile(plan, 0, 0)
    count = len(np.unique(tile.vertices[:, 2]))
    backs = tile.vertices.reshape(count, -1, 3)[:, : len(plan.back), :]

    assert len(plan.back) == 2
    assert np.allclose(backs[:, :, 1], HALF)
    assert np.allclose(plan.back[:, 0], [HALF, plan.tile_h - HALF])


def test_a_typed_tile_depth_shallower_than_the_design_needs_is_a_problem() -> None:
    relief = _relief(np.zeros((20, 20)))
    # Cleat: the groove (21 mm grown) and two coils, given back fired: 29 mm.
    cleat = rt.plan_wall(relief, _job(design="cleat", shrinkage_percent=20.0, body_depth_mm=20.0))
    assert any("depth of at least 29 mm" in problem for problem in cleat.problems), cleat.problems
    # Flat: two coils, given back fired: 8 mm.
    flat = rt.plan_wall(relief, _job(design="flat", shrinkage_percent=20.0, body_depth_mm=5.0))
    assert any("depth of at least 8 mm" in problem for problem in flat.problems), flat.problems

    deep_enough = rt.plan_wall(relief, _job(design="flat", body_depth_mm=30.0))
    assert deep_enough.ok, deep_enough.problems
    assert deep_enough.body == pytest.approx(30.0)


# ------------------------------------------------------------------ neighbours


def test_neighbouring_tiles_meet_at_the_same_depth_across_the_gap() -> None:
    across = np.linspace(0.0, 1.0, 80)
    up = np.linspace(0.0, 1.0, 80)
    heights = 0.5 * across[None, :] + 0.5 * up[:, None] ** 2
    plan = rt.plan_wall(_relief(heights, depth_per_width=0.05), _job())
    assert plan.ok, plan.problems
    depth = plan.relief_depth  # 10 mm over a 200 mm wall
    tiles = {(r, c): rt.build_tile(plan, r, c) for r in range(2) for c in range(2)}
    for tile in tiles.values():
        assert tile.facts["eased_mm"] == pytest.approx(0.0, abs=1e-9)

    # Side by side: the left tile's last layer and the right tile's first layer
    # stand one gap apart along the wall, where the relief climbs at most
    # 0.5 x depth / wall width per millimetre.
    _, x, left = _levels(plan, tiles[(0, 0)])
    _, _, right = _levels(plan, tiles[(0, 1)])
    side_slack = 0.5 * depth / plan.wall_w * plan.joint
    assert np.abs(left[-1] - right[0]).max() <= side_slack + 0.02
    assert left[-1].max() - left[-1].min() > 1.0  # the edge has shape to match

    # One above the other: the lower tile's top pass and the upper tile's bottom
    # pass are a gap and a coil apart up the wall, where the relief climbs at
    # most depth / wall height per millimetre.
    _, _, lower = _levels(plan, tiles[(0, 0)])
    _, _, upper = _levels(plan, tiles[(1, 0)])
    up_slack = depth / plan.wall_h * (plan.joint + COIL)
    assert np.abs(lower[:, -1] - upper[:, 0]).max() <= up_slack + 0.05
    assert x[0] == pytest.approx(HALF) and x[-1] == pytest.approx(plan.tile_h - HALF)


# ------------------------------------------------------------------ Mesh Mode


def test_mesh_mode_slices_a_tile_into_one_closed_ring_on_every_layer(tmp_path) -> None:
    bump = np.outer(np.hanning(24), np.hanning(24))
    # The cleat tile needs a wall a little wider to fit the rail in one row.
    for design, width in (("flat", 60.0), ("cleat", 80.0)):
        plan = rt.plan_wall(
            _relief(bump, depth_per_width=0.1),
            _job(design=design, wall_width_mm=width, columns=1, rows=1),
        )
        assert plan.ok, plan.problems
        tile = rt.build_tile(plan, 0, 0)
        path = tmp_path / f"tile-{design}.obj"
        path.write_text(rt.obj_text(tile, title="bump"), encoding="utf-8")

        sliced = load_mesh(path, up="z", scale=1.0, fit_height=None).slice(
            layer_height=plan.job.layer_mm, sample_spacing=1.0, bead_width=plan.job.coil_mm
        )

        assert abs(len(sliced.layers) - plan.tile_w / plan.job.layer_mm) <= 2, design
        for index, layer in enumerate(sliced.layers):
            assert [ring.closed for ring in layer.rings] == [True], (design, index)


# ------------------------------------------------------------------ writing a wall


_DEVELOPER_WORDS = (
    "request",
    "endpoint",
    "json",
    "schema",
    "payload",
    "parse",
    "cache",
    "token",
    "id",
    "null",
    "backend",
    "server",
    "invalid",
    "engine",
)


def test_a_wall_writes_every_tile_its_picture_and_its_sheet(tmp_path) -> None:
    heights = np.zeros((20, 20))
    heights[12:, 12:] = 1.0
    plan = rt.plan_wall(_relief(heights, name="Test wall"), _job(design="cleat"))
    calls = []

    result = rt.export_tiles(
        plan, tmp_path, progress=lambda done, total: calls.append((done, total))
    )

    names = ["r01c01", "r01c02", "r02c01", "r02c02"]
    assert calls == [(n, 4) for n in range(1, 5)]
    assert [tile["name"] for tile in result["tiles"]] == names
    written = sorted(p.name for p in tmp_path.iterdir())
    assert written == sorted(
        [f"Test-wall-{name}.obj" for name in names]
        + ["Test-wall-wall.png", "Test-wall-tile-sheet.html"]
    )
    assert result["sheet"] == "Test-wall-tile-sheet.html"
    assert result["picture"] == "Test-wall-wall.png"

    picture = (tmp_path / result["picture"]).read_bytes()
    assert picture[:8] == b"\x89PNG\r\n\x1a\n"
    rows, columns = rt.wall_look(plan)["surface"].shape
    assert _png_size(picture) == (columns, rows)

    sheet = (tmp_path / result["sheet"]).read_text(encoding="utf-8")
    for name in names:
        assert f"<span>{name}</span>" in sheet
    # The map is drawn top row first, so row 1 sits at its bottom.
    assert sheet.index("<span>r02c01</span>") < sheet.index("<span>r01c01</span>")
    words = re.sub(r"<style>.*?</style>", " ", sheet, flags=re.S)
    words = re.sub(r"<[^>]*>", " ", words).lower()
    for word in _DEVELOPER_WORDS:
        assert not re.search(rf"\b{word}\b", words), word
    assert str(tmp_path) not in sheet


def test_the_sheet_says_how_a_cleat_tile_goes_on_and_in_what_order(tmp_path) -> None:
    relief = _relief(np.zeros((20, 20)), name="rows")

    def sheet(folder, **changes) -> str:
        plan = rt.plan_wall(relief, _job(design="cleat", **changes))
        assert plan.ok, plan.problems
        return (folder / rt.export_tiles(plan, folder)["sheet"]).read_text(encoding="utf-8")

    close = sheet(tmp_path / "close")
    assert "Hang the bottom row first and work up." in close
    assert "then lower it about 9 mm until it sits on the cut." in close
    assert "The groove is only 2 mm taller than the rail" in close
    # The rows stand 3 mm apart and a tile is lowered 9 mm: a row that is up
    # is in the way of the one under it.
    assert "cannot go on under a row that is already up" in close

    apart = sheet(tmp_path / "apart", joint_mm=12.0)
    assert "Hang the bottom row first and work up." in apart
    assert "cannot go on under a row" not in apart

    flat = rt.plan_wall(relief, _job())
    plain = (tmp_path / "flat" / rt.export_tiles(flat, tmp_path / "flat")["sheet"]).read_text(
        encoding="utf-8"
    )
    assert "flat backs" in plain and "rail" not in plain.lower()


def test_a_wall_can_be_written_as_stl(tmp_path) -> None:
    plan = rt.plan_wall(_relief(np.zeros((20, 20)), name="flat"), _job(columns=1, rows=2))

    result = rt.export_tiles(plan, tmp_path, file_type="stl")

    assert [tile["file"] for tile in result["tiles"]] == ["flat-r01c01.stl", "flat-r02c01.stl"]
    for tile in result["tiles"]:
        mesh = trimesh.load(tmp_path / tile["file"], force="mesh")
        assert mesh.is_watertight


def test_a_wall_can_be_written_with_a_print_file_beside_every_tile(tmp_path) -> None:
    plan = rt.plan_wall(_relief(np.zeros((20, 20)), name="flat"), _job(columns=2, rows=1))
    handed = []

    def print_file(tile: rt.TileMesh, name: str, content: bytes) -> tuple[bytes, int] | None:
        handed.append((tile.name, name, content))
        # The second tile has none, and the first one's carries two warnings.
        return None if tile.name == "r01c02" else (f"; {tile.name}\n".encode(), 2)

    for file_type in ("obj", "stl"):
        handed.clear()
        folder = tmp_path / file_type
        result = rt.export_tiles(plan, folder, file_type=file_type, print_file=print_file)

        # The hook is handed each tile's own file as it was written.
        assert [(tile, name) for tile, name, _ in handed] == [
            ("r01c01", f"flat-r01c01.{file_type}"),
            ("r01c02", f"flat-r01c02.{file_type}"),
        ]
        for _, name, content in handed:
            assert (folder / name).read_bytes() == content
        assert [tile["print_file"] for tile in result["tiles"]] == ["flat-r01c01.gcode", None]
        assert [tile["print_warnings"] for tile in result["tiles"]] == [2, 0]
        assert (folder / "flat-r01c01.gcode").read_bytes() == b"; r01c01\n"
        assert not (folder / "flat-r01c02.gcode").exists()

        sheet = (folder / result["sheet"]).read_text(encoding="utf-8")
        assert "<b>flat-r01c01.gcode</b>" in sheet
        assert (
            f"This tile has no print file: <b>r01c02</b>. Open its {file_type} file in Mesh Mode"
            in sheet
        )
        assert (
            "Mesh Mode has a warning about this tile's print file: <b>r01c01</b>. "
            f"Open its {file_type} file in Mesh Mode, slice it and read the warning" in sheet
        )
        assert f"To print a tile another way, open its {file_type} file in Mesh Mode" in sheet
        words = re.sub(r"<[^>]*>", " ", re.sub(r"<style>.*?</style>", " ", sheet, flags=re.S))
        for word in _DEVELOPER_WORDS:
            assert not re.search(rf"\b{word}\b", words.lower()), word

    # A wall whose print files are all there and clean says only where they are.
    clean = rt.export_tiles(plan, tmp_path / "clean", print_file=lambda *_: (b"; made\n", 0))
    sheet = (tmp_path / "clean" / clean["sheet"]).read_text(encoding="utf-8")
    assert "<b>flat-r01c01.gcode</b>" in sheet
    assert "no print file" not in sheet and "warning" not in sheet

    # Without the hook nothing is said of print files, and none is written.
    plain = rt.export_tiles(plan, tmp_path / "plain")
    assert [tile["print_file"] for tile in plain["tiles"]] == [None, None]
    assert not list((tmp_path / "plain").glob("*.gcode"))
    sheet = (tmp_path / "plain" / plain["sheet"]).read_text(encoding="utf-8")
    assert ".gcode" not in sheet and "no print file" not in sheet

    # A wall none of whose print files could be made reads like one saved without them.
    none = rt.export_tiles(plan, tmp_path / "none", print_file=lambda *_: None)
    assert not list((tmp_path / "none").glob("*.gcode"))
    assert (tmp_path / "none" / none["sheet"]).read_text(encoding="utf-8") == sheet


def test_the_sheet_names_a_print_file_that_is_there_and_what_a_hand_loaded_tile_needs(
    tmp_path,
) -> None:
    # Review 2026-12-06.
    plan = rt.plan_wall(_relief(np.zeros((20, 20)), name="flat"), _job(columns=2, rows=1))

    # The first tile got no print file, so the example is the second.
    result = rt.export_tiles(
        plan,
        tmp_path / "second",
        print_file=lambda tile, *_: None if tile.name == "r01c01" else (b"; made\n", 0),
    )
    sheet = (tmp_path / "second" / result["sheet"]).read_text(encoding="utf-8")
    assert "<b>flat-r01c02.gcode</b>" in sheet and "<b>flat-r01c01.gcode</b>" not in sheet
    # The sheet is still headed by the relief's name, never by a tile's: finding
    # the example once left its tile's name where the relief's belongs.
    assert "<title>flat: wall tiles</title>" in sheet
    assert "<h1>flat: 2 wall tiles</h1>" in sheet

    # Mesh Mode keeps the last model's settings for a file loaded by hand.  With
    # or without print files, the sheet says what to put back first.
    plain = rt.export_tiles(plan, tmp_path / "plain")
    for text in (sheet, (tmp_path / "plain" / plain["sheet"]).read_text(encoding="utf-8")):
        assert "set Up axis to Z up and Scale factor to 1" in text
        assert "switch every Weave and Image off" in text
        assert "choose Open in Mesh Mode instead" in text
        # Only Coil width sets the size; Layer height is what the edges were eased for.
        assert "Keep Layer height at 1.5 mm too: the steep edges were eased for it." in text


def test_the_sheet_tells_the_easing_as_the_page_does() -> None:
    # Review 2026-12-06: the sheet said "0% of the surface", and gave printed
    # millimetres where the page gives fired ones.
    plan = rt.plan_wall(_relief(np.zeros((20, 20)), name="flat"), _job(shrinkage_percent=20.0))
    look = rt.wall_look(plan)
    picture = rt.png_bytes(rt.shaded(look["surface"], look["cell"], look["lines"]))

    def said(eased: float, share: float) -> str:
        return rt.tile_sheet_html(plan, {**look, "eased": eased, "eased_share": share}, picture)

    assert "Nothing on this wall needed it." in said(0.0, 0.0)
    # 0.6 mm printed fires to 0.48 mm: under the half millimetre the page warns from.
    assert "Nothing on this wall needed it." in said(0.6, 0.2)
    assert "changed less than 1% of the surface, by up to 1.6 mm (0.06 in) after firing" in said(
        2.0, 0.004
    )
    assert "changed about 12% of the surface, by up to 4.0 mm (0.16 in) after firing" in said(
        5.0, 0.123
    )


def test_an_unknown_file_type_or_a_wall_with_problems_is_refused(tmp_path) -> None:
    good = rt.plan_wall(_relief(np.zeros((20, 20))), _job())
    with pytest.raises(ValueError):
        rt.export_tiles(good, tmp_path / "a", file_type="3mf")

    stopped = rt.plan_wall(_relief(np.zeros((20, 20))), _job(design="cleat", rows=4))
    assert stopped.problems
    with pytest.raises(ValueError, match=re.escape(stopped.problems[0])):
        rt.export_tiles(stopped, tmp_path / "b")
    with pytest.raises(ValueError):
        rt.build_tile(stopped, 0, 0)
    with pytest.raises(ValueError):
        rt.build_tile(good, 2, 0)


def test_the_picture_of_the_wall_is_a_real_png_with_bare_gaps() -> None:
    plan = rt.plan_wall(_relief(np.ones((20, 20))), _job())
    look = rt.wall_look(plan)
    surface = look["surface"]

    data = rt.png_bytes(rt.shaded(surface, look["cell"], look["lines"]))

    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert _png_size(data) == (surface.shape[1], surface.shape[0])
    # Down the middle of the wall runs the gap between the columns: no clay there.
    middle = surface.shape[1] // 2
    assert surface[:, middle].max() == pytest.approx(0.0)
    assert surface[surface.shape[0] // 4, surface.shape[1] // 4] > 0.0


# ------------------------------------------------------------------ wall facts


def test_wall_facts_give_the_sizes_and_where_each_rail_goes() -> None:
    plan = rt.plan_wall(
        _relief(np.zeros((30, 20)), depth_per_width=0.05),
        _job(design="cleat", rows=3, shrinkage_percent=20.0),
    )
    assert plan.ok, plan.problems

    facts = rt.wall_facts(plan)

    assert facts["tiles"] == 6
    assert facts["columns"] == 2
    assert facts["rows"] == 3
    assert facts["wall_fired"] == pytest.approx([200.0, 300.0])
    assert facts["wall_printed"] == pytest.approx([250.0, 375.0])
    # Two tiles and a gap across, three tiles and two gaps up.
    assert facts["tile_fired"] == pytest.approx([98.5, 98.0])
    assert facts["tile_printed"] == pytest.approx([123.125, 122.5])
    assert facts["relief_depth_fired"] == pytest.approx(10.0)
    # The cleat tile's body is its groove (19 + 2 fired) and three coils
    # (15 mm printed, 12 fired): 33 mm, and the relief stands 10 mm on it.
    assert facts["tile_depth_fired"] == pytest.approx([33.0, 43.0])
    assert facts["layers"] == round(123.125 / LAYER)
    edges = facts["rail"]["top_edges_fired"]
    assert len(edges) == 3
    # One row's rail is a tile and a gap above the last.
    assert np.diff(edges) == pytest.approx([101.0, 101.0])
    # Each rail's top edge sits inside its own row of tiles.
    assert 0.0 < edges[0] < 98.0

    flat = rt.wall_facts(rt.plan_wall(_relief(np.zeros((30, 20))), _job(rows=3)))
    assert "rail" not in flat
