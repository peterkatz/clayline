"""Browse visual sources without changing an Image's carefully tuned settings."""

from __future__ import annotations

import json

import pytest
from weave_page_rig import run_page

IMAGE_BROWSER = """
globalThis.Image = class {
  set src(_value) { queueMicrotask(() => this.onload?.()); }
};
"""


def test_gallery_searches_names_numbers_and_paisleys_without_editing_the_pattern() -> None:
    result = run_page(
        IMAGE_BROWSER
        + r"""
      click("#weaveAddImage"); await settle(1000);
      const before = JSON.stringify(page.patternObject());
      const history = weaveMode.historyState().length;
      out.initialCards = $$("[data-image-source-id]").length;
      click("#weaveImageBrowse"); await settle(0);
      const visible = () => $$("[data-image-source-id]").filter(card => !card.hidden);
      out.open = !$("#weaveImageGalleryOverlay").hidden;
      out.all = visible().length;
      type("#weaveImageGallerySearch", "koi current");
      out.koi = visible().map(card => card.dataset.imageSourceId);
      type("#weaveImageGallerySearch", "moths");
      out.moths = visible().map(card => card.dataset.imageSourceId);
      type("#weaveImageGallerySearch", "64");
      out.number = visible().map(card => card.dataset.imageSourceId);
      type("#weaveImageGallerySearch", "100");
      out.hundred = visible().map(card => [
        card.dataset.imageSourceId,
        card.querySelector(".image-gallery-number")?.textContent,
        card.querySelector(".image-gallery-title")?.lastElementChild?.textContent,
      ]);
      type("#weaveImageGallerySearch", "");
      out.order = visible().map(card => card.dataset.imageSourceId);
      click('[data-image-gallery-filter="paisley"]');
      out.paisleys = visible().map(card => card.dataset.imageSourceId);
      type("#weaveImageGallerySearch", "no matching motif");
      out.empty = visible().length;
      out.emptyMessage = $("#weaveImageGalleryStatus").textContent;
      click("#weaveImageGalleryClose"); await settle(0);
      out.closed = $("#weaveImageGalleryOverlay").hidden;
      out.unchanged = before === JSON.stringify(page.patternObject());
      out.historyUnchanged = history === weaveMode.historyState().length;
      out.focus = document.activeElement?.id;
    """
    )
    assert result["initialCards"] == 0
    assert result["open"] and result["all"] == 189
    assert result["koi"] == ["177-koi-current"]
    assert result["moths"] == ["48-night-moths"]
    # The gallery searches substrings, so 64 also matches 164.
    assert result["number"] == ["64-marigold-vine", "164-crocodile-pearl"]
    # A three-digit number shows whole, and its card comes after 99: the
    # browser lays the cards out in the order the catalogue gives them.
    assert result["hundred"] == [["100-moon-phases", "100", "Moon Phases"]]
    assert result["order"][:2] == ["01-slipstream", "02-tide-pools"]
    assert result["order"][10:12] == ["11-corded-truchet", "12-switchyard"]
    assert result["order"][80:83] == ["80-flower-power-hour", "81-koi-scales", "82-hammered-copper"]
    assert result["order"][99:101] == ["99-egg-and-dart", "100-moon-phases"]
    assert len(result["paisleys"]) == 20
    assert all(61 <= int(source.split("-")[0]) <= 80 for source in result["paisleys"])
    assert result["empty"] == 0 and result["emptyMessage"]
    assert result["closed"] and result["unchanged"] and result["historyUnchanged"]
    assert result["focus"] == "weaveImageBrowse"


