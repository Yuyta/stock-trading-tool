import { useState, useRef, useEffect } from 'react';
import { HelpCircle } from 'lucide-react';
import { GLOSSARY } from '../constants/glossary';

interface HelpTooltipProps {
  termKey: keyof typeof GLOSSARY;
}

export function HelpTooltip({ termKey }: HelpTooltipProps) {
  const [open, setOpen] = useState(false);
  const wrapperRef = useRef<HTMLSpanElement>(null);
  const entry = GLOSSARY[termKey];

  useEffect(() => {
    if (!open) return;
    const handleOutside = (e: MouseEvent) => {
      if (wrapperRef.current && !wrapperRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', handleOutside);
    return () => document.removeEventListener('mousedown', handleOutside);
  }, [open]);

  if (!entry) return null;

  return (
    <span className="help-tooltip-wrapper" ref={wrapperRef}>
      <button
        type="button"
        className="help-tooltip-btn"
        onClick={(e) => {
          e.stopPropagation();
          setOpen((prev) => !prev);
        }}
        aria-label={`${entry.title}の説明`}
        aria-expanded={open}
      >
        <HelpCircle size={13} />
      </button>
      {open && (
        <div className="help-tooltip-popover" role="tooltip" onClick={(e) => e.stopPropagation()}>
          <div className="help-tooltip-title">{entry.title}</div>
          <p className="help-tooltip-text">{entry.summary}</p>
          <p className="help-tooltip-guide">{entry.guide}</p>
        </div>
      )}
    </span>
  );
}
