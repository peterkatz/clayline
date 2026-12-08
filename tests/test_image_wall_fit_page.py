"""Sizing an Image placed once: Scale, Skew, Fit to wall, and the wall's hooks.

Requested 2026-12-06: an Image laid on a blank relief should be easy to
scale, skew and rotate to the relief's shape, and choosing a picture should
turn its Image on.
"""

from __future__ import annotations

import pytest
from weave_page_rig import run_page

IMAGE_BROWSER = """
globalThis.Image = class {
  set src(_value) { queueMicrotask(() => this.onload?.()); }
};
"""

# Upload answers that stand in for the engine's reading of a picture.
FAKE_UPLOAD = r"""
const originalFetch = globalThis.fetch;
globalThis.FileReader = class {
  readAsDataURL() {
    this.result = "data:image/png;base64,d2FsbA==";
    queueMicrotask(() => this.onload?.());
  }
};
globalThis.fetch = (url, options) => {
  if (String(url).includes("/api/images/upload")) {
    const name = JSON.parse(options.body).name;
    return Promise.resolve(new Response(JSON.stringify({
      image: {name, data_base64: "d2FsbA==", placement: "once"},
      info: {width: 600, height: 300, seamless: false},
    }), {headers: {"Content-Type": "application/json"}}));
  }
  return originalFetch(url, options);
};
"""


def test_the_wall_reaches_images_through_three_hooks() -> None:
    result = run_page(
        r"""
      out.hooks = ["addPictureImage", "fitImageToWall", "refitWallImages"]
        .map((name) => typeof weaveMode[name]);
    """
    )
    assert result["hooks"] == ["function", "function", "function"]


def test_scale_grows_an_image_about_its_middle_and_comes_back_to_100() -> None:
    result = run_page(
        IMAGE_BROWSER
        + r"""
      click("#weaveAddImage"); await settle(1000);
      out.repeatHidden = $("#weaveImageScale").closest("label").hidden;
      type('[data-image-key="placement"]', "once"); await settle(1000);
      out.onceHidden = $("#weaveImageScale").closest("label").hidden;
      Object.assign(page.S.images[0], {
        width_mm: 40, height_mm: 30, offset_around_deg: 20, offset_height_mm: 15,
      });
      // Stretched off the picture's own shape: Keep image proportions is off.
      delete page.S.images[0].keep_proportions;
      click('[data-image-tab="0"]');
      type('[data-image-key="amplitude"]', "2.3"); await settle(1000);
      const history = weaveMode.historyState().length;
      // The slider reads in percent of the size the drag starts from.
      type("#weaveImageScale", "200"); await settle(1000);
      out.image = page.patternObject().images[0];
      out.slider = $("#weaveImageScale").value;
      out.output = $("#weaveImageScaleOutput").textContent;
      out.width = $('[data-image-key="width_mm"]').value;
      out.height = $('[data-image-key="height_mm"]').value;
      out.historyDelta = weaveMode.historyState().length - history;
      // The next drag starts from the new size.
      type("#weaveImageScale", "50"); await settle(1000);
      out.back = page.patternObject().images[0];
      weaveMode.undo(); await settle(1000);
      out.undoneOnce = page.patternObject().images[0];
      weaveMode.undo(); await settle(1000);
      out.undone = page.patternObject().images[0];
    """
    )
    assert result["repeatHidden"] is True and result["onceHidden"] is False
    image = result["image"]
    assert image["width_mm"] == pytest.approx(80)
    assert image["height_mm"] == pytest.approx(60)
    # Grown about its middle: where it sits does not move.
    assert image["offset_around_deg"] == 20 and image["offset_height_mm"] == 15
    assert result["slider"] == "100" and result["output"] == "100%"
    assert float(result["width"]) == pytest.approx(80)
    assert float(result["height"]) == pytest.approx(60)
    assert result["historyDelta"] == 1
    assert result["back"]["width_mm"] == pytest.approx(40)
    assert result["back"]["height_mm"] == pytest.approx(30)
    # Each drag is one step to undo.
    assert result["undoneOnce"]["width_mm"] == pytest.approx(80)
    assert result["undone"]["width_mm"] == 40 and result["undone"]["height_mm"] == 30


