# Tessellations

Turn a relief sculpture into a wall of tiles. Give Clayline the relief, say how big the finished piece is on the wall and how many tiles it is cut into, and it writes one file for every tile. Print them one at a time and hang them side by side to make the relief at any size, far larger than the printer. Or start from a blank relief of any size and lay Mesh Mode's Weaves and Images across it. Switch to **Tessellations** at the top of the window.

![Tessellations with a relief of swallows cut into a grid of tiles: the settings on the left, the wall in the middle, Before you print on the right](images/tessellations-wall.png)

!!! warning "Nothing made this way has been printed yet"
    Tessellations is new. The tiles are checked the way every Clayline file is, but no wall has been printed, fired and hung from them. Print one tile and fire it before you commit to a wall.

## What Tessellations does

The relief is laid over the whole wall, then cut along a grid. Each tile takes its own piece of the surface and gets a back to hang by.

A tile prints standing on its left edge. Every layer is one loop of clay: across the tile's face, round its top edge, down its back and round its bottom edge. Because the face is drawn by the nozzle's own sideways movement, the relief comes out as a smooth surface instead of steps, and the tile is hollow, so it dries and fires evenly.

![One tile opened in Mesh Mode and sliced: a hollow loop standing on its edge, the relief on one side and the hanging groove on the other](images/tessellations-tile-sliced.png)

Clay can only lean so far from one layer to the next. Where the relief climbs more steeply than that, Clayline eases the edge into a slope. The picture of the wall always shows the surface as it will print, and **Before you print** says how much of it was changed.

## The workflow, top to bottom

Click a numbered section header to open or close it, as in the other modes. The wall in the middle redraws as you type.

### 01 Relief

Drop the sculpture on the box, or click it to choose a file. A relief is one of two things:

- **A 3D model** with a sculpted face and a flat back: STL, OBJ, PLY or 3MF. Clayline finds the flat back and reads the face opposite it.
- **A picture**, where the lightest parts stand highest off the wall and the darkest lie lowest: PNG, JPEG, TIFF, WebP, BMP or HEIC. A grey-scale height map from a sculpting program works well. A photograph gives a relief of its light and shade, which is seldom what you want.

For a model, two buttons appear under its name. **Face the other way** reads the other side as the sculpted face, for when the wall shows the back of the sculpture. **Quarter turn** turns the relief a quarter turn to the left on the wall. If the model has no flat back, a line says so: Clayline reads the side it faces.

The line under the name gives the relief's proportions, and for a model how deep the relief is against its width.

