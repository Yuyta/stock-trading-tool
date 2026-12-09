import { useState, useRef, useEffect, useLayoutEffect, useCallback, useId } from 'react';
import { createPortal } from 'react-dom';
import { HelpCircle } from 'lucide-react';
import { GLOSSARY } from '../constants/glossary';
import { computePopoverPosition, type PopoverPosition } from '../utils/popoverPosition';

interface HelpTooltipProps {
  termKey: keyof typeof GLOSSARY;
}

export function HelpTooltip({ termKey }: HelpTooltipProps) {
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState<PopoverPosition | null>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const popoverRef = useRef<HTMLDivElement>(null);
  const popoverId = useId();
  const entry = GLOSSARY[termKey];

  const updatePosition = useCallback(() => {
    const button = buttonRef.current;
    const popover = popoverRef.current;
    if (!button || !popover) return;
    const viewport = {
      width: document.documentElement.clientWidth || window.innerWidth,
      height: document.documentElement.clientHeight || window.innerHeight,
    };
    const rect = button.getBoundingClientRect();
    // Trigger scrolled out of view: close instead of leaving the popover pinned to the edge.
    if (rect.bottom < 0 || rect.top > viewport.height) {
      setOpen(false);
      return;
    }
    setPosition(
      computePopoverPosition(
        rect,
        { width: popover.offsetWidth, height: popover.offsetHeight },
        viewport,
      ),
    );
  }, []);

  // Measure and place before paint so the popover never flashes off-screen.
  useLayoutEffect(() => {
    if (!open) {
      setPosition(null);
      return;
    }
    updatePosition();
  }, [open, updatePosition]);

  useEffect(() => {
    if (!open) return;
    const handleOutside = (e: PointerEvent) => {
      const target = e.target as Node;
      if (buttonRef.current?.contains(target) || popoverRef.current?.contains(target)) return;
      setOpen(false);
    };
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false);
        buttonRef.current?.focus();
      }
    };
    document.addEventListener('pointerdown', handleOutside);
    document.addEventListener('keydown', handleKey);
    window.addEventListener('resize', updatePosition);
    // Capture scrolls from any scrollable ancestor, not just the window.
    window.addEventListener('scroll', updatePosition, true);
    return () => {
      document.removeEventListener('pointerdown', handleOutside);
      document.removeEventListener('keydown', handleKey);
      window.removeEventListener('resize', updatePosition);
      window.removeEventListener('scroll', updatePosition, true);
    };
  }, [open, updatePosition]);

  if (!entry) return null;

  return (
    <span className="help-tooltip-wrapper">
      <button
        ref={buttonRef}
        type="button"
        className="help-tooltip-btn"
        onClick={(e) => {
          e.stopPropagation();
          setOpen((prev) => !prev);
        }}
        aria-label={`${entry.title}の説明`}
        aria-expanded={open}
        aria-describedby={open ? popoverId : undefined}
      >
        <HelpCircle size={13} />
      </button>
      {open &&
        createPortal(
          <div
            ref={popoverRef}
            id={popoverId}
            className="help-tooltip-popover"
            role="tooltip"
            style={
              position
                ? { top: position.top, left: position.left }
                : { top: 0, left: 0, visibility: 'hidden' }
            }
            onClick={(e) => e.stopPropagation()}
          >
            <div className="help-tooltip-title">{entry.title}</div>
            <p className="help-tooltip-text">{entry.summary}</p>
            <p className="help-tooltip-guide">{entry.guide}</p>
          </div>,
          document.body,
        )}
    </span>
  );
}