def test_skew_leans_an_image_placed_once_and_upright_leaves_it_out() -> None:
    result = run_page(
        IMAGE_BROWSER
        + r"""
      click("#weaveAddImage"); await settle(1000);
      out.repeatHidden = $('[data-image-key="skew_deg"]').closest("label").hidden;
      out.fresh = "skew_deg" in page.patternObject().images[0];
      type('[data-image-key="placement"]', "once"); await settle(1000);
      out.onceHidden = $('[data-image-key="skew_deg"]').closest("label").hidden;
      type('[data-image-key="skew_deg"]', "25"); await settle(1000);
      out.leaned = page.patternObject().images[0].skew_deg;
      out.output = $("#weaveImageSkewOutput").textContent;
      type('[data-image-key="skew_deg"]', "90"); await settle(1000);
      out.capped = page.patternObject().images[0].skew_deg;
      type('[data-image-key="skew_deg"]', "0"); await settle(1000);
      out.upright = "skew_deg" in page.patternObject().images[0];
      out.uprightOutput = $("#weaveImageSkewOutput").textContent;
    """
    )
    assert result["repeatHidden"] is True and result["onceHidden"] is False
    assert result["fresh"] is False
    assert result["leaned"] == 25 and result["output"] == "25.0°"
    assert result["capped"] == 60
    assert result["upright"] is False and result["uprightOutput"] == "0.0°"


def test_fit_to_wall_stretches_an_image_and_follows_the_wall_until_resized_by_hand() -> None:
    result = run_page(
        IMAGE_BROWSER
        + r"""
      click("#weaveAddImage"); await settle(1000);
      Object.assign(page.S.images[0], {
        rotation_deg: 30, offset_around_deg: 40, offset_height_mm: 12, skew_deg: 15,
      });
      click('[data-image-tab="0"]'); await settle(1000);
      // Away from a wall the button does nothing.
      const untouched = JSON.stringify(page.patternObject().images[0]);
      click("#weaveImageFitWall"); await settle(1000);
      out.meshModeUnchanged = untouched === JSON.stringify(page.patternObject().images[0]);
      const history = weaveMode.historyState().length;
      out.fitted = weaveMode.fitImageToWall(0, 300, 180); await settle(1000);
      out.image = page.patternObject().images[0];
      out.fitDelta = weaveMode.historyState().length - history;
      out.lock = $("#weaveImageAspectLock").checked;
      out.placementControl = $('[data-image-key="placement"]').value;
      const afterFit = weaveMode.historyState().length;
      out.refit = weaveMode.refitWallImages(360, 216); await settle(1000);
      out.refitted = page.patternObject().images[0];
      out.refitDelta = weaveMode.historyState().length - afterFit;
      out.sameSize = weaveMode.refitWallImages(360, 216);
      // A width typed by hand ends the fit: a later wall size leaves it alone.
      type('[data-image-key="width_mm"]', "250"); await settle(1000);
      out.byHand = weaveMode.refitWallImages(400, 240); await settle(1000);
      out.kept = page.patternObject().images[0];
    """
    )
    assert result["meshModeUnchanged"]
    assert result["fitted"] is True
    image = result["image"]
    assert image["placement"] == "once"
    assert image["width_mm"] == 300 and image["height_mm"] == 180
    assert image["offset_around_deg"] == 0 and image["offset_height_mm"] == 0
    assert image["rotation_deg"] == 0 and "skew_deg" not in image
    # Stretched on purpose, it no longer keeps the picture's proportions.
    assert "keep_proportions" not in image
    assert result["fitDelta"] == 1
    assert result["lock"] is False and result["placementControl"] == "once"
    assert result["refit"] is True
    assert result["refitted"]["width_mm"] == 360 and result["refitted"]["height_mm"] == 216
    assert "keep_proportions" not in result["refitted"]
    assert result["refitDelta"] == 0
    assert result["sameSize"] is False
    assert result["byHand"] is False
    assert result["kept"]["width_mm"] == 250 and result["kept"]["height_mm"] == 216


