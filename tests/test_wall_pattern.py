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
from itertools import pairwise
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


def at_the_cut(tile: Any, layer_mm: float, across: Any, up: Any) -> tuple[Any, Any]:
    """Where a place the wall reads at its layer's coil middle was cut.

    Each layer is read at its coil's middle (2026-12-10) but sliced at its
    top, half a layer further the way the tile's layers stack, so that is
    where its ends meet the outline."""

    from clayline import wall_pattern as wp

    if tile.angle is not None:
        c, s = wp._turn(tile.angle)
        way = (s, -c)
    else:
        way = {"left": (1.0, 0.0), "right": (-1.0, 0.0), "bottom": (0.0, 1.0), "top": (0.0, -1.0)}[
            tile.edge
        ]
    return across + way[0] * layer_mm / 2.0, up + way[1] * layer_mm / 2.0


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
        # Each layer sits across the wall at its coil's middle, half a layer
        # below the height it is laid at (found 2026-12-10).
        assert face.across_mm == pytest.approx(plan.tile_left(1) + ring.z - LAYER / 2, abs=1e-3)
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


def stripes_png(stripes: int = 8) -> str:
    """A picture of upright stripes, light to dark and back, ``stripes`` across it."""

    from PIL import Image

    across = np.arange(256)
    row = (127.0 + 120.0 * np.sin(2.0 * np.pi * across * stripes / 256.0)).astype(np.uint8)
    out = io.BytesIO()
    Image.fromarray(np.tile(row, (64, 1)), mode="L").save(out, format="PNG")
    return base64.b64encode(out.getvalue()).decode("ascii")


def _wall_field_spy(monkeypatch: pytest.MonkeyPatch) -> list[tuple[dict[str, Any], np.ndarray]]:
    """Every call the views make to wall_field, with what it answered."""

    import clayline.wall_pattern as wp

    calls: list[tuple[dict[str, Any], np.ndarray]] = []
    real = wp.wall_field

    def spy(pattern: Pattern, **asked: Any) -> Any:
        answer = real(pattern, **asked)
        calls.append((asked, answer))
        return answer

    monkeypatch.setattr(wp, "wall_field", spy)
    return calls


def _drawn_on_layer(
    calls: list[tuple[dict[str, Any], np.ndarray]], layer: int, across: np.ndarray, up: np.ndarray
) -> np.ndarray:
    """How far a view moved the face at these places on the wall, on this layer
    of a tile: read off the layer of the view's tiles whose line runs through
    them, between its samples."""

    best: tuple[float, np.ndarray] | None = None
    for asked, answer in calls:
        if asked.get("layer_index") is not None:
            continue
        levels = asked["levels"]
        if layer >= len(levels):
            continue
        for tile in range(answer.shape[1]):
            if asked["places"] is None:
                line_across = np.full(answer.shape[2], asked["lefts"][tile] + levels[layer])
                line_up = asked["bottom"] + asked["up"]
            else:
                line_across = asked["places"][0][layer, tile]
                line_up = asked["places"][1][layer, tile]
            upright = np.ptp(line_up) > np.ptp(line_across)
            # A layer of a tile on its left or right edge runs up the wall, on
            # its bottom or top edge across it.
            runs, read, apart = (
                (line_up, up, abs(float(np.mean(line_across - across.mean()))))
                if upright
                else (line_across, across, abs(float(np.mean(line_up - up.mean()))))
            )
            if read.min() < runs.min() - 1.0 or read.max() > runs.max() + 1.0:
                continue
            if best is None or apart < best[0]:
                order = np.argsort(runs)
                best = (apart, np.interp(read, runs[order], answer[layer, tile][order]))
    # Within the rounding of the place a tile's file notes.
    assert best is not None and best[0] < 0.01
    return best[1]


