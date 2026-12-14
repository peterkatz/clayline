"""A Smooth wall reads its artwork at each sample, even within one sloping coil."""

from dataclasses import replace

import numpy as np
import pytest
from test_tessellations_smooth_shapes import start_wall
from test_wall_pattern import _wall_field_spy, placed_once, sliced_tile, weave

from clayline import relief_tiles
from clayline.same_pattern import mark_skips
from clayline.wave import evaluate_curve, modulate_ring
from clayline.weave_analysis import weave_rhythm


def test_smooth_rail_suggestion_matches_the_new_plan_without_changing_the_layout():
    from clayline.webui.tessellations_work import Tessellations

    studio = Tessellations()
    job = dict(
        wall_width_mm=914.4,
        columns=6,
        rows=5,
        shape="hexagon",
        tile_sizes="smooth",
        grow_point=[0.49, 0.529, 0.123],
        smooth_fit=True,
        design="cleat",
        rail_height_mm=38,
        rail_thickness_mm=19,
        coil_mm=5,
        layer_mm=1.5,
        joint_mm=3,
    )
    request = {"blank": {"height_mm": 609.6}, "job": job, "picture": False}
    before = studio.plan(request)
    assert before["ok"], before["problems"]
    assert len(before["tiles"]) == 100
    assert len(before["backing"]["missing"]) == 99
    option = before["backing"]["shorter_rail"]
    assert option == {"height_mm": 24, "thickness_mm": 14, "fits": 53}
    assert (job["rail_height_mm"], job["rail_thickness_mm"]) == (38, 19)
    job.update(rail_height_mm=option["height_mm"], rail_thickness_mm=option["thickness_mm"])
    after = studio.plan(request)
    assert after["ok"] and "shorter_rail" not in after["backing"]
    assert [t["outline_mm"] for t in before["tiles"]] == [t["outline_mm"] for t in after["tiles"]]
    assert len(after["tiles"]) - len(after["backing"]["missing"]) == option["fits"]
    grid = studio.surface(request)
    assert len(grid["rail"]["pieces"]) == option["fits"]
    assert sum(len(t["back_mm"]) > 2 for t in grid["tiles"]) == option["fits"]


@pytest.fixture(scope="module", params=["r03c03", "r01c06"])
def sloping_piece(request):
    # Opposite edges on the upper-left and lower-right of the same wall.
    plan = start_wall(shape="hexagon", design="flat")
    assert plan.ok, plan.problems
    tile = next(tile for tile in plan.tiles if tile.name == request.param)
    assert tile.angle is not None and abs(tile.angle - 90 * round(tile.angle / 90)) > 1
    mesh = relief_tiles.build_tile(plan, tile.row, tile.column)
    sliced = sliced_tile(plan, tile.row, tile.column)
    # Project the outline onto the tile's two bed axes independently of
    # the frame written in the file. The cutter centres the mesh on the bed.
    angle = np.deg2rad(tile.angle)
    c, s = np.cos(angle), np.sin(angle)
    basis = np.array([[c, s], [s, -c]])
    origin = (np.asarray(tile.outline) @ basis).min(axis=0)
    x_shift = mesh.vertices[:, 0].min() - sliced.bounds.min_x
    for layer in sliced.layers[1:-1:5]:
        (ring,) = layer.rings
        along = ring.points[:, 0] + x_shift
        rise = np.full_like(along, (layer.index + 0.5) * plan.job.layer_mm)
        xy = (np.column_stack((along, rise)) + origin) @ basis
        # The tile note carries thousandths of a degree and a millimetre.
        np.testing.assert_allclose(ring.wall.across_each_mm, xy[:, 0], atol=0.002)
        np.testing.assert_allclose(ring.wall.along_mm, xy[:, 1], atol=0.002)
    # Draw only this piece, keeping the full wall's coordinates and dimensions.
    return replace(plan, tiles=(tile,)), sliced


