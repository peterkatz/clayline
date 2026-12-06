"""Weaves and Images on a wall of tiles.

A wall tile's file says where the tile sits on its wall.  With that note a
Weave or an Image is laid on the tile's face alone, read at the wall's own
coordinates, so it runs on from one tile to the next and the back, the groove
and the edges stay as they were drawn.  Every relief here is made in the test.
"""

from __future__ import annotations

import base64
import io
from dataclasses import replace
from typing import Any

import numpy as np
import pytest

from clayline import relief_tiles
from clayline.image_relief import ImageEffect
from clayline.wall_pattern import (
    WallTileFrame,
    frame_note,
    lays_anything,
    on_a_wall,
    pattern_swing,
    read_frame,
    wall_field,
)
from clayline.wave import (
    evaluate_curve,
    extrusion_preset,
    modulate_ring,
    preset_pattern,
)
from clayline.weave_models import Pattern, Ring, SlicedForm
from clayline.webui.app import (
    _WALL_TILE_PLACEMENT,
    _load_weave_mesh_payload,
    _slice_weave_mesh_payload,
)

COIL = 5.0
LAYER = 1.5


def wall(columns: int = 2, rows: int = 2, **job: Any) -> relief_tiles.WallPlan:
    """A blank wall 240 mm wide and 160 mm tall."""

    job.setdefault("design", "flat")
    job.setdefault("joint_mm", 3.0)
    return relief_tiles.plan_wall(
        relief_tiles.blank_relief(160.0 / 240.0, name="blank"),
        relief_tiles.TileJob(
            wall_width_mm=240.0, columns=columns, rows=rows, coil_mm=COIL, layer_mm=LAYER, **job
        ),
    )


def tile_file(plan: relief_tiles.WallPlan, row: int, column: int, kind: str = "obj") -> bytes:
    tile = relief_tiles.build_tile(plan, row, column)
    if kind == "obj":
        return relief_tiles.obj_text(tile, title="blank").encode("utf-8")
    return relief_tiles.stl_bytes(tile, title="blank")


def sliced_tile(
    plan: relief_tiles.WallPlan, row: int, column: int, kind: str = "obj", **placement: str
) -> SlicedForm:
    """One tile as Mesh Mode slices it, at the wall's coil width and layer height."""

    mesh, _ = _load_weave_mesh_payload(
        tile_file(plan, row, column, kind),
        {
            "filename": f"blank-{plan.tile_name(row, column)}.{kind}",
            "profile": plan.job.profile,
            **_WALL_TILE_PLACEMENT,
            **placement,
        },
    )
    sliced, _ = _slice_weave_mesh_payload(
        mesh, {"bead_width": plan.job.coil_mm, "layer_height": plan.job.layer_mm}
    )
    return sliced


def weave(amplitude: float = 2.0, wavelength: float = 20.0, twist: float = 0.0) -> Pattern:
    pattern = preset_pattern("sine")
    return replace(
        pattern,
        settings=replace(pattern.settings, amplitude=amplitude, wavelength=wavelength, twist=twist),
    )


def moved(ring: Ring, pattern: Pattern, **more: Any) -> np.ndarray:
    return modulate_ring(ring, pattern, **more).points - ring.points


def quadrants_png() -> str:
    """A picture in four quarters: white top left, black bottom right, mid grey elsewhere."""

    from PIL import Image

    pixels = np.full((64, 64), 128, dtype=np.uint8)
    pixels[:32, :32] = 255
    pixels[32:, 32:] = 0
    out = io.BytesIO()
    Image.fromarray(pixels, mode="L").save(out, format="PNG")
    return base64.b64encode(out.getvalue()).decode("ascii")


def placed_once(plan: relief_tiles.WallPlan, amplitude: float = 2.0, **more: Any) -> Pattern:
    """One Image laid once over the whole wall, as the picture stands."""

    image = ImageEffect(
        data_base64=quadrants_png(),
        placement="once",
        width_mm=plan.wall_w,
        height_mm=plan.wall_h,
        amplitude=amplitude,
        **more,
    )
    return replace(preset_pattern("flat"), images=(image,))


# ------------------------------------------------------------------- the note


@pytest.mark.parametrize("kind", ["obj", "stl"])
def test_a_tiles_file_says_where_it_sits_on_its_wall(kind: str) -> None:
    plan = wall(columns=3, rows=2)
    frame = read_frame(tile_file(plan, 1, 2, kind), f"blank-r02c03.{kind}")

    assert frame == WallTileFrame(
        left=round(plan.tile_left(2), 3),
        bottom=round(plan.tile_bottom(1), 3),
        wall_w=round(plan.wall_w, 3),
        wall_h=round(plan.wall_h, 3),
        floor=round(plan.floor, 3),
        coil=COIL,
    )
    assert len(frame_note(frame)) <= 80