def test_on_a_wall_choosing_a_picture_turns_the_wall_on_and_fit_to_wall_uses_its_size() -> None:
    result = run_page(
        IMAGE_BROWSER
        + r"""
      const told = [];
      window.claylineTessellations = {
        imageChosen: () => told.push("chosen"),
        wallPrintedSize: () => ({width_mm: 320, height_mm: 200}),
        patternChanged: () => told.push("changed"),
      };
      page.S.activeMode = "tessellations";
      click("#weaveAddImage"); await settle(1000);
      out.afterAdd = told.slice();
      told.length = 0;
      click("#weaveImageBrowse"); await settle(0);
      click('[data-image-source-id="64-marigold-vine"]'); await settle(1000);
      out.afterPick = told.slice();
      // On a wall a stamp placed once stays at the middle of the wall's height.
      type('[data-image-key="placement"]', "once"); await settle(1000);
      out.onceOffset = page.patternObject().images[0].offset_height_mm;
      const history = weaveMode.historyState().length;
      click("#weaveImageFitWall"); await settle(1000);
      out.fitted = page.patternObject().images[0];
      out.fitDelta = weaveMode.historyState().length - history;
      out.hint = $("#weaveImageFitWallHint").textContent;
      window.claylineTessellations.wallPrintedSize = () => null;
      click("#weaveImageFitWall"); await settle(1000);
      out.noSize = $("#weaveImageFitWallHint").textContent;
    """
    )
    # The wall hears that a picture was chosen before it hears of the change.
    assert result["afterAdd"][0] == "chosen"
    assert result["afterPick"][0] == "chosen"
    assert result["onceOffset"] == 0
    fitted = result["fitted"]
    assert fitted["placement"] == "once"
    assert fitted["width_mm"] == 320 and fitted["height_mm"] == 200
    assert "keep_proportions" not in fitted
    assert result["fitDelta"] == 1 and result["hint"] == ""
    assert result["noSize"]


def test_a_picture_added_for_the_wall_is_a_new_image_placed_once_and_on() -> None:
    result = run_page(
        IMAGE_BROWSER
        + FAKE_UPLOAD
        + r"""
      await settle(1000);
      const history = weaveMode.historyState().length;
      out.answer = await weaveMode.addPictureImage({name: "wall.png", size: 10});
      await settle(1000);
      out.images = page.patternObject().images;
      out.selected = page.S.selectedImage;
      out.historyDelta = weaveMode.historyState().length - history;
      out.box = $("#weaveImageAspectLock").checked;
      out.heightBox = $('[data-image-key="height_mm"]').value;
      out.heightDisabled = $('[data-image-key="height_mm"]').disabled;
      try {
        await weaveMode.addPictureImage({name: "huge.png", size: 18 * 1024 * 1024});
        out.huge = "added";
      } catch (error) { out.huge = error.message; }
      await weaveMode.addPictureImage({name: "second.png", size: 10});
      await weaveMode.addPictureImage({name: "third.png", size: 10});
      await settle(1000);
      try {
        await weaveMode.addPictureImage({name: "fourth.png", size: 10});
        out.fourth = "added";
      } catch (error) { out.fourth = error.message; }
      out.count = page.patternObject().images.length;
      out.names = page.patternObject().images.map((image) => image.name);
    """
    )
    assert result["answer"] == {"index": 0, "width": 600, "height": 300}
    [image] = result["images"]
    assert image["data_base64"] == "d2FsbA==" and image["source_id"] is None
    assert image["name"] == "wall.png"
    assert image["enabled"] is True and image["placement"] == "once"
    assert image["offset_around_deg"] == 0 and image["offset_height_mm"] == 0
    assert image["rotation_deg"] == 0 and "skew_deg" not in image
    # It keeps the picture's proportions until it is fitted.
    assert image["keep_proportions"] is True and result["box"] is True
    assert image["height_mm"] == pytest.approx(image["width_mm"] / 2)
    assert float(result["heightBox"]) == pytest.approx(image["width_mm"] / 2)
    assert result["heightDisabled"] is True
    assert result["selected"] == 0
    assert result["historyDelta"] == 1
    assert result["huge"] == "Image artwork must be no larger than 17 MB"
    assert result["fourth"] == "Three Images is the most. Remove one to add another."
    assert result["count"] == 3
    assert result["names"] == ["wall.png", "second.png", "third.png"]


