# Draw in Clay

A line on the screen becomes a line of clay. Print the drawing once for a single layer, or repeat it to build up a tile.

## Make the flower tile {#flower-tile}

1. Choose **Draw in Clay → 02 Design → Browse the gallery**.
2. Open **Hand-Tile Tracings** and select **petal-flower.svg**.
3. In **03 Passes**, leave the count at **1** for the first preview.
4. Click **Slice job**. Switch to **3D toolpath** and press Play to follow the nozzle.

![The Petal flower drawing in the centre of the bed after slicing](images/petal-flower-sliced.png)

Now change **Passes** to **3** and slice again. Look at the edge of the tile in 3D to see how the layers stack.

<div class="cl-pair" markdown>

<figure markdown>

![A freshly printed flower tile with a border of clay rings](images/prints/rosette-tile-greenware.jpg)

<figcaption>The flower tile fresh off the printer</figcaption>
</figure>

<figure markdown>

![The same tile with a red flower and pale rings after glaze firing](images/prints/rosette-tile-glazed.jpg)

<figcaption>The same tile after glazing and firing</figcaption>
</figure>

</div>

## How Clayline reads a drawing

The nozzle follows the centre of each line, and that one idea decides how to draw. A thick stroke and a hairline print the same width, because the nozzle and the clay set the width of the printed line, whatever the drawing says.

- Draw at the size you plan to print, and use millimetres when exporting an SVG. You can resize a drawing later in **03 Passes**, but working at real size shows you early what the nozzle can and can’t do.
- Connect the parts you want to keep together, because a ring that touches nothing comes out of the kiln as a separate piece. Overlap line ends, or set how near they have to be in **05 Path → Join ends that nearly touch**.
- Keep curves gentle. A bend tighter than about twice the nozzle opening smears into a blob. Leave a few millimetres clear around the edge of the bed as well.
- Decide how solid areas should print. Filled shapes and lettering in an SVG are turned into lines. If you want the inside packed with clay instead, draw the outline and use **Fill**.

### Drawing inside Clayline

Choose **02 Design → New drawing** or **Start a drawing** in the empty preview.

| To do this | Try this |
| --- | --- |
| Draw straight lines | Click each corner. Click the first point to close the loop. Press Enter or Esc to finish an open line. |
| Draw freehand | Drag on the empty bed. Release to edit the points. |
| Bend a line | Drag the line itself. Drag a point to move it or Option-click a line to add a point. |
| Remove a point or line | Put the pointer over it and press Delete. |
| Add a regular shape | Choose **Rings**, **Box** or **Polygon**, then drag on the bed. |
| Mirror or repeat a shape | Open **Shape & repeat**. You can round corners here too. |
| Trace a photo | Choose **Reference**. Drag the photo to move it, a corner to resize it or the top handle to rotate it. The photo stays out of the print. |

#### Move or resize a shape

Hold **Space** over the shape. Drag inside the frame to move it or drag a corner to resize it. Rings stay round and polygons keep equal sides however you pull; hold **Shift** to keep a box or line in proportion.

Space also works while you’re still drawing a new shape. Hold it to move the shape into place, then release it to go on sizing. Over the empty bed, Space pans the view.

#### Fill a closed area

A fill lays clay inside an outline, the way the bottom of a cup is filled, so you don’t have to draw every line yourself. Choose **Fill** and click inside the area. Or point at it and press **F** to cycle through the two fills and back to empty.

- **Concentric** follows the outline inward. A circle fills with rings and a triangle with smaller triangles.
- **Straight rows** goes back and forth. On stacked passes, each layer crosses the one below it.

A pocket formed by crossing lines can hold a fill too. While you draw, the fill is only shading that shows which area you chose. Click **Done → Slice job** to see the actual lines of clay.

The fill moves with its outline. If you open a gap in the outline, the fill gets a dashed border and won’t print until you close the gap again. To remove the fill, point at it and press **Delete** or choose **Fill → Clear**.

The fill prints before the lines in that pass. When the first line starts close enough, the nozzle runs straight into it. Otherwise it lifts once to get there.

## The workflow, top to bottom

### 01 Printer

