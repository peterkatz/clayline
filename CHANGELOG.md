# Changelog

What changed in each release of Clayline, newest first. Dates are release dates.

## 0.34.0 — 2026-12-17

### Space horizontal bands up a pot

In **Mesh Mode → Edit Weaves…**, select a rotated weave and turn on **Horizontal bands** below **Vary spacing**. Set **Band spacing** to move the rings farther apart or closer together. They stay level, and the other weaves keep their settings.

Try **14 mm** with **Vary spacing → Gradual** at **3×**. The gaps grow from about 7 mm at the first active layer to 21 mm at the last. Choose **Off** under **Vary spacing** for even gaps.

Turn off **Horizontal bands** to bring back the weave’s original spacing, layer shift, curves and rotation. Projects saved with bands turned on require Clayline 0.34.0 or later.

## 0.33.0 — 2026-12-17

### Shape the foot and rim by hand

In **Mesh Mode → Shape Maker**, click **Customize…** beside **Foot** or **Rim** to work on the outline you already have. Drag dots to reshape it and pull the green squares to bend the curves. Watch the pot change as you work.

Try a triangular rim. Choose **Top** and pull the middle of one side inward a little. With **Repeat on all 3 sides** checked, all three sides curve together and the corners stay put. Uncheck it to shape one side at a time.

Choose **Apply**, then **Done**, and save the project. **Customize…** reopens your points and handles. Earlier versions can open the mesh, but editing a custom outline requires Clayline 0.33.0 or later.

## 0.32.0 — 2026-12-16

### Return to the turntable after slicing

Choose **Rotate & resize** in Mesh Mode to bring back the turntable and height gauge. If you’re just looking, **Back to print path** or **Esc** takes you back to the same point in the preview. After changing the piece, choose **Slice form** again.

### Review unsaved projects before closing

When you close the window or quit, the Mac app asks about unsaved work in each mode. You can save one project, discard another or cancel to keep working. An unfinished Shape Maker draft gets its own check.

### Faster previews and smoother floors

Mesh Mode shows changes to the surface sooner while Clayline finishes checking the full path. More vessel bottoms now fit a smooth spiral without a row of little steps from the wall toward the centre.

**Re-slice older projects and export fresh G-code** to get the new floor path. Existing print files stay the same.

### Work with the open project from Terminal

The Mac app includes a `studio` command for you or a coding agent. Inspect the current piece, change settings, slice, check individual moves and save a project copy. Any process running as your Mac user with access to the local socket can read and edit your projects. Native file and confirmation dialogs still need your input.

## 0.31.0 — 2026-12-16

### Turn a piece on the bed

Click a form in **Mesh Mode** to see a turntable at its foot. Drag the angle left or right to turn the piece. Choose **Tilt X** or **Tilt Y** and drag up or down to tip it. Only the dial you’re using appears. Drag the clay itself to slide the piece across the bed.

Drag the **height** beside the form to resize it in proportion. If you already typed a height, the gauge starts there and keeps that setting up to date in millimetres or inches.

Use the arrow keys on either handle for small adjustments. Hold **Shift** during a turn to snap to 15° steps. Press **Esc** to cancel a drag or **Undo** to take it back after release.

## 0.30.0 — 2026-12-16

### Start with a star and finish with a circle

In **Mesh Mode → Shape Maker**, choose a **Foot** and a **Rim**. Try a star at the base and a circle or triangle at the opening. Set **Start** and **End** to choose where the change happens. The five outlines show how the pot changes as it rises. Turn **Match foot** back on to use one outline throughout.

### Shape a longer curve

Click a dot on the wall and drag a green square to turn or lengthen the curve. **Linked** keeps the two sides smooth. Hold **Option** while dragging to adjust just one side, or choose **Auto curve** to start over at that dot.

Press **Delete** to remove the selected dot. Delete the top dot to shorten the pot to the next one down. The base and the last top dot stay in place. **Undo** brings back the dot and its handles.

### Choose a darker studio

Choose **Clayline → Settings… → Appearance** for **Light**, **Dark** or **System**. In the browser, use the half-filled circle beside the units. You can also quit the Mac app with **Command-Q** while Shape Maker is open. If you have unsaved changes, choose **Keep Editing** to finish and save them first.

## 0.29.0 — 2026-12-15

### Move several shapes together

In **Draw in Clay**, choose **Move** or press **V**. Shift-click shapes or drag a box around them. Drag inside the frame to move everything you selected, a corner to resize, a side to stretch or the round handle to rotate. The panel on the right lets you enter exact dimensions and flip the selection.

### Cut a single segment

Choose **Lines** and click between two points. The highlight shows what **Delete** will remove. You can also right-click or Control-click to choose a segment, point, line or shape. **Undo** brings it back, even if it was the last line on the bed. The Mac app blocks accidental reloads while you work.

### Keep the original SVG

Use **Place** to position a whole design. **Done** checks how it fits on the bed. **Edit drawing** takes you back to your tools. **Save SVG As…** suggests a new filename for your edits. Choose **Save project** to keep all the designs, reference photos and print settings together.

## 0.28.1 — 2026-12-14

### Keep the wall size when you change shrinkage

In **Tessellations**, enter your clay’s shrinkage and keep working. If the wet tiles would be too long for the bed or too tall for the printer, Clayline adds rows or columns to fit. The finished wall stays the size you chose, and the preview stays visible while the layout updates.

**Wall details** shows what changed. **Undo** takes the setting and the tile count back together. Saved walls still open with the layout you saved.

## 0.28.0 — 2026-12-14

### Close the gap above the base

In **Vase mode**, Clayline now finishes a level loop before the spiral climbs. Flow increases gradually over the first rising turn. With zero bottom layers, the centre stays open. Clayline checks the loop before export and also eases deep weaves around tight bends.

If you saved G-code for a vase with a gap above the base, reopen the project and **export fresh G-code**. Files you already saved keep the old path.

### Turn the whole weave

Try **Sway** in **Edit Weaves…**, choose **Unwrapped** and set **Rotate pattern** to **90°**. The bends turn with the ridges. On a tiled wall, **Across wall** turns the design about the centre of the wall. Older designs keep their original rotation until you change the angle.

**Spacing** now reaches across the wall or around the widest part of a vessel. On a wall, **Keep ridge angle** lets you spread diagonal ridges apart without changing their slant.

### See the latest shape and wall

- **Edit Images…** and **Edit Weaves…** slice the current shape automatically when needed. **Shade by flow** keeps the usual clay finish when flow is even.
- Change the tile layout under **Tiles**. On walls with **Smooth** sizing, the preview updates as you edit the surface. **Along the wall** lines up skips and fades across angled tiles.
- In **Wall details**, see which tiles fit a level cleat and which need separate support. If a smaller rail would fit more tiles, you can compare the counts before changing hardware.

## 0.27.2 — 2026-12-14

### Give a vase a bottom

New hollow vessels in **Shape Maker** start with three bottom layers. For an open base, switch off **Add a bottom**. Choose **Bottom** to look underneath. You can change the layer count in **Mesh Mode → Inside and floor**. Saved vessels keep the count you chose, including zero.

### See where the clay goes

**Shade by flow** now uses dark brown for less clay, orange in the middle and pale cream for more. The scale shows the combined effect of your weaves and images. While Clayline recalculates, the last set of colors stays visible.

### Wrap a larger image around a pot

The **Pattern size** slider used to stop at 160 mm. Slice the form and you can now drag the slider far enough to wrap one copy around its widest point. In Tessellations, the sliders reach across the full width and height of the printed wall. You can also type a larger size.

## 0.27.1 — 2026-12-14

### Fit the rail to the edges

- A curved edge can trim the end of a hook while leaving room for the rail. Clayline now keeps the groove where the rail fits, lines it up with its neighbors and shows the cut in the 3D back view.
- Choose **Show tiles** to find pieces that need extra support. Select one to see whether it has a short hook or no groove. When a different row count fits the rail, you can apply it directly from the warning.
- New blank walls start at **914.4 × 609.6 mm** (36 × 24 inches). Saved wall dimensions stay as you set them.

### See the change in tile size

- **Tiles → Size variation → Smooth** now checks a range of tile sizes against the outline and coil width. Drag a dot or its dashed circle to see the grid move inside the outline. Release to see the final cuts and tile count.
- Older walls keep their original sizing. Click **Auto** beside **Target minimum** to fit them again, or type your own width.

### Start with your own work

- Mesh Mode opens with the tools for creating or importing a form. **Sway** stays in the Weaves editor with the other starting points.
- Switching between a wall and a form preserves each one's fade settings.

## 0.27.0 — 2026-12-13

### Start with a shape

Open **Mesh Mode → Shape Maker** to make a form from scratch. Try a star footprint with a vase wall, drag the profile points and turn the rim. A cone starts open. Choose **Closed top** for a point. Clayline shows where the final coil closes the tip. Reopen the form from a saved project to reshape it with its surface artwork in place.

### Edit the surface in one window

