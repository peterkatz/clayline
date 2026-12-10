# Draw in Clay

From a line drawing to a printed tile or open lacework. This is the mode Clayline opens in.

![Draw in Clay after slicing the gallery's Petal flower: the workflow on the left, the plan in the middle, Before you print on the right](images/petal-flower-sliced.png)

<div class="cl-pair" markdown>

<figure markdown>

![The Petal flower tile fresh off the printer: a rosette inside a border of rings](images/prints/rosette-tile-greenware.jpg)

<figcaption>That drawing fresh off the printer: Petal flower, from the gallery's Hand-Tile Tracings folder, built up in stacked passes.</figcaption>
</figure>

<figure markdown>

![The same drawing after glaze firing, a red rosette inside pale rings](images/prints/rosette-tile-glazed.jpg)

<figcaption>The same tile after glaze firing. Every line in the drawing became one coil of clay.</figcaption>
</figure>

</div>

## How Clayline reads a drawing

Every line you give Clayline becomes the centre of a coil of clay. That one idea decides how to draw:

- **Lines print as you drew them, and shapes become lines.** A filled shape, text or a traced logo gets lines made from what it shows when you add it, and you see them before anything prints. **Use original** on its pass puts your file back. To fill an area with coil, draw its outline and use **Fill** in Draw (below): Clayline lays the fill lines for you.
- **Line weight doesn't matter.** A hairline and a fat stroke print the same coil. The coil width comes from the nozzle, not the drawing.
- **Draw in millimetres, at real size.** The gallery tiles are 152.4 mm square. You can resize a design after loading it, but drawing at real size keeps you honest about what the nozzle can do.
- **Touching shapes join.** Where two lines meet, or two closed rings touch, Clayline prints straight through the joint as one stroke. Draw joins as real overlaps or gaps under about 0.8 mm. A gap of exactly 1 mm sits right on the edge of the join tolerance and may go either way.
- **Don't leave a loop floating.** A ring that touches nothing is a separate piece after firing.
- **Keep curves gentle.** A curve tighter than about twice the nozzle opening smears into a blob. Keep a few millimetres clear of the bed edge.

You can draw in any vector app and save as SVG, or draw straight onto the bed in Clayline.

### Drawing inside Clayline

Press **New drawing** under 02 Design, or **Start a drawing** in the empty preview. The bed becomes a drawing surface at coil width.

- Tap a point, then the next, for a straight line that keeps chaining. **Enter** or **Esc** ends the line; tap the first point to close a loop.
- Drag on empty bed to draw freehand. It settles into editable points when you let go.
- Pull any line and it bends into an arc under your cursor. Drag a point to move it; **Option-click** a line to add a point; **Delete** removes what's under the cursor.
- **Rings**, **Box**, and **Polygon** drag a shape onto the bed. **Shape & repeat** opens mirroring, repeats, and corner rounding.
- **Hold Space to move or resize a whole shape.** While you drag a ring, box, or polygon out, hold Space: the shape keeps the size it has and follows your cursor, so you can put it where you want it. Let Space go and you're sizing again, and the whole thing is still one step to undo. Hold Space over anything already on the bed and a frame appears around it with a grip at each corner. Drag inside the frame to move it, drag a corner to resize it. A ring stays a circle and a polygon stays even-sided however you pull; hold shift to keep a box or a line at its proportions. A bend you pulled into a line is still that bend afterwards. Space over empty bed drags the view, as it always has.
- **Fill** lays coil inside a closed area, the way a cup bottom is filled, so you don't have to draw every line yourself. Pick **Concentric** or **Straight rows** from the **Fill** button and click inside the area, or rest the pointer in it and press **F**: Concentric, then Straight rows, then empty. An area counts as closed whenever lines wall it in, including the pockets where a line crosses itself. If it isn't closed, Clayline says so and rings the open ends.
    - **Concentric** follows the area's own edge inward as one connected coil: a round area fills with rings, a triangle with nested triangles.
    - **Straight rows** lay back and forth as one coil where the shape allows. On stacked passes the rows cross, like a cup bottom.
    - While you draw, a filled area is only shaded: hatching for Straight rows, nested outlines for Concentric. The real coil appears when you slice.
    - Move or reshape the lines around a fill and it follows. If you open a gap, the fill waits with a dashed ring and doesn't print until the gap is closed again.
    - **Delete** over a filled area, or **Clear** from the Fill button, takes the fill out. A fill prints just before the lines of its pass and runs straight into them when they start close by; otherwise the nozzle lifts once.
- **Reference** places a photo under the drawing to trace. Drag it to move, a corner to resize, the handle above to turn it. It never prints.

Nothing plans while you draw. Press **Done**, then **Slice job**.

## The workflow, top to bottom

### 01 Printer

Choose your printer. **Clay flow** scales how much clay is pushed per millimetre: above 1.00 lays a fatter coil, below it a leaner one. **Start charge** is the push of clay the printer makes over the bed centre before the first line. Leave it blank for the printer's normal amount, type a smaller number, or type 0 to skip it. **Start** chooses how the print begins: from that pile, or with a lead-in ring laid round the piece first. See [Printing](printing.md) for how these work together at the start of a print.

### 02 Design

Drop one or more SVG files on the box, or click it to choose them. Each file becomes one pass, in the order you add them. The line under the box tells you the file's size and that its placement lives in Passes.

A file with filled shapes, text or a placed picture gets lines made from what it shows. The middle of the window shows them over a faded copy of your drawing before anything prints. If there is something to know, such as small gaps filling in, its row in Passes says so and offers the next step. **Use original** puts your file back, and your file on disk is never changed.

**Browse the gallery** opens the example drawings that come with Clayline: 98 tiles sorted into folders by tradition, from Celtic knots and Japanese waves to Victorian ornament and a small zoo. They're the quickest way to see what the printer does with different kinds of line before you draw your own, and every one of them is yours to resize, repeat, and print. **File → Open from Gallery…** goes to the same place.

<figure class="cl-photo" markdown>

![A wall piece in the shape of a flag, made of dozens of small glazed tiles with rosette, star and lattice drawings](images/prints/tile-flag.jpg)

<figcaption>Dozens of small tiles, each printed from its own drawing, glazed and set into one wall piece.</figcaption>
</figure>

Until you've opened a drawing from a folder of your own, choosing files starts in the gallery too. After that it starts in your own folder, wherever you last opened a drawing, and the gallery button always takes you back.

### 03 Passes

Each row is one pass through a design, and each pass prints once. Pass 1 is the bottom tier; every row after it builds upward.

Each row holds the design's name and **Passes**, which sets how many times the design prints, one pass on top of the other, which is how a flat drawing becomes a tile with height: type 60 for 60 tiers. A job prints up to 100 passes. **Repeat pass** adds the same design as a row of its own just above, to move or turn separately. **Edit drawing** opens it on the bed, and **Save SVG…** writes that one pass back out as a drawing file. Drag the grip at the left of a row, or use the arrows, to change the print order: earlier rows print first.

Passes are always tiers. Even when two rows hold different designs, the second prints one layer height above the first, so a job with three rows finishes three layers tall. To print two separate tiles, slice them as two jobs.

Once designs are loaded, a **Bed map** shows where every pass sits on the printer bed and whether it fits, checked live before you slice. Click a shape, or its row, and a box under the map sizes and places it: drag the shape to move it, the circle to turn it, the square to resize, or type the numbers.

| Setting | What it does |
|---|---|
| **Width**, **Height** | The shape's size. Type one and the other follows, so it keeps its proportions. A single straight line has just **Size**. |
| **Left/right**, **Front/back** | How far the shape sits from the middle of the bed. Above 0 is to the right, or toward the back. |
| **Turn** | How far the shape is turned, in degrees. |
| **Re-center** | Puts the shape back on the middle of the bed. |
 **Pause between passes** adds a timed pause after every pass except the last, for a look or a canvas change.

![The Petal flower loaded and placed, before slicing](images/petal-flower-loaded.png)

### 04 Layers

This section sets the physical coil and how each pass rises from the bed.

| Setting | What it does |
|---|---|
| **Nozzle opening** | The nozzle you actually fitted. The sizes listed come from the chosen printer. The coil width follows it. |
| **Layer height** | How far the nozzle rises each pass. Starts at 30% of the nozzle (a 5 mm nozzle gives 1.5 mm) and follows the nozzle until you type your own value. Click **AUTO** to follow again. |
| **Calibrated / Drape** | Calibrated: the nozzle rides at layer height and steps up precisely each pass. Drape: the nozzle rides high above the work and the coil falls onto the canvas. |
| **Work surface above Z zero** | How high the surface you print on sits above the printer's own zero, if you print on a board, canvas, or slab. Added to every height in the file. 0 means printing straight on the bed. |
| **First layer height** | The nozzle height for the very first pass only, which sets how hard the first coil is pressed onto the bed. Never changes the spacing of later passes. |
| **Nozzle height above canvas** | Drape mode only. How high the nozzle rides above the canvas while the coil falls. The verified setup uses 20 mm. |
| **Raise nozzle each pass** | Drape mode only. How much the nozzle rises after each pass. 0 keeps it fixed while the stack grows up toward it. |

<figure class="cl-photo" markdown>

![The gallery's Endless knot printed in Drape: loose round coils crossing as open lacework](images/prints/endless-knot-draped.jpg)

<figcaption>Drape, on the gallery's Endless knot: the coil fell from a raised nozzle and kept its round section, crossing itself in open loops.</figcaption>
</figure>

The readout under these settings tells you what your numbers mean in clay: how much clay goes into each millimetre of line, how much the coil is squashed, how far apart side-by-side lines sit, and how much free coil there is before it squashes. Its last line is a verdict on the squash:

- **Welds solidly.** The passes will bond.
- **Lightly pressed.** Fine for open work, weak for stacked relief.
- **Barely pressed.** Passes will peel apart as they dry. Lower the layer height, or measure the coil: a real coil is wider than its nozzle.
- **Pressed very hard.** The nozzle may plough through what it just laid. Raise the layer height.

Watch this line whenever you change the nozzle, the layer height, or the coil width.

Three switches shape how passes build on each other:

- **Alternate direction each pass** runs every other pass backwards, so any lopsidedness in the flow doesn't pile up on one side. It turns on by itself when you add a second pass.
- **Seamless spiral** climbs continuously around each closed loop instead of stepping up pass by pass, so a tall form has no seam where layers meet. Needs Calibrated mode and every stroke closed into a loop, and no filled areas.
- **Settle into valleys** lets the nozzle sink where the design crosses open gaps in earlier passes, laying clay on what is really there instead of bridging air. It only sinks where the nozzle fits.

Under **Advanced**, **Measured coil width** is where a calibration result goes: if a laid test line comes out wider or narrower than the nozzle, choose Measured and enter the real width.

### 05 Path

How closely the path follows the drawing and joins its lines.

| Setting | What it does |
|---|---|
| **Follow curves within** | How closely curves are traced, in millimetres. Under a clay coil anything finer than 0.1 mm is invisible; coarser values make lighter files. |
| **Join ends that nearly touch** | Line ends within this distance count as the same point, so slightly rough hand-drawn corners still join into one stroke. Starts at 0.25 mm. |
| **Side-by-side join** | How deeply two coils that run next to each other press into one another, as a percentage of the coil width. 20% of a 5 mm coil is 1 mm. |
| **Draw touching rings in one stroke** | Where closed rings touch, the stroke hops across the touching point and keeps flowing. A grid of tangent rings prints as one stroke with no travels. |
| **Protect the thread** | Adds extra clay where the thread starts, finishes, crosses clay, or bridges a gap, by slowing the nozzle there so the extruder keeps its normal pace. Off, +50%, or +100%. |

### 06 Character

A gentle hand-made rhythm, off by default. **Hand ripple · flow** pulses how much clay flows so the coil swells and thins like a hand-rolled one. **Hand ripple · height** waves the nozzle height for a hand-made surface. **Ripple length** sets how long each wave is.

### Slice job

Builds the toolpath, checks it, and draws both previews. Nothing prints from here. The button tells you which mode and how many passes it's about to build.

### Saving your project

**Save project…** under 02 Design, or **File → Save Project…** (Command-S), writes the whole job to one file: every pass, the drawing inside it, any photo you placed to trace, and every setting from the nozzle to the hand ripple in the line. **Open project…**, or **File → Open Project…** (Shift-Command-O), brings it all back as you left it, on this Mac or another. If the job was sliced when you saved it, Clayline slices it again so the preview is waiting for you. **File → Open Recent** lists the ten newest projects you opened or saved, and models, drawings and print files you opened; choose one to open it again. Once there are more than ten, **Show All Recent Files…**, just above Clear Menu, lists every file Clayline remembers, with a search. Clear Menu asks first when it would forget more than ten. You can also drop a saved project on the box under 02 Design.

A print file is not a project. It holds the finished path for the machine, not the drawings you would go on editing, so keep the project beside it. **File → Export G-code…** (Shift-Command-E) is the one that writes a print file. **File → Export Mesh…** writes the sliced coils themselves as an OBJ, the same object the slice window shows, for a render or another program; it is not a print file either.

## Reading the result

![The 3D toolpath of the Petal flower after slicing, with the scrubber below it](images/petal-flower-3d.png)

**2D plan** shows the bed from above with every pass laid out. **3D toolpath** shows every printed move at its real height; drag to orbit, scroll to zoom. The **Draw / Sliced** switch flips between your editable drawing and the checked path from the last slice.

The **scrubber** under the preview walks through the print move by move. Press play to animate the nozzle, drag the handle to jump anywhere, or use the arrow keys: one move at a time, Shift-arrow for one stroke, Page Up and Page Down for one pass. The readout above it always tells you the move number, where the nozzle is, whether clay is flowing, which pass and which file that move came from. The numbered chips isolate a single pass, which matters in drape mode where every pass shares one nominal height.

**Before you print**, on the right, is the inspection. Passes, strokes, travels, print time, clay volume, wet weight, and the finished height. **Construction** counts how lines meet: fuse points are the welds that hold a tile together while it dries; laps are where lines run over each other. Trust Construction; question **Warnings**. Anything worth a look is listed there, grouped by cause, and **Show me** jumps the preview to the spot. A design in this guide's screenshots, for example, has two lines running closer than the coil can separate.

**Download G-code** saves the checked file. The line under it confirms the file passed Clayline's check and names it, so you can tell files apart later.

### Warnings you may see

| Warning | What it means |
|---|---|
| **A shape was skipped** | This shape has no line of its own, so it was left out. |
| **No physical size in the file** | The drawing declared no units, so one drawing unit was taken as one millimetre. Check the size in Passes. |
| **Lines run too close together** | Two separate lines sit closer than about 60% of the coil width and will smear into one. Space them out or let them touch fully. |
| **Curve too tight for the nozzle** | A bend sharper than the nozzle can follow cleanly. **Round this corner** in the drawing tools fixes it in one click. |
| **A line ends in the open** | A free coil end cracks while drying. Close the loop or anchor the end on another line. |
| **Line crosses over another** | The clay stacks double height there, and in Calibrated mode the nozzle can strike it on a later pass. In Drape mode the coil simply drapes over, and this is only noted. |
| **Outside the printable area** | Part of the job falls off the bed. The Bed map shows where. |
| **Line above open space** | A line sits over a gap in the tier below it. Settle into valleys can help. |
| **A fill is waiting** | The area this fill was set in isn't closed any more, so it was left out. Close the gap and it comes back. |
| **Area too narrow to fill** | There isn't room for a fill coil inside the line. It prints empty. |
| **An area prints empty** | The fill couldn't be laid without running outside its area or over coil already laid. Try the other pattern, or split the area with a line. |
| **A fill was too short to print** / **A fill will print thin** | A very small area gives a coil too short for the printer to get going. Make the area bigger or leave it empty. |

### Opening panels and typing slider values

Click a numbered section header to open or close its accordion; several can stay open together. Closing a section keeps its settings. The number beside a slider is editable: Enter or leaving the field applies it, Escape cancels, and an invalid value leaves the last valid setting in place. This includes drawing Smooth and reference Fade. The preview scrubber accepts exact one-based From and To move numbers.
