# Printing

Clayline saves a file called **G-code**. It tells the printer where to move the nozzle and how much clay to push out. You decide when to transfer the file and start the print.

## Before you print

1. Check the [printer and nozzle](install.md#choose-your-printer) against your machine. Clayline checks the file against the selected profile. It can’t measure what’s on your printer.
2. If you print on a board, canvas or slab, check **Work surface above Z zero**. The first coil should land on that surface.
3. In the preview, drag the slider through the first layer and any moves between separate lines. Select an item in **Before you print** to see the spot it refers to.
4. Stay with the printer and keep its stop control within reach.

## The four first-layer settings

In Mesh Mode, open **01 Printer**. In Draw in Clay, look in **01 Printer** and **04 Layers**.

| Setting | What it changes |
| --- | --- |
| **Work surface above Z zero** | Raises the whole print. Enter the distance from the printer’s zero to the top of your work surface. Leave it at 0 if the nozzle is already zeroed there. |
| **First layer height** | Sets the gap above that surface for the first pass. Raise it if the clay smears. Lower it if the coil stays round and won’t stick. Later layers keep their usual spacing. |
| **Start charge** | Primes the nozzle. Leave it blank for the printer default, use a smaller number for a smaller pile, or enter 0 if the barrel is already primed. Draw in Clay and Mesh Mode remember separate values. |
| **Start** | Choose where the first clay lands. **Pile at centre** starts in the middle of the bed. **Lead-in ring** starts outside the piece. |

For example, if the top of a board is 8 mm above zero and **First layer height** is 1.5 mm, the first pass runs at 9.5 mm. Changing **First layer height** alone won’t account for the board.

### When to use a lead-in ring

If the first few centimetres come out thin or broken, try **Lead-in ring**. The nozzle makes a loop around the piece to get the clay flowing, then continues straight into the first line. Trim the loop away once the clay firms up.

**Ring laps** sets the number of loops. **Ring distance** sets the gap between the ring and the piece, measured from clay to clay. If space is tight, Clayline moves the ring in or uses fewer laps. Check the preview before saving.

- **Mesh Mode** starts with a ring. The first line needs to begin at the outside edge. On a hollow vessel, try [three bottom layers](weave.md#06-inside-and-floor), **Fill overlap** of at least 0.1 and supports off. If the floor is one piece and the path fits, the nozzle prints the wall first, then fills the bottom. The first pass may leave small gaps at the turns. The next layers cover them.
- **Draw in Clay** starts with a pile. A ring needs a drawing that starts on its outer edge, with drape and **Protect the thread** both off.

If the path has to start inside the piece, Clayline uses the pile and tells you why. This can happen with a single bottom layer, two separately printed bottom layers or a support base. Saved projects keep their original start setting.

## What happens when you run the file

On a **PotterBot 10 XL** with the default settings, the printer finds its zero and moves to the centre of the bed, 20 mm up. It primes at the centre or at the start of the ring. The default charge of 3000 is about 7 cc of clay.

The first layer runs at 30 mm per second. Later layers and moves between strokes run at 40 mm per second. At the end, the nozzle lifts 150 mm, the extruder backs off and the head parks at the front. Other profiles use their own start and end commands.

<figure class="cl-photo cl-photo--tall" markdown>

![A twisted pot on a board clamped to a PotterBot bed, with the nozzle above the rim](images/prints/potterbot-finished-print.jpg)

<figcaption>At the end of this print the nozzle has lifted clear of the pot.</figcaption>
</figure>

## Building height

In **Draw in Clay**, each pass adds a layer. In **Mesh Mode**, Clayline divides the model’s height into layers. Look for **Stack height** in **Before you print** to check the planned height.

## Printing part of a pot

Use **Mesh Mode → 08 Print → Print selected layers** to try a few layers of a pattern. Clayline moves the section down to the bed so you can print it on its own.

## Pausing between passes

In **Draw in Clay → 03 Passes**, set **Pause between passes** in seconds. The printer waits after each pass except the last.

## While it prints

Watch the first coil and the places where the nozzle stops and starts again. If the clay piles up or the line breaks, try a [small flow adjustment](calibration.md#2-clay-flow).

With **Drape**, the preview shows the nozzle’s path. The falling clay can stretch and land somewhere else. Watch the gap between the nozzle and the piece as it grows.

<figure class="cl-photo cl-photo--tall" markdown>

![Nozzle above the narrow neck of a rippled bottle](images/prints/bottle-neck-printing.jpg)

<figcaption>On a bottle, check that the nozzle clears the shoulder as it moves in toward the neck.</figcaption>
</figure>
