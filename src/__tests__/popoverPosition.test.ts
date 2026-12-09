import { describe, it, expect } from 'vitest';
import { computePopoverPosition } from '../utils/popoverPosition';

const viewport = { width: 375, height: 812 };
const popover = { width: 280, height: 120 };

function trigger(left: number, top: number, size = 13) {
  return { left, top, bottom: top + size, width: size };
}

describe('computePopoverPosition', () => {
  it('centers above the trigger when there is room', () => {
    const pos = computePopoverPosition(trigger(180, 400), popover, viewport);
    expect(pos.left).toBeCloseTo(180 + 6.5 - 140);
    expect(pos.top).toBe(400 - 8 - 120);
  });

  it('clamps to the left edge for a trigger near the left side', () => {
    const pos = computePopoverPosition(trigger(10, 400), popover, viewport);
    expect(pos.left).toBe(8);
  });

  it('clamps to the right edge for a trigger near the right side', () => {
    const pos = computePopoverPosition(trigger(360, 400), popover, viewport);
    expect(pos.left).toBe(375 - 280 - 8);
  });

  it('flips below the trigger when there is no room above', () => {
    const pos = computePopoverPosition(trigger(180, 50), popover, viewport);
    expect(pos.top).toBe(50 + 13 + 8);
  });

  it('stays inside the viewport when neither side fits', () => {
    const tall = { width: 280, height: 500 };
    const small = { width: 375, height: 600 };
    const pos = computePopoverPosition(trigger(180, 250), tall, small);
    expect(pos.top).toBeGreaterThanOrEqual(8);
    expect(pos.top + tall.height).toBeLessThanOrEqual(600 - 8);
  });
});
