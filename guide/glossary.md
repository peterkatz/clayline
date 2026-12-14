# Glossary

Words as Clayline uses them, in the order you're likely to meet them.

**Coil, bead.** The rope of clay the nozzle lays down. Its width starts equal to the nozzle opening. If a test line comes out wider or narrower, you can enter the measured width.

**Pass.** One run through a design. In Draw in Clay, each row in the Passes list prints once, and repeating a pass builds the piece up one tier at a time.

**Layer height.** How far the nozzle rises for each pass. Clayline starts it at 30% of the nozzle opening, so a 5 mm nozzle gives 1.5 mm layers.

**First layer height.** The nozzle height for the very first pass only. It sets how hard the first coil is pressed onto the bed and never changes the spacing of later passes.

**Work surface above Z zero.** How high the surface you print on sits above the printer's own zero, when you print on a board, canvas, or slab. Every height in the file is raised by this amount.

**Squish.** How much the coil is flattened as it's laid. The Layers readout shows it for your current nozzle and heights.

**Calibrated.** The nozzle rides at layer height and steps up precisely each pass. The default mode.

**Drape.** The nozzle rides high above the work and the coil falls onto the canvas. The open lacework technique.

**Stroke.** One continuous run of clay without lifting. Clayline joins your lines into as few strokes as it can.

**Travel.** A move between one stroke and the next, where the nozzle lifts and crosses. No clay flows on it, except in Mesh Mode with **Keep clay flowing on crossings** on. Fewer is better: every travel is a place where the thread breaks.

**Join, weld.** Where two line ends close together are treated as the same point, so a slightly rough hand-drawn corner still prints as one stroke.

**Draw touching rings in one stroke.** Where closed rings touch, the stroke hops across the touching point and keeps flowing. A grid of tangent rings prints as one continuous stroke with no travels.

**Side-by-side join.** How deeply two coils that run next to each other press into one another, as a percentage of the coil width. 20% of a 5 mm coil is 1 mm.

**Clay flow.** A multiplier on how much clay is pushed per millimetre of line. Above 1.00 lays a fatter coil, below it a leaner one.

**Start charge.** The push of clay the printer makes over the centre of the bed before printing, so the barrel is under pressure when the first line starts. Measured in the printer's own units, called E.

**Lead-in ring.** A loop of clay laid on the bed around the piece before its first line and run straight into it, so the clay is flowing at full pressure when the piece starts. Chosen under **Start** (a new job in Mesh Mode starts with it) and laid only where the piece starts on its outside edge; the start charge is then pushed where the ring begins instead of over the bed centre.

**E.** The printer's unit for how far the extruder has pushed. The PotterBot's normal start charge is 3000 E.

**Print file, G-code.** The text file the printer reads: one line per move. Clayline writes it, you take it to the machine.

**SVG.** The file type for drawings from apps such as Illustrator, Inkscape, or Affinity Designer. Clayline prints the lines in it, and makes lines from its filled shapes and text.

**Mesh, 3D model.** The surface of a solid form. Make one in **Shape Maker** or open an STL, OBJ, PLY or 3MF. Mesh Mode cuts it into rings.

**Shape Maker.** The form editor inside Mesh Mode. Combine a footprint with a wall profile, then drag the profile points to reshape the vessel.

**Ring.** One horizontal slice of the model's wall. Each ring becomes one layer of coil.

**Seam.** The point on a ring where a layer starts. Chained keeps starts near each other; Scatter spreads them out; Pinned holds them in one place.

**Vase mode.** The wall climbs in one continuous coil with no layer seams at all.

**Depth (amplitude).** How far a weave or image moves the wall in and out from the original form.

**Spacing (wavelength).** The distance from one wave crest to the next.

**Base layer shift.** How far a wave advances from one layer to the next. Zero aligns crests into ribs. Half a cycle staggers them.

**Twist.** In Shape Maker, the angle through which the footprint turns from base to rim.

**Wave skew.** Changes which part of the wave is narrower. Zero keeps the original curve.

**Relief.** A sculpture that stands out from a flat back, made to hang on a wall. In Tessellations, the form Clayline cuts into tiles.

**Cleat.** A wooden rail fixed level to the wall, its top edge cut at 45°. A cleat tile has a groove along its back that hooks over it, and one rail carries a whole row of tiles.

**Shrinkage.** How much your clay shrinks from wet to fired, as a percentage. Tessellations prints every tile that much larger, so the fired wall comes out at the size you asked for.

**Before you print.** The inspection panel on the right. Print time, clay volume, wet weight, strokes, travels, and everything worth a look, grouped by cause.
