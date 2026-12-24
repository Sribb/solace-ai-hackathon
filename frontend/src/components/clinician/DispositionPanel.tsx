import { ArrowRight, Clock, Home, Hospital, MoveUp, Eye, ShieldAlert } from "lucide-react";
import type { Disposition } from "../../types";
import { Section } from "../ui/kit";

type Props = {
  disposition: Disposition;
};

function dispoBadge(value: Disposition["disposition"]) {
  switch (value) {
    case "admit":
      return { Icon: Hospital, label: "Admit",     cls: "bg-error/15 text-error" };
    case "observe":
      return { Icon: Eye,       label: "Observe",   cls: "bg-warning/15 text-warning" };
    case "discharge":
      return { Icon: Home,      label: "Discharge", cls: "bg-success/15 text-success" };
    case "transfer":
      return { Icon: MoveUp,    label: "Transfer",  cls: "bg-primary/15 text-primary" };
    default:
      return { Icon: ArrowRight, label: "Pending",  cls: "bg-surface-low text-text-muted" };
  }
}

export function DispositionPanel({ disposition }: Props) {
  if (disposition?.on_hold) {
    return (
      <Section title="Where they go next">
        <div className="rounded-xl bg-error-container p-5 flex items-start gap-2.5">
          <ShieldAlert size={16} className="text-error shrink-0 mt-0.5" />
          <div>
            <p className="text-[15px] font-semibold text-ink">On hold. Decide at the bedside.</p>
            <p className="text-[13px] leading-relaxed text-ink mt-1">{disposition.on_hold}</p>
          </div>
        </div>
      </Section>
    );
  }
  if (!disposition || !disposition.disposition) return null;

  const badge = dispoBadge(disposition.disposition);

  return (
    <Section
      title="Where they go next"
      aside={
        <span className="text-[13px] text-text-muted">
          {disposition.rationale ? "AI draft" : "Based on the priority score only"}
        </span>
      }
    >
      <div className="panel p-5 flex flex-col gap-3">
        <div className="flex items-center gap-3 flex-wrap">
          <span
            className={`inline-flex items-center gap-1.5 px-3 h-8 rounded-md text-sm font-medium ${badge.cls}`}
          >
            <badge.Icon size={14} />
            {badge.label}
          </span>
          {disposition.level_of_care && (
            <span className="text-sm text-text-muted">
              {disposition.level_of_care}
            </span>
          )}
          {disposition.expected_los_hours > 0 && (
            <span className="inline-flex items-center gap-1 text-sm tabular-nums text-text-muted">
              <Clock size={13} />
              about {disposition.expected_los_hours}h stay
            </span>
          )}
        </div>

        {disposition.rationale && (
          <p className="text-[15px] leading-relaxed">{disposition.rationale}</p>
        )}

        {disposition.discharge_criteria.length > 0 && (
          <div>
            <div className="text-[13px] text-text-muted mb-1">
              Ready to go home when
            </div>
            <ul className="list-disc list-inside text-[15px] leading-relaxed">
              {disposition.discharge_criteria.map((c, i) => (
                <li key={i}>{c}</li>
              ))}
            </ul>
          </div>
        )}

        {disposition.return_precautions.length > 0 && (
          <div>
            <div className="text-[13px] text-error mb-1 font-medium">
              Come back if
            </div>
            <ul className="list-disc list-inside text-[15px] leading-relaxed text-ink">
              {disposition.return_precautions.map((c, i) => (
                <li key={i}>{c}</li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </Section>
  );
}
