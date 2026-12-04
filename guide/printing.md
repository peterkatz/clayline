# Printing

What the printer does with a Clayline file, and the four settings that decide how the first layer lands. Written for the PotterBot 10 XL, the printer Clayline is verified on. Other printers run their own start and end routines from their profiles.

<figure class="cl-photo cl-photo--tall" markdown>

![A PotterBot 10 XL at the end of a print: the nozzle lifted high above a tall twisted piece standing on a board clamped to the bed](images/prints/potterbot-finished-print.jpg)

<figcaption>A PotterBot 10 XL at the end of a print. The nozzle has lifted clear, and the board the piece printed on sits clamped to the bed.</figcaption>
</figure>

## What happens when you run the file

1. **Home.** The printer finds its zero on every axis.
2. **Move to the centre of the bed**, 20 mm up.
3. **Start charge.** The extruder pushes out a good-sized blob of clay right there, about 7 cc with the standard setting, so the barrel is under pressure before the first line. On a machine that has been sitting, this is what keeps the first layer from printing dry.
4. **Print.** The first layer runs at 30 mm per second, everything after it at 40. Travels between strokes run at the same 40, because faster travels tear the thread.
5. **Finish.** The nozzle lifts 150 mm, the extruder backs off a little to stop oozing, and the head parks at the front of the bed.

The blob and the lifted finish are part of every file. Plan a spot for the blob, turn it off with the start charge setting below, or use a **lead-in ring** under Start, which a new job in Mesh Mode starts with: where a ring can be laid, it moves the blob out beside the piece and lays a ring of clay around the piece before it begins.

## The four first-layer settings

All four live in the workflow. In Draw in Clay they're under 03 Layers and 06 Printer; in Mesh Mode under 02 Printer and coil.

**Work surface above Z zero.** If you print on a board, a canvas, or a slab rather than the bare bed, tell Clayline how high that surface sits above the printer's zero. Every height in the file is raised by this amount. Leave it at 0 for the bare bed. If your first layer scrapes or ploughs into the surface no matter what else you change, this is usually the setting that was missing.

**First layer height.** The nozzle height for the first pass only, above the work surface. It sets how hard the first coil is pressed down. Clayline starts it equal to the layer height, 1.5 mm for a 5 mm nozzle, which presses the coil to less than a third of its width. That grips well on a clean bed. On a soft canvas or with a stiff clay, a higher first layer, 3 or 4 mm, lets the coil sit up instead of smearing. It never changes the spacing of later layers.

**Start charge.** How much clay the printer pushes out over the bed centre before the first line, in the printer's own units. Blank uses the printer's normal amount, 3000 for the PotterBot. A smaller number makes a smaller blob. 0 skips it entirely, which is right when the barrel is already primed from the previous print. The setting is separate for the two modes.

**Start.** How the print begins. A new job in Mesh Mode starts with **Lead-in ring**, and a new drawing in Draw in Clay with **Pile at centre**; a project you saved keeps the start it was saved with. **Pile at centre** is the blob described above. **Lead-in ring** lays a loop of clay on the bed around the piece first and runs straight into the piece's first line without stopping, so the clay is flowing at full pressure when the piece starts; use it when your first lines come out thin or broken. The start charge is then pushed where the ring begins, outside the piece. **Ring laps** is how many times it goes round, and **Ring distance** how far it stands from the outside of the first layer, clay to clay. The ring is used only where the piece starts on its outside edge, so that it can run straight in. With 3 bottom layers or more the piece starts on its rim: the bottom layer on the bed lays its wall first and then its floor, and where that floor would otherwise begin in its middle it goes in on every other line and comes back out on the lines between. Where it cannot be laid whole this way it may leave a few tiny gaps where it turns back; the bottom layers above are laid whole over them, exactly as before, and so is the floor you see inside the pot. That needs supports off, a bottom in one piece, a **Fill overlap** of 0.1 or more, and a floor that can be laid this way; otherwise the piece starts from the pile. A piece that still starts inside, such as a single bottom layer, which begins in its middle, two bottom layers laid one at a time (on a mug, or with Alternate bottom direction on, see [Bottom layers](weave.md#06-inside-and-floor)), or a wall with a support base round it, starts from the pile as before, and Clayline tells you. So does a draped thread, and any drawing with **Protect the thread** on, wherever it starts: set Protect the thread to Off to use the ring in Draw in Clay. If the bed is too small the ring is pulled in closer or laid with fewer laps, and Clayline tells you that too. Cut the ring away when the piece is firm.

## Building height

In Draw in Clay, height comes from repeating passes. Each pass prints once and rises one layer height above the last. In Mesh Mode, the model's own height decides the layer count. **Stack height** in Before you print always tells you how tall the finished piece will be.

## Printing part of a pot

In Mesh Mode, **Print selected layers** under 07 Print prints a band of the wall on its own, moved down to sit on the bed. Use it to test a pattern with a few layers before committing to the whole form, or to reprint a section.

## Pausing between passes

In Draw in Clay, **Pause between passes** under 02 Passes holds the printer for that many seconds after every pass except the last. Give yourself enough time for whatever you do between passes, and check the pause in the preview readout.

## While it prints

Stay with the printer. Watch the first layer land, watch the clearance between the nozzle and the growing piece, and watch the travels, where the thread stops and restarts. Ceramic printers and clay vary from one print to the next, so some trial and error is normal; adjust speed and flow on the machine as you go.

<figure class="cl-photo cl-photo--tall" markdown>

![A rippled bottle on the printer bed with the nozzle just above its narrowing neck](images/prints/bottle-neck-printing.jpg)

<figcaption>A bottle closing in on its neck. As the wall leans in, watch the clearance between the nozzle and the shoulder below it.</figcaption>
</figure>
