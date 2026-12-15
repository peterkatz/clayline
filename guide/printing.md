# Printing

You print from a **G-code** file, which is a list of moves: where to take the nozzle, and how much clay to push out along the way. Saving that file is as far as Clayline goes. You carry it to the printer as you normally would, and you decide when to press start.

Most of this page is about the first layer. If the first line of clay doesn’t land and stick, nothing printed on top of it will be right.

## Before you print

1. Compare [01 Printer](install.md#choose-your-printer) with the machine in front of you. The file is only checked against the profile you picked, and no software can see which nozzle is actually fitted.
2. If there’s a board, canvas or slab on the bed, enter its height in [Work surface above Z zero](#the-four-first-layer-settings). Leave it out and the first line is aimed at the bed underneath, so the nozzle drags through whatever is on top.
3. Drag the slider under the preview through the first layer and through every move between separate lines. Those moves are where the clay has to stop and start again. If **Before you print** lists something, select it to see the spot it means.
4. Stay with the printer, with its stop control in reach. The file has been checked against a profile. It knows nothing about how your clay is behaving today or what the nozzle might hit.

## The four first-layer settings

In Mesh Mode all four are under **01 Printer**. In Draw in Clay, **Start charge** and **Start** are under **01 Printer** and the two heights are under **04 Layers**.

**Work surface above Z zero** is the height of whatever you print on, measured from the printer’s zero to the top of the board, canvas or slab. The whole print rises by that amount. Leave it at 0 if you print on the bare bed, or if you’ve already zeroed the nozzle on top of the board. When a first layer scrapes no matter what else you change, this is usually the setting that was missed.

**First layer height** is the gap between the nozzle and that surface, on the first pass only. It decides how hard the first line gets pressed down, and it starts out equal to the layer height: 1.5 mm for a 5 mm nozzle. Raise it if the clay smears or the nozzle drags through the line. Lower it if the line stays round and comes loose. The layers above keep their usual spacing either way.

The two heights add up. If the top of your board is 8 mm above zero and **First layer height** is 1.5 mm, the first pass runs at 9.5 mm. Changing **First layer height** on its own will never make up for the board.

**Start charge** is the clay the printer pushes out before the first line, so that the barrel is under pressure when the piece begins. Leave it blank for the printer’s normal amount. On the PotterBot 10 XL that is 3000, about 7 cc, and it leaves a pile you have to plan a spot for. Type a smaller number for a smaller pile, or 0 when the barrel is still primed from the print before. Be careful about going low on a printer that has been sitting. I tried 100 on my PotterBot, which is about a quarter of a cc, and every print started with nothing coming out of the nozzle. Draw in Clay and Mesh Mode each remember their own value.

**Start** chooses where that first clay lands. **Pile at centre** drops it in the middle of the bed. **Lead-in ring** puts it outside the piece.

### When to use a lead-in ring

If the first lines of a print come out thin or broken, the barrel was still building pressure when the piece started. A lead-in ring gives it somewhere else to do that. The nozzle lays a loop of clay around the piece and runs straight from the loop into the first line without stopping, so the clay is already flowing when it counts. The start charge moves out to where the ring begins. Cut the ring away once the clay firms up.

**Ring laps** is how many times the nozzle goes round, starting at 2. **Ring distance** is the gap between the ring and the piece, measured from clay to clay, starting at 15 mm. A ring that won’t fit on the bed gets pulled in closer, then loses laps, and a note tells you which. If it still won’t fit, the print starts from the pile. Look at the preview before you save.

A ring can only run into a line that starts on the outside edge of the piece. That one rule decides whether you get one.

- **Mesh Mode** uses a ring unless you change it. A hollow vessel starts on its outside edge when it has [three bottom layers or more](weave.md#06-inside-and-floor), a **Fill overlap** of at least 0.1, supports off and a floor in one piece. The nozzle then lays the wall first and fills in the floor after it. That first floor can show small gaps where the nozzle turns back; the layers above cover them.
- **Draw in Clay** uses the pile unless you change it. A ring there needs a drawing that starts on its outer edge, with **Drape** and **Protect the thread** both off.

When the path has to start inside the piece, the print starts from the pile instead and a note tells you why. That happens with a single bottom layer, with two bottom layers printed separately, and with a support base. A project you saved keeps the start it was saved with.

## What happens when you run the file

I developed Clayline on a PotterBot 10 XL, so that is the machine I can describe exactly. With the default settings:

1. The printer finds its zero, then moves to the middle of the bed, 20 mm up.
2. It pushes out the start charge there, or where the ring begins if you chose one.
3. The first layer prints at 30 mm per second and everything after it at 40. Moves between lines run at 40 too. They used to be faster, and on my first clay print the fast moves tore the line of clay.
4. At the end the nozzle lifts 150 mm, the extruder backs off a little so the clay doesn’t ooze, and the head parks at the front of the bed. It backs off only a little on purpose. An earlier version pulled all the way back, and the next print ran dry for its first 30 to 40 seconds.

Other printer profiles run their own start and end commands.

<figure class="cl-photo cl-photo--tall" markdown>

![A twisted pot on a board clamped to a PotterBot bed, with the nozzle above the rim](images/prints/potterbot-finished-print.jpg)

<figcaption>At the end of this print the nozzle has lifted clear of the pot.</figcaption>
</figure>

## Building height

In **Draw in Clay**, height comes from passes: each pass adds one layer on top of the last. In **Mesh Mode**, the model’s own height decides how many layers there are. Either way, **Stack height** in **Before you print** gives the planned height of the piece.

## Printing part of a pot

To try a pattern without spending clay on the whole form, use **Mesh Mode → 08 Print → Print selected layers**. Only that band prints, moved down so it sits on the bed. A band that starts above layer 1 prints without a bottom.

## Pausing between passes

In **Draw in Clay → 03 Passes**, **Pause between passes** holds the printer for the number of seconds you enter, after every pass except the last. Use it when you need a look at the piece or a canvas change between passes, and give yourself enough time for whatever that takes.

## While it prints

Watch the first line land, then watch the places where the nozzle stops and starts again. If clay piles up there or the line breaks, a [small change in clay flow](calibration.md#2-clay-flow) is the first thing to try. Printers and clay vary from one print to the next, so some trial and error is normal.

With **Drape**, the preview shows the path of the nozzle. It can’t show where the clay lands, because a falling line of clay stretches and can come down somewhere else. Keep an eye on the gap between the nozzle and the piece as the piece grows.

<figure class="cl-photo cl-photo--tall" markdown>

![Nozzle above the narrow neck of a rippled bottle](images/prints/bottle-neck-printing.jpg)

<figcaption>On a bottle, check that the nozzle clears the shoulder as it moves in toward the neck.</figcaption>
</figure>
