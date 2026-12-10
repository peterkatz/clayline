# Install

## What you need

- A Mac with Apple silicon (M1 or later).
- macOS 14 or later.
- A clay paste printer that takes standard print files. Clayline is verified on the PotterBot 10 XL and ships starting settings for several other machines.

Clayline does not need an account or anything else installed. It goes online only to look for a newer version of itself, and asks you before it starts doing that.

## Get it running

1. Download the latest version from the [Releases page](https://github.com/peterkatz/clayline/releases/latest). It arrives as a zip file.
2. Double-click the zip. A **Clayline** app appears next to it.
3. Open it. While it is still in your Downloads folder, Clayline offers to put itself in your Applications folder: choose **Move to Applications**. An older Clayline already there goes to the Trash, and so does the downloaded copy. If your Mac asks whether Clayline may access files in your Downloads folder, choose **Allow** so it can put the downloaded copy in the Trash; if you choose **Don't Allow**, that copy stays in Downloads and you can delete it yourself. (You can also drag Clayline into Applications yourself.)
4. It starts in a moment and opens the studio in its own window.

## Updating Clayline

From version 0.16.0 on, Clayline updates itself.

- The second time you open it, Clayline asks whether to look for new versions by itself. Choose **Check Automatically**.
- When a new version is out, a window shows what it changes. Choose **Install Update**.
- Before Clayline closes and opens again as the new version, it reminds you to save your project, because anything you have not saved is lost when it closes. Save with Command-S, then choose **Restart Now**. Choose **Later** and the update finishes the next time you quit Clayline.
- **Clayline → Check for Updates…** looks right away. **Clayline → What's New in Clayline** opens [What's new](whats-new.md), the list of what every version changed.

Coming from a version before 0.16.0, update by hand this one time:

