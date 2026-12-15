# Tessellations

Design a wall as one piece and print it a tile at a time. A new blank wall measures **36 × 24 inches** (914.4 × 609.6 mm) after firing.

![Swallows spanning several tiles on an oval wall](images/tessellations-wall.png)

## Try the oval wall

1. Choose **Tessellations → Wall → New blank wall**. Under **Wall outline**, choose **Oval**.
2. In **Tiles**, choose **Rectangles** and set **Across** to **6** and **Up** to **4**.
3. Open **Edit Images…**, choose **Browse images…** and search for **Swallow Flight**. Choose **Across wall**, then **Fit to wall**.
4. Choose **Done**. Turn the wall around with **3D → Back** to check how the edge tiles meet the rails.
5. Click a tile and choose **Open in Mesh Mode** to try printing just that piece.

The full wall workflow hasn’t been tested through printing, firing and hanging a complete wall yet. Print and fire a sample tile first to check the fit.

## What Tessellations does

Clayline divides a flat design or a raised sculpture into tiles. Each tile normally prints standing on one edge. The nozzle travels across the face, around the side and along the back to close each layer. That makes a hollow tile. A **One-line tile** has just the face.

![One tile in Mesh Mode showing its textured face, hollow centre and cleat groove](images/tessellations-tile-sliced.png)

If a layer would extend too far beyond the one beneath it, Clayline softens the slope. The preview shows the adjusted surface. **Wall details** tells you how much changed.

## Find your way around the wall {#the-workflow-top-to-bottom}