Choose [your printer](install.md#choose-your-printer). **Clay flow** sets how much clay comes out along each line: above 1.00 lays a fatter line and below it a leaner one. Leave **Start charge** blank for the printer’s usual amount. **Start** changes where the first clay lands, which matters when the opening pile would be in the way. [How to use a lead-in ring](printing.md#when-to-use-a-lead-in-ring)

### 02 Design

Drop an SVG into the box or click to open a file. If you add several drawings, each gets its own row in **Passes**, and they print in the order you add them.

When a file has filled shapes or lettering, the lines made from them appear over a faded copy of the original, so you see what will print before anything does. The note in **Passes** lists any details that were changed or skipped. Choose **Use original** to keep only the lines that were in your file, and **Make lines again** to bring the conversion back. The file on your Mac is never changed.

**Browse the gallery** and **File → Open from Gallery…** both open the 98 example drawings. They’re the quickest way to see what the printer does with different kinds of line before you draw your own. The regular file picker remembers the last folder you used.

<div class="cl-gallery" markdown>

![Celtic triquetra](assets/gallery/celtic-triquetra.svg)

![Rosette](assets/gallery/rosette.svg)

![Flower of life](assets/gallery/flower-of-life.svg)

![Alhambra lattice](assets/gallery/alhambra-lattice.svg)

![Petal flower](assets/gallery/petal-flower-155mm.svg)

![Moorish lattice](assets/gallery/moorish-lattice.svg)

</div>

<figure class="cl-photo" markdown>

![A flag made of small glazed tiles with different patterns](images/prints/tile-flag.jpg)

<figcaption>Each tile in this flag started as a separate drawing.</figcaption>
</figure>

### 03 Passes

Passes are how a flat drawing gets its height. The first pass prints on the bed, and each pass after that prints one layer higher, even if it’s a different drawing. That also means one job is always one stack: for two separate tiles, make two print files.

- **Passes** repeats the drawing in that row. A row with 3 passes followed by a row with 2 makes 5 layers. A job can have up to 100 passes.
- **Repeat pass** adds a separate copy you can move or turn independently.
- Drag the grip on the left or use the arrows to change the order. Earlier rows print first.
- **Edit drawing** opens the drawing on the bed. **Save SVG…** saves that drawing on its own.
- **Pause between passes** adds a wait, in seconds, after every pass except the last. Use it when you need a look at the piece or a canvas change between passes.

![The Petal flower drawing positioned on the bed before slicing](images/petal-flower-loaded.png)

The **Bed map** shows where every pass sits on the bed and whether it fits, before you slice. Select a drawing there or click its row, then drag the drawing to move it, the circle to rotate it or the square to resize it.

| Setting | What it changes |
| --- | --- |
| **Width**, **Height** | Change either one and the other follows, so the drawing keeps its proportions. A single straight line has one **Size** setting. |
| **Left/right**, **Front/back** | Distance from the bed centre. Positive values move right or toward the back. |
| **Turn** | Angle in degrees. |
| **Re-center** | Returns the drawing to the middle of the bed. |

### 04 Layers

For stacked tiles, use **Calibrated**: the nozzle rides at layer height and steps up exactly one layer each pass. For loose loops like the knot below, choose **Drape**. The nozzle rides high above the work and the clay falls onto the canvas.

<figure class="cl-photo" markdown>

![Loops of clay crossing one another in the Endless knot drawing](images/prints/endless-knot-draped.jpg)

<figcaption>The gallery’s Endless knot printed in Drape mode</figcaption>
</figure>

| Setting | What to enter |
| --- | --- |
| **Nozzle opening** | The diameter of the nozzle actually fitted to the printer. The coil width follows from it. |
| **Layer height** | The rise between passes. **AUTO** starts at 30% of the nozzle diameter, or 1.5 mm for a 5 mm nozzle. |
| **Work surface above Z zero** | Height of the top of the board, canvas or slab above the printer’s zero. It’s added to every height in the file, so leave it at 0 on the bare bed. |
| **First layer height** | Gap above the work surface on the first pass only. It sets how hard the first line is pressed down. |
| **Nozzle height above canvas** | In Drape, the height the clay falls from. The example used 20 mm. |
| **Raise nozzle each pass** | In Drape, how far the nozzle rises between passes. At 0 the nozzle stays put while the piece grows up toward it. |

Under **Advanced**, choose **Measured** for coil width if you’ve [measured a test line](calibration.md#1-coil-width).

#### Check how hard the layers press together

The readout under these settings turns your numbers into clay: how far apart the lines sit and how much each line is flattened. Its last line is a verdict on that squash. Read it again whenever you change the nozzle, the layer height or the coil width.

| Readout | What it means |
| --- | --- |
| **Welds solidly** | The lines have enough contact to bond. Watch a test print as it dries to be sure. |
| **Lightly pressed** | Fine for open work, weak for stacked layers. Look closely at the joins if you’re building height. |
| **Barely pressed** | The layers may peel apart as they dry. Lower the layer height, or measure a printed line, since it is often wider than the nozzle. |
| **Pressed very hard** | The nozzle may plough through what it just laid. If it drags, raise the layer height. |

#### Change how the layers stack

- **Alternate direction each pass** runs every other pass backwards, so that any unevenness in the flow doesn’t build up on one side. It turns on when you add a second pass.
- **Seamless spiral** makes the nozzle climb continuously around each loop instead of stepping up pass by pass, which leaves no seam where the layers meet. It needs **Calibrated**, closed loops and no filled areas.
- **Settle into valleys** lowers the nozzle into gaps in the layer below, wherever it fits, so the clay lands on what is really there instead of bridging air.

### 05 Path

| Setting | When to use it |
| --- | --- |
| **Follow curves within** | Decrease the distance for a closer fit to the drawing. Increase it for a smaller file. In clay, anything finer than 0.1 mm is invisible. |
| **Join ends that nearly touch** | Line ends within this distance join into one stroke, so slightly rough hand-drawn corners still connect. The starting value is 0.25 mm. |
| **Side-by-side join** | Sets how far neighbouring lines press into each other. A 20% join on a 5 mm line gives 1 mm of overlap. |
| **Draw touching rings in one stroke** | Keeps the clay flowing across the point where closed rings touch, so a grid of touching rings can print without lifting. Look at **Travels** after slicing to see what it saved. |
| **Protect the thread** | Slows the nozzle at starts, ends, crossings and gaps so extra clay goes down in the places a line is most likely to break. Choose Off, +50% or +100%. |

### 06 Character

These two effects give a line a hand-made rhythm, and both start off. Raise **Hand ripple · flow** to make the line swell and thin like a hand-rolled coil. Raise **Hand ripple · height** to make the nozzle rise and fall. **Ripple length** controls the distance between peaks.

### Slice job

Click **Slice job** to calculate the print path and update both previews. Nothing prints from here, and you can go on changing the drawing and slicing again as often as you like.

### Saving your project

Choose **File → Save Project…** (Command-S) to keep all the passes, drawings, reference photos and settings in one file. Open it with **File → Open Project…** (Shift-Command-O), drop it into **02 Design** or choose **File → Open Recent**. **Show All Recent Files…** searches beyond the ten most recent items.

If the project was sliced when you saved it, the preview is calculated again when you open it.

A print file is not a project. It holds the finished path for the machine and none of the drawings you would go on editing, so keep the project beside it.

- **File → Export G-code…** (Shift-Command-E) saves the file for the printer.
- **File → Export Mesh…** saves an OBJ of the printed lines for another 3D app.

## Reading the result

![Petal flower in 3D with the playback slider below it](images/petal-flower-3d.png)

Use **2D plan** to judge placement and **3D toolpath** to see the height of each pass. Drag to turn the view and scroll to zoom. **Draw** shows your editable lines, and **Sliced** shows the path from the last slice.

Press Play or drag the slider below the preview to walk through the print. The readout shows where the nozzle is, whether clay is flowing, and which pass and file the move came from.

| To inspect | Use |
| --- | --- |
| One move at a time | Arrow keys |
| One stroke at a time | Shift and an arrow key |
| One pass at a time | Page Up or Page Down |
| Just one pass | The numbered button for that pass |
| An exact range of moves | **From** and **To**, counting from 1 |

**Before you print** estimates time, wet weight, clay volume and stack height. Under **Construction**, a fuse point is where lines join, and those joins are what hold a tile together while it dries. A lap is where one line crosses over another. Click **Show me** beside a warning to see the location.

When you’re ready, choose **Download G-code**. [Check the start of the print](printing.md#before-you-print) before you transfer the file.

### Warnings you may see

| Message | What it means and what to do |
| --- | --- |
| **A shape was skipped** | The shape has no line of its own to print, so it was left out. |
| **No physical size in the file** | The drawing declared no units, so each drawing unit was taken as 1 mm. Confirm the size in **Passes**. |
| **Lines run too close together** | Lines closer than about 60% of the coil width can smear into one. Separate them or join them deliberately. |
| **Curve too tight for the nozzle** | The bend is sharper than the nozzle can follow cleanly. Try **Round this corner** in the drawing tools. |
| **A line ends in the open** | A free end of clay can crack as it dries. Close the loop or connect the end to another line. |
| **Line crosses over another** | A crossing is two lines high, and in Calibrated mode the nozzle can hit it on the next pass. In Drape the clay drapes over, and crossings are common. |
| **Outside the printable area** | Part of the job is off the bed. Find it on the **Bed map** and move or shrink the drawing. |
| **Line above open space** | The line sits over a gap in the previous layer. Try **Settle into valleys**. |
| **A fill is waiting** | The outline around the fill is no longer closed. Close the gap to bring back the fill. |
| **Area too narrow to fill** | There isn’t room for a line of clay inside the outline. Widen the area or leave it empty. |
| **An area prints empty** | The fill couldn’t be laid without leaving its area or running over clay already there. Try the other fill pattern or divide the area with a line. |
| **A fill was too short to print** or **A fill will print thin** | A very small area gives a line too short for the printer to get going. Enlarge the area or leave it empty. |

### Opening panels and typing slider values

Click a numbered heading to open or close it. Closing the panel keeps its settings. To enter an exact value, click the number beside a slider. Press Enter or click elsewhere to apply. Press Escape to cancel. An invalid value leaves the previous setting in place.
