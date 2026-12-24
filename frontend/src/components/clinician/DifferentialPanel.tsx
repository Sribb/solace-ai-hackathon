import { AlertCircle, ChevronDown, ChevronRight } from "lucide-react";
import { useState } from "react";
import type { DifferentialEntry } from "../../types";
import { Section } from "../ui/kit";

type Props = {
  entries: DifferentialEntry[];
};

function likelihoodBadge(level: DifferentialEntry["likelihood"]) {
  switch (level) {
    case "high":
      return "bg-error/15 text-error";
    case "moderate":
      return "bg-warning/15 text-warning";
    default:
      return "bg-surface-low text-text-muted";
  }
}

export function DifferentialPanel({ entries }: Props) {
  const [openIdx, setOpenIdx] = useState<number | null>(0);

  if (!entries || entries.length === 0) return null;

  // Without the AI there is no ranking, only the fixed list of causes nobody should miss.
  if (entries.every((d) => d.likelihood === "unranked"))
    return (
      <Section title="Don't miss these" aside={<span className="text-[13px] text-text-muted">Standard list, not a guess at what's likely</span>}>
        <ul className="panel divide-y divide-line px-5 py-1">
          {entries.map((d) => (
            <li key={d.diagnosis} className="flex flex-wrap items-baseline justify-between gap-x-4 py-2.5">
              <span className="text-[17px] font-medium tracking-editorial">{d.diagnosis}</span>
              {d.icd10 && <span className="text-[13px] tabular-nums text-text-muted">{d.icd10}</span>}
            </li>
          ))}
        </ul>
      </Section>
    );

  return (
    <Section title="What it could be" aside={<span className="text-[13px] text-text-muted">AI draft</span>}>
      <div className="flex flex-col gap-2">
        {entries.map((d, i) => {
          const isOpen = openIdx === i;
          return (
            <div
              key={i}
              className="panel overflow-hidden"
            >
              <button
                type="button"
                aria-expanded={isOpen}
                onClick={() => setOpenIdx(isOpen ? null : i)}
                className="flex w-full items-center gap-2.5 px-4 py-3 text-left hover:bg-surface-low transition-colors"
              >
                {isOpen ? (
                  <ChevronDown size={16} className="text-text-muted shrink-0" />
                ) : (
                  <ChevronRight size={16} className="text-text-muted shrink-0" />
                )}
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-[17px] font-medium tracking-editorial">
                      {d.diagnosis}
                    </span>
                    {d.must_not_miss && (
                      <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-xs font-medium bg-error text-white">
                        <AlertCircle size={10} /> Don't miss
                      </span>
                    )}
                    <span
                      className={`px-2 py-0.5 rounded-full text-xs font-medium ${likelihoodBadge(d.likelihood)}`}
                    >
                      {d.likelihood}
                    </span>
                    {d.icd10 && (
                      <span className="text-xs tabular-nums text-text-muted">
                        {d.icd10}
                      </span>
                    )}
                  </div>
                </div>
              </button>
              {isOpen && (
                <div className="grid px-4 pb-4 pt-3 grid-cols-1 sm:grid-cols-2 gap-3 border-t border-line">
                  {d.rule_in.length > 0 && (
                    <div>
                      <div className="text-[13px] text-text-muted mb-1">
                        Points toward it
                      </div>
                      <ul className="text-[15px] leading-relaxed list-disc list-inside text-ink space-y-0.5">
                        {d.rule_in.map((x, j) => (
                          <li key={j}>{x}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {d.rule_out.length > 0 && (
                    <div>
                      <div className="text-[13px] text-text-muted mb-1">
                        Points away
                      </div>
                      <ul className="text-[15px] leading-relaxed list-disc list-inside text-text-muted space-y-0.5">
                        {d.rule_out.map((x, j) => (
                          <li key={j}>{x}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </Section>
  );
}