def test_any_other_model_carries_no_note() -> None:
    cube = b"# a cube\nv 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n"
    assert read_frame(cube, "cube.obj") is None
    assert read_frame(b"solid cube".ljust(84, b" "), "cube.stl") is None
    # A note that does not add up is no note.
    assert read_frame(b"# clayline-wall-tile/1 500 0 240 160 7.5 5\n", "odd.obj") is None
    assert read_frame(b"# clayline-wall-tile/1 0 0 240 160 7.5\n", "short.obj") is None
    # And a note is read from a tile's own kind of file only.
    assert read_frame(b"# clayline-wall-tile/1 0 0 240 160 7.5 5\n", "tile.ply") is None


# ------------------------------------------------------- a tile on its wall


@pytest.mark.parametrize("design", ["flat", "cleat"])
def test_a_sliced_tile_knows_its_face_from_its_back(design: str) -> None:
    plan = wall(columns=2, rows=1, design=design)
    sliced = sliced_tile(plan, 0, 1)

    assert on_a_wall(sliced)
    half = COIL / 2.0
    for layer in sliced.layers:
        (ring,) = layer.rings
        face = ring.wall
        assert face is not None
        out = ring.points[:, 1] - (ring.points[:, 1].min() - half)
        on_face = face.weight == 1.0
        # A blank tile's face is flat, half a coil inside the tile's own depth.
        inner = on_face & (np.abs(np.gradient(ring.points[:, 0])) > 1e-9)
        assert np.allclose(out[on_face & (out > plan.body - half - 1e-6)], plan.body - half)
        assert on_face.sum() > 0.3 * len(out) and inner.any()
        # Everything a coil nearer the wall than the face's floor is the back,
        # but for the tile's two edges, which lean over with the face's ends.
        up = face.along_mm
        edge = (up <= up.min() + 1e-6) | (up >= up.max() - 1e-6)
        assert not face.weight[~edge & (out <= plan.floor - COIL + 1e-6)].any()
        assert np.all(np.diff(np.sort(face.weight[edge])) >= 0.0) and face.weight[edge].min() < 0.1
        # The pattern pushes straight out from the wall and nowhere else.
        assert np.array_equal(face.push[:, 0], np.zeros(len(out)))
        assert np.array_equal(face.push[:, 1], face.weight)
        assert face.wall_w == pytest.approx(plan.wall_w, abs=1e-3)
        assert face.layer_offset == pytest.approx(plan.tile_left(1) / LAYER, abs=1e-3)
        assert face.across_mm == pytest.approx(plan.tile_left(1) + ring.z, abs=1e-3)
        # Heights run from the tile's bottom edge to its top, on the wall.
        assert face.along_mm.min() == pytest.approx(plan.tile_bottom(0) + half, abs=1e-3)
        assert face.along_mm.max() == pytest.approx(
            plan.tile_bottom(0) + plan.tile_h - half, abs=1e-3
        )


def test_a_tile_that_has_been_turned_is_read_as_any_other_model() -> None:
    plan = wall(columns=2, rows=1)
    assert on_a_wall(sliced_tile(plan, 0, 0))
    assert not on_a_wall(sliced_tile(plan, 0, 0, rotation_deg="30"))
    assert not on_a_wall(sliced_tile(plan, 0, 0, scale="1.1"))


def test_a_plain_tile_prints_exactly_as_it_did() -> None:
    plan = wall(columns=2, rows=1, design="cleat")
    sliced = sliced_tile(plan, 0, 1)
    plain = preset_pattern("flat")
    for layer in sliced.layers[::7]:
        (ring,) = layer.rings
        bare = replace(ring, wall=None)
        ours, theirs = modulate_ring(ring, plain), modulate_ring(bare, plain)
        assert np.array_equal(ours.points, theirs.points)
        assert np.array_equal(ours.points, ring.points)
        assert np.array_equal(ours.extrusion_multiplier, theirs.extrusion_multiplier)


# ----------------------------------------------------------------- a weave


