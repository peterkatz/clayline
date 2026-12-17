<div class="cl-hero" markdown>

![](assets/clayline-mark.svg){ .cl-hero-mark alt="" }

# Clayline {#clayline-toolpath-studio}

<p class="cl-promise">A free Mac app for 3D printing with clay.</p>

<div class="cl-hero-actions" markdown>
[Download for Mac](https://github.com/peterkatz/clayline/releases/download/v0.34.0/Clayline-0.34.0.zip){ .md-button .md-button--primary }
[How to install](install.md){ .cl-quiet }
</div>

<p class="cl-fineprint">Version 0.34.0 · Apple silicon · macOS 14 or later</p>

</div>

<figure class="cl-photo" markdown>

![Glazed pieces on a tray, including a star bowl and ribbed cones](images/prints/seven-pieces.jpg)

<figcaption>These pieces were printed on a PotterBot 10 XL, then fired and glazed.</figcaption>
</figure>

Draw a tile, shape a vase or open a 3D model you already have. Then step through the whole print on screen, layer by layer, before you spend any clay on it. When it looks right, save the **G-code** file and take it to your printer.

<div id="three-ways-to-work"></div>

## What would you like to make? {#what-you-can-make}

The three modes allow you to do different types of creative things with ceramic printing.

<div class="cl-cards" markdown>

<div class="cl-card cl-card--draw" markdown>

![The printer lays a line of clay around the petals of a flower](images/prints/rosette-tile-printing.jpg)

<div id="start-from-a-drawing"></div>

### Draw in Clay

Draw in Clay lets you do essentially that. You can lay down flat lines of clay to build a tile or any other type of flat or layered design. For the flower above, the printer follows the same drawing several times to build up the tile.

[Make the flower tile](tiles.md#flower-tile) · [Move several shapes together](tiles.md#move-one-shape-or-several-together)

</div>

<div class="cl-card cl-card--weave" markdown>

![Glazed pots with straight and spiralling ribs](images/prints/ribs-and-spirals.jpg)

<div id="weave-mesh" aria-hidden="true"></div>
<div id="from-star-to-vase"></div>

### Mesh Mode {#mesh-mode}

Shape a cup, bowl or vase, or open a 3D model you already have. In Shape Maker, try a star at the foot and a circle at the rim. Pull the green handles to give the pot a long, smooth shoulder.

[Make a vase in Shape Maker](weave.md#shape-maker) · [Try three editable pots](weave.md#shape-the-wall-and-rim)

</div>

<div class="cl-card cl-card--wall" markdown>

<div class="cl-card-views" markdown>

![An oval wall of tiles seen from the front, with swallows in relief flying across the joints](images/home-wall.jpg)

![One tile from that wall in Mesh Mode, standing on its edge, with part of a swallow raised on its face](images/home-wall-tile.jpg)

</div>

<div class="cl-card-words" markdown>

### Tessellations

Tessellations lets you build large relief sculptures tile by tile. The first picture is a whole wall, with the birds carrying on across the joints. The second is one of its tiles opened in Mesh Mode, standing on its edge the way it prints. You can also repeat a design on each tile or [change just one](tessellations.md#one-tile).

[Plan a tiled wall](tessellations.md)

</div>

</div>

</div>

## Out of the kiln

These six pieces are a small sample of what can be printed. Four of them are coffee drippers, which are all essentially cones with different patterns on them. The two tiles show the two ways Draw in Clay can print: loops of clay dropped from a raised nozzle, and a drawing built up in passes.

<div class="cl-photos" markdown>

<figure markdown>

![A glazed coffee dripper seen from above, with spiral ribs meeting at the hole in the centre](images/prints/spiral-bowl-glazed.jpg)

<figcaption>Coffee dripper, seen from above</figcaption>
</figure>

<figure markdown>

![A dark glazed coffee dripper with a wavy, star-shaped rim](images/prints/spiral-star-bowl.jpg)

<figcaption>Coffee dripper with a star rim and twisted ribs</figcaption>
</figure>

<figure markdown>

![A blue and white coffee dripper with fine twisted ribs](images/prints/pinwheel-blue.jpg)

<figcaption>Blue and white pinwheel dripper</figcaption>
</figure>

<figure markdown>

![A small green coffee dripper with a scalloped spiral](images/prints/pulse-spiral-green.jpg)

<figcaption>Coffee dripper with scalloped ridges</figcaption>
</figure>

<figure markdown>

![An orange glazed tile made of overlapping loops](images/prints/drape-tile-glazed.jpg)

<figcaption>Tile: loops of clay dropped from a raised nozzle</figcaption>
</figure>

<figure markdown>

![Red flower with a border of pale rings](images/prints/rosette-tile-glazed.jpg)

<figcaption>Tile: the flower, built up in passes and glazed</figcaption>
</figure>

</div>

<div id="images-that-follow-the-wall"></div>

## Inside the app {#where-to-start}

<figure class="cl-demo" markdown>

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="images/shape-maker-transition.png">
  <img src="assets/clayline-demo.gif" width="1184" height="768" loading="lazy" alt="Clayline showing a vase with a star foot and triangular rim, a wall of tiles and a flower drawing">
</picture>

<figcaption>The first vase changes from a five-pointed star at the foot to a triangle at the rim.</figcaption>
</figure>

Try [curving the three sides of that triangular rim](weave.md#customize-a-foot-or-rim) while keeping the corners in place.

You can also [shape the curve of a bottle](weave.md#make-a-longer-curve) and [turn it on the bed](weave.md#open-and-place-a-model), [wrap a picture around a pot](weave.md#05-images) or [draw your own tile](tiles.md#drawing-inside-clayline). Save a project and come back to it later.

[Switch to a darker studio](install.md#appearance) · [Control Clayline from Terminal](automation.md) · [See what’s new](whats-new.md) · [Download the offline guide](https://github.com/peterkatz/clayline/releases/download/v0.34.0/Clayline-Guide-0.34.0.zip)

Clayline is open source and runs entirely on your Mac. There’s no account, and the only time it goes online is to look for a newer version of itself, which it asks you about first. Nothing ever prints from the app: it writes a file, you look the file over, and you take it to the printer.

## Will it work with my printer? {#built-for-real-printing}

Clayline was developed and tested on a PotterBot 10 XL. The settings for other clay printers come from their published specifications and have not been tested in print. Whichever you have, [choose your printer](install.md#choose-your-printer) and [print a small test](calibration.md) first, because your clay decides the real numbers.

## Questions

[Ask a question](https://github.com/peterkatz/clayline/discussions/categories/q-a) on GitHub, where the answer stays for the next person who wonders the same thing, or [report a problem](https://github.com/peterkatz/clayline/issues). If a design won’t slice, include the file and the settings you used so the problem can be reproduced.
