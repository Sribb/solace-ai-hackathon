import { useRef, type KeyboardEvent } from "react";
import type { LucideIcon } from "lucide-react";

export type TabItem<T extends string> = { key: T; label: string; icon?: LucideIcon; count?: number };

type Props<T extends string> = {
  items: TabItem<T>[];
  value: T;
  onChange: (key: T) => void;
  /** Prefix for tab and panel ids, so panels can point back at their tab. */
  id: string;
  label: string;
};

/**
 * One tab control for the whole app. A carved track with a raised active tab. Long sets
 * wrap onto a second row instead of hiding behind a sideways scroll.
 */
export function Tabs<T extends string>({ items, value, onChange, id, label }: Props<T>) {
  const refs = useRef<Partial<Record<T, HTMLButtonElement | null>>>({});

  const onKeyDown = (e: KeyboardEvent, i: number) => {
    const last = items.length - 1;
    const next =
      e.key === "ArrowRight" ? (i === last ? 0 : i + 1)
      : e.key === "ArrowLeft" ? (i === 0 ? last : i - 1)
      : e.key === "Home" ? 0
      : e.key === "End" ? last
      : null;
    if (next === null) return;
    e.preventDefault();
    onChange(items[next].key);
    refs.current[items[next].key]?.focus();
  };

  return (
    <div role="tablist" aria-label={label} className="well inline-flex max-w-full flex-wrap gap-1 p-1">
      {items.map(({ key, label: text, icon: Icon, count }, i) => {
        const active = key === value;
        return (
          <button
            key={key}
            ref={(el) => {
              refs.current[key] = el;
            }}
            type="button"
            role="tab"
            id={`${id}-tab-${key}`}
            aria-selected={active}
            aria-controls={`${id}-panel-${key}`}
            tabIndex={active ? 0 : -1}
            onClick={() => onChange(key)}
            onKeyDown={(e) => onKeyDown(e, i)}
            className={`inline-flex h-9 items-center gap-2 whitespace-nowrap rounded-md px-3.5 text-sm font-medium transition-colors ${
              active ? "bg-surface-lowest text-ink shadow-soft" : "text-text-muted hover:text-ink"
            }`}
          >
            {Icon && <Icon size={15} strokeWidth={1.75} className={active ? "text-primary" : ""} aria-hidden />}
            {text}
            {count != null && <span className="tabular-nums text-text-muted">{count}</span>}
          </button>
        );
      })}
    </div>
  );
}