def test_a_single_image_keeps_its_pictures_proportions_until_the_box_is_unticked() -> None:
    """Requested 2026-12-06: one Image placed once was squashed over the form."""
    result = run_page(
        IMAGE_BROWSER
        + r"""
      click("#weaveAddImage"); await settle(1000);
      out.fresh = page.patternObject().images[0].keep_proportions;
      type('[data-image-key="placement"]', "once"); await settle(1000);
      out.box = $("#weaveImageAspectLock").checked;
      out.boxHidden = $("#weaveImageAspectLock").closest("label").hidden;
      // The catalogue's pictures are square: Height follows Width.
      type('[data-image-key="width_mm"]', "60"); await settle(1000);
      out.widened = page.patternObject().images[0];
      out.heightBox = $('[data-image-key="height_mm"]').value;
      out.heightDisabled = $('[data-image-key="height_mm"]').disabled;
      // Scale keeps the picture's shape too.
      type("#weaveImageScale", "50"); await settle(1000);
      out.scaled = page.patternObject().images[0];
      // Unticked, the Height it was laid at stays, and can then be set apart.
      toggle("#weaveImageAspectLock", false); await settle(1000);
      out.unticked = page.patternObject().images[0];
      out.untickedHeightBox = $('[data-image-key="height_mm"]').value;
      out.untickedDisabled = $('[data-image-key="height_mm"]').disabled;
      type('[data-image-key="height_mm"]', "45"); await settle(1000);
      out.stretched = page.patternObject().images[0];
      // Ticked again, the Height is the picture's at this Width once more.
      toggle("#weaveImageAspectLock", true); await settle(1000);
      out.ticked = page.patternObject().images[0];
      weaveMode.undo(); await settle(1000);
      out.undone = page.patternObject().images[0];
      out.undoneBox = $("#weaveImageAspectLock").checked;
      out.undoneHeightBox = $('[data-image-key="height_mm"]').value;
      out.undoneDisabled = $('[data-image-key="height_mm"]').disabled;
    """
    )
    assert result["fresh"] is True
    assert result["box"] is True and result["boxHidden"] is False
    assert result["widened"]["width_mm"] == 60 and result["widened"]["height_mm"] == 60
    assert float(result["heightBox"]) == 60 and result["heightDisabled"] is True
    assert result["scaled"]["width_mm"] == pytest.approx(30)
    assert result["scaled"]["height_mm"] == pytest.approx(30)
    unticked = result["unticked"]
    assert "keep_proportions" not in unticked
    assert unticked["width_mm"] == pytest.approx(30) and unticked["height_mm"] == pytest.approx(30)
    assert float(result["untickedHeightBox"]) == pytest.approx(30)
    assert result["untickedDisabled"] is False
    assert result["stretched"]["width_mm"] == pytest.approx(30)
    assert result["stretched"]["height_mm"] == 45
    assert result["ticked"]["keep_proportions"] is True
    assert result["ticked"]["height_mm"] == pytest.approx(30)
    # Ticking is one step: Undo puts the stretched Image back as it was.
    assert "keep_proportions" not in result["undone"]
    assert result["undone"]["height_mm"] == 45 and result["undoneBox"] is False
    assert float(result["undoneHeightBox"]) == 45 and result["undoneDisabled"] is False


def test_an_image_saved_before_keep_proportions_keeps_its_width_and_height() -> None:
    result = run_page(
        IMAGE_BROWSER
        + r"""
      click("#weaveAddImage"); await settle(1000);
      const old = page.patternObject();
      Object.assign(old.images[0], {placement: "once", width_mm: 36, height_mm: 52});
      delete old.images[0].keep_proportions;
      const snapshot = page.weaveSettingsSnapshot();
      snapshot.pattern_json = JSON.stringify(old);
      page.applyWeaveSettings(snapshot); await settle(1000);
      out.old = page.patternObject().images[0];
      out.box = $("#weaveImageAspectLock").checked;
      out.heightBox = $('[data-image-key="height_mm"]').value;
      out.heightDisabled = $('[data-image-key="height_mm"]').disabled;
      // Width and Height are set apart, as they always were for it.
      type('[data-image-key="width_mm"]', "72"); await settle(1000);
      out.widened = page.patternObject().images[0];
      // Placed once again after Repeat, it keeps the picture's proportions.
      type('[data-image-key="placement"]', "repeat"); await settle(1000);
      type('[data-image-key="placement"]', "once"); await settle(1000);
      out.again = page.patternObject().images[0];
      out.againBox = $("#weaveImageAspectLock").checked;
      out.againHeightBox = $('[data-image-key="height_mm"]').value;
    """
    )
    old = result["old"]
    assert "keep_proportions" not in old
    assert old["width_mm"] == 36 and old["height_mm"] == 52
    assert result["box"] is False
    assert float(result["heightBox"]) == 52 and result["heightDisabled"] is False
    assert result["widened"]["width_mm"] == 72 and result["widened"]["height_mm"] == 52
    assert result["again"]["keep_proportions"] is True and result["againBox"] is True
    # The square picture at 72 mm wide is laid 72 mm tall, and the box says so.
    assert float(result["againHeightBox"]) == 72