- **Edit Weaves** and **Edit Images** each keep the preview, layer list, clay flow and skip settings together. The sidebar summarizes your choices. Save the project to keep them with the form.
- **Shade by flow** shows higher flow in lighter clay and lower flow in darker clay. The scale shows the combined effect of all active layers.
- **Pattern off** accepts zero. The pattern runs continuously between any plain layers you set at the start and end.
- **Wave skew** narrows the middle or the ends of each repeat. Try **Vary spacing**, **Vary depth** and **Curve the ridges** with the new Square, Scallop, Steps and Double waves.
- Use **Frame piece** for a close view of your work. On Mac you can adjust navigation in Settings.

### Work across a wall or on one tile

- Tessellations groups the controls under **Wall**, **Tiles**, **Surface** and **Print**. New walls start with a clean surface. **Copy surface from Mesh Mode** brings over a design when you choose it.
- Lay artwork **Across wall** or **Repeat per tile**. To change one tile, select it in 3D, choose **Open in Mesh Mode**, edit its weaves or images, then choose **Back to the wall**.
- Later wall edits take precedence for each setting you change. Changing a weave’s depth across the wall updates that depth on every tile while keeping a picture you added to just one tile.
- Saved walls keep their artwork placement when opened from any mode. Plain tiles can use Supports.
- The 3D preview clips the backs of cut tiles to the outline. Where a cleat groove ends at a curved edge, Clayline now measures the space for artwork on the tile’s face without counting the sloping side.

## 0.26.0 — 2026-12-10

### Mesh Mode and Tessellations
- Four new wave shapes: Square, Scallop, Steps and Double. Noise leaves a
  noisy wave you already have alone; New noise deals another.
- Sharpness turns a wave from a flowing curve into straight lines with
  corners, and the corners print as corners. Square, Scallop and Steps
  arrive sharp.
- Lean tips each crest forward or back, like a breaking wave, keeping its
  height and its number of waves.
- Changing waves, a fold under Rotate, makes the waves change as they go.
  Stretch makes them grow or shrink along each coil. Swell makes them
  deeper and shallower, up the pot or round each layer, never deeper than
  Amplitude. Twirl changes Twist from the bottom of the pot to the top, so
  the ridges curl or sway.
- Each weave has its own of all of these, and a project or print file that
  uses any of them opens only in this version or newer.

## 0.25.4 — 2026-12-10

### Tessellations
- Skip layers and fades can run along the whole wall. Each Weave and Image
  with Skip layers or a fade on now asks how to count them. On each tile
  starts the bands again on every tile, as before. Along the wall runs them
  on from tile to tile: upright stripes on tiles that print standing on a
  side, such as hexagons, and level bands on tiles standing on their bottom.
- Patterns meet where tiles meet. Tiles standing on their right edge laid
  Twist one layer off in their print files, so the pattern could shift a
  few millimetres where they met the tiles beside them. Every tile's print
  file now matches the wall you see.
- Twist and Wavelength say what they do on a wall. On a wall, Twist sets
  how far apart the ridges lie: the layer height divided by Twist.
  Wavelength then tilts them.
- The wall in 3D shows a steep Twist smoothly on a big wall, instead of as
  a false slant.
- A 3D mouse moves the wall's 3D view, as it does in Mesh Mode.

## 0.25.3 — 2026-12-10

### Tessellations
- The wall in 3D shows each piece as its own shape where the wall's outline
  joins two tiles into one, such as two hexagons' tops where an oval cuts
  across them. These pieces showed as flat slabs reaching past the outline,
  with stepped edges. Your tiles and their print files were always right.

## 0.25.2 — 2026-12-10

### Tessellations
- Save project… keeps a whole wall in one file: the relief, the wall and its
  tiles, its openings and the tiles left out, its Weaves and Images, what is
  inside each tile and the test bar's figures. ⌘S saves it too, and Open
  project… opens it as you left it. The folder of tiles gets a copy, so the
  folder alone is enough to make a cracked tile again.
- Openings go right through the wall, for a switch, a socket, a mirror or a
  window, or many of them for a screen. Make them in the Outline view on any
  outline. Each keeps its place after firing, measured from the wall's bottom
  left, so it stays over the socket when you change the wall's size.
- Leave this tile out, on a tile's card, or Delete, leaves a gap where the
  tile is, for a screen or a tile you will make by hand. It gets no file and
  no clay, and no other tile is renumbered.
- Each Weave and each Image is laid Across the wall, or The same on every
  tile: nudged a little so whole tiles of one size come out alike and share
  one print file, still meeting at the joints. One wall can mix the two.
- A tile opened in Mesh Mode keeps changes made to its Weaves and Images
  there for that tile alone. The rest of the wall stays as it was.
- In steps and Smoothly work inside an outline and round openings, and
  Smoothly works on every shape. Dot, Ring, Box and Polygon above the wall
  make more places for the biggest tiles.
- Clay shrinkage: every tile prints that much larger, so the fired wall comes
  out at the size you typed. Save test bar… saves a bar to print and fire
  with your clay; type its sizes off the printer and after its last firing,
  and Clayline sets the shrinkage from them.
- Alternate the edge it stands on: every other tile, or every other row,
  stands a quarter turn round, so its coil lines run the other way. It works
  on rectangles and level bricks with a flat or one-line tile.
- Stands out at most presses the wall's Weaves and Images in so no tile's
  face stands further out than the number you type.
- Each tile's card says about how much wet clay it takes and how long it
  prints, and the sheet saved with the tiles lists them, with a box to tick
  for each tile printed.
- Zoom in on the Wall view and it shows every layer as it prints, so you can
  see which layers Skip layers or a fade leaves plain.
- Undo and Redo step back through everything you change on the wall. The
  round arrow, Reset, puts the wall and its Weaves and Images back to where
  they start, and Undo brings them back.

### Everywhere
- File → Open Recent remembers every file you open or save, with no limit.
  The menu shows the newest ten, and Show All Recent Files… opens a window
  with all of them, newest first, and a search by name or folder. Clear Menu
  asks first when it would forget more than ten.

## 0.24.0 — 2026-12-08

### Tessellations
- Tile sizes: Smoothly. Beside All the same and In steps, choose Smoothly
  and click the wall where the biggest tiles go. Each tile is a little
  smaller than the one nearer the dot, and each prints standing on one of its
  own straight edges at its own angle. Smallest tile sets how small they get.
  With a cleat or ledge, the tiles that stand upright with room for the
  groove hang, each on a short rail of its own; the rest are flat, and the
  line under the tile design says why.
- Level bricks come in steps: a brick further from the point splits into two
  rows of smaller bricks that keep the bond.
- Type the point: Point across, Point up and Ring place the biggest tiles
  without dragging. Click the dot and the arrow keys nudge it; Delete takes
  it away.
- Tiles whose clay may sag or drip as they print are shown in red on the
  wall and in 3D, and picking one says what brings it back.
- Outline: cut the whole wall to an oval, the sculpture's own outline, or a
  line you draw in the new Outline view beside Wall and 3D. Start a drawn
  line from an oval, from the sculpture, or from an SVG shape. Pieces too
  small to print, or with no side to stand on, are joined to the tile beside
  them or left out, and the wall says which and why.
- Weaves have Rotate: it turns the whole weave on the wall, and a dashed line
  on the wall shows which way the ridges run. Twist is unchanged.

### Mesh Mode
- Weaves have Rotate on a pot too: it turns the ridges round the pot, so at
  90 they lie level. The seam still closes.

## 0.23.1 — 2026-12-07

### Tessellations
- A cleat on a thin rail keeps its hook. When the rail is thinner than the
  sloped hook can sit on, the hook's top is square and rests on the rail's top
  edge, and the line under the rail boxes says so. No rail is too thin for a
  cleat or a ledge any more.

### Mesh Mode
- A wall tile with deep Weaves or Images stays on the bed: the clay is centred
  on it, with room for the start ring all round.
- A print that would leave the bed says which edge, by how much, and what to do.
- The closed Printer panel shows the layer height rounded.

## 0.23.0 — 2026-12-07

### Tessellations
- Tile sizes: choose In steps and click the wall where the biggest tiles go.
  Tiles further out split into four smaller ones, and four again. Drag the
  dot to move the biggest tiles and the ring to set where the smallest start.
  Sizes starts at the most whose smallest tiles still print. On a cleat or
  ledge wall each tile hangs on a short rail of its own; tiles too short for
  the rail have flat backs, and the line under the tile design says so.
- Hexagons, fish scales and wide diamonds take a cleat or a ledge. Wide
  diamonds are the blunt diamond turned on its side; with a hanger, their
  flat starts as long as the groove needs.
- The one-line tile works on every shape.
- Cleats and ledges fit shorter tiles: the clay above and below the groove
  thins to one coil before the hanger is left off.
- The rail boxes are named as the rail sits on the wall (Out from the wall,
  Up the wall, Room around it), with a drawing, and they have no limits.