@pytest.mark.parametrize(
    ("edge", "shape"),
    [
        ("left", "rectangle"),
        ("right", "rectangle"),
        ("bottom", "rectangle"),
        ("top", "rectangle"),
        ("right", "hexagon"),
    ],
)
def test_the_print_lays_twist_rotate_and_images_where_both_views_draw_them(
    monkeypatch: pytest.MonkeyPatch, edge: str, shape: str
) -> None:
    """Every layer of a tile reads its Weaves and Images at its coil's middle,
    as the picture of the wall and the view zoomed in do (found 2026-12-10: a
    tile standing on its right edge printed its Twist one layer off the tiles
    beside it, tiles on their bottom or top edge half a layer, and every tile
    laid its Images half a layer off the picture)."""

    if shape == "hexagon":
        # The oval leaves the first piece of each row standing on its right edge.
        plan = wall(columns=3, rows=2, shape="hexagon", outline="oval")
        tile = next(each for each in plan.tiles if each.edge == "right")
        row, column = tile.row, tile.column
    else:
        plan = wall(columns=2, rows=2, stand_on=edge)
        row, column = 1, 0
        (tile,) = (
            each for each in relief_tiles.wall_tiles(plan) if each.name == plan.tile_name(1, 0)
        )
    image = ImageEffect(
        data_base64=stripes_png(),
        placement="once",
        width_mm=plan.wall_w,
        height_mm=plan.wall_h,
        amplitude=2.0,
    )
    pattern = replace(
        turned(weave(amplitude=3.0, wavelength=40.0, twist=0.1), 25.0), images=(image,)
    )
    sliced = sliced_tile(plan, row, column)
    calls = _wall_field_spy(monkeypatch)
    relief_tiles.wall_look(plan, max_cells=4000, pattern=pattern)
    picture = list(calls)
    calls.clear()
    left, bottom, width, height = tile.box
    relief_tiles.wall_part(
        plan,
        (left + 2, bottom + 2, left + width - 2, bottom + height - 2),
        max_cells=200_000,
        pattern=pattern,
    )
    zoomed = list(calls)
    for layer in sliced.layers[1:-1]:
        (ring,) = layer.rings
        face = ring.wall.weight == 1.0
        across = np.broadcast_to(
            ring.wall.across_mm if ring.wall.across_each_mm is None else ring.wall.across_each_mm,
            face.shape,
        )[face]
        up = ring.wall.along_mm[face]
        printed = moved(ring, pattern, layer_coordinate=float(layer.index))[:, 1][face]
        for view in (picture, zoomed):
            drawn = _drawn_on_layer(view, layer.index, across, up)
            assert np.abs(printed - drawn).max() < 0.15


def _skipped(pattern: Pattern, **more: Any) -> Pattern:
    """``pattern`` with its Skip layers on: three plain, four laid, three plain."""

    settings = replace(
        pattern.settings,
        layer_skip_enabled=True,
        layer_skip_start=3,
        layer_skip_on=4,
        layer_skip_off=3,
        layer_skip_end=2,
        **more,
    )
    return replace(pattern, settings=settings)


def test_a_layer_is_counted_along_the_wall_from_the_wall_s_edge() -> None:
    """Skip layers and fades counted along the wall (requested 2026-12-10)
    number each layer from the wall's left edge on tiles whose layers step
    across it, from its bottom on tiles whose layers step up it, and leave a
    tile standing at its own angle its own count."""

    from clayline.weave_models import WallFace

    def face(across: Any, up: Any, wide: float = 240.0, tall: float = 160.0) -> WallFace:
        up = np.asarray(up, dtype=float)
        each = None if np.ndim(across) == 0 else np.asarray(across, dtype=float)
        return WallFace(
            along_mm=up,
            push=np.zeros((len(up), 2)),
            weight=np.ones(len(up)),
            across_mm=float(np.mean(across)),
            layer_offset=0.0,
            wall_w=wide,
            wall_h=tall,
            across_each_mm=each,
            layer_offset_each=None if each is None else each / LAYER,
            layer_mm=LAYER,
        )

    rising = np.linspace(10.0, 60.0, 5)
    # Upright: counted across the wall, 240 / 1.5 = 160 layers.
    assert face(0.75, rising).wall_layer() == (0, 160)
    assert face(30.0 + 0.75, rising).wall_layer() == (20, 160)
    # A coil middle on a whole layer's line, whatever its last digits, is the
    # layer above it.
    assert face(30.0 - 1e-9, rising).wall_layer() == (20, 160)
    assert face(30.0 + 1e-9, rising).wall_layer() == (20, 160)
    # Laid across: counted up the wall, 160 / 1.5 rounds to 107 layers.
    level = np.full(5, 45.75)
    assert face(rising, level).wall_layer() == (30, 107)
    # Never past the wall's last layer, nor before its first.
    assert face(239.9, rising).wall_layer() == (159, 160)
    assert face(rising, np.full(5, 159.9)).wall_layer() == (106, 107)
    # At its own angle the layer crosses the wall's: its own count.
    assert face(rising, rising + 1.0).wall_layer() is None