def test_gallery_selection_preserves_stamp_settings_and_undoes_as_one_edit() -> None:
    result = run_page(
        IMAGE_BROWSER
        + r"""
      click("#weaveAddImage"); await settle(1000);
      Object.assign(page.S.images[0], {
        source_id: "48-night-moths", name: "48 Night Moths",
        placement: "once", repeats: 7, width_mm: 36, height_mm: 52,
        rotation_deg: 19, offset_around_deg: 359, offset_height_mm: 43,
        amplitude: 2.3, enabled: false, flip_x: true, invert: true,
        follow_lobes: 1.4, flow_coves: 0.7, extrusion_phase_offset: 0.27,
        fade_in_layers: 3, fade_out_layers: 4, layer_skip_enabled: true,
      });
      // Set apart from its picture's shape, its Width and Height stay as tuned.
      delete page.S.images[0].keep_proportions;
      click('[data-image-tab="0"]');
      type('[data-image-key="amplitude"]', "2.3"); await settle(1000);
      const before = JSON.parse(JSON.stringify(page.patternObject().images[0]));
      const history = weaveMode.historyState().length;
      click("#weaveImageBrowse"); await settle(0);
      click('[data-image-source-id="64-marigold-vine"]'); await settle(1000);
      out.after = JSON.parse(JSON.stringify(page.patternObject().images[0]));
      out.before = before;
      out.historyDelta = weaveMode.historyState().length - history;
      out.closed = $("#weaveImageGalleryOverlay").hidden;
      out.label = $("#weaveImageSourceName").textContent;
      weaveMode.undo(); await settle(1000);
      out.undo = JSON.parse(JSON.stringify(page.patternObject().images[0]));
      weaveMode.redo(); await settle(1000);
      out.redo = JSON.parse(JSON.stringify(page.patternObject().images[0]));
    """
    )
    before = result["before"]
    # Choosing a picture puts its Image on (requested 2026-12-06); every
    # other setting stays as it was tuned.
    assert before["enabled"] is False
    expected = {
        **before,
        "source_id": "64-marigold-vine",
        "name": "64 Marigold Vine",
        "data_base64": None,
        "blend_edges": False,
        "enabled": True,
    }
    assert result["after"] == expected
    assert result["undo"] == before and result["redo"] == expected
    assert result["historyDelta"] == 1 and result["closed"]
    assert result["label"] == "64 Marigold Vine"


def test_a_picture_chosen_for_an_image_keeping_proportions_sets_its_height() -> None:
    """Requested 2026-12-06: one Image placed once takes its picture's shape."""
    result = run_page(
        IMAGE_BROWSER
        + r"""
      click("#weaveAddImage"); await settle(1000);
      Object.assign(page.S.images[0], {placement: "once", width_mm: 36, height_mm: 52});
      click('[data-image-tab="0"]');
      type('[data-image-key="amplitude"]', "2.3"); await settle(1000);
      // The box is on: the Height shown is the square picture's, not the 52 saved.
      out.box = $("#weaveImageAspectLock").checked;
      out.shown = $('[data-image-key="height_mm"]').value;
      out.disabled = $('[data-image-key="height_mm"]').disabled;
      const history = weaveMode.historyState().length;
      click("#weaveImageBrowse"); await settle(0);
      click('[data-image-source-id="64-marigold-vine"]'); await settle(1000);
      out.after = page.patternObject().images[0];
      out.historyDelta = weaveMode.historyState().length - history;
      weaveMode.undo(); await settle(1000);
      out.undone = page.patternObject().images[0];
    """
    )
    assert result["box"] is True and result["disabled"] is True
    assert float(result["shown"]) == 36
    after = result["after"]
    assert after["source_id"] == "64-marigold-vine" and after["keep_proportions"] is True
    assert after["width_mm"] == 36 and after["height_mm"] == 36
    assert result["historyDelta"] == 1
    assert result["undone"]["height_mm"] == 52


def test_gallery_changes_only_the_selected_image() -> None:
    result = run_page(
        IMAGE_BROWSER
        + r"""
      click("#weaveAddImage"); click("#weaveAddImage"); click("#weaveAddImage");
      await settle(1000);
      const before = JSON.parse(JSON.stringify(page.patternObject().images));
      click('[data-image-tab="1"]');
      click("#weaveImageBrowse"); await settle(0);
      click('[data-image-source-id="78-babushka-boteh"]'); await settle(1000);
      out.before = before;
      out.after = JSON.parse(JSON.stringify(page.patternObject().images));
      click("#weaveImageBrowse"); await settle(0);
      out.selected = $$('[data-image-source-id]')
        .filter(card => card.getAttribute("aria-pressed") === "true")
        .map(card => card.dataset.imageSourceId);
      $("#weaveImageGalleryOverlay").dispatchEvent(new KeyboardEvent("keydown", {
        key: "Escape", bubbles: true,
      }));
      out.closed = $("#weaveImageGalleryOverlay").hidden;
    """
    )
    assert result["after"][0] == result["before"][0]
    assert result["after"][2] == result["before"][2]
    assert result["after"][1]["source_id"] == "78-babushka-boteh"
    assert result["selected"] == ["78-babushka-boteh"]
    assert result["closed"]


