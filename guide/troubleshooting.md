# Troubleshooting

## At the printer

**The first layer scrapes the surface or ploughs into it, whatever I set.**
You're printing on something above the bare bed. Set **Work surface above Z zero** to the height of your board, canvas, or slab. Every height in the file is raised by that amount. Then adjust **First layer height**.

**The first layer prints dry, or nothing comes out for the first while.**
The barrel wasn't under pressure when the first line started. Leave **Start charge** blank so the printer's full charge runs, and check that the previous print didn't leave the barrel empty. The PotterBot's normal charge is 3000; a much smaller number starts most jobs dry.

**The first lines of the piece are thin or broken, then it comes right.**
The barrel is still building pressure when the piece starts. Under Printer, set **Start** to **Lead-in ring**; a new job in Mesh Mode starts with it already. The printer lays a loop of clay around the piece first and runs straight into the piece once the clay is flowing. Add **Ring laps** if two aren't enough for your barrel. The ring is only laid where the piece starts on its outside edge and the ring fits on the bed. In Draw in Clay it also needs **Protect the thread** set to Off: with that on, every line has its own reinforced start and no ring is laid. Where the ring is left out the print starts from the pile, and Clayline says why. In Mesh Mode that is most often a piece that starts inside, as a floor that begins in its middle does, or a wall with a support base round it.

**The blob at the start is huge, or it's in the way.**
That's the start charge. Type a smaller number under Printer, the first section of the workflow, or 0 to skip it when the barrel is already primed from the last print. To move it out from under the piece instead, set **Start** to **Lead-in ring**; that works where the ring is laid, as described above.

**The thread tears or breaks between strokes.**
Every travel is a stop and restart. Fewer travels is the real fix: draw joins as real overlaps, keep gaps under about 0.8 mm, and turn on **Draw touching rings in one stroke**. **Protect the thread** under 05 Path adds clay where the thread starts, ends, and bridges. Check **Travels** in Before you print after each change.

**The coil is thin and ragged, or fat and smeared.**
Clay flow. See [Calibration](calibration.md).

## In Draw in Clay

**I can't find the example drawings.**
Press **Browse the gallery** under 02 Design, or choose **File → Open from Gallery…**. Once you've opened a drawing from a folder of your own, choosing files starts there instead, but those two always go to the gallery.

**My drawing loads but parts of it are missing.**
Read the note under its pass. Specks smaller than your coil are left out, and so is a photo placed among your lines. If you pressed **Use original**, only the lines in your file print: press **Make lines again** to get the rest back.

**The design is tiny or enormous on the bed.**
The file wasn't saved at real size in millimetres. Set **Width** and **Height** in the shape box under 03 Passes, or fix the drawing and load it again.

**Warnings says lines run too close together.**
Two separate lines sit closer than the coil can keep apart, so they'll smear into one. Space them out, or let them touch fully so they fuse. **Show me** jumps to the spot.

**Seamless spiral won't turn on.**
It needs Calibrated mode and every stroke closed into a loop. An open line anywhere in the design disables it.

**Settle into valleys says there's nothing below.**
It needs stacked passes. Add a second pass with **Repeat pass**.

**Nothing changes in the preview when I edit.**
The preview is showing **Sliced**, the checked path from the last slice. Slice again after an edit, or switch to **Draw** to see the editable drawing.

<div id="in-weave" aria-hidden="true"></div>

## In Mesh Mode {#in-mesh-mode}

**The sliced rings look like a tangled contour map instead of stacked walls.**
The model's up axis is wrong. Change **Up axis** under **Advanced** in 02 Form. Rhino exports are usually Y up.

**The model loads at the wrong size.**
Clayline assumes one unit in the file is one millimetre. Type the real height on the size line under 02 Form and the whole form scales with it.

**Solid or Infill can't be chosen.**
Vase mode is on. Turn it off under 03 Wall first.

**Download G-code is greyed out.**
It unlocks after the final path passes every check, and so does **File → Export G-code…**. Look at Warnings in Before you print for what's holding it.

**I want to change a pattern from a previous print.**
Open the saved **.clayline** project and choose **Edit Weaves…** or
**Edit Images…**. Save the project as well as the print file so you can
return to the original form and its separate surface layers.

**Ripple looks blurry in three horizontal bands.**
The preset reduces the depth by 85% three times up the wall. Choose
**Edit Weaves → Wave → Vary depth → Off** for even ridges, or reduce
**Depth reduction** for subtler bands.

**I only want plain layers at the bottom and top.**
In **Skip & fade**, turn on **Skip layers**, set **Pattern off** to
**0**, then enter the **Start plain** and **End plain** counts. The
pattern stays on between them.

**The cone closes below its design height.**
A coil has width. The last turn reaches the center before a pointed model
reaches its mathematical tip. Check the finishing height under **Before you print**.

**My weaves are off after I dropped a print file.**
Clayline made the form from the print file's printed surface, so the pattern is already in it, and switched the weaves off so it isn't laid on twice. Choose the original model with the button under the form's name in 02 Form and they come back on. After a saved project is opened again the button is gone; drop the print file on the box under 02 Form once more and it comes back. Switching a weave on by hand lays it over the printed pattern.

## In Tessellations

**I want the weave from my vessel.**
A new wall starts clean. Choose **Surface → Copy surface from Mesh Mode**
to bring over the vessel’s weaves and pictures. The two projects remain
independent.

**A tile changed after I edited the wall.**
A later wall-wide edit applies that setting to every tile. To make an
exception, select the tile, choose **Open in Mesh Mode**, edit the surface
and choose **Back to the wall**. To remove all of that tile’s exceptions,
choose **Use the wall’s settings** on its card.

## The app

**It won't open, or macOS says it can't be opened.**
Clayline needs a Mac with Apple silicon running macOS 14 or later. On an Intel Mac or an older system it won't run.

**My settings went back to the defaults.**
The round arrow at the top of the workflow resets settings for that mode. Each mode's reset leaves the other mode alone. **Undo** at the top of the window, Command-Z, or Edit › Undo takes back your last change: a setting, a move of the model on the bed, a new model, or a Reset. Undo back to a form you had already sliced and its slice comes straight back.

**Something else.**
Report it at [github.com/peterkatz/clayline](https://github.com/peterkatz/clayline) under Issues, with the drawing or model and the settings you used. A question rather than a problem goes under [Questions](https://github.com/peterkatz/clayline/discussions/categories/q-a) there, and gets its answer where others can find it.
