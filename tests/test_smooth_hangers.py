"""Smooth hexagons can carry level grooves on sloping print layers."""

import json
from dataclasses import replace

import numpy as np
import pytest
import shapely
import trimesh
from test_tess_view3d_shaped_backs import _DRAW, _node
from weave_page_rig import STATIC

from clayline import relief_tiles as rt
from clayline import shaped_hangers as sh
from clayline import shaped_tiles as st
from clayline.webui.tessellations_work import Tessellations


def wall():
    return {
        "blank": {"height_mm": 609.6},
        "job": {
            "wall_width_mm": 914.4,
            "columns": 6,
            "rows": 5,
            "shape": "hexagon",
            "design": "cleat",
            "tile_sizes": "smooth",
            "grow_point": [0.49, 0.529, 0.123],
            "smooth_fit": True,
            "rail_thickness_mm": 14,
            "rail_height_mm": 24,
        },
    }


def test_each_level_and_rail_fits_the_selected_hardware(tmp_path):
    studio = Tessellations()
    request = wall()
    plan, _ = studio._wall(request)
    larger = {**request["job"], "rail_thickness_mm": 19, "rail_height_mm": 38}
    original, _ = studio._wall({**request, "job": larger})
    assert original.ok and plan.ok and original.tiles == plan.tiles
    assert len(plan.tiles) == 100 and len(rt.rail_pieces(original)) == 1
    rails = {r["tile"]: r for r in rt.rail_pieces(plan)}
    assert len(rails) == 53
    preview = studio.surface(request)
    assert preview["ok"] and len(preview["rail"]["pieces"]) == len(rails)
    probes = {}
    for index, tile in enumerate(plan.tiles):
        profile = sh.groove_on_wall(plan.job, tile, plan.grow)
        assert (profile is not None) == (tile.name in rails)
        if profile is None:
            continue
        rail = rails[tile.name]
        left = rail["left_fired"]
        right = left + rail["width_fired"]
        top = rail["top_edge_fired"]
        polygon = shapely.Polygon(tile.outline)
        assert polygon.buffer(1e-6).covers(shapely.box(left, top - 24, right, top))
        assert left <= polygon.centroid.x <= right
        assert right - left >= 4 * plan.job.coil_mm
        probes[index] = [
            [x, top - below]
            for x in (left + 1, (left + right) / 2, right - 1)
            for below in (2, 9, 15, 23.5)
        ]

    # Look through the actual 3D solids along the wood, including the
    # notched end at r05c12, where the rear used to be drawn flat.
    (tmp_path / "answers.json").write_text(json.dumps({"smooth": preview}))
    (tmp_path / "probes.json").write_text(json.dumps({"smooth": probes}))
    seen = _node(
        _DRAW,
        str(STATIC / "tess-view3d.js"),
        str(tmp_path / "answers.json"),
        str(tmp_path / "probes.json"),
    )["smooth"]
    for index in probes:
        solid = seen["tiles"][index]
        assert solid["open"] == solid["flat"] == solid["backward"] == 0
        assert len(solid["alone"]) == len(probes[index])
        assert all(len(hits) >= 2 and hits[-2] >= 14 - 1e-4 for hits in solid["alone"])


@pytest.mark.parametrize("edge", ["left", "right"])
@pytest.mark.parametrize("design", ["cleat", "ledge"])
def test_the_exported_groove_stays_level_on_every_print_chord(edge, design):
    request = wall()
    request["job"].update(stand_on=edge, design=design, shrinkage_percent=8)
    plan, _ = Tessellations()._wall(request)
    assert plan.ok and plan.job.design == design
    rails = {r["tile"]: r for r in rt.rail_pieces(plan)}
    sloped = [t for t in plan.tiles if t.name in rails and t.edge == edge]
    tile = max(sloped, key=lambda t: abs(t.angle - round(t.angle / 90) * 90))
    assert abs(tile.angle - round(tile.angle / 90) * 90) > 1
    profile = sh.groove_on_wall(plan.job, tile, plan.grow)
    if edge == "right":
        profile = profile[::-1]
    mesh = rt.build_tile(plan, tile.row, tile.column)
    assert trimesh.Trimesh(mesh.vertices, mesh.faces, process=False).is_volume
    levels = np.unique(mesh.vertices[:, 2])
    loops = mesh.vertices.reshape(len(levels), -1, 3)
    assert shapely.is_valid(shapely.polygons(loops[:, :, :2])).all()
    path = loops[:, 1 : len(profile) + 1, :]
    _, y = st.tile_wall_places(tile, path[:, :, 0], path[:, :, 2])
    assert np.max(np.abs(y - profile[:, 0])) < 1e-7
    assert np.max(np.abs(path[:, :, 1] - profile[:, 1])) < 1e-7
    step = np.abs(np.diff(path[:, 0, 0]) / np.diff(levels)) * plan.job.layer_mm
    assert step.max() <= st.lean_reach(plan.job) + 1e-9
    # Reducing the allowed step must invalidate the groove even on the
    # same cached outline. Tilted pieces in stepped layouts stay flat.
    strict = replace(plan.job, lean_coils=0.001)
    assert sh._groove(strict, tile, plan.grow) is None
    assert sh._groove(replace(plan.job, tile_sizes="steps"), tile, plan.grow) is None
