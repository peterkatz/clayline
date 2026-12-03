"""The drawing surface's live readout for lines drawn on top of each other.

Pete, 2026-12-03: lines that lie on top of each other become one line.  The
readout's count must say so while the artist draws, before any slice.  These
run the real draw-core.js under node, like test_draw_core.py.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "src" / "clayline" / "webui" / "static" / "draw-core.js"


def _run(script: str) -> dict[str, object]:
    prelude = (
        'const assert = require("node:assert/strict");'
        f"const core = require({json.dumps(str(MODULE))});"
        "const line = (a, b, c, d) => core.createStroke([{x: a, y: b}, {x: c, y: d}], [0], false);"
        "const square = (x, y, s) => core.createStroke("
        "[{x, y}, {x: x + s, y}, {x: x + s, y: y + s}, {x, y: y + s}], [0, 0, 0, 0], true);"
        "const count = (strokes, opts = {}) => {"
        " const doc = core.createDocument({width: 381, height: 381});"
        " strokes.forEach((s) => core.addStroke(doc, s));"
        " const c = core.continuity(doc, {bead: 5, overlap: 0.2, weldTol: 0.25, ...opts});"
        " return [c.strokes, c.travels]; };"
    )
    done = subprocess.run(
        ["node", "-e", prelude + script],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(done.stdout)


def test_the_readout_counts_lines_on_top_of_each_other_as_one() -> None:
    result = _run(
        """
        console.log(JSON.stringify({
          squares: count([square(40, 100, 80), square(120, 100, 80)]),
          openPair: count([line(40, 100, 80, 100), line(40, 101, 80, 101)]),
          farPair: count([line(40, 100, 80, 100), line(40, 110, 80, 110)]),
          shortPair: count([line(40, 100, 52, 100), line(40, 101, 52, 101)]),
          steepCross: count([line(40, 100, 140, 100), line(90, 50, 90, 150)]),
          backAlong: count([core.createStroke(
            [{x: 40, y: 100}, {x: 120, y: 100}, {x: 40, y: 100.5}], [0, 0], false)]),
        }));
        """
    )
    assert result["squares"] == [1, 0]
    assert result["openPair"] == [1, 0]
    assert result["farPair"] == [2, 1]
    assert result["shortPair"] == [2, 1]
    # A line crossing another's middle at a steep angle stays a separate stroke.
    assert result["steepCross"] == [2, 1]
    assert result["backAlong"] == [1, 0]


def test_the_readout_follows_edits_after_answering_once() -> None:
    # The readout remembers the last answer while nothing changes; moving,
    # adding or removing a line must still change the count straight away.
    result = _run(
        """
        const opts = {bead: 5, overlap: 0.2, weldTol: 0.25};
        const doc = core.createDocument({width: 381, height: 381});
        const first = line(40, 100, 80, 100);
        const second = line(40, 101, 80, 101);
        core.addStroke(doc, first);
        core.addStroke(doc, second);
        const read = () => { const c = core.continuity(doc, opts); return [c.strokes, c.travels]; };
        const together = read();
        const again = read();
        core.moveAnchor(second, 0, {x: 40, y: 120});
        core.moveAnchor(second, 1, {x: 80, y: 120});
        const apart = read();
        core.moveAnchor(second, 0, {x: 40, y: 101});
        core.moveAnchor(second, 1, {x: 80, y: 101});
        const back = read();
        const thinner = core.continuity(doc, {...opts, bead: 1});
        const narrow = [thinner.strokes, thinner.travels];
        const wide = read();
        core.removeStroke(doc, second);
        core.addStroke(doc, line(40, 200, 80, 200));
        const swapped = read();
        console.log(JSON.stringify({together, again, apart, back, narrow, wide, swapped}));
        """
    )
    assert result["together"] == [1, 0]
    assert result["again"] == [1, 0]
    assert result["apart"] == [2, 1]
    assert result["back"] == [1, 0]
    # A thinner coil makes the same two lines too far apart to share.
    assert result["narrow"] == [2, 1]
    assert result["wide"] == [1, 0]
    # Same number of lines, but one swapped for a line far away.
    assert result["swapped"] == [2, 1]


# Two lines side by side for a while, each then turning away from the other.
# The turning legs stay near the other line's corner without running alongside
# it, so they must not count towards the three coil widths (found 2026-12-03).
_SIDE_BY_SIDE = {
    f"legs{length}": (
        [(0, -8), (0, 0), (length, 0), (length, -8)],
        [(0, 10), (0, 0.5), (length, 0.5), (length, 10)],
        False,
    )
    for length in (11, 14, 16, 20)
} | {
    f"squares{length}": (
        [(0, 0), (20, 0), (20, 20), (0, 20)],
        [(20.5, 20 - length), (40, 20 - length), (40, 40), (20.5, 40)],
        True,
    )
    for length in (12, 16)
}


def test_the_readout_and_the_planner_agree_on_short_stretches_side_by_side() -> None:
    from clayline.models import Point, Polyline, Provenance
    from clayline.plan import _merge_shared_lines

    cases = json.dumps(_SIDE_BY_SIDE)
    readout = _run(
        f"""
        const out = {{}};
        for (const [name, [a, b, shut]] of Object.entries({cases})) {{
          const make = (pts) => core.createStroke(
            pts.map(([x, y]) => ({{x: x + 50, y: y + 50}})),
            (shut ? pts : pts.slice(1)).map(() => 0), shut);
          out[name] = count([make(a), make(b)], {{kiss: false}});
        }}
        console.log(JSON.stringify(out));
        """
    )
    provenance = Provenance("side-by-side", None, 0)
    for name, (first, second, shut) in _SIDE_BY_SIDE.items():
        lines = tuple(
            Polyline(tuple(Point(x + 50.0, y + 50.0) for x, y in points), provenance, shut)
            for points in (first, second)
        )
        _merged, shared = _merge_shared_lines(lines, 5.0)
        planner_joins = bool(shared)
        assert (readout[name] == [1, 0]) is planner_joins, name
    assert readout["legs11"] == [2, 1]
    assert readout["legs14"] == [2, 1]
    assert readout["legs16"] == [1, 0]
    assert readout["squares12"] == [2, 1]
    assert readout["squares16"] == [1, 0]
