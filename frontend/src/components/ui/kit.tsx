import type { ReactNode } from "react";
import { AlertTriangle, Loader2, type LucideIcon } from "lucide-react";

/** Pieces every tool page is built from, so they all look like one product. */

export function Panel({ title, children, className = "" }: { title?: string; children: ReactNode; className?: string }) {
  return (
    <section className={`panel p-5 ${className}`}>
      {title && <h2 className="mb-3 text-[17px] font-medium tracking-editorial">{title}</h2>}
      {children}
    </section>
  );
}

/** A titled block inside a page. `aside` sits opposite the title. */
export function Section({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section>
      <div className="mb-2.5 flex min-h-8 items-center justify-between gap-3">
        <h2 className="text-[19px] font-medium">{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  );
}

export const inputClass = "field w-full";
export const textareaClass = "field w-full";

export function FieldLabel({ children }: { children: ReactNode }) {
  return <span className="label">{children}</span>;
}

export function ActionButton({
  onClick,
  busy,
  variant = "primary",
  icon: Icon,
  children,
  className = "",
}: {
  onClick: () => void;
  busy?: boolean;
  /** "dark" is the quieter second action beside a primary one. */
  variant?: "primary" | "dark";
  icon?: LucideIcon;
  children: ReactNode;
  className?: string;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={busy}
      aria-busy={busy || undefined}
      className={`btn ${variant === "dark" ? "btn-secondary" : "btn-primary"} ${className}`}
    >
      {busy ? <Loader2 size={15} className="animate-spin" aria-hidden /> : Icon && <Icon size={15} aria-hidden />}
      {children}
    </button>
  );
}

/** Something went wrong, said in one line, with a way to clear it. */
export function ErrorNote({ children, onDismiss }: { children: ReactNode; onDismiss?: () => void }) {
  return (
    <div role="alert" className="flex items-start gap-2.5 rounded-xl bg-error-container px-4 py-3 text-[15px] text-error">
      <AlertTriangle size={17} className="mt-0.5 shrink-0" aria-hidden />
      <div className="min-w-0 flex-1">{children}</div>
      {onDismiss && (
        <button type="button" onClick={onDismiss} className="shrink-0 text-sm font-medium underline underline-offset-2">
          Dismiss
        </button>
      )}
    </div>
  );
}

/** Shown where a result will appear, before there is one. */
export function EmptyState({ icon: Icon, title, children }: { icon: LucideIcon; title: string; children?: ReactNode }) {
  return (
    <div className="slab flex flex-col items-center px-6 py-16 text-center">
      <Icon size={26} strokeWidth={1.5} className="text-primary" aria-hidden />
      <p className="mt-4 text-xl font-medium tracking-editorial">{title}</p>
      {children && <p className="mt-1.5 max-w-sm text-[15px] leading-relaxed text-text-muted">{children}</p>}
    </div>
  );
}
