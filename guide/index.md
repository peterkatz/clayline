<div class="cl-hero" markdown>

![](assets/clayline-mark.svg){ .cl-hero-mark alt="" }

# Clayline Toolpath Studio

<p class="cl-promise">Draw in clay, shape a vessel or tile a wall.<br>See the path your printer will follow.</p>

<div class="cl-hero-actions" markdown>
[Download for Mac](https://github.com/peterkatz/clayline/releases/latest){ .md-button .md-button--primary }
[Read the guide](install.md){ .cl-quiet }
</div>

<p class="cl-fineprint">Version 0.27.1. For Apple silicon Macs running macOS 14 or later. Free and open source.</p>

</div>

<figure class="cl-demo" markdown>

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="images/shape-maker.png">
  <img src="assets/clayline-demo.gif" width="1184" height="768" alt="Shape Maker, a woven vase, an individual wall tile and a flower drawing in Clayline">
</picture>

<figcaption>Shape a star vase, add a weave, decorate one wall tile and follow the path of a flower drawing.</figcaption>
</figure>

## Three ways to work

<div class="cl-cards" markdown>

<div class="cl-card cl-card--draw" markdown>

![The gallery's Petal flower printing from its line drawing, the nozzle laying coil over its rings](images/prints/rosette-tile-printing.jpg)

### Draw in Clay

Draw directly on the bed, bring a line drawing from any vector app as an SVG, or start from the 98 drawings in the gallery. Shape curves, mirror and repeat a motif, fill closed areas with coil, or trace over a reference photo. Repeat the design in ordered passes to build a tile, or let the coil drape from a raised nozzle for open lacework.

</div>

<div class="cl-card cl-card--weave" markdown>

![Glazed vessels sliced from 3D models, with ribbed and spiral walls](images/prints/ribs-and-spirals.jpg)

<div id="weave-mesh" aria-hidden="true"></div>

### Mesh Mode {#mesh-mode}

Start in [Shape Maker](weave.md#shape-maker) or open a model. Give a star a vase profile, pull a cone to a point or shape a bowl by dragging the wall. Add ribs, wrap an image around the form or stamp one motif. [Try Mesh Mode](weave.md).

Hold up the parts that lean out with a wider base, with thin curtains of clay round the piece, or with one support placed where you click. Every support is part of the one line the nozzle draws. [Explore Supports](weave.md#07-supports).

</div>

<div class="cl-card cl-card--wall" markdown>

![Clayline highlights six edge pieces in teal on the back of a fish-scale wall. Wooden rails run through the rows.](images/tessellations-edge-rails.png)

<div class="cl-card-words" markdown>

### Tessellations

Start with a blank 36 × 24 inch wall or bring in a relief. Run a pattern across the joints, repeat it on each tile or [decorate a single tile](tessellations.md#one-tile).

Turn the wall around to [check the rails](tessellations.md#06-tile-design). The teal tiles in this example need extra support.

The full wall workflow still awaits a physical print and firing test. [Explore Tessellations](tessellations.md).

</div>

</div>

</div>

Draw in Clay and Mesh Mode show the nozzle path in 2D and 3D, with a move-by-move scrubber and a **Before you print** panel for print time, clay use, travels and warnings. The preview comes from the same trace as the exported G-code.

## What you can make

| You want to… | What Clayline gives you |
|---|---|
| Draw a tile, ornament or open lacework | A drawing surface with editable lines and curves, shapes, mirroring, repeats, photo references and 98 gallery drawings. [Draw in Clay](tiles.md) |
| Build height from a drawing | Ordered, repeatable passes, filled areas, conventional layer heights or raised-nozzle drape settings. [Passes and layers](tiles.md#03-passes) |
| Make a vessel from scratch | [Shape Maker](weave.md#shape-maker) combines six footprints with six wall profiles. Choose an open or closed cone, adjust the dimensions and drag the wall to reshape it. |
| Shape the surface of a vessel | Layer up to three [weaves](weave.md#04-pattern) with independent depth, spacing, clay flow and layer settings. |
| Put a motif or an all-over relief on a form | Three Images with 189 catalogue depth maps, including 20 paisleys, plus grayscale and color uploads. Repeat around the wall or place a single stamp, then move, resize, rotate, flip or invert it. [Images](weave.md#05-images) |
| Control the wall and its interior | Depth and clay flow, skips and fades for each effect; spiral Vase mode; hollow walls, solid fill or sparse ribs, with floors and roof skins where needed. [Mesh Mode workflow](weave.md#the-workflow-top-to-bottom) |
| Hold up a wall that leans out | A wider base, radial curtains, or one support where you click, each laid as part of the wall's own line and trimmed off afterwards. [Supports](weave.md#07-supports) |
| Make a relief larger than the printer | A wall of tiles cut from a relief sculpture, or a blank wall with a picture laid on it, each tile with a groove for a wooden rail, a notch for a strip, or a flat back, saved one file to a tile with its print file beside it. [Tessellations](tessellations.md) |
| Decorate a wall or a single tile | [Edit the surface](tessellations.md#08-weaves-and-images) across the whole wall, repeat it per tile or open just one tile in Mesh Mode. |
| Keep working on a design later | [Save a project](weave.md#saving-your-project) to keep the drawings or model, settings and uploaded artwork together. Export G-code for the printer or sliced coils as an OBJ. |

## Out of the kiln

Tiles and vessels printed from Clayline files on a PotterBot 10 XL, then fired and glazed.

<div class="cl-photos" markdown>

<figure markdown>

![A glazed bowl seen from above, its ribs winding into the centre](images/prints/spiral-bowl-glazed.jpg)

<figcaption>A wave turned a little each layer, seen from above</figcaption>
</figure>

<figure markdown>

![A dark glazed bowl with a star-shaped rim and spiral ribs](images/prints/spiral-star-bowl.jpg)

<figcaption>A spiral wave over a lobed form</figcaption>
</figure>

<figure markdown>

![A blue and white glazed form twisted like a pinwheel, with fine ribs](images/prints/pinwheel-blue.jpg)

<figcaption>A twisted form with fine ribs</figcaption>
</figure>

<figure markdown>

![A small green glazed vessel with scalloped spiral ridges](images/prints/pulse-spiral-green.jpg)

<figcaption>A scalloped wave twisted into a spiral</figcaption>
</figure>

<figure markdown>

![An orange glazed tile of open lacework](images/prints/drape-tile-glazed.jpg)

<figcaption>A drawing draped from a raised nozzle</figcaption>
</figure>

<figure markdown>

![A red and white glazed tile: a rosette inside a border of rings](images/prints/rosette-tile-glazed.jpg)

<figcaption>The gallery's Petal flower, in stacked passes</figcaption>
</figure>

</div>

## From star to vase

<figure class="cl-demo" markdown>

![Five-point star footprint with a 48-degree twist and a draggable vase wall](images/shape-maker.png)

<figcaption>Choose Star and Vase in <a href="weave/#shape-maker">Shape Maker</a>. Pull the dots to open the rim or fill out the belly.</figcaption>
</figure>

## Images that follow the wall

A repeating Image keeps its repeat count as the form narrows or widens. Turn the whole design and Clayline fits an angle and spacing that close around the wall, showing the applied values beside the controls. A single stamp follows the surface in millimeters and can move across the wrap in one piece. Both stay attached to the original form when the nozzle's print start changes.

Middle gray preserves the wall, light pushes it out and dark pulls it in. Each Image has the same depth, clay-flow and skip-layer controls as a Weave. **Fade in** and **Fade out** ease both its relief and its clay changes together. Use them on Weaves too.

<figure class="cl-demo" markdown>

![The Images editor showing lighter and darker clay on a tapered flower vase](images/edit-images-flow.png)

<figcaption>Hex Truchet on a flower vase. In Clay flow, lighter clay shows higher flow and darker clay shows lower flow.</figcaption>
</figure>

## Start from a drawing

<div class="cl-gallery" markdown>

![Celtic triquetra](assets/gallery/celtic-triquetra.svg)

![Rosette](assets/gallery/rosette.svg)

![Flower of life](assets/gallery/flower-of-life.svg)

![Alhambra lattice](assets/gallery/alhambra-lattice.svg)

![Petal flower](assets/gallery/petal-flower-155mm.svg)

![Moorish lattice](assets/gallery/moorish-lattice.svg)

</div>

<p class="cl-fineprint">Six of the 98 drawings that come with the app. Open one, redraw it, or bring your own.</p>

## Where to start

- [Install](install.md): get the app running and pick your printer.
- [Draw in Clay](tiles.md): from a line drawing to a printed tile.
- [Mesh Mode](weave.md): from a 3D model to wave patterns, image relief and a printable wall.
- [Tessellations](tessellations.md): from a relief sculpture to a wall of tiles, printed one at a time.
- [Printing](printing.md): what the printer does with the file, and the three settings that decide how the first layer lands.
- [Troubleshooting](troubleshooting.md): the first layer scraped, the start blob is huge, the model loads sideways.

## Questions

Stuck, or wondering whether Clayline can do something? Ask under [Questions](https://github.com/peterkatz/clayline/discussions/categories/q-a) on Clayline's GitHub page; you'll get an answer there, and so will the next person who wonders the same thing. A file that won't slice or a print that went wrong goes under [Issues](https://github.com/peterkatz/clayline/issues) instead, with the drawing or model and the settings you used.

## Built for real printing

Clayline was built around a PotterBot 10 XL and shaped by real prints. Everything runs on your Mac: no account, no cloud, no internet connection needed. Nothing ever prints from the app itself. It writes a file, you look it over, and you take it to the printer.

<figure class="cl-photo" markdown>

![Seven glazed pieces on a tray: ribbed cones, spiral bowls, a star-shaped bowl and a twisted form](images/prints/seven-pieces.jpg)

<figcaption>Seven pieces sliced from 3D models and printed on the same machine: ribs, spirals, a star-shaped bowl and a twisted form.</figcaption>
</figure>

!!! warning "Printer files move real machinery"
    Clayline checks every file against the printer's limits, not against your actual printer, clay, nozzle, or the space around it. Look the file over, keep the emergency stop within reach, and stay with the printer. Read [Safety](safety.md) before your first run.
