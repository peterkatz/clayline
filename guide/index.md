<div class="cl-hero" markdown>

![](assets/clayline-mark.svg){ .cl-hero-mark alt="" }

# Clayline {#clayline-toolpath-studio}

<p class="cl-promise">A free Mac app for 3D printing with clay.</p>

<div class="cl-hero-actions" markdown>
[Download for Mac](https://github.com/peterkatz/clayline/releases/latest){ .md-button .md-button--primary }
[How to install](install.md){ .cl-quiet }
</div>

<p class="cl-fineprint">Version 0.28.1 · Apple silicon · macOS 14 or later</p>

</div>

<figure class="cl-photo" markdown>

![Glazed pieces on a tray, including a star bowl and ribbed cones](images/prints/seven-pieces.jpg)

<figcaption>These pieces were printed on a PotterBot 10 XL, then fired and glazed.</figcaption>
</figure>

Draw a tile, shape a vase or open a 3D model you already have. Clayline shows you where the nozzle will go on each layer. When you’re ready, save the **G-code** file and take it to your printer.

<div id="three-ways-to-work"></div>

## What would you like to make? {#what-you-can-make}

<div class="cl-cards" markdown>

<div class="cl-card cl-card--draw" markdown>

![The printer lays a coil of clay around the petals of a flower](images/prints/rosette-tile-printing.jpg)

<div id="start-from-a-drawing"></div>

### Draw in Clay

Each line you draw becomes a coil of clay. For the flower above, the printer follows the same drawing several times to build up the tile.

[Make the flower tile](tiles.md#flower-tile)

</div>

<div class="cl-card cl-card--weave" markdown>

![Glazed pots with straight and spiralling ribs](images/prints/ribs-and-spirals.jpg)

<div id="weave-mesh" aria-hidden="true"></div>
<div id="from-star-to-vase"></div>

### Mesh Mode {#mesh-mode}

Start with a cylinder. Pull the sides out to make a bowl or pinch in the neck for a vase. Add straight ribs, then turn them a little on each layer to make a spiral.

[Make a vase in Shape Maker](weave.md#shape-maker)

</div>

<div class="cl-card cl-card--wall" markdown>

![A pattern of swallows continues across the joints of an oval tile wall](images/tessellations-wall.png)

<div class="cl-card-words" markdown>

### Tessellations

This oval wall prints one tile at a time. The birds cross the joints. You can also repeat a design on each tile or [change just one](tessellations.md#one-tile).

[Plan a tiled wall](tessellations.md)

</div>

</div>

</div>

## Out of the kiln

<div class="cl-photos" markdown>

<figure markdown>

![Spiral ribs meeting at the centre of a glazed bowl](images/prints/spiral-bowl-glazed.jpg)

<figcaption>Spiral bowl, seen from above</figcaption>
</figure>

<figure markdown>

![A glazed bowl with a wavy, star-shaped rim](images/prints/spiral-star-bowl.jpg)

<figcaption>A star rim with twisted ribs</figcaption>
</figure>

<figure markdown>

![Fine ribs on a blue and white twisted pot](images/prints/pinwheel-blue.jpg)

<figcaption>Blue and white pinwheel</figcaption>
</figure>

<figure markdown>

![Small green pot with a scalloped spiral](images/prints/pulse-spiral-green.jpg)

<figcaption>Scalloped ridges</figcaption>
</figure>

<figure markdown>

![An orange glazed tile made of overlapping loops](images/prints/drape-tile-glazed.jpg)

<figcaption>Loose coils dropped from a raised nozzle</figcaption>
</figure>

<figure markdown>

![Red flower with a border of pale rings](images/prints/rosette-tile-glazed.jpg)

<figcaption>The flower tile after glazing</figcaption>
</figure>

</div>

<div id="images-that-follow-the-wall"></div>

## Inside the app {#where-to-start}

<figure class="cl-demo" markdown>

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="images/shape-maker.png">
  <img src="assets/clayline-demo.gif" width="1184" height="768" loading="lazy" alt="Clayline showing a star vase, a wall of tiles and a flower drawing">
</picture>

<figcaption>To make the vase, choose Star and Vase in Shape Maker and set Twist to 48°.</figcaption>
</figure>

Try [wrapping a picture around a pot](weave.md#05-images) or [drawing your own tile](tiles.md#drawing-inside-clayline). You can save a project and come back to it later. Clayline is open source and works offline without an account.

## Will it work with my printer? {#built-for-real-printing}

Clayline was developed on a PotterBot 10 XL. It also includes settings for other clay printers. [Choose your printer](install.md#choose-your-printer) and [print a small test](calibration.md) to see how your clay behaves.

## Questions

[Ask a question](https://github.com/peterkatz/clayline/discussions/categories/q-a) or [report a problem](https://github.com/peterkatz/clayline/issues). If a design won’t slice, include the file and the settings you used.
