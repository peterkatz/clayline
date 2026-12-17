<div id="weave-mesh" aria-hidden="true"></div>

# Mesh Mode {#mesh-mode}

Mesh Mode lets you create and work with 3D objects like cups, bowls, vases or even sculptures. Build the shape in Clayline with **Shape Maker**, or open a 3D model you already have.

## The idea {#what-mesh-mode-does}

A printed pot goes up the way a coil pot does by hand: one ring of clay on top of another. Slicing is the step that turns a shape into those rings. It cuts the shape into level slices, one for each layer, and the nozzle traces the outline of each slice in turn.

A few things follow from that.

The wall is one line of clay thick. The shape you see is a skin, and the inside is empty unless you ask for a bottom or a fill.

Every ring has to sit on the one below it. Clay can lean out a little from layer to layer but not far, so a wall that flares quickly needs support under it, and a very narrow first ring has little to stand on.

Pattern is the wall itself, moved. A **Weave** swings the nozzle in and out as it goes round, along a wave you shape, and an **Image** does the same with the light and dark areas of a picture. What shows on the pot depends on how each ring’s wave sits on the one below. Line the peaks up and you get straight ribs. The two pots here show the other possibilities.

<div class="cl-pair" markdown>

<figure markdown>

![A freshly printed vessel with diagonal ridges](images/prints/spiral-vessel-greenware.jpg)

<figcaption>Shift the same wave a little each layer for a spiral.</figcaption>
</figure>

<figure markdown>

![A freshly printed vase with a woven texture](images/prints/woven-vase-greenware.jpg)

<figcaption>Shift it half a wave each layer for a weave.</figcaption>
</figure>

</div>

The printer can climb in two ways. Layer by layer, it finishes a ring, steps up and starts the next, and you choose where those starts fall. In **Vase mode** it climbs steadily in one continuous coil, with no seam at all.

## Make the star vase {#shape-maker}

This builds a vase, gives it spiral ribs and saves the file for the printer.

1. Choose **Mesh Mode → Shape Maker**. On the left, choose **Star** under **Foot** and leave **Match foot** on. On the right, choose **Vase** for the wall, the shape seen from the side.
2. Set **Twist** to **48°** so the star turns as it rises. Drag a dot on the right to change the curve of the wall, and pull the green arrow up to make the vase taller.
3. Leave **Add a bottom** on for three layers of clay, or switch it off for an open base. Choose **Bottom** above the vase to look underneath, then click **Done**.

![Shape Maker with a five-pointed footprint, a vase profile and 48 degrees of twist](images/shape-maker.png)

<div class="cl-pair" markdown>

<figure markdown>

![The star vase seen from below with clay covering the base](images/bottom-on.png)

<figcaption>The default three-layer bottom</figcaption>
</figure>

<figure markdown>

![The same vase seen from below with an opening through the centre](images/bottom-off.png)

<figcaption>The same vase with the bottom switched off</figcaption>
</figure>

</div>

