/** Minimum gap between the popover and the viewport edges (px). */
const VIEWPORT_MARGIN = 8;
/** Gap between the trigger button and the popover (px). */
const TRIGGER_GAP = 8;

export interface PopoverPosition {
  top: number;
  left: number;
}

/**
 * Compute a fixed-position placement that keeps the popover fully inside the viewport.
 * Prefers showing above the trigger, flips below when there is not enough room,
 * and clamps horizontally so it never overflows the left/right edges.
 */
export function computePopoverPosition(
  trigger: Pick<DOMRect, 'top' | 'bottom' | 'left' | 'width'>,
  popover: { width: number; height: number },
  viewport: { width: number; height: number },
): PopoverPosition {
  const maxLeft = viewport.width - popover.width - VIEWPORT_MARGIN;
  const centeredLeft = trigger.left + trigger.width / 2 - popover.width / 2;
  const left = Math.max(VIEWPORT_MARGIN, Math.min(centeredLeft, maxLeft));

  const aboveTop = trigger.top - TRIGGER_GAP - popover.height;
  const belowTop = trigger.bottom + TRIGGER_GAP;
  let top: number;
  if (aboveTop >= VIEWPORT_MARGIN) {
    top = aboveTop;
  } else if (belowTop + popover.height <= viewport.height - VIEWPORT_MARGIN) {
    top = belowTop;
  } else {
    // Neither side fits completely: use the roomier side, clamped to the viewport.
    const roomAbove = trigger.top;
    const roomBelow = viewport.height - trigger.bottom;
    top = roomBelow >= roomAbove ? belowTop : aboveTop;
    top = Math.max(VIEWPORT_MARGIN, Math.min(top, viewport.height - popover.height - VIEWPORT_MARGIN));
  }

  return { top, left };
}
