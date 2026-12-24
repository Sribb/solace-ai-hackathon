import { Stethoscope } from "lucide-react";
import { usePatientWorkspace } from "../PatientWorkspaceContext";
import { DifferentialPanel } from "../../clinician/DifferentialPanel";
import { DispositionPanel } from "../../clinician/DispositionPanel";
import { WorkupPanel } from "../../clinician/WorkupPanel";
import { ddxV2, type DdxResult } from "../../../lib/api";
import { useRequest } from "../../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../../ui/kit";
import { List, Outcome } from "../../ui/outcome";
import type { DifferentialEntry } from "../../../types";

const likelihood = (weight: number): DifferentialEntry["likelihood"] => (weight >= 0.66 ? "high" : weight >= 0.33 ? "moderate" : "low");

const entries = (found: DdxResult): DifferentialEntry[] =>
  found.differential.map((d) => ({
    diagnosis: d.diagnosis,
    icd10: d.icd10,
    likelihood: likelihood(d.weight),
    rule_in: d.supporting ?? [],
    rule_out: d.refuting ?? [],
    must_not_miss: d.must_not_miss,
  }));

/** What it could be, what to check, and where the patient goes next. */
export default function ReasoningTab() {
  const { hospitalId, patientId, patient } = usePatientWorkspace();
  const look = useRequest(ddxV2, "We couldn't take a second look. Please try again.");
  if (!patient) return null;

  const story = patient.transcript?.trim() ?? "";
  const fresh = look.data ? entries(look.data) : [];
  const possible = fresh.length ? fresh : (patient.differential ?? []);
  const onList = look.data?.red_flags ?? [];
  return (
    <div className="space-y-5">
      <Panel>
        <p className="text-[15px] leading-relaxed text-text-muted">
          Take a second look at what {patient.name} said at check-in, and see what you shouldn't miss.
        </p>
        <div className="mt-3">
          <ActionButton
            onClick={() =>
              story
                ? void look.run(hospitalId, { transcript: story, medical_info: patient.medical_info ?? undefined })
                : look.setError("There's nothing from the patient on file yet.")
            }
            busy={look.busy}
            icon={Stethoscope}
          >
            Take a second look
          </ActionButton>
        </div>
      </Panel>
      {look.error && <ErrorNote onDismiss={() => look.setError(null)}>{look.error}</ErrorNote>}
      {look.data &&
        (onList.length > 0 ? (
          <Outcome tone="bad" title="Rule these out first">
            <List items={onList.map((r) => (r.icd10 ? `${r.diagnosis} (${r.icd10})` : r.diagnosis))} />
            <p className="text-sm text-text-muted">These come from a fixed list of causes that are dangerous to miss. Being on it doesn't mean they're likely.</p>
          </Outcome>
        ) : (
          <Outcome title="Nothing on the don't-miss list">
            <p>Nothing they said matches our list of dangerous causes. That isn't the same as ruling them out.</p>
          </Outcome>
        ))}
      {possible.length > 0 ? (
        <DifferentialPanel entries={possible} />
      ) : (
        <Panel title="What it could be">
          <p className="text-[15px] text-text-muted">Nothing here yet. A ranked list needs the AI, and it wasn't connected when this patient checked in.</p>
        </Panel>
      )}
      <WorkupPanel hospitalId={hospitalId} patientId={patientId} orders={patient.workup_orders} chosen={patient.chosen_orders} />
      <DispositionPanel disposition={patient.disposition} />
    </div>
  );
}