@pytest.mark.parametrize(
    ("edge", "shape"),
    [("right", "rectangle"), ("bottom", "rectangle"), ("right", "hexagon")],
)
def test_skip_layers_counted_along_the_wall_print_where_both_views_draw_them(
    monkeypatch: pytest.MonkeyPatch, edge: str, shape: str
) -> None:
    """A Weave and an Image whose Skip layers and fades run along the wall
    (requested 2026-12-10) count each layer of a tile from the wall's edge in
    its print file exactly as the picture of the wall and the view zoomed in
    count it."""

    from clayline.same_pattern import mark_skips
    from clayline.weave_analysis import weave_rhythm

    if shape == "hexagon":
        plan = wall(columns=3, rows=2, shape="hexagon", outline="oval")
        tile = next(each for each in plan.tiles if each.edge == edge)
        row, column = tile.row, tile.column
    else:
        plan = wall(columns=2, rows=2, stand_on=edge)
        row, column = 1, 0
        (tile,) = (
            each for each in relief_tiles.wall_tiles(plan) if each.name == plan.tile_name(1, 0)
        )
    image = ImageEffect(
        data_base64=stripes_png(),
        placement="once",
        width_mm=plan.wall_w,
        height_mm=plan.wall_h,
        amplitude=2.0,
        layer_skip_enabled=True,
        layer_skip_start=5,
        layer_skip_on=3,
        layer_skip_off=2,
        fade_in_layers=1,
    )
    laid = _skipped(weave(amplitude=3.0, wavelength=40.0, twist=0.1), fade_in_layers=1)
    pattern = mark_skips(replace(laid, images=(image,)), ("wall",), ("wall",))
    assert pattern.settings.wall_rhythm and pattern.images[0].wall_rhythm
    sliced = sliced_tile(plan, row, column)
    calls = _wall_field_spy(monkeypatch)
    relief_tiles.wall_look(plan, max_cells=4000, pattern=pattern)
    picture = list(calls)
    calls.clear()
    left, bottom, width, height = tile.box
    relief_tiles.wall_part(
        plan,
        (left + 2, bottom + 2, left + width - 2, bottom + height - 2),
        max_cells=200_000,
        pattern=pattern,
    )
    zoomed = list(calls)
    rhythm = weave_rhythm(sliced, pattern)
    assert rhythm.weave_one is not None
    counted = []
    for layer in sliced.layers[1:-1]:
        (ring,) = layer.rings
        counted.append(ring.wall.wall_layer())
        face = ring.wall.weight == 1.0
        across = np.broadcast_to(
            ring.wall.across_mm if ring.wall.across_each_mm is None else ring.wall.across_each_mm,
            face.shape,
        )[face]
        up = ring.wall.along_mm[face]
        printed = moved(
            ring,
            pattern,
            layer_coordinate=float(layer.index),
            pattern_scale=rhythm.weave_one[layer.index],
        )[:, 1][face]
        for view in (picture, zoomed):
            drawn = _drawn_on_layer(view, layer.index, across, up)
            assert np.abs(printed - drawn).max() < 0.15
    # Each layer one on from the last the way the layers stack, from the edge
    # the tile stands on, and never the tile's own count.
    numbers = [number for number, _count in counted]
    step = -1 if edge == "right" else 1
    assert all(b - a == step for a, b in pairwise(numbers))
    assert numbers[0] != 1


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


