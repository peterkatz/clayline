# Install Clayline {#install}

## What you need

Clayline runs on **Apple silicon Macs** (M1 or newer) with **macOS 14 or later**. You can design a piece and preview a print offline. You don’t need an account or a printer to try it.

## Get it running

1. [Download the latest release](https://github.com/peterkatz/clayline/releases/latest). Under **Assets**, choose the Clayline app zip. The source code archives are for developers.
2. Double-click the zip in **Downloads**.
3. Open **Clayline** and choose **Move to Applications**. You can also drag the app into **Applications** yourself.

If you already have a copy in Applications, **Move to Applications** puts the old app in the Trash. Your saved projects stay where you put them. If macOS asks for access to Downloads, Clayline uses it to remove the extra copy. You can decline and delete that copy yourself.

## Try an example first

1. Choose **Draw in Clay** at the top of the window.
2. Open **02 Design → Browse the gallery**. For a flower tile, choose **Hand-Tile Tracings → petal-flower.svg**.
3. Click **Slice job**. This calculates the path the nozzle will follow.
4. Switch from **2D plan** to **3D toolpath**. Drag the slider below the preview to see where each line starts and ends.

![The Petal flower drawing with its print time and clay estimate](images/petal-flower-sliced.png)

## The studio at a glance

In **Draw in Clay** and **Mesh Mode**, the settings are on the left. The preview is in the middle. After slicing, **Before you print** on the right shows estimated print time, clay use and any issues to check.

In **Tessellations**, use **Wall**, **Tiles**, **Surface** and **Print** to lay out a wall. Click a tile to see its details on the right. Choose **Review & save** when you’re ready to make the files.

The **mm / in** switch changes the units you see. To change how you pan, zoom or turn a model, open **Clayline → Settings…**. With the 3Dconnexion driver installed, a 3D mouse can also move the view.

## Try Images on a model

1. Switch to **Mesh Mode**. Choose **Shape Maker → Vase → Done** or open an STL, OBJ, PLY or 3MF file.
2. Check the size and click **Slice form**.
3. Open **Edit Images…** and pick a picture. Choose **Repeat** to wrap it around the pot or **Place once** to stamp it in one spot.
4. Change **Depth** and turn the pot to see the result. Choose **Done**. Press **Command-S** to save the model, artwork and settings together.

[More about placing images](weave.md#05-images)

## Choose your printer

Open **01 Printer** in Draw in Clay or Mesh Mode. In Tessellations, open **Print → Printer**. Select your machine and nozzle.

The printer profile sets the bed size, available nozzles, speeds and the commands that start and end a print.

- **PotterBot 10 XL · verified** has been tested on that printer.
- **Community specs** means the settings come from published specifications. Compare them with your machine and [print a small test](calibration.md) first.

## Getting a file to the printer

| What you want to do | Which command to use |
| --- | --- |
| Keep working on the piece later | **File → Save Project…** (Command-S) saves a Clayline project. |
| Print a drawing or vessel | After slicing, choose **Download G-code** or **File → Export G-code…** (Shift-Command-E). |
| Save the tiles for a wall | Choose **Review & save** in [Tessellations](tessellations.md#saving-the-tiles). |
| Use the shape in another 3D app | Choose **File → Export Mesh…**. **Designed surface** shows the shape without layer lines. **Printed coils** includes the layers after slicing. |

Clayline saves the print file on your Mac. [Check the first layer](printing.md#before-you-print), then transfer the file to the printer as you normally would.

## Updating Clayline

Choose **Clayline → Check for Updates…** or allow automatic checks when Clayline asks on its second launch. To read the release notes, choose **Clayline → What’s New in Clayline**.

Choose **Install Update**, save your work with **Command-S**, then choose **Restart Now**. **Later** finishes the update the next time you quit.

If you’re using a version older than 0.16.0, save your project, quit Clayline and [install the current app](#get-it-running) once. Subsequent updates happen in the app.