def _expected(plan, pattern, effect, x, y):
    if effect == "image_skip":
        # The single image is white at upper left, black at lower right.
        assert np.all((x < plan.wall_w / 2) == (y > plan.wall_h / 2))
        base = np.where(x < plan.wall_w / 2, 1.0, -1.0)
    else:
        phase = y / 48 + 0.1 * (x / plan.job.layer_mm - 0.5)
        base = np.asarray(evaluate_curve(pattern.wave, phase))
    if effect == "swell":
        scale = 1 - 0.65 * (1 - np.cos(2 * np.pi * 8 * x / plan.wall_w)) / 2
    else:
        # A two-layer smoothstep fade sampled at the coil middles,
        # then a gap of three. Count from the left edge of the wall.
        index = np.floor(x / plan.job.layer_mm + 0.01).astype(int)
        band = np.array([0.15625, 0.84375, 1, 0.84375, 0.15625, 0, 0, 0])
        scale = band[(index - 3) % 8]
    return base * scale, scale


@pytest.mark.parametrize("effect", ["swell", "weave_skip", "image_skip"])
def test_print_and_preview_follow_the_wall_through_a_sloping_layer(
    sloping_piece, effect, monkeypatch
):
    plan, sliced = sloping_piece
    skip = dict(
        layer_skip_enabled=True,
        layer_skip_start=3,
        layer_skip_on=5,
        layer_skip_off=3,
        fade_in_layers=2,
        fade_out_layers=2,
    )
    if effect == "image_skip":
        pattern = placed_once(plan, amplitude=1.0, **skip)
    else:
        pattern = weave(amplitude=1.0, wavelength=48, twist=0.1)
        settings = (
            dict(swell_axis="up", swell_mode="cyclic", swell_amount=0.65, swell_repeats=8)
            if effect == "swell"
            else skip
        )
        pattern = replace(pattern, settings=replace(pattern.settings, **settings))
    pattern = mark_skips(pattern, ("wall",), ("wall",))
    rhythm = weave_rhythm(sliced, pattern).weave_one
    crossed = False
    for layer in sliced.layers[1:-1:5]:
        (ring,) = layer.rings
        face = ring.wall.weight == 1
        x = ring.wall.across_each_mm[face]
        y = ring.wall.along_mm[face]
        wanted, scale = _expected(plan, pattern, effect, x, y)
        crossed |= np.ptp(scale) > 0.1
        printed = modulate_ring(
            ring,
            pattern,
            layer_coordinate=float(layer.index),
            pattern_scale=1.0 if rhythm is None else rhythm[layer.index],
        )
        move = (printed.points - ring.points)[face, 1]
        np.testing.assert_allclose(move, wanted, atol=1e-9)
    assert crossed

    # The preview samples each layer on a different grid. Compare its field
    # before smoothing over the bead and averaging layers for the display.
    calls = _wall_field_spy(monkeypatch)
    relief_tiles.wall_look(plan, max_cells=4000, pattern=pattern)
    ((asked, preview),) = calls
    x, y = asked["places"]
    inside = (y >= 0) & (y <= plan.wall_h)
    wanted, _ = _expected(plan, pattern, effect, x[inside], y[inside])
    np.testing.assert_allclose(preview[inside], wanted, atol=1e-9)


