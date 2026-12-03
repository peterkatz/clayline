"""What the Draw page is told about stretches the line lays twice.

Pete, 2026-12-03: lines drawn on top of each other are one line, and the
sliced view shows the stretches the nozzle goes back over.  These build the
page's trace from hand-made motions, so no slicing is involved.
"""

from __future__ import annotations

from types import SimpleNamespace

from clayline.emit import EmissionMotion, EmissionPoint
from clayline.models import Move, MoveKind
from clayline.webui.app import _laid_twice_summary, _prepared_trace_payload


def _motion(x: float, y: float, twice: bool, *, layer: int = 0) -> EmissionMotion:
    metadata = (("times_laid", 2),) if twice else ()
    move = Move(
        MoveKind.PRINT,
        0,
        layer,
        "s0",
        x=x,
        y=y,
        z=0.0,
        flow_multiplier=0.5 if twice else 1.0,
        metadata=metadata,
    )
    return EmissionMotion(
        point=EmissionPoint(x, y, 0.0),
        command="G1",
        extrude=True,
        area_mm2=1.0,
        feed_mm_s=40.0,
        kind=MoveKind.PRINT,
        page=0,
        layer=layer,
        stroke="s0",
        source_move=move,
    )


def _payload(motions: list[EmissionMotion]) -> dict:
    prepared = SimpleNamespace(events=motions, initial_point=EmissionPoint(0.0, 0.0, 0.0))
    return _prepared_trace_payload(
        prepared, passes=1, layer_height=1.5, pass_labels=["Pass 1 of 1"], page_names=["a"]
    )


def test_a_job_with_nothing_laid_twice_has_no_new_key() -> None:
    trace = _payload([_motion(10, 0, False), _motion(20, 0, False)])
    assert "laid_twice" not in trace["meta"]
    assert all(len(move) == 9 for move in trace["moves"])
    assert _laid_twice_summary(trace) is None


def test_stretches_laid_twice_are_named_by_move_runs() -> None:
    # out along 20 mm of line and straight back over it: two walks of one stretch.
    motions = [
        _motion(10, 0, False),
        _motion(20, 0, True),
        _motion(30, 0, True),
        _motion(20, 0, True),
        _motion(10, 0, True),
        _motion(40, 0, False),
    ]
    trace = _payload(motions)
    # Same nine columns as ever; the fact rides in meta.
    assert all(len(move) == 9 for move in trace["moves"])
    assert trace["meta"]["laid_twice"] == [[1, 4]]
    summary = _laid_twice_summary(trace)
    # The run turns straight back at move 2, so it counts as two walks of one
    # stretch, 20 mm long.
    assert summary == {"stretches": 1, "mm_per_layer": 20.0}


def test_separate_runs_count_once_per_pair_of_walks() -> None:
    motions = [
        _motion(10, 0, True),
        _motion(20, 0, True),
        _motion(20, 10, False),
        _motion(10, 10, False),
        _motion(10, 0, False),
        _motion(20, 0, True),
    ]
    trace = _payload(motions)
    assert trace["meta"]["laid_twice"] == [[0, 1], [5, 5]]
    summary = _laid_twice_summary(trace)
    assert summary == {"stretches": 1, "mm_per_layer": 15.0}


def test_the_slice_tells_the_page_the_speed_those_stretches_run_at() -> None:
    # The page words the clay and speed from this, so they follow the printer
    # profile's multiple instead of always saying half (review, 2026-12-03).
    import asyncio

    import httpx

    import clayline.webui.app as webui

    def square(x: float) -> str:
        corners = f"M{x},60 L{x + 80},60 L{x + 80},140 L{x},140 Z"
        return f'<path d="{corners}" fill="none" stroke="black"/>'

    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="300mm" height="200mm" '
        f'viewBox="0 0 300 200">{square(10)}{square(90)}{square(170)}</svg>'
    )

    async def slice_it() -> httpx.Response:
        transport = httpx.ASGITransport(app=webui.create_app())
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.post(
                "/api/slice",
                json={"files": [{"name": "squares.svg", "svg": svg}]},
                headers={"Origin": "http://testserver"},
            )

    response = asyncio.run(slice_it())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["laid_twice"]["speed"] == 2.0
    assert body["laid_twice"]["stretches"] >= 1
    assert "; shared_line_speed=2\n" in body["gcode"]
