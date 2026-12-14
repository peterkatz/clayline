<div id="weave-mesh" aria-hidden="true"></div>

# Mesh Mode {#mesh-mode}

Use **Shape Maker** to build a pot in Clayline, or choose **Open model** if you already have a 3D file. To keep working on a saved piece, choose **Open project**.

![A five-pointed star vase with spiralling ribs in the print preview](images/woven-vase.png)

## Make the star vase {#shape-maker}

1. Choose **Mesh Mode → Shape Maker**. On the left, choose **Star**. On the right, choose **Vase**.
2. Set **Twist** to **48°**. Drag a dot on the right to change the curve of the wall. Pull the green arrow up to make the vase taller.
3. Leave **Add a bottom** on for three layers of clay, or switch it off for an open base. Choose **Bottom** above the vase to look underneath, then click **Done**.
4. Click **Slice form**. Turn the vase to check the shape. To add the spiral ribs in the picture, follow [the Sine example](#04-pattern).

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

To change it later, choose **Edit in Shape Maker**. The vase keeps its position, weaves and images. **Cancel** discards the draft. After **Done**, a single **Undo** in Mesh Mode takes back the edit.

## What Mesh Mode does

Slicing divides the model into horizontal rings. The nozzle follows each ring to build the wall. A **Weave** moves the nozzle in and out to form ridges. An **Image** uses the light and dark areas of a picture to raise or recess the surface.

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

After slicing, changes to a weave or image update the print path automatically.

## Using the controls

Click a numbered heading to open or close that section. Closing a section keeps its settings active. Clayline remembers which sections you leave open in each mode.

To enter an exact value, click the number beside a slider. Press Enter or click elsewhere to apply it. Escape cancels. If a number falls outside the allowed range, the previous value stays in place. Switch between **mm** and **in** in the toolbar.

In **Weaves** and **Images**, you can type a larger value than the slider shows for spacing, depth or picture size. The slider expands to include it.

## The workflow, top to bottom

### 01 Printer

Choose [your printer and nozzle](install.md#choose-your-printer). For the first layer, check the [work surface, start charge and lead-in ring](printing.md#the-four-first-layer-settings).

| Setting | What it changes |
| --- | --- |
| **Nozzle opening** | Sets the initial coil width and layer height. |
| **Layer height** | **AUTO** uses 30% of the nozzle diameter. Enter your own height or click **AUTO** to go back. |
| **First layer height** | Sets the gap above the work surface on the first pass. |
| **Coil width** under **Advanced** | Enter the width of a [test line](calibration.md#1-coil-width) if it differs from the nozzle opening. |
| **Clay flow** | Changes the amount of clay along the whole path. |
| **Keep clay flowing on crossings** | Starts on. The nozzle continues to extrude as it lifts and crosses a gap. Turn this off if you want to stop the flow during those moves. |

### 02 Form

![Empty Mesh Mode workspace with Shape Maker, Open model and Open project](images/weave-empty.png)

Once you have a form on the bed, **Edit Weaves…** and **Edit Images…** appear in the toolbar.

#### Shape the wall and rim

In [Shape Maker](#shape-maker), **Footprint** is the shape you see from above. **Wall shape** is the side view. Try a star with a straight cylinder, then switch to a vase. Each wall shape gives you a new curve and a starting height.

- Use **Top** to check the rim and **Bottom** to check the base. The cone’s top and the vessel’s bottom are independent.
- **Twist** turns the footprint as the wall rises.
- **Shape the wall** lets you drag dots or type a diameter and distance from the base. Click between dots to add one. **+ Point** splits the longest section. Use the arrow keys for small changes. The base and rim stay at the ends.
- **Diameter** is the diameter of a circle around the widest part. A star or polygon may occupy less space on the bed.

#### Open or close a cone

Choose **Cone**. It starts with an opening. **Closed top** brings it to a point. **Open top** restores the previous rim size. This works on a circle, star or any other footprint.

![A circular cone in Shape Maker with Closed top selected](images/shape-maker-cone.png)

A coil has width, so the last turn reaches the centre a little below the tip. Clayline reduces the texture near the point. Look in **Before you print** for the finishing height. In this example, a 120 mm cone with a 5 mm coil closes at 112.5 mm.

![The sliced cone with its finishing height under Before you print](images/closed-cone.png)

#### Open and place a model

Open or drop an **STL, OBJ, PLY or 3MF** into **02 Form**. Check the displayed size. Clayline assumes millimetres. If an inch model comes in tiny, use the suggested 25.4× conversion or type the intended height. The rest of the model scales with it.

![The star vase placed on the bed before slicing](images/weave-loaded.png)

| To do this | Use |
| --- | --- |
| Move, rotate or resize the piece | Drag the model to move it, a ring to rotate it or the corner cube to resize it. Drag empty space to turn the view. |
| Put a particular face on the bed | Click **Lay flat…**, turn the view and point at the face. Click the highlighted area or press Esc to cancel. Selecting the top turns the model over. |
| Correct a tilted base | **Flatten base** uses a flat face within 30° of the bottom. If none is available, choose **Lay flat…**. |
| Correct a sideways model | Check **Advanced → Up axis**. For a Rhino export, try **Y up**. |
| Move by an exact distance or angle | Open **Advanced** for offsets and rotations around each axis. **Reset placement** restores the file’s position. |
| Stretch in one direction | Change **Width ×**, **Depth ×** or **Height ×**. If you set an exact height on the size line, it stays fixed. **Height ×** then changes how wide the piece is at that height. |
| Remove the piece | **Remove** clears the model and its placement. **Undo** brings it back. |

Check the note under the model’s name for holes, tilt and contact with the bed. A first ring narrower than four coil widths may have trouble staying put.

#### Reopen a print file

If you have the **.clayline** project, open that to edit the original model and textures. If all you have is G-code, drop it into **02 Form**.

- **A Clayline print file** restores its settings. If the bed is empty, Clayline tries to reconstruct the printed surface. The pattern is already in that surface, so the weaves switch off. Choose the original model under the name to change the layer height or rework the pattern.
- **A print with separate pieces or a continuous spiral** may need the original model. Clayline shows its name when available. When you reopen an older vase with its model, Clayline recalculates the path with the current [base transition](#how-the-bottom-prints). Keep the original G-code if you need the exact earlier path.
- **A file from another slicer** uses the outer wall of each layer to rebuild the surface. Check the summary for skipped fill, extra perimeters and skirts.

### 03 Wall

For separate layers, use **Layer seam** to choose where each one starts. **Chained** keeps the starts close together, **Scatter** spreads them around the piece and **Pinned** holds them at an angle you choose.

For a continuous coil, choose **Vase mode · spiral rise**. Two more options appear.

- **Z-blend** follows an uneven rim. Faded sections of the model show parts the coil can’t reach.
- **Finish with a level rim** fades out the wave and finishes with one flat turn.

On tight, rounded bends, a deep weave can turn the nozzle back on itself. In Vase mode, Clayline automatically reduces the depth at those spots. The rest of the pattern keeps its original depth.

### Editing surfaces {#surface-editors}

Open **Edit Weaves…** or **Edit Images…** from the toolbar or the matching section on the left. You can combine up to three weaves and three images. Select the one you want to edit in the list. Click its eye to hide it temporarily.

Use **Form** to see all the effects together. **Show plain** lets you compare them with the original shape. **Done** returns you to Mesh Mode. You can undo changes inside the editor and after you return.

#### Clay flow

Select **Clay flow** and drag a point on the graph up for more clay or down for less. The graph covers one repeat of the pattern.

| Control | What it does |
| --- | --- |
| **Flat** | Keeps flow even across the repeat. |
| **Ridge boost** or **Trough boost** | Adds clay at the peaks or in the grooves. |
| **Phase** | Moves the boost along the wave. Half a cycle moves it from a peak to a groove. |
| **Flow on lobes** and **Flow in coves** | Change flow where the form bulges out or curves inward. |

![Hex Truchet on a flower vase with Ridge boost and a combined flow scale](images/edit-images-flow.png)

After slicing, **Shade by flow** shows how all active weaves and images affect the flow together. An even pattern keeps the usual clay finish, even when Clayline adds clay to the first layer or reduces flow at the start of a spiral.

When the flow varies, dark brown marks the lowest flow, orange the middle and pale cream the highest. The scale below the form gives the actual multipliers. While **Updating flow…** appears, the colours show the last preview. Switching the colours off only changes the preview.

#### Skip layers and fade a pattern

Open **Skip & fade**. On a vessel the strip reads from bottom to top. For tiled walls, see [Line up skips and fades](tessellations.md#line-up-skips-and-fades). A plain layer still prints. It just leaves out the selected effect.

- For four patterned layers followed by one plain layer, turn on **Skip layers** and set **Pattern on** to **4** and **Pattern off** to **1**.
- For a continuous pattern, set **Pattern off** to **0**. You can still leave a margin with **Start plain** and **End plain**.
- **Fade in** and **Fade out** ease both the texture and the flow change over a number of layers. Zero gives a sharp edge. With repeated skips, the fade runs at each end of each patterned section. With no skips, it runs just at the ends of the wall.

![Four plain layers at the base of the star vase with Pattern off set to zero](images/edit-weaves-skip.png)

### 04 Weaves {#04-pattern}

To get the ribs on the [star vase](#shape-maker), choose **Edit Weaves… → Wave**. Select **Sine** in **Edit shape & points**. Set **Depth** to **1.1 mm**, **Spacing** to **26 mm** and **Base layer shift** to **−0.018 cycles**. Turn on **Keep wave count through tapers**.

Try **Sway** under **Starting points** for bending ridges. **Add weave** lets you layer a second pattern over the first.

To emphasise the lobes of a star or flower, choose **Wave → Follow the form → Edge Boost**. It makes the selected weave about 60% deeper on lobes and 33% shallower in coves. The wave shape, spacing and clay flow stay the same. Choose **Reset to even depth** to clear both adjustments.

<figure class="cl-photo cl-photo--tall" markdown>

![A slow spiral over fine staggered ridges on the neck of a bottle](images/prints/twisted-bottle.jpg)

<figcaption>Two weaves on one bottle. The broad spiral crosses a much finer pattern.</figcaption>
</figure>

#### Change the wave

In **Wave → Edit shape & points**, drag the points to draw one repeat or try **Square**, **Scallop**, **Steps** or **Double**. **Invert** swaps peaks and valleys. **Reverse** runs the wave backwards. **Sharpness** changes how the points connect. A negative **Wave skew** narrows the middle of the wave. A positive one narrows its ends.

| Setting | What to try |
| --- | --- |
| **Depth** | Increase it for more pronounced ridges. Start small on tight curves. |
| **Vary depth** | Make ridges shallower in bands or around a layer. |
| **Follow the form** | Change depth separately on outward and inward curves. |
| **Spacing** | Set the distance between repeats. **Auto** sets it to 3.5 times the coil width. |
| **Vary spacing** | Stretch or compress part of the pattern around each layer. |
| **Keep wave count through tapers** | Bring the ridges closer together at a narrow neck. |
| **Base layer shift** | Slide each layer by a fraction of a repeat. Half a cycle staggers the ridges. |
| **Curve the ridges** | Vary the shift as the wall rises. |
| **Rotate pattern** | Turn the design about the centre of the unwrapped surface. The shift, bends, spacing variations and depth bands turn together. A closed form fits whole repeats around the piece. |

Click the value beside **Base layer shift** or **Rotate pattern** to open **Shift & rotation**. Both lead to the same controls. Choose **Sway** and try **90°** in **Unwrapped** to see the bends turn with the ridges. Older projects keep their original ridge angle until you change **Rotate pattern**.

**Ripple** has three bands where the ridges get 85% shallower. The preset drops from 2.35 mm to about 0.35 mm in those bands. For even ridges, choose **Wave → Vary depth → Off**. To keep the bands, adjust **Shallow bands** and **Depth reduction**.

The **Spacing** slider reaches at least one full wrap around the widest sliced layer. You can type a larger value. A closed layer fits whole repeats so the seam joins. An upright wave stays at one repeat once there’s no room for two.

Use **Unwrapped** to see a flat sample at the widest layer. Switch to **Form** to check the neck and rim.

### 05 Images

Try wrapping a pattern around a flower vase.

1. In Shape Maker, choose **Flower** and **Vase**. Set **Twist** to **15°** and click **Done**.
2. Choose **Edit Images… → Browse images…** and search for **51 Hex Truchet**.
3. Choose **Repeat** and set **Pattern size** to **45 mm**, **Rotate** to **17°** and **Depth** to **0.85 mm**.
4. Choose **Done**, then click **Frame piece** to see the texture up close.

![Hex Truchet wrapped around a flower-shaped vase](images/clayline-images-vase.png)

#### Choose a picture

Search the 189 catalogue images by name or number. The **Paisleys** filter shows designs 61–80. The catalogue uses the full 16-bit depth maps for printing.

![The image catalogue with the Paisleys filter selected](images/clayline-image-gallery.png)

**Add image** starts a separate image layer. To replace the picture and keep its settings, select the existing layer and choose another picture. **Remove** deletes the layer.

**From file…** accepts PNG, JPEG, TIFF, WebP, BMP, HEIC and Photoshop files up to **17 MB** and **16 million pixels**. For Photoshop, save at 8 bits per channel with **Maximize Compatibility** on. Clayline reads the flattened picture. Use a greyscale TIFF to keep 16 bits.

Light areas push the wall out. Dark areas pull it in. Middle grey leaves the shape unchanged. Transparent areas leave both the shape and clay flow unchanged.

#### Wrap the image or place it once

| What you want | How to do it |
| --- | --- |
| A repeating pattern | Choose **Repeat → Fit to size**. **Pattern size** is the target width of one copy at the widest ring. |
| One copy around the whole pot | Choose **Repeat → Set copies**. Set **Rotate** to **0°** and **Copies around** to **1**. Adjust **Repeat height** separately. |
| One motif on the front | Choose **Place once**. Set **Width** with **Keep proportions** on, or turn it off to set the height yourself. |
| A larger or smaller stamp | Under **Place once**, adjust **Width** with **Keep proportions** on. If it’s off, use **Scale both** to resize the stamp about its centre. |
| A deeper texture | Increase **Depth**. The picture stays the same size. |

For a repeat, Clayline fits a whole number of copies around the widest ring. If it measures 240 mm around and you ask for a 50 mm square, you get five 48 mm squares. Nearby settings can look identical when they fit the same number of copies. At the neck, the copies squeeze closer together.

After slicing, the **Pattern size** slider reaches at least one full wrap around the form. For a larger target, type the width in the number box. Under **Set copies**, the slider takes the size of the piece and coil width into account. You can type up to **4,096** copies, though details smaller than the coil may disappear in the print.

Use **Around**, **Up** and **Rotate** to position the picture. Turn the pot to check narrow areas. **Skew** slants a stamp and **Edge feather** softens its border. **Flip left/right**, **Flip up/down** and **Invert** change the orientation or relief.

To find a visible seam in a repeating picture, choose **Artwork → Show joins**. Try **Blend edges** and check the join again. Your project keeps the original file.

Each image has its own [Clay flow](#clay-flow) and [Skip & fade](#skip-layers-and-fade-a-pattern). The picture stays in place as the seam moves or the weave changes. In Vase mode the image follows the rising coil.

### 06 Inside and floor

New hollow vessels in **Shape Maker** start with **Add a bottom** on and **3** bottom layers. To change the count, set **Bottom layers** here. A value of **0** turns the switch off. Reopening a saved vessel keeps your choice, including an open base.

Slice the form and use the layer buttons below the preview to inspect the first few layers. Imported models keep their usual settings.

**Solid** and **Infill** have their own bases. Turn off **Vase mode** before choosing either.

| Interior | What prints |
| --- | --- |
| **Hollow** | The wall and any bottom layers you choose. |
| **Solid** | Dense fill. **Crossing** changes direction between layers. **Spiral** follows the wall inward. |
| **Infill** | Spaced ribs. **Lines** stack in the same place to carry a roof. **Concentric** follows the outline, so the rings shift when the form changes width. |

**Ignore hollows**, right under the Hollow, Solid and Infill buttons, follows the outside outline of each slice. This lets the fill cross a hollow inside the model or a spot where the surface passes through itself. Use it for a model that was hollowed out to save material in another printing process. As a rule, leave it off for cups, vases and anything meant to be open inside. Changing this option slices the model again.

#### How the bottom prints

The floor follows the weave at the edge of the wall. For a tight inward curve, Clayline may use the original outline. Check the first few layers in the preview.

- **Fill overlap** controls how tightly adjacent coils sit in the bottom, a solid interior or the dense layers of infill.
- **Alternate bottom direction** lays crossing rows above the first layer. The nozzle lifts between layers.
- With that option off, Clayline tries to print the floor in one stroke. One layer goes in, the next comes out and the last ends at the wall. In **Vase mode**, the lower turns stay level until the top layer of the base, where the wall starts to climb.

In **Vase mode**, Clayline closes a level loop before the spiral climbs. The next turn starts with just a little clay and gradually reaches full flow as the gap opens. With zero bottom layers, the loop leaves the centre open.

A continuous floor needs a single base without holes. Scattered seams, an uneven path through the base or a split top with **Z-blend** can require separate passes. Where a connection would cut across fresh clay, the nozzle lifts.

#### Adjust infill

**Rib spacing** counts coil widths. For example, changing the nozzle also changes the physical distance between ribs.

- **Base layers** adds dense layers on the bed and above open space. At 0 the base stays open between the ribs.
- **Roof layers** adds dense layers under the top, shelves and ledges. A layer under a wall that steps inward by more than half a coil goes dense too. At 0 there’s no roof.
- **Roof ramp layers** brings the ribs closer together under each roof. Spacing halves on each ramp layer where there’s room. This setting only applies when **Roof layers** is above 0.

With either setting, the whole layer goes dense, not only the part with open air above or below it. Even a small ledge can add weight. Check the wet weight in **Before you print**.

### 07 Supports

Look at the red dots on the model. They mark places where a layer extends too far beyond the one below it for the limit you set. Clayline checks the original form before applying any weaves or images.

| Where the wall leans out | What to try |
| --- | --- |
| Around the foot | Turn on **Base**. It adds rings around the foot, widest at the bottom. Lower **Base allowable overhang** to make the base wider and taller. |
| Around much of the wall | Use **Radial curtains**. Choose from 1 to 12 thin fins. Lower **Curtain allowable overhang** to carry them higher along the slope. |
| At one ledge or handle | Choose **Add local support** and click the wall, or choose **Add support here** at a warning. |

A curtain supports the strip it touches. It stops when the wall straightens. Add a local support if a second ledge starts higher up. You can trim the fins when the clay firms up or keep the wider foot as part of the design.

The nozzle goes out and back as part of the wall’s path. It stays connected even with **Base** off. If a support has to stop early, check the warning for its location. If the support is the only path to a separate part and can’t reach it, Clayline blocks the export.

- **Show span warnings** controls the red dots. **Color supports blue** distinguishes support clay in the preview. **Before you print** shows the extra time and clay.
- **Pattern on supports** controls weaves and images separately on the base and curtains.
- **Advanced** lets you set the base dimensions, curtain reach, height and thickness, and the position of each local support. A curtain is two coils side by side. Changing the main controls returns to automatic sizing.

### 08 Print

To test a texture, turn on **Print selected layers**. Enter **From layer** and **To layer**. For example, **21** through **30** prints ten layers. Clayline moves the section down to the bed. A section starting above layer 1 has no bottom.

Look at the preview where a model splits into separate parts, such as the points of a crown.

- If the parts join again, the whole layered model prints. The warning lists the crossings where the clay may drag.
- If the split continues to the top, Clayline suggests stopping just below it. Increase **To layer** to include the separate parts.
- A continuous **Vase mode** coil ends at the first split. With **Z-blend**, the shape above the split guides the final turn.

**Stack pieces** is experimental and starts off. It prints a few layers of one part before crossing to another. Measure how far the nozzle extends below the adapter and enter it in **Nozzle sticks out**. The starting value is 10 mm. Check clearance during the print. Clayline can’t predict how quickly the clay will stiffen.

### Slice form

Opening **Edit Weaves…** or **Edit Images…** slices the form automatically if needed. Both editors reuse the same rings until the model or slice settings change. To check a form without opening an editor, click **Slice form** in Mesh Mode.

As you edit, **Surface preview** can show the decorated walls while Clayline calculates the full path, including the floor. Wait for the path check to finish before exporting.

### Saving your project

Use **File → Save Project…** (Command-S) to keep the model, Shape Maker points, weaves, original images and print settings together. Reopen with **File → Open Project…** (Shift-Command-O), **File → Open Recent** or by dropping the project into **02 Form**. A previously sliced project will slice again when it opens.

| To save | Choose |
| --- | --- |
| The print file | **Download G-code** or **File → Export G-code…** (Shift-Command-E). |
| The coils as an OBJ | **Export mesh… → Printed coils** after slicing. Includes layer lines, supports and flow changes. The coils overlap and remain separate. |
| The designed shape as an OBJ | **Export mesh… → Designed surface**. Includes the full placed shape and geometric textures. Leaves out supports, layer lines and flow changes. Available before slicing. |

Both OBJ files use millimetres. Selecting a band of layers doesn’t crop the designed shape.

With textures off, **Designed surface** uses the original placed triangles. With textures on, it needs a layered wall with one exterior that can be traced from a common centre and at most one hollow. Clayline checks sampled sections within 0.15 mm. For a continuous spiral, a split shape, a rim that follows the top or an intersecting texture, use **Printed coils** if the surface export is unavailable.

## Reading the result

The header shows the file name, layer count and whether the path is ready. Choose a numbered layer to isolate it. Press Play, drag the slider or enter exact move numbers in **From** and **To**. Move numbers start at 1.

Use the droplet for clay flow, **Frame piece** for a closer look or the file view to follow the G-code as you move through the print.

**Before you print** lists layers, strokes, travels, estimated time, clay volume, wet weight, height and warnings. For a rotated design, the summary shows the **Rotation** angle in place of the wave count. **Download G-code** saves the path you’re looking at. [Check the first layer and printer settings](printing.md#before-you-print) before starting the print.
