"use strict";

// The artwork-specific parts of the surface editor. The window owns the
// document, preview, layer list, controls, shortcuts and history in both modes.
window.claylineImageStudio = function ({ api, $, button, ic, esc, range, infoRow, lengthText }) {
  const catalogue = () => api.catalogue();
  const source = (id) => catalogue().find((entry) => entry.id === id);
  const title = (image) => image.name || "Image";
  const clean = (name) => name.replace(/^\d+[a-z]?\s+/i, "");
  const choices = ["01-slipstream", "04-river-stones", "09-whorl-field", "22-coral-maze", "25-pressed-fern", "64-marigold-vine"];
  function starters() {
    const picks = choices.map(source).filter(Boolean);
    $("artLooks").innerHTML = picks.map((s) =>
      button("art:" + esc(s.id),
        '<img src="' + esc(s.preview_url) + '" alt=""><span>' + esc(clean(s.name)) +
        "</span><i>" + ic("check") + "</i>", false, "look artLook"),
    ).join("");
  }
  function selection(w, add) {
    $("artLooks").querySelectorAll("button").forEach((b) => {
      b.setAttribute("aria-pressed", String(!add && b.dataset.a === "art:" + w?.source_id));
    });
    $("artHelp").textContent = add
      ? "Choose a depth map or add your own artwork."
      : "Choose a picture to replace the selected image. Its settings stay in place.";
  }
  function thumbnail(image) {
    const src = source(image.source_id)?.preview_url;
    return src ? '<img class="artThumb" src="' + esc(src) + '" alt="">' : ic("images");
  }
  function layer(image, index) {
    return thumbnail(image) + '<span class="name"><strong>Image ' + (index + 1) + '</strong><small>' +
      (image.on ? esc(title(image)) : "Hidden") + "</small></span>";
  }
  function rail(entries) {
    if (!entries.length)
      return '<p class="field-hint">Wrap a repeating pattern or place a single image on the clay.</p>';
    return entries.map((image, i) =>
      '<div class="artRailItem">' + thumbnail(image) + '<span><strong>' + (i + 1) + " · " +
      esc(title(image)) + '</strong><small>' + (image.enabled === false ? "Hidden" :
        (image.placement === "once" ? "Placed once" : "Repeating") + " · " + lengthText(image.amplitude) + " depth") +
      "</small></span></div>",
    ).join("");
  }
  function empty(count) {
    return (
      '<div class="sectionTitle"><div><div class="kicker">Artwork</div><h1 class="serif">' +
      (count ? "Add Image " + (count + 1) : "Add an image") +
      "</h1></div>" + (count ? button("cancelAdd", "Cancel") : "") + '</div>' +
      '<div class="artDrop">' + ic("images") +
      '<strong>Drop a picture here</strong><p>Upload your own artwork or choose a starting point on the left.</p>' +
      button("upload", "Upload image…", null, "primary") + "</div>" +
      '<div class="section artTones"><strong class="label">How tones shape the surface</strong>' +
      '<div class="toneStrip"></div><div class="between"><span>Recessed</span><span>Level</span><span>Raised</span></div>' +
      '<p class="hint">Dark areas press in. Light areas push out. Middle gray and transparent areas leave the clay unchanged.</p></div>'
    );
  }
  function toggle(field, text, checked) {
    return '<label class="toggle"><input type="checkbox" id="art-' + field + '" data-art="' + field + '" ' +
      (checked ? "checked" : "") + ">" + text + "</label>";
  }
  // Leave room for cropping small pieces. A rotated repeat can run the
  // short side of a wide picture around the form.
  const reach = (mm) => Math.max(300, Math.ceil(mm / 10) * 10);
  function fit(w, wide) {
    const aspect = w.size?.width / w.size?.height || 1;
    const across = wide * Math.max(1, aspect * Math.abs(Math.sin((w.rotation_deg || 0) * Math.PI / 180)));
    const feather = Math.max(20, Math.min(w.width_mm, w.laidHeight || w.height_mm) / 2);
    return { aspect, pattern_size_mm: reach(across), feather_mm: feather };
  }
  function panel(w, wall, { wide, tall: height, bead = 5 }) {
    const once = w.placement === "once";
    const auto = w.repeat_size_mode === "proportional";
    const locked = once && w.keep_proportions;
    const { aspect, pattern_size_mm, feather_mm } = fit(w, wide);
    const width = locked ? Math.max(wide, height * aspect) : wide;
    // Offer at least one copy per coil across the surface. The engine
    // accepts up to 4096 through the number box on any size piece.
    const copies = Math.min(4096, Math.max(48, Math.ceil(wide / bead)));
    const size = once ? range("Width", "width_mm", 0.1, reach(width), 0.1, "mm") +
        toggle("keep_proportions", "Keep proportions", locked) +
        (locked
          ? '<p id="artHeight" class="hint"></p>'
          : range("Height", "height_mm", 0.1, reach(height), 0.1, "mm") +
            range("Scale both", "scale", 1, 400, 1, "%"))
      : '<div class="tabs sizing">' +
        button("sizing:proportional", "Fit to size", auto) +
        button("sizing:manual", "Set copies", !auto) + "</div>" +
        (auto ? range("Pattern size", "pattern_size_mm", 0.1, pattern_size_mm, 0.1, "mm")
              : range(wall ? "Copies across" : "Copies around", "repeats", 1, copies, 1) +
                range("Repeat height", "height_mm", 0.1, reach(height), 0.1, "mm")) +
        '<p class="hint" id="artFit"></p>';
    return (
      '<div class="artSource"><canvas id="artThumb" width="112" height="112"></canvas>' +
      '<div><strong title="' + esc(title(w)) + '">' + esc(title(w)) + '</strong><small>' +
      (w.uploaded ? "Uploaded artwork" : "Catalogue depth map") + "</small></div>" +
      button("upload", "From file…", null, "text", "Replace from file…") + "</div>" +
      range("Depth", "depth", 0, wall?.depthGuide ?? 15, 0.05, "mm") +
      '<div class="artTransforms">' +
      button("mirror:flip_x", "Flip left/right", !!w.flip_x, "", "Flip left to right") +
      button("mirror:flip_y", "Flip up/down", !!w.flip_y, "", "Flip up and down") +
      button("mirror:invert", "Invert", !!w.invert) + "</div>" +
      '<div class="section artSizing"><div class="between"><strong class="label">Placement</strong>' +
      (wall ? button("fitWall", "Fit to wall", null, "text") : "") +
      '</div><div class="tabs">' +
      button("place:repeat", "Repeat", !once) + button("place:once", "Place once", once) +
      "</div>" + size + (once ? "" : toggle("blend_edges", "Blend edges", w.blend_edges)) +
      '</div><div class="section artPosition"><div class="between"><strong class="label">Position</strong>' +
      button("center", "Center", null, "text") + "</div>" +
      range(wall ? "Across" : "Around", "offset_around_deg", -180, 180, 1, "°") +
      range("Up", "offset_height_mm", wall ? -height / 2 : -height, wall ? height / 2 : height, 0.5, "mm") +
      range("Rotate", "rotation_deg", -180, 180, 1, "°") +
      (once ? range("Skew", "skew_deg", -60, 60, 1, "°") +
        range("Edge feather", "feather_mm", 0, feather_mm, 0.1, "mm") : "") +
      infoRow("follow", "Follow the form", w.lobes || w.coves ? "On" : "Off", w.lobes || w.coves) +
      "</div>"
    );
  }
  function update(w, wall) {
    if ($("artHeight")) $("artHeight").textContent = w.laidHeight
      ? "Height follows width · " + lengthText(w.laidHeight)
      : "Height follows the picture’s proportions.";
    if ($("artFit")) $("artFit").textContent = wall
      ? "Whole copies fit across the printed surface."
      : document.getElementById("weaveImageFit").textContent;
    const canvas = $("artThumb");
    if (canvas) paint(canvas, w, false);
  }
  // The engine's grayscale preview already includes inversion, blending,
  // transparency and flips. Restore the picture's aspect ratio for inspection.
  function paint(canvas, w, joins, port) {
    const image = api.preview();
    const ratio = w?.size?.width / w?.size?.height || 1;
    if (port) {
      const width = Math.min(port.clientWidth * 0.86, port.clientHeight * 0.8 * ratio);
      canvas.style.width = Math.max(1, width) + "px";
      canvas.style.height = Math.max(1, width / ratio) + "px";
      canvas.width = canvas.height = joins ? 768 : 256;
    }
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#808080";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    if (!image) return;
    const columns = joins ? 3 : 1;
    const x = port ? canvas.width / columns : canvas.width * Math.min(1, ratio);
    const y = port ? canvas.height / columns : canvas.height * Math.min(1, 1 / ratio);
    for (let row = 0; row < columns; row++) {
      for (let col = 0; col < columns; col++)
        ctx.drawImage(image, port ? col * x : (canvas.width - x) / 2, port ? row * y : (canvas.height - y) / 2, x, y);
    }
  }
  return { starters, selection, rail, layer, empty, panel, update, paint, fit };
};
