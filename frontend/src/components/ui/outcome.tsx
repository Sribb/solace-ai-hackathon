import { useEffect, useState, type ReactNode } from "react";
import { Check, Copy } from "lucide-react";

/** How a tool shows what it found. */

export type Tone = "calm" | "good" | "watch" | "bad";

const BOX: Record<Tone, string> = {
  calm: "bg-surface-low",
  good: "bg-success-container",
  watch: "bg-warning-container",
  bad: "bg-error-container",
};
const PILL: Record<Tone, string> = {
  calm: "bg-surface-high text-text-muted",
  good: "bg-success-container text-success",
  watch: "bg-warning-container text-warning",
  bad: "bg-error-container text-error",
};

/** Server words for "how bad", turned into one of four looks. */
export function toneOf(level: string | null | undefined): Tone {
  const l = (level ?? "").toLowerCase();
  if (/critical|severe|absolute|contraindicated|emergen|immediate|^911$|^ed_now$|^high$/.test(l)) return "bad";
  if (/moderate|medium|major|relative|caution|warning|urgent|abnormal|soon|ed_today|today/.test(l)) return "watch";
  if (/^low$|normal|ok|complete|routine/.test(l)) return "good";
  return "calm";
}

/** The answer, said first and said large, with the detail under it. */
export function Outcome({ tone = "calm", title, aside, children }: { tone?: Tone; title: ReactNode; aside?: ReactNode; children?: ReactNode }) {
  return (
    <div role="status" className={`animate-rise rounded-xl p-5 ${BOX[tone]}`}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <p className="text-xl font-medium tracking-editorial">{title}</p>
        {aside && <span className="text-sm text-text-muted">{aside}</span>}
      </div>
      {children && <div className="mt-2 space-y-3 text-[15px] leading-relaxed">{children}</div>}
    </div>
  );
}

export function Pill({ tone = "calm", children }: { tone?: Tone; children: ReactNode }) {
  return <span className={`inline-flex shrink-0 items-center rounded-full px-2.5 py-0.5 text-[13px] font-medium ${PILL[tone]}`}>{children}</span>;
}

/** Names on the left, values on the right. Blank values say so instead of vanishing. */
export function Facts({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-1 gap-x-6 gap-y-2.5 text-[15px] sm:grid-cols-[auto_1fr]">
      {items.map(([name, value]) => (
        <div key={name} className="contents">
          <dt className="text-text-muted">{name}</dt>
          <dd className="min-w-0 break-words sm:mb-0">{value === "" || value == null ? "Not recorded" : value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function List({ items }: { items: ReactNode[] }) {
  return (
    <ul className="list-disc space-y-1 pl-5 marker:text-text-muted">
      {items.map((x, i) => (
        <li key={i}>{x}</li>
      ))}
    </ul>
  );
}

export function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [state, setState] = useState<"idle" | "done" | "failed">("idle");
  useEffect(() => {
    if (state === "idle") return;
    const t = window.setTimeout(() => setState("idle"), 2000);
    return () => window.clearTimeout(t);
  }, [state]);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setState("done");
    } catch {
      setState("failed");
    }
  };
  return (
    <button type="button" onClick={copy} className="btn btn-secondary btn-sm">
      {state === "done" ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
      <span aria-live="polite">{state === "done" ? "Copied" : state === "failed" ? "Couldn't copy" : label}</span>
    </button>
  );
}

/** For the few people who want the exact data that was sent. Closed by default. */
export function RawDetails({ label, text }: { label: string; text: string }) {
  return (
    <details className="mt-4 text-sm">
      <summary className="cursor-pointer font-medium text-text-muted hover:text-ink">{label}</summary>
      <pre className="well mt-2 max-h-80 overflow-auto whitespace-pre-wrap break-words p-3.5 text-[13px] leading-relaxed">{text}</pre>
    </details>
  );
}
