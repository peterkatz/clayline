# Calibration

The starting numbers are reasonable guesses. Your clay, your pressure and your speed decide the real ones, and three measurements get you most of the way there.

For each one, print a single line or one pass of a gallery tile with your usual clay, pressure and speed. Change one setting at a time and print the same test again, so you can tell which change made the difference.

## 1. Coil width

Measure the line of clay in a few places with callipers. The starting assumption is that a 5 mm nozzle lays a 5 mm line. If yours lays a 6 mm line, enter **6 mm** as the coil width and leave the nozzle size at **5 mm**.

- In **Draw in Clay**, open **04 Layers → Advanced** and choose **Measured**.
- In **Mesh Mode**, open **01 Printer → Advanced → Coil width**.

This number matters more than it looks. The spacing between lines, how much they overlap and the estimate of the clay a piece will use all follow from it.

## 2. Clay flow

Start at **1.00** in **01 Printer → Clay flow**. If the line is thin or breaks up, try **1.05**. If clay piles up or smears, try **0.95**. Print again before you change anything else.

**Clay flow** changes how much clay is pushed out per millimetre of travel along a line. It doesn’t change the spacing between lines, so a design laid out for a 5 mm line stays laid out for a 5 mm line.

## 3. First layer

If you print on a board, canvas or slab, set [Work surface above Z zero](printing.md#the-four-first-layer-settings) first. Then print the first pass on its own and look at it.

A line that has been flattened, with the nozzle dragging through it, means the first layer is too low: raise **First layer height** a little. A line that sits up round and comes loose means it’s too high, so lower it a little. When the line grips the surface and still holds its shape, keep that setting for the next test.

## Layer height

Once the first pass looks good, stack a few layers. The starting height is 30% of the nozzle diameter, or **1.5 mm** for a **5 mm** nozzle. A lower setting presses the layers closer together. A higher one builds the piece in fewer layers and leaves each layer more visible.