1. Save any job you want to keep as a **Clayline project**, then quit Clayline.
2. Download the new version from the [Releases page](https://github.com/peterkatz/clayline/releases/latest) and double-click the zip.
3. Open the new Clayline and choose **Move to Applications**. It takes the old one's place, and the old one goes to the Trash.

Your saved projects and source files stay where you saved them. Open a project to bring back its design and settings. Images and effect fades are available in Clayline 0.10.0 and later. Supports are available in 0.14.0 and later; use the current version when opening a project or print file that contains them.

Version **0.25.4** lets Skip layers and fades run along a whole Tessellations wall, makes patterns meet where tiles meet, and lets a 3D mouse move the wall's 3D view. Version 0.25.3 shows each piece of a Tessellations wall in 3D as its own shape where the wall's outline joins two tiles into one. Version 0.25.2 keeps a whole Tessellations wall in one file, cuts openings through a wall and leaves tiles out, lays each Weave and Image across the wall or the same on every tile, changes tile sizes inside an outline and on every shape, shows every layer up close, steps back through everything on the wall with Undo, and lists every file you have opened under Open Recent. Version 0.24.0 brings Tessellations tiles that change size smoothly or in steps around a point you place, bricks, triangles, hexagons, diamonds and fish scales, cleats and ledges on more of them, walls cut to an oval, the sculpture's own outline or a line you draw, tiles shown in red where their clay may sag, and a Rotate setting for Weaves on walls and on pots; Mesh Mode prints walls that meet as one line and keeps a wall tile on the bed. Version 0.19.2 adds 88 patterns to the image catalogue, numbered 101 to 188, among them alligator and crocodile skins, and prints every wall of a model drawn as separate upright pieces, such as a wheel's rim, hub and petals. Version 0.19.1 adds a Passes box to each design in Draw in Clay: type how many times it prints, up to 100 passes in a job. Version 0.19.0 adds Tessellations, a third mode that cuts a relief sculpture into a wall of tiles to print one at a time, or starts from a blank relief of any size with Mesh Mode's Weaves and Images laid across it; see [Tessellations](tessellations.md). Version 0.18.0 adds twenty patterns to the image catalogue, numbered 81 to 100: all-over textures such as fish scales, knitting and woven cane, and motifs such as lily pads, swallows and moon phases. Version 0.17.8 starts a new job in Mesh Mode with the lead-in ring. Version 0.17.7 starts a piece with 3 or more bottom layers on its rim, so the ring runs straight into it, on tumblers, plain vases and mugs as well as cups; 0.17.6 did this for cups. Version 0.17.5 adds a Button Tuft with raised buttons to the images, and a picture of your own now keeps Repeat around when you upload it. Version 0.17.4 lays the floor of a cup as one smooth spiral that turns inward as it goes round, so no line of steps shows across it. Version 0.17.3 lets you right-click a picture to copy it, open it in Preview, or save it to your Downloads folder. Version 0.17.0 prints lines drawn on top of each other in Draw as one line. Version 0.16.0 updates itself: it tells you when a new version is out, shows what it changes, and installs it when you say so. A copy opened from your Downloads folder offers to move itself into Applications. Version 0.15.5 prints the floor of a mug with a handle as one line, the handle's foot included, with no lifts across the bottom, in Layered and Vase mode alike, so supports can be added to it. Version 0.15.2 keeps a curtain that moves clear of the base's opening flat, one layer over the next. Version 0.15.1 held supports to your numbers: the base's rings stand within Base allowable overhang, and curtains are no longer reported as falling short when they are not. Version 0.15.0 added a lead-in ring as a second way to start a print; see [Printing](printing.md). Supports have been laid differently since 0.14.4, with their rings side by side instead of pushed into one another. If you made a print file with supports in 0.14.3 or earlier, slice the job again in this version before printing it.

## The studio at a glance

The top bar has three buttons that switch modes: **Draw in Clay** for line drawings, filled areas and layered tiles, **Mesh Mode** for 3D models shaped with Weaves and image relief, and **Tessellations** for a relief sculpture cut into a wall of tiles. Next to them, **mm / in** chooses how sizes are shown to you. Files always stay in millimetres inside.

Draw in Clay and Mesh Mode are laid out the same way:

- **Left**: the workflow, numbered from 01 downward. Work through it top to bottom.
- **Middle**: the preview. **2D plan** looks at the bed from above; **3D toolpath** shows every move at its real height. Drag to orbit, scroll to zoom.
- **Right**: **Before you print**, the inspection panel. It fills in after you slice: how long the print takes, how much clay it uses, how many separate strokes and travels there are, and anything worth a look before printing.

A 3Dconnexion 3D mouse moves the 3D view if 3Dconnexion's driver is installed: slide the cap to pan, push or pull to zoom, tilt or twist to turn. It never moves the piece itself.

The **Slice** button at the bottom of the workflow builds the toolpath. Nothing prints from there. It only prepares the file.

Tessellations keeps the same three columns. Its middle shows the whole wall with the tiles drawn on it, **Before you print** fills in as you type, and the button at the bottom is **Save all tiles**.

## Try an example first

Clayline comes with a gallery of 98 example drawings. In **Draw in Clay**, press **Browse the gallery** under 02 Design, open a folder, and choose a drawing. Press **Slice job** and look around: the plan, the 3D toolpath, and Before you print. Nothing reaches a printer until you save a file and take it there yourself.

## Try Images on a model

1. Switch to **Mesh Mode**, load an STL, OBJ, PLY or 3MF, check its size, then press **Slice form**.
2. In **05 Images**, press **Add image**. Choose a depth map from the 189-image catalogue, or **Upload image…** for your own grayscale or color artwork.
3. Use **Repeat around** to cover the wall, or **Place once** for a single stamp. Move, resize or rotate it; the preview and fitted-repeat readout show the result.
4. Adjust **Amplitude**, clay flow and active layers. Add **Fade in** or **Fade out** to ease the effect in and out. You can also add Weaves in **04 Pattern**, with independent settings.
5. Inspect the final path and save a project before exporting the print file. The project includes your model and uploaded artwork.

The catalogue includes soft fields, Truchet patterns, botanical motifs, all-over textures such as fish scales and woven cane, and 20 paisley designs. See [Images](weave.md#05-images) for placement, seamless repeats, edge blending and the shared flow controls.

## Choose your printer

In **Draw in Clay**, open **01 Printer**; in **Mesh Mode**, open **01 Printer**; in **Tessellations**, open **01 Printer**. Pick your machine from the list.

**PotterBot 10 XL · verified** means every fact in that profile, from the size of the bed to the commands that start and end a print, was checked against a real print on that machine.

The others are marked **community specs**: their bed sizes and speeds come from published specifications, not from a print. If you use one of them, compare its numbers with your own printer before running a file, and start with a small test.

The printer choice sets the bed size you see in the preview, the print speeds, the nozzle sizes offered, and the commands at the start and end of every file.

## Getting a file to the printer

After you slice, **Download G-code** in the right-hand panel saves the print file through the normal Mac save window. **File → Export G-code…** (Shift-Command-E) does the same, **File → Export Mesh…** offers Printed coils with layer lines after slicing, or a Designed surface with geometric effects and no layer lines, and **File → Open…** (Command-O) loads drawings or models. Command-S is the whole job, not the print file: see Saving your project in [Draw in Clay](tiles.md) and [Mesh Mode](weave.md). The file is named after your design, and the save window is where you can change that.

Copy the file to your printer the way you already do for any print. Clayline never sends anything to the machine itself.
