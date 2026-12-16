# Glossary

## Files and previews

| Term | Meaning |
| --- | --- |
| Clayline project | A **.clayline** file you can reopen to change the design or settings. |
| G-code | The print file. It contains commands for the printer, including nozzle moves and how much clay to push out. |
| SVG | A drawing made of lines and shapes. Illustrator, Inkscape and Affinity Designer can save this format. |
| Mesh | The surface of a 3D model. Clayline opens STL, OBJ, PLY and 3MF files. |
| Slice | Calculate the path for each layer of a print. |
| Toolpath | The route the nozzle follows. |
| Before you print | The panel that shows print time, clay use, travel moves and warnings after slicing. |

## Clay and layers

| Term | Meaning |
| --- | --- |
| Coil or bead | Potters’ and printers’ words for a line of clay laid down by the nozzle. This guide says “line”, and keeps “coil” for setting names such as **Coil width** and for clay that really is wound, as in Vase mode. [Measure its width](calibration.md#1-coil-width) to get the spacing right. |
| Clay flow | How much clay comes out per millimetre of line. **1.00** is the starting amount. **1.10** adds 10%. |
| Work surface above Z zero | Distance from the printer’s zero height to the top of the surface you’re printing on. |
| First layer height | Gap between the nozzle and the work surface on the first pass. |
| Layer height | Distance the nozzle rises between layers. A 5 mm nozzle starts with 1.5 mm layers. |
| Squish | How much a line of clay flattens as it lands. |
| Side-by-side join | How much two neighbouring lines overlap. A 20% join on a 5 mm line is 1 mm. |
| Start charge | Clay pushed out before the first line to prime the nozzle. |
| E | The printer’s extrusion measurement. The PotterBot 10 XL normally starts with a charge of 3000 E. |
| Lead-in ring | A loop around the piece that feeds into the first line. It gives the clay time to start flowing. |

## Draw in Clay

| Term | Meaning |
| --- | --- |
| Pass | One run through a drawing. Repeat a pass to build height. |
| Calibrated | The nozzle follows the set layer height as it lays each line. |
| Drape | The nozzle rides higher and lets clay fall in loose loops. |
| Stroke | A continuous line of clay, from the first drop to the next lift. |
| Travel | A move between strokes. Clay normally stops flowing for the move. In Mesh Mode you can choose **Keep clay flowing on crossings**. |
| Join or weld | Two nearby line ends meet at one point so the nozzle can continue without lifting. |
| Draw touching rings in one stroke | The nozzle moves between rings at the points where they touch. |

## Mesh Mode

| Term | Meaning |
| --- | --- |
| Shape Maker | The editor where you choose the [outlines at the foot and rim](weave.md#shape-the-wall-and-rim) and draw the side of the pot (the profile). |
| Foot and rim | The outlines at the bottom and top of the pot. **Match foot** keeps them alike. |
| Transition | The part of the wall where the foot outline changes into the rim outline. **Start** and **End** are measured as percentages of the height. |
| Curve handles | The [green squares](weave.md#make-a-longer-curve) that control how the wall bends above and below a dot. |
| Twist | How far the outline turns between the base and the rim. |
| Turntable | The [controls for turning, tilting and resizing the whole piece](weave.md#open-and-place-a-model). Click the piece in **Form preview** before slicing. |
| Ring | One horizontal slice through a wall. |
| Seam | Where a new layer starts. **Chained** groups the starts, **Scatter** spreads them out and **Pinned** fixes their position. |
| Vase mode | One continuous coil climbs the wall without a seam between layers. |
| Weave | A repeating wave that moves the nozzle in and out to make ridges and grooves. |
| Depth or amplitude | How far a weave or image pushes the wall in and out. |
| Spacing or wavelength | Distance from the top of one ridge to the next. |
| Base layer shift | How far the wave moves each layer. Zero lines the ridges up. Half a cycle puts each ridge over a groove. |
| Wave skew | Narrows one part of a wave and widens the other. Zero keeps the original shape. |

## Tessellations

| Term | Meaning |
| --- | --- |
| Relief | A raised design on a flat background. Clayline can divide one relief among many tiles. |
| Cleat | A wall rail with a sloping top edge. A groove on the back of a tile hooks over it. |
| Shrinkage | How much a piece gets smaller from wet clay to fired clay. Enter the measured percentage so Clayline can enlarge each tile before printing. |