# ------------------------------------------------------------- a turned weave
#
# Rotate (requested 2026-12-07) turns the whole weave on the wall's face about
# the wall's middle; Twist slides each layer's wave along, which is different.


def turned(pattern: Pattern, rotate_deg: float) -> Pattern:
    return replace(pattern, settings=replace(pattern.settings, rotate_deg=rotate_deg))


def layers_across(plan: relief_tiles.WallPlan, column: int, layer: int) -> float:
    """A layer's place across the wall in layers, as a weave's Twist counts it."""

    return plan.tile_left(column) / LAYER + layer


def test_an_unturned_weave_is_read_exactly_as_before() -> None:
    plan = wall(columns=2, rows=1)
    pattern = weave(amplitude=2.0, wavelength=23.0, twist=0.13)
    assert pattern.settings.rotate_deg == 0.0
    sliced = sliced_tile(plan, 0, 1)
    for layer in sliced.layers[::5]:
        (ring,) = layer.rings
        phase = modulate_ring(ring, pattern, layer_coordinate=float(layer.index)).wave_phase
        # The arithmetic it always did, to the last bit.
        offset = ring.wall.layer_offset
        assert np.array_equal(phase, ring.wall.along_mm / 23.0 + (offset + layer.index) * 0.13)


def test_a_quarter_turn_stands_the_crests_upright() -> None:
    plan = wall(columns=2, rows=1)
    # 15 mm waves are exactly ten 1.5 mm layers.
    pattern = turned(weave(amplitude=2.0, wavelength=15.0), 90.0)
    middle = plan.wall_w / 2.0
    for column in range(2):
        sliced = sliced_tile(plan, 0, column)
        shifts = {}
        for layer in sliced.layers:
            (ring,) = layer.rings
            face = ring.wall.weight == 1.0
            got = moved(ring, pattern, layer_coordinate=float(layer.index))[:, 1][face]
            # Turned a quarter, one layer runs along one crest or trough: the
            # face moves the same all the way up it.
            assert np.ptp(got) < 1e-9
            # And the waves run across the wall instead, from its middle.
            across = layers_across(plan, column, layer.index) * LAYER
            phase = (plan.wall_h / 2.0 - (across - middle)) / 15.0
            wanted = 2.0 * float(evaluate_curve(pattern.wave, phase))
            assert got.mean() == pytest.approx(wanted, abs=1e-6)
            shifts[layer.index] = float(got.mean())
        # One wave across is ten layers.
        for index in range(len(shifts) - 10):
            assert shifts[index] == pytest.approx(shifts[index + 10], abs=1e-9)
        assert max(shifts.values()) - min(shifts.values()) > 3.0
    # Unturned, the same weave moves the face up and down each layer instead.
    (ring,) = sliced_tile(plan, 0, 0).layers[4].rings
    face = ring.wall.weight == 1.0
    assert np.ptp(moved(ring, weave(amplitude=2.0, wavelength=15.0))[:, 1][face]) > 3.0


@pytest.mark.parametrize("rotate_deg", [45.0, -30.0])
def test_a_turned_weave_keeps_its_wavelength_across_the_crests(rotate_deg: float) -> None:
    plan = wall(columns=2, rows=1)
    pattern = turned(weave(amplitude=2.0, wavelength=20.0), rotate_deg)
    sliced = sliced_tile(plan, 0, 0)
    fits = []
    for layer in sliced.layers[10:12]:
        (ring,) = layer.rings
        face = ring.wall.weight == 1.0
        phase = modulate_ring(ring, pattern, layer_coordinate=float(layer.index)).wave_phase
        fits.append(np.polyfit(ring.wall.along_mm[face], phase[face], 1))
    (up_rate, start), (up_rate_next, start_next) = fits
    across_rate = (start_next - start) / LAYER
    assert up_rate == pytest.approx(up_rate_next, abs=1e-12)
    # Square to the crests the waves are still 20 mm apart ...
    assert 1.0 / np.hypot(up_rate, across_rate) == pytest.approx(20.0, abs=1e-6)
    # ... and the crests lie at the turn, rising to the right for a positive one.
    crest_slope = -across_rate / up_rate
    assert np.degrees(np.arctan(crest_slope)) == pytest.approx(rotate_deg, abs=1e-6)


