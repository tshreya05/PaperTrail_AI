import { Check, ChevronDown, FileText } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import type { Stance } from "./types";

export const STANCE_STYLE: Record<
  Stance,
  { label: string; pill: string; tint: string; icon: string; dot: string; border: string }
> = {
  supporting: {
    label: "Supports",
    pill: "bg-supports-bg text-green-700",
    tint: "bg-green-50 border-green-100",
    icon: "text-supports",
    dot: "bg-supports",
    border: "border-green-100",
  },
  contradicting: {
    label: "Contradicts",
    pill: "bg-contradicts-bg text-red-700",
    tint: "bg-red-50 border-red-100",
    icon: "text-contradicts",
    dot: "bg-contradicts",
    border: "border-red-100",
  },
  not_addressing: {
    label: "Not Addressed",
    pill: "bg-unaddressed-bg text-amber-700",
    tint: "bg-amber-50 border-amber-100",
    icon: "text-unaddressed",
    dot: "bg-unaddressed",
    border: "border-amber-100",
  },
};

export function StancePill({ stance }: { stance: Stance }) {
  const s = STANCE_STYLE[stance];
  return <span className={`shrink-0 rounded-full px-3 py-1 text-xs font-semibold ${s.pill}`}>{s.label}</span>;
}

export function PdfIcon({ className = "" }: { className?: string }) {
  return (
    <span className={`flex h-9 w-8 shrink-0 items-center justify-center rounded-md bg-red-50 ${className}`} aria-hidden>
      <FileText size={18} className="text-contradicts" />
    </span>
  );
}

export function Spinner({ size = 18 }: { size?: number }) {
  return (
    <span
      className="spinner inline-block rounded-full border-2 border-primary/30 border-t-primary"
      style={{ width: size, height: size }}
      role="presentation"
    />
  );
}

export interface DropdownItem {
  key: string;
  label: ReactNode;
  onSelect: () => void;
  selected?: boolean;
}

/** Button that opens a small menu. Closes on outside click or Escape. */
export function Dropdown({
  button,
  items,
  align = "left",
  buttonClass = "",
  label,
}: {
  button: ReactNode;
  items: DropdownItem[];
  align?: "left" | "right";
  buttonClass?: string;
  label: string;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDoc);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDoc);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);
  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={label}
        onClick={() => setOpen((o) => !o)}
        className={buttonClass}
      >
        {button}
      </button>
      {open && (
        <div
          role="menu"
          className={`absolute z-30 mt-2 min-w-[200px] rounded-xl border border-line bg-white p-1 text-ink shadow-xl ${
            align === "right" ? "right-0" : "left-0"
          }`}
        >
          {items.map((it) => (
            <button
              key={it.key}
              role="menuitem"
              type="button"
              onClick={() => {
                setOpen(false);
                it.onSelect();
              }}
              className="flex w-full items-center justify-between gap-3 rounded-lg px-3 py-2 text-left text-sm hover:bg-canvas"
            >
              <span className="truncate">{it.label}</span>
              {it.selected && <Check size={14} className="text-primary" />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export function SmallSelect(props: { label: string; value: string; items: DropdownItem[] }) {
  return (
    <Dropdown
      label={props.label}
      items={props.items}
      align="right"
      buttonClass="flex items-center gap-1.5 rounded-lg border border-line bg-white px-3 py-1.5 text-xs font-medium text-ink hover:bg-canvas"
      button={
        <>
          <span className="max-w-[140px] truncate">{props.value}</span>
          <ChevronDown size={13} />
        </>
      }
    />
  );
}

export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="card max-h-[85vh] w-full max-w-lg overflow-auto"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-bold">{title}</h2>
          <button onClick={onClose} className="rounded-lg px-2 py-1 text-sm text-muted hover:bg-canvas" aria-label="Close">
            ✕
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}