**New blank relief**, under the box, starts a wall with no sculpture on it: a flat face at any size, cut into any grid, ready for [Weaves and Images](#05-weaves-and-images). It starts as wide as the wall is set and half as tall. Type its **Width** and **Height** under **Wall**, and the number of tiles under **Tiles**. For a wall 4 ft wide and 2 ft tall in ten squares by three, switch the units to **in**, type 48 and 24, then 10 **Across** and 3 **Up**.

### 02 Wall

The size of the whole piece on the wall, **after firing**.

| Setting | What it does |
|---|---|
| **Width**, **Height** | The finished size on the wall, from the outer edge of the first tile to the outer edge of the last. Type either and the other follows, so the relief keeps its proportions. A blank relief has none to keep: type each. |
| **Relief depth** | How far the highest point stands above the lowest, after firing. It starts in proportion to the sculpture and shows **auto**. Type a depth to take over; click **auto** to follow the sculpture again. A picture has no depth of its own, so it starts three coil widths deep. A blank relief has no depth, so the box is not shown. |
| **Clay shrinkage** | How much your clay shrinks from wet to fired, as a percentage. Every tile is printed that much larger, so the fired wall comes out at the size you typed. |

A shallower relief keeps more of its steep edges. If the wall looks soft where the sculpture is crisp, lower **Relief depth** and watch **Steep edges eased** under **Before you print**.

Shrinkage matters most for the cleat tile: its groove has to fit a real wooden rail after firing. Measure your clay's shrinkage with a test bar if you don't know it.

### 03 Tiles

How the wall is cut. Give a count, or a tile size.

| Setting | What it does |
|---|---|
| **Across**, **Up** | How many tiles sit side by side, and how many rows there are. |
| **Tile width**, **Tile height** | The fired size of one tile. Type a size and Clayline uses the whole number of tiles that comes nearest. |
| **Gap between tiles** | The space left between neighbouring tiles on the wall, after firing. It comes out of the tiles: the wall stays the size you typed. |

Each tile is named for its place: **r01c01** is row 1, column 1. Row 1 is the bottom row and column 1 is the left column, as you face the wall. The names are drawn on the wall, and every file carries one.

A tile prints standing on its edge, so its **width** on the wall is its height on the printer. Clayline tells you if a tile is too big for the printer you chose.

### 04 Tile design

How each tile hangs.

- **Cleat tile.** A groove along the back hooks over a wooden rail whose top edge is cut at 45°: a French cleat. One rail carries a whole row. Set **Rail thickness** and **Rail height** to the board you will use; a 1 × 2 is 19 mm by 38 mm. The rail is not fired, so these are its real sizes. **Room around the rail**, under **Advanced**, is the play left in the groove so a tile still slides on when the clay has warped a little.
- **Flat tile.** A plain flat back, for a magnet, a hanger or adhesive. Each tile hangs on its own.

**Tile depth** is how far the lowest part of a tile's face stands off the wall after firing; the relief is added on top of it. It starts at the depth the design is drawn for and shows **auto**.

A cleat tile has to be tall enough for its rail. If the rows are too short, the middle of the window says how tall they need to be: use fewer rows, a smaller rail, or the flat tile. The rail also has to be at least two and a half coil widths thick, or the tile's hook has nothing to sit on.

### 05 Weaves and Images

A wall can carry the Weaves and Images a pot does in Mesh Mode. Turn **Weaves and Images** on, and Mesh Mode's own two panels, **Weaves** and **Images**, appear under the switch with every setting they have there: the wave and its presets, **Amplitude**, **Wavelength**, **Twist**, wave depth on the curves, **Clay flow**, **Skip layers** and the fades, for up to three weaves; and up to three Images, repeated or placed once, sized, moved, rotated and flipped. What each setting does is on the [Mesh Mode](weave.md) page.

- It is one pattern over the whole wall. It runs on from tile to tile, so ridges and pictures meet across the gaps.
- A wave runs up each tile, and **Twist** steps it across the wall, layer by layer. At Twist 0 the ridges run level along the wall.
- An Image hangs upright. Its **Position** starts from the middle of the wall, and 360° across is the wall's whole width.
- **Skip layers** and the fades count each tile's own layers.
- They are Mesh Mode's own Weaves and Images: a change here shows there too.

![A blank relief 4 ft wide and 2 ft tall in ten tiles by three, with a weave and an image laid across all of them](images/tessellations-blank-weave.png)

The line under the switch says how far the face moves in and out. Each tile is drawn that much deeper, so its back stays whole. The picture of the wall shows the pattern.

The sizes in the two panels are sizes as printed, as they are in Mesh Mode. With **Clay shrinkage** entered, an Amplitude or a Wavelength fires that much smaller.

Weaves and Images are laid as the coil is laid, so they are in the [print files](#print-files), not in the OBJ or STL files, which hold the plain tile. A wall with Weaves or Images prints layer by layer and without supports: turn **Vase mode** and **Supports** off in Mesh Mode before you save.

A new blank relief starts with the switch on. A sculpture you load starts with it off, and takes Weaves and Images as soon as you turn it on.

### 06 Printer and coil

**Printer** is the machine the tiles will print on. **Coil width** and **Layer height** are the ones you print with in Mesh Mode.

Each file is drawn half a coil inside the clay's outer surface, so the clay lands on the tile's true size. That only works at this coil width: print a tile with a different one and it comes out the wrong size, and the wall will not fit together.

**Most a layer may lean**, under **Advanced**, is how far one layer may sit to the side of the one below, as a share of the coil width. Lower it for a soft clay; the relief's steep edges are eased more.

### 07 Files

Choose **OBJ** or **STL** for the tiles' files. Both hold the tile in millimetres, at the size it prints.

**Print files** saves each tile's print file beside it, ready for the printer. It starts on. See [Print files](#print-files) below for what goes into them.

## The wall

The middle of the window shows the wall as the printer will leave it: the relief with its steep edges eased, the gaps between the tiles, and each tile's name. Click a tile to pick it, or walk over the wall with the arrow keys. The card under **Before you print** names the tile and offers two buttons:

- **Open in Mesh Mode** takes that tile into Mesh Mode at the size it prints, ready to slice and look over. A wall with Weaves and Images keeps them on its face there; a plain wall's tile arrives with them off. A line there says which tile it is, and tells you if Mesh Mode's **Coil width** or **Layer height** differs from the wall's.
- **Save this tile…** saves the file for that one tile.

## Before you print

The panel on the right gives the numbers for the wall: how many tiles, how many layers in each, the wall and one tile both fired and as printed, the relief's depth and the tile's depth.

**Warnings** lists what to know before you print:

| Warning | What it means |
|---|---|
| **Steep edges eased** | Part of the wall climbs faster than a layer can lean, so those edges print as slopes. It says how much of the wall, and by how far. A shallower relief keeps more of its edges. |
| **Shrinkage is 0** | With a cleat tile and no shrinkage entered, the groove fires too small for the rail. Enter your clay's shrinkage under **Wall**. |
| **Relief depth is a starting guess** | A picture has no depth of its own. Type a **Relief depth** to choose yours. |
| **No flat back** | The model has no flat back, so Clayline read the side it faces. Use **Face the other way** if the wall shows the wrong side. |

For cleat tiles, **Rails** lists where the top edge of each rail goes, measured up from the bottom edge of the bottom row of tiles, after firing.

## Saving the tiles

**Save into**, above the button, is the folder the tiles go to. In the Mac app, **Choose…** picks it. Clayline makes a new folder inside it for each wall, named for the relief, the grid and the tile design, so two sets of tiles never mix. Nothing already in a folder is written over.

**Save all tiles** writes:

- one file for every tile, named for its place: `swallows-r01c01.obj`, `swallows-r01c02.obj` and so on;
- with **Print files** on, each tile's print file beside it: `swallows-r01c01.gcode`;
- a picture of the wall;
- a sheet to open and print, which maps the tiles, gives every size, and says how to hang them.

A large wall takes a few seconds per tile. **Stop** ends the save after the tile being written; the tiles already saved stay in their folder.

![The sheet saved with the tiles: the wall with every tile's name on it, the sizes, and how to hang them](images/tessellations-sheet.png)

### Print files

A tile's print file is the one Mesh Mode would make if you opened that tile and sliced it as it stands. So the settings you print with come from Mesh Mode the way it is set at the moment you save: **Clay flow**, **Start** and **Start charge**, **Keep clay flowing on crossings**, the interior, and the rest. Weaves and Images are laid only when they are switched on for this wall, under **Weaves and Images** here; otherwise they are left off, whatever Mesh Mode has. The printer, the coil width and the layer height are the wall's own, from **Printer and coil** here.

Look Mesh Mode over before you save a wall. A bottom, an infill or Vase mode left on from your last pot goes into every tile. A wall with Weaves or Images is not saved while Vase mode or Supports is on: the line under **Print files** says so before you save.

If a tile's print file can't be made, its own file is still saved, and the line under the button names it when the save ends. Open that tile in Mesh Mode to see why. If Mesh Mode has a warning about a tile's print file, the line names that tile too: open it there and read the warning before you print.

To print one tile differently from the rest, pick it, choose **Open in Mesh Mode**, change what you like there, and save its print file from Mesh Mode. Keep **Coil width** and **Layer height** at the wall's.

A saved tile can also be loaded into Mesh Mode by hand, like any model, but Mesh Mode keeps the settings of the last model it held. Before you slice a tile loaded that way, set **Up axis** to Z up and **Scale factor** to 1, take out any typed height, stretch, turn or nudge, turn **Print selected layers** off, and switch every Weave and Image off. For a wall with Weaves and Images, set them as the wall has them instead: they land on the tile's face where the wall has them. The sheet saved with the tiles lists the same steps. While the wall is still open here, **Open in Mesh Mode** does all of it for you.

Hollow is enough for a small tile. For ribs inside a large one, choose **Infill**, then **Lines**, in Mesh Mode before you save.

## Hanging the wall

**Cleat tiles.** Fix each rail level, with its cut edge on top and the cut sloping down toward the wall. The sheet gives the height of each rail's top edge. Hang the bottom row first and work up: offer a tile up so the rail goes into its groove, press it flat to the wall, then lower it until it sits on the cut. When the gap between tiles is narrow, a tile cannot go on under a row that is already up, and to take one down the tiles above it come off first. The sheet says when that is so for your wall.

**Flat tiles.** Each is hollow, so fix to the back wall of the tile.

## Not yet

Tessellations has no project file yet: **Save all tiles** writes the wall's files, but the relief and these settings are not kept when you quit. Undo and Redo do not reach this mode's settings.
