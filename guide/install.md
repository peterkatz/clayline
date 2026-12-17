# Install Clayline {#install}

## What you need

You need an **Apple silicon Mac** (M1 or newer) with **macOS 14 or later**, and nothing else. There’s no account, and you can design a piece and preview the whole print without a printer or an internet connection.

## Get it running

1. [Download Clayline 0.33.0 for Mac](https://github.com/peterkatz/clayline/releases/download/v0.33.0/Clayline-0.33.0.zip).
2. Double-click the zip in **Downloads**.
3. Open **Clayline** and choose **Move to Applications**. You can also drag the app into **Applications** yourself.

If you already have a copy in Applications, **Move to Applications** puts the old app in the Trash. Your saved projects stay where you put them. macOS may ask whether Clayline can access Downloads; it only wants to remove the extra copy there, so you can decline and delete that copy yourself.

[Download the offline guide for 0.33.0](https://github.com/peterkatz/clayline/releases/download/v0.33.0/Clayline-Guide-0.33.0.zip), unzip it and open **index.html**. The [three Shape Maker projects](weave.md#shape-the-wall-and-rim) are included.

## Try an example first

1. Choose **Draw in Clay** at the top of the window.
2. Open **02 Design → Browse the gallery**. For a flower tile, choose **Hand-Tile Tracings → petal-flower.svg**.
3. Choose **Done** to check the fit on the bed, then **Slice job**. Slicing works out the path the nozzle will follow. It doesn’t print anything, and nothing reaches a printer until you save a file and carry it there yourself.
4. Switch from **2D plan** to **3D toolpath**, then drag the slider below the preview to see where each line starts and ends.

![The Petal flower drawing with its print time and clay estimate](images/petal-flower-sliced.png)

## The studio at a glance

**Draw in Clay** and **Mesh Mode** share a layout. The settings run down the left, numbered in the order you’ll use them. The preview is in the middle. On the right, **Before you print** fills in once you slice, with the estimated print time, how much clay the piece uses and anything worth a look before you print.

**Tessellations** is arranged around a wall instead: use **Wall**, **Tiles**, **Surface** and **Print** to lay it out, click a tile to see its details on the right, and choose **Review & save** when you’re ready to make the files.

The **mm / in** switch changes the units you see. To change how you pan, zoom or turn the view, open **Clayline → Settings…**. With the 3Dconnexion driver installed, a 3D mouse can also move the view.

### Choose a light or dark studio {#appearance}

For a darker workspace, choose **Clayline → Settings… → Appearance → Dark**. **System** follows the Mac and **Light** keeps the light background. In the browser, use the half-filled circle beside **mm / in**. Your choice stays with the app or browser, and the print file stays the same.

### Closing your work

When you close the studio window or quit Clayline, the Mac app asks about each unsaved project, including work in another mode. Choose **Save…** to keep a project, **Don’t Save** to discard it, or **Cancel** to keep working. Canceling the file panel also leaves the studio open.

In Shape Maker, **Done** adds the shape to your Mesh Mode project. If you try to quit with a draft open, choose **Keep Editing**. If you’re [customizing the foot or rim](weave.md#customize-a-foot-or-rim), choose **Apply** first, then **Done** in Shape Maker. **Discard Draft** leaves the underlying project in place for the usual save check.

## Try Images on a model

1. Switch to **Mesh Mode**. Choose **Shape Maker → Vase → Done** or open an STL, OBJ, PLY or 3MF file.
2. Check the size. To [move, turn or resize the piece](weave.md#open-and-place-a-model), click it in **Form preview**. When you’re happy with its position, click **Slice form**.
3. Open **Edit Images…** and pick a picture. Choose **Repeat** to wrap it around the pot or **Place once** to stamp it in one spot.
4. Change **Depth** and turn the pot to see the result, then choose **Done**. Press **Command-S** to save the model, artwork and settings together.

[More about placing images](weave.md#05-images)

## Choose your printer

Open **01 Printer** in Draw in Clay or Mesh Mode. In Tessellations, open **Print → Printer**. Select your machine and nozzle.

The profile you pick sets the bed size, the nozzles on offer, the print speeds and the commands that start and end every print, so a wrong choice here affects everything after it.

- **PotterBot 10 XL · verified** has been tested on that printer.
- **Community specs** means the numbers come from published specifications and haven’t been checked against a print. Compare them with your machine and [print a small test](calibration.md) before you run anything larger.

## Getting a file to the printer

| What you want to do | Which command to use |
| --- | --- |
| Keep working on the piece later | **File → Save Project…** (Command-S) saves a Clayline project. |
| Print a drawing or vessel | After slicing, choose **Download G-code** or **File → Export G-code…** (Shift-Command-E). |
| Save the tiles for a wall | Choose **Review & save** in [Tessellations](tessellations.md#saving-the-tiles). |
| Use the shape in another 3D app | Choose **File → Export Mesh…**. **Designed surface** shows the shape without layer lines. **Printed coils** includes the layers after slicing. |

Command-S saves the project you can keep editing, which is a different file from the one the printer reads. The print file stays on your Mac until you move it, because nothing is ever sent to the printer for you. [Check the first layer](printing.md#before-you-print), then transfer the file as you normally would.

## Updating Clayline

Choose **Clayline → Check for Updates…** or allow automatic checks when Clayline asks on its second launch. To read the release notes, choose **Clayline → What’s New in Clayline**.

When an update is ready, choose **Install Update**, then **Restart Now**. Clayline lets you [review unsaved projects](#closing-your-work) before it closes. **Later** finishes the update the next time you quit.

If you’re using a version older than 0.16.0, save your project, quit Clayline and [install the current app](#get-it-running) once. After that, updates happen in the app.
