# Clayline

Clayline turns line drawings and 3D models into inspectable G-code for clay
paste printers. Draw a tile or open lacework, shape a vessel with wave patterns
and image relief, then inspect the nozzle path before exporting it. Its primary
target is Pete's PotterBot 10 XL. Conventional layer heights and raised-nozzle
**drape printing** are available: in Drape, the nozzle stays above the canvas
while a soft clay coil falls into place.

![Clayline shaping a vase with a star foot and triangular rim, decorating a wall tile and drawing a flower](docs/assets/clayline-demo.gif)

[Download Clayline 0.33.0 for Mac](https://github.com/peterkatz/clayline/releases/download/v0.33.0/Clayline-0.33.0.zip)
for Apple silicon Macs running macOS 14 or later. Unzip it, then drag Clayline
into your Applications folder. Read the [user guide](https://peterkatz.github.io/clayline/)
online or [download the offline guide](https://github.com/peterkatz/clayline/releases/download/v0.33.0/Clayline-Guide-0.33.0.zip)
and open `index.html` after unzipping.

**Questions:** ask under [Q&A in Discussions](https://github.com/peterkatz/clayline/discussions/categories/q-a). A file that
won't slice or a print that went wrong belongs under [Issues](https://github.com/peterkatz/clayline/issues), with the
drawing or model and the settings you used.

Release `0.33.0` (build 98) adds **Customize…** beside **Foot** and **Rim**
in Shape Maker. Try [curving the sides of a triangular rim](guide/weave.md#customize-a-foot-or-rim)
while keeping its corners in place. Save the project to keep your points
and curve handles. See the [changelog](CHANGELOG.md).
Draw in Clay tiles and Mesh Mode vessels have been printed on the
PotterBot. Verification of the new features is software-only. The package
is not on PyPI.

> **G-code moves real machinery; use it at your own risk.** A lint PASS means the
> file is internally consistent with the selected profile. It does not prove that
> your actual printer, loaded clay, nozzle, cartridge, canvas, clearances, or
> emergency-stop setup is safe. Read the complete G-code, verify every machine
> fact, keep the emergency stop reachable, and stay with the printer.

## What you can do

- **Draw in Clay.** Sketch on the bed, import an SVG or start from 98 gallery drawings. Select several shapes to move, stretch, rotate or flip together. Cut a single segment, trace a photo or fill an outline with rings or straight rows. Repeat passes to build height. [See the drawing tools](guide/tiles.md#drawing-inside-clayline).
- **Make a vessel in Mesh Mode.** In Shape Maker, blend a star foot into a round or triangular rim and pull the curve handles to shape the shoulder. You can also open STL, OBJ, PLY or 3MF. Slice the model into rings and layer up to three independent weaves to add ribs, spirals and custom textures.
- **Add image relief:** combine up to three Images with those Weaves. Choose from 189 catalogue depth maps, including 20 paisley designs, or upload grayscale or color artwork. Repeat a tile around the exterior or place a single stamp; move, resize, rotate, flip and invert it. Repeating fields fit to a combination of angle and spacing that closes around the wall, with the applied result shown beside the controls.
- **Control clay and structure:** every Weave and Image has independent depth, lobe/cove response, clay flow, extrusion track, skip layers and fades. Use hollow walls, solid fill or sparse ribs, floors and roof skins, or a continuously rising Vase path where the form permits.
- **Hold up what leans out:** add a wider base, radial curtains of clay round the piece, or one support where you click. Each is laid as part of the wall's own line, so the nozzle never lifts or crosses the piece to reach it, and is trimmed off once the piece stiffens.
- **Tile a wall from a relief:** give Tessellations a relief sculpture, as a model or as a picture where lighter is higher, set the wall's fired size and a grid, and it writes one OBJ or STL for every tile, named by row and column, with a French cleat groove or a flat back, and each tile's print file beside it. Each tile is a hollow loop that prints standing on its edge; open one in Mesh Mode to look at it or slice it another way. Nothing made this way has been printed yet.
- **Decorate a wall or one tile.** Lay a weave or picture across a wall, repeat it per tile or select one tile and open it in Mesh Mode. A later wall edit takes precedence for the settings it changes.
- **Inspect and keep your work.** Use the 2D and 3D previews, move-by-move scrubber, flow coloring, reports and warnings. Portable projects keep source drawings or the model together with settings, Weaves, Images and uploaded artwork. Export G-code for the printer or sliced coils as an OBJ for another program.

![Images shaping a tapered, lobed vase in the real local studio](guide/images/clayline-images-vase.png)

The 189 catalogue tiles use their original 16-bit grayscale depth maps. Middle
gray preserves the wall, light pushes outward, dark pulls inward and transparent
areas leave the effect neutral. **Fade in** and **Fade out** ease an effect's
relief and clay changes together while its pattern stays registered to the form.

The [user guide](https://peterkatz.github.io/clayline/) covers all three workflows and
[Images](https://peterkatz.github.io/clayline/weave/#05-images) in detail.
The screenshot shows a toolpath preview of the Hex Truchet relief.

## Current status

Status is based on committed evidence bundles under `docs/verification/` in the
maintainer's development repository. They are not part of this public snapshot
because they were built from the maintainer's own print jobs.

Since 0.15.1 the supports pass their own tests again: the base's rings stand within
Base allowable overhang, and curtains are no longer reported short when they
reach everything they were placed for. The regular suite has one long-standing
failure here, a comparison with a historical Grasshopper reference that is
outside tolerance; two more tests that need private saved jobs fail in the
maintainer's checkout and are skipped in this public snapshot, which omits
private job and reference fixtures. Neither the lead-in ring from 0.15.0 nor
the supports as laid since 0.14.5 has a print recorded here.

| Milestone | Current verdict | Evidence / remaining gate |
|---|---|---|
| M0 — contracts and fixtures | PASS | M0 status |
| M1 — SVG ingest and flattening | PASS, independently verified | M1 status |
| M2 — profiles, emission, lint, calibration | Software PASS; physical calibration results pending | M2 status |
| M3 — continuous planner and warnings | Software PASS, independently clean-clone verified | M3 status |
| M4 — layers, drape mode, pages | Software PASS; flow `1.0` and overlap `0.20` remain provisional | M4 status |
| M5 — preview and report | Software PASS | M5 status |
| M6 — CLI, Python facade, local UI | Software PASS, independently clean-clone verified | M6 status |
| M7 — kiss-hop and release | Software PASS; physical product exit accepted | M7 status |
| M8 — native macOS app | PASS; Developer ID-signed and notarized 0.1.0 download published | M8 status |
| M9 — artist-first UX overhaul (scrubber, honest defaults, fuse/lap re-cut, pages sidebar, live bed fit) | PASS — verified live in-app + two independent clean-env verifiers | M9 status |
| M10–M14 — Mesh Mode | Software PASS; synthetic, real TwistTumbler/GH parity, clean-snapshot, and installed-app gates verified | M13 status · M14 status · completion audit; current nozzle confirmation remains pending |
| M16 — Weave print range + reprint-this | Software PASS; real tumbler broken-rim trim restores Z-blend and reproducible restore is byte-identical | M16 status |
| Tiles product exit | ACCEPTED | Full PotterBot XL tiles printed and accepted by Pete, 2026-09-18 |
| Weave product exit (M15) | ACCEPTED | Weave forms printed and accepted by Pete, 2026-09-18; M15 status and print sheet |

## Reading your toolpath

After **Slice**, the preview shows exactly what will be exported — it is drawn
from the same audited trace as the G-code, never a simplification.

- **Scrub the print.** Drag the slider under the preview to watch the print
  from any move to any move, or press play to animate the nozzle. Arrow keys
  step one move, Shift+arrows one stroke, PageUp/PageDown one pass.
- **Isolate a pass.** Tiles are built by repeating the path; the pass chips
  (1…N) show any single pass on its own — essential in drape mode, where all
  passes can share one nominal Z.
- **Read the readout.** While scrubbing you always see the move number, X/Y/Z,
  whether clay is flowing (extruding / travel / non-deposit tail), the pass,
  the page, and which SVG element the line came from.
- **Trust the Construction block, question the Warnings.** Fuse points and
  laps are how coil tiles are built and live under *Construction*; anything
  under *Warnings* is something you may actually want to change.

The stats panel separates plan facts (strokes in your design) from motion
facts (passes × strokes the machine runs), and the pass control always shows
the physical result: "6 passes × 2.0 mm = 12 mm tall".

## Use the Mac app

Clayline now has a native Apple-silicon app for macOS 14 or newer. The app bundles
the Python slicing engine and the complete interface, so normal use does not need
Python, Terminal, a browser, or an internet connection.

The app carries a gallery of 98 example drawings, sorted into folders by
tradition. **Browse the gallery** in the Design step, or **File → Open from
Gallery…**, opens it; until you have opened a drawing from a folder of your own,
adding a drawing starts there too. The folders are built at packaging time from
[examples/gallery-manifest.json](examples/gallery-manifest.json) by
`tools/build_gallery.py`; the source files stay flat under `examples/`.

Open **Clayline** and choose **Draw in Clay** for an SVG or an on-bed drawing,
**Mesh Mode** to make a vessel or open a model, or **Tessellations** to build
a tiled wall. In Draw, arrange passes and select **Slice job**. In Mesh,
choose **Slice form**, then adjust the surface. In Tessellations, choose
**Review & save** to see the output options. Use the export buttons or
**Shift-Command-E** to save
G-code through the native macOS save panel. **Command-S** saves the whole job instead — the drawings or the
model, and every setting — as one Clayline project file, and **Shift-Command-O**
opens one again with everything as you left it. **Command-O** imports more SVGs,
and SVGs or `.clayline` projects opened from Finder are handed to the running
app. When you close the window or quit, Clayline asks you to
[review unsaved work](guide/install.md#closing-your-work) in each mode.

To work on the open piece from Terminal, Codex or Claude Code, see
[Control the running Mac app](guide/automation.md). The bundled `studio` command
can inspect the active project, adjust a form, check individual toolpath moves
and save a project copy. Any process running as your Mac user with access to
the local socket can read and change the studio’s work.

In Draw, each row in **Passes** prints once and builds above the previous row.
**Repeat pass** adds another tier; drag rows to change their order. Each keeps its
own size and placement, and the **Bed map** shows whether the drawings fit before
you slice.

The bundled engine listens on a random localhost port for the life of the app. A
new private session cookie is required on every launch, and the helper exits when
Clayline quits. It is not a cloud service and does not expose the studio to the
LAN.

The public download on the [Releases page](https://github.com/peterkatz/clayline/releases/latest)
is a signed arm64 build. Developers can assemble the same `build/Clayline.app`
with `make mac-app` and notarize their own with `make notarize`; that build step
is not part of the ceramicist workflow.

## Developer/source install (optional)

Python 3.11 or newer is required. The primary isolated CLI install is:

```console
cd clayline
pipx install '.[ui]'
clayline --version
```

The `[ui]` extra installs the local web studio. For only the CLI and Python API,
use `pipx install .`.

Clayline owns its deterministic emission core. Installation resolves only declared
package-index dependencies; it no longer fetches a G-code engine from a Git
repository. Apart from the Mac app's update check, which asks first, Clayline
makes no external network calls at runtime.

If you do not use `pipx`, install into a virtual environment:

```console
cd clayline
python3 -m venv .venv
. .venv/bin/activate
python -m pip install '.[ui]'
clayline --version
```

## Mesh Mode in 60 seconds

Choose **Mesh Mode → Shape Maker**. Pick **Star** for the foot, **Triangle** for the rim
and **Vase** for the wall. Set **Start** to **15%** and **End** to **94%**. Look at **Bottom**
and **Top** to see the two outlines, then return to **3D**.

![Shape Maker in Dark appearance with a star foot, a triangular rim and green handles on the shoulder](guide/images/shape-maker-transition.png)

Click a dot and drag a green square to shape the curve. Hold **Option** to adjust one
side independently. **Delete** removes a dot, and deleting the top dot lowers the rim
to the next one. **Done** places the vase on the bed. Use **Save project** to keep the wall editable.
[Shape Maker walkthrough](guide/weave.md#shape-the-wall-and-rim) · [Curve controls](guide/weave.md#make-a-longer-curve)

Click the vase to show the [turntable](guide/weave.md#open-and-place-a-model).
Drag the angle at its foot to turn the vase, or choose **Tilt X** or **Tilt Y**.
Drag the height beside it to resize the whole form. Choose **Slice form** to see
the result with your Weaves and Images. **Rotate & resize** brings the
turntable back after slicing. If you made no changes, **Back to print path**
returns you to the same slice.

![Flower to Star on the Mesh Mode turntable with the height gauge beside it](guide/images/turntable.png)

Choose **Clayline → Settings… → Appearance** for **System**, **Light** or **Dark**.
In the browser, use the half-filled circle beside **mm / in**.

Try **Cone** and choose **Closed top** to make a point. The slice shows
where the last coil closes the tip.

Open **Edit Weaves…** or **Edit Images…**. Choose a layer on the left, then
use **Wave** or **Image**, **Clay flow**, and **Skip & fade** on the right.
Higher flow appears lighter and lower flow darker. Set **Pattern off** to
**0** for continuous coverage. **Done** returns to your project.
[Using the surface editors](guide/weave.md#surface-editors)

![The image editor showing combined flow on a flower vase](guide/images/edit-images-flow.png)

In **Tessellations**, a new wall starts with a clean surface. Use **Copy
surface from Mesh Mode** if you want the same artwork. Select a tile and
choose **Open in Mesh Mode** to customize it, then **Back to the wall**.
A later wall-wide depth change updates every tile’s depth and leaves
unrelated settings alone. [Working on one tile](guide/tessellations.md#one-tile)

![Tile r02c04 with a custom surface among 23 plain tiles](guide/images/tessellations-one-tile.png)

Choose **3D → Back** to see where the rails run. **Show tiles** highlights
pieces that need extra support along a curved edge.
[See the fish-scale example](guide/tessellations.md#06-tile-design)

**Export mesh…** by the preview, or **File → Export Mesh…** in the Mac app,
offers **Printed coils** with layer lines after slicing and **Designed surface**
with supported geometric Weaves and Images, without bead lines. Both write OBJ
in millimetres. The surface export covers the whole placed form and reports any
unsupported geometry or wall mode instead of losing its design.

Mesh Mode turns a closed OBJ, STL, 3MF, or PLY mesh into an in/out wobble or
woven vessel path. The runnable walkthrough deliberately uses a small
**synthetic stand-in**. Real TwistTumbler exports and their Grasshopper
statistics reference live under `tests/fixtures/reference/`; they are frozen
verification inputs, not machine-ready example jobs.

First inspect the placed mesh and slice statistics without building a pattern
or writing artifacts:

```console
clayline weave examples/weave/pete-job.obj \
  --layer-height 2 \
  --sample-spacing 1 \
  --dry-run
```

Then execute the canonical synthetic job and lint its exact output:

```console
bash examples/weave/pete-job.sh demo-out/weave-pete-job
```

Open `demo-out/weave-pete-job/pete-job.html`, read the warning and JSON report,
and inspect the G-code before any machine use. The pattern file carries its
waveform, extrusion curve, amplitude, wavelength, twist, z-blend, bottom, and
seam settings. The recipe repeats those values as CLI overrides to make the
complete public surface legible. Built-in wave presets are `flat`, `sine`,
`triangle`, `sawtooth`, `rounded-square`, `pulse`, and `noise`; use an explicit
seed for reproducible Noise, for example `--wave noise --wave-seed 8675309`.

Wavelength is physical spacing in millimetres. Every closed ring uses its own
half-up rounded whole wave count so the seam closes exactly. On a taper, that
keeps approximate peak spacing constant while ribs and over-under alignment
intentionally drift as circumference changes. A weave whose settings carry
`"hold_wave_count": true` (the studio's **Keep the same number of waves**, off
by default and set per weave) instead fits one count, by the same rounding, at
the widest ring of each continuing part of the form and holds it on every
closed ring of that part, so ribs stack up a taper while the spacing narrows.

Print only a test or trimmed wall band with one-based, inclusive layer numbers:

```console
clayline weave model.obj --layer-range 8 20 -o model-8-20.gcode
```

The selected band is a live Stage-B view of the cached slice and is rebased to
the bed; it never slices the mesh again. Its G-code states, for example,
"printing layers 8–20 of 32, rebased to the bed." Bottom layers are unavailable
unless the range begins at source layer 1.

Restore every saved Weave setting and pattern from a reproducible artifact:

```console
clayline weave --from previous.gcode model.obj -o reprint.gcode
```

If the original mesh sits beside the G-code under the filename recorded in its
header, the mesh argument may be omitted. Restore compares SHA-256 content—not
just the filename—and warns honestly before continuing with a different mesh.

Without the model, ask for the form to be made from the print file itself:

```console
clayline weave --from previous.gcode --form-from-print -o again.gcode
```

This happens only when no model is given and none sits beside the print file.
The form is the printed surface, pattern and all, written beside the output
(into the current folder when no output is named) as `previous-as-printed.obj`
at the size and place it printed, and it holds only the layers that printed.
Every weave is switched off so the pattern isn't laid on twice. A `MADE form
from …` line says so. A print Clayline can't make a form from stops with an
`ERROR:` line saying why.

## Previewed G-code in ten minutes

These commands run from the repository root and write only to `demo-out/`. They
generate a three-layer, constant-height drape job; they do **not** authorize a
printer run.

First inspect the profile and available nozzle choices:

```console
clayline profiles list
clayline profiles show potterbot-xl
```

Then generate G-code, a 2D plan, an offline 3D preview, and a JSON report from the
same emission trace:

```console
mkdir -p demo-out
clayline plan examples/gallery/rings-grid.svg \
  --profile potterbot-xl \
  --nozzle 5 \
  --layers 3 \
  --layer-height 2 \
  --scale fit:180 \
  --z-mode drape \
  --standoff 20 \
  --z-step 0 \
  --reproducible \
  -o demo-out/rings-grid.gcode \
  --plan-png demo-out/rings-grid-plan.png \
  --preview demo-out/rings-grid.html \
  --report demo-out/rings-grid-report.json

clayline lint demo-out/rings-grid.gcode
```

Open `demo-out/rings-grid.html` in a browser and inspect every warning, travel,
layer, bound, and profile parameter. The tile fixtures intentionally surface real
crossing, curvature, spacing, and open-end warnings. Warnings exit zero but print
loudly; add `--strict` when you want any warning to fail a planning command.

For the local studio, run:

```console
clayline ui
```

It opens on `http://127.0.0.1:8765`. The server binds to localhost only. Use
`clayline ui --no-browser` when you do not want it to open a browser tab.

## Calibrate before printing

Do not treat the demo's default flow `1.0`, the default overlap, or a lint-clean
file as physical calibration. Select the nozzle actually fitted to the machine,
generate the calibration set, and read the generated instructions:

```console
clayline calibrate all \
  --profile potterbot-xl \
  --nozzle 5 \
  -o demo-out/calibration

cat demo-out/calibration/PRINT-INSTRUCTIONS.txt
clayline lint demo-out/calibration/flow-ladder.gcode
clayline lint demo-out/calibration/ring.gcode
clayline lint demo-out/calibration/kiss-pair.gcode
```

On the machine, the intended order is flow ladder, ring closure, then kiss-pair
fusion. Inspect each file before motion and record the accepted flow and overlap.
Those physical selections are still pending for this project; no value in the
README substitutes for them.

## Sequential multi-page jobs

Multiple SVG arguments form an ordered job. Each page prints all of its layers
before the next page starts. The default `--page-mode bed` arranges those pages
side by side. In Bed mode, `--split-pages` also writes independently printable
per-page files; the combined file remains the sequential job. For the PotterBot
profile, `--page-pause` is a timed dwell in seconds, so choose enough time for the
intended canvas workflow and verify the emitted pause commands yourself.

```console
clayline plan \
  examples/gallery/rings-grid.svg \
  examples/gallery/rosette.svg \
  examples/gallery/petal-flower.svg \
  --profile potterbot-xl \
  --nozzle 5 \
  --layers 2 \
  --layer-height 2 \
  --scale fit:100 \
  --z-mode drape \
  --standoff 20 \
  --z-step 0 \
  --page-gap 25 \
  --page-pause 30 \
  --split-pages \
  --reproducible \
  -o demo-out/tiles.gcode \
  --plan-png demo-out/tiles-plan.png \
  --preview demo-out/tiles.html \
  --report demo-out/tiles-report.json

clayline lint demo-out/tiles.gcode
```

To repeat one design as separate pages, pass one SVG plus `--copies N`.

For layered relief, `--page-mode stack` auto-centers every SVG on the same origin
and raises each later page above the accumulated stack. In calibrated mode the
next first layer starts one first-layer height above the prior top. In drape mode,
the standoff is measured above that top. The report lists every page's Z range and
the total stack height; `over_void` identifies upper paths without a supporting
bead within one bead width (information in drape mode, warning in calibrated).
Stack mode is combined-output-only. `--split-pages` is rejected because each
standalone file would replay the profile's fixed start block; on a built stack,
that motion can descend into printed material. Bed-mode split export is unchanged.

```console
clayline plan \
  examples/gallery/rings-grid.svg \
  examples/gallery/rosette.svg \
  --page-mode stack \
  --profile potterbot-xl \
  --nozzle 5 \
  --layers 2 \
  --z-mode drape \
  --standoff 20 \
  --z-step 0 \
  --reproducible \
  -o demo-out/relief-stack.gcode \
  --preview demo-out/relief-stack.html \
  --report demo-out/relief-stack-report.json
```

## Python API

The facade below matches the current immutable pipeline: ingest once, plan once,
stack and emit once, then derive the report and previews from that exact prepared
trace.

```python
import json

import clayline as cl

design = cl.load_svg("examples/gallery/rings-grid.svg", scale="fit:180")
plan = design.plan(nozzle=5.0, weld_tol=0.25)
result = plan.stack(
    profile="potterbot-xl",
    layers=3,
    layer_height=2.0,
    alternate=True,
    z_mode=cl.ZMode.DRAPE,
    standoff=20.0,
    z_step=0.0,
    reproducible=True,
)

print(json.dumps(result.report().to_dict(), indent=2, sort_keys=True))
result.plan_png("demo-out/api-rings-grid-plan.png")
result.preview("demo-out/api-rings-grid.html")
result.write_report("demo-out/api-rings-grid-report.json")
result.write_gcode("demo-out/api-rings-grid.gcode")
```

For multi-page or fully parameterized integrations, build a
`clayline.PipelineRequest` and pass it to `clayline.build_pipeline`.

### Weave Python facade

The mesh facade follows the same one-result rule: slice once, modulate once,
then derive every artifact from that immutable audited result.

```python
import json

import clayline as cl

form = cl.load_mesh("examples/weave/pete-job.obj", up="z")
sliced = form.slice(layer_height=2.0, sample_spacing=1.0)
job = sliced.modulate(
    pattern="examples/weave/pete-job.pattern.json",
    extrusion="pattern",
    amplitude=3.0,
    wavelength=18.0,
    twist=0.5,
    z_blend=True,
    level_rim=True,
    bottom_layers=3,
    seam="chained",
    overlap_fraction=0.2,
    reproducible=True,
    prime_mm=0.0,
    end_early_mm=0.0,
)

print(json.dumps(job.report().to_dict(), indent=2, sort_keys=True))
job.preview("demo-out/api-pete-job.html")
job.write_report("demo-out/api-pete-job-report.json")
job.write_gcode("demo-out/api-pete-job.gcode", profile="potterbot-xl")
```

The `profile` passed to `write_gcode` must match the profile already used for
mesh placement and emission. To change profiles or flow, rebuild the immutable
result so the preview, report, lint, and exported bytes cannot diverge.

## Drape mode is nominal, not a simulation

With `--z-mode drape --standoff 20 --z-step 0`, commanded print Z stays at a
constant nominal 20 mm. The preview shows the commanded toolpath. It cannot predict
where a falling, stretching wet coil will land, how prior coils will deform, or how
quickly the growing tile approaches the nozzle. Crossings are demoted to information
in drape mode because they can be intentional, not because the physical risk has
disappeared. Start conservatively and watch clearance continuously.

Calibrated mode instead follows layer height and applies first-layer behavior. A
helical ramp is intentionally incompatible with drape mode.

## Printer profiles and trust

- `potterbot-xl` is **verified only for the facts recovered from Pete's successful
  reference print and the cited vendor specifications**: start/end blocks,
  absolute extrusion, virtual 1.75 mm filament E math, machine center, work and
  machine bounds, and 30/40/120 mm/s profile speeds. That evidence does not
  establish clay flow, current machine state, or a successful Clayline tile print.
- `generic-marlin-paste` and `generic-reprap-paste` are explicitly
  **UNVERIFIED** templates. Replace their bounds, speeds, nozzle list, and G-code
  with evidence from your own printer before considering motion.
- `clayline profiles show NAME_OR_PATH` exposes the selected facts. A local TOML
  path uses the same loader and validation as a bundled profile.

## Offline and private at runtime

Clayline has no telemetry. Its one external network request is the Mac app's
update check: on its second launch the app asks whether to check automatically,
and if you agree it reads the update list on the guide site about once a day;
**Check for Updates…** in the Clayline menu checks on demand. Slicing, previews
and saving never use the network. The web
UI binds to `127.0.0.1`; its assets are packaged locally. The Mac app adds a
per-launch authenticated session on an ephemeral loopback port and shuts its helper
down with the app. Generated Plotly HTML previews are self-contained and can be
opened offline. Source installation may need the configured package index unless
the declared dependencies are already cached.

## Known limitations

- Flow, overlap and ring-closure numbers are starting points; tune them from
  your own prints. Full-tile drape and Weave prints have been made and accepted.
- M7 software acceptance is green after Pete approved the 152.4 mm photo
  tracings as the canonical fixtures. At the unchanged default 1 mm fuse
  tolerance, rings-grid is **1 stroke / 0 travels**, rosette is **1 / 0**, and
  petal-flower is **2 / 1**.
- Current examples contain substantial, intentionally visible planner warnings.
  They are test and inspiration assets, not cleared production files.
- In the app, an SVG with filled shapes, text or a placed picture gets lines made
  from what it shows, previewed before slicing. The command line and `load_svg`
  read stroked centerline geometry only, and report filled-only artwork as dropped.
- There is no send-to-printer, non-planar draping, Windows app, or PyPI release.

See the [examples gallery](examples/README.md), the
product contract, and [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Copyright (C) 2026 Pete Katz. Clayline is released under the GNU General Public
License, version 3; see [LICENSE](LICENSE). Contributions are accepted under the
contributor agreement in [CONTRIBUTING.md](CONTRIBUTING.md).
The vendored Plotly.js UI asset is MIT-licensed; its full notice ships beside the
asset at `src/clayline/webui/static/plotly-LICENSE.txt`.
