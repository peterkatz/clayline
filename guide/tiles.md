# Draw in Clay

A line on the screen becomes a coil of clay. Print the drawing once for a single layer, or repeat it to build up a tile.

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

The nozzle follows the centre of each line. A thick stroke and a hairline print the same width. The width comes from the nozzle and the clay.

- **Draw at the size you plan to print.** Use millimetres when exporting an SVG. You can resize it later in **03 Passes**.
- **Connect the parts you want to keep together.** A loose ring will be a separate piece. Overlap line ends or check the distance in **05 Path → Join ends that nearly touch**.
- **Leave room for the nozzle.** As a starting point, make bends at least twice the nozzle opening and leave a few millimetres around the edge of the bed.
- **Check solid areas.** Clayline can make lines from filled shapes and lettering in an SVG. If you want to pack the interior with clay, draw the outline and use **Fill**.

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

Hold **Space** over the shape. Drag inside the frame to move it or drag a corner to resize it. Rings stay round and polygons keep equal sides. Hold **Shift** to keep a box or line in proportion.

You can also hold Space while drawing a new shape. Move it into place, then release Space to keep sizing it. Over the empty bed, Space lets you pan the view.

#### Fill a closed area

Choose **Fill** and click inside the area. Or point at it and press **F** to cycle through the two fills and back to empty.

- **Concentric** follows the outline inward. A circle fills with rings and a triangle with smaller triangles.
- **Straight rows** goes back and forth. On stacked passes, the next layer crosses the previous one.

A pocket formed by crossing lines can hold a fill too. The shading shows which area you chose. Click **Done → Slice job** to see the actual coils.

The fill moves with its outline. If you open a gap, the fill gets a dashed border and won’t print until you close the gap. To remove the fill, point at it and press **Delete** or choose **Fill → Clear**.

Clayline prints the fill before the lines in that pass. When the first line is close enough, the nozzle goes straight into it. Otherwise, it lifts once to move there.

## The workflow, top to bottom

### 01 Printer

