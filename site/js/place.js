// Where floating things sit in a box: a tip kept inside it, and the edges overlays cover. Pure, for tests.

// Top-left corner for a tip of `size` near `point`, inside a box of `box` (all in the box's
// pixels): `gap` right of and below the point, flipped to the other side when it would cross
// the box's far edge, and clamped to the box.
export function tipCorner(point, size, box, gap = 14) {
  const axis = (p, s, b) => {
    const after = p + gap;
    const at = after + s <= b ? after : p - gap - s;
    return Math.max(0, Math.min(at, b - s));
  };
  return { x: axis(point.x, size.width, box.width), y: axis(point.y, size.height, box.height) };
}

// Horizontal shift, as a share of the tip's own width, for a tip anchored at `share` (0-1) of
// its box's width: 0 at the left edge, 1 at the right, so the tip never crosses either edge.
export const anchorShift = (share) => Math.max(0, Math.min(1, share));

// Pixels along a box's top and bottom edges that overlays cover, as { top, bottom }. `box` and
// each overlay are { top, bottom, height } rects in one frame; a missing (hidden) or flat overlay,
// or one wholly outside the box, covers nothing. An overlay over the box's upper half covers its
// top, any other its bottom.
export function coverOf(box, overlays) {
  const cover = { top: 0, bottom: 0 };
  for (const r of overlays) {
    if (!r?.height || r.bottom <= box.top || r.top >= box.bottom) continue;
    if (r.top + r.bottom < box.top + box.bottom) cover.top = Math.max(cover.top, r.bottom - box.top);
    else cover.bottom = Math.max(cover.bottom, box.bottom - r.top);
  }
  return cover;
}
