# Troubleshooting

## At the printer

### The nozzle scrapes the work surface

If you print on a board, canvas or slab, check **Work surface above Z zero** first. It’s the distance between the printer’s zero and the top of the surface. Then adjust [First layer height](printing.md#the-four-first-layer-settings).

### No clay comes out at the start

Check that there’s clay in the barrel. Leave **Start charge** blank to use the printer’s usual amount. On the PotterBot 10 XL that’s 3000.

### The first few lines are thin or broken

Choose **Printer → Start → Lead-in ring**. This lets the clay start flowing outside the piece. If two loops aren’t enough, increase **Ring laps**.

If the ring doesn’t appear, check the first move in the preview. A ring can only run into a line that starts at the outside edge. A floor that starts in the middle, a support base or **Protect the thread** in Draw in Clay can change the start. [See when a ring will fit](printing.md#when-to-use-a-lead-in-ring).

### A large pile of clay gets in the way

Reduce **Start charge**. If the barrel is already primed, enter **0** to skip the charge. A lead-in ring moves the pile outside the piece.

### The clay breaks between strokes

Look at **Travels** in **Before you print**. Each trip between lines is a place where the clay has to stop and start.

In Draw in Clay, overlap the ends you want to join or bring them within about 0.8 mm of one another. Try **Draw touching rings in one stroke** and check the travel count again. **05 Path → Protect the thread** adds clay at starts, ends and bridges.

### A whole line looks ragged or smeared

Print one pass and [adjust clay flow](calibration.md#2-clay-flow). If only the first pass smears, check the [first layer](calibration.md#3-first-layer).

## In Draw in Clay

### Where are the examples?

Choose **02 Design → Browse the gallery** or **File → Open from Gallery…**. Both go straight to the examples even if you last opened a drawing from another folder.

### Part of the drawing is missing

Read the note under the pass. Clayline skips embedded photos and details smaller than the coil. If you selected **Use original**, click **Make lines again** to restore the lines Clayline made from text and filled shapes.

### The drawing is the wrong size

Set **Width** and **Height** under **03 Passes**. For future drawings, save the SVG at its intended size in millimetres.

### Two lines are too close

Click **Show me** to find them. Move them farther apart for a gap or overlap them so they join.

### Seamless spiral is unavailable

Choose **Calibrated** and check that every stroke is a closed loop. A single open line disables the spiral.

### Settle into valleys says there’s nothing below

This option needs a previous layer. Choose **Repeat pass** to add one.

### The preview doesn’t change when I edit

**Sliced** shows the last calculated print path. Switch to **Draw** to see your edits or click **Slice job** again.

<div id="in-weave" aria-hidden="true"></div>

## In Mesh Mode {#in-mesh-mode}

### My model is sideways or the layers look tangled

Check **02 Form → Advanced → Up axis**. For a Rhino export, try **Y up**.

### The model is the wrong size

Clayline reads one model unit as one millimetre. Enter the intended height in **02 Form**. The width and depth scale with it.

### Solid and Infill are unavailable

Turn off **Vase mode** under **03 Wall** first.

### I can’t download G-code

Wait for the final path to finish. If the button is still grey, open **Before you print → Warnings** to see what’s blocking the export.

### I want to change the pattern on a previous print

Open the **.clayline** project and choose **Edit Weaves…** or **Edit Images…**. Keep the project alongside the G-code so you can edit the original shape and each texture separately.

### Ripple looks blurry in three bands

Ripple reduces the depth by 85% in those bands. For even ridges, choose **Edit Weaves… → Wave → Vary depth → Off**. For a smaller change, lower **Depth reduction**.

### I want plain layers only at the top and bottom

Open **Skip & fade**, turn on **Skip layers**, then set **Pattern off** to **0**. Enter the **Start plain** and **End plain** counts. The pattern runs continuously between them.

### My cone ends below the point

The last coil reaches the centre before the model reaches its tip. Look in **Before you print** for the height of that last turn.

### My weaves switched off when I opened G-code

The reconstructed shape already includes the printed texture. Turning the weave back on adds a second pattern over it.

To edit the original weave, choose the original model under the name in **02 Form**. If that choice has disappeared after reopening a project, drop the print file into **02 Form** again.

## In Tessellations

### Why did Clayline add a row when I changed shrinkage?

Wet tiles need extra room to shrink to the finished size. Clayline adds rows or columns when a tile would exceed the selected printer’s limits. Check **Wall details** for the new count and print size. **Undo** restores the previous setting and layout together. [How shrinkage affects tile size](tessellations.md#measure-shrinkage)

### How do I use the texture from a pot?

Choose **Surface → Copy surface from Mesh Mode**. A new wall starts plain. After copying, you can edit the wall and vessel independently.

### A tile changed when I edited the wall

A change to a wall setting replaces that setting on every tile. Make wall changes first. Then select the tile, choose **Open in Mesh Mode**, edit it and choose **Back to the wall**.

To undo all the individual changes on one tile, choose **Use the wall’s settings** on its card.

### Which edge tiles need attention?

Open **3D → Back** to see the rails. Check the highlighted pieces against the [backing and hanging instructions](tessellations.md#check-the-backs-of-cut-tiles).

## The app

### Clayline won’t open

Check **Apple menu → About This Mac**. Clayline needs Apple silicon and macOS 14 or later. [Installation instructions](install.md)

### My settings went back to the defaults

The round arrow resets the current mode. Press **Command-Z** or choose **Edit → Undo** to undo the reset. If that step brings back a form you already sliced, its slice returns too.

### I still need help

[Ask a question](https://github.com/peterkatz/clayline/discussions/categories/q-a) or [report a bug](https://github.com/peterkatz/clayline/issues). Include what you tried, what happened, and the drawing or model and settings if you can share them.