Choose [your printer](install.md#choose-your-printer). **Clay flow** sets how much clay comes out along each line. Leave **Start charge** blank for the printer’s usual amount. Choose **Start** to change where the first clay lands. [How to use a lead-in ring](printing.md#when-to-use-a-lead-in-ring)

### 02 Design

Drop an SVG into the box or click to open a file. If you add several drawings, each gets its own row in **Passes**. They print in the order you add them.

Clayline shows any lines it generated over a faded copy of the original. Look at the note in **Passes** for details that were changed or skipped. Choose **Use original** to keep only the original lines. **Make lines again** restores the conversion. The file on your Mac stays unchanged.

**Browse the gallery** and **File → Open from Gallery…** both open the 98 example drawings. The regular file picker remembers the last folder you used.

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

The first pass prints on the bed. Each pass after that prints one layer higher, even if it’s a different drawing. For two separate tiles, make two print files.

- **Passes** repeats the drawing in that row. For example, a row with 3 passes followed by a row with 2 makes 5 layers. A job can have up to 100 passes.
- **Repeat pass** adds a separate copy you can move or turn independently.
- Drag the grip on the left or use the arrows to change the order.
- **Edit drawing** opens the drawing on the bed. **Save SVG…** saves that drawing on its own.
- **Pause between passes** adds a wait after every pass except the last. Enter the number of seconds.

![The Petal flower drawing positioned on the bed before slicing](images/petal-flower-loaded.png)

Select the drawing on the **Bed map** or click its row. Drag the drawing to move it, the circle to rotate it or the square to resize it. Check that the whole drawing fits on the bed.

| Setting | What it changes |
| --- | --- |
| **Width**, **Height** | Change either to resize the drawing proportionally. A single straight line has one **Size** setting. |
| **Left/right**, **Front/back** | Distance from the bed centre. Positive values move right or toward the back. |
| **Turn** | Angle in degrees. |
| **Re-center** | Returns the drawing to the middle of the bed. |

### 04 Layers

For stacked tiles, use **Calibrated**. For loose loops like the knot below, choose **Drape**. The nozzle rides higher and the clay falls onto the canvas.

<figure class="cl-photo" markdown>

![Loops of clay crossing one another in the Endless knot drawing](images/prints/endless-knot-draped.jpg)

<figcaption>The gallery’s Endless knot printed in Drape mode</figcaption>
</figure>

| Setting | What to enter |
| --- | --- |
| **Nozzle opening** | The diameter of the nozzle fitted to the printer. |
| **Layer height** | The rise between passes. **AUTO** starts at 30% of the nozzle diameter, or 1.5 mm for a 5 mm nozzle. |
| **Work surface above Z zero** | Height of the top of the board, canvas or slab above the printer’s zero. |
| **First layer height** | Gap above the work surface on the first pass only. |
| **Nozzle height above canvas** | In Drape, the height the clay falls from. The example used 20 mm. |
| **Raise nozzle each pass** | In Drape, how far the nozzle rises between passes. At 0, the piece grows closer to the nozzle. |

Under **Advanced**, choose **Measured** for coil width if you’ve [measured a test line](calibration.md#1-coil-width).

#### Check how hard the layers press together

The readout estimates line spacing and how much each coil flattens. Check it after changing the nozzle, layer height or coil width.

| Readout | What to look for |
| --- | --- |
| **Welds solidly** | The coils should have enough contact to bond. Check a test print as it dries. |
| **Lightly pressed** | Good for open work. Check the joins if you’re stacking layers. |
| **Barely pressed** | The layers may separate. Measure the coil or lower the layer height. |
| **Pressed very hard** | If the nozzle drags through the clay, try a higher layer height. |

#### Change how the layers stack

- **Alternate direction each pass** reverses every other pass to distribute uneven flow. It turns on when you add a second pass.
- **Seamless spiral** makes the nozzle rise continuously. It needs **Calibrated**, closed loops and no filled areas.
- **Settle into valleys** lowers the nozzle into gaps in the previous layer where it fits.

### 05 Path

| Setting | When to use it |
| --- | --- |
| **Follow curves within** | Decrease the distance for a closer fit to the drawing. Increase it for a smaller file. |
| **Join ends that nearly touch** | Line ends within this distance join into one stroke. The starting value is 0.25 mm. |
| **Side-by-side join** | Set the overlap between neighbouring coils. A 20% join on a 5 mm coil gives 1 mm of overlap. |
| **Draw touching rings in one stroke** | Keep the clay flowing where closed rings touch. Check **Travels** after slicing. |
| **Protect the thread** | Slow the nozzle at starts, ends, crossings and gaps to lay down extra clay. Choose Off, +50% or +100%. |

### 06 Character

To vary the thickness of the line, raise **Hand ripple · flow**. To make the nozzle rise and fall, raise **Hand ripple · height**. **Ripple length** controls the distance between peaks. Both effects start off.

### Slice job

Click **Slice job** to calculate the print path and update both previews. You can still change the drawing and slice again.

### Saving your project

Choose **File → Save Project…** (Command-S) to keep all the passes, drawings, reference photos and settings in one file. Open it with **File → Open Project…** (Shift-Command-O), drop it into **02 Design** or choose **File → Open Recent**. **Show All Recent Files…** searches beyond the ten most recent items.

If the project was sliced when you saved it, Clayline recalculates the preview when you open it.

- **File → Export G-code…** (Shift-Command-E) saves the file for the printer.
- **File → Export Mesh…** saves an OBJ of the sliced coils for another 3D app.

## Reading the result

![Petal flower in 3D with the playback slider below it](images/petal-flower-3d.png)

Use **2D plan** to check placement. Switch to **3D toolpath** to see the height of each pass. Drag to turn the view and scroll to zoom. **Draw** shows your editable lines. **Sliced** shows the last calculated path.

Press Play or drag the slider below the preview. The readout shows the nozzle position, whether clay is flowing, and the source pass and file.

| To inspect | Use |
| --- | --- |
| One move at a time | Arrow keys |
| One stroke at a time | Shift and an arrow key |
| One pass at a time | Page Up or Page Down |
| Just one pass | The numbered button for that pass |
| An exact range of moves | **From** and **To**, counting from 1 |

**Before you print** estimates time, wet weight, clay volume and stack height. Under **Construction**, a fuse point is where lines join. A lap is where one line crosses another. Click **Show me** beside a warning to see the location.

When you’re ready, choose **Download G-code**. [Check the start of the print](printing.md#before-you-print) before you transfer the file.

### Warnings you may see

| Message | What to check |
| --- | --- |
| **A shape was skipped** | Look for a shape with no printable line. |
| **No physical size in the file** | Clayline used 1 mm per drawing unit. Check the size in **Passes**. |
| **Lines run too close together** | Lines closer than about 60% of the coil width can merge. Separate them or join them deliberately. |
| **Curve too tight for the nozzle** | Try **Round this corner** in the drawing tools. |
| **A line ends in the open** | Close the loop or connect the free end to another line. |
| **Line crosses over another** | A crossing is two coils high. Check the next pass in Calibrated mode. In Drape, crossings are common. |
| **Outside the printable area** | Check the **Bed map** and move or shrink the drawing. |
| **Line above open space** | Check the gap in the previous layer. Try **Settle into valleys**. |
| **A fill is waiting** | Close the gap in the outline to bring back the fill. |
| **Area too narrow to fill** | Widen the area or leave it empty. |
| **An area prints empty** | Try the other fill pattern or divide the area with a line. |
| **A fill was too short to print** or **A fill will print thin** | Enlarge the area so the printer has room to start the line. |

### Opening panels and typing slider values

Click a numbered heading to open or close it. Closing the panel keeps its settings. To enter an exact value, click the number beside a slider. Press Enter or click elsewhere to apply. Press Escape to cancel. If the value is invalid, Clayline keeps the previous setting.
