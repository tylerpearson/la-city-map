// The block panel: the open block, or the searched parcel on no block, or nothing. Each is worded
// in its own region, whatever region the rest of the page follows. It follows the store's block,
// focus and place (and the house mode its row is colored by). Emptied, it hides at once, before
// any block loads, so whatever measures the map right after a close (main.js mapCover) sees it gone.
import { renderBlock } from "./block.js";
import { renderParcel } from "./parcelcard.js";
import { houseMode, isTractMode } from "./scales.js";
import { changed } from "./state.js";

// `page` gets the "block-open" class while the panel shows. `blockFor(ref)` resolves a block
// reference (blockref.js) to its block (data.block). `onClose` is the panel's own close (×). `drawn()` settles once the panel shows
// the current block or place.
export function createPanel(el, { page, blockFor, regions, store, onClose }) {
  let drawn = Promise.resolve();

  const show = (draw) => {
    el.hidden = !draw;
    page.classList.toggle("block-open", !!draw);
    draw?.();
  };

  const drawBlock = async ({ block: ref, focus }) => {
    if (!ref) return show(null);
    const block = await blockFor(ref); // blocks are loaded before they're opened: from the cache
    const now = store.get();
    if (now.block !== ref || now.focus !== focus || now.place) return; // superseded meanwhile
    show(block && (() => renderBlock(el, block, {
      onClose, focus, mode: houseMode(now.mode), region: regions.get(block.rg) })));
  };

  const draw = (state) => {
    const { place } = state;
    if (!place) return drawBlock(state);
    const region = regions.get(place.rg ?? state.region);
    show(() => renderParcel(el, place, { onClose, region }));
    return Promise.resolve();
  };

  store.subscribe((state, prev) => {
    // The map legend keys the row's colors only while it shows the same parcel scale.
    el.classList.toggle("needs-key", isTractMode(state.mode) || state.level === "cells");
    if (changed(state, prev, "block", "focus", "place") || houseMode(state.mode) !== houseMode(prev.mode)) {
      drawn = draw(state);
    }
  });
  return { drawn: () => drawn };
}
