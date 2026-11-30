"""Invalid base departures are rejected before an expensive height solve."""

from types import SimpleNamespace

import numpy as np
import pytest
from shapely.geometry import LineString, Polygon

import clayline.support_geometry as geometry
from clayline.models import Move, MoveKind
from clayline.profiles import load_profile
from clayline.support_models import SupportSettings


def test_base_crossing_the_wall_never_runs_the_height_solver(monkeypatch):
    angles = np.linspace(0, 2 * np.pi, 65)
    xy = 205 + 20 * np.column_stack((np.cos(angles), np.sin(angles)))
    xy[-1] = xy[0]
    course = SimpleNamespace(
        ring=SimpleNamespace(z=6.2),
        wall=LineString(xy),
        outline=Polygon(xy),
        xy=xy,
        z=np.linspace(6.2, 7.44, len(xy)),
    )
    anchor = Move(MoveKind.PRINT, 0, 4, "wall", x=225.0, y=205.0, z=6.2)
    artwork = SimpleNamespace(
        sliced=SimpleNamespace(bead_width=4.13, layer_height=1.24),
        pattern=SimpleNamespace(settings=SimpleNamespace(overlap_fraction=0.2)),
    )
    # A simple annular departure folds through the opposite sculpture wall.
    # This XY crossing cannot be repaired by changing its height schedule.
    monkeypatch.setattr(
        geometry,
        "_outer_arc",
        lambda *args, **kwargs: np.array(((225, 204), (185, 205), (225, 206)), dtype=float),
    )

    def unexpected_solver(*args, **kwargs):
        pytest.fail("An invalid XY departure reached the height solver")

    monkeypatch.setattr(geometry, "_limit_footing_descent", unexpected_solver)
    with pytest.raises(geometry.SupportRoutingError, match="would cross clay already laid here"):
        geometry._foot_route_at(
            course,
            anchor,
            course.outline,
            np.array((1.0, 0.0)),
            1.0,
            artwork,
            SupportSettings(enabled=True),
            load_profile("potterbot-xl"),
            0.5,
            1.0,
            geometry._FOOT_ROUTE_PARAMETERS[0],
            limit_footing_descent=True,
        )
