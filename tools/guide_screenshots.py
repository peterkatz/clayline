"""Capture public guide illustrations from a running Clayline studio.

Start Clayline with "clayline ui --no-browser". In a second terminal, run
"python tools/guide_screenshots.py [URL]" with Playwright and Chromium
installed. Each example uses a fresh browser context with the included
gallery artwork, Shape Maker or guide projects. Use --demo with ffmpeg
installed to refresh the tour after the captures. No printer is required.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "guide" / "images"
API = "window.claylineWeaveMode.surface"
WALL = "window.claylineTessellations"


def shot(page: Page, name: str, wait: int = 650) -> None:
    page.mouse.move(1, 1)
    page.wait_for_timeout(wait)
    path = OUT / f"{name}.png"
    page.screenshot(path=path, animations="disabled", caret="hide")
    print(f"{path.name}  {path.stat().st_size // 1024} KB", flush=True)


def draw(page: Page) -> None:
    page.locator("#tilesModeButton").click()
    shot(page, "tiles-empty")
    drawing(page, "petal-flower", "petal-flower")


def drawing(page: Page, name: str, output: str) -> None:
    svg = ROOT / "examples" / "gallery" / f"{name}.svg"
    page.set_input_files("#fileInput", svg)
    page.wait_for_selector("#drawDoneButton:visible")
    page.wait_for_function("document.querySelector('#drawSizeWidth').valueAsNumber > 0")
    shot(page, f"{output}-loaded")
    if output == "petal-flower":
        page.click('[data-draw-tool="move"]')
        page.locator("#drawCanvas").focus()
        page.keyboard.press("ControlOrMeta+a")
        page.wait_for_selector("#drawMoveWidth:visible")
        shot(page, f"{output}-move")
    page.click("#drawDoneButton")
    page.wait_for_selector("#sliceButton:enabled")
    page.click("#sliceButton")
    page.wait_for_selector("#downloadButton:enabled", timeout=120_000)
    shot(page, f"{output}-sliced")
    page.click("#toolpathTab")
    page.wait_for_timeout(1100)
    page.locator(".frame-piece:visible").first.click()
    shot(page, f"{output}-3d", 1200)


def number(page: Page, selector: str, value: float) -> None:
    field = page.locator(selector)
    field.fill(str(value))
    field.press("Enter")


def wait_editor(page: Page) -> None:
    page.wait_for_timeout(600)
    page.wait_for_function(
        f"() => !!{API}.model().trace && !{API}.model().busy && "
        "document.querySelector('#weaveEditor').shadowRoot.querySelector('#progress').hidden",
        timeout=120_000,
    )


def bottom_views(page: Page) -> None:
    """Show the same footprint with and without a floor, then restore the draft."""
    toggle = page.locator("#smBottom")
    assert toggle.is_checked()
    page.click('#shapeMaker [data-view="bottom"]')
    for closed, name in ((True, "bottom-on"), (False, "bottom-off")):
        toggle.set_checked(closed)
        page.mouse.move(1, 1)
        page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => resolve()))")
        page.locator("#shapeMaker .sm-model").screenshot(path=OUT / f"{name}.png")
    page.click('#shapeMaker [data-action="undo"]')
    assert toggle.is_checked()
    page.click('#shapeMaker [data-view="perspective"]')


def make(page: Page, outline: str, profile: str, twist: int = 0, capture: bool = False) -> None:
    page.click("#weaveModeButton")
    if capture:
        shot(page, "weave-empty")
    page.click("#weaveShapeMaker")
    page.click(f'#shapeMaker [data-outline="{outline}"]')
    page.click(f'#shapeMaker [data-profile="{profile}"]')
    if twist:
        number(page, '#shapeMaker [data-number="twist"]', twist)
    if capture:
        shot(page, "shape-maker")
        bottom_views(page)
    page.click('#shapeMaker [data-action="done"]')
    page.wait_for_function(f"() => !!{API}.model().mesh && !{API}.model().busy", timeout=90000)


def slice_form(page: Page) -> None:
    page.evaluate(f"() => {API}.slice()")
    page.wait_for_function(
        f"() => !!{API}.model().trace && !{API}.model().busy && "
        "document.querySelector('#weaveResponseState').textContent.includes('Ready to print')",
        timeout=120_000,
    )


def frame(page: Page) -> None:
    page.locator("#weaveWorkspace .frame-piece").click()
    page.wait_for_timeout(700)


def edit(page: Page, **fields: object) -> None:
    page.evaluate(f"(fields) => {API}.edit([{{fields}}])", fields)


def image(page: Page, catalogue_id: str) -> None:
    page.evaluate(f"id => {API}.images.choose(id, true)", catalogue_id)


def shape(page: Page) -> None:
    make(page, "Star", "Vase", 48, capture=True)
    frame(page)
    shot(page, "weave-loaded")
    edit(page, shape="sine", amplitude=1.10, twist=-0.018, wavelength=26, hold_wave_count=True)
    slice_form(page)
    frame(page)
    shot(page, "woven-vase", 1200)
    page.click("#weaveEditorButton")
    page.click('[data-a="panel:rhythm"]')
    page.locator("#skip").check()
    number(page, "#layers-start", 4)
    number(page, "#layers-on", 13)
    number(page, "#layers-off", 0)
    number(page, "#layers-fadeIn", 5)
    number(page, "#layers-fadeOut", 7)
    page.wait_for_function(
        f"() => !{API}.model().busy && {API}.patterns().entries[0].settings.layer_skip_off === 0"
    )
    wait_editor(page)
    shot(page, "edit-weaves-skip", 2200)


def transition(page: Page) -> None:
    """A long shoulder and a star that becomes a triangle at the rim."""
    page.emulate_media(color_scheme="dark")
    page.click("#weaveModeButton")
    page.click("#weaveShapeMaker")
    page.click('#shapeMaker [data-outline="Star"]')
    page.click('#shapeMaker [data-rim="Triangle"]')
    page.click('#shapeMaker [data-profile="Vase"]')
    for key, value in (("start", 15), ("end", 94), ("twist", 18), ("above", 31.5), ("below", 15.2)):
        number(page, f'#shapeMaker [data-number="{key}"]', value)
    shot(page, "shape-maker-transition")


def flower_to_star(page: Page) -> None:
    page.set_input_files("#projectFileInput", ROOT / "guide/examples/flower-to-star.clayline")
    page.wait_for_function(f"() => !!{API}.model().mesh && !{API}.model().busy", timeout=90000)


def handles(page: Page) -> None:
    """Show the angled handles on the same shoulder readers can edit."""
    page.emulate_media(color_scheme="dark")
    flower_to_star(page)
    page.click("#weaveShapeMaker")
    page.click('#shapeMaker [data-point="2"]')
    page.wait_for_selector('#shapeMaker [data-grip="above"]')
    page.wait_for_selector('#shapeMaker [data-grip="below"]')
    shot(page, "shape-maker-handles")


def turntable(page: Page) -> None:
    """Select the example on the bed, then show a tilt before releasing it."""
    page.emulate_media(color_scheme="light")
    flower_to_star(page)
    frame(page)
    canvas = page.locator("#weaveToolpathHost canvas")
    canvas.hover()
    page.mouse.wheel(0, 100)  # Leave room for the dial in front of the foot.
    canvas.click()
    controls = page.locator(".mesh-turntable")
    controls.locator('[data-turn-axis="z"][aria-pressed="true"]').wait_for()
    controls.locator('[data-turn-handle="height"]').wait_for()
    shot(page, "turntable")

    page.emulate_media(color_scheme="dark")
    controls.locator('[data-turn-axis="x"]').click()
    controls.locator('[data-turn-axis="x"][aria-pressed="true"]').wait_for()
    dial = controls.locator('[data-turn-handle="angle"]')
    dial.hover()
    box = dial.bounding_box()
    assert box
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2 - 20, steps=6)
    dial.get_by_text("-15°", exact=True).wait_for()
    page.locator("#weaveToolpathHost").screenshot(path=OUT / "turntable-tilt.png")
    page.keyboard.press("Escape")
    page.mouse.up()


def cone(page: Page) -> None:
    make(page, "Circle", "Cone")
    page.click("#weaveShapeMaker")
    page.click('#shapeMaker [data-top="closed"]')
    shot(page, "shape-maker-cone")
    page.click('#shapeMaker [data-action="done"]')
    page.wait_for_function(f"() => !!{API}.model().mesh && !{API}.model().busy", timeout=90000)
    slice_form(page)
    frame(page)
    shot(page, "closed-cone", 1200)


def images(page: Page) -> None:
    make(page, "Flower", "Vase", 15)
    image(page, "51-hex-truchet")
    page.evaluate(
        f"() => {API}.images.edit({{amplitude:0.85, pattern_size_mm:45, rotation_deg:17}})"
    )
    slice_form(page)
    frame(page)
    shot(page, "clayline-images-vase", 1200)
    page.click("#imageEditorButton")
    page.click('[data-a="panel:flow"]')
    page.click('[data-a="track:ridge-boost"]')
    wait_editor(page)
    page.wait_for_selector(".flowScale", timeout=60_000)
    shot(page, "edit-images-flow", 1400)
    page.click("#artBrowse")
    page.click('[data-image-gallery-filter="paisley"]')
    shot(page, "clayline-image-gallery", 1200)


def settled(page: Page) -> None:
    page.wait_for_timeout(700)
    page.wait_for_function(
        f"() => {WALL}.state().plan?.ok && !{WALL}.surface.read().busy",
        timeout=120_000,
    )
    page.wait_for_timeout(1000)


def blank(page: Page) -> None:
    page.click("#tessellationsModeButton")
    page.click("#tessEmptyBlankButton")
    settled(page)


def mesh_start(page: Page) -> None:
    page.click("#weaveModeButton")
    shot(page, "weave-empty")


def edge_rails(page: Page) -> None:
    blank(page)
    page.get_by_role("radio", name="Oval", exact=True).check()
    settled(page)
    page.get_by_role("tab", name="Tiles", exact=True).click()
    page.get_by_role("group", name="Tile shape").get_by_text("Fish scales").click()
    settled(page)
    number(page, "#tessRows", 6)
    page.locator("#tessRows").blur()
    settled(page)
    page.get_by_role("button", name="Back", exact=True).click()
    page.get_by_role("button", name="Show tiles", exact=True).click()
    shot(page, "tessellations-edge-rails", 1400)


def sizing(page: Page) -> None:
    blank(page)
    page.get_by_role("radio", name="Oval", exact=True).check()
    settled(page)
    page.get_by_role("tab", name="Tiles", exact=True).click()
    page.get_by_role("group", name="Tile shape").get_by_text("Hexagons").click()
    settled(page)
    page.get_by_role("button", name="Backing & hanging").click()
    page.locator('input[name="tessDesign"][value="flat"] + span').click()
    settled(page)
    page.locator('input[name="tessTileSizes"][value="smooth"] + span').click()
    page.wait_for_selector("#tessWallGrid", state="visible")
    bounds = page.locator("#tessWallGrid").bounding_box()
    assert bounds
    page.mouse.click(bounds["x"] + bounds["width"] * 0.42, bounds["y"] + bounds["height"] * 0.5)
    page.wait_for_function(f"() => !!{WALL}.state().plan?.facts?.smallest_fired", timeout=60_000)
    settled(page)
    page.locator("#tessSmallest").scroll_into_view_if_needed()
    shot(page, "tessellations-smooth", 1000)


def wall(page: Page) -> None:
    blank(page)
    page.get_by_role("radio", name="Oval", exact=True).check()
    settled(page)
    image(page, "97-swallow-flight")
    page.evaluate(f"() => {API}.images.edit({{amplitude:5.0}})")
    page.evaluate(f"() => {API}.images.fitWall()")
    settled(page)
    shot(page, "tessellations-wall", 1000)
    page.click("#imageEditorButton")
    page.wait_for_selector('[data-a="across"]')
    page.wait_for_timeout(1400)
    page.wait_for_selector("#weaveEditor #progress", state="hidden", timeout=90000)
    shot(page, "tessellations-wall-image", 1100)


def tile(page: Page) -> None:
    blank(page)
    canvas = page.get_by_role("tabpanel", name="3D").locator("canvas:visible").first
    bounds = canvas.bounding_box()
    assert bounds
    page.mouse.click(bounds["x"] + bounds["width"] * 0.60, bounds["y"] + bounds["height"] * 0.5)
    page.click("#tessOpenTileButton")
    page.wait_for_function(
        f"() => {API}.model().tile && !!{API}.model().mesh && !{API}.model().busy", timeout=90000
    )
    edit(page, shape="sine", amplitude=1.45, flow_lobes=1.25)
    image(page, "01-slipstream")
    slice_form(page)
    frame(page)
    shot(page, "tessellations-tile-sliced", 1250)
    page.click("#tessellationsModeButton")
    settled(page)
    shot(page, "tessellations-one-tile", 1100)


def pattern(page: Page) -> None:
    blank(page)
    edit(page, shape="sine", amplitude=3.6, wavelength=28, twist=0.024)
    settled(page)
    page.click("#weaveEditorButton")
    page.click('[data-a="repeat"]')
    settled(page)
    page.wait_for_selector("#weaveEditor #progress", state="hidden", timeout=120_000)
    shot(page, "tessellations-blank-weave", 1200)


def gallery(page: Page) -> None:
    page.click("#tilesModeButton")
    drawing(page, "celtic-shield-knot", "tiles")
    page.click("#weaveModeButton")
    page.set_input_files("#weaveFileInput", ROOT / "examples" / "weave" / "pete-job.obj")
    page.wait_for_selector("#weaveSettleButton:enabled")
    edit(page, shape="sine", amplitude=1.0, twist=0.025, wavelength=25, hold_wave_count=True)
    slice_form(page)
    frame(page)
    shot(page, "weave-sliced")


def demo() -> None:
    """Assemble the site and README tour from the actual editor captures."""
    frames = (
        "shape-maker-transition",
        "edit-weaves-skip",
        "woven-vase",
        "edit-images-flow",
        "tessellations-blank-weave",
        "tessellations-one-tile",
        "petal-flower-loaded",
        "petal-flower-3d",
    )
    with tempfile.TemporaryDirectory() as temp:
        for i, name in enumerate(frames):
            shutil.copyfile(OUT / f"{name}.png", Path(temp) / f"{i}.png")
        gif = Path(temp) / "clayline-demo.gif"
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-framerate",
                "1/3",
                "-i",
                str(Path(temp) / "%d.png"),
                "-filter_complex",
                "scale=1184:-1:flags=lanczos,split[colors][frames];"
                "[colors]palettegen=reserve_transparent=0[p];"
                "[frames][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle",
                "-loop",
                "0",
                "-final_delay",
                "300",
                str(gif),
            ],
            check=True,
        )
        for folder in ("guide", "docs"):
            shutil.copyfile(gif, ROOT / folder / "assets" / gif.name)


EXAMPLES = {
    "draw": draw,
    "mesh-start": mesh_start,
    "shape": shape,
    "transition": transition,
    "handles": handles,
    "turntable": turntable,
    "cone": cone,
    "images": images,
    "wall": wall,
    "edge-rails": edge_rails,
    "sizing": sizing,
    "tile": tile,
    "pattern": pattern,
    "gallery": gallery,
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", nargs="?", default="http://127.0.0.1:8765")
    parser.add_argument("--only", nargs="+", choices=tuple(EXAMPLES), default=tuple(EXAMPLES))
    parser.add_argument("--demo", action="store_true", help="Build the README and site GIFs")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=os.environ.get("CLAYLINE_CHROMIUM"),
            args=["--enable-unsafe-swiftshader"],
        )
        for key in args.only:
            print(f"Capturing {key}", flush=True)
            context = browser.new_context(
                viewport={"width": 1480, "height": 960}, device_scale_factor=1.5, bypass_csp=True
            )
            page = context.new_page()
            page.on("pageerror", lambda exc: print(f"Page error {exc}", flush=True))
            try:
                page.goto(args.url, wait_until="load")
                page.wait_for_selector("#studioOpen")
                EXAMPLES[key](page)
            finally:
                context.close()
        browser.close()
    if args.demo:
        demo()


if __name__ == "__main__":
    main()
