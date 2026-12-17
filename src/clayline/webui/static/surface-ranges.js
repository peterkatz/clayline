"use strict";

// Weaves and Images share each slider with a number box. The thumb covers a
// useful span for this piece. Only the number box defines what may be entered.
window.claylineSurfaceRanges = (() => {
  const counts = new Set(["wideN", "softN", "bendN", "repeats"]);
  const lengths = new Set(["space", "bandSpacing", "depth", "width_mm", "height_mm", "pattern_size_mm", "feather_mm"]);
  const offsets = new Set(["offset_height_mm", "offset_around_deg"]);
  const display = (n, mult) => Number((n * mult).toFixed(mult < 1 ? 3 : 4));
  const label = (v, unit) => unit ? v + " " + unit : String(v);

  function spacing({ wide, tall }, wall) {
    // A diagonal repeat can span both dimensions. A closed pot fits whole
    // waves around a lap, while a level pattern can use the full height.
    const span = wall ? Math.hypot(wide, tall) : Math.max(wide, tall);
    return Math.max(100, Math.ceil(span / 10) * 10);
  }

  // The wall counts cycles in two directions. Rotation turns the wave and
  // the per-layer shift adds a second horizontal component. The reciprocal
  // gradient length is the spacing normal to the ridges, before local
  // stretch and Twirl. Reading a saved pattern never changes its phase.
  function wallPitch({ space, shift, turn = 0, rotateDesign }, layer) {
    if (!shift || !(layer > 0)) return space;
    // A rigid rotation turns both components, preserving their combined length.
    if (rotateDesign) return 1 / Math.hypot(1 / space, shift / layer);
    const angle = turn * Math.PI / 180;
    const rate = Math.hypot(Math.cos(angle) / space, shift / layer - Math.sin(angle) / space);
    // Opposing shift and rotation can exactly cancel. There is no angle
    // to preserve in that case, so leave the wavelength independently editable.
    return rate * space > 1e-10 ? 1 / rate : null;
  }

  function resizePitch({ space, shift }, pitch, target) {
    // Scale both components together. This preserves existing stretch,
    // rotation, skew, and the sign of the layer shift.
    return { wavelength: space * (target / pitch), twist: shift * (pitch / target) };
  }

  // Give the first few millimetres more travel on long sliders. A quarter
  // of the track reaches 1/16 of the span. Keys still nudge in real units.
  function position(value, lo, hi, curved) {
    const fraction = hi > lo ? (value - lo) / (hi - lo) : 0;
    return curved ? Math.sqrt(fraction) : fraction;
  }

  function range(layer, name, key, lo, hi, step, unit = "", mult = 1, beside = "") {
    const curved = ((key === "space" || key === "bandSpacing") && hi > 100) || (key === "depth" && hi > 15);
    const inches = unit === "mm" && window.claylineUnits.label() === "in";
    if (inches) {
      unit = "in";
      mult = window.claylineUnits.fromMm(1);
      lo = Math.ceil(lo * mult * 1000) / 1000;
      hi = Math.floor(hi * mult * 1000) / 1000;
      step = Number((step * mult).toFixed(3));
    }
    const v = display(layer[key], mult);
    const integer = counts.has(key);
    const floor = offsets.has(key) ? "" : ' min="' + lo + '"';
    const ceiling = lengths.has(key) || offsets.has(key) || key === "scale" ? ""
      : ' max="' + (key === "repeats" ? 4096 : hi) + '"';
    lo = Math.min(lo, v);
    hi = Math.max(hi, v);
    const fraction = position(v, lo, hi, curved);
    const attrs = 'data-key="' + key + '" data-mult="' + mult + '" step="' + (integer ? 1 : "any") + '"';
    return (
      '<div class="ctrl"><div class="between"><label for="sl-' + key + '">' + name + "</label>" +
      beside + '<span class="numeric"><input type="number" aria-label="' + name + ' value" id="num-' +
      key + '" ' + attrs + floor + ceiling + ' value="' + v + '">' + unit + "</span></div>" +
      '<input type="range" id="sl-' + key + '" ' + attrs + ' min="' + lo + '" max="' + hi +
      '" data-nudge="' + step + '" data-unit="' + unit + '"' + (curved ? ' data-curved="1"' : "") +
      ' value="' + (curved ? lo + fraction * (hi - lo) : v) + '" aria-valuetext="' + label(v, unit) +
      '" style="--pos:' + 100 * fraction + '%"></div>'
    );
  }

  function read(slider) {
    const lo = +slider.min, hi = +slider.max, step = +slider.dataset.nudge;
    const v = +slider.value;
    if (v <= lo || v >= hi) return v;
    const value = slider.dataset.curved ? lo + (v - lo) ** 2 / (hi - lo) : v;
    const snapped = Number((Math.round(value / step) * step).toFixed(6));
    return Math.max(lo, Math.min(hi, snapped));
  }

  function sync(slider, value) {
    if (value < +slider.min) slider.min = value;
    if (value > +slider.max) slider.max = value;
    const lo = +slider.min, hi = +slider.max;
    const fraction = position(value, lo, hi, slider.dataset.curved);
    slider.value = slider.dataset.curved ? lo + fraction * (hi - lo) : value;
    slider.setAttribute("aria-valuetext", label(value, slider.dataset.unit));
    slider.style.setProperty("--pos", 100 * fraction + "%");
  }

  return { range, spacing, wallPitch, resizePitch, read, sync, display };
})();