- Amplitude for Weaves and Images reaches as far as the tile's depth allows.
- Vase mode prints a wall tile with its Weaves and Images on its face, as one
  climbing line, in Mesh Mode and from Save all tiles.
- The 3D view draws the groove on hexagons and fish scales, and one-line tiles
  of every shape one coil thick.

## 0.22.0 — 2026-12-07

### Tessellations
- More tile shapes under Tile shape:
  - Triangles point up and down in turn, with their tips cut flat so each
    one stands to print. Flat at the points starts at the narrowest that
    prints; type a wider flat to change it.
  - Hexagons nest each row into the one below and print standing on an
    upright side.
  - Diamonds have their top and bottom points cut flat, and the wall's
    sides zigzag with the tiles.
  - Fish scales have a round bottom and a pointed top, each row nesting
    into the one below.
- Pieces cut at the wall's edges print like any other tile.
- The 3D view draws every shape by its own outline.
- For hexagons, diamonds and fish scales, Tile width and Tile height show
  the size of a whole tile.

## 0.21.0 — 2026-12-07

### Tessellations
- Bricks: choose Tile shape, then Bricks. Level bricks set every other row
  half a brick along. Leaning bricks slant their ends, 30 degrees to start.
- Every tile stays at least an inch shorter than the printer's bed.
- The 3D view shows each tile whole: its face, its sides and its back, with
  the cleat or ledge groove sitting on its wooden rail. Front, Side and Back
  buttons, and the view turns all the way round.
- Clay and time: a line above Save into says how much wet clay the whole
  wall takes and how long it prints. After saving, it gives the exact
  figures from the print files, and the tile sheet lists them.
- Vase mode now prints plain tiles, each one climbing in a single spiral.
- When a tile gets no print file, the line under Save all tiles says why.

## 0.20.0 — 2026-12-07

### Tessellations
- Printer settings sit at the top, the same as in the other modes.
- Opening a picture starts a blank wall in the picture's shape, with the
  picture laid on as an Image you can scale, skew, turn and fit to the wall.
- Choosing an Image turns it on.
- Type a tile size and the wall's size follows, or set the wall's size and
  the number of tiles and the tile size follows.
- Cleat, Ledge and Flat tiles. A hanger that doesn't fit the tiles no longer
  stops the wall: the tiles are made flat and a warning says why.
- Cleat size: the rail boxes say they size the cleat, with a line that says
  how tall and deep the tiles must be.
- Wall and 3D views: see the whole wall in the round.
- One-line tile (experimental): one bead thick, laid back and forth as one
  unbroken line, with brackets to wire off that hold it up while it prints.
- Prints standing on: choose which edge a tile stands on while it prints.

### Mesh Mode
- A single Image keeps its picture's shape.
- Walls that meet are worked out in about half the time.

### Draw
- A box under the bed map sets the selected shape's width, height,
  place and turn.

### Everywhere
- Printer is the first section in every mode.
- Plainer words on screen, and no more start-up text about security.

## 0.19.3 — 2026-12-06

### Mesh Mode: walls that meet print as one line
- Walls that run beside each other, touch or cross on a layer now print as
  one unbroken line, the way Draw prints the same drawing. A wheel's rim,
  flower and hub are one line on each layer, and each layer climbs straight
  on from where the layer below finished, so the whole wheel is one line
  with no lifts.
- Where the line has to go back over a stretch, it lays it twice at half the
  clay and twice the speed, so the same amount of clay goes down there.
- A wall modelled thinner than a coil, so that its outside and inside lie
  within half a coil of each other, prints as one line along its middle
  instead of two coils on top of each other.
- With supports on, walls still print one at a time.

## 0.19.2 — 2026-12-06