def test_gallery_traps_tab_focus_and_escape_returns_to_the_picker() -> None:
    result = run_page(
        IMAGE_BROWSER
        + r"""
      click("#weaveAddImage"); await settle(1000);
      click("#weaveImageBrowse"); await settle(0);
      const overlay = $("#weaveImageGalleryOverlay");
      $("#weaveImageGalleryClose").focus();
      overlay.dispatchEvent(new KeyboardEvent("keydown", {
        key: "Tab", shiftKey: true, bubbles: true,
      }));
      out.wrappedLast = document.activeElement?.dataset.imageSourceId;
      overlay.dispatchEvent(new KeyboardEvent("keydown", {key: "Tab", bubbles: true}));
      out.wrappedFirst = document.activeElement?.id;
      overlay.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
      out.closed = overlay.hidden;
      out.returned = document.activeElement?.id;
    """
    )
    assert result["wrappedLast"] == "188-southern-magnolia"
    assert result["wrappedFirst"] == "weaveImageGalleryClose"
    assert result["closed"] and result["returned"] == "weaveImageBrowse"


@pytest.mark.parametrize("source_id", ["01-slipstream", "64-marigold-vine"])
def test_a_late_upload_cannot_replace_a_newer_gallery_choice(source_id: str) -> None:
    scenario = r"""
      click("#weaveAddImage"); await settle(1000);
      const originalFetch = globalThis.fetch;
      let releaseUpload;
      globalThis.FileReader = class {
        readAsDataURL() {
          this.result = "data:image/png;base64,b2xkLWltYWdl";
          queueMicrotask(() => this.onload?.());
        }
      };
      globalThis.fetch = (url, options) => {
        if (String(url).includes("/api/images/upload")) {
          return new Promise(resolve => {
            releaseUpload = () => resolve(new Response(JSON.stringify({
              image: {name: "Older upload", data_base64: "b2xkLWltYWdl", placement: "once"},
            }), {headers: {"Content-Type": "application/json"}}));
          });
        }
        return originalFetch(url, options);
      };
      const input = $("#weaveImageFile");
      input.files = [{name: "older.png"}];
      input.dispatchEvent(new Event("change", {bubbles: true}));
      await settle(0);
      out.started = typeof releaseUpload === "function";
      click("#weaveImageBrowse"); await settle(0);
      click(`[data-image-source-id="${__SOURCE__}"]`); await settle(0);
      releaseUpload(); await settle(1000);
      out.image = page.patternObject().images[0];
      out.hint = $("#weaveImageSourceHint").textContent;
    """
    result = run_page(IMAGE_BROWSER + scenario.replace("__SOURCE__", json.dumps(source_id)))
    assert result["started"]
    assert result["image"]["source_id"] == source_id
    assert result["image"]["data_base64"] is None
    assert result["image"]["placement"] == "repeat"
    assert "Opening image" not in result["hint"]


@pytest.mark.parametrize("placement", ["repeat", "once"])
def test_uploading_a_picture_keeps_repeat_or_place_once_as_set(placement: str) -> None:
    """Pete, 2026-12-03: uploading his own tile used to switch Repeat to Place once."""
    scenario = r"""
      click("#weaveAddImage"); await settle(1000);
      Object.assign(page.S.images[0], {placement: __PLACEMENT__, offset_height_mm: 0, repeats: 6});
      click('[data-image-tab="0"]'); await settle(0);
      const originalFetch = globalThis.fetch;
      globalThis.FileReader = class {
        readAsDataURL() {
          this.result = "data:image/png;base64,bXktdGlsZQ==";
          queueMicrotask(() => this.onload?.());
        }
      };
      globalThis.fetch = (url, options) => {
        if (String(url).includes("/api/images/upload")) {
          return Promise.resolve(new Response(JSON.stringify({
            image: {name: "my-tile.png", data_base64: "bXktdGlsZQ==", placement: "once"},
          }), {headers: {"Content-Type": "application/json"}}));
        }
        return originalFetch(url, options);
      };
      const input = $("#weaveImageFile");
      input.files = [{name: "my-tile.png", size: 10}];
      input.dispatchEvent(new Event("change", {bubbles: true}));
      await settle(1000);
      out.image = page.patternObject().images[0];
      out.control = $('[data-image-key="placement"]').value;
    """
    result = run_page(IMAGE_BROWSER + scenario.replace("__PLACEMENT__", json.dumps(placement)))
    assert result["image"]["data_base64"] == "bXktdGlsZQ=="
    assert result["image"]["placement"] == placement
    assert result["control"] == placement
    assert result["image"]["offset_height_mm"] == 0
    assert result["image"]["repeats"] == 6