| Tab | What you can change |
| --- | --- |
| **Wall** | [Source](#02-relief), [finished size](#03-wall), shrinkage, [outline and openings](#the-wall) |
| **Tiles** | [Shape and count](#04-tiles), [size variation](#05-tile-sizes), [backing and hanging](#06-tile-design) |
| **Surface** | [One pattern across the wall or a repeat on each tile](#08-weaves-and-images) |
| **Print** | [Printer](#01-printer), [interior and supports](#07-inside-each-tile), [output files](#09-files) |

Click a tile in the middle to see its size, orientation, weight and print time on the right. **Undo** and **Redo** work on wall edits. **Reset** keeps your source and printer settings.

### Wall → Source {#02-relief}

Start with **New blank wall** or drop a file into the source box.

| File | What happens |
| --- | --- |
| STL, OBJ, PLY or 3MF | Clayline finds the flat back of the relief and uses the opposite face. Click **Face the other way** if you see the back. **Quarter turn** rotates the sculpture 90° to the left. |
| PNG, JPEG, TIFF, WebP, BMP or HEIC | The wall takes the picture’s proportions. The picture becomes an editable [Image](weave.md#05-images) on a flat wall. Change its **Depth** in **Edit Images…**. |
| A saved wall project | The wall reopens with its outline, tiles, artwork and individual edits. |

### Wall → Finished size {#03-wall}

Set the **Width** and **Height** you want after firing, measured from the outer edges. The **mm / in** switch changes the display units. A loaded relief keeps its proportions. Saved walls keep their own dimensions.

For a four-foot wall with ten columns and three rows, choose **in**, enter **48 × 24** and set **Across** to **10** and **Up** to **3** under **Tiles**.

**Relief depth** measures the distance between the lowest and highest parts of a sculpture after firing. **Auto** keeps the original proportions. If sharp details look soft, try a shallower depth and check **Steep edges eased** in **Wall details**.

#### Measure shrinkage

Enter the percentage your clay shrinks from wet to fired under **Clay shrinkage**. Clayline scales up the wet tiles so the finished wall comes out at the size you chose. If a tile would be too long for the bed or too tall for the printer, Clayline adds rows or columns. **Wall details** shows what changed.

For example, suppose your wall is 23 inches tall with two rows and a 3 mm gap. At 20% shrinkage, each tile needs 14.30 inches along the bed when printed on its side. With 14 inches of usable bed length, Clayline adds a third row automatically.

Lowering shrinkage later leaves the seams where they are. To go back to the previous percentage and layout together, choose **Undo**. Check the final [tile layout](#04-tiles) before sizing a groove for a wooden rail.

If you don’t know the percentage, open **Measure with a test bar**.

1. Click **Save test bar…** and print the bar with the clay and printer settings you’ll use for the tiles. The design is 120 mm long, about 50 mm tall and two coils thick.
2. Measure its length and height while wet. Enter both measurements under **Bar just printed**.
3. Measure it again after the final firing. Enter those numbers under **After its last firing**.

Clayline uses the smaller of the two shrinkage percentages and shows the difference between them. It accepts values from 0 to just under 50%. The test bar measurements survive a reset.

#### Choose an outline

Use **Rectangle** for straight sides or **Oval** for a curved wall. Equal width and height give you a circle. **Follow the relief** uses the outline of a model with a non-rectangular back. Choose **Drawn** to make your own shape. [Edit the outline or add an opening](#the-wall).

The outline trims tiles at the edge. Clayline tries to join narrow pieces to a neighbour. Check **Wall details** for joins and pieces left out. If a sloping edge has to finish level, the panel tells you how much wider the gap gets at the corner.

### Tiles → Tile layout {#04-tiles}

Change the tile shape and arrangement here. **Weaves** and **Images** let you place patterns across the wall or repeat them per tile without changing the layout.

- **Tile count** keeps the wall size fixed. Enter the number of tiles **Across** and rows **Up**. Clayline calculates the tile size.
- **Tile dimensions** uses the current count to resize the wall. If the tiles would be too large for the printer, Clayline divides that wall into smaller tiles.
- **Gap between tiles** sets the joint after firing. A bigger gap makes the tiles smaller at the same wall size.

**r01c01** means row 1, column 1, at the bottom left as you face the wall. Rows count up and columns count to the right. Part tiles have their own IDs. A second piece cut from the same tile might be **r02c03-2**.

| Tile shape | How the pieces fit |
| --- | --- |
| **Rectangles** | Straight rows and columns. |
| **Bricks → Level** | Alternate rows shift half a tile. The part bricks on the ends get their own files. |
| **Bricks → Leaning** | The ends slant by the **Lean** angle, initially 30° from upright. These bricks have flat backs. |
| **Triangles** | Alternate points face up and down. **Flat at the points** controls the tips. The row ends are squared off. |
| **Hexagons** | Rows nest together. The tiles print standing on an upright side. |
| **Diamonds** | Flattened tips give each tile an edge to stand on. Tall diamonds leave zigzag sides. **Wide** turns the diamonds so the top and bottom zigzag instead. |
| **Fish scales** | The curved edges nest into the next row. Half scales finish the sides. The top and bottom rows are cut straight. |

Check the **print size** as well as the fired size. A tile standing on its left edge prints as tall as its width on the wall. Clayline reserves a 25.4 mm margin when checking tile dimensions against the printer bed.

### Tiles → Size variation {#05-tile-sizes}

**Uniform** uses one size before the edges are cut. **In steps** makes groups of smaller tiles. **Smooth** makes a gradual change. In both variable layouts, **Across** and **Up** determine the largest tiles.

#### Put the largest tiles where you want them

1. In **Wall** view, drag the dot to the centre of the area you want to emphasise.
2. Drag the dashed **Reach** circle to change how far the larger tiles spread.
3. Release to see the updated joints, edge pieces and tile count.

Use **Dot**, **Oval**, **Box**, **Polygon** or **Draw** for more areas. Finish a drawing by clicking its first corner or pressing Enter. With **Select**, pick an area and hold Space to move, resize or rotate it. The arrows move it 5 mm, or 25 mm with Shift. Delete removes it.

Use **Point across**, **Point up** and **Reach** for exact placement. Measurements start at the wall’s bottom left.

#### In steps

The tile under a dot stays full size. Farther away, rectangles divide into quarters. Each smaller size is half as wide and half as tall as the previous one. The gap stays the same. **Sizes** includes the largest size. **Auto** tries up to four sizes while checking which pieces will print.

- **Rectangles** add **-1** to **-4** to the parent ID. The order is bottom left, bottom right, top left, top right. For example, **r02c04-3** is the top-left quarter.
- **Level bricks** split into two staggered rows. Halves join where they meet. A **-5** brick extends into the next column.
- **Hexagons, triangles and leaning bricks** use smaller tiles cut to fit where the sizes meet. The lighter pieces in the preview show these cuts. Letters distinguish tiles that share a parent, such as **r02c03a** and **r02c03b**.

With a cleat or ledge, pieces at different heights may need their own short rails. Check the saved sheet for lengths and placement.

#### Smooth

![Hexagons changing from large near the dot to small near the oval edge](images/tessellations-smooth.png)

For a stronger change in tile size, lower **Target minimum**. That’s the width to aim for beyond the dashed circle. Compare the largest and smallest whole tiles in the readout. If the circle covers nearly all of the wall, there may be very little room for small tiles.

If the change is too abrupt to print, increase **Reach** or raise the minimum. Click **Auto** to let Clayline try several sizes and check the edges. Older wall projects keep their original grid until you choose the new fit.

Rectangles, bricks, hexagons and triangles support both variable layouts. Tall diamonds also support **Smooth**. Wide diamonds and fish scales use **Uniform**.

### Tiles → Backing & hanging {#06-tile-design}

Choose the back to match the way you plan to mount the tiles.

| Backing | What you get |
| --- | --- |
| **Cleat tile** | A groove for a rail with a 45° bevel. One rail can pass through a row of aligned grooves. |
| **Ledge tile** | A square notch for a square-edged strip. It needs less tile height than a cleat on the same rail. |
| **Flat tile** | A plain back for a separate hanger, magnet or adhesive. |
| **One-line tile** | A single coil across the face on each layer, with no back. This is experimental. |

#### Enter your rail measurements

Measure the wood as it will sit on the wall. **Out from the wall** is its thickness. **Up the wall** is its height. Clayline starts at **19 × 38 mm**. **Room around it** lets you leave clearance inside the groove.

**Up the tile** measures from the bottom of the tile to the top edge of the rail. Use **Auto** to let a whole row move its grooves together to fit a curved outline. Hexagons, fish scales and wide diamonds need a shared strip of height across the row. Clayline sets that position for you, as it does for Smooth layouts.

A sloped hook needs a rail at least two and a half coil widths thick. For a thinner rail, Clayline makes a square notch for a square-edged strip. Check which profile appears on the sheet.

On a **Smooth** wall, check the number of tiles that fit your rail in **Wall details**. Each tile with a groove uses its own short, level rail. A hexagon can be tall at the centre and too short at the sides. The groove needs room through every printed layer. Clayline shifts the groove on angled layers to keep it level where the shape and lean limit allow.

Choose **Show tiles** to see which pieces need separate support. If a smaller rail fits more tiles, the warning shows its dimensions and the new count. Choose it only if you intend to use matching hardware. **Undo** restores both dimensions.

#### Check the backs of cut tiles

Choose **3D → Back**. In the example below, the rails continue across the oval even where the edge cuts through part of a hook.

![Back of a fish-scale wall showing level rails and six edge tiles highlighted in teal](images/tessellations-edge-rails.png)

Click **Show tiles** in **Wall details**, then select a highlighted tile.

- **Short hook** means the rail can pass through the groove, but the tile needs additional support.
- **No groove** means that tile needs its own mounting method.
- **Cleat won’t fit** means the layout is showing flat backs. If Clayline offers a different row count, it has checked that layout against your rail dimensions. Choose the suggested count, change the rail size or select **Keep flat backs**.

The rail stops where it would run into the tile or extend beyond the wall. Check the cut lengths on the saved sheet.

#### Control how far the tiles project

**Tile depth** measures from the wall to the lowest part of the fired face. The relief sits on top of that. **Auto** allows room for the back, groove and deepest part of the pattern. A cut outline, an opening or a filled interior can require extra depth. The note below the setting gives the minimum for this wall.

Use **Stands out at most** to cap the total depth after firing. Clayline reduces the weaves and images proportionally on this wall only. It keeps their original settings and shows how much it reduced the texture. If the back and relief already exceed the limit, the pattern goes flat. Leave the field empty for the full pattern.

#### Choose the print edge

**Prints standing on** starts at **Left edge**. On the left or right edge the coil lines run up the finished wall. On the top or bottom edge they run across. For varying sizes, select a tile to check which edge it uses and whether it has a groove.

On flat or one-line rectangles and level bricks, choose **Alternate the edge it stands on** to turn **Every other tile** or **Every other row**. This works with Uniform and In steps. Faint lines in **Wall** view show the coil direction. Check the readout for changes in the gap caused by rounding to whole layers.

Under **Advanced**, **Most a layer may lean** sets the sideways offset allowed between layers as a share of coil width. A lower value gives steep areas a gentler slope.

#### One-line tiles

The nozzle runs back and forth along the face. **Brackets to wire off** adds a plain return at each end to help the thin tile stand during printing. **Bracket length** starts at 30 mm after firing. The wall preview shows the piece with the brackets removed. Clayline can’t predict whether a thin tile will stay upright. Try a sample first.

### Surface → Weaves and Images {#08-weaves-and-images}

A new wall starts plain. To bring over a vessel’s artwork, choose **Surface → Copy surface from Mesh Mode**. This replaces the wall’s current artwork and tile customisations. The copy is independent. Later edits to your vessel stay with the vessel.

Open **Edit Weaves…** or **Edit Images…**, select a layer on the left and choose **Apply to** on the right. For a weave, the **Placement** buttons in **Surface** change that same setting. To change the tiles themselves, choose **Done → Tiles → Tile layout**.

#### Continue a design across the joints

Choose **Across wall**. In **Edit Images…**, click **Fit to wall**, then use **Position** to move or turn the picture. Here the wings and tails continue onto the next tile.

![Swallow Flight placed once across an oval wall in Edit Images](images/tessellations-wall-image.png)

With **Across wall**, **Rotate pattern** turns the weave about the centre of the wall like an image. Curves, layer shift, spacing variations and depth bands all turn with it. Try **Sway** at **0°** and **90°**. Older weaves keep their original ridge angle until you change **Rotate pattern**.

For a sculpted relief, try [Edge Boost](weave.md#04-pattern) to emphasise outward curves and soften the hollows. On a flat wall there are no curves for **Follow the form** to pick up.

For broad diagonal ridges, choose **Edit Weaves… → Across wall**. Set **Base layer shift** to **Aligned** and **Curve the ridges** to **Off**. Try **160 mm** for **Spacing** and **65°** for **Rotate pattern**. **Double** has two crests in each repeat. Choose **Sine** for one.

The **Spacing** slider reaches the diagonal of the printed wall. You can type a larger value. Spacing measures one repeat across the ridges before **Vary spacing** and **Curve the ridges** change it locally. A repeat finer than the clay coil can lose detail.

When **Across wall** has a layer shift, **Keep ridge angle** adjusts the shift as you change spacing. Turn it off to edit **Base wavelength** with a fixed shift. For example, at **0.03 cycles** per **1.5 mm** layer and **0°** rotation, the pattern repeats every **50 mm** sideways even with a very long base wavelength.

The **Depth** sliders use the room left in the tile after the other weaves and images. You can type a deeper value and check the result in **Wall details**.

#### Start the pattern again on every tile

Choose **Repeat per tile**. Here the same diagonal weave starts over on each rectangle. **Rotate pattern** turns the design within each repeat. The editor checks whether the edges still match and shows any adjustments at the joints.

If you see **Tile repeat paused**, the design continues across the wall. If curved ridges don’t line up on offset rows, choose **Turn off Twirl** to remove the curves or **Keep across wall** to keep them. **Smooth** always uses a continuous design.

![A diagonal weave repeated on each of 24 rectangles](images/tessellations-blank-weave.png)

#### Line up skips and fades

In **Edit Weaves…** or **Edit Images…**, open **Skip & fade**. Turn on **Skip layers** or enter a fade to reveal **Count layers**. Choose **Along the wall** to continue the bands across joints, even on angled tiles. Choose **On each tile** to start the layer count again on every piece. Set **Pattern off** to **0** to keep the effect running between the plain layers at the start and end.

**Smooth** tile sizes automatically use **Along the wall**, counting from the wall’s left edge. **Vase mode** counts each tile’s rising coil separately, even with smooth sizing. Your earlier choice returns when you leave these modes.

#### Change one tile {#one-tile}

1. Click the tile in **Wall** or **3D**. In **Wall details**, choose **Open in Mesh Mode**. Check the tile ID above the settings.
2. Choose **Edit Weaves…** or **Edit Images…**. The editor slices the tile automatically if needed. Edit the pattern and choose **Done** to check the path.
3. Choose **Back to the wall**. Only the selected tile has changed. To clear its individual changes, click **Use the wall’s settings** on its card.

![One tile decorated with a weave and an image, surrounded by plain tiles](images/tessellations-one-tile.png)

**A later wall edit applies to every tile for that setting.** Suppose one tile has a 2 mm weave and a picture of its own. Change that weave’s depth to 3 mm on the wall. The tile now has a 3 mm weave and still has its picture. To give it a different depth again, reopen that tile.

The [surface editors](weave.md#surface-editors) show dimensions at print size. Check **Wall details** for the finished depth after firing. G-code includes the surface effects. The individual OBJ and STL files contain the plain tile geometry.

### Print → Printer {#01-printer}

Check the printer, coil width and layer height. The printer controls are shared with Mesh Mode. If the actual coil is wider or narrower than the one you planned for, the fired tiles may no longer fit the layout. [Measure a test line](calibration.md#1-coil-width) before printing a set.

### Print → Inside & supports {#07-inside-each-tile}

A new wall starts with hollow tiles, open edges and supports off. These settings belong to the wall. They’re independent of the floor and interior of a vessel.

| Setting | What it does |
| --- | --- |
| **Close the edge it stands on (layers)** | Closes the first edge printed. Leave it at 0 for an open edge. |
| **Hollow**, **Solid** or **Ribs** | Leaves the inside open, fills it completely or adds internal ribs. With ribs, use **Close the last edge** to cover the other end. |
| **One unbroken line up each tile** | Builds a hollow tile with a continuous rising coil. |
| **Supports** | Opens support settings for these tiles. Turn supports off when printing faces with weaves or images. |

One-line tiles have no interior or floor. Supports and Vase mode stay off for them.

### Print → Output files {#09-files}

Choose **OBJ** or **STL** for the tile models. Both use millimetres at print size. Leave **Print files** on to save G-code alongside the models.

## The wall

Use the three views above the preview to inspect different parts of the design.

| View | What to check |
| --- | --- |
| **Wall** | Look straight at the face. Check joints, print directions and tile IDs. Scroll or pinch to zoom in far enough to see individual layers. Drag to move the view. |
| **3D** | Drag to turn the wall. Scroll to zoom. Right-drag or Shift-drag to move the view. Choose **Front**, **Side** or **Back** to check the face, depth or rails. |
| **Outline** | Edit the perimeter and cut openings. The area outside the wall appears grey. |

Double-click in Wall or 3D to reset the view. In Wall, the arrow keys move between tiles.

### Draw your own perimeter

1. Under **Wall**, choose **Drawn**, then open **Outline → Points**.
2. Use **Start from** to begin with an oval, the current outline or an SVG. Clayline centres the largest closed shape from an SVG and scales it to fit.
3. Click the line to add a point. Drag it or use the arrows to move it. Hold Shift for larger steps. Double-click a point or press Delete to remove it.
4. Turn on **Smooth** for curves through the points. Leave it off for straight segments. If the outline crosses itself, move a point until the wall reappears.

Choose **Adds to the wall** to extend a drawn outline with a shape. Overlapping shapes join. Separate shapes make separate parts of the wall. The pattern continues across the space between them. The saved sheet gives the position of each part.

### Cut an opening

For a switch, mirror or window, choose **Cuts an opening**. On a rectangle, oval or outline taken from a relief, new shapes always cut openings.

- Drag **Ring** from the centre out, or **Box** from corner to corner. Hold Shift for a circle or square. For **Polygon**, set **Sides** and drag from the centre to a corner.
- Hold Space over a shape to move it. Drag a corner to resize it or use the handle above it to turn it. Use the corner controls to round a box or polygon. **Mirror** reflects a shape across the wall.
- For exact placement, enter **Left**, **Bottom**, **Width** and **Height** as measured on the finished wall. The origin is the lower left. Set **Turn** in degrees. Measurements apply before rotation.
- Press Delete to remove the selected shape. Overlapping openings join into one.

If you resize the wall, its drawn perimeter stretches. Openings keep their measured position and size. Check that every opening is still inside the wall.

The tiles end at the opening without an extra joint. An opening inside one tile divides it into smaller pieces that can stand on an edge. Clayline tries to join narrow strips to neighbours. If a piece still won’t print, look at the message beside the opening. Try moving it, extending it to the outer edge to make a notch or using **In steps** if suggested.

### Leave a tile out

Select a tile and choose **Leave this tile out** or press Delete. The other tile IDs stay the same. The omitted tile has a dashed outline in **Wall** and leaves a gap in **3D**. Click the dashed outline and choose **Put it back** to restore it.

A rail can continue behind a missing tile. If you’re making a replacement by hand, check the gap dimensions and groove height on the saved sheet.

## Wall details {#before-you-print}

On the right, compare the print dimensions with the expected size after firing. **Stands out from the wall, fired** includes the backing, relief and texture. Click a tile to check its print edge and estimated time, open it in Mesh Mode or choose **Save this tile…**.

| Message | What to do |
| --- | --- |
| **Steep edges eased** | Check the softened slope. Reduce **Relief depth** if too much detail disappears. |
| **Clay may sag** | Check how far the face steps out from one layer to the next. Try a shallower relief or a smaller allowed lean. |
| **Line steps past the lean** | Reduce the depth of the weave or image on the one-line tile. |
| **Line breaks between layers** | Try **Brackets to wire off** or reduce the pattern depth so the ends can meet. |
| **Cleat won’t fit** | Check the row count and actual rail dimensions. Try the suggested layout or choose a different backing. |
| **Tiles need extra support** | Choose **Show tiles**, then inspect the [back of each highlighted tile](#check-the-backs-of-cut-tiles). |
| **Wider gaps at corners** | A sloping edge finishes level. Check the widest gap shown before saving. |
| **Pieces left out** | Inspect the edge or opening. Move it or change the tile size to avoid narrow scraps. |
| **No flat back** | Check which side of the model is visible. Try **Face the other way**. |

## Saving the tiles

1. Choose **Review & save** and check the **Print** settings.
2. On Mac, use **Save into → Choose…** to pick a destination.
3. Click **Save all tiles**. Clayline creates a new folder and keeps earlier exports separate.

Here’s what you’ll find in the folder for a wall named **swallows**.

| File | What it’s for |
| --- | --- |
| `swallows-r01c01.obj` or `.stl` | The model of the bottom-left tile. Each tile you keep gets its own file. |
| `swallows-r01c01.gcode` | The matching printer file, if **Print files** is on. |
| Wall picture | An overview of the design. |
| Tile sheet | Map, IDs, sizes, estimated print times, wet weights, hanging details and boxes to tick as you print. |
| `swallows.clayline` | The editable wall project. Open this to make a replacement tile later. |

![The printable tile sheet with a wall map, tile IDs, sizes and hanging details](images/tessellations-sheet.png)

The time and clay totals update from the generated paths when you save with **Print files** on. **Stop** finishes the current tile and keeps the files already saved.

### Print files

The G-code uses the wall’s surface, interior and support settings. Check **Clay flow**, **Start**, **Start charge** and **Keep clay flowing on crossings** before saving. They come from the current Mesh Mode printer settings.

If a print file can’t be made, the tile model still saves. Look for its ID under the save button, then select the tile and choose **Open in Mesh Mode** to see the issue. Keep the wall’s coil width and layer height when you export a replacement.

Opening a tile from the wall sets its orientation and size for you. If you open a loose OBJ or STL instead, choose **Z up**, set **Scale factor** to **1**, clear any previous height, stretch, rotation or offset and turn **Print selected layers** off. Match the wall’s surface, inside and support settings using the sheet.

## Hanging the wall

Start with the saved sheet. It measures from the lower-left corner of the finished wall. **Rails** gives the height of each rail’s top edge and where to start each length. **Openings** gives the position and size of each cutout in millimetres and inches.

On a curved wall, a row can have several lengths of rail. If only the openings cut through a layout of hexagons, fish scales or wide diamonds, the rail can run the full width and show through the gaps. Check **3D → Back** before cutting the wood.

- **Cleat tiles** hang on a level rail with the bevel at the top, sloping down toward the wall. Start with the bottom row. Fit the groove over the rail and lower the tile onto it. Check the sheet for tiles that need extra support.
- **Ledge tiles** hang from a level, square-edged strip. Work from the bottom up.
- **Flat tiles** have a back for individual mounting.
- **One-line tiles** have no back or hanger. Wire off the temporary brackets once the clay firms up.

With narrow joints you may need to remove the tiles above a piece to lift it off the rail.

## Keep your work

Choose **Save** or press **Command-S** in Tessellations to keep the relief, outline, artwork and individual tile edits together. Choose **Open project…** or drop the project into **Source** to work on it again.
