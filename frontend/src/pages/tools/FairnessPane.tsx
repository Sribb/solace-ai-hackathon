import { useState } from "react";
import { Scale } from "lucide-react";
import { checkScoreFairness } from "../../lib/api-tools";
import { num } from "../../lib/format";
import { useRequest } from "../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../../components/ui/kit";
import { RowsEditor, makeRow } from "../../components/ui/forms";
import { Outcome, Pill } from "../../components/ui/outcome";

const VITALS = [
  ["hr", "Heart rate"],
  ["rr", "Breaths"],
  ["temp_c", "Temp °C"],
  ["sbp", "BP, top"],
  ["spo2", "Oxygen %"],
] as const;

export default function FairnessPane({ hospitalId }: { hospitalId: string }) {
  const [rows, setRows] = useState(() => [makeRow(), makeRow()]);
  const { data, busy, error, setError, run } = useRequest(checkScoreFairness, "We couldn't compare those groups.");

  const compare = () => {
    const cohort = rows
      .map((r) => ({
        group: r.group?.trim() ?? "",
        ...Object.fromEntries(VITALS.map(([k]) => [k, num(r[k] ?? "")]).filter(([, v]) => v !== undefined)),
      }))
      .filter((r) => r.group && Object.keys(r).length > 1);
    if (new Set(cohort.map((r) => r.group)).size < 2) return setError("Add patients from at least two groups, with a measurement for each.");
    void run(hospitalId, cohort, ["group"]);
  };
  const groups = data?.strata.group?.groups ?? [];
  const few = groups.some((g) => g.underpowered);

  return (
    <div className="space-y-4">
      <Panel>
        <p className="mb-4 max-w-2xl text-[15px] leading-relaxed text-text-muted">
          See if the sepsis score treats groups of patients differently. Add one row per patient. A group can be a language, sex or age range. Leave names out.
        </p>
        <RowsEditor
          label="Patients to compare"
          rows={rows}
          onChange={setRows}
          addLabel="Add a patient"
          max={200}
          columns={[{ key: "group", label: "Group", placeholder: "Spanish", grow: 1.8 }, ...VITALS.map(([key, label]) => ({ key, label, type: "number" as const }))]}
        />
        <ActionButton onClick={compare} busy={busy} icon={Scale} className="mt-4">
          Compare groups
        </ActionButton>
      </Panel>
      {error && <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>}
      {data && (
        <Outcome
          tone={few ? "calm" : data.fair ? "good" : "watch"}
          title={few ? "Too few patients to judge" : data.fair ? "The groups score about the same" : "The groups score differently"}
          aside={`${data.count} patients`}
        >
          <ul className="space-y-2">
            {groups.map((g) => (
              <li key={g.group} className="flex flex-wrap items-center gap-2.5">
                <span className="font-medium">{g.group}</span>
                <span className="text-text-muted">
                  {g.n} {g.n === 1 ? "patient" : "patients"}, average score {g.mean_score}, {Math.round(g.high_band_rate * 100)}% high risk
                </span>
                {g.flagged && <Pill tone="watch">Stands out</Pill>}
              </li>
            ))}
          </ul>
          <p className="text-text-muted">
            {few
              ? "Each group needs at least 5 patients before a difference means anything."
              : data.fair
                ? "Check again when your patients change."
                : "The group may simply be sicker, or the score may not fit them. Look into it before you rely on the score."}
          </p>
        </Outcome>
      )}
    </div>
  );
}
