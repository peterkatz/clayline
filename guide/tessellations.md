# Tessellations

Turn a relief sculpture into a wall of tiles. Give Clayline the relief, say how big the finished piece is on the wall and how many tiles it is cut into, and it writes one file for every tile. Print them one at a time and hang them side by side to make the relief at any size, far larger than the printer. Or start from a blank relief of any size, or from a picture, and lay Mesh Mode's Weaves and Images across it. Switch to **Tessellations** at the top of the window.

![Tessellations with a relief of swallows cut into a grid of tiles: the settings on the left, the wall in the middle, Before you print on the right](images/tessellations-wall.png)

!!! warning "Nothing made this way has been printed yet"
    Tessellations is new. The tiles are checked the way every Clayline file is, but no wall has been printed, fired and hung from them. Print one tile and fire it before you commit to a wall.

## What Tessellations does

The relief is laid over the whole wall, then cut along a grid. Each tile takes its own piece of the surface and gets a back to hang by.

A tile prints standing on one of its edges: the left one, unless you choose another under [Tile design](#05-tile-design). Every layer of a cleat, ledge or flat tile is one loop of clay: across the tile's face, round to its back, along the back and round to the face again. Because the face is drawn by the nozzle's own sideways movement, the relief comes out as a smooth surface instead of steps, and the tile is hollow, so it dries and fires evenly. A one-line tile is different: each layer is a single coil along the face.

![One tile opened in Mesh Mode and sliced: a hollow loop standing on its edge, the relief on one side and the hanging groove on the other](images/tessellations-tile-sliced.png)

Clay can only lean so far from one layer to the next. Where the relief climbs more steeply than that, Clayline eases the edge into a slope. The picture of the wall always shows the surface as it will print, and **Before you print** says how much of it was changed.

## The workflow, top to bottom

Click a numbered section header to open or close it, as in the other modes. The wall in the middle redraws as you type.

### 01 Printer

**Printer** is the machine the tiles will print on. It is Mesh Mode's own Printer section, shared: the wall's **Coil width** and **Layer height** are Mesh Mode's, and a change here shows there too.

Each file is drawn half a coil inside the clay's outer surface, so the clay lands on the tile's true size. That only works at this coil width: print a tile with a different one and it comes out the wrong size, and the wall will not fit together.

### 02 Relief

Drop the sculpture on the box, or click it to choose a file. A relief is one of two things:

- **A 3D model** with a sculpted face and a flat back: STL, OBJ, PLY or 3MF. Clayline finds the flat back and reads the face opposite it.
- **A picture**, such as a drawing, a pattern or a photograph: PNG, JPEG, TIFF, WebP, BMP or HEIC. Clayline starts a blank wall shaped like the picture and lays the picture on it as an Image, fitted to the wall. Every [Image](weave.md#05-images) setting applies to it. It does not raise the wall by the picture's light and shade.

For a model, two buttons appear under its name. **Face the other way** reads the other side as the sculpted face, for when the wall shows the back of the sculpture. **Quarter turn** turns the relief a quarter turn to the left on the wall. If the model has no flat back, a line says so: Clayline reads the side it faces.

The line under the name gives the relief's proportions, and for a model how deep the relief is against its width.

**New blank relief**, under the box, starts a wall with no sculpture on it: a flat face at any size, cut into any grid, ready for [Weaves and Images](#06-weaves-and-images). It starts as wide as the wall is set and half as tall. Type its **Width** and **Height** under **Wall**, and the number of tiles under **Tiles**. For a wall 4 ft wide and 2 ft tall in ten squares by three, switch the units to **in**, type 48 and 24, then 10 **Across** and 3 **Up**.

### 03 Wall

The size of the whole piece on the wall, **after firing**.

| Setting | What it does |
|---|---|
| **Width**, **Height** | The finished size on the wall, from the outer edge of the first tile to the outer edge of the last. Type either and the other follows, so the relief keeps its proportions. A blank relief has none to keep: type each. |
| **Relief depth** | How far the highest point stands above the lowest, after firing. It starts in proportion to the sculpture and shows **auto**. Type a depth to take over; click **auto** to follow the sculpture again. A blank relief, which is what a picture starts as, has no depth, so the box is not shown. |
| **Clay shrinkage** | How much your clay shrinks from wet to fired, as a percentage. Every tile is printed that much larger, so the fired wall comes out at the size you typed. |
| **Outline** | The shape of the whole piece. **Rectangle** fills the width and height. **Oval** fills them too, and is a circle when they are equal. **Follow the relief** takes the outline of a 3D model whose back is not a rectangle; for any other relief it is greyed and says why. **Drawn** is a line you shape yourself in the [Outline](#the-wall) view. |

A shallower relief keeps more of its steep edges. If the wall looks soft where the sculpture is crisp, lower **Relief depth** and watch **Steep edges eased** under **Before you print**.

With any outline but the Rectangle, the tiles are laid over the wall as always and then cut by the outline. Tiles inside it stay whole. Tiles it cuts print as part tiles, each standing on a straight side of its own; **Before you print** names the ones that stand on a different edge from the rest. A piece too small to print, or with no side it can stand on, is joined to the tile beside it, or left out when that would not print either, and **Warnings** names it. A part tile too short for the groove hangs without one, as part tiles do at a wall's edge. Every tile shape works inside an outline, and so do tiles in steps, except bricks: inside an outline, bricks stay one size and **Smoothly** is greyed. Choose **Rectangle** to use them.

Shrinkage matters most for the cleat tile and the ledge tile: the groove has to fit a real wooden rail after firing. Measure your clay's shrinkage with a test bar if you don't know it.

### 04 Tiles

How the wall is cut. Give the wall a size and a count, or a tile size.

| Setting | What it does |
|---|---|
| **Across**, **Up** | How many tiles sit side by side, and how many rows there are. Set these and the wall size, and Clayline works out the tile size. |
| **Tile width**, **Tile height** | The fired size of one tile. Type a size and the wall grows or shrinks to fit that many tiles: **Across** and **Up** stay as they are. A loaded relief keeps its proportions, so a tile height changes the width too. |
| **Gap between tiles** | The space left between neighbouring tiles on the wall, after firing. It comes out of the tiles: the wall stays the size you typed. |

Each tile is named for its place: **r01c01** is row 1, column 1. Row 1 is the bottom row and column 1 is the left column, as you face the wall. The names are drawn on the wall, and every file carries one.

A tile prints standing on an edge. Standing on its left or right edge, its **width** on the wall is its height on the printer; standing on its bottom or top edge, its **height** is. Every tile has to be at least an inch (25.4 mm) shorter than the printer's bed both ways, so a tile within an inch of the bed is refused. Clayline tells you if a tile is too big for the printer you chose.

**Tile shape** cuts the wall into **Rectangles**, a plain grid, or **Bricks**. **Level** bricks move every other row half a tile along, with part bricks at the wall's sides; each prints like any tile, cleats and ledges included. **Leaning** bricks have ends that slant, like the bricks of the pyramid on a dollar bill. Type the slant in **Lean**, in degrees from upright: it starts at 30. Each leaning brick prints standing on its bottom or top edge with a flat back, and the pieces at the wall's sides stand on their longer side. On a row of bricks, each row counts its own tiles from the left, so a row with a part brick more has one more name. **Triangles** point up, then down, with their tips cut flat to **Flat at the points** (it starts at the narrowest that prints); each prints standing on its long side with a flat back, and the end of each row is squared off to keep the wall's sides straight. **Hexagons** nest each row into the one below and print standing on an upright side, left or right; **Diamonds** have their top and bottom points cut to a flat, each stands on a flat, and the wall's sides zigzag with the tiles because a half diamond would tip. Choose **Wide** under **Diamonds** to turn them a quarter: each then stands on the flat at its left or right side, and the wall's top and bottom zigzag instead. Triangles and tall diamonds have flat backs. **Fish scales** have a shallow round bottom, short straight sides and a pointed top, each row nesting into the one below; each prints standing on its left or right edge, with half scales at the wall's sides and the top and bottom rows cut straight. Hexagons and fish scales take a cleat or ledge when they are tall enough for it; when they are not, they are flat for now, and the note under the tile design says why. Wide diamonds take a cleat or ledge too, its groove running along the flat at each side, so with one chosen **Flat at the points** starts long enough for the rail; a flat you type has to be at least as long as the line under the rail's boxes says.

**Tile sizes** is **All the same**, the plain wall, **In steps** or **Smoothly**. For either of the last two, click the wall where the biggest tiles go: a dot marks the spot and a ring shows how far out the tiles get small. Drag the dot to move it and the ring's edge to make it bigger or smaller, or type the spot in **Point across** and **Point up**, measured from the wall's bottom left corner, and the ring's size in **Ring**. Click the dot to choose it: the arrow keys then nudge it 5 mm at a time, 25 mm with Shift held, and Delete takes it away. While you drag, the tiles' outlines follow and the count beside the wall changes with them. Make the wall smaller or load another relief and the ring is pulled in, so you can still take hold of it.

**In steps**: the tile under the dot stays whole; tiles further out split into four smaller tiles, half as wide and half as tall, and further out again into four more, with the same gap between every tile. **Across** and **Up** still set the biggest tiles. **Sizes** is how many sizes there are, the biggest included; it starts at **auto**, the most whose smallest tiles still print at your coil width, up to 4. A small tile is named after the tile it was cut from, with -1 to -4 on the end for its quarter: -1 bottom left, -2 bottom right, -3 top left, -4 top right. So **r02c04-3** is the top-left quarter of r02c04. **Level** bricks come in steps too: a brick splits into two rows of smaller bricks, two below and a half, a whole and a half above, and where two split bricks meet, their halves join into one brick, so half bricks are left only where sizes change and at the wall's sides. A small brick's name ends in -1 or -2 in the bottom row and -3, -4 or -5 in the top; a -5 brick runs on across the brick to its right. With a **Cleat** or a **Ledge**, every tile hangs on a short rail of its own, as long as the tile is wide and fixed at the tile's own height; the sheet lists where each one goes. Tiles too short for the hanger have flat backs, for magnets or adhesive, and the page says which sizes those are and what brings the hanger back on them. Leaning bricks and the other shapes stay one size.

**Smoothly**: each tile is a little smaller than the one nearer the dot, the biggest at the dot and the smallest again at the ring. **Across** and **Up**, or **Tile width** and **Tile height**, still set the biggest tile, and **Smallest tile** how big the tiles are beyond the ring; it starts at **auto**, half the biggest. Each tile prints standing on one of its straight edges at its own angle, so its coil lines bow around the dot; click a tile and its card says which edge, and how far off upright that edge lies on the wall. The names count rows and columns of the smallest tiles: rows bend around the big tiles, and a name that was pushed off the wall is missing. If the tiles change size too quickly near the dot, Clayline says so: drag the ring further out or make the smallest tile bigger. With a **Cleat** or a **Ledge**, only the tiles that print standing on an upright edge take the groove for now, and those are the tiles level with the dot. Each of those tall enough hangs on a short rail of its own, and the rest have flat backs, for magnets or adhesive; the note under the tile design names the tiles that hang, and the sheet lists where each rail goes. Only rectangles change size smoothly for now, and only on a Rectangle wall.

### 05 Tile design

How each tile hangs.

- **Cleat tile.** A groove along the back hooks over a wooden rail whose top edge is cut at 45°: a French cleat. One rail carries a whole row.
- **Ledge tile.** A square notch hooks over a plain, square-edged strip, with no angled cut. It needs less tile height than a cleat on the same rail.
- **Flat tile.** A plain flat back, for a magnet, a hanger or adhesive. Each tile hangs on its own.
- **One-line tile** (experimental). One coil thick, with no back: each layer is a single coil laid along the tile's face, and the next layer starts where the last one ended and runs back the other way, so the whole tile is one unbroken line. The relief, and any Weaves and Images, move the line in and out. It works on every tile shape: on a slanted side, the line's ends and its brackets step in or out with the side, layer by layer. Clayline doesn't check whether a tile this thin will stand while it prints.

For a cleat or ledge tile, **Cleat size** or **Ledge size** sizes the groove to your board, with a small side view of the rail on the wall. Measure the board as it sits there: **Out from the wall** and **Up the wall**; a 1 × 2 screwed flat to the wall is 19 mm out and 38 mm up. The rail is not fired, so these are its real sizes, and any size will do. **Room around it** is the play left in the groove so a tile still slides on when the clay has warped a little. The line under them says how tall and how deep the tiles must be for that hanger, for example "This cleat needs tiles at least 61 mm tall and 31 mm deep." Tiles a little short of that are flat for now, and the note under the tile design says what brings the hanger back. When the section is closed, its heading still shows the hanger and the board, such as **Cleat · rail 19 × 38 mm**, and adds **made flat** when the tiles are being made flat.

**Tile depth** is how far the lowest part of a tile's face stands off the wall after firing; the relief is added on top of it. It starts at the depth the design is drawn for and shows **auto**. A one-line tile has no body to be deep, so it has no Tile depth.

A cleat or ledge tile has to be tall enough for its rail. If the tiles are too small, or too shallow, Clayline makes them flat instead of stopping, and says so under **Warnings**. The line under the rail's boxes still says what the hanger needs, so you can see how many rows, or how small a board, keeps it. No rail is too thin for a cleat. Its sloped hook needs a rail at least two and a half coil widths thick; on a thinner rail the hook's top is cut square and rests on the rail's top edge, as a ledge's notch does. The line under the rail's boxes then starts "On a rail this thin the hook rests flat on the rail's top edge.", and the rail is a plain strip with square edges, no 45° cut: the sheet says so.

**Brackets to wire off** is for a one-line tile, and starts on. At each end of the face the coil turns and runs straight back, away from the face, so every layer is a U and the tile stands between two flat upright walls while it prints. The relief and the Weaves and Images stay on the face: the brackets are plain. **Bracket length** is how far they reach back behind the face, after firing; it starts at 30 mm. Once the tile is firm, cut the brackets off with a wire. The picture of the wall and the 3D view show the tiles without them.

**Prints standing on** chooses the edge a tile stands on while it prints: **Left edge**, **Bottom edge**, **Right edge** or **Top edge**. It starts on the left edge. The edge decides which way the relief leans as the tile is printed, and which way the coil lines run on the finished wall: standing on its left or right edge, the lines run up the wall; on its bottom or top edge, they run across it. A cleat or ledge tile stands on its left or right edge only, so the other two are greyed: on its bottom or top edge, the groove along its back would be printed over nothing. When the section is closed, its heading names an edge other than the left one, such as **Flat · bottom edge**.

**Most a layer may lean**, under **Advanced**, is how far one layer may sit to the side of the one below, as a share of the coil width. Lower it for a soft clay; the relief's steep edges are eased more.

### 06 Weaves and Images

A wall can carry the Weaves and Images a pot does in Mesh Mode. Turn **Weaves and Images** on, and Mesh Mode's own two panels, **Weaves** and **Images**, appear under the switch with every setting they have there: the wave and its presets, **Amplitude**, **Wavelength**, **Twist**, **Rotate**, wave depth on the curves, **Clay flow**, **Skip layers** and the fades, for up to three weaves; and up to three Images, repeated or placed once, sized, moved, rotated and flipped. What each setting does is on the [Mesh Mode](weave.md) page.

- It is one pattern over the whole wall. It runs on from tile to tile, so ridges and pictures meet across the gaps.
- A wave runs up each tile, and **Twist** steps it across the wall, layer by layer. At Twist 0 the ridges run level along the wall.
- **Rotate** turns the whole weave on the wall about its middle: at 0 the ridges run level, at 90 they run straight up the wall, and the waves keep their spacing across the ridges. A dashed line through the middle of the Wall view shows which way each turned weave's ridges lie, and the words just above the wall name each weave and its turn. Twist tilts the ridges too, but packs them closer together as it does.
- An Image hangs upright. Its **Position** starts from the middle of the wall, and 360° across is the wall's whole width.
- **Skip layers** and the fades count each tile's own layers. On a wall whose tiles print on different edges or to different heights, such as triangles, the skipped layers don't line up from tile to tile, and the wall says so.
- They are Mesh Mode's own Weaves and Images: a change here shows there too.

![A blank relief 4 ft wide and 2 ft tall in ten tiles by three, with a weave and an image laid across all of them](images/tessellations-blank-weave.png)

The line under the switch says how far the face moves in and out. Each tile is drawn that much deeper, so its back stays whole; a one-line tile has no back, and its coil simply moves. The picture of the wall shows the pattern.

The sizes in the two panels are sizes as printed, as they are in Mesh Mode. With **Clay shrinkage** entered, an Amplitude or a Wavelength fires that much smaller.

Weaves and Images are laid as the coil is laid, so they are in the [print files](#print-files), not in the OBJ or STL files, which hold the plain tile. A wall with Weaves or Images prints without supports: turn **Supports** off in Mesh Mode before you save. With **Vase mode** on, each tile climbs as one unbroken line with the Weaves and Images on its face. One-line tiles are made with Supports off already.

A new blank relief starts with the switch on, and so does a wall started from a picture, or one where you choose an image. A sculpture you load starts with it off, and takes Weaves and Images as soon as you turn it on.

In the **Images** panel, choosing a picture, from the catalogue or by upload, turns that Image on. **Scale (%)**, **Rotate** and **Skew**, beside **Keep image proportions when resizing**, and **Width** and **Height** size and turn a single Image. **Fit to wall** stretches the Image to cover the whole wall. A fitted Image follows the wall when its size changes, until you size it by hand.

### 07 Files

Choose **OBJ** or **STL** for the tiles' files. Both hold the tile in millimetres, at the size it prints.

**Print files** saves each tile's print file beside it, ready for the printer. It starts on. See [Print files](#print-files) below for what goes into them.

## The wall

The middle of the window shows the wall as the printer will leave it. Choose how with the three tabs above it, as in Draw in Clay:

- **Wall** is a flat picture of the whole wall: the relief with its steep edges eased, the gaps between the tiles, and each tile's name. It is where every wall starts.
- **3D** shows the whole wall in the round, each tile whole: its face, its sides and its back, with a cleat or ledge tile's groove sitting on its wooden rail. Drag to turn it all the way round, scroll to zoom, and right-drag or shift-drag to slide it; **Front**, **Side** and **Back** show it from in front, along it from its right end, or from behind. Double-click returns it to the view it opened with. It shows less detail than the flat picture, and it follows every change you make while it is showing.
- **Outline** shows the wall's outline over the wall, with the wall outside it greyed. With **Drawn** chosen under **Wall**, its points can be shaped: click the line to add a point, drag a point to move it, and double-click a point or press Delete to take it away. The arrow keys nudge the point you picked, Shift for ten times as far. **Smooth** curves the line through the points; off, they are joined by straight lines. **Start from an oval**, **Start from this outline** and **Load an SVG shape…** start the line again; an SVG drawing's largest closed shape, filled or drawn as a line, is scaled to fit the wall and centred. A drawn outline stretches with the wall when you change its width or height. Undo and Redo step back and forward through the outline's changes while this view shows. If the line crosses itself, the words over it say so: move a point and the wall comes back.

On **Wall**, click a tile to pick it, or walk over the wall with the arrow keys. The card under **Before you print** names the tile, says which edge it prints standing on when that is not the left edge, reminds you to wire a one-line tile's brackets off once it is firm, and offers two buttons:

- **Open in Mesh Mode** takes that tile into Mesh Mode at the size it prints, ready to slice and look over. A wall with Weaves and Images keeps them on its face there; a plain wall's tile arrives with them off. A one-line tile arrives with **Bottom layers** at 0, **Interior** on **Hollow**, and **Supports** and **Vase mode** off: one open line has nothing to fill and nothing to hold up. A line there says which tile it is, and tells you if Mesh Mode's **Coil width** or **Layer height** differs from the wall's.
- **Save this tile…** saves the file for that one tile.

## Before you print

The panel on the right gives the numbers for the wall: how many tiles, how many layers in each, the wall and one tile both fired and as printed, the relief's depth and the tile's depth.

**Warnings** lists what to know before you print:

| Warning | What it means |
|---|---|
| **Steep edges eased** | Part of the wall climbs faster than a layer can lean, so those edges print as slopes. It says how much of the wall, and by how far. A shallower relief keeps more of its edges. |
| **Clay may sag** | Some tiles' faces step out further from one layer to the next than a coil can hold on the coil below, so their clay may sag or drip as it prints. Those tiles are shown in red on **Wall** and in **3D**, and picking one says what brings it back, such as a smaller Amplitude, a longer Wavelength or less Twist. |
| **Line steps past the lean** | On a one-line tile, the Weaves and Images move the line further to the side from one layer to the next than **Most a layer may lean** allows, so some of the line may be laid with little under it. Make them shallower, or their waves longer. |
| **Line breaks between layers** | On a one-line tile, the Weaves and Images move the end of the line too far from one layer to the next for the next layer to carry on from it, so the tile prints as separate lines there. Turn **Brackets to wire off** on, or choose a gentler Weave or Image. When you save, the line under the button names each tile it happens on: open that tile in Mesh Mode to see on how many layers. |
| **Shrinkage is 0** | With a cleat tile and no shrinkage entered, the groove fires too small for the rail. Enter your clay's shrinkage under **Wall**. |
| **No flat back** | The model has no flat back, so Clayline read the side it faces. Use **Face the other way** if the wall shows the wrong side. |

For cleat tiles, **Rails** lists where the top edge of each rail goes, measured up from the bottom edge of the bottom row of tiles, after firing.

## Saving the tiles

**Save into**, above the button, is the folder the tiles go to. In the Mac app, **Choose…** picks it. Clayline makes a new folder inside it for each wall, named for the relief, the grid and the tile design, so two sets of tiles never mix. Nothing already in a folder is written over.

**Save all tiles** writes:

- one file for every tile, named for its place: `swallows-r01c01.obj`, `swallows-r01c02.obj` and so on;
- with **Print files** on, each tile's print file beside it: `swallows-r01c01.gcode`;
- a picture of the wall;
- a sheet to open and print, which maps the tiles, gives every size, and says how to hang them.

The line above **Save into** says about how much wet clay the whole wall takes and how long its tiles take to print, one after another; after a save with **Print files** on it gives the exact figures, and the tile sheet lists them too.

A large wall takes a few seconds per tile. **Stop** ends the save after the tile being written; the tiles already saved stay in their folder.

![The sheet saved with the tiles: the wall with every tile's name on it, the sizes, and how to hang them](images/tessellations-sheet.png)

### Print files

A tile's print file is the one Mesh Mode would make if you opened that tile and sliced it as it stands. So the settings you print with come from Mesh Mode the way it is set at the moment you save: **Clay flow**, **Start** and **Start charge**, **Keep clay flowing on crossings**, the interior, and the rest. Weaves and Images are laid only when they are switched on for this wall, under **Weaves and Images** here; otherwise they are left off, whatever Mesh Mode has. The printer, the coil width and the layer height are the wall's own, from **Printer** here.

Look Mesh Mode over before you save a wall. A bottom, an infill or Vase mode left on from your last pot goes into every tile. A wall with Weaves or Images is not saved while Supports is on, unless its tiles are one-line tiles: the line under **Print files** says so before you save.

If a tile's print file can't be made, its own file is still saved, and the line under the button names it when the save ends. Open that tile in Mesh Mode to see why. If Mesh Mode has a warning about a tile's print file, the line names that tile too: open it there and read the warning before you print.

To print one tile differently from the rest, pick it, choose **Open in Mesh Mode**, change what you like there, and save its print file from Mesh Mode. Keep **Coil width** and **Layer height** at the wall's.

A saved tile can also be loaded into Mesh Mode by hand, like any model, but Mesh Mode keeps the settings of the last model it held. Before you slice a tile loaded that way, set **Up axis** to Z up and **Scale factor** to 1, take out any typed height, stretch, turn or nudge, turn **Print selected layers** off, and switch every Weave and Image off. For a wall with Weaves and Images, set them as the wall has them instead: they land on the tile's face where the wall has them. For a one-line tile, also set **Bottom layers** to 0 and **Interior** to **Hollow**, and turn **Supports** and **Vase mode** off. The sheet saved with the tiles lists the same steps. While the wall is still open here, **Open in Mesh Mode** does all of it for you.

Hollow is enough for a small tile. For ribs inside a large one, choose **Infill**, then **Lines**, in Mesh Mode before you save.

A one-line tile has no inside and no bottom to fill: its print files are made with the bottom and the interior off, and with Supports and Vase mode off, whatever Mesh Mode has.

## Hanging the wall

**Cleat tiles.** Fix each rail level, with its cut edge on top and the cut sloping down toward the wall. The sheet gives the height of each rail's top edge. Hang the bottom row first and work up: offer a tile up so the rail goes into its groove, press it flat to the wall, then lower it until it sits on the cut. When the gap between tiles is narrow, a tile cannot go on under a row that is already up, and to take one down the tiles above it come off first. The sheet says when that is so for your wall.

**Ledge tiles.** Fix a plain square-edged strip level on the wall for each row, and hang the tiles on it, bottom row first.

**Flat tiles.** Each is hollow, so fix to the back wall of the tile.

**One-line tiles.** Wire the brackets off once the tile is firm. The tile is one coil thick, with no hanger and no back: fix it to the wall with adhesive along the back of the line.

## Not yet

Tessellations has no project file yet: **Save all tiles** writes the wall's files, but the relief and these settings are not kept when you quit. Undo and Redo reach only the wall's outline, in the **Outline** view.
