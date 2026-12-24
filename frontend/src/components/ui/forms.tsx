import type { ReactNode } from "react";
import { Plus, Trash2 } from "lucide-react";
import { FieldLabel, inputClass, textareaClass } from "./kit";

/** Labelled form fields. Every tool uses these, so nobody ever has to type code. */

type Base = { label: string; hint?: string; className?: string };

function Wrap({ label, hint, className = "", children }: Base & { children: ReactNode }) {
  return (
    <label className={`flex min-w-0 flex-col gap-1.5 ${className}`}>
      <FieldLabel>{label}</FieldLabel>
      {children}
      {hint && <span className="text-[13px] leading-snug text-text-muted">{hint}</span>}
    </label>
  );
}

export function TextField({
  value,
  onChange,
  type = "text",
  placeholder,
  onEnter,
  min,
  max,
  step,
  maxLength,
  ...base
}: Base & {
  value: string;
  onChange: (v: string) => void;
  type?: "text" | "number" | "date" | "datetime-local" | "email" | "tel";
  placeholder?: string;
  onEnter?: () => void;
  min?: number;
  max?: number;
  step?: number | "any";
  maxLength?: number;
}) {
  return (
    <Wrap {...base}>
      <input
        type={type}
        inputMode={type === "number" ? "decimal" : undefined}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={onEnter && ((e) => e.key === "Enter" && onEnter())}
        placeholder={placeholder}
        min={min}
        max={max}
        step={type === "number" ? step ?? "any" : undefined}
        maxLength={maxLength}
        className={inputClass}
      />
    </Wrap>
  );
}

export function AreaField({
  value,
  onChange,
  rows = 4,
  placeholder,
  maxLength,
  ...base
}: Base & { value: string; onChange: (v: string) => void; rows?: number; placeholder?: string; maxLength?: number }) {
  return (
    <Wrap {...base}>
      <textarea
        value={value}
        onChange={(e) => onChange(e.target.value)}
        rows={rows}
        placeholder={placeholder}
        maxLength={maxLength}
        className={textareaClass}
      />
    </Wrap>
  );
}

export type Option = { value: string; label: string };

export function SelectField({
  value,
  onChange,
  options,
  placeholder,
  ...base
}: Base & { value: string; onChange: (v: string) => void; options: Option[]; placeholder?: string }) {
  return (
    <Wrap {...base}>
      <select value={value} onChange={(e) => onChange(e.target.value)} className={inputClass}>
        {placeholder != null && <option value="">{placeholder}</option>}
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </Wrap>
  );
}

export function CheckField({
  checked,
  onChange,
  children,
  className = "",
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  children: ReactNode;
  className?: string;
}) {
  return (
    <label className={`flex cursor-pointer items-start gap-2.5 text-[15px] leading-snug ${className}`}>
      <input
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className="mt-0.5 size-[18px] shrink-0 cursor-pointer accent-primary"
      />
      <span>{children}</span>
    </label>
  );
}

export type Column = {
  key: string;
  label: string;
  type?: "text" | "number" | "date";
  placeholder?: string;
  options?: Option[];
  /** Share of the row's width. 1 when left out. */
  grow?: number;
};

export type Row = { id: string } & Record<string, string>;

let rowCount = 0;
export function makeRow(values: Record<string, string> = {}): Row {
  rowCount += 1;
  return { ...values, id: `row-${rowCount}` };
}

/** A small table you type into. Takes the place of pasting a list as code. */
export function RowsEditor({
  label,
  columns,
  rows,
  onChange,
  addLabel,
  max = 50,
}: {
  label: string;
  columns: Column[];
  rows: Row[];
  onChange: (rows: Row[]) => void;
  addLabel: string;
  max?: number;
}) {
  const set = (id: string, key: string, value: string) =>
    onChange(rows.map((r) => (r.id === id ? { ...r, [key]: value } : r)));
  const template = `${columns.map((c) => `minmax(0,${c.grow ?? 1}fr)`).join(" ")} 40px`;

  return (
    <div role="group" aria-label={label}>
      <div className="hidden gap-2 pb-1.5 md:grid" style={{ gridTemplateColumns: template }} aria-hidden>
        {columns.map((c) => (
          <FieldLabel key={c.key}>{c.label}</FieldLabel>
        ))}
      </div>
      <div className="space-y-4 md:space-y-2">
        {rows.map((row, i) => (
          <div key={row.id} className="grid grid-cols-1 gap-2 md:[grid-template-columns:var(--cols)]" style={{ ["--cols" as string]: template }}>
            {columns.map((c) => {
              const shared = {
                "aria-label": `${c.label}, row ${i + 1}`,
                value: row[c.key] ?? "",
                onChange: (e: { target: { value: string } }) => set(row.id, c.key, e.target.value),
                className: inputClass,
              };
              return (
                <div key={c.key} className="flex min-w-0 flex-col gap-1.5">
                  <span className="label md:hidden" aria-hidden>
                    {c.label}
                  </span>
                  {c.options ? (
                    <select {...shared}>
                      {c.options.map((o) => (
                        <option key={o.value} value={o.value}>
                          {o.label}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input {...shared} type={c.type ?? "text"} step={c.type === "number" ? "any" : undefined} placeholder={c.placeholder} />
                  )}
                </div>
              );
            })}
            <button
              type="button"
              onClick={() => onChange(rows.filter((r) => r.id !== row.id))}
              disabled={rows.length === 1}
              aria-label={`Remove row ${i + 1}`}
              className="btn btn-quiet w-10 px-0"
            >
              <Trash2 size={16} aria-hidden />
            </button>
          </div>
        ))}
      </div>
      {rows.length < max && (
        <button type="button" onClick={() => onChange([...rows, makeRow()])} className="btn btn-quiet btn-sm -ml-3 mt-2">
          <Plus size={15} aria-hidden />
          {addLabel}
        </button>
      )}
    </div>
  );
}