def test_picking_the_same_picture_again_puts_an_image_that_is_off_back_on() -> None:
    """Requested 2026-12-06: choosing a picture turns its Image on."""
    result = run_page(
        IMAGE_BROWSER
        + r"""
      click("#weaveAddImage"); await settle(1000);
      toggle('[data-image-key="enabled"]', false); await settle(1000);
      out.off = page.patternObject().images[0].enabled;
      out.offTab = $('[data-image-tab="0"]').classList.contains("is-off");
      const source = page.patternObject().images[0].source_id;
      const history = weaveMode.historyState().length;
      click("#weaveImageBrowse"); await settle(0);
      click(`[data-image-source-id="${source}"]`); await settle(1000);
      out.on = page.patternObject().images[0].enabled;
      out.sameSource = page.patternObject().images[0].source_id === source;
      out.switch = $('[data-image-key="enabled"]').checked;
      out.onTab = $('[data-image-tab="0"]').classList.contains("is-off");
      out.historyDelta = weaveMode.historyState().length - history;
      out.closed = $("#weaveImageGalleryOverlay").hidden;
      weaveMode.undo(); await settle(1000);
      out.undone = page.patternObject().images[0].enabled;
      // Picking it once more while it is on changes nothing and adds no step.
      weaveMode.redo(); await settle(1000);
      const again = weaveMode.historyState().length;
      click("#weaveImageBrowse"); await settle(0);
      click(`[data-image-source-id="${source}"]`); await settle(1000);
      out.repickDelta = weaveMode.historyState().length - again;
    """
    )
    assert result["off"] is False and result["offTab"] is True
    assert result["on"] is True and result["sameSource"]
    assert result["switch"] is True and result["onTab"] is False
    assert result["historyDelta"] == 1 and result["closed"]
    assert result["undone"] is False
    assert result["repickDelta"] == 0


def test_uploading_a_picture_puts_its_image_on() -> None:
    """Requested 2026-12-06: choosing a picture turns its Image on."""
    result = run_page(
        IMAGE_BROWSER
        + r"""
      click("#weaveAddImage"); await settle(1000);
      toggle('[data-image-key="enabled"]', false); await settle(1000);
      out.off = page.patternObject().images[0].enabled;
      const history = weaveMode.historyState().length;
      const originalFetch = globalThis.fetch;
      globalThis.FileReader = class {
        readAsDataURL() {
          this.result = "data:image/png;base64,bXktdGlsZQ==";
          queueMicrotask(() => this.onload?.());
        }
      };
      globalThis.fetch = (url, options) => {
        if (String(url).includes("/api/images/upload")) {
          return Promise.resolve(new Response(JSON.stringify({
            image: {name: "my-tile.png", data_base64: "bXktdGlsZQ==", placement: "once"},
          }), {headers: {"Content-Type": "application/json"}}));
        }
        return originalFetch(url, options);
      };
      const input = $("#weaveImageFile");
      input.files = [{name: "my-tile.png", size: 10}];
      input.dispatchEvent(new Event("change", {bubbles: true}));
      await settle(1000);
      out.image = page.patternObject().images[0];
      out.switch = $('[data-image-key="enabled"]').checked;
      out.historyDelta = weaveMode.historyState().length - history;
    """
    )
    assert result["off"] is False
    assert result["image"]["data_base64"] == "bXktdGlsZQ=="
    assert result["image"]["enabled"] is True and result["switch"] is True
    assert result["historyDelta"] == 1
