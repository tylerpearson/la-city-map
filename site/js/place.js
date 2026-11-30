// Where to put a floating tip so it stays inside its box. Pure, for tests and both tips.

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