def test_twist_is_not_a_turn() -> None:
    """Twist leans the crests by sliding each layer along, and closes them up."""

    plan = wall(columns=2, rows=1)
    sliced = sliced_tile(plan, 0, 0)
    # A twist that leans the crests as far as a 45 degree turn does.
    twist = LAYER / 20.0
    fits = []
    for layer in sliced.layers[10:12]:
        (ring,) = layer.rings
        face = ring.wall.weight == 1.0
        phase = modulate_ring(
            ring, weave(wavelength=20.0, twist=twist), layer_coordinate=float(layer.index)
        ).wave_phase
        fits.append(np.polyfit(ring.wall.along_mm[face], phase[face], 1))
    (up_rate, start), (_rate, start_next) = fits
    across_rate = (start_next - start) / LAYER
    assert np.degrees(np.arctan(-across_rate / up_rate)) == pytest.approx(-45.0, abs=1e-6)
    # Up the wall the waves stay 20 mm apart, so square to the crests they close
    # up to 20 x cos 45 = 14.1 mm, where a turn keeps them 20 mm apart.
    assert 1.0 / np.hypot(up_rate, across_rate) == pytest.approx(20.0 / np.sqrt(2.0), abs=1e-6)


def test_a_turned_weave_is_one_pattern_over_every_tile_of_the_wall() -> None:
    plan = wall(columns=2, rows=2)
    pattern = turned(weave(amplitude=2.0, wavelength=23.0, twist=0.13), 30.0)
    turn = np.radians(30.0)
    middle_x, middle_y = plan.wall_w / 2.0, plan.wall_h / 2.0
    for row in range(2):
        for column in range(2):
            sliced = sliced_tile(plan, row, column)
            for layer in sliced.layers[::9]:
                (ring,) = layer.rings
                face = ring.wall.weight == 1.0
                # One turned wave over the whole wall, read at the wall's own
                # places, whichever tile the sample is on: the tiles agree at
                # every joint as an unturned weave's do.
                across = layers_across(plan, column, layer.index)
                up = (
                    middle_y
                    + (ring.wall.along_mm - middle_y) * np.cos(turn)
                    - (across * LAYER - middle_x) * np.sin(turn)
                )
                phase = up / 23.0 + across * 0.13
                wanted = 2.0 * np.asarray(evaluate_curve(pattern.wave, phase))
                got = moved(ring, pattern, layer_coordinate=float(layer.index))[:, 1]
                assert np.allclose(got[face], wanted[face], atol=1e-9)


def test_neighbouring_tiles_meet_on_one_turned_wave() -> None:
    plan = wall(columns=2, rows=2)
    pattern = turned(weave(amplitude=2.0, wavelength=23.0), 60.0)

    def phase_at(row: int, column: int, layer_index: int) -> tuple[np.ndarray, np.ndarray]:
        sliced = sliced_tile(plan, row, column)
        (ring,) = sliced.layers[layer_index].rings
        face = ring.wall.weight == 1.0
        phase = modulate_ring(ring, pattern, layer_coordinate=float(layer_index)).wave_phase
        order = np.argsort(ring.wall.along_mm[face])
        return ring.wall.along_mm[face][order], phase[face][order]

    # Across a joint between columns, the right tile's first layer carries on
    # from the left tile's last as far as the joint and one layer take it.
    last = len(sliced_tile(plan, 0, 0).layers) - 1
    along_a, left = phase_at(0, 0, last)
    along_b, right = phase_at(0, 1, 0)
    step = (plan.tile_left(1) / LAYER - (plan.tile_left(0) / LAYER + last)) * LAYER
    expected = np.interp(along_b, along_a, left) - step * np.sin(np.radians(60.0)) / 23.0
    inside = (along_b > along_a.min()) & (along_b < along_a.max())
    assert np.allclose(right[inside], expected[inside], atol=1e-9)
    # Across a joint between rows, a layer's wave runs straight on up the wall.
    along_low, low = phase_at(0, 0, 7)
    along_high, high = phase_at(1, 0, 7)
    rate = np.cos(np.radians(60.0)) / 23.0
    assert np.allclose(low - rate * along_low, low[0] - rate * along_low[0], atol=1e-9)
    assert np.allclose(high - rate * along_high, low[0] - rate * along_low[0], atol=1e-9)