def test_smooth_horizontal_print_uses_the_same_wall_axis_as_sloping_neighbors():
    from clayline.weave_models import CurvePoint

    plan = start_wall(shape="rectangle", design="flat")
    tile = next(t for t in plan.tiles if t.angle is not None and t.angle % 180 == 0)
    sliced = sliced_tile(plan, tile.row, tile.column)
    ring = sliced.layers[len(sliced.layers) // 2].rings[0]
    pattern = weave(amplitude=1)
    constant = (CurvePoint(0, 1), CurvePoint(0.5, 1))
    settings = replace(
        pattern.settings,
        wall_rhythm=True,
        layer_skip_enabled=True,
        layer_skip_on=4,
        layer_skip_off=2,
    )
    pattern = replace(pattern, wave=constant, settings=settings)
    field = modulate_ring(ring, pattern)
    face = ring.wall.weight == 1
    x = ring.wall.across_each_mm[face]
    active = np.floor(x / plan.job.layer_mm + 0.01) % 6 < 4
    assert active.any() and not active.all()
    np.testing.assert_allclose((field.points - ring.points)[face, 1], active)


@pytest.mark.parametrize("extra", [False, True])
def test_wall_bands_gate_printed_flow_at_both_ends_of_each_segment(sloping_piece, extra):
    from clayline.form_stack import _ring_path
    from clayline.weave_models import CurvePoint, ExtraWeave

    plan, sliced = sloping_piece
    ring = sliced.layers[len(sliced.layers) // 2].rings[0]
    track = (CurvePoint(0, 1.2), CurvePoint(0.5, 1.2))
    skip = dict(layer_skip_enabled=True, layer_skip_on=2, layer_skip_off=2, wall_rhythm=True)
    pattern = weave(amplitude=0)
    if extra:
        pattern = replace(pattern, extra_weaves=(ExtraWeave(extrusion=track, **skip),))
    else:
        pattern = replace(pattern, extrusion=track, settings=replace(pattern.settings, **skip))
    modulated = modulate_ring(ring, pattern)
    path = _ring_path(ring, modulated, pattern, seam_index=0)
    on = np.floor(ring.wall.across_each_mm / plan.job.layer_mm + 0.01) % 4 < 2
    face = ring.wall.weight == 1
    inside = face[1:] & face[:-1]
    scale = (on[1:].astype(float) + on[:-1].astype(float)) / 2
    assert set(scale[inside]) == {0, 0.5, 1}
    flows = np.array([p.flow for p in path.points[1:]])
    np.testing.assert_allclose(flows[inside], 1 + 0.2 * scale[inside])


@pytest.fixture
def smooth_project():
    from test_tessellations_patterns import weave as sent_weave

    job = dict(
        wall_width_mm=360,
        columns=4,
        rows=2,
        design="flat",
        shape="hexagon",
        tile_sizes="smooth",
        grow_point=[0.5, 0.5, 1 / 3],
    )
    pattern = sent_weave(
        amplitude=0.6,
        wavelength=160,
        layer_skip_enabled=True,
        layer_skip_on=5,
        layer_skip_off=3,
        layer_skip_start=3,
        layer_skip_end=5,
        fade_in_layers=2,
        fade_out_layers=2,
        swell_axis="up",
        swell_mode="cyclic",
        swell_repeats=8,
        swell_amount=0.65,
    )
    return {"blank": {"height_mm": 180}, "job": job, "pattern": pattern, "picture": False}


def test_smooth_project_with_no_previous_skip_choice_matches_per_ring(smooth_project, monkeypatch):
    from clayline import wall_pattern
    from clayline.webui.tessellations_work import Tessellations

    studio = Tessellations()
    plan = studio.plan(smooth_project)
    assert plan["ok"], plan["problems"]
    assert not any("Skip layers" in w for w in plan["warnings"])
    assert plan["lay"]["weaves"][0]["along"]
    for tile in plan["lay"]["tiles"].values():
        assert tile["wall_lay"]["skips"]["weaves"] == ["wall"]
    with monkeypatch.context() as check:

        def no_rings(*args, **kwargs):
            pytest.fail("Smooth wall bands should be sampled together")

        check.setattr(wall_pattern, "modulate_ring", no_rings)
        fast = studio.surface(smooth_project)
        assert fast["ok"] and fast["heights"]
    monkeypatch.setattr(wall_pattern, "_preview_depth", lambda *args: False)
    assert studio.surface(smooth_project) == fast


def test_export_matches_the_wall_bands_handed_to_mesh_mode(smooth_project, tmp_path):
    from fastapi.testclient import TestClient
    from test_tessellations_same_pattern import mesh_mode_prints, moves, planned, saved, tile_handed

    from clayline.webui.app import create_app

    with TestClient(create_app()) as client:
        plan = planned(client, smooth_project)
        # A turned hexagon. Smooth tiles have no lattice steps, so the
        # editor sends the wall count alone when opening it in Mesh Mode.
        name = "r01c03"
        body, steps = tile_handed(client, smooth_project, plan, name)
        assert steps is None
        skips = plan["lay"]["tiles"][name]["wall_lay"]["skips"]
        _, folder = saved(client, tmp_path, smooth_project)
        stem = f"{plan['stem']}-{name}"
        printed = moves((folder / f"{stem}.gcode").read_bytes())
        args = (client, f"{stem}.obj", body, smooth_project["pattern"])
        assert moves(mesh_mode_prints(*args, wall_lay={"skips": skips})) == printed
        assert moves(mesh_mode_prints(*args)) != printed
