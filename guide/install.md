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

Version **0.27.0** adds [Shape Maker](weave.md#shape-maker), dedicated
[weave and image editors](weave.md#surface-editors) and
[per-tile surfaces](tessellations.md#one-tile).
See [What’s new](whats-new.md) for the full list.

## The studio at a glance

The top bar has three modes. **Draw in Clay** is for drawings and layered
tiles. **Mesh Mode** lets you create a form or open a model and shape its
surface. **Tessellations** builds a wall of tiles. The **mm / in** switch
changes the displayed units. Clayline stores dimensions in millimetres.

Draw in Clay and Mesh Mode are laid out the same way:

- **Left**: the workflow, numbered from 01 downward. Work through it top to bottom.
- **Middle**: the preview. **2D plan** looks at the bed from above; **3D toolpath** shows every move at its real height. Drag to orbit, scroll to zoom.
- **Right**: **Before you print**, the inspection panel. It fills in after you slice: how long the print takes, how much clay it uses, how many separate strokes and travels there are, and anything worth a look before printing.

A 3Dconnexion 3D mouse moves the 3D view if 3Dconnexion's driver is installed: slide the cap to pan, push or pull to zoom, tilt or twist to turn. It never moves the piece itself.

The **Slice** button at the bottom of the workflow builds the toolpath. Nothing prints from there. It only prepares the file.

In Tessellations, choose **Wall**, **Tiles**, **Surface** or **Print**
on the left. The wall fills the middle and **Wall details** updates on
the right. Click **Review & save** to review the output settings.
On Mac, use **Clayline → Settings…** to adjust navigation.

## Try an example first

Clayline comes with a gallery of 98 example drawings. In **Draw in Clay**, press **Browse the gallery** under 02 Design, open a folder, and choose a drawing. Press **Slice job** and look around: the plan, the 3D toolpath, and Before you print. Nothing reaches a printer until you save a file and take it there yourself.

## Try Images on a model

1. Switch to **Mesh Mode**. Choose **Shape Maker → Vase → Done** or open an STL, OBJ, PLY or 3MF. Check its size, then press **Slice form**.
2. Open **Edit Images…**. Pick a starting point, choose **Browse images…** to search the catalogue or import a picture from a file.
3. Use **Repeat** to cover the wall or **Place once** for a single stamp. Move, resize or rotate it.
4. Adjust **Depth** and **Clay flow**. In **Skip & fade**, set the plain layers or fade the effect in and out. Choose **Done**.
5. Open **Edit Weaves…** to combine the picture with a wave. Inspect the final path and save a project before exporting. It includes the model and uploaded artwork.

The catalogue includes soft fields, Truchet patterns, botanical motifs, all-over textures such as fish scales and woven cane, and 20 paisley designs. See [Images](weave.md#05-images) for placement, seamless repeats, edge blending and the shared flow controls.

## Choose your printer

In **Draw in Clay** and **Mesh Mode**, open **01 Printer**. In
**Tessellations**, choose **Print → Printer**. Select your machine from the list.

**PotterBot 10 XL · verified** means every fact in that profile, from the size of the bed to the commands that start and end a print, was checked against a real print on that machine.

The others are marked **community specs**: their bed sizes and speeds come from published specifications, not from a print. If you use one of them, compare its numbers with your own printer before running a file, and start with a small test.

The printer choice sets the bed size you see in the preview, the print speeds, the nozzle sizes offered, and the commands at the start and end of every file.

## Getting a file to the printer

After you slice, **Download G-code** in the right-hand panel saves the print file through the normal Mac save window. **File → Export G-code…** (Shift-Command-E) does the same, **File → Export Mesh…** offers Printed coils with layer lines after slicing, or a Designed surface with geometric effects and no layer lines, and **File → Open…** (Command-O) loads drawings or models. Command-S is the whole job, not the print file: see Saving your project in [Draw in Clay](tiles.md) and [Mesh Mode](weave.md). The file is named after your design, and the save window is where you can change that.

Copy the file to your printer the way you already do for any print. Clayline never sends anything to the machine itself.