@pytest.mark.parametrize("design", ["flat", "cleat"])
def test_a_weave_moves_the_face_straight_out_and_leaves_the_back(design: str) -> None:
    plan = wall(columns=2, rows=1, design=design)
    sliced = sliced_tile(plan, 0, 0)
    pattern = extrusion_preset("ridge-boost", base=weave(amplitude=2.0, twist=0.5))

    most = 0.0
    for layer in sliced.layers:
        (ring,) = layer.rings
        after = modulate_ring(ring, pattern, layer_coordinate=float(layer.index))
        shift = after.points - ring.points
        back = ring.wall.weight == 0.0
        assert np.array_equal(shift[:, 0], np.zeros(len(shift)))
        assert np.array_equal(shift[back], np.zeros_like(shift[back]))
        assert np.array_equal(after.extrusion_multiplier[back], np.ones(int(back.sum())))
        assert np.abs(shift[:, 1]).max() <= 2.0 + 1e-9
        most = max(most, float(np.abs(shift[:, 1]).max()))
        # The ring still closes on itself.
        assert np.array_equal(after.points[0], after.points[-1])
    assert most > 1.9
    # And the clay swells somewhere on the face.
    (ring,) = sliced.layers[3].rings
    assert modulate_ring(ring, pattern).extrusion_multiplier.max() > 1.2


def test_a_weave_is_one_pattern_over_every_tile_of_the_wall() -> None:
    plan = wall(columns=2, rows=2)
    pattern = weave(amplitude=2.0, wavelength=23.0, twist=0.13)

    for row in range(2):
        for column in range(2):
            sliced = sliced_tile(plan, row, column)
            for layer in sliced.layers[::9]:
                (ring,) = layer.rings
                face = ring.wall.weight == 1.0
                # One wave, read so far up the wall and so many layers across it,
                # whichever tile the sample is on.
                across = plan.tile_left(column) / LAYER + layer.index
                phase = ring.wall.along_mm / 23.0 + across * 0.13
                wanted = 2.0 * np.asarray(evaluate_curve(pattern.wave, phase))
                got = moved(ring, pattern, layer_coordinate=float(layer.index))[:, 1]
                assert np.allclose(got[face], wanted[face], atol=1e-9)


def test_skip_layers_counts_each_tiles_own_layers() -> None:
    plan = wall(columns=2, rows=1)
    base = weave()
    pattern = replace(
        base,
        settings=replace(
            base.settings,
            layer_skip_enabled=True,
            layer_skip_start=2,
            layer_skip_on=1,
            layer_skip_off=1,
            layer_skip_end=0,
        ),
    )
    look = relief_tiles.wall_look(plan, pattern=pattern)
    plain = relief_tiles.wall_look(plan)
    cell = look["cell"]
    changed = np.abs(look["surface"] - plain["surface"]).max(axis=0) > 1e-6
    for column in range(2):
        left = plan.tile_left(column)
        first = changed[int((left + 0.2 * LAYER) / cell) : int((left + 1.4 * LAYER) / cell)]
        # Both tiles start with their own two plain layers.
        assert not first.any()
        assert changed[int((left + 2.5 * LAYER) / cell)]


# ------------------------------------------------------------------ an image


