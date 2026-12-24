import type { ReactNode } from "react";
import { CircleAlert, Link2, Loader2, Undo2, type LucideIcon } from "lucide-react";
import { EntryLayout } from "../shell/EntryLayout";

const LOOK: Record<"working" | "stopped" | "next" | "back", [LucideIcon, string]> = {
  working: [Loader2, "animate-spin text-primary"],
  stopped: [CircleAlert, "text-error"],
  next: [Link2, "text-primary"],
  back: [Undo2, "text-text-muted"],
};

/** One card that says where a hospital sign-in has got to, and what to do about it. */
export function TripStatus({ look, title, text, children }: { look: keyof typeof LOOK; title: string; text: ReactNode; children?: ReactNode }) {
  const [Icon, color] = LOOK[look];
  return (
    <EntryLayout>
      <div role="status" aria-live="polite" aria-atomic="true" className="flex flex-col items-center gap-3 py-4 text-center">
        <Icon size={32} strokeWidth={1.75} className={color} aria-hidden />
        <h1 className="mt-1 text-[26px] font-medium leading-tight">{title}</h1>
        <p className="text-[15px] leading-relaxed text-text-muted">{text}</p>
      </div>
      {children && <div className="mt-4 flex flex-col gap-2">{children}</div>}
    </EntryLayout>
  );
}
