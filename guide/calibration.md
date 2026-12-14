# Calibration

Try a single line or one pass of a gallery tile with your usual clay, pressure and speed. Change one setting at a time and print the same test again. It’s much easier to spot a difference that way.

## 1. Coil width

Measure the line of clay in a few places with callipers. Clayline assumes a 5 mm nozzle lays a 5 mm line. If yours lays a 6 mm line, enter **6 mm** as the coil width. Leave the nozzle size at **5 mm**.

- In **Draw in Clay**, open **04 Layers → Advanced** and choose **Measured**.
- In **Mesh Mode**, open **01 Printer → Advanced → Coil width**.

Clayline uses this measurement to space the lines, calculate how much they overlap and estimate clay use.

## 2. Clay flow

Start at **1.00** in **01 Printer → Clay flow**. If the coil is thin or breaks up, try **1.05**. If clay piles up or smears, try **0.95**. Print again before changing anything else.

**Clay flow** changes the amount of clay per millimetre of travel along a line. The spacing between lines stays the same.

## 3. First layer

If you print on a board, canvas or slab, set [Work surface above Z zero](printing.md#the-four-first-layer-settings) first. Then look at the first pass.

| What you see | What to try |
| --- | --- |
| The nozzle drags through a flattened line. | Raise **First layer height** a little. |
| The coil stays round and comes loose. | Lower **First layer height** a little. |
| The coil grips the surface and holds its shape. | Keep this setting for the next test. |

## Layer height

Once the first pass looks good, stack a few layers. The starting height is 30% of the nozzle diameter, or **1.5 mm** for a **5 mm** nozzle. A lower setting presses the layers closer together. A higher setting makes the individual coils more visible.
