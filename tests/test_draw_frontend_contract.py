"""What the shipped artifact SAYS about drawing on the bed.

Every claim here is checkable without a browser: the four ways in of PRD §4a
exist in markup a ``script-src 'self'`` page will actually run, the strings that
assumed an SVG must arrive from outside are gone, and every control the drawing
surface added tells the artist what happens to the clay rather than what happens
in the engine (interface charter, "the standing tests").

The gate deliberately reads the *file*, not a running page: a tooltip that
exists only in a comment, an id the shell queries but the markup never defines,
or an inline handler the CSP will silently drop are all defects this catches
before the app is opened.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "clayline" / "webui" / "static"
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
APP = (STATIC / "app.js").read_text(encoding="utf-8")
SHELL = (STATIC / "draw.js").read_text(encoding="utf-8")
CSS = (STATIC / "app.css").read_text(encoding="utf-8")
STORE = (STATIC / "reference-store.js").read_text(encoding="utf-8")

# The drawing surface's own controls, and the tooltip each one carries.  Quoted
# in full because the exact sentence is the deliverable: the charter's standing
# test is that a potter who has never met the developers understands it in one
# read, and half a sentence cannot be judged.
DRAW_TOOLTIPS = {
    "startDrawingButton": (
        "Open the bed as a drawing surface: tap points, drag to draw freely, "
        "pull a line to bend it. Nothing plans until you Slice."
    ),
    "addSvgsButton": ("Add a drawing you already have. Each one prints as its own pass."),
    "newDrawingButton": (
        "Start an empty pass and draw it straight onto the bed, in millimetres, at coil width."
    ),
    "drawCoilField": (
        "Coil width (mm). The line you draw is the centre of a coil this wide — "
        "width is flow, not the hole. The same control as the rail's."
    ),
    "drawDoneButton": (
        "Finish the drawing and go back to the sliced path. "
        "Edits are already kept — slice again before export."
    ),
    # The one quiet disclosure, and everything the header had no room for.
    "drawTrayButton": (
        "Show the rest of the drawing tools: how many sides a shape has, mirroring and "
        "repeating lines around a centre, and how wide a rounded corner is in millimetres."
    ),
    "drawSidesField": (
        "How many sides the shape has, three to twelve. More sides means gentler corners, "
        "so the head barely slows as it lays the coil."
    ),
    "drawSmoothField": (
        "Relaxes a wobbly freehand or imported line, up to this many millimetres of drift. "
        "Corners you meant stay corners. Slide to preview, let go to keep — one undo step — "
        "and the slider comes back to rest."
    ),
    "drawMirrorButton": (
        "Drag a line across the bed and every line in this drawing is laid again on the far "
        "side of it. The copies are ordinary lines: where they touch, they print as one stroke."
    ),
    "drawRepeatButton": (
        "Lays the same lines around a centre, so a rosette prints as one continuous stroke "
        "where the copies touch. Click the bed to plant the centre."
    ),
    "drawCopiesField": (
        "How many repeats go around the centre, counting the one you drew. "
        "Six lays a rosette of six arms on the bed. This repeats the shape across the bed — "
        "it does not stack passes."
    ),
    "drawCornerField": (
        "How wide a rounded corner is, in millimetres. Leave it empty and each corner takes "
        "the widest bend its own lines have room for; anything tighter than the nozzle can "
        "turn reads straight back as a curve too tight."
    ),
    "drawFixButton": (
        "Replaces the kink with a bend the head can walk, so it stops piling clay where it "
        "used to stop dead and pivot. With Lines out you can also click one corner on the bed."
    ),
    # Fill (2026-10-01): the visible way to F.  It names the shortcut, because
    # F alone "won't be intuitive" (Pete).
    "drawFillButton": (
        "Fill a closed area with coil, the way a cup bottom is filled: pick Concentric or "
        "Straight rows, then click inside the area. Shortcut: F with the pointer in the area."
    ),
}

# The Fill menu's three choices, each saying what it lays.
FILL_MENU_TOOLTIPS = {
    'data-draw-fill="concentric"': (
        "Rings of coil that follow the area's own edge inward, laid as one connected coil — "
        "a triangle fills with nested triangles."
    ),
    'data-draw-fill="rows"': (
        "Rows of coil laid side by side, back and forth as one coil where the shape allows. "
        "The rows cross from one pass to the next."
    ),
    'data-draw-fill="clear"': (
        "Take the fill out of an area. Its lines stay on the bed exactly as they are, "
        "and undo brings the fill back."
    ),
}

# What a control says INSTEAD of going quietly dead, and what the strip says the
# tool in hand is waiting for.  A disabled button gets no tooltip in a browser,
# so these are also written in plain sight beside the controls.
DISABLED_REASONS = (
    "Draw a closed shape on the bed first — a fill goes inside lines that close round an area.",
    "Draw a line first — there is nothing on the bed to lay a second copy of.",
    "Draw a line first — there is nothing on the bed to lay around a centre.",
    "Pick Polygon first — this is how many sides the shape it drags onto the bed has.",
    "Mirror and Repeat copy lines that are already on the bed — draw one first.",
)

TOOL_HINTS = (
    "Drag from one corner of the box to the other; hold shift to keep it square on the bed.",
    "Drag from the centre out to a corner; the shape lands on the bed the moment you let go.",
    "Drag the line to mirror across the bed — every line here is laid again on its far side.",
    "Click the bed where the centre goes; the copies land as lines you can keep drawing on.",
)

# The header's two switches carry their tooltips on the buttons themselves.
# Space is the one grab modifier, so the three shape tools say the same sentence
# about it in the same words: a tool that phrased it its own way would read as
# three different features.
SPACE_GRAB = " Hold Space while dragging to move it; hold Space over it later to move or resize it."

SWITCH_TOOLTIPS = {
    'data-draw-surface="draw"': (
        "Draw on the bed — your designs at coil width, in millimetres, editable. "
        "Nothing plans while you draw."
    ),
    'data-draw-surface="sliced"': (
        "The path from your last slice. Slice again after you change something."
    ),
    'data-draw-tool="draw"': (
        "Tap to place points, drag on empty bed to draw freely, "
        "pull any line to bend it into an arc the nozzle can turn. "
        "Hold Space over a line to move or resize the whole line; "
        "drag it without Space to bend it."
    ),
    'data-draw-tool="ring"': (
        "Drag from the centre to lay a ring. Rings snap so their coils touch, "
        "and touching rings print as one stroke with no travel between them." + SPACE_GRAB
    ),
    'data-draw-tool="box"': (
        "Drag across the bed to lay a rectangle of coil, or hold shift to keep it square. "
        "Its four corners are sharp until you round them." + SPACE_GRAB
    ),
    'data-draw-tool="polygon"': (
        "Drag from the centre out to a corner to lay an even-sided shape of coil, aimed "
        "where you drag. Its corners are sharp until you round them." + SPACE_GRAB
    ),
}

# The live readout's rows.  These are the numbers the whole feature rests on, so
# each one says what the clay does, not what the planner calls it.
READOUT_TOOLTIPS = (
    "Continuous strokes this design prints as — 1 means it draws without stopping.",
    "Non-printing hops between strokes. Paste printers ooze during travels — fewer is better.",
    "Separate lines in this drawing. Lines that touch still print as one stroke.",
    "The bead can't follow a bend this sharp cleanly — soften the curve or fit a smaller nozzle.",
    "The head stops dead and pivots here, and clay piles up. Ease the angle or round the corner.",
    "Clay laid outside the work area never prints. Move the design onto the bed.",
    "Where the pointer is on the bed, in millimetres from the front-left corner of the work area.",
    # Only while a fill is on the bed: the row that counts them, and what
    # Strokes and Travels add once a fill will lay clay.
    "Closed areas Clayline fills with coil for you. A waiting fill's area has a gap, so it "
    "prints nothing until the lines close round it again.",
    "Fills add strokes and travels of their own; Slice job counts them exactly.",
)

# Engine vocabulary.  Every one of these is a real term in the Python, and not
# one of them may reach a potter: the charter's rule is that engine terms never
# surface.  "tile" is banned outright in this mode — the word belongs to Mural's
# physical wall pieces and nothing else.
ENGINE_JARGON = (
    "kiss",
    "weld",
    "bulge",
    "polyline",
    "vertex",
    "vertices",
    "bbox",
    "viewbox",
    "flatten",
    "tolerance",
    "planner",
    "ingest",
    "tile",
    "tiles",
)

# What a sentence about the clay mentions.  A tooltip that names none of these
# is describing the software instead of the work.
PHYSICAL_WORDS = (
    "bed",
    "clay",
    "coil",
    "nozzle",
    "print",
    "stroke",
    "travel",
    "millimetre",
    "mm",
    "path",
    "page",
    "slice",
)


class _Ids(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del tag
        values = dict(attrs)
        if values.get("id"):
            self.ids.append(values["id"] or "")


def _element(marker: str) -> str:
    """The single start tag containing ``marker``, attributes and all."""

    at = HTML.index(marker)
    return HTML[HTML.rindex("<", 0, at) : HTML.index(">", at) + 1]


def _block(open_marker: str, close_marker: str) -> str:
    start = HTML.index(open_marker)
    return HTML[start : HTML.index(close_marker, start)]


def test_the_first_run_empty_state_offers_both_ways_to_start() -> None:
    # PRD §4a.1.  The empty state used to be a dead end: no SVG, no app.
    empty = _block('id="emptyState"', "</div>\n          <div class=")
    assert '<h2 id="emptyTitle">Your bed is clear</h2>' in empty
    assert (
        '<p id="emptyMessage">Draw straight onto the bed, or add a drawing you '
        "already have. Nothing plans until you Slice.</p>" in empty
    )
    assert 'id="emptyActions"' in empty
    assert ">Start a drawing</button>" in empty
    assert ">Add SVGs…</button>" in empty

    # The same copy lives in the shell, which rewrites the empty state whenever
    # the page list empties — two spellings would flicker between them.
    assert (
        '"Draw straight onto the bed, or add a drawing you already have. '
        'Nothing plans until you Slice."' in SHELL
    )
    assert 'title.textContent = "Your bed is clear"' in SHELL

    # These two buttons belong to the FIRST-RUN state only; the other empty
    # copies ("Ready for a fresh slice") must not grow them.
    assert "actions.hidden = !empty" in SHELL
    assert "host.files().length === 0" in SHELL


def test_every_loaded_design_carries_its_own_edit_affordance() -> None:
    # PRD §4a.2: the thumbnail IS the edit control, because a fifth button in the
    # row head would overflow the rail and overflow is a charter defect.
    assert 'thumbButton.className = "page-thumb-button"' in APP
    assert 'editMark.className = "page-thumb-pencil"' in APP
    assert 'editIcon.setAttribute("viewBox", "0 0 12 12")' in APP
    assert "editMark.append(editIcon)" in APP
    assert 'edit.textContent = "Edit drawing"' in APP
    assert APP.count("claylineDraw?.openFile(index)") == 2
    # One tooltip, defined once in the shell and read by both controls.
    assert 'const EDIT_TIP = "Edit on the bed — draw, bend and move this design\'s lines";' in SHELL
    assert APP.count('window.claylineDraw?.editTip(file) || "Edit on the bed"') == 2
    # The edit badge is visible on hover, so the tooltip is not the only affordance.
    assert ".page-thumb-button" in CSS
    assert ".page-thumb-pencil" in CSS


def test_the_bed_itself_opens_the_design_that_was_double_clicked() -> None:
    # PRD §4a.3, reusing the click-to-page hit test the plan already has rather
    # than adding a second one that could disagree with it.
    assert '$("#planView")?.addEventListener("dblclick"' in SHELL
    assert "host.lastPlanHit()" in SHELL
    assert "onPageClick: handlePreviewPageClick" in APP
    assert "lastPlanHit = { index: fileIndex, at: performance.now() }" in APP


def test_a_new_drawing_is_one_click_away_without_nesting_a_button_in_the_drop_zone() -> None:
    # PRD §4a.4.  `Drop SVGs here` is a <label> wrapping the file input; a button
    # inside it would swallow the click that opens the picker.
    assert ">New drawing</button>" in HTML
    label_end = HTML.index("</label>", HTML.index('id="dropZone"'))
    assert HTML.index('id="newDrawingButton"') > label_end
    assert '$("#newDrawingButton")?.addEventListener("click", () => openNew());' in SHELL


def test_the_slice_footnote_stopped_assuming_the_design_arrives_from_outside() -> None:
    assert '<p id="sliceFootnote">Add or draw a design to begin.</p>' in HTML
    assert '"Add or draw a design to begin."' in APP
    assert "Add an SVG to begin." not in HTML
    assert "Add an SVG to begin." not in APP
    # The Design section says the same thing about what a drawing IS.
    assert (
        "Drop in a drawing — lines, shapes or text. "
        "Shapes become lines you can check before slicing." in HTML
    )
    # The rail headline is unchanged; it just became true one step earlier.
    assert "From drawing to print" in HTML


def test_the_surface_ships_as_external_scripts_under_script_src_self() -> None:
    for name in ("draw-core.js", "draw-canvas.js", "draw-input.js", "draw.js"):
        assert f'<script src="/static/{name}" defer></script>' in HTML
    # An inline <script> would not run at all under the shipped CSP
    # (webui/app.py: script-src 'self'), so the page must contain none.
    assert re.search(r"<script(?![^>]*\ssrc=)", HTML) is None
    # ...nor an inline handler, nor a script fetched from anywhere else.
    assert re.search(r"\son(?:click|input|change|load|pointer[a-z]+)\s*=", HTML) is None
    for source in re.findall(r'<script[^>]*\ssrc="([^"]+)"', HTML):
        assert source.startswith("/static/")
    for source in (SHELL, APP):
        assert "eval(" not in source
        assert "new Function" not in source
        assert 'createElement("script")' not in source


def test_element_ids_stay_unique_and_the_shell_queries_only_ids_that_exist() -> None:
    parser = _Ids()
    parser.feed(HTML)
    assert len(parser.ids) == len(set(parser.ids))

    # A selector with no element behind it is a dead control that fails silently
    # — the shell has 26 of them, and one typo would disable a way in.
    queried = {match for match in re.findall(r'\$\("#([A-Za-z0-9_-]+)"\)', SHELL)}
    assert queried, "the shell queries the document by id; the pattern must still match"
    assert queried <= set(parser.ids), sorted(queried - set(parser.ids))
    # The header switches are addressed by attribute, so they are checked by name.
    for attribute in SWITCH_TOOLTIPS:
        assert attribute in HTML
    assert 'document.querySelectorAll("[data-draw-surface]")' in SHELL
    assert 'document.querySelectorAll("[data-draw-tool]")' in SHELL


def test_every_control_the_drawing_added_states_a_physical_consequence() -> None:
    tooltips: dict[str, str] = {}
    for element_id, expected in DRAW_TOOLTIPS.items():
        tag = _element(f'id="{element_id}"')
        match = re.search(r'title="([^"]*)"', tag)
        assert match is not None, f"{element_id} carries no tooltip"
        assert match.group(1) == expected, element_id
        tooltips[element_id] = expected
    for attribute, expected in {**SWITCH_TOOLTIPS, **FILL_MENU_TOOLTIPS}.items():
        tag = _element(attribute)
        match = re.search(r'title="([^"]*)"', tag)
        assert match is not None, f"{attribute} carries no tooltip"
        assert match.group(1) == expected, attribute
        tooltips[attribute] = expected
    for tooltip in READOUT_TOOLTIPS:
        assert tooltip in SHELL
        tooltips[tooltip] = tooltip
    # A reason a control cannot act, and a line telling the tool in hand what it
    # is waiting for, are read exactly like a tooltip and answer to the same
    # standing test: they say what happens to the clay.
    for sentence in DISABLED_REASONS + TOOL_HINTS:
        assert sentence in SHELL, sentence
        tooltips[sentence] = sentence

    for owner, tooltip in tooltips.items():
        lowered = tooltip.lower()
        # A whole sentence, not a label repeated as a hover.
        assert tooltip.endswith("."), owner
        assert len(tooltip.split()) >= 8, owner
        assert any(word in lowered for word in PHYSICAL_WORDS), owner
        for term in ENGINE_JARGON:
            assert not re.search(rf"\b{term}\b", lowered), f"{owner} says {term!r}"


def test_the_surfaces_own_copy_speaks_the_charters_language() -> None:
    # Every artist-visible word the drawing surface added, in one place: the two
    # blocks of markup it owns, plus the shell's own strings.
    hint = _block('class="draw-hint"', "</p>")
    empty = _block('id="emptyActions"', "</div>")
    new_row = _block('class="draw-new-row"', "</div>")
    header = _block('id="drawSurfaceSwitch"', 'id="nominalChip"')
    # The strip behind the disclosure, and the fix the readout offers on a
    # finding, are as visible as anything in the header.
    tray = _block('id="drawTray"', 'id="drawReadout"')
    header += tray + _block('id="drawFixButton"', "</button>")
    # The Fill button's menu opens over the bed and is read the same way.
    header += _block('id="drawFillMenu"', "</div>")
    # The shell explains itself in prose that names the engine freely, as it
    # should; only the strings it hands the artist are in scope.
    code = re.sub(r"//.*", "", SHELL)
    copy = [
        text.strip()
        for text in (
            *re.findall(r">([^<>]{4,})<", hint + empty + new_row + header),
            *re.findall(r'title="([^"]+)"', hint + empty + new_row + header),
            *[text for text in re.findall(r'"([^"\\\n]{12,})"', code) if text[:1].isupper()],
        )
        if text.strip()
    ]
    assert len(copy) > 30, "the copy sweep stopped matching; it is checking nothing"
    for text in copy:
        lowered = text.lower()
        for term in ENGINE_JARGON:
            assert not re.search(rf"\b{term}\b", lowered), f"{text!r} says {term!r}"


def test_the_tool_set_is_one_segmented_control_of_four() -> None:
    # PRD §6's shape tools join the two that were already there, in one switch
    # rather than a second row: the header is a fixed-height track.
    switch = _block('id="drawToolSwitch"', "</nav>")
    tools = re.findall(r'data-draw-tool="([a-z]+)"', switch)
    assert tools == ["draw", "ring", "box", "polygon"]
    assert ">Lines<" in switch and ">Rings<" in switch
    assert ">Box<" in switch and ">Polygon<" in switch
    # Every tool is named the same way in the shell's own hints, so the strip
    # cannot end up describing a tool the switch does not offer.
    for tool in ("box", "polygon", "mirror", "repeat"):
        assert f"{tool}:" in SHELL, tool


def test_the_secondary_controls_live_behind_one_quiet_disclosure() -> None:
    # Measured in the browser with the rail and the inspector open (2026-10-01):
    # the surface switch, the four tools, Coil, Reference, this button, Fill and
    # Done need about 753 px, which a 1440 px window gives them; below that the row
    # scrolls (app.css).  Nothing else fits on that row, and a control row that
    # can exceed its container is a charter defect — so the rest opens as a
    # strip below it.
    actions = _block('class="preview-actions"', "</div>\n        </div>")
    header_controls = re.findall(r'id="(draw[A-Za-z]+)"', actions)
    assert header_controls == [
        "drawSurfaceSwitch",
        "drawToolSwitch",
        "drawCoilField",
        "drawCoil",
        "drawReferenceButton",
        "drawReferenceInput",
        "drawTrayButton",
        "drawFillButton",
        "drawDoneButton",
    ]
    tray = _block('id="drawTray"', 'id="drawReadout"')
    assert re.findall(r'id="(draw[A-Za-z]+)"', tray) == [
        "drawTray",
        "drawSidesField",
        "drawSides",
        "drawSmoothField",
        "drawSmooth",
        "drawMirrorButton",
        "drawRepeatButton",
        "drawCopiesField",
        "drawCopies",
        "drawCornerField",
        "drawCornerRadius",
        "drawTrayHint",
    ]
    # One disclosure, wired to the strip it opens, and honest about its state.
    assert 'aria-expanded="false" aria-controls="drawTray"' in HTML
    assert 'button.setAttribute("aria-expanded", String(trayOpen));' in SHELL
    # Picking Polygon opens it, because the side count is that tool's other half.
    assert 'if (shapeTool === "polygon") setTray(true);' in SHELL


def test_a_control_that_cannot_act_is_disabled_and_says_why() -> None:
    # Pete's standing rule: a control cancelled out by the state of the drawing
    # is disabled with the reason, never left looking live and doing nothing.
    for reason in DISABLED_REASONS:
        assert reason in SHELL, reason
    # Both halves: the property that makes it inert, and the sentence that says
    # why — on the control itself and, because a disabled button gets no
    # tooltip, in plain sight beside it.
    assert "button.disabled = !can;" in SHELL
    assert "button.title = can ? shipped : reason;" in SHELL
    assert "control.disabled = !can;" in SHELL
    assert 'field.classList.toggle("is-disabled", !can);' in SHELL
    assert "field.title = can ? shipped : reason;" in SHELL
    # The sentence a control shipped with is read BEFORE the reason overwrites
    # it: the first sweep of a fresh drawing disables both copy actions, and a
    # tooltip captured after that would be the reason it was disabled, kept for
    # the rest of the session.
    for able in ("ableButton", "ableField"):
        body = SHELL[
            SHELL.index(f"function {able}") : SHELL.index("}", SHELL.index(f"function {able}"))
        ]
        assert body.index("shippedTip(") < body.index(".title = can"), able
    assert ".draw-tray-field.is-disabled" in CSS
    assert ".draw-tray-hint" in CSS
    # The two that need something on the bed before they can copy it, the one
    # that belongs to a single tool, and the sweep that keeps all of them right
    # after ANY change rather than each handler remembering the others.
    assert 'ableButton($("#drawMirrorButton"), lines > 0, NOTHING_TO_MIRROR);' in SHELL
    assert 'ableButton($("#drawRepeatButton"), lines > 0, NOTHING_TO_REPEAT);' in SHELL
    assert 'ableField($("#drawSidesField"), $("#drawSides"), active === "polygon"' in SHELL
    assert SHELL.count("syncControls()") >= 6


def test_the_corner_fix_is_offered_on_the_finding_and_only_while_there_is_one() -> None:
    # PRD §3.6: the sharp-corner finding carries its fix.  The readout is
    # see-through to the pointer, so the fix is the one thing in it that takes a
    # click back.
    readout = _block('id="drawReadout"', 'class="draw-hint"')
    assert 'id="drawFixButton"' in readout
    assert ">Round this corner</button>" in HTML
    assert ".draw-fix-button" in CSS and "pointer-events: auto" in CSS
    # It exists only while a corner exists, and it names how many it will take.
    assert "fix.hidden = sharpCorners === 0;" in SHELL
    assert "cornerField.hidden = sharpCorners === 0;" in SHELL
    assert (
        "const fixLabel = (count) => (count > 1 ? `Round these ${count} corners` : FIX_ONE);"
        in SHELL
    )
    # One press is one undo step, exactly as one gesture is.
    assert "host.beginGesture();\n    commit();" in SHELL


def test_the_drawing_surface_is_a_layer_over_the_stage_not_a_fifth_state() -> None:
    # The one way out (PRD §4a) and the dirty mark it leaves behind.
    assert 'const DIRTY_MESSAGE = "Design changed. Slice again before export.";' in SHELL
    assert "host.markDirty(DIRTY_MESSAGE)" in SHELL
    assert '$("#drawDoneButton")?.addEventListener("click", () => close());' in SHELL
    # An invalidated slice, a spinner or an error must not steal the stage out
    # from under a gesture, so showState calls into the surface rather than the
    # surface guessing when it was covered.
    assert "window.claylineDraw?.syncVisibility();" in APP
    assert "drawView.hidden = !open" in SHELL
    assert 'id="drawView"' in HTML
    assert '<canvas id="drawCanvas"></canvas>' in HTML
    assert 'id="drawReadout" aria-live="polite"' in HTML


def test_saving_a_design_offers_the_original_when_there_is_one() -> None:
    """Half of what the surface is for is editing files the artist already has.

    A design opened through the app's own Open dialog can go back over its own
    file; anything else — a drawing made here, a file dropped onto the page, or
    the studio in a plain browser — saves a copy. The shell is the only side
    that knows a path, so the page asks by the name it was given at import.
    Both branches were driven in the browser: the shell branch posts
    ``{name, svg}`` and does not download, a ``no-source`` answer falls back to
    the copy, a failure is reported rather than swallowed, and a success names
    the file it landed on.
    """

    assert "Save over original" in SHELL
    assert "Save SVG…" in SHELL
    assert "Write this design back over the file you opened, replacing it." in SHELL
    assert "Save this design as an SVG file you can open anywhere." in SHELL
    # It asks by name. A path from the page would be a path the shell never chose.
    assert "postMessage({ name: file.name, svg: file.svg })" in SHELL
    assert "claylineSaveSVG" in SHELL
    # "no original" is not an error the artist should be told off about.
    assert 'payload.reason === "no-source"' in SHELL
    # The row carries the control, because the drawing header is already a full
    # track at 1280 px and overflow is a charter defect.
    assert "window.claylineDraw?.saveSVG(index)" in APP
    assert "svgSaveResult" in APP


# --- project files ----------------------------------------------------------
#
# Saving a whole job and opening it again.  The copy is pinned here because it
# IS the deliverable: one sentence that says what happens to the work, and a
# disabled button that says what it is waiting for instead of going quietly
# dead.

PROJECT_OPEN_TIP = (
    "Open a project file saved by Clayline. It brings back the design and every setting."
)
PROJECT_SAVE_TIP = (
    "Save everything on the bed and every setting as one project file you can open later."
)
PROJECT_SAVE_DISABLED_TIP = "Load or draw something first"


def test_a_whole_job_can_be_opened_and_saved_from_the_design_section() -> None:
    row = _block('class="draw-project-row"', "</div>")
    assert 'id="openProjectButton"' in row
    assert 'id="saveProjectButton"' in row
    assert ">Open project…</button>" in row
    assert ">Save project…</button>" in row
    # Siblings of the drop zone's <label>, never inside it: a button in there
    # would swallow the click that opens the SVG picker.
    label_end = HTML.index("</label>", HTML.index('id="dropZone"'))
    assert HTML.index('id="openProjectButton"') > label_end
    assert HTML.index('id="saveProjectButton"') > label_end
    # The first-run empty state offers the same way in from the bed itself.
    empty = _block('id="emptyActions"', "</div>")
    assert 'id="emptyOpenProjectButton"' in empty
    assert ">Open project…</button>" in empty
    # One chooser, shared by both modes, outside either workspace so it is
    # reachable whichever one is showing.
    assert '<input id="projectFileInput" type="file" accept=".clayline" hidden>' in HTML
    assert HTML.index('id="projectFileInput"') > HTML.index("</main>")
    # The SVG picker keeps its own job — a project has its own button.
    assert 'id="fileInput" type="file" accept="image/svg+xml,.svg" multiple' in HTML
    # And the line that answers back after a save or a refused open.
    assert 'id="projectStatus" role="status" aria-live="polite" hidden' in HTML
    assert ".draw-project-row" in CSS


def test_the_project_controls_say_what_happens_to_the_work() -> None:
    shipped = {
        "openProjectButton": PROJECT_OPEN_TIP,
        "emptyOpenProjectButton": PROJECT_OPEN_TIP,
        # It ships disabled, so it ships carrying the reason.
        "saveProjectButton": PROJECT_SAVE_DISABLED_TIP,
    }
    for element_id, expected in shipped.items():
        tag = _element(f'id="{element_id}"')
        match = re.search(r'title="([^"]*)"', tag)
        assert match is not None, f"{element_id} carries no tooltip"
        assert match.group(1) == expected, element_id
    for tooltip in (PROJECT_OPEN_TIP, PROJECT_SAVE_TIP, PROJECT_SAVE_DISABLED_TIP):
        lowered = tooltip.lower()
        for term in ENGINE_JARGON:
            assert not re.search(rf"\b{term}\b", lowered), f"{tooltip!r} says {term!r}"
    # Nothing in this feature's own copy names a container, a checksum or a
    # schema: the charter's rule, checked over every string the page can show.
    project_copy = re.findall(r'"([^"\\\n]{12,})"', APP[APP.index("/* ---------- project files") :])
    assert len(project_copy) > 6, "the copy sweep stopped matching; it is checking nothing"
    for text in project_copy:
        lowered = text.lower()
        for term in (*ENGINE_JARGON, "zip", "json", "schema", "base64", "crc", "uti", "engine"):
            assert not re.search(rf"\b{term}\b", lowered), f"{text!r} says {term!r}"


def test_saving_a_project_is_disabled_until_there_is_something_to_save() -> None:
    assert "disabled" in _element('id="saveProjectButton"')
    # Both halves, exactly as the drawing surface does it: the property that
    # makes it inert, and the sentence that says what it is waiting for.
    assert f'"{PROJECT_SAVE_TIP}"' in APP
    assert f'"{PROJECT_SAVE_DISABLED_TIP}"' in APP
    assert "save.disabled = !ready;" in APP
    assert "save.title = ready ? PROJECT_SAVE_TIP : PROJECT_SAVE_DISABLED_TIP;" in APP
    assert "const ready = state.files.length > 0 && Boolean(projectCodec());" in APP
    # And it is kept right by the same sweep every other dependent control uses.
    assert "syncProjectControls();" in APP


def test_the_codec_loads_before_the_page_that_saves_with_it() -> None:
    assert '<script src="/static/project-file.js" defer></script>' in HTML
    for later in ("app.js", "weave.js"):
        assert HTML.index('src="/static/project-file.js"') < HTML.index(f'src="/static/{later}"')


def test_opening_a_project_is_one_undo_step_and_routes_by_the_file_itself() -> None:
    # The file says which mode it belongs to; the page does not guess from the
    # mode that happens to be showing.
    assert "codec.read(source)" in APP
    assert 'if (project.mode === "weave") {' in APP
    assert "const openWeave = window.claylineWeaveMode?.openProject;" in APP
    assert 'typeof openWeave !== "function"' in APP
    assert "window.claylineWeaveMode?.activateTiles();" in APP
    # The photos go back under the ids the placements already name, BEFORE the
    # settings land, so the first frame the bed draws already has them.
    assert "store.storeImage(reference.image_id, reference.blob)" in APP
    assert APP.index("storeImage(reference.image_id") < APP.index("const applied = drawStateWriter")
    # One undo step: held while the whole project lands, flushed exactly once.
    assert "const applied = drawStateWriter ? drawStateWriter.suspend(land) : land();" in APP
    assert "drawStateWriter?.flush();" in APP
    # A project that was sliced when it was saved slices again, and only once
    # every pass has been measured — the readiness Slice itself waits for.
    assert "state.pendingProjectSlice = Boolean(project.state.sliced);" in APP
    assert "if (!state.pendingProjectSlice || !allPassMeasurementsReady()) return;" in APP
    # A slice already running holds the gate shut, so the flag is spent only
    # once the slice can really start — and the end of a slice calls back, so
    # a project opened mid-slice is slowed down rather than left unsliced.
    assert 'if (state.isSlicing || $("#sliceButton").disabled) return;' in APP
    guard = APP.index("function sliceOpenedProjectWhenReady")
    body = APP[guard : APP.index("function projectBytesFromBase64")]
    assert body.index("state.isSlicing") < body.index("state.pendingProjectSlice = false;")
    assert APP.count("sliceOpenedProjectWhenReady();") >= 3
    assert "sliceOpenedProjectWhenReady();" in APP[APP.index("function endLoading") : guard]
    # A printer this Clayline does not have is said out loud, not swallowed —
    # and the one in use is named the way the picker names it.
    assert (
        "This project was made for a printer Clayline doesn't have, so it's using ${inUse}." in APP
    )
    assert "const inUse = state.profiles.get(profile)?.label || profile;" in APP


def test_a_refused_project_says_the_codecs_own_words_and_changes_nothing() -> None:
    assert 'error.name === "ProjectFileError"' in APP
    assert 'codec.MESSAGES["not-a-project"]' in APP
    # No second spelling of the three refusals lives in the page: one set of
    # words, written once, in the module that decides which one applies.
    for message in (
        "That isn't a Clayline project file",
        "saved by a newer Clayline",
        "too large to open here",
    ):
        assert message not in APP
        assert message not in HTML
    # The refusal is read before anything is applied, so the bed is untouched.
    assert APP.index("setProjectStatus(\n      error && error.name") < APP.index(
        "function applyDrawProject"
    )


def test_saving_never_claims_more_than_the_page_can_see() -> None:
    assert 'mode: "draw",' in APP
    assert "state: { sliced: Boolean(state.result) }," in APP
    assert "savedWith: state.appVersion," in APP
    # The artist's own name goes in the status line and the panel; only the
    # download attribute is cut back to what a browser can name a file.
    assert "link.download = downloadName;" in APP
    assert "state.projectName = projectDisplayName(downloadName);" in APP
    # In the app the shell answers; in a browser the download is the answer.
    assert "window.webkit && window.webkit.messageHandlers" in APP
    assert '"Saving project…"' in APP
    assert '"Project file downloaded"' in APP
    assert "`Project saved · ${name || suggestedProjectName()}${PROJECT_SUFFIX}`" in APP
    # The name is the one the artist typed, kept as they wrote it, so the line
    # names a file that is really there and the next save suggests it again.
    assert "const name = projectDisplayName(payload.name);" in APP
    assert "state.projectName = projectDisplayName(name) || null;" in APP
    assert "function projectDisplayName(value)" in APP
    # A cancelled panel is not a failure and says nothing.
    assert "setProjectStatus(payload.reason ? `That project could not be saved" in APP
    # The name the job was last opened from or saved as comes back next time.
    assert "state.projectName" in APP
    assert 'fetch("/api/health")' in APP
    assert "state.appVersion = payload.version" in APP


def test_the_native_shell_gets_the_four_project_actions() -> None:
    start = APP.index("window.claylineDesktop = Object.freeze({")
    desktop = APP[start : APP.index("\n});", start)]
    for key in ("saveProject:", "openProject:", "importProject:", "projectSaveResult:"):
        assert key in desktop, key
    # A save routes by the mode that is showing, like every other action here.
    assert 'document.body.dataset.claylineMode === "weave"' in desktop
    # Finder hands the bytes over already read; a name that is not a project
    # and bytes that will not decode are refused before anything is applied.
    assert "async function desktopImportProject(payload)" in APP
    assert "const bytes = projectBytesFromBase64(payload?.base64);" in APP
    # The shell hears yes only after the file has been read through, so a
    # damaged project never renames the window after itself -- and it hears no
    # as well, so it lets go of a file the page turned down.
    assert "return openProjectFile(bytes, leaf);" in APP
    assert "function reportProjectOpened(name, opened)" in APP
    assert "window.webkit?.messageHandlers?.claylineProjectOpened" in APP
    assert 'handler.postMessage({ name: String(name || ""), ok: Boolean(opened) });' in APP
    assert "reportProjectOpened(name, false);" in APP


def test_the_photo_store_can_hand_a_photo_out_and_take_it_back() -> None:
    assert "function imageBlob(imageId)" in STORE
    assert "function storeImage(imageId, blob)" in STORE
    assert "return Object.freeze({ importImage, bitmap, imageBlob, storeImage, sweep });" in STORE
    # A photo put back replaces whatever the session had drawn under that id...
    assert "bitmaps.delete(imageId);" in STORE
    assert "loading.delete(imageId);" in STORE
    # ...and draws even where the database refused the write, exactly as an
    # imported photo does.
    assert STORE.count("bitmaps.set(imageId, decoded);") >= 2
    # A pass whose photo is gone keeps its placement; nothing else moves.
    assert 'if (!blob || !/^image\\/(png|jpeg|webp)$/.test(blob.type || "")) continue;' in APP


def test_fill_is_a_button_beside_shape_and_repeat_and_not_a_fifth_tool() -> None:
    # Pete: "we probably also need something in the ui since F won't be
    # intuitive".  The button sits beside Shape & repeat, opens a menu of the
    # three choices, and arms the pointer; the four tools are untouched (the
    # tool-set test above pins them).
    button = _element('id="drawFillButton"')
    assert 'aria-haspopup="menu"' in button
    assert 'aria-controls="drawFillMenu"' in button
    assert 'aria-pressed="false"' in button
    assert "F with the pointer in the area" in button
    menu = _block('id="drawFillMenu"', "</div>")
    assert re.findall(r'data-draw-fill="([a-z]+)"', menu) == ["concentric", "rows", "clear"]
    assert [label.strip() for label in re.findall(r"</svg>([^<]+)</button>", menu)] == [
        "Concentric",
        "Straight rows",
        "Clear",
    ]
    # The menu hangs inside the bed, not from the header row that can scroll.
    view = _block('id="drawView"', 'class="draw-hint"')
    assert 'id="drawFillMenu"' in view
    # The pattern is never called by a name the app does not use.
    copy = (button + menu + _block('class="draw-hint"', "</p>")).lower()
    for term in ("circle", "circles", "spiral", "raster", "polygon fill", "seed"):
        assert not re.search(rf"\b{term}\b", copy), term
    # The bed hint keeps every line it had and gains one for F and the button.
    hint = _block('class="draw-hint"', "</p>")
    assert "<strong>F</strong> fills the closed area under the pointer" in hint
    assert "<strong>Fill</strong>" in hint
    assert hint.count("<br>") == 6
    # The shell drives the machine through its published surface.
    machine = (STATIC / "draw-input.js").read_text(encoding="utf-8")
    for call in ("armFill(", "fillArmed:"):
        assert call in machine, call
    assert "input.armFill(arm);" in SHELL
    assert 'document.querySelectorAll("[data-draw-fill]")' in SHELL
    assert "onFillState(state) { syncFillButton(state); }," in SHELL
    # Pressed again while armed, it puts the pointer down; picking a drawing
    # tool does too (draw-input's setTool).
    assert "if (input.fillArmed()) {\n        armFill(null);" in SHELL
    # F is the arrange sheet's to swallow while the photo has the pointer.
    arrange = SHELL[SHELL.index("function onArrangeKeydown") : SHELL.index("function setArrange")]
    assert '|| event.key === "f" || event.key === "F"' in arrange


def test_without_a_fill_the_readout_says_what_it_always_said() -> None:
    # The invariant: no fill, no change.  The fill rows and the "+ fills" marks
    # exist only while a fill is on the bed; a drawing without one reads the
    # numbers it always read, with the tooltips it always had.  This pins the
    # wiring; test_draw_shell_fills.py runs the shell and pins the rows
    # themselves against the ones recorded before fills existed.
    readout = SHELL[
        SHELL.index("  function syncReadout()") : SHELL.index("  /* ---------- round this corner")
    ]
    assert "const fills = tallyFills(doc, feel);" in readout
    assert 'const plus = fills && fills.laying ? " + fills" : "";' in readout
    assert "plus ? `${chain.strokes}${plus}` : chain.strokes," in readout
    assert "plus ? `${chain.travels}${plus}` : chain.travels," in readout
    assert "if (fills) {" in readout
    tally = SHELL[SHELL.index("  function tallyFills(") : SHELL.index("  function readoutRow(")]
    assert "if (!Array.isArray(doc.fills) || !doc.fills.length) return null;" in tally
    # Counted off the drawing as last written, so a drag in flight never
    # remeasures the areas a frame at a time.
    assert "session.svg" in tally
    # Straight rows lean the way this pass lays them on the bed.
    assert "return (index % 2 === 0 ? 45 : 135) - number(file && file.rotation);" in SHELL
    assert "fillAngle: session && active ? fillAngleOf(active, session.index) : 45," in SHELL


def test_seamless_spiral_steps_aside_while_a_pass_has_a_fill() -> None:
    # A fill's coil starts and stops, so Seamless spiral cannot carry it: the
    # switch is disabled with the reason, in the rail's own sweep.
    mark = re.search(r"const FILL_MARK = /(.+)/;", APP)
    assert mark is not None
    pattern = re.compile(mark.group(1))
    filled = (
        '<svg data-clayline-origin="drawn" xmlns="http://www.w3.org/2000/svg" width="381mm" '
        'height="381mm" viewBox="0 0 381 381"\n     fill="none" stroke="#000" stroke-width="5" '
        'stroke-linecap="round" data-clayline-fill="concentric 61.2 40.8">\n'
        '  <path d="M 0 0 L 1 1"/>'
    )
    assert pattern.search(filled)
    assert not pattern.search(filled.replace(' data-clayline-fill="concentric 61.2 40.8"', ""))
    # Only the drawing's own root carries a fill.
    assert not pattern.search('<svg width="1"><path data-clayline-fill="rows 1 2"/></svg>')
    assert "const filled = anyPassFilled();" in APP
    assert "const helicalUnavailable = drape || filled || !compatibleRows" in APP
    reason = (
        "Unavailable while an area is filled: a fill's coil starts and stops, "
        "so the nozzle can't climb without a seam."
    )
    assert f'? "{reason}"' in APP
    for term in (*ENGINE_JARGON, "spiral", "raster", "stroke"):
        assert not re.search(rf"\b{term}\b", reason.lower()), term
