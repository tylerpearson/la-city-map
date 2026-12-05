// Turns the live map page into the link-preview cover (site/og.jpg): hides every control, lets
// the map fill the frame at `view` ({ center: [lng, lat], zoom }) and sets the title over it.
// tools/og.sh evaluates `(<this file>)(view)` in the page through gstack browse; the promise
// settles once the map has drawn the view.
async ({ center, zoom }) => {
  const css = `
    .rail, #legend, .map-tools, #block, #map-tip, .maplibregl-control-container { display: none !important; }
    .og {
      position: fixed; inset: 0; z-index: 10; pointer-events: none;
      display: flex; flex-direction: column; justify-content: center; padding: 0 64px;
      background: linear-gradient(90deg, var(--surface) 0%, var(--surface) 62%, rgb(252 252 251 / 0) 82%);
    }
    .og h1 { margin: 0; font: 400 76px/1 var(--serif); letter-spacing: -0.025em; color: var(--ink); }
    .og p { margin: 14px 0 0; font: 400 38px/1.1 var(--serif); color: var(--ink-2); }
    .og .ramp { display: flex; width: 300px; height: 14px; margin-top: 36px; border-radius: 2px; overflow: hidden; }
    .og .ramp i { flex: 1; }`;
  const ramp = ["#dfa03a", "#dc7b3b", "#c95148", "#a2355f", "#6f286c", "#3a1f5c"]; // site/js/scales.js RAMP
  document.head.insertAdjacentHTML("beforeend", `<style>${css}</style>`);
  document.body.insertAdjacentHTML("beforeend",
    `<div class="og"><h1>The Tax Next Door</h1><p>The Prop 13 Gap</p><div class="ramp">${ramp.map((c) => `<i style="background:${c}"></i>`).join("")}</div></div>`);

  // The page keeps its map private: catch the instance on its next repaint, which the
  // layout change above (the rail gone, the map wider) brings about.
  const map = await new Promise((resolve) => {
    const proto = maplibregl.Map.prototype, repaint = proto.triggerRepaint;
    proto.triggerRepaint = function () { proto.triggerRepaint = repaint; resolve(this); return repaint.apply(this, arguments); };
  });
  map.jumpTo({ center, zoom, bearing: 0, pitch: 0 });
  await new Promise((resolve) => map.once("idle", resolve));
  await document.fonts.ready;
  return "ok";
}