def test_the_picture_of_a_turned_weave_is_the_print() -> None:
    plan = wall(columns=2, rows=2)
    pattern = turned(weave(amplitude=2.0, wavelength=31.0, twist=0.21), 35.0)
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
    unturned = wall_field(
        turned(pattern, 0.0),
        up=up,
        surface=eased,
        levels=levels,
        lefts=lefts,
        bottom=plan.tile_bottom(row),
        layer_mm=LAYER,
        wall_w=plan.wall_w,
        wall_h=plan.wall_h,
    )
    assert np.abs(field - unturned).max() > 1.0
    for layer in sliced.layers[2:-2:6]:
        (ring,) = layer.rings
        face = ring.wall.weight == 1.0
        printed = moved(ring, pattern, layer_coordinate=float(layer.index))[:, 1][face]
        drawn = np.interp(
            ring.wall.along_mm[face], plan.tile_bottom(row) + up, field[layer.index, column]
        )
        assert np.allclose(printed, drawn, atol=0.05)


def test_a_turn_changes_neither_the_room_a_weave_needs_nor_its_slider() -> None:
    from clayline.wall_pattern import SWING_TOLERANCE_MM, amplitude_most, wall_swing

    plan = wall()
    sizes = {"wall_w": plan.wall_w, "wall_h": plan.wall_h, "layer_mm": LAYER}
    plain = weave(amplitude=2.5)
    for rotate_deg in (17.0, 90.0, -135.0):
        assert pattern_swing(turned(plain, rotate_deg)) == pattern_swing(plain)
        assert wall_swing(turned(plain, rotate_deg), **sizes) == pytest.approx(
            wall_swing(plain, **sizes), abs=SWING_TOLERANCE_MM
        )
        assert amplitude_most(turned(plain, rotate_deg), 4.0, 6.0, 9.0, **sizes) == (
            amplitude_most(plain, 4.0, 6.0, 9.0, **sizes)
        )


def test_skip_layers_counts_each_tiles_own_layers_when_turned() -> None:
    plan = wall(columns=2, rows=1)
    base = turned(weave(), 40.0)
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
        assert not first.any()
        assert changed[int((left + 2.5 * LAYER) / cell)]


def test_a_turned_weave_on_tiles_standing_on_their_bottom_edge_is_the_same_wave() -> None:
    plan = wall(columns=2, rows=2, stand_on="bottom")
    pattern = turned(weave(amplitude=2.0, wavelength=23.0, twist=0.13), 30.0)
    turn = np.radians(30.0)
    middle_x, middle_y = plan.wall_w / 2.0, plan.wall_h / 2.0
    shifts = set()
    for row in range(2):
        for column in range(2):
            sliced = sliced_tile(plan, row, column)
            for layer in sliced.layers[::9]:
                (ring,) = layer.rings
                face = ring.wall.weight == 1.0
                # Each sample has its own place across the wall, counted in
                # layers as Twist counts it: the wall's own place less one
                # shift that is the same on every tile and layer.
                across = ring.wall.layer_offset_each + layer.index
                shifts.add(round(float(np.mean(ring.wall.across_each_mm - across * LAYER)), 6))
                up = (
                    middle_y
                    + (ring.wall.along_mm - middle_y) * np.cos(turn)
                    - (across * LAYER - middle_x) * np.sin(turn)
                )
                wanted = 2.0 * np.asarray(evaluate_curve(pattern.wave, up / 23.0 + across * 0.13))
                got = moved(ring, pattern, layer_coordinate=float(layer.index))[:, 1]
                assert np.allclose(got[face], wanted[face], atol=1e-9)
    assert len(shifts) == 1


