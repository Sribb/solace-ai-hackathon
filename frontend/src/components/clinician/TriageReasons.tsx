import { ShieldAlert } from "lucide-react";
import type { RefinedTriage } from "../../types";

type Props = { result: RefinedTriage };

/** Why the score is this urgent, in words, with the published source for each limit. */
export function TriageReasons({ result }: Props) {
  const reasons = result.reasons ?? [];
  const modelLevel = result.model_esi_level;

  if (reasons.length === 0) {
    return (
      <p className="text-[15px] text-text-muted">
        No safety rule fired. These vitals are inside the limits for this age.
      </p>
    );
  }

  return (
    <section aria-label="Why this score" className="rounded-xl bg-error-container p-4">
      <div className="flex items-start gap-2 text-[17px] font-medium text-ink">
        <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-error" aria-hidden />
        {result.raised_by_rules
          ? `Raised from ${modelLevel} to ${result.esi_level}. The model missed this.`
          : modelLevel == null
            ? "The model is not running. This score comes from the safety rules."
            : "Safety rules that fired"}
      </div>
      <ul className="mt-3 space-y-2">
        {reasons.map((r) => (
          <li key={`${r.esi_level}-${r.text}`} className="text-[15px] leading-relaxed text-ink">
            {r.text}
            <span className="block text-[13px] text-text-muted">
              {r.recheck ? "Take it again. " : ""}
              {r.source}
            </span>
          </li>
        ))}
      </ul>
      {result.news2 && result.news2.missing.length > 0 && (
        <p className="mt-3 text-[13px] text-text-muted">
          NEWS2 is at least {result.news2.score}. {result.news2.missing.length} of its readings were not entered.
        </p>
      )}
      {result.age_assumed && (
        <p className="mt-2 text-[13px] text-text-muted">No age on file, so adult limits were used.</p>
      )}
    </section>
  );
}