def test_an_image_hangs_upright_and_the_right_way_round() -> None:
    plan = wall(columns=2, rows=2)
    pattern = placed_once(plan, amplitude=2.0)

    def push(row: int, column: int) -> float:
        sliced = sliced_tile(plan, row, column)
        (ring,) = sliced.layers[len(sliced.layers) // 2].rings
        shift = moved(ring, pattern)[:, 1]
        middle = np.abs(ring.wall.along_mm - (plan.tile_bottom(row) + plan.tile_h / 2.0)) < 10.0
        return float(shift[middle & (ring.wall.weight == 1.0)].mean())

    # White stands out at the top left of the wall, black sinks at the bottom
    # right, and the other two quarters stay where they were.
    assert push(1, 0) == pytest.approx(2.0, abs=0.05)
    assert push(0, 1) == pytest.approx(-2.0, abs=0.05)
    assert push(1, 1) == pytest.approx(0.0, abs=0.05)
    assert push(0, 0) == pytest.approx(0.0, abs=0.05)

    # The picture of the wall shows the same.
    look = relief_tiles.wall_look(plan, pattern=pattern)
    plain = relief_tiles.wall_look(plan)
    change = look["surface"] - plain["surface"]
    rows, columns = change.shape
    quarter = {
        "bottom left": change[rows // 8 : 3 * rows // 8, columns // 8 : 3 * columns // 8],
        "bottom right": change[rows // 8 : 3 * rows // 8, 5 * columns // 8 : 7 * columns // 8],
        "top left": change[5 * rows // 8 : 7 * rows // 8, columns // 8 : 3 * columns // 8],
        "top right": change[5 * rows // 8 : 7 * rows // 8, 5 * columns // 8 : 7 * columns // 8],
    }
    assert quarter["top left"].mean() == pytest.approx(2.0, abs=0.1)
    assert quarter["bottom right"].mean() == pytest.approx(-2.0, abs=0.1)
    assert abs(quarter["top right"].mean()) < 0.1
    assert abs(quarter["bottom left"].mean()) < 0.1


def test_an_image_near_one_end_of_the_wall_does_not_carry_on_at_the_other() -> None:
    plan = wall(columns=2, rows=1)
    image = ImageEffect(
        data_base64=quadrants_png(),
        placement="once",
        width_mm=60.0,
        height_mm=60.0,
        amplitude=2.0,
        offset_around_deg=-175.0,
        invert=False,
    )
    pattern = replace(preset_pattern("flat"), images=(image,))
    look = relief_tiles.wall_look(plan, pattern=pattern)
    plain = relief_tiles.wall_look(plan)
    change = np.abs(look["surface"] - plain["surface"])
    columns = change.shape[1]
    assert change[:, : columns // 4].max() > 1.0
    assert change[:, 3 * columns // 4 :].max() < 1e-9


# ------------------------------------------------------ the picture and the print


def test_the_picture_is_worked_out_by_the_function_that_shapes_the_print() -> None:
    plan = wall(columns=2, rows=2)
    pattern = weave(amplitude=2.0, wavelength=31.0, twist=0.21)
    row, column = 1, 1
    sliced = sliced_tile(plan, row, column)
    layers = max(1, round(plan.tile_w / LAYER))
    levels = (np.arange(layers) + 0.5) * LAYER
    lefts = np.array([plan.tile_left(c) for c in range(2)])
    up, _designed, eased = relief_tiles._band(plan, row, lefts, levels, 1.0)
    field = wall_field(
        pattern,
        up=up,
        surface=eased,
        levels=levels,
        lefts=lefts,
        bottom=plan.tile_bottom(row),
        layer_mm=LAYER,
        wall_w=plan.wall_w,
        wall_h=plan.wall_h,
    )
    assert field.shape == eased.shape
    for layer in sliced.layers[2:-2:6]:
        (ring,) = layer.rings
        face = ring.wall.weight == 1.0
        printed = moved(ring, pattern, layer_coordinate=float(layer.index))[:, 1][face]
        drawn = np.interp(
            ring.wall.along_mm[face], plan.tile_bottom(row) + up, field[layer.index, column]
        )
        assert np.allclose(printed, drawn, atol=0.05)


# ------------------------------------------------------------- room for it


def test_a_pattern_says_how_far_it_can_move_a_face() -> None:
    assert pattern_swing(preset_pattern("flat")) == (0.0, 0.0)
    assert not lays_anything(preset_pattern("flat"))
    inward, outward = pattern_swing(weave(amplitude=2.0))
    assert inward == pytest.approx(2.0, abs=1e-3) and outward == pytest.approx(2.0, abs=1e-3)
    assert lays_anything(weave(amplitude=2.0))
    # Clay alone counts as laying something, though it moves nothing.
    swell = extrusion_preset("ridge-boost", base=weave(amplitude=0.0))
    assert pattern_swing(swell) == (0.0, 0.0) and lays_anything(swell)
    # A weave switched off moves nothing.
    off = weave(amplitude=2.0)
    off = replace(off, settings=replace(off.settings, wave_on=False))
    assert pattern_swing(off) == (0.0, 0.0)
    # A picture with white and black in it goes both ways by its Amplitude.
    plan = wall()
    inward, outward = pattern_swing(placed_once(plan, amplitude=3.0))
    assert inward == pytest.approx(3.0, abs=0.05) and outward == pytest.approx(3.0, abs=0.05)


def test_a_tile_is_that_much_deeper_so_no_trough_reaches_its_back() -> None:
    plain = wall(design="cleat")
    deep = wall(design="cleat", swing_in_mm=4.0, swing_out_mm=2.0)
    assert deep.body == pytest.approx(plain.body + 4.0)
    assert deep.floor == pytest.approx(plain.floor)
    facts = relief_tiles.wall_facts(deep)
    assert facts["tile_depth_printed"] == pytest.approx([plain.body + 4.0, plain.body + 6.0])
    # A depth typed too small for the pattern is a problem said in a sentence.
    typed = wall(design="flat", swing_in_mm=4.0, body_depth_mm=11.0)
    assert typed.problems == (
        "With these Weaves and Images a tile needs a depth of at least 14 mm.",
    )
    assert wall(design="flat", body_depth_mm=11.0).problems == ()