### Mesh Mode: walls drawn as separate pieces
- A form made of outlines pulled straight up with no top or bottom, each its
  own piece (a wheel's rim, hub and petals), now prints every wall. Before,
  the outer ring swallowed everything inside it and the form printed as a
  plain circle.
- Pieces that meet end to end print as one line.

### Images: 88 more patterns
- The image catalogue has 88 more patterns, numbered 101 to 188, so 189 in
  all.
- Among them are alligator and crocodile skins, fish such as carp, koi and
  tarpon, flowers and trees such as peony, magnolia, ginkgo and Japanese
  maple, and textures such as combed slip, leaded glass and folded stone.

## 0.19.1 — 2026-12-06

### Draw: type how many passes
- Each design has a Passes box beside Rotate. Type 60 and it prints 60
  times, one pass on top of the other, instead of pressing Repeat pass 59
  times.
- A job can now print up to 100 passes. It stopped at 32 before.

## 0.19.0 — 2026-12-06

### Tessellations: a relief sculpture becomes a wall of tiles
- A third mode beside Draw in Clay and Mesh Mode. Give it a relief
  sculpture, say how wide the wall is and how many tiles it is cut into, and
  it writes one file for every tile. Print them one at a time and hang them
  to make the relief at any size.
- The relief is a 3D model (STL, OBJ, PLY or 3MF) or a picture, where lighter
  is higher.
- Set the wall by its width, and the grid by a count of tiles across and up
  or by the size of one tile. The wall's size runs from the outer edge of the
  first tile to the outer edge of the last, with the gaps between tiles
  inside it. The sizes you type are fired sizes: enter your clay's shrinkage
  and each tile is drawn that much larger.
- Two tiles to choose from. The cleat tile has a groove along its back that
  hangs on a French cleat rail. The flat tile has a plain back for a magnet
  or a hanger.
- A tile prints standing on its edge, as one hollow loop of clay per layer,
  so the relief is drawn by the nozzle's own movement instead of stepped in
  layers. Where the relief climbs more steeply than clay can lean, it is
  eased into a slope. The picture of the wall shows it as it will print, and
  Clayline says how much of the surface was changed.
- Save all tiles writes every tile into the folder you choose, in a new
  folder of its own for each wall. Each file is named for its row and column
  (r01c01 is the bottom left), and with them come a picture of the wall and a
  sheet to print that maps the tiles and gives the height of each rail.
- With Print files on, each tile's print file is saved beside it, ready for
  the printer. It is the file Mesh Mode would make for that tile the way Mesh
  Mode is set now, so your clay flow, your start and your interior carry
  over. The printer, coil width and layer height are the wall's own.
- Pick a tile and choose Open in Mesh Mode to look at one on its own or to
  slice it another way. It arrives at the size it prints.
- Nothing made this way has been printed yet. Print one tile and fire it
  before you commit to a wall.

### Tessellations: blank reliefs, with Weaves and Images
- New blank relief starts a wall with no sculpture on it: a flat face at any
  size, cut into any grid of tiles. A wall 4 ft wide and 2 ft tall in ten
  squares by three is typed straight in.
- Turn Weaves and Images on for a wall and Mesh Mode's own two panels appear
  in Tessellations, with every setting they have there: up to three weaves
  and up to three Images, Twist, wave depth on the curves, Clay flow, Skip
  layers and the fades.
- It is one pattern over the whole wall, so ridges and pictures run on from
  tile to tile. An Image hangs upright, placed from the middle of the wall.
- Each tile is drawn deeper by as far as the pattern moves its face in, and
  the picture of the wall shows the pattern.
- Weaves and Images are in the print files. The OBJ and STL files hold the
  plain tile. A wall with them prints layer by layer and without supports.
- A sculpture takes Weaves and Images too: load it, then turn the switch on.

## 0.18.0 — 2026-12-04

### Images: twenty new patterns
- The image catalogue grows from 81 tiles to 101. The new ones are numbered
  81 to 100 and come after the paisleys in the image browser.
- Ten are all-over textures: Koi Scales, Hammered Copper, Dune Ripples,
  Cobbled Fans, Stockinette, Cane Webbing, Smocked Honeycomb, Tumbling
  Blocks, Feathered Slip and Brood Comb.
- Ten are motifs on a plain wall: Lily Pads, Monstera Shade, Sakura Drift,
  Wheat Ears, Sunflower Heads, Moon Jellies, Swallow Flight, Cintamani,
  Egg And Dart and Moon Phases.
- Each one repeats around the wall and up it without a seam, like the rest of
  the catalogue. Search a name or a number in the image browser to find one.
- Cobbled Fans has the smallest detail of the twenty. Give it a larger
  Pattern size, so that each stone spans several layers.

## 0.17.8 — 2026-12-04

### Mesh Mode: a new job starts with the lead-in ring
- Start is set to Lead-in ring when Clayline opens and when you reset Mesh
  Mode's settings, with 2 laps, 15 mm out from the piece. Pile at centre is
  one click away.
- A project you saved keeps the start it was saved with, so one saved with
  Pile at centre still opens with it. A print file brought back with Restore
  starts the way it was printed.
- Where the ring cannot be laid, as on a piece with one bottom layer or with
  supports on, the print starts from the pile and Clayline says so, as before.
- Draw in Clay still starts from the pile: there the ring is left out while
  Protect the thread is on, which it is for a new drawing.

## 0.17.7 — 2026-12-04

### Mesh Mode: the lead-in ring with 3 bottom layers on tumblers, vases and mugs
- 0.17.6 started cups on their rim with 3 bottom layers, but most tumblers,
  plain vases and mugs still started from the pile.
- Now the bottom layer on the bed starts at the wall, goes in on every other
  line and comes back out on the lines between, so the piece starts on its
  rim and the ring runs straight into it. This works on tumblers, plain vases
  and mugs, and with Alternate bottom direction on, as well as cups. The
  layers above are laid exactly as before.
- Where that bottom layer cannot be laid whole this way, it may leave a few
  tiny gaps where it turns back. The two layers above are laid whole over
  them.
- It still starts from the pile, and Clayline says so, with supports on, with
  one bottom layer, with two laid one at a time (on a mug, or with Alternate
  bottom direction on), with a bottom in several pieces, with a Fill overlap
  under 0.1, wherever that bottom layer still cannot be laid this way, and
  wherever the piece's first line does not start on its outside edge.

## 0.17.6 — 2026-12-03

### Mesh Mode: the lead-in ring works with 3 or more bottom layers
- With an odd number of bottom layers (3, 5 and so on) the floor on the bed
  used to start in its middle, so the lead-in ring had no outside edge to run
  into and the print started from the pile instead.
- Now, when you choose Lead-in ring, that bottom layer lays its wall first and
  then its floor, going in and coming back out between its own lines. The
  piece starts on its rim, and the ring runs straight into it.
- The layers above it, and the floor you see inside the pot, are laid exactly
  as before.
- It still starts from the pile, and Clayline says so, with supports on, with
  bottom layers that do not take turns (Alternate bottom direction on, for
  one), and wherever that floor cannot be laid this way without leaving gaps
  between its lines, as on most forms with a Fill overlap under 0.1. One
  bottom layer starts from the pile as before.

## 0.17.5 — 2026-12-03

### Images: Button Tuft with raised buttons
- The image catalogue has a second Button Tuft, **45B Button Tuft**, next to
  the original. Its padded diamonds are the same, but each button stands out
  from the wall as a round dome instead of pinching in.
- Search "45" in the image browser to see the two side by side.

### Images: your own picture keeps Repeat
- Uploading your own picture used to switch the Image to Place once every
  time. Now it stays on Repeat around or Place once, whichever it was set to,
  so a tile you made or edited repeats around the wall straight away. A new
  Image starts on Repeat around.

## 0.17.4 — 2026-12-03

### Mesh Mode: a cup's floor is one smooth spiral
- The floor used to be laid as rings, one inside the other, with a short step
  in from each ring to the next. All the steps fell in one line, and on a
  finished cup that line showed across the floor from the middle to the rim.
- Now the outermost ring goes once round beside the wall, and inside it the
  line turns gradually inward as it goes round, by the same spacing the
  rings had, until it reaches the middle. It never steps across, so there is
  no line.
- Next to the outermost ring the spiral eases in over its first two turns:
  they start a little closer than the usual spacing and widen to it, so the
  coils overlap more there. Those are the only uneven turns.
- Floors take a little more clay than before (about 2 to 3 percent on the
  cups tried, 4 to 5 percent on the vases) and a moment longer to
  work out.
- Near the middle the spiral stops as soon as the floor is covered, so a
  small or narrow floor gets no extra turn laid on top of clay already there.
  A round floor then finishes with one short move into the very middle, so
  the layers of the base still meet there.
- A floor with a hole in it, or one pinched into two lobes, is laid as rings
  as before. So is a floor with Fill overlap 0, where the coils only touch.
  A floor that goes in and comes back out to finish beside its own wall is
  also laid as before.
- Draw is unchanged.

## 0.17.3 — 2026-12-03

### Right-click a picture: copy it, open it in Preview, or save it
- In the Mesh image browser, and anywhere else Clayline shows a picture,
  **Copy Image** now copies the picture itself, so it pastes as a picture
  into any app that takes pictures.
- **Open Image in Preview** opens the picture in Preview, where you can look
  at it, mark it up or export it.
- **Download Image** saves the picture in your Downloads folder, named for
  it, and shows it in Finder.
- All three give the picture as the browser shows it, 256 pixels across.

## 0.17.0 — 2026-12-03

### Draw: lines drawn on top of each other print as one line
- Where two drawn lines run within half a coil of each other for three coil
  widths or more, Clayline lays them as one line, halfway between the two.
- The drawing is laid as one unbroken line that goes back over as few
  stretches as it can.
- A stretch it has to go back over is laid both times at half the clay and
  twice the speed, so it gets one coil in all. The clay never stops and the
  ram keeps its pace.
- In the sliced view those stretches are a lighter shade of their colour,
  and the summary says how many there are and how long.
- Two shapes that share an edge now print that edge once, with no extra clay
  and no lift.
- Drawings without such stretches print exactly as in 0.16.0.
- Twice the speed on those stretches has not been printed yet.

## 0.16.0 — 2026-12-02

### Clayline updates itself
- When a new version is out, Clayline says so, shows what it changes, and
  downloads and installs it when you choose **Install Update**. Before it
  closes to open again as the new version, it reminds you to save your
  project, because anything not saved is lost when it closes.
  **Clayline → Check for Updates…** looks right away.
- It looks for new versions only if you agree: the second time you open it,
  it asks.
- A copy opened from your Downloads folder, the Desktop or a disk image
  offers to put itself in your Applications folder. An older Clayline already
  there goes to the Trash, and so does the downloaded copy, so only one
  Clayline is left.
- **Clayline → What's New in Clayline** opens a page on the guide site with
  what every version changed.
- Coming from an earlier version, update by hand one last time: quit
  Clayline, open the new one from your Downloads folder and choose
  **Move to Applications**.
- Slicing and print files are exactly as in 0.15.5.

## 0.15.5 — 2026-12-01

### The mug's floor is one line in Vase mode too
- In Vase mode each bottom wall turn now stays level until the floor has been
  laid off it, then makes its whole climb over the rest of the lap. So the
  same mug prints its floor as one line, with no lifts, and supports build
  on it, at any number of bottom layers. Before, the nozzle lifted two or
  three times a layer there.
- With one bottom layer, in Vase mode as in Layered, the floor's last bead
  runs on to a wall that starts out at the tip of a thin handle stub.
- Jobs whose floor already joined its wall in one line come out exactly as
  before.

## 0.15.4 — 2026-12-01

### A mug's floor is one line again, and supports build on it
- A floor beside a handle's foot now goes in and comes back out like every
  other floor, and the foot gets its own ring. Each is laid where the wall
  reaches it, so the nozzle never lifts or crosses the bottom. Before, the
  floor started from the middle and the nozzle lifted and crossed the bottom
  to reach it, two or three times a layer.
- A Layered bottom that could not carry on from the wall below now steps up
  with the wall and lays its floor from there, so the print stays one line.
- A floor whose rings would end in a sliver at the middle packs them up to a
  tenth closer, so it can still go in and come back out instead of lifting.
- Where the first layer's wall starts at the tip of a sliver too thin for a
  floor ring, such as the end of a handle, the floor's last bead runs on out
  to it down the middle of the sliver instead of lifting.
- Supports now build on such a mug. If supports cannot be added because the
  nozzle lifts, the message now says on which layer.
- Jobs whose floor already joined its wall in one line come out exactly as
  before.

## 0.15.3 — 2026-12-01

### A mug with a handle slices
- A model file that holds the same clay twice, such as a handle left on top
  of the mug it was already joined to, or a handle made as its own piece and
  pushed into the wall, is now read as one piece. Before, the handle was laid
  twice, or the slice stopped.
- A floor that narrows to less than one coil, like a handle's foot joined to
  the base, now fills each part on its own: the foot first, then the floor.
  Before, the whole job stopped with "splits after a … inset".
- Jobs that sliced before come out exactly as before.

## 0.15.2 — 2026-11-30

### A curtain moved off the base's opening stays one flat curtain
- A curtain that has to move along the wall to clear the base's opening is
  now placed again, whole, that far round, as if you had set it there. Before,
  it was turned by the angle it moved on the first layer but moved the same
  distance along the wall on every layer. On a piece with a narrow foot those
  disagree: the curtain kinked where it left the base, and its first course
  above the base hung partly over nothing (on one piece, 3.4 mm with 81% of
  the coil over nothing).
- Jobs without supports, and curtains that did not need to move, are
  unchanged.

## 0.15.1 — 2026-11-30

### Supports stand within your numbers
- Curtains are no longer reported as falling short when they reach everything
  they were placed for. Since 0.14.5 Clayline measured them a little along the
  wall from where they stand, so most curtains read as short.
- A curtain that moves along the wall to clear the base's opening now answers
  for the place it stands. This happens for curtains spread **Along
  perimeter** as well as **Radial**, so the first curtain is no longer cut
  short or left out there with the base on.
- The base's rings are held to **Base allowable overhang**: every ring stands
  no further out past the base below than your number, so the base is widest
  at the bottom. Since 0.14.4 its outer ring stepped out with the wall and
  could lean far past the number, and on some pieces the base stopped after
  two layers.
- Each ring still takes a whole coil and sits between a floor's ring spacing
  and one coil from the next, so no ring is pushed into another, and the first
  ring is still a coil out from the wall.
- The base's outer ring runs the same way round on every layer, so the
  curtains standing on it stack one over another instead of shifting sideways.
- Only the half coil where the base leaves the wall and comes back to it is
  laid thin, not the whole way out to the first ring.
- A curtain **Thickness** set by hand is laid between a coil and a ring spacing
  and two coils. Thicker left the wall bare between the curtain's two sides.
- A print file with supports made in 0.15.0 or earlier still opens for its
  form and settings. Change any Supports setting and its supports are laid the
  new way.
- Jobs without supports are unchanged.

## 0.15.0 — 2026-11-30

### A lead-in ring, so the piece starts at full pressure
- Under Printer there is a new **Start** choice: **Pile at centre**, which is
  how every print has started until now, or **Lead-in ring**. The ring is a
  loop of clay laid on the bed around the piece, which then runs straight into
  the piece's first line without stopping, so the clay is already flowing at
  full pressure when the piece begins. It is there for the first lines that
  come out thin or broken while the barrel is still building pressure.
- With the ring, the start charge is pushed where the ring begins, outside the
  piece, and no longer over the middle of the bed.
- **Ring laps** sets how many times it goes round (two to start with) and
  **Ring distance** how far it stands from the outside of the first layer,
  measured from clay to clay (15 mm to start with).
- The ring is used only where the piece starts on its outside edge, so that it
  can run straight in. A piece that starts inside starts from the pile exactly
  as before, and Clayline says so: a floor that begins in its middle, or a wall
  with a support base round it. Nothing is laid on the way to such a start and
  the push never stops and starts again in front of it.
- In Draw in Clay the ring also needs **Protect the thread** set to Off. With
  it on, and for a draped thread, the print starts from the pile wherever the
  drawing starts.
- If the ring doesn't fit on the bed it is pulled in closer, then laid with
  fewer laps; if it still doesn't fit, the print starts from the pile and
  Clayline says so.
- It is in both Draw in Clay and Mesh Mode, shows in the preview, counts in the
  clay, weight and time, and is saved with a project and a print file.
- Nothing changes for a job that keeps **Pile at centre**.

## 0.14.6 — 2026-11-17

### A model with a hairline crack in its wall slices whole
- Where a model's wall is cut by a crack thinner than half your coil, Clayline
  now joins the two sides of it, as Cura does. Before, every layer above the
  crack came apart into loose pieces, so the print stopped after the first
  layer and Vase mode was not offered.
- Models with no such crack slice exactly as before.

## 0.14.5 — 2026-11-15

### Curtains no longer loop back onto themselves
- A curtain now leaves the line, goes out and round its end, and joins the line
  again a ring's width further along. Before, it came back to the exact spot it
  left, so its last bead was laid on top of its first.
- The short piece of line between where a curtain leaves and where it comes back
  is not laid again; the curtain's own two sides cover it.
- A curtain that would land in the gap the base leaves for its way back to the
  wall moves along the ring until it is clear, the same on every layer.

## 0.14.4 — 2026-11-15

### Supports no longer plough through their own clay
- The base's rings are laid side by side the way a floor's are, each one a full
  bead apart less your **Fill overlap**. Before, they were laid half a bead apart,
  so each ring was pushed through the one before it.
- The base's first ring now sits a whole bead out from the wall, so the wall is
  laid beside it rather than into it.
- The line that runs back from the edge of the base to the wall now passes the
  ends of the rings with room to spare, instead of cutting through them.
- A curtain's two sides are laid a ring's width apart, so the side coming back no
  longer rides on the side going out.
- A print file made with supports in 0.14.3 or earlier opens with its form and
  settings; slice it again to lay its supports this way.

## 0.14.3 — 2026-11-14

### Supports are part of the one line
- A curtain is now the wall's own line going out, round the end, and back to where
  it left. The nozzle never lifts or crosses the piece to reach a support, with
  **Base** on or off, in Vase mode or out of it. In 0.14.2, curtains with the base
  off in Vase mode were each reached by a crossing. If you made a print file that
  way, slice the job again in this version before printing it.
- No ring of clay is laid round the piece for a curtain. With the base on, curtains
  above it stand against the wall itself, so they add much less clay.
- **Curtain allowable overhang (%)** decides how high the curtains go, and nothing
  else. A low number no longer squares them off into slabs, and no longer stops the
  print file from being made.
- A curtain carries the stretch of wall that leans out and stops where that stretch
  stops. It no longer climbs wall that stands upright to reach a lean further up.
- A curtain that cannot be carried any higher stops there, and so does the base.
  The warnings say where, and the print file is still made.
- Supports build in seconds: each layer of a curtain is laid once, not tried many
  ways.
- A support to a separate part of a form, such as a handle, is laid the same way.
  It is the only way the line reaches that part, so if it cannot stand, Clayline
  says so and makes no file.
- A print file with curtains made in 0.14.0 to 0.14.2 still opens for its form and
  settings. Change any Supports setting and its supports are laid the new way.
- The Supports step says less, in plainer words. **Reinforced base** is now
  **Base**. **Before you print** says how much clay and time the supports add and
  how many places still lean out past your limit.

## 0.14.2 — 2026-11-13

### Separate limits for the base and the curtains
- What leans out is measured on the form itself, before Weaves and Images, and
  shows in under a second after a change.
- **Base allowable overhang (%)** and **Curtain allowable overhang (%)** are set
  separately. A project saved with one limit opens with both set to it.
- Turning the base off removes it. In this version, curtains without a base were
  each reached by a crossing in Vase mode; 0.14.3 lays them as part of the line.

## 0.14.1 — 2026-11-13

### Supports that answer sooner
- Changing a setting stops the work already under way, so an old result never
  replaces a newer one.
- The preview says what it is doing and for how long. **Stop check** keeps the form
  and settings; **Check again** carries on.

## 0.14.0 — 2026-11-12

### Supports
- **Supports** is a new step in Mesh Mode. Add a base round the foot of the piece,
  choose a number of radial curtains, or place a local support by clicking the
  wall. Supports stay outside the piece and follow its shape.
- What leans out is judged on the form without its Weaves, so drips and ripples
  made on purpose do not raise warnings or make supports grow.
- The base and the curtains each have a **Weaves** and an **Images** switch.
- The preview shows support clay in blue. **Show span warnings (red dots)** turns
  the markers off and on, and the choice is remembered.

## 0.13.6 — 2026-11-11

### The wall stands on the base again
- With **Vase mode** on and bottom layers that take turns, the first turn of wall that
  climbs now stands on the clay under it. Since 0.13.3 the turns under it were laid flat
  on their own layer's outline, and the bottom beside it stopped at where that turn
  started; on a foot that flares out, the turn's far side leaned out past both, over
  nothing, and a tall piece could fail there. Now the flat turns keep the same path round
  as the turns that climb, so every turn steps out from the one under it as the turns
  above do, and the top bottom layer reaches out under the first climbing turn.
- The same goes for a bottom whose layers do not take turns: its first layer reaches out
  under the wall's first turn as it climbs off the bed.
- **Form from a print file** reads a Vase print whose bottom layers take turns, however
  many there are, where before it read two at most; one with a weave still makes no
  form. A print made by 0.13.3 to 0.13.5 with those flat turns may now not make one.

## 0.13.5 — 2026-11-11

### Every bottom laid the new way
- The **Rim in, centre out** switch is gone. Every bottom is laid that way now: each
  layer ends beside its wall, and where the layers can take turns, the whole base is one
  unbroken line. A job saved before lays its bottom this way when you slice it again.
- **Alternate bottom direction** is off for a new job, so a new job's bottom layers take
  turns. Turn it on for rows that cross the layer below.

## 0.13.4 — 2026-11-11

### Bottoms a weave pinches
- Where weaves loop tightly enough to poke sharp points into a bottom, that bottom still
  goes in as one spiral inside the wall. Before, the points could cut a turn of the
  spiral in two, and that layer fell back to the form's outline, showing outside the
  wall.

## 0.13.3 — 2026-11-11

### Mesh Mode bottoms that take turns
- **Rim in, centre out** replaces Spiral in and back out, under Inside and floor, on for
  a new job. The bottom layers take turns: one goes from the wall in to the centre, the
  next from the centre back out to the wall, and the top one always ends at the wall,
  where the wall carries on up. A layer laid from the wall in puts its turn of wall down
  first and starts right where that turn ends. So each layer starts where the one below
  ended, and the whole base is one unbroken line with no lift and no line printed
  through a floor.
- With **Vase mode** on, the wall's turns under the base are now laid level, each
  stepping up a layer where it starts. Only the turn on the top bottom layer climbs, as
  every turn above it does. The small gap that sat under the first turn, where it
  climbed off the bed, moves up under that top turn.
- This needs every bottom layer to be one plain spiral: **Alternate bottom direction**
  off, one piece, and no hole through the bottom; with Vase mode on, it also needs a top
  that does not split into pieces for **Z-blend** to follow, and with Vase mode off, a seam
  that is not scattered. A pattern fitted with profile blend, which rides the wall up and
  down, must leave the wall under the base level. Alternate bottom direction is on for a
  new job. Otherwise each layer ends beside its own wall, and the nozzle lifts to reach the
  next one; where Clayline can say why, it does. Past a short step the nozzle lifts rather
  than print a line through clay.
- A project saved with Spiral in and back out on opens with Rim in, centre out on. An
  older Clayline cannot open a project saved with it on.

### Every bottom laid inside its wall
- Each bottom layer is now laid inside the wall as it actually prints, not to the form's
  outline. Where a weave swings the wall in and out, the edge of the floor follows it:
  no floor shows outside the wall, and the gap that opened where the wall swings out is
  closed. This is always on. A woven job saved before lays its bottom inside its wall
  when you slice it again; a wall with no weave prints exactly as before.
- Where a weave loops too tightly at a sharp hollow for the floor to follow it, that
  layer stops at the form's outline where the wall swings out, still inside the wall.
  Where even that cannot be done, the layer keeps the outline, and Clayline says so.

## 0.13.1 — 2026-11-10

### Mesh Mode bottoms with nothing crossing them
- **Spiral in and back out**, a new switch under Inside and floor, on for a new job. A
  bottom spiral now goes in to the centre and comes back out between its own rings, so
  it starts and ends beside the wall. Before, it ended at the centre and the nozzle
  printed a line back out to the wall, at the same height, through the spiral it had
  just laid.
- The rings of such a spiral are joined along one line that runs in from where the
  wall starts to the centre. You will see that line in the floor.
- Each ring is left open where it is joined, and what closes those openings is the
  width of the lines either side. Clayline measures each layer and lays the spiral only
  where it covers the floor as well as a spiral laid the old way, to within about a
  square millimetre. With Fill overlap near 50% that is nearly every round bottom. With
  less it is some layers and not others: about half of them at the 20% a new job starts
  with, and none under 10%.
- Any other layer is laid from the centre outward instead, and the nozzle lifts and
  crosses to the centre over the layer already finished, before any of the new layer is
  down. A bottom with a hole through it always is. So, usually, is one whose wall starts
  well outside the bottom's edge, or on a corner when Fill overlap is under 40%.
- Where every bottom layer is laid in and back out, which needs **Alternate bottom
  direction** off, and **Vase mode** is on, the nozzle steps straight from the wall into
  the next bottom layer. The whole base and the wall above it are then one unbroken line
  with no lift. With Vase mode off the nozzle lifts once per layer, in place, to step up.
- Where the pattern swings the wall's start a little outside the bottom, the bottom
  now joins it with a short step instead of lifting.
- With **Alternate bottom direction** on, only the first bottom layer is a spiral. The
  rows above it are laid in whichever direction ends nearer the wall. The nozzle still
  lifts to reach them and to leave them, rather than print across them.
- A job or print file saved before this release opens with the switch off and prints
  the bottom it always did. Turn the switch on to change it.

## 0.12.2 — 2026-11-05

### Plainer words
- If Layer height, First layer height or Ripple length is empty, Slice waits and the
  note says which box to fill in.
- Any other number Clayline can't use now names the box as you see it, such as "Join
  ends that nearly touch must be at least 0 mm."
- Warnings say which pass they're on, and say in plain words when a shape was left out
  and why.

## 0.12.1 — 2026-11-05

### Shapes and drawings that were turned away now print
- Many plain cylinders were turned away at the final check because of a tiny
  measuring slip at the very end of the line. They now slice and print. Shapes that
  already worked come out exactly as they did.
- Some busy drawings, such as floor plans, were turned away because a line came back
  past clay it had just laid. Clayline now lifts those short stretches and checks
  again. If it still can't pass, you see the same note as before.

### Lines from a drawing
- If the coil width box is empty when you add a drawing, the note under its pass asks
  for a coil width. Type one and the lines start, with nothing else to press.
- If you change saved lines in another program, your change stays. It's no longer lost
  the next time you change the size or coil width. **Use original** isn't offered for
  a file changed this way.
- A shape with no line now says what to do, such as "To print this circle, give it a
  line in your drawing program."

## 0.12.0 — 2026-11-04

### Drawings made of filled shapes now print
- Add a logo, some lettering or a drawing from Illustrator, and Clayline makes
  lines from what it shows when the file arrives. They appear over a faded copy of
  the drawing before anything prints, and real lines in the file are kept as drawn.
- **Use original** puts the file back on its pass, and **Make lines again** makes
  them afresh. Saving lines always asks where and makes a new file, so the file you
  added is never written over. The original travels inside the saved lines.
- The note under a pass says what it needs, such as a bigger size so small gaps stay
  open. A photo offers **Trace over it**, which opens it in Draw.
- Lines size themselves to fit the bed unless you type a size. A typed size stays,
  including when saved lines are added again.
- Drawings that already hold lines print exactly as they did.
- A drawing too short to print now says so in words.

### Mesh Mode
- **Lay flat…** sets any surface of the model on the bed: rest the pointer on a
  surface and click. Undo turns it back.
- A line under the model's name says when its base is tilted and by how much, and
  **Flatten base** sets the nearest flat base down.
- **Remove** takes the model off the bed without restarting. Undo brings it back.
- **Upload image…** now lets you choose pictures in the Mac app: PNG, JPEG, TIFF,
  WebP, BMP, HEIC and Photoshop, up to 17 MB and 16 million pixels. A file over the
  limit gets a plain sentence.
- Changing a slice setting during a slice now ends that slice cleanly, so an old
  result can't land under the new setting.

## 0.11.0 — 2026-11-02

- Rename the mesh workspace **Mesh Mode**, keeping **Weave** as the waveform effect.
- Organize both modes into independent, locally remembered accordion sections.
- Type precise values beside sliders, including between drag increments, with
  Enter/blur to apply, Escape to cancel, range feedback, and one Undo per edit.
- Add **Invert wave** and **Reverse wave** for the selected Weave's saved curve.
- Default new repeating Images to proportional **Pattern size** with whole-copy
  seamless fitting. Keep **Set repeats & height** for deliberate stretching and
  preserve the appearance of existing patterns and projects.
- Offer **Printed coils** and **Designed surface** OBJ exports. The new surface
  export preserves the whole placed source, bakes supported geometric effects,
  checks cross-section agreement, and explains unsupported designs.
- Enter exact one-based move numbers in the preview scrubber.
- Check first-layer links between separate fill pockets against the actual
  material. An unproved link now uses the existing safe travel and warning;
  contained joins and ordinary print paths retain their exact bytes.
- Align release checks with the current layer, metadata, and continuity
  contracts while preserving historical machine evidence. Explicitly deferred
  Revision 3 acceptance remains separately runnable.

## 0.10.0 — 2026-11-01

### New
- **Images on Mesh walls.** Add up to three Images alongside the three Weaves.
  Choose from 80 original 16-bit relief maps, including the corrected 1970s
  paisleys numbered 61–80, or upload grayscale, color, or transparent artwork.
  Middle gray preserves the wall, lighter tones push outward, and darker tones
  pull inward. Transparent areas leave the wall and clay flow unchanged.
- **A visual Image gallery.** Browse thumbnails with each design's number and
  name, search the catalogue, or filter to the paisleys. Choosing artwork keeps
  the selected Image's placement, depth, and clay-flow settings.
- **Repeat around or Place once.** Repeat a whole field around the vessel, with
  rotation and spacing fitted automatically to close the artwork join. Place
  a single stencil in millimeters along the original surface, including across
  that join. Resize, reposition, rotate, flip, invert, or feather the Image.
  Blend edges previews a reversible repeat for uploads with mismatched edges.
- **Each Image has the familiar Weave controls.** Wave depth, Clay along the
  wall, an editable Extrusion track with Ridge boost and Trough boost, Phase,
  and Skip layers all belong to the selected Image. Images and Weaves combine
  on the original exterior; Scatter and Pinned print starts leave artwork in
  place. Vase mode samples the continuously rising surface.
- **Fade in and Fade out for Images and Weaves.** Ease an effect's relief and
  extrusion together over a chosen number of layers, at each active run or
  at the beginning and end of the wall. Zero preserves the existing switch.
- **Portable artwork.** Saved patterns, projects, and restorable Clayline print
  files retain uploaded artwork and every Image's settings.
- **Print-file surfaces keep their relief once.** When a print file becomes
  the loaded model, its Images are parked alongside its Weaves. Choosing the
  original model restores the original effects and their enable switches.

### Changed
- Patterns and projects using Images or nonzero fades need Clayline 0.10.0 or
  later. Existing Weave-only jobs with zero fades retain their toolpaths.
- The website and help now explain drawing, Mesh patterns, Images, portable
  projects, and the preview-to-print workflow.

## 0.9.0 — 2026-10-21

### New
- **Up to three weaves on one wall.** Shape Weave 1 as before, then click
  **Add weave** at the top of the Pattern section to lay another wave over it,
  and a third if you like. Each weave has its own shape, amplitude,
  wavelength, twist, extrusion track, wave depth, Clay along the wall and skip
  layers, so one long, slow wave can carry a fine one. Click a weave's name to
  work on it: presets and Noise change only that weave, and so does a texture
  on Weave 2 or 3. On Weave 1 a texture sets the whole wall as it always has,
  vase mode and Weave 1's Clay along the wall included. **Use this weave**
  leaves a weave out of the print but keeps its settings, so you can compare,
  and **Remove** takes Weave 2 or 3 off; Undo brings it back. The Pattern preview shows the weaves together,
  vase mode climbs with all of them in its one coil, and **Save pattern**,
  **Load pattern** and **Restore pattern from G-code…** carry every weave.
- **Every weave is checked.** Each weave says when its wave is too fine, and
  with more than one weave the line under Wavelength names the layers where
  each weave's wave count steps on a taper. A line says how far all the
  weaves swing together, and the largest pinch-free swing turns every weave
  down by the same share. Where the weaves' extrusion tracks and Clay along
  the wall together would push too little or too much clay, Clayline keeps it
  between a quarter and three times a plain coil, and a warning names the
  weave and the layers.
- **Keep the same number of waves.** Each weave has this switch right under
  its Wavelength, off until you switch it on. It fits the weave's waves where
  each part of the form is widest and keeps that number all the way up, so
  the ridges stack up a taper instead of stepping; the waves sit closer where
  the form narrows, and a note names any layers where they crowd closer than
  your coil.
- **File → Open Recent.** The last ten projects you opened or saved, and
  models, drawings and print files you opened, newest first, as in other Mac
  apps; choose one to open it again.
- **A print file brings back its form.** Drop a print file Clayline saved on
  the Form box with no model loaded, and every setting comes back with a form
  made from the print file's printed surface, pattern and all, at the size and
  angle it printed. Every weave is switched off so the pattern isn't laid on
  twice. A button under the form's name swaps in the original model when you
  have it, placed as it printed, and switches the weaves back on. A print made
  with Stack pieces, one whose form splits or joins up the way, and often one
  woven in vase mode give no form; for those, the middle of the window names
  the model the print file was sliced from, with a button to choose it.

### Changed
- **A file with more than one weave, with Weave 1 switched off, or with Keep
  the same number of waves on, needs Clayline 0.9.0 or later.** An earlier
  Clayline can't open a pattern or project that carries Weave 2 or 3, has
  Weave 1 switched off, or keeps the same number of waves on any weave, and
  can't bring the settings back from such a print file. A job with only Weave 1,
  switched on and with Keep the same number of waves off, prints exactly as
  it did in 0.8.3, and its pattern and project still open there.
- **The guide** now says that Clay along the wall pauses on its weave's plain
  layers when that weave skips layers. On Weave 1 it always has.

### Fixed
- **Load pattern lets you choose a saved pattern again in the Mac app.** Its
  window offered only models, projects and print files, so a pattern file was
  greyed out. It now opens a window of saved patterns.

## 0.8.3 — 2026-10-07

### New
- **A 3Dconnexion 3D mouse moves the 3D view.** Slide the cap to pan, push
  or pull to zoom, and tilt or twist it to turn the view, the same way it
  works in Refab. It only moves your view of the piece, never the piece on the
  bed, and it doesn't add undo steps. It needs 3Dconnexion's own driver
  installed.

## 0.8.2 — 2026-10-07

### Fixed
- **Fewer crossings where the form is one piece.** Where a layer's fill comes
  in separate parts, the line now joins them in the order that crosses least,
  and a step onto a rib end in an inward corner of the wall is no longer
  refused by a hair. On a head with a split near the top, the short crossings
  that stacked up layer after layer on the upper shoulder are gone. Nothing is
  printed twice and no new clay is laid over open fill; where the parts of the
  fill are more than a coil apart, the nozzle still crosses.
- **Stack pieces no longer waits five seconds between a piece's layers,** so
  a small piece stacks several layers in a row instead of taking turns one
  layer at a time.
- **A new Weave job starts with a flat pattern,** not a sine wave.
- **Weave's settings are in a new order:** Form, Printer and coil, Wall,
  Pattern, Inside and floor, then Print. Each setting sits with what it
  changes: the printer, nozzle and clay flow together near the top, the
  pattern right after the wall, the bottom with the inside, and Print selected
  layers and Stack pieces at the end. Nothing works differently.

## 0.8.1 — 2026-10-06

### New
- **Stack pieces ★ Experimental.** A new switch in Weave's Slice section,
  right under Nozzle opening, off by default. Where a form stands in separate
  pieces, the nozzle prints a few layers of one piece before it crosses to the
  next, so it crosses less often. It only goes ahead as far as no part of the
  nozzle can reach the taller piece: measure how far your nozzle sticks out
  below the adapter and type it in **Nozzle sticks out** (10 mm until you do).
  A piece's next layer never starts within 5 seconds of the one below it, and
  pieces that join higher up both reach the joining layer first. Not checked:
  how fast your clay firms up, or how well a layer sticks after waiting, so
  watch the first print closely.

## 0.8.0 — 2026-10-06

### New
- **Undo that works.** Command-Z, the Undo button and Edit › Undo take back
  exactly your last change, every time: moving, turning or sizing the model on
  the bed, a number you typed, a choice from a list, loading another model,
  Reset, and bringing back settings from a print file. Undo back to a form you
  had already sliced and its slice comes straight back, without slicing again.
- **Keep clay flowing on crossings.** A new switch in Weave's Printer section,
  on by default. The printer keeps pushing clay at the print rate while the
  nozzle lifts, crosses and comes back down, so the next line starts at full
  pressure instead of thin, and lines start and end at full flow. It uses more
  clay where the nozzle crosses. Switch it off to stop the push on every
  crossing as before. Print files saved before this release still print
  exactly as they were saved.

### Fixed
- **Far fewer crossings on a form that splits for a few layers.** A filled
  form that stands in two pieces somewhere now prints every stretch where it is
  one piece as one unbroken line. Before, a split anywhere made the nozzle lift
  and cross the piece on every layer of the whole form. Where the line can't
  reach the next part of the fill along the clay, the nozzle crosses, and a
  warning says how often.
- **A click on the model no longer nudges it.** The model only moves once you
  drag it a few pixels.
- **iPhone photos** still open as reference photos; the app reads them with a
  smaller built-in reader.

## 0.7.2 — 2026-10-03

### Fixed
- **The layers above the layer slider are lighter still,** so the inside of a
  form shows through them more clearly while you scrub.

## 0.7.1 — 2026-10-03

### Fixed
- **Ignore hollows is where you'd look for it.** It now sits in the Interior
  section, right under Hollow, Solid and Infill, and changing it slices the
  form again by itself. When a model is hollow inside and the fill would stay
  in its wall, the section says so beside the switch.
- **The Interior section is easier to read.** Each choice is described in one
  short line, with the longer explanation in the tooltip, and nothing is said
  twice.
- **You can see inside while you scrub.** The layers above the layer slider
  are a little more see-through, so the inside of a form shows through them.

## 0.7.0 — 2026-10-03

### New
- **Ignore hollows.** A new switch in the Slice section. Switched on, each
  layer gets a wall around its outside only: a hollow inside the model, and
  places where its surface passes through itself, get no walls of their own,
  and a Solid or Infill interior runs straight across them. Use it for a model
  that was hollowed out, or whose surface crosses itself, when you want it
  printed as one piece of clay. Leave it off for cups, vases and anything meant
  to be open inside.

### Fixed
- **A small piece standing apart no longer cuts off the top of the form.** The
  print only stops before a split when the separate pieces carry on all the way
  to the top, like prongs or a crown of leaves. A piece that ends below the top
  prints with the rest, and a warning names the layers where the nozzle lifts
  and moves between the pieces. Vase mode still stops before any split.
- **A hollow inside the model is no longer mistaken for clay** where the
  model's outside surface crosses itself.

## 0.6.0 — 2026-10-03

### New
- **Pieces with tops.** Cap layers now lays a dense roof wherever the form
  has open air above it: the very top, a floor partway up (like the bottom of
  a bowl's hollow), or the layers of a dome as it closes in. Base layers does
  the same for floors. A wall that steps inward by more than half a coil gets
  dense fill under it too, so it lands on clay. The whole layer goes dense
  where part of it needs a roof. Ramp layers now tighten the ribs under every
  roof, not only the top one. Cap layers still starts at 0.
- **A warning when a wall lands over the gaps between ribs.** If a wall steps
  in past the wall below and has too little clay under it, Clayline names the
  layers and how far off it lands.

### Fixed
- **A short split no longer stops the print.** A form that splits into
  separate pieces for 3 layers or fewer, then joins again (a thin skirt beside
  a dish, for example), now prints whole. The message names the split's real
  layers. Vase mode still stops before any split.
- **Turning "Print selected layers" off now stays off** when you slice again.
- **A flat top prints to its full height.** A 30 mm form at 1.5 mm layers used
  to stop at 28.5 mm. Print files saved by earlier versions still open exactly
  as they were.
- **A piece standing inside another piece's hole gets its fill.** Before, the
  hole could be handed to the wrong piece and the whole layer printed as wall
  alone. One piece that can't be filled no longer empties the rest of its layer,
  and the warning only blames the surface pattern when the pattern is the cause.
- **Concentric says what it does.** Its description now says it stops and
  starts on every layer and that its rings shift where the form widens or
  narrows; for a roof, use Lines.

## 0.5.1 — 2026-10-01

### Fixed
- **A filled box no longer lifts between its fill and its outline.** The
  outline starts on a corner, a little over a coil width from where the fill
  ends, so the nozzle used to lift and come down once on every pass. Now the
  fill runs straight on into the outline whenever that step stays inside the
  area and clear of every other line.
- **A pass with nothing to print says so plainly.** A pass with no lines on
  it, or lines too short to lay a coil, used to stop Slice job with a
  technical error once it was turned or resized. Now it reads, for example,
  "Pass 2 has nothing to print: it has no lines to follow. Draw on it, or
  remove the pass."

## 0.5.0 — 2026-10-01

### New
- **Fill an area in Draw.** Draw the outline, then pick **Concentric** or
  **Straight rows** from the new **Fill** button and click inside the area,
  or rest the pointer in it and press **F** (Concentric, then Straight rows,
  then empty). Clayline lays the fill coil for you, the way a cup bottom is
  filled. Any area walled in by lines counts, including the pockets where a
  line crosses itself; if it isn't closed, Clayline says so and rings the
  open ends.
  - **Concentric** follows the area's own edge inward as one connected coil,
    so a triangle fills with nested triangles. **Straight rows** lay back and
    forth as one coil where the shape allows, and cross from pass to pass.
  - On the bed a filled area is only shaded, hatched for Straight rows and
    with nested outlines for Concentric. The real coil appears when you slice.
  - A fill follows the lines around it when you move or reshape them. If you
    open a gap it waits, with a dashed ring, and comes back when the gap is
    closed. Undo, saved projects and **Save SVG…** all keep fills.
  - A fill prints just before the lines of its pass and runs straight into
    them when they start close by; otherwise the nozzle lifts once.
  - Seamless spiral is unavailable while an area is filled, and Drape mode
    leaves fills out.

## 0.4.0 — 2026-09-21

### New
- **Stretch a Weave form along one axis.** Under **01 Model › Advanced**,
  **Width ×**, **Depth ×** and **Height ×** stretch the placed form along the
  bed's own axes, on top of the Scale factor. If a height is typed on the
  size line, that height wins outright and Height × resizes the footprint
  needed to reach it instead. 1 leaves an axis alone. The sliced rings stretch with it, the size line shows the
  stretched size, and a saved project or print file brings the stretch back.
  **Reset placement** sets all three back to 1.
- **Export the printed coils as a mesh.** **File → Export Mesh…** writes an
  OBJ, a shape file for a render or another program, of exactly what the
  slice window shows: every printed coil, bead width
  wide and layer height tall, in millimetres on the bed. Travels, the bed and
  the ghosted model are left out. It works in Draw in Clay and in Weave once
  the job is sliced, and the file is named after the print file with
  "-coils" so it never shadows the model it came from.
- **A print file opens as a job.** Drop a print file Clayline saved on the
  Model box, or open it with **File → Open…**, and every setting of that job
  comes back: placement, layers, range, pattern and printer. It then names
  the model it was sliced from; load that model and the job is rebuilt. The
  **Restore pattern from G-code…** button still takes only the pattern.
- **A print file from another slicer becomes a form.** Drop it on the Model
  box and Clayline reads its clay-laying moves, keeps each layer's outer
  wall, and rebuilds the form as a surface you can slice like any model.
  Its layer height becomes yours, the pattern starts plain because the
  file's own texture is already in the surface, and fill lines, extra
  perimeters and a skirt are counted and left out. A spiral file is read
  one revolution per layer. A file with no E axis is read as G1 lays clay
  and G0 travels, and says so.

### Changed
- **Vase mode has its own section.** **Vase mode · spiral rise**, **Z-blend**
  and **Finish with a level rim** moved out of **03 Bottom** into a new
  **04 Vase mode**. Interior, Weave pattern and Printer are now 05, 06 and 07.
  Nothing about how they print changed.

### Fixed
- **The Bottom layers box no longer balloons.** With Bottom layers at 0 or
  blank, the Fill overlap note beside it stretched both boxes to three times
  their height. The note still appears; the boxes keep their size.

## 0.3.1 — 2026-09-19

### Fixed
- **A Weave print no longer starts dry.** With the **Start charge (E)** box
  left blank, the print file skipped the printer's barrel charge, so the first
  layer or two went down with nothing coming out of the nozzle. Blank now means
  what the box says: the printer's own charge. Draw in Clay was not affected.
- **A Weave project saved by an earlier Clayline with that box blank comes back showing 0.**
  Clear the box, or type the charge you want, before you save the print file.

## 0.3.0 — 2026-09-18

### New
- **Space grabs a shape.** While dragging out a ring, box or polygon, hold
  Space and the shape moves with the pointer instead of growing; let go and it
  goes back to sizing from where you put it. Hold Space over a placed line or
  shape later and a frame with corner grips appears: drag inside to move it,
  drag a corner to resize it, Shift to keep the proportions. A ring stays a
  circle and a polygon stays regular. Without Space the bed is exactly as it
  was: drag a line to bend it, drag a point to move it, tap to add points.
- **Shapes remember what they are**, through saving as SVG and into a
  project file, until you bend or move one of their points.

### Changed
- Space plus drag over a line now moves the line. Panning stays on the empty
  bed, the middle button, and the trackpad.

## 0.2.2 — 2026-09-18

### Changed
- **The Export step is gone from both modes.** The print file is named after
  your design or your model, and the save panel lets you change it. The same
  job always writes the same file.
- **Restore pattern from G-code…** sits beside **Save pattern** and **Load
  pattern** in the Weave pattern section. It pulls only the pattern out of a
  print file Clayline saved: not the model, the size, the layers, or the range.
  A print file dropped on the Model box does the same.
- **The guide** no longer describes the Export step, and its Calibration page
  no longer calls the standard join depth and starting flow provisional.

## 0.2.1 — 2026-09-18

### Fixed
- **Z-blend no longer refuses a job over its own arithmetic.** On some forms
  one tiny step of the rim path came out a hair over the climb limit purely
  because of how the numbers were written into the print file, and the whole
  job was refused with a message nobody could act on. The path now stays inside
  the limit once written; if the final check still complains, Clayline eases the
  rim slightly and rebuilds; and if even that fails, the message says what to
  change and offers a button that does it.
- **A reopened Weave project keeps its last layer the way you set it.** A job
  saved with a last layer you typed came back as Clayline's own automatic stop,
  which changed what the rim did once Z-blend was on.
- **Two warnings about the rim now say what happened to the clay** instead of
  using internal names.

## 0.2.0 — 2026-09-17

### New
- **Projects.** Save a whole job as one project file and open it again exactly
  as you left it: every drawing or model, every setting, the wave you shaped, and
  the photo you traced over. It works the same way in Draw in Clay and in Weave,
  from the File menu, and by double-clicking a project file in Finder.
- **A gallery of 98 example drawings inside the app**, sorted into folders by
  tradition: Celtic, Japanese & Chinese, Moroccan, Arabic & Andalusian, Indian &
  Tibetan, Victorian & Gothic, Animals, and more. **Browse the gallery** in the
  Design step, or **File → Open from Gallery…**, opens it.
- **Adding a drawing starts somewhere useful.** Until you have opened a drawing
  from a folder of your own it starts in the gallery; after that it starts in
  your folder, and it no longer jumps to wherever you last saved a print file.
- **A user guide** at <https://peterkatz.github.io/clayline/>: installing, both
  modes, printing, calibration, troubleshooting, safety, and a glossary.

### Fixed
- The 0.1.0 download could unpack as a damaged app when the zip was opened by
  double-click. The release zip is now built without the hidden attribute
  entries that caused it, and every release is unpacked the way a person does
  it and checked before it is published.
- The window shows the name you saved your project under, and an undo that
  moves a model on the bed no longer leaves the project pointing at the old
  placement.

## 0.1.0 — 2026-09-16

First public release: Draw in Clay and Weave, the work-surface height setting,
the per-job start charge, and a download for Apple silicon Macs.