def test_a_turned_weave_counts_the_waves_one_layer_of_a_tile_meets() -> None:
    from clayline.wave import settings_wave_count

    for stand_on in ("left", "bottom"):
        plan = wall(columns=2, rows=1, stand_on=stand_on)
        (ring,) = sliced_tile(plan, 0, 1).layers[6].rings
        unturned = weave(wavelength=20.0)
        if stand_on == "left":
            # Unturned, the count it always was: how many fit up the tile.
            assert settings_wave_count(ring, unturned.settings) == (
                float(np.ptp(ring.wall.along_mm)) / 20.0
            )
        for rotate_deg in (30.0, 90.0, -135.0):
            pattern = turned(unturned, rotate_deg)
            count = settings_wave_count(ring, pattern.settings)
            # As many waves as the layer's wave runs through, as it is laid.
            phase = modulate_ring(ring, pattern, layer_coordinate=6.0).wave_phase
            assert count == pytest.approx(float(np.ptp(phase)), abs=1e-9)
        if stand_on == "left":
            # A quarter turn lays one crest or trough all the way up a layer.
            assert settings_wave_count(ring, turned(unturned, 90.0).settings) == pytest.approx(
                0.0, abs=1e-9
            )


def test_the_pattern_preview_draws_a_turned_weave_on_a_tile_as_its_face_lays_it() -> None:
    from clayline.webui.weave_payload import unrolled_pattern_payload

    plan = wall(columns=2, rows=1)
    sliced = sliced_tile(plan, 0, 1)
    pattern = turned(weave(amplitude=2.0, wavelength=20.0, twist=0.05), 60.0)
    rows = unrolled_pattern_payload(sliced, pattern, layer_count=12)["layers"]
    assert len(rows) > 3
    for row in rows:
        (ring,) = sliced.layers[row["layer"] - 1].rings
        laid = modulate_ring(ring, pattern, layer_coordinate=float(row["layer"] - 1))
        x = np.asarray(row["x_mm"]) / ring.circumference
        expected = 2.0 * np.interp(x, ring.u, laid.wave_values)
        # Where the face lies, the row is the layer as it prints.
        face = np.interp(x, ring.u, ring.wall.weight) == 1.0
        assert face.sum() > 10
        assert np.allclose(np.asarray(row["displacement_mm"])[face], expected[face], atol=0.05)


def test_the_pattern_preview_draws_a_turned_second_weave_on_a_tile_as_its_face_lays_it() -> None:
    from clayline.weave_models import ExtraWeave
    from clayline.webui.weave_payload import unrolled_pattern_payload

    plan = wall(columns=2, rows=1)
    sliced = sliced_tile(plan, 0, 1)
    second = ExtraWeave(
        wave=preset_pattern("sine").wave, amplitude=0.8, wavelength=11.0, rotate_deg=-40.0
    )
    pattern = replace(turned(weave(amplitude=2.0, wavelength=20.0), 25.0), extra_weaves=(second,))
    rows = unrolled_pattern_payload(sliced, pattern, layer_count=12)["layers"]
    assert len(rows) > 3
    for row in rows:
        (ring,) = sliced.layers[row["layer"] - 1].rings
        # Both weaves together, as the layer prints: how far the face moves out.
        printed = moved(ring, pattern, layer_coordinate=float(row["layer"] - 1))[:, 1]
        x = np.asarray(row["x_mm"]) / ring.circumference
        face = np.interp(x, ring.u, ring.wall.weight) == 1.0
        assert face.sum() > 10
        expected = np.interp(x, ring.u, printed)
        # The print's points lie a millimetre apart, so a short wave's crest
        # sags a few hundredths between them; laid without its turn this second
        # weave misses by more than its whole Amplitude.
        assert np.allclose(np.asarray(row["displacement_mm"])[face], expected[face], atol=0.1)
