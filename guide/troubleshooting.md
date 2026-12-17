# Troubleshooting

## At the printer

### The nozzle scrapes the work surface

You’re probably printing on something that sits above the bare bed, and Clayline hasn’t been told. Set **Work surface above Z zero** to the distance between the printer’s zero and the top of your board, canvas or slab, so the whole print is raised by that much. Then adjust [First layer height](printing.md#the-four-first-layer-settings).

### No clay comes out at the start

The barrel wasn’t under pressure when the first line began. Check that there’s clay in it, then leave **Start charge** blank so the printer pushes out its usual amount. On the PotterBot 10 XL that’s 3000, and a much smaller number can start a print dry.

### The first few lines are thin or broken

The barrel is still building pressure as the piece starts. Choose **Printer → Start → Lead-in ring**, which gets the clay flowing in a loop outside the piece before the piece begins. If two loops aren’t enough, increase **Ring laps**.

If the ring doesn’t appear, look at the first move in the preview. A ring can only run into a line that starts at the outside edge, so a floor that starts in the middle, a support base or **Protect the thread** in Draw in Clay will send the print back to the pile. [See when a ring will fit](printing.md#when-to-use-a-lead-in-ring).

### A large pile of clay gets in the way

That pile is the start charge. Reduce **Start charge**, or enter **0** to skip it when the barrel is already primed. To keep the charge but move it out of the way, use a lead-in ring, which puts the pile outside the piece.

### The clay breaks between strokes

Every trip between lines is a place where the clay has to stop and start again, so the real fix is fewer trips. Look at **Travels** in **Before you print** to see how many there are.

In Draw in Clay, overlap the ends you want to join or bring them within about 0.8 mm of one another. Try **Draw touching rings in one stroke** and look at the travel count again. For the trips that remain, **05 Path → Protect the thread** adds clay at starts, ends and bridges.

### A whole line looks ragged or smeared

That’s clay flow. Print one pass and [adjust it](calibration.md#2-clay-flow). If only the first pass smears, the problem is the [first layer](calibration.md#3-first-layer) height.

## In Draw in Clay

### Where are the examples?

Choose **02 Design → Browse the gallery** or **File → Open from Gallery…**. Both go straight to the examples, even if the last drawing you opened came from a folder of your own.

### Part of the drawing is missing

Read the note under the pass. Embedded photos and details smaller than a line of clay are left out, because neither can be printed as a line. If you selected **Use original**, only the lines in your file print; click **Make lines again** to restore the ones made from text and filled shapes.

### The drawing is the wrong size

Choose **Place** and enter the **Width** or **Height** you want. The other dimension follows. For future drawings, export the SVG at its intended size in millimetres.

### I only want to delete part of a line

Choose **Lines** and click between two points. Check the highlight, then choose **Delete segment** below the bed. You can also right-click or Control-click the segment. If you remove too much, choose **Undo** or press **Command-Z**.

### Two lines are too close

Two separate lines sit closer than the clay can keep apart, so they would smear into one. Click **Show me** to find them, then either move them farther apart for a clean gap or overlap them so they join on purpose.

### Seamless spiral is unavailable

The spiral needs **Calibrated** mode and every stroke closed into a loop. A single open line anywhere in the design disables it.

### Settle into valleys says there’s nothing below

This option lowers the nozzle into gaps in the layer below, so there has to be a layer below. In **03 Passes**, increase **Print count** to add another layer of the same design.

### The preview doesn’t change when I edit

**Sliced** shows the path from the last slice. Choose **Edit drawing** to see your edits. Choose **Done**, then **Slice job** to update the preview.

<div id="in-weave" aria-hidden="true"></div>

## In Mesh Mode {#in-mesh-mode}

### I want to bend just one side of a dot

Select the dot in Shape Maker, then hold **Option** on Mac or **Alt** in the browser while dragging a green square. If the dots are too close to see both squares, use **Above** and **Below**. [See the curve controls](weave.md#make-a-longer-curve).

### Deleting a dot made my pot shorter

Deleting the top dot moves the rim down to the next dot. Choose **Undo** in Shape Maker to bring the rim back. To smooth the wall without changing the height, delete a dot between the base and the rim. Clayline keeps the base and one top dot.

### My model is sideways or the layers look tangled

The model’s up axis is wrong. Change **02 Form → Advanced → Up axis**. For a Rhino export, try **Y up**.

### I turned the view and my vase moved

Drag empty space beside the vase to look around it. Dragging the vase itself moves it on the bed. Press **Esc** if you’re still dragging, or **Undo** if you’ve let go. To turn the piece in place, click it and use the [turntable](weave.md#open-and-place-a-model).

### Where did the turntable go after slicing?

Choose **Rotate & resize** where **Slice form** was. If you haven’t changed anything, **Back to print path** or **Esc** restores your place in the preview. After an edit, choose **Slice form** again.

### The model is the wrong size

One unit in the file is read as one millimetre, so a model drawn in inches or centimetres comes in at the wrong scale. Enter the intended height in **02 Form** and the width and depth scale with it.

### Solid and Infill are unavailable

**Vase mode** is on. Turn it off under **03 Wall** first.

### I can’t download G-code

The button unlocks once the final path has finished and passed its checks. If it’s still grey after that, open **Before you print → Warnings** to see what’s blocking the export.

### My old print file still shows steps across the bottom

Reopen your `.clayline` project in 0.32.0 or later and let it slice again. Check the first few layers, then export new G-code. A [smooth spiral](weave.md#how-the-bottom-prints) fits more shapes now, though some floors still need separate rings. Updating the app leaves existing G-code unchanged.

### I want to change the pattern on a previous print

Open the **.clayline** project and choose **Edit Weaves…** or **Edit Images…**. This is the reason to keep the project alongside the G-code: the project still holds the original shape and each texture separately, and the G-code doesn’t.

### Ripple looks blurry in three bands

Ripple reduces the depth by 85% in those bands. For even ridges, choose **Edit Weaves… → Wave → Vary depth → Off**. For a smaller change, lower **Depth reduction**.

### I want plain layers only at the top and bottom

Open **Skip & fade**, turn on **Skip layers**, then set **Pattern off** to **0**. Enter the **Start plain** and **End plain** counts. The pattern runs continuously between them.

### My cone ends below the point

A line of clay has width, so the last turn reaches the centre before the model reaches its tip. Look in **Before you print** for the height of that last turn.

### My weaves switched off when I opened G-code

The shape was rebuilt from the printed surface, and that surface already includes the texture. The weaves switch off so the pattern isn’t laid on twice; turning one back on adds a second pattern over the first.

To edit the original weave, choose the original model under the name in **02 Form**. If that choice has disappeared after reopening a project, drop the print file into **02 Form** again.

## In Tessellations

### Why did Clayline add a row when I changed shrinkage?

Wet tiles have to be printed larger so they shrink to the finished size. When that extra size would push a tile past the selected printer’s limits, the wall gains rows or columns to bring each tile back within them. Look in **Wall details** for the new count and print size. **Undo** restores the previous setting and layout together. [How shrinkage affects tile size](tessellations.md#measure-shrinkage)

### How do I use the texture from a pot?

Choose **Surface → Copy surface from Mesh Mode**. A new wall starts plain. After copying, you can edit the wall and vessel independently.

### A tile changed when I edited the wall

A change to a wall setting replaces that setting on every tile, including tiles you had changed individually. Make the wall changes first. Then select the tile, choose **Open in Mesh Mode**, edit it and choose **Back to the wall**.

To undo all the individual changes on one tile, choose **Use the wall’s settings** on its card.

### Which edge tiles need attention?

Open **3D → Back** to see the rails. Compare the highlighted pieces with the [backing and hanging instructions](tessellations.md#check-the-backs-of-cut-tiles).

## The app

### Clayline won’t open

Clayline needs Apple silicon and macOS 14 or later, and it won’t run on an Intel Mac or an older system. **Apple menu → About This Mac** shows which you have. [Installation instructions](install.md)

### My settings went back to the defaults

The round arrow resets the current mode. Press **Command-Z** or choose **Edit → Undo** to undo the reset. If that step brings back a form you already sliced, its slice returns too.

### I saved my project and Clayline still asks when I quit

Check which mode the prompt names. The Mac app [checks each project](install.md#closing-your-work), including work in a different mode. Exporting G-code or using [`studio save`](automation.md#check-the-bottom-and-save-the-result) to make a copy leaves the open project marked as changed. Choose **Save…** to keep it or **Cancel** to go back and look.

### I still need help

[Ask a question](https://github.com/peterkatz/clayline/discussions/categories/q-a) or [report a bug](https://github.com/peterkatz/clayline/issues). Include what you tried, what happened, and the drawing or model and settings if you can share them.
