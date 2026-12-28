/** Measure the free space around the camera axis in CSS pixels. */
export function flightView(width, height, header, cue, panel, controls) {
  // On short screens the guidance moves out of the panel to just below the header.
  const top = Math.max(header.bottom, cue.top < panel.top ? cue.bottom : 0);
  const bottom = Math.min(panel.top, controls.top);
  const left = width / 2 - header.left;
  const right = header.right - width / 2;
  // Leave room for the crosshair and a separate chevron on either side.
  const clearance = Math.max(0, Math.min(60, left, right, (bottom - top) / 2));
  const centerY = Math.max(top + clearance, Math.min(height / 2, bottom - clearance));
  return {
    centerY, scale: clearance / 60, left, right, up: centerY - top, down: bottom - centerY,
  };
}

/** Shift the chase view just enough to clear the HUD. Zoom out only if the plane cannot fit. */
export function chaseFrame({ up, down }, above, below) {
  const zoom = Math.min(1, Math.max(1, up + down) / (above + below));
  const shift = Math.max(below * zoom - down, Math.min(0, up - above * zoom));
  return { zoom, shift };
}

/** Clip along the port's true bearing, keeping the whole marker inside the flight view. */
export function targetMarker(view, x, y, radius) {
  const margin = 18 * view.scale;
  const horizontal = x < 0 ? view.left : view.right;
  const vertical = y < 0 ? view.up : view.down;
  const fraction = Math.max(0, Math.min(1, x ? (horizontal - margin) / Math.abs(x) : 1,
    y ? (vertical - margin) / Math.abs(y) : 1));
  const clipped = fraction < 1;
  const fits = radius >= 5 && radius + 1 <= Math.min(view.left, view.right, view.up, view.down);
  return {
    x: x * fraction, y: y * fraction,
    clipped, angle: clipped ? Math.atan2(y, x) : 0,
    ring: !clipped && fits ? radius : 0,
  };
}