4. Check [where the vase sits on the bed](#open-and-place-a-model), then click **Slice form**. Drag empty space to look at it from every side. This is the plain shape, cut into rings.
5. Now the ribs. Choose **Edit Weaves… → Wave** and select **Sine** in **Edit shape & points**. Set **Depth** to **1.1 mm**, **Spacing** to **26 mm** and **Base layer shift** to **−0.018 cycles**, and turn on **Keep wave count through tapers**. That small shift puts each ring’s wave slightly to one side of the one below, which is what turns ribs into a spiral. Choose **Done**.

![A five-pointed star vase with spiralling ribs in the print preview](images/woven-vase.png)

6. Read **Before you print** for the time, the weight of clay and any warnings. Press **Command-S** to save the project, then choose **Download G-code** for the file the printer reads. [Go over the first layer](printing.md#before-you-print) before you take it to the printer.

To change the shape later, choose **Edit in Shape Maker**. The vase keeps its position, weaves and images. **Cancel** discards the draft, and after **Done** a single **Undo** in Mesh Mode takes the whole edit back. Once a form is sliced, any change to a weave or image updates the print path by itself.

## Using the controls

Click a numbered heading to open or close that section. Closing a section keeps its settings active, and each mode remembers which sections you left open.

To enter an exact value, click the number beside a slider. Press Enter or click elsewhere to apply it. Escape cancels. If a number falls outside the allowed range, the previous value stays in place. Switch between **mm** and **in** in the toolbar.

In **Weaves** and **Images**, you can type a larger value than the slider shows for spacing, depth or picture size, and the slider expands to include it.

## Settings, panel by panel {#the-workflow-top-to-bottom}

From here down the page is reference, with one section for each numbered panel. Look up the one you’re working in.

### 01 Printer

Choose [your printer and nozzle](install.md#choose-your-printer). The first layer has its own settings for the [work surface, start charge and lead-in ring](printing.md#the-four-first-layer-settings), and they’re worth getting right before anything else here.

| Setting | What it changes |
| --- | --- |
| **Nozzle opening** | The nozzle you fitted. Coil width and layer height follow it until you enter your own. |
| **Layer height** | **AUTO** uses 30% of the nozzle diameter. Enter your own height or click **AUTO** to go back. |
| **First layer height** | The gap above the work surface on the first pass, which sets how hard the first line is pressed down. |
| **Coil width** under **Advanced** | Enter the width of a [test line](calibration.md#1-coil-width) if it differs from the nozzle opening. |
| **Clay flow** | Changes the amount of clay along the whole path. |
| **Keep clay flowing on crossings** | Starts on. The printer keeps pushing clay while the nozzle lifts and crosses a gap, so the next line starts at full pressure. It leaves a little clay along each crossing; turn it off if you would sooner stop the flow during those moves. |

### 02 Form

![Empty Mesh Mode workspace with Shape Maker, Open model and Open project](images/weave-empty.png)

Once you have a form on the bed, **Edit Weaves…** and **Edit Images…** appear in the toolbar.

#### Shape the wall and rim

In [Shape Maker](#shape-maker), **Foot** sets the outline at the base. With **Match foot** on, the **Rim** follows it. Choose a different rim to let the two ends change independently. You can also turn off **Match foot** to start with the same shape at both ends, then adjust just one end. Turn it back on to use the foot all the way up.

Try **Star** for the foot, **Triangle** for the rim and **Vase** for the wall. Set **Start** to **15%** and **End** to **94%**. The bottom 15% stays star-shaped. The points soften as the pot rises until the top 6% is triangular. The five little outlines show the change from bottom to top. Set **Twist** to **18°** to match the picture, or choose **Circle** under **Rim** to try a round opening on the same base.

![A five-pointed star becoming a triangular rim, with green curve handles on the shoulder, in Dark appearance](images/shape-maker-transition.png)

**Try an editable example.** Download [Star to Triangle](examples/star-to-triangle.clayline){ download="star-to-triangle.clayline" }, [Star to Circle](examples/star-to-circle.clayline){ download="star-to-circle.clayline" } or [Flower to Star](examples/flower-to-star.clayline){ download="flower-to-star.clayline" }. In Clayline 0.30.0 or later, choose **Open project…**, select the `.clayline` file and click **Edit in Shape Maker**. Each example starts unsliced. Check your printer and nozzle settings before slicing.

- **Start** and **End** are percentages of the height. Keep them at least ten percentage points apart. For a gradual change along the whole wall, use **0%** and **100%**.
- **Twist** turns the form as it rises. You can add it to any change of outline.
- **Top** looks into the rim. **Bottom** shows the foot. The cone’s top and the vessel’s bottom are set independently.
- **Diameter** is the diameter of a circle around the widest part, so a star or polygon may take up less of the bed than the number suggests.

#### Customize a foot or rim

Click **Customize…** beside **Foot** or **Rim** to edit the current outline. Try it on the [Star to Triangle](examples/star-to-triangle.clayline){ download="star-to-triangle.clayline" } project. Choose **Edit in Shape Maker**, click **Customize…** beside **Rim** and switch the preview to **Top**. Pull the dot in the middle of one side a little toward the center. With **Repeat on all 3 sides** checked, the three sides bow inward together and the corners stay put. Uncheck it to change just one side.

![Customize rim with the three sides of a triangle bowed inward and the vessel shown from above](images/shape-maker-customize.png)

Drag the green squares to bend the curve at a dot. Hold **Option** on Mac or **Alt** in the browser to move one square independently. Click the outline to add a dot, or select a dot and press **Delete** to remove it. Keep the outline around the center without folding it back on itself.

**Apply** brings the outline back to Shape Maker. **Cancel** leaves it as it was. With **Match foot** on, editing the foot changes both ends. Applying a change to the rim unlinks it. Choose **Done** and save the project. **Customize…** opens your points and handles again, even after you reopen the project.

If you share the project, use Clayline 0.33.0 or later to edit its custom outlines. Earlier versions can open the mesh.

#### Make a longer curve

Choose **Wall shape** to start with a side profile and a height. Drag a dot sideways to change the width there, or up and down to move it along the wall. For a precise position, type **Diameter here** and **From base**. The base and rim stay at the two ends.

Select a dot on the belly. Pull its upper green square up and sideways to shape the shoulder. The lower square controls the bend toward the foot. With **Linked** on, the other square turns with you for a smooth curve. The widest part can now fall between dots. **Diameter** includes that extra width.

![Flower to Star in Dark appearance, with two linked handles angled across the shoulder of a fluted bottle](images/shape-maker-handles.png)

In [Flower to Star](examples/flower-to-star.clayline){ download="flower-to-star.clayline" }, click the third dot up from the base. Pull the upper square toward the neck, then back toward the outside of the bottle. Watch how the shoulder rounds out while the dot stays put.

Hold **Option** on Mac or **Alt** in the browser while dragging to bend just one side. You can also click **Linked** to split the handles. They stay independent until you click **Split** to join them again. **Auto curve** restores the automatic bend at the selected dot.

For a broader sweep, select an intermediate dot and press **Delete** or **Backspace**. Lengthen the bend with the **Above** and **Below** sliders or type the vertical distances. These controls still work when dots are too close together to show both squares.

To shorten a pot, select the top dot and press **Delete** or click **Remove point**. The next dot down becomes the rim and stays selected. You can trim again until only the base and one top dot remain. Removing a closed tip opens the cone at the dot below. The minimum height and diameter are 10 mm.

Pull either edge of the profile between dots to add a bend in one gesture. **+ Point** splits the longest section. Use the arrow keys on a dot or square for small adjustments, or hold Shift for larger steps. **Undo** takes back one edit at a time, including a deleted point and its handles.

#### Open or close a cone

Choose **Cone**. It starts with an opening. **Closed top** brings it to a point, and **Open top** restores the previous rim size. This works on a circle, a star or any other footprint.

![A circular cone in Shape Maker with Closed top selected](images/shape-maker-cone.png)

A line of clay has width, so the last turn reaches the centre a little below the tip, and the texture is reduced near the point. Look in **Before you print** for the finishing height. In this example, a 120 mm cone printed with a 5 mm line closes at 112.5 mm.

![The sliced cone with its finishing height under Before you print](images/closed-cone.png)

#### Open and place a model

Open or drop an **STL, OBJ, PLY or 3MF** into **02 Form**, then check [the size shown under the file name](images/weave-loaded.png). Clayline reads the file in millimetres. If a model drawn in inches comes in tiny, use the suggested 25.4× conversion or type the intended height.

Before slicing, click the piece in **Form preview** to show the turntable. Try it with [Flower to Star](examples/flower-to-star.clayline){ download="flower-to-star.clayline" } or a vase you’ve made in Shape Maker.

After slicing, choose **Rotate & resize** where **Slice form** was. The turntable opens with your piece selected. If you haven’t changed anything, **Back to print path** or **Esc** returns to the same slice. After moving, turning or resizing the piece, choose **Slice form** again.

![Flower to Star selected in Form preview with Turn, Tilt X, Tilt Y and the height gauge](images/turntable.png)

- Drag the body of the vase to move it across the bed. Drag empty space to look around it while leaving it in place.
- With **Turn** selected, drag the angle left or right to spin the vase in place.
- Choose **Tilt X** to tip it forward or back, or **Tilt Y** to tip it sideways. Drag the angle up or down.
- Drag the height gauge beside the vase up to make it taller or down to make it shorter. The width and depth change in proportion. Use **mm / in** to change units, or type an exact height in **02 Form**.

The dial snaps as you get close to 15°, 30°, 45° and so on. For fixed 15° steps, start dragging the angle, then hold **Shift**. For small adjustments, click the angle or height, or use **Tab** to reach it, then press the arrow keys.

![Flower to Star in Dark appearance with Tilt X selected and the angle at −15°](images/turntable-tilt.png)

Try **Tilt X** on the upright bottle. Drag the angle up to **−15°**. The gauge now reads **181.7 mm** because it measures from the bed to the highest point of the tilted rim. Press **Esc** before letting go to stand the bottle up again. If you’ve already let go, choose **Undo**.

| To do this | Use |
| --- | --- |
| Put a particular face on the bed | Click **Lay flat…**, turn the view and point at the face. Click the highlighted area or press Esc to cancel. Selecting the top turns the model over. |
| Correct a tilted base | **Flatten base** uses a flat face within 30° of the bottom. If none is available, choose **Lay flat…**. |
| Correct a sideways model | Change **Advanced → Up axis**. If the sliced rings look like a tangled contour map, this is the cause. For a Rhino export, try **Y up**. |
| Move by an exact distance or angle | Open **Advanced** for offsets and rotations around each axis. **Reset placement** restores the file’s position. |
| Stretch in one direction | Change **Width ×**, **Depth ×** or **Height ×**. If you set an exact height on the size line, that height stays fixed, and **Height ×** changes how wide the piece is at that height instead. |
| Remove the piece | **Remove** clears the model and its placement. **Undo** brings it back. |

Read the note under the model’s name, which reports holes, tilt and how the piece meets the bed. A first ring narrower than four coil widths may not stay put.

#### Reopen a print file

If you have the **.clayline** project, open that, because it still holds the original model and textures. If all you have is G-code, drop it into **02 Form**.

- **A Clayline print file** restores its settings. If the bed is empty, the printed surface is rebuilt where possible. The pattern is already part of that surface, so the weaves switch off to avoid laying it on twice. Choose the original model under the name to change the layer height or rework the pattern.
- **A print with separate pieces or a continuous spiral** may need the original model. Its name is shown when available. When you reopen an older vase with its model, the path is recalculated with the current [base transition](#how-the-bottom-prints), so keep the original G-code if you need the exact earlier path.
- **A file from another slicer** is rebuilt from the outer wall of each layer. The summary tells you what was left out: skipped fill, extra perimeters and skirts.

### 03 Wall

A layered wall starts each layer somewhere, and **Layer seam** chooses where. **Chained** keeps the starts close together, **Scatter** spreads them around the piece and **Pinned** holds them at an angle you choose.

For a wall with no layer seams at all, choose **Vase mode · spiral rise**. The nozzle climbs in one continuous coil, and two more options appear.

- **Z-blend** lets the coil follow an uneven rim. Faded sections of the model show the parts the coil can’t reach, which won’t print.
- **Finish with a level rim** fades out the wave and ends with one flat turn.

On tight, rounded bends, a deep weave can turn the nozzle back on itself. In Vase mode, the depth drops at those spots automatically and the rest of the pattern keeps its original depth.

### Editing surfaces {#surface-editors}

Open **Edit Weaves…** or **Edit Images…** from the toolbar or the matching section on the left. You can combine up to three weaves and three images, so a long slow wave can carry a fine one. Select the one you want to edit in the list, and click its eye to hide it for a moment.

Use **Form** to see all the effects together. **Show plain** lets you compare them with the original shape. **Done** returns you to Mesh Mode. You can undo changes inside the editor and after you return.

#### Clay flow

A pattern doesn’t have to move the wall. It can also change how much clay goes down. Select **Clay flow** and drag a point on the graph up for more clay or down for less. The graph covers one repeat of the pattern.

| Control | What it does |
| --- | --- |
| **Flat** | Keeps flow even across the repeat. |
| **Ridge boost** or **Trough boost** | Adds clay at the peaks or in the grooves. Extra clay in a groove rounds it into a soft bead where it would otherwise crease. |
| **Phase** | Moves the boost along the wave. Half a cycle moves it from a peak to a groove. |
| **Flow on lobes** and **Flow in coves** | Change flow where the form bulges out or curves inward. |

![Hex Truchet on a flower vase with Ridge boost and a combined flow scale](images/edit-images-flow.png)

After slicing, **Shade by flow** shows how all the active weaves and images affect the flow together. An even pattern keeps the usual clay finish, even when extra clay goes into the first layer or the flow is reduced at the start of a spiral.

When the flow varies, dark brown marks the lowest flow, orange the middle and pale cream the highest, and the scale below the form gives the actual multipliers. While **Updating flow…** appears, the colours still show the last preview. Switching the colours off changes only the preview and never the print.

#### Skip layers and fade a pattern

Open **Skip & fade**. On a vessel the strip reads from bottom to top. For tiled walls, see [Line up skips and fades](tessellations.md#line-up-skips-and-fades). A plain layer still prints; it just leaves out the selected effect.

- For four patterned layers followed by one plain layer, turn on **Skip layers** and set **Pattern on** to **4** and **Pattern off** to **1**.
- For a continuous pattern, set **Pattern off** to **0**. You can still leave a margin with **Start plain** and **End plain**.
- **Fade in** and **Fade out** ease both the texture and the flow change over a number of layers. Zero gives a sharp edge. With repeated skips, the fade runs at each end of each patterned section. With no skips, it runs just at the two ends of the wall.

![Four plain layers at the base of the star vase with Pattern off set to zero](images/edit-weaves-skip.png)

### 04 Weaves {#04-pattern}

A weave is one wave, repeated around every ring. The [star vase](#shape-maker) uses a single **Sine** wave with a **Depth** of **1.1 mm**, a **Spacing** of **26 mm** and a **Base layer shift** of **−0.018 cycles**. Try **Sway** under **Starting points** for ridges that bend, and **Add weave** to lay a second pattern over the first.

To bring out the lobes of a star or flower, choose **Wave → Follow the form → Edge Boost**. It makes the selected weave about 60% deeper on lobes and 33% shallower in coves, and leaves the wave shape, spacing and clay flow as they were. **Reset to even depth** clears both adjustments.

<figure class="cl-photo cl-photo--tall" markdown>

![A slow spiral over fine staggered ridges on the neck of a bottle](images/prints/twisted-bottle.jpg)

<figcaption>Two weaves on one bottle. The broad spiral crosses a much finer pattern.</figcaption>
</figure>

#### Change the wave

In **Wave → Edit shape & points**, drag the points to draw one repeat or try **Square**, **Scallop**, **Steps** or **Double**. **Invert** swaps peaks and valleys. **Reverse** runs the wave backwards. **Sharpness** changes how the points connect. A negative **Wave skew** narrows the middle of the wave, and a positive one narrows its ends.

| Setting | What to try |
| --- | --- |
| **Depth** | Increase it for more pronounced ridges. Start small on tight curves, where a deep wave can fold back on itself. |
| **Vary depth** | Make ridges shallower in bands or around a layer. |
| **Follow the form** | Change depth separately on outward and inward curves. |
| **Spacing** | Set the distance between repeats. **Auto** sets it to 3.5 times the coil width. |
| **Vary spacing** | Make the gaps grow or shrink while keeping the same average spacing. |
| **Horizontal bands** | On a rotated weave, make level rings and set their spacing up the pot. |
| **Keep wave count through tapers** | Hold the same number of ridges all the way up, so they stack and draw closer together at a narrow neck. Without it, the count changes in steps where the form narrows. |
| **Base layer shift** | Slide each layer by a fraction of a repeat. Zero stacks the ridges into ribs, half a cycle staggers them, and a small value turns them into a spiral. |
| **Curve the ridges** | Vary the shift as the wall rises. |
| **Rotate pattern** | Turn the design about the centre of the unwrapped surface. The shift, bends, spacing variations and depth bands turn together. A closed form fits whole repeats around the piece. |

Click the value beside **Base layer shift** or **Rotate pattern** to open **Shift & rotation**. Both lead to the same controls. Choose **Sway** and try **90°** in **Unwrapped** to see the bends turn with the ridges. Older projects keep their original ridge angle until you change **Rotate pattern**.

For level rings in **Mesh Mode**, select the rotated weave and turn on **Horizontal bands** below **Vary spacing**. Set **Band spacing** to the distance up the pot between repeats. Try **14 mm** with **Vary spacing → Gradual** at **3×**. The spacing grows from about 7 mm at the first active layer to 21 mm at the last. Choose **Off** under **Vary spacing** for even gaps.

Turn off **Horizontal bands** to restore that weave’s spacing, shift, curves and rotation. The other weaves keep their own settings. Projects saved with horizontal bands need Clayline 0.34.0 or later.

**Ripple** has three bands where the ridges get 85% shallower. The preset drops from 2.35 mm to about 0.35 mm in those bands, which can look like a blurred print if you weren’t expecting it. For even ridges, choose **Wave → Vary depth → Off**. To keep the bands, adjust **Shallow bands** and **Depth reduction**.

The **Spacing** slider reaches at least one full wrap around the widest sliced layer, and you can type a larger value. A closed layer always fits a whole number of repeats, because otherwise the pattern wouldn’t meet itself at the seam. An upright wave stays at one repeat once there’s no room for two.

**Unwrapped** shows the wall unrolled flat, like a swatch of fabric, sampled at the widest layer. Switch to **Form** to see what happens at the neck and rim.

### 05 Images

Try wrapping a pattern around a flower vase.

1. In Shape Maker, choose **Flower** and **Vase**. Set **Twist** to **15°** and click **Done**.
2. Choose **Edit Images… → Browse images…** and search for **51 Hex Truchet**.
3. Choose **Repeat** and set **Pattern size** to **45 mm**, **Rotate** to **17°** and **Depth** to **0.85 mm**.
4. Choose **Done**, then click **Frame piece** to see the texture up close.

![Hex Truchet wrapped around a flower-shaped vase](images/clayline-images-vase.png)

#### Choose a picture

Search the 189 catalogue images by name or number. The **Paisleys** filter shows designs 61–80. The small pictures are only for browsing; when it prints, the catalogue uses the full 16-bit depth maps.

![The image catalogue with the Paisleys filter selected](images/clayline-image-gallery.png)

**Add image** starts a separate image layer. To replace the picture and keep its settings, select the existing layer and choose another picture. **Remove** deletes the layer.

**From file…** accepts PNG, JPEG, TIFF, WebP, BMP, HEIC and Photoshop files up to 17 MB and 16 million pixels. Only the flattened picture is read from a Photoshop file, so save it at 8 bits per channel with **Maximize Compatibility** on. Use a greyscale TIFF if you want to keep 16 bits.

An image is read as a height map. Light areas push the wall out, dark areas pull it in, and middle grey leaves the shape as it was. Transparent areas change neither the shape nor the clay flow.

#### Wrap the image or place it once

| What you want | How to do it |
| --- | --- |
| A repeating pattern | Choose **Repeat → Fit to size**. **Pattern size** is the target width of one copy at the widest ring. |
| One copy around the whole pot | Choose **Repeat → Set copies**. Set **Rotate** to **0°** and **Copies around** to **1**. Adjust **Repeat height** separately. |
| One motif on the front | Choose **Place once**. Set **Width** with **Keep proportions** on, or turn it off to set the height yourself. |
| A larger or smaller stamp | Under **Place once**, adjust **Width** with **Keep proportions** on. If it’s off, use **Scale both** to resize the stamp about its centre. |
| A deeper texture | Increase **Depth**. The picture stays the same size. |

A repeat has to close around the pot, so a whole number of copies goes around the widest ring and the size you ask for is only a target. If the ring measures 240 mm around and you ask for a 50 mm square, you get five 48 mm squares. Nearby settings can look identical for the same reason: they fit the same number of copies. At the neck, the same copies squeeze closer together.

After slicing, the **Pattern size** slider reaches at least one full wrap around the form. For a larger target, type the width in the number box. Under **Set copies**, the slider takes the size of the piece and the coil width into account. You can type up to **4,096** copies, though details smaller than a line of clay may disappear in the print.

Use **Around**, **Up** and **Rotate** to position the picture, and turn the pot to look at the narrow areas. **Skew** slants a stamp and **Edge feather** softens its border. **Flip left/right**, **Flip up/down** and **Invert** change the orientation or relief.

A repeating picture shows a seam when its opposite edges don’t match. To find one, choose **Artwork → Show joins**. Try **Blend edges** and look at the join again. Your project keeps the original file either way.

Each image has its own [Clay flow](#clay-flow) and [Skip & fade](#skip-layers-and-fade-a-pattern). The picture stays in place as the seam moves or the weave changes. In Vase mode the image follows the rising coil.

### 06 Inside and floor

New hollow vessels in **Shape Maker** start with **Add a bottom** on and **3** bottom layers. To change the count, set **Bottom layers** here. A value of **0** turns the switch off. Reopening a saved vessel keeps your choice, including an open base.

Slice the form and use the layer buttons below the preview to look at the first few layers one at a time. Imported models keep their usual settings.

**Solid** and **Infill** have their own bases. Turn off **Vase mode** before choosing either, because a single rising coil can’t print a filled interior beside it.

| Interior | What prints |
| --- | --- |
| **Hollow** | The wall and any bottom layers you choose. |
| **Solid** | Dense fill. **Crossing** changes direction between layers. **Spiral** follows the wall inward. |
| **Infill** | Spaced ribs. **Lines** stack in the same place from layer to layer, which lets them carry a roof. **Concentric** follows the outline, so its rings shift wherever the form changes width. For a roof or a closed top, use Lines. |

**Ignore hollows**, right under the Hollow, Solid and Infill buttons, follows only the outside outline of each slice. That lets the fill run straight across a hollow inside the model, or across a spot where the surface passes through itself. Use it for a model that was hollowed out to save material in another printing process. As a rule, leave it off for cups, vases and anything meant to be open inside. Changing this option slices the model again.

#### How the bottom prints

The floor follows the weave at the edge of the wall, so none of it shows outside the wall. On a tight inward curve the floor may fall back to the original outline, so step through the first few layers in the preview.

- **Fill overlap** controls how tightly adjacent lines sit in the bottom, in a solid interior or in the dense layers of infill.
- **Alternate bottom direction** lays crossing rows above the first layer. The nozzle lifts between layers.
- With that option off, the floor prints in one stroke where it can. One layer goes in toward the middle, the next comes back out, and the last one ends at the wall, where the wall carries on up. In **Vase mode**, the lower turns stay level until the top layer of the base, where the wall starts to climb.

In **Vase mode**, the nozzle closes a level loop before the spiral climbs. The next turn starts with just a little clay and gradually reaches full flow as the gap opens. With zero bottom layers, the loop leaves the centre open.

A continuous floor needs a single base without holes. Scattered seams, an uneven path through the base or a split top with **Z-blend** can force separate passes. Where a connection would cut across fresh clay, the nozzle lifts instead.

Clayline 0.32.0 can fit a smooth spiral into more bottoms, avoiding a row of small steps from the wall toward the centre. **Re-slice older projects and export fresh G-code** to use the new path. Reopening a previously sliced `.clayline` project starts that calculation for you. Check the first few layers before exporting.

#### Adjust infill

**Rib spacing** counts coil widths, not millimetres. Change the nozzle and the physical distance between ribs changes with it.

- **Base layers** adds dense layers on the bed and above open space. At 0 the base stays open between the ribs.
- **Roof layers** adds dense layers under the top, shelves and ledges. A layer under a wall that steps inward by more than half a coil goes dense too, so that wall has something to stand on. At 0 there’s no roof.
- **Roof ramp layers** brings the ribs closer together under each roof, so the roof has something to land on. Spacing halves on each ramp layer where there’s room. It only applies when **Roof layers** is above 0.

With either base or roof layers, the whole layer goes dense whenever part of it has open air above or below it. That means even a small ledge can add real weight, so look at the wet weight in **Before you print**.

### 07 Supports

Supports add clay outside the piece, under the parts that lean out. The red dots on the model mark places where a layer reaches too far beyond the one below it for the limit you set. The lean is measured on the original form, before any weaves or images, so ridges you added on purpose don’t ask for support.

| Where the wall leans out | What to try |
| --- | --- |
| Around the foot | Turn on **Base**. It adds rings around the foot, widest at the bottom. Lower **Base allowable overhang** to make the base wider and taller. |
| Around much of the wall | Use **Radial curtains**. Choose from 1 to 12 thin fins. Lower **Curtain allowable overhang** to carry them higher along the slope. |
| At one ledge or handle | Choose **Add local support** and click the wall, or choose **Add support here** at a warning. |

A curtain holds up the strip of wall it touches and nothing in between. It also stops where the wall straightens, so add a local support if a second ledge starts higher up. Trim the fins away when the clay firms up, or keep the wider foot as part of the design.

Supports aren’t separate pieces. The nozzle goes out and back as part of the wall’s own path, with **Base** on or off, so it never has to lift to reach one. If a support has to stop early, the warning tells you where and the file is still made. The exception is a support that is the only path to a separate part of the model: if that one can’t reach, the export is blocked.

- **Show span warnings** controls the red dots. **Color supports blue** marks support clay in the preview. **Before you print** shows the extra time and clay.
- **Pattern on supports** controls weaves and images separately on the base and curtains.
- **Advanced** lets you set the base dimensions, curtain reach, height and thickness, and the position of each local support. A curtain is two lines side by side. Changing the main controls returns to automatic sizing.

### 08 Print

To test a texture without printing the whole pot, turn on **Print selected layers** and enter **From layer** and **To layer**. Both ends are included, so **21** through **30** prints ten layers. The section moves down to sit on the bed. A section starting above layer 1 has no bottom.

Look at the preview wherever a model splits into separate parts, such as the points of a crown. The printer can’t cut the clay between parts, so what happens depends on the split.

- A split that ends below the top lets the parts join again. In a layered print the whole form prints, and a warning names the layers where the nozzle lifts and moves between the pieces.
- If the split continues to the top, you’ll be offered a stopping point just below it. Increase **To layer** to include the separate parts. If you switch **Print selected layers** off, it stays off when you slice again.
- In **Vase mode**, the continuous coil stops at the first split, even if the parts join again. With **Z-blend**, the shape above the split guides the final turn.

**Stack pieces** is experimental and starts off. It prints a few layers of one part before crossing to another, which only works as far as the nozzle clears the taller part. Measure how far the nozzle extends below the adapter and enter it in **Nozzle sticks out**; the starting value is 10 mm. Watch the clearance during the print, because nothing in the file accounts for how quickly your clay stiffens.

### Slice form

Opening **Edit Weaves…** or **Edit Images…** slices the form if it needs it, and both editors reuse the same rings until the model or slice settings change. To look at a form without opening an editor, click **Slice form** in Mesh Mode.

**Surface preview** updates faster as you edit. You can see the decorated walls while Clayline calculates the full path, including the floor. Wait for the path check to finish before exporting.

### Saving your project

Use **File → Save Project…** (Command-S) to keep the model, Shape Maker points, weaves, original images and print settings together. Reopen with **File → Open Project…** (Shift-Command-O) or by dropping the project into **02 Form**. A previously sliced project will slice again when it opens.

**File → Open Recent** lists the ten most recent files. Projects appear when you open or save them. Models, drawings and print files appear only when you open them. Choose **Show All Recent Files…** to search older entries.

A print file is not a project. A shape can be rebuilt from G-code, but only the shape that printed, pattern and all. Keep the project beside it if you want to go on from the original model.

| To save | Choose |
| --- | --- |
| The print file | **Download G-code** or **File → Export G-code…** (Shift-Command-E). |
| The printed lines as an OBJ | **Export mesh… → Printed coils** after slicing. Includes layer lines, supports and flow changes. The lines overlap and remain separate. |
| The designed shape as an OBJ | **Export mesh… → Designed surface**. Includes the full placed shape and geometric textures. Leaves out supports, layer lines and flow changes. Available before slicing. |

Both OBJ files use millimetres. Selecting a band of layers doesn’t crop the designed shape.

With textures off, **Designed surface** uses the original placed triangles. With textures on, it needs a layered wall with one exterior that can be traced from a common centre and at most one hollow. Sampled sections are checked to within 0.15 mm. For a continuous spiral, a split shape, a rim that follows the top or an intersecting texture, use **Printed coils** if the surface export is unavailable.

## Reading the result

The header shows the file name, the layer count and whether the path is ready. Choose a numbered layer to isolate it. Press Play, drag the slider or enter exact move numbers in **From** and **To**. Move numbers start at 1.

Use the droplet for clay flow, **Frame piece** for a closer look or the file view to follow the G-code as you move through the print.

**Before you print** lists layers, strokes, travels, estimated time, clay volume, wet weight, height and warnings. For a rotated design, the summary shows the **Rotation** angle in place of the wave count. **Download G-code** saves the path you’re looking at. [Check the first layer and printer settings](printing.md#before-you-print) before starting the print.
