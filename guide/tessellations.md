# Tessellations

Choose **Tessellations** to start a new blank wall, bring in a relief or
reopen a saved wall project. Set the finished size and choose the tiles.
Then lay a design across the whole wall, repeat it on every tile or
[decorate just one tile](#one-tile).

![A 600 by 300 mm oval wall with a swallow image across 18 tiles and the cut edges visible in 3D](images/tessellations-wall.png)

!!! warning "Nothing made this way has been printed yet"
    Tessellations is new. The tiles are checked the way every Clayline file is, but no wall has been printed, fired and hung from them. Print one tile and fire it before you commit to a wall.

## What Tessellations does

The relief is laid over the whole wall, then cut along a grid. Each tile takes its own piece of the surface and gets a back to hang by.

A tile prints standing on one of its edges: the left one, unless you choose another under [Tile design](#06-tile-design). Every layer of a cleat, ledge or flat tile is one loop of clay: across the tile's face, round to its back, along the back and round to the face again. Because the face is drawn by the nozzle's own sideways movement, the relief comes out as a smooth surface instead of steps, and the tile is hollow, so it dries and fires evenly. A one-line tile is different: each layer is a single coil along the face.

![Tile r02c04 sliced in Mesh Mode with a hollow center, a textured face and a cleat on the back](images/tessellations-tile-sliced.png)

Clay can only lean so far from one layer to the next. Where the relief climbs more steeply than that, Clayline eases the edge into a slope. The picture of the wall always shows the surface as it will print, and **Wall details** says how much of it was changed.

## Find your way around the wall {#the-workflow-top-to-bottom}

Use the four tabs on the left. You can switch between them as you work.

| Tab | What you can change |
|---|---|
| **Wall** | [Source](#02-relief), [finished size](#03-wall), shrinkage, outline and openings |
| **Tiles** | [Layout](#04-tiles), [size variation](#05-tile-sizes) and [backing](#06-tile-design) |
| **Surface** | [Weaves and images](#08-weaves-and-images) across the wall or on the tiles |
| **Print** | [Output files](#09-files), [inside and supports](#07-inside-each-tile) and [printer](#01-printer) |

The middle shows the wall as you edit. **Wall details** on the right lists
warnings and measurements. Click a tile in **3D** or **Wall** to inspect it.
**Review & save** takes you to the print settings.

**Undo** and **Redo** step through your wall edits. **Reset** keeps the
source and printer settings. The surface of a separate Mesh Mode vessel
stays with that vessel.

### Print → Printer {#01-printer}

**Printer** is the machine the tiles will print on. It is Mesh Mode's own Printer section, shared: the wall's **Coil width** and **Layer height** are Mesh Mode's, and a change here shows there too.

Each file is drawn half a coil inside the clay's outer surface, so the clay lands on the tile's true size. That only works at this coil width: print a tile with a different one and it comes out the wrong size, and the wall will not fit together.

### Wall → Source {#02-relief}

Drop the sculpture on the box, or click it to choose a file. A relief is one of two things:

- **A 3D model** with a sculpted face and a flat back: STL, OBJ, PLY or 3MF. Clayline finds the flat back and reads the face opposite it.
- **A picture**, such as a drawing, a pattern or a photograph: PNG, JPEG, TIFF, WebP, BMP or HEIC. Clayline starts a blank wall shaped like the picture and lays the picture on it as an Image, fitted to the wall. Every [Image](weave.md#05-images) setting applies to it. It does not raise the wall by the picture's light and shade.

A wall saved with **Save project…** can be dropped on the box too: it opens as it was saved.

For a model, two buttons appear under its name. **Face the other way** reads the other side as the sculpted face, for when the wall shows the back of the sculpture. **Quarter turn** turns the relief a quarter turn to the left on the wall. If the model has no flat back, a line says so: Clayline reads the side it faces.

The line under the name gives the relief's proportions, and for a model how deep the relief is against its width.

**New blank wall** starts a flat wall with no artwork. Set **Width** and
**Height** under **Wall** and the tile count under **Tiles**. For a 4 ft
by 2 ft wall with ten columns and three rows, choose **in**, set the size
to 48 × 24, then enter 10 across and 3 up.

Choose **Save** or press **⌘S** while in Tessellations to keep the relief,
outline, tile settings, wall artwork and individual tile edits together.
Use **Open project…** to return to them or drop the project on the source
box. Opening a wall restores its printer, coil width and layer height.
Check your current flow and start charge before printing a replacement tile.

### Wall → Finished size {#03-wall}

The size of the whole piece on the wall, **after firing**.

| Setting | What it does |
|---|---|
| **Width**, **Height** | The finished size on the wall, from the outer edge of the first tile to the outer edge of the last. Type either and the other follows, so the relief keeps its proportions. A blank relief has none to keep: type each. |
| **Relief depth** | How far the highest point stands above the lowest, after firing. It starts in proportion to the sculpture and shows **auto**. Type a depth to take over; click **auto** to follow the sculpture again. A blank relief, which is what a picture starts as, has no depth, so the box is not shown. |
| **Clay shrinkage** | How much your clay shrinks from wet to fired, as a percentage, anything under 50. Every tile is printed that much larger, so the fired wall comes out at the size you typed. |
| **Save test bar…** | Saves the print file of a plain bar to print and fire with your tiles' clay: 120 mm long, about 50 mm tall and two coils deep, standing on its long edge, printed with the printer, coil, layer and Start you have in Mesh Mode. Measure it end to end and top to bottom when it comes off the printer, and type the two sizes under **Bar just printed** if they differ from the ones shown. Measure it again after its last firing and type them under **After its last firing**: Clay shrinkage is set from the way it shrank less, so no tile fires bigger than its place, and the line under Clay shrinkage says how much the other way differs. The bar's sizes and the shrinkage they set are kept when you quit, and **Reset** keeps them: they belong to your clay. |
| **Outline** | The shape of the whole piece. **Rectangle** fills the width and height. **Oval** fills them too, and is a circle when they are equal. **Follow the relief** takes the outline of a 3D model whose back is not a rectangle; for any other relief it is greyed and says why. **Drawn** is a line and shapes you make yourself in the [Outline](#the-wall) view. Openings for a switch, a socket, a mirror or a window are made there too, on any outline, and the line under Outline counts them: "2 openings · shape them in the Outline view." |

A shallower relief keeps more of its steep edges. If the wall looks soft where the sculpture is crisp, lower **Relief depth** and watch **Steep edges eased** under **Wall details**.

With any outline but the Rectangle, the tiles are laid over the wall as always and then cut by the outline. Tiles inside it stay whole. Tiles it cuts print as part tiles, each standing on a straight side of its own; **Wall details** names the ones that stand on a different edge from the rest. A piece too small to print, or with no side it can stand on, is joined to the tile beside it, or left out when that would not print either, and **Warnings** names it. A part tile keeps its groove as far as its layers reach it, so the groove runs out through the cut side, and it stands on whichever upright side lets it. One whose hook is shorter than it is wide is named on the sheet for a dab of adhesive on the back as well. A part tile with too little of the groove to hang by hangs without one, as part tiles do at a wall's edge. Every tile shape works inside an outline, and **In steps** and **Smoothly** work there too, on every shape that takes them on a Rectangle wall. Rectangles and level bricks in steps are split as on the whole wall and then cut by the outline; hexagons, triangles and leaning bricks in steps, and tiles that change size smoothly, are cut by the outline as they are laid, so the outline is the wall's edge for them: a piece it cuts at a slant its layers can't follow stands with its top left level, so it prints short of the outline at one corner, and **Warnings** says by how much. A tile the outline cuts in two keeps its name on one piece, and the other piece's name ends in a dash and a number, such as **-2**.

**Openings** go right through the wall, for a switch, a socket, a mirror or a window, or many of them to make a screen. Make them in the **Outline** view on any outline, described under [The wall](#the-wall). Each keeps its place and size after firing, measured from the wall's bottom left, so it stays where the socket is when you change the wall's width or height. The tiles stop at its edge, with no gap added there. No tile prints with a hole in it: a tile an opening falls inside is cut into pieces round it, each standing on a straight side of its own, named as an outline names its pieces (**r02c03-2**, **-3** and on). A thin strip between an opening and the gap between two tiles joins the tile across that gap, and **Warnings** names it; where no tile can take it, the words beside the opening say how far to move it in (beside a round opening, to move it further in), or out to the wall's edge to make a notch. Openings that overlap join into one. A crumb of clay too small to print even joined to a tile beside it, such as a tile's corner a round opening nearly reaches, is left out and named, so the opening is that much bigger there (or, for a crumb a little apart from the opening, the wall is bare there). So is a sliver by an opening too narrow for a coil, and **Warnings** says how much bigger the opening is there; a narrow tip of a piece cut beside an opening, too narrow for a coil, is not printed either, and **Warnings** says how far the wall is bare there. Where a piece beside an opening can't stand to print on any edge, even joined to a tile beside it, the words beside the opening name it; with **Smoothly**, they offer **In steps** as well when the same wall in steps prints. The relief and the pattern run on across an opening and meet again on its far side. An opening that leaves no wall, or lies past the wall's edge once you make the wall smaller, says so beside it, and so does a place for big tiles that lies inside one. A wall with openings starts two coils deeper, as a wall cut to an outline does.

Shrinkage matters most for the cleat tile and the ledge tile: the groove has to fit a real wooden rail after firing. If you don't know your clay's shrinkage, save a test bar with **Save test bar…** and print and fire it with your tiles.

### Tiles → Tile layout {#04-tiles}

How the wall is cut. Give the wall a size and a count, or a tile size.

| Setting | What it does |
|---|---|
| **Across**, **Up** | How many tiles sit side by side, and how many rows there are. Set these and the wall size, and Clayline works out the tile size. |
| **Tile width**, **Tile height** | The fired size of one tile. Type a size and the wall grows or shrinks to fit that many tiles: **Across** and **Up** stay as they are. A loaded relief keeps its proportions, so a tile height changes the width too. |
| **Gap between tiles** | The space left between neighbouring tiles on the wall, after firing. It comes out of the tiles: the wall stays the size you typed. |

Each tile is named for its place: **r01c01** is row 1, column 1. Row 1 is the bottom row and column 1 is the left column, as you face the wall. The names are drawn on the wall, and every file carries one.

A tile prints standing on an edge. Standing on its left or right edge, its **width** on the wall is its height on the printer; standing on its bottom or top edge, its **height** is. Every tile has to be at least an inch (25.4 mm) shorter than the printer's bed both ways, so a tile within an inch of the bed is refused. Clayline tells you if a tile is too big for the printer you chose.

**Tile shape** cuts the wall into **Rectangles**, a plain grid, or **Bricks**. **Level** bricks move every other row half a tile along, with part bricks at the wall's sides; each prints like any tile, cleats and ledges included. **Leaning** bricks have ends that slant, like the bricks of the pyramid on a dollar bill. Type the slant in **Lean**, in degrees from upright: it starts at 30. Each leaning brick prints standing on its bottom or top edge with a flat back, and the pieces at the wall's sides stand on their longer side. On a row of bricks, each row counts its own tiles from the left, so a row with a part brick more has one more name. **Triangles** point up, then down, with their tips cut flat to **Flat at the points** (it starts at the narrowest that prints); each prints standing on its long side with a flat back, and the end of each row is squared off to keep the wall's sides straight. **Hexagons** nest each row into the one below and print standing on an upright side, left or right; **Diamonds** have their top and bottom points cut to a flat, each stands on a flat, and the wall's sides zigzag with the tiles because a half diamond would tip. Choose **Wide** under **Diamonds** to turn them a quarter: each then stands on the flat at its left or right side, and the wall's top and bottom zigzag instead. Triangles and tall diamonds have flat backs. **Fish scales** have a shallow round bottom, short straight sides and a pointed top, each row nesting into the one below; each prints standing on its left or right edge, with half scales at the wall's sides and the top and bottom rows cut straight. Hexagons and fish scales take a cleat or ledge when they are tall enough for it; when they are not, they are flat for now, and the note under the tile design says why. Wide diamonds take a cleat or ledge too, its groove running along the flat at each side, so with one chosen **Flat at the points** starts long enough for the rail; a flat you type has to be at least as long as the line under the rail's boxes says.

### Tiles → Size variation {#05-tile-sizes}

**Tile sizes** is **All the same**, the plain wall, **In steps** or **Smoothly**. For either of the last two, click the wall where the biggest tiles go: a dot marks the spot and a dashed circle round it, its Reach, shows how far out the tiles get small. Tools above the wall make more places for big tiles: **Dot** puts another dot, **Ring**, **Box** and **Polygon** drag out a place of that shape, and **Shape** lays a place of your own a corner a click; click the first corner again, or press Enter, to close it. **Tiles** goes back to choosing tiles. The biggest tiles go inside every place, and each place has its own dashed Reach. Under **Tile sizes** the places are listed as **Place 1**, **Place 2** and so on: click one to choose it, or **Add place** for another dot in the middle of the wall. With **Tiles**, a click on a place's edge chooses it too, and a click inside it picks the tile there. Drag a dot to move it and any dashed Reach to make it longer or shorter, or type a dot's spot in **Point across** and **Point up**, measured from the wall's bottom left corner, and the chosen place's Reach in **Reach**. Hold Space over a place with a shape to move, resize or turn it, or type its **Left**, **Bottom**, **Width** and **Height** above the wall, after firing. The arrow keys nudge the chosen place 5 mm at a time, 25 mm with Shift held, Delete takes it away, and Undo steps back through what you did to the places. While you drag, the tiles' outlines follow and the count beside the wall changes with them, and a place moved off the wall says so beside it. The only place on the wall stops at its edge with a part still on it, as a dot does. Make the wall smaller or load another relief and the dashed circle is pulled in, so you can still take hold of it.

**In steps**: the tiles inside each place, and the tile under each dot, stay whole; tiles further out split into four smaller tiles, half as wide and half as tall, and further out again into four more, with the same gap between every tile. **Across** and **Up** still set the biggest tiles. **Sizes** is how many sizes there are, the biggest included; it starts at **auto**, the most whose smallest tiles still print at your coil width, up to 4. A small tile is named after the tile it was cut from, with -1 to -4 on the end for its quarter: -1 bottom left, -2 bottom right, -3 top left, -4 top right. So **r02c04-3** is the top-left quarter of r02c04. **Level** bricks come in steps too: a brick splits into two rows of smaller bricks, two below and a half, a whole and a half above, and where two split bricks meet, their halves join into one brick, so half bricks are left only where sizes change and at the wall's sides. A small brick's name ends in -1 or -2 in the bottom row and -3, -4 or -5 in the top; a -5 brick runs on across the brick to its right. With a **Cleat** or a **Ledge**, every tile hangs on a short rail of its own, as long as the tile is wide and fixed at the tile's own height; the sheet lists where each one goes. Tiles too short for the hanger have flat backs, for magnets or adhesive, and the page says which sizes those are and what brings the hanger back on them.

**Hexagons**, **triangles** and **leaning bricks** come in steps too. They can't split into four of themselves, so the wall is laid with the biggest tiles, and each smaller size fills its own part of the wall, lined up with the big tiles so the joints run on; a leaning brick splits into two rows of bricks half as long and half as tall, with the same lean. Where the sizes meet, the smaller tiles are cut to fit, and the wall shows them in a lighter tone. A piece too small to print alone is joined to a tile beside it. With **Sizes** at **auto**, these shapes use fewer sizes when the pieces where the most sizes meet couldn't all stand to print. A piece that can't stand on an edge of its box stands on a slanted side of its own, with its top left level, so the gap above it can be a little wider at one corner, and **Warnings** says by how much once it is a tenth of a millimetre; **Wall details** names those pieces and the edge every other piece stands on. A smaller tile has the name of the big tile its middle is in, with a letter on the end, read from the left along each row and from the bottom row up: **r02c03a**, **r02c03b**, and after z, aa, ab. With a **Cleat** or a **Ledge**, each hexagon whose band has room for the groove hangs on a short rail of its own, and the rest are flat. Diamonds and fish scales stay one size: where sizes meet, their smaller tiles would be cut into pieces that can't stand to print on any edge, even joined to a tile beside them.

**Smoothly**: each tile is a little smaller than the one nearer a place, the biggest in each place and the smallest again at its Reach. **Across** and **Up**, or **Tile width** and **Tile height**, still set the biggest tile, and **Smallest tile** how big the tiles are beyond the Reach; it starts at **auto**: half the biggest for rectangles and bricks, four fifths of it for hexagons, triangles and tall diamonds. Each tile prints standing on one of its straight edges at its own angle, so its coil lines bow around the places; click a tile and its card says which edge, and how far off upright that edge lies on the wall. The names count rows and columns of the smallest tiles: rows bend around the big tiles, and a name that was pushed off the wall, or left out at an outline, is missing. If the tiles change size too quickly near a place, Clayline says so: make the Reach longer or the smallest tile bigger. Beside the straight side of a box, a polygon or a shape of your own, the tiles stay long, out to the wall's edge; an oval place, or In steps, keeps them even. With a **Cleat** or a **Ledge**, only the tiles that print standing on an upright edge take the groove for now; round a single dot, those are the tiles level with it. Each of those tall enough hangs on a short rail of its own, and the rest have flat backs, for magnets or adhesive; the note under the tile design names the tiles that hang, and the sheet lists where each rail goes. Every tile shape changes size smoothly except wide diamonds and fish scales, inside an outline too. Triangles stand on their long side. A new place's Reach starts a third of the wall's width out, or half of it for triangles, tall diamonds and leaning bricks.

### Tiles → Backing & hanging {#06-tile-design}

How each tile hangs.

- **Cleat tile.** A groove along the back hooks over a wooden rail whose top edge is cut at 45°: a French cleat. One rail carries a whole row.
- **Ledge tile.** A square notch hooks over a plain, square-edged strip, with no angled cut. It needs less tile height than a cleat on the same rail.
- **Flat tile.** A plain flat back, for a magnet, a hanger or adhesive. Each tile hangs on its own.
- **One-line tile** (experimental). One coil thick, with no back: each layer is a single coil laid along the tile's face, and the next layer starts where the last one ended and runs back the other way, so the whole tile is one unbroken line. The relief, and any Weaves and Images, move the line in and out. It works on every tile shape: on a slanted side, the line's ends and its brackets step in or out with the side, layer by layer. Clayline doesn't check whether a tile this thin will stand while it prints.

For a cleat or ledge tile, **Cleat size** or **Ledge size** sizes the groove to your board, with a small side view of the rail on the wall. Measure the board as it sits there: **Out from the wall** and **Up the wall**; a 1 × 2 screwed flat to the wall is 19 mm out and 38 mm up. The rail is not fired, so these are its real sizes, and any size will do. **Room around it** is the play left in the groove so a tile still slides on when the clay has warped a little. The line under them says how tall and how deep the tiles must be for that hanger, for example "This cleat needs tiles at least 61 mm tall and 31 mm deep." While the tiles hang it also names the tallest rail every tile keeps its hook on, and, for a cleat, how thin a rail its sloped hook can sit on. Tiles a little short of that are flat for now, and the note under the tile design says what brings the hanger back. When the section is closed, its heading still shows the hanger and the board, such as **Cleat · rail 19 × 38 mm**, and adds **made flat** when the tiles are being made flat.

**Up the tile** is how far up each tile, from its bottom edge, the top edge of its rail sits. It starts at **auto**: the rail sits high on the tile, except in a row the outline trims from above, where it sits lower so more of that row's part tiles keep their groove. Type a height to put every row's rail there. If the tiles can't hold it, the reason shows under the box: too little clay left above the hook or under the groove, or a rail so low on a deep tile that the tile would tip forward off the hook. A higher or lower height, or **auto**, puts the rails back on the tiles. Hexagons, fish scales, wide diamonds and tiles that change size smoothly hang by the band their layers share, so the box is greyed for them.

**Tile depth** is how far the lowest part of a tile's face stands off the wall after firing; the relief is added on top of it. It starts at the least that prints and shows **auto**: the face's coil beside the back's (behind the groove, with a cleat or a ledge), and as far again as the Weaves and Images press the face in where they really fall on this wall. A flat tile with its edge closed, or with something inside, starts a coil deeper, so there is room for it; on a wall cut to an outline or with openings, two coils deeper, so the narrow tips of its cut tiles have room for a ring of clay. Type a deeper Tile depth for more room. A one-line tile has no body to be deep, so it has no Tile depth.

The line under Tile depth says what holds the wall at its depth, for example "Shallowest for this wall: 61 mm (cleat 32, deepest trough 29)": the back, with its groove, and how far the Weaves and Images press the face in. The line under the tile design says what each design adds to how far the wall stands out: a cleat or ledge the most, a flat tile less, and a one-line tile least, its one coil.

**Stands out at most**, beside Tile depth, starts blank: the wall stands out as far as its Weaves and Images ask. Type a number, after firing, and the wall's Weaves and Images are pressed in proportion, on this wall only, so the furthest point of every tile's face is no further from the wall than that. Their **Depth** values stay as you set them, and so do Mesh Mode's; the line under the **Weaves and Images** switch says how far they were pressed, such as "Pressed to 64% to stand out 51 mm." If the back and the relief alone stand out further than the number typed, the Weaves and Images are pressed flat, and the same line says what the back needs. The print files, and a tile opened in Mesh Mode, carry them pressed.

A cleat or ledge tile has to be tall enough for its rail. If the tiles are too small, or too shallow, Clayline makes them flat instead of stopping, and says so under **Warnings**. The line under the rail's boxes still says what the hanger needs, so you can see how many rows, or how small a board, keeps it. No rail is too thin for a cleat. Its sloped hook needs a rail at least two and a half coil widths thick; on a thinner rail the hook's top is cut square and rests on the rail's top edge, as a ledge's notch does. The line under the rail's boxes then starts "On a rail this thin the hook rests flat on the rail's top edge.", and the rail is a plain strip with square edges, no 45° cut: the sheet says so.

**Brackets to wire off** is for a one-line tile, and starts on. At each end of the face the coil turns and runs straight back, away from the face, so every layer is a U and the tile stands between two flat upright walls while it prints. The relief and the Weaves and Images stay on the face: the brackets are plain. **Bracket length** is how far they reach back behind the face, after firing; it starts at 30 mm. Once the tile is firm, cut the brackets off with a wire. The picture of the wall and the 3D view show the tiles without them.

**Prints standing on** chooses the edge a tile stands on while it prints: **Left edge**, **Bottom edge**, **Right edge** or **Top edge**. It starts on the left edge. The edge decides which way the relief leans as the tile is printed, and which way the coil lines run on the finished wall: standing on its left or right edge, the lines run up the wall; on its bottom or top edge, they run across it. A cleat or ledge tile stands on its left or right edge only, so the other two are greyed: on its bottom or top edge, the groove along its back would be printed over nothing. When the section is closed, its heading names an edge other than the left one, such as **Flat · bottom edge**.

**Alternate the edge it stands on** gives the wall texture from the coil itself, with nothing added to its depth: choose **Every other tile** or **Every other row**, and those tiles stand on the edge a quarter turn from the one chosen (left with bottom, right with top), so their coil lines run the other way. It works on rectangles and level bricks, whole or in steps, with a **Flat** or **One-line** tile; a cleat or ledge always stands on its left or right edge, so with one chosen the choice is greyed. It is greyed too for the other shapes, which a quarter turn would stand on a point or a slanted end, or which have only one straight side, and for tiles that change size **Smoothly**, which each already stand on the edge their shape prints best on. A wall starts with the **Cleat tile**, so choose **Flat tile** or **One-line tile** first. Which tiles turn goes by their place on the wall, so a tile the outline leaves out turns no other; part tiles stand on a straight side of their own. In steps it goes by the places of the smallest tiles, so it is mostly the smallest tiles that turn, and the biggest always stand on the chosen edge. Each tile is built and checked on its own edge, and a tile too small to print turned stays on the chosen edge, named under the choice. A tile's size across its layers rounds to whole layers, so the turned tiles can come out a little taller or wider than the rest; the line under the choice says by how much and what that leaves of the joints. On **Wall** faint lines show which way each tile's coil lines run, a tile's card names its edge, and the sheet marks each tile's edge on its map.

**Most a layer may lean**, under **Advanced**, is how far one layer may sit to the side of the one below, as a share of the coil width. Lower it for a soft clay; the relief's steep edges are eased more.

### Print → Inside & supports {#07-inside-each-tile}

Here you choose the bottom, interior, supports and Vase mode for the wall.
The printer is shared with Mesh Mode. Your wall and vessel each keep their
own inside settings, weaves and images.

A wall starts with nothing inside: hollow, open at both edges, no supports, and not one unbroken line. While the wall is showing, the controls speak of a tile:

- **Close the edge it stands on (layers)** lays layers of clay across the edge the tile stands on to print, closing it. 0 leaves it open, and the tile hangs just the same.
- **Hollow**, **Solid** and **Ribs** choose what is laid inside. With Ribs, **Close the last edge (layers)** closes the edge the tile prints last, over the ribs.
- **One unbroken line up each tile** prints each hollow tile as one climbing line.
- **Supports · off** is one row. Turned on, Mesh Mode's **Supports** controls open under it, holding the wall's settings. A wall with Weaves or Images prints without supports, and the row says why.

When the section is closed, its heading says what each tile has inside, such as **Hollow · open edges**. A one-line tile has nothing to close or fill, so the section is greyed for it and says why.

### Surface → Weaves and Images {#08-weaves-and-images}

A new wall starts without the weaves or images on your vessel. To use that
artwork, choose **Surface → Copy surface from Mesh Mode**. This replaces
the wall’s current artwork and tile customizations. It makes an independent
copy, so later changes to your vessel leave the wall alone.

Choose **Edit Weaves…** or **Edit Images…**. These are the same
[editors you use in Mesh Mode](weave.md#surface-editors). Choose a layer
on the left and set **Apply to** on the right.

- **Across wall** puts one continuous design over all the tiles. For a mural,
  choose **Edit Images…**, select a picture and click **Fit to wall**.
  Use **Position** to move or turn it.
- **Repeat per tile** starts a fresh copy on each tile. Clayline shows any
  adjustments it makes to meet the joints. If the shape or size variation
  prevents a repeat, the editor explains why. **Smoothly** uses one design
  across the wall.
- In **Skip & fade**, **On each tile** restarts the layer count for each tile.
  **Along the wall** carries the count over the joints when the layout allows
  it. A **Pattern off** count of **0** keeps the effect continuous.

![Swallow Flight placed once across an oval wall in Edit Images](images/tessellations-wall-image.png)

![A diagonal sine weave repeated on each of 18 rectangular tiles](images/tessellations-blank-weave.png)

#### Change one tile {#one-tile}

1. Select a tile in **3D** or **Wall**. In **Wall details**, choose
   **Open in Mesh Mode**. The tile’s name appears above the settings.
2. Choose **Edit Weaves…** or **Edit Images…**. Make a change and choose
   **Done**. Slice the tile to check its path.
3. Choose **Back to the wall**. That tile keeps its edits. The other tiles
   keep their own surfaces. Select **Use the wall’s settings** on the tile
   card to clear its individual changes.

![Tile r02c04 with its own weave and image, surrounded by 17 plain tiles](images/tessellations-one-tile.png)

**A later wall edit wins for the setting you change.** Suppose one tile
has a weave 2 mm deep and its own picture. Set the same weave’s **Depth**
to 3 mm in Tessellations and that tile changes to 3 mm with the rest.
Its picture stays. You can open the tile again to make a new exception.

The editors use sizes as printed. Clay shrinkage reduces them during firing.
The face needs room for relief, so review the finished depth in **Wall
details**. The [print files](#print-files) include the weaves and images.
The OBJ and STL files contain the plain tile geometry. Turn off **Supports**
under **Print → Inside & supports** when printing patterned faces.

### Print → Output files {#09-files}

Choose **OBJ** or **STL** for the tiles' files. Both hold the tile in millimetres, at the size it prints.

**Print files** saves each tile's print file beside it, ready for the printer. It starts on. See [Print files](#print-files) below for what goes into them.

## The wall

The middle of the window shows the wall as the printer will leave it. Choose how with the three tabs above it, as in Draw in Clay:

- **Wall** is a flat picture of the whole wall: the relief with its steep edges eased, the gaps between the tiles, and each tile's name. It is where every wall starts. Scroll or pinch to zoom in on it, drag to slide it while it is zoomed in, and double-click to see it whole again. Zoomed in close it shows every layer as it prints, so you can see which layers **Skip layers** or a fade leaves plain; while one of them is on and the wall is too big on screen for its layers to show, the line under the wall says to zoom in, but for a wall **In steps** or **Smoothly**, where that line keeps to placing the biggest tiles.
- **3D** shows the whole wall in the round, each tile whole: its face, its sides and its back, with a cleat or ledge tile's groove sitting on its wooden rail. Drag to turn it all the way round, scroll to zoom, and right-drag or shift-drag to slide it; **Front**, **Side** and **Back** show it from in front, along it from its right end, or from behind. Double-click returns it to the view it opened with. Seen whole it shows less detail than the flat picture; zoomed in close on the wall's front, it shows every layer as it prints. It follows every change you make while it is showing.
- **Outline** shows the wall's outline over the wall, with the wall outside it greyed. With **Points** chosen above it and **Drawn** chosen under **Wall**, the line's points can be shaped: click the line to add a point, drag a point to move it, and double-click a point or press Delete to take it away. The arrow keys nudge the point you picked, Shift for ten times as far. **Smooth** curves the line through the points; off, they are joined by straight lines. **Start from** starts the outline again from an oval, from this outline, or from an SVG shape; an SVG drawing's largest closed shape, filled or drawn as a line, is scaled to fit the wall and centred. A drawn outline stretches with the wall when you change its width or height. Undo and Redo step back and forward through the outline's changes, as through everything else on the wall. If the line crosses itself, the words over it say so: move a point and the wall comes back.

  **Ring**, **Box** and **Polygon** make shapes as in Draw in Clay: drag from the middle out for an oval (Shift for a circle), from corner to corner for a box (Shift for a square), or from the middle out to a corner for an even-sided shape with as many **Sides** as you choose. Hold Space over a shape and drag it to move it, drag one of its corners to resize it, or drag the grip above it to turn it. Click a shape to choose it: Delete takes it away, the arrow keys nudge it, **Round these 4 corners** (or as many as it has) rounds a box's or polygon's corners as far as its sides allow and **Corner (mm)** sets how round, and **Mirror** lays its mirror image across the middle of the wall, left to right or up and down. Shapes that overlap the line or each other join into one outline. A shape apart from the rest makes a part of its own: each part's tiles are cut to it, the relief and the pattern run on across the bare wall between the parts, and the sheet says where each part goes, measured from the wall's bottom left. Before you drag a shape, choose what it does: **Adds to the wall** joins it to a **Drawn** outline, and **Cuts an opening** makes a hole through the wall. On **Rectangle**, **Oval** and **Follow the relief** a shape always cuts an opening, and the outline stays as it is; choose **Drawn** under **Wall** to add shapes to the wall instead. On a Drawn outline, once there is a shape, deleting the line's last points takes the line away. Type a chosen opening's **Left**, **Bottom**, **Width** and **Height** above the wall, after firing, as you measured the socket on the real wall, and **Turn** in degrees; for a turned shape the four boxes give it before it is turned. An opening never stretches with the wall, and **Start from**, a change of outline, **Mirror** with no shape chosen and taking the line away leave the openings where they are. Openings show on **Wall** and in **3D** as holes. The point big tiles grow around shows faintly here, and the outline's shapes show faintly on **Wall**.

Click a tile in **Wall** or **3D** to see its name, print orientation, wet
weight and estimated time in **Wall details**. In **Wall**, use the arrow
keys to move between tiles.

- **Open in Mesh Mode** takes the tile at print size with its current
  surface and inside settings. [Edit this tile alone](#one-tile) and return
  with **Back to the wall**. One-line tiles use a hollow interior with zero
  bottom layers and have Supports and Vase mode off.
- **Save this tile…** saves the file for that one tile.
- **Leave this tile out**, last on the card, leaves a gap where the tile is: for a screen of gaps, or a tile you will make by hand. Delete does the same to the tile you picked. It gets no file and no clay, and keeps its name, so no other tile is renumbered. A tile left out stays on **Wall** as a dashed outline you can still pick; its card says "Left out: no print file, no clay. Put it back to print it." and offers **Put it back**. It is a gap in **3D** and leaves every count, which says how many are left out, such as "16 tiles (2 left out)". The rail runs on behind it, so a tile made by hand can hang there, and the sheet lists each gap with the size, the depth and, with a cleat or ledge, the groove's height such a tile needs. A tile left out keeps its place when you change the wall's size; if an opening or the outline takes its place, it is gone, and the line under **Outline** says so. Undo and Redo on **Wall** step back and forward through the tiles you leave out and put back.

## Wall details {#before-you-print}

The panel on the right gives the numbers for the wall: how many tiles, how many layers in each, the wall and one tile both fired and as printed, the relief's depth, and **Stands out from the wall, fired**: how far the wall stands out from the wall it hangs on at the furthest point of any tile's face, with the back's share of it under it.

**Warnings** lists what to know before you print:

| Warning | What it means |
|---|---|
| **Steep edges eased** | Part of the wall climbs faster than a layer can lean, so those edges print as slopes. It says how much of the wall, and by how far. A shallower relief keeps more of its edges. |
| **Clay may sag** | Some tiles' faces step out further from one layer to the next than a coil can hold on the coil below, so their clay may sag or drip as it prints. Those tiles are shown in red on **Wall** and in **3D**, and picking one says what brings it back, such as a smaller Amplitude, a longer Wavelength or less Twist. |
| **Line steps past the lean** | On a one-line tile, the Weaves and Images move the line further to the side from one layer to the next than **Most a layer may lean** allows, so some of the line may be laid with little under it. Make them shallower, or their waves longer. |
| **Line breaks between layers** | On a one-line tile, the Weaves and Images move the end of the line too far from one layer to the next for the next layer to carry on from it, so the tile prints as separate lines there. Turn **Brackets to wire off** on, or choose a gentler Weave or Image. When you save, the line under the button names each tile it happens on: open that tile in Mesh Mode to see on how many layers. |
| **Shrinkage is 0** | With a cleat tile and no shrinkage entered, the groove fires too small for the rail. Save a test bar beside **Clay shrinkage** under **Wall**, or type your clay's shrinkage. |
| **No flat back** | The model has no flat back, so Clayline read the side it faces. Use **Face the other way** if the wall shows the wrong side. |

For cleat tiles, **Rails** lists where the top edge of each rail goes, measured up from the bottom edge of the bottom row of tiles, after firing. A row whose rail sits lower than the rest also says how far up its tiles. With an outline or openings, the sheet gives each row's rail as the lengths to cut and where each starts from the wall's left edge: the rail stops short of the outline and the openings, behind the tiles that hang on it. Hexagons, fish scales and wide diamonds cut by openings alone keep a rail the whole width of the wall, and the sheet says it shows through the openings and any gaps. The sheet's **Openings** table gives each opening's place and size on the fired wall, in millimetres and inches, to mark on the real wall before you fix the rails or the first tile.

## Saving the tiles

Choose **Review & save** and check the options under **Print**.
Use **Save into → Choose…** on Mac to pick a destination. Clayline creates
a new folder for each wall, keeping earlier exports separate.

Choose **Save all tiles** to write the following files.

- one file for every tile, named for its place: `swallows-r01c01.obj`, `swallows-r01c02.obj` and so on, and none for a tile left out;
- with **Print files** on, each tile's print file beside it: `swallows-r01c01.gcode`;
- a picture of the wall;
- a sheet to open and print, which maps the tiles, gives every size, and says how to hang them. It lists every tile in the order the files sort in the folder, bottom row first, with its size, its printing time and its wet clay, and a box to tick once it is printed;
- the wall itself, `swallows.clayline`, as **Save project…** keeps it, so the folder alone is enough to make any tile again. The sheet says so.

The line above **Save into** says about how much wet clay the whole wall takes and how long its tiles take to print, one after another; after a save with **Print files** on it gives the exact figures, and the tile sheet lists them too. With **Print files** off the sheet still gives each tile's figures, worked out from the wall and marked as about so much.

A large wall takes a few seconds per tile. **Stop** ends the save after the tile being written; the tiles already saved stay in their folder.

![The sheet saved with the tiles: the wall with every tile's name on it, the sizes, and how to hang them](images/tessellations-sheet.png)

### Print files

A tile's print file is the one Mesh Mode would make if you opened that tile and sliced it as it stands. So the settings you print with come from Mesh Mode the way it is set at the moment you save: **Clay flow**, **Start** and **Start charge**, **Keep clay flowing on crossings**, and the rest. The wall keeps its own bottom, inside, supports and Vase mode, set under [Inside each tile](#07-inside-each-tile), apart from any pot's: a new wall's tiles print hollow, with no bottom, no supports and Vase mode off, whatever Mesh Mode has. Weaves and Images are laid only when they are switched on for this wall, under **Surface** here; otherwise they are left off, whatever Mesh Mode has. The printer, the coil width and the layer height are the wall's own, from **Printer** here.

If a tile's print file can't be made, its own file is still saved, and the line under the button names it when the save ends. Open that tile in Mesh Mode to see why. If Mesh Mode has a warning about a tile's print file, the line names that tile too: open it there and read the warning before you print.

To print one tile differently from the rest, pick it, choose **Open in Mesh Mode**, change what you like there, and save its print file from Mesh Mode. Keep **Coil width** and **Layer height** at the wall's.

A saved tile can also be loaded into Mesh Mode by hand, like any model, but Mesh Mode keeps the settings of the last model it held. Before you slice a tile loaded that way, set **Up axis** to Z up and **Scale factor** to 1, take out any typed height, stretch, turn or nudge, turn **Print selected layers** off, and switch every Weave and Image off. For a wall with Weaves and Images, set them as the wall has them instead: they land on the tile's face where the wall has them. Set **Interior**, **Bottom layers**, **Supports** and **Vase mode** as the wall has them under **Inside & supports**; for a one-line tile, **Bottom layers** to 0 and **Interior** to **Hollow**, with **Supports** and **Vase mode** off. The sheet saved with the tiles lists the same steps. While the wall is still open here, **Open in Mesh Mode** does all of it for you.

A one-line tile has no inside and no bottom to fill: its print files are made with the bottom and the interior off, and with Supports and Vase mode off, whatever Mesh Mode has.

## Hanging the wall

**Cleat tiles.** Fix each rail level, with its cut edge on top and the cut sloping down toward the wall. The sheet gives the height of each rail's top edge. Hang the bottom row first and work up: offer a tile up so the rail goes into its groove, press it flat to the wall, then lower it until it sits on the cut. When the gap between tiles is narrow, a tile cannot go on under a row that is already up, and to take one down the tiles above it come off first. The sheet says when that is so for your wall.

**Ledge tiles.** Fix a plain square-edged strip level on the wall for each row, and hang the tiles on it, bottom row first.

**Flat tiles.** Each is hollow, so fix to the back wall of the tile.

**One-line tiles.** Wire the brackets off once the tile is firm. The tile is one coil thick, with no hanger and no back: fix it to the wall with adhesive along the back of the line.

## Keep your work

Use **Save** in Tessellations to keep an editable wall project alongside
the exported files. Save before quitting so you can make another tile later.
