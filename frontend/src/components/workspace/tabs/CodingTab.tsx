import { useState } from "react";
import { Link } from "react-router-dom";
import { Hash, Sparkles } from "lucide-react";
import { usePatientWorkspace } from "../PatientWorkspaceContext";
import { suggestCodes, visitLevel, type CodeIdea, type Suggestion, type VisitChoices } from "../../../lib/api-coding";
import { latestNote } from "../../../lib/chart-context";
import { useRequest } from "../../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../../ui/kit";
import { AreaField, SelectField, TextField } from "../../ui/forms";
import { CopyButton, List, Outcome } from "../../ui/outcome";

const KINDS = [
  { value: "emergency/emergency", label: "Emergency visit" },
  { value: "outpatient/new", label: "Office visit, new patient" },
  { value: "outpatient/established", label: "Office visit, seen here before" },
  { value: "hospital/initial", label: "Hospital, first day" },
  { value: "hospital/subsequent", label: "Hospital, a later day" },
  { value: "hospital/discharge", label: "Hospital, going-home day" },
];
const PROBLEMS = [
  { value: "minimal", label: "One minor problem" },
  { value: "low", label: "Two minor, one stable long-term, or one simple new problem" },
  { value: "moderate", label: "A long-term problem getting worse, or a new one that isn't clear yet" },
  { value: "high", label: "A severe flare, or a threat to life or body function" },
];
const DATA = [
  { value: "minimal", label: "None, or one test" },
  { value: "limited", label: "Two tests or outside notes, or a history from someone else" },
  { value: "moderate", label: "Three of those, or you read a test yourself, or called another clinician" },
  { value: "extensive", label: "Two of the three in the line above" },
];
const RISK = [
  { value: "minimal", label: "Rest, bandage or nothing" },
  { value: "low", label: "Over-the-counter medicine or simple care" },
  { value: "moderate", label: "A prescription, a planned surgery, or money or housing getting in the way" },
  { value: "high", label: "Admitting, emergency or high-risk surgery, or a drug that needs close watching" },
];

/** The visit's billing level, worked out from the clinician's own answers. */
export default function CodingTab() {
  const { hospitalId, patient } = usePatientWorkspace();
  const [kind, setKind] = useState(KINDS[0].value);
  const [problems, setProblems] = useState("");
  const [data, setData] = useState("");
  const [risk, setRisk] = useState("");
  const [minutes, setMinutes] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const level = useRequest(visitLevel, "We couldn't work out the visit level.");
  const ideas = useRequest(suggestCodes, "We couldn't read that note for codes.");
  if (!patient) return null;

  const [setting, patientType] = kind.split("/") as [VisitChoices["setting"], string];
  const discharge = patientType === "discharge";
  const text = note ?? (latestNote(patient) || patient.clinical_scribe_note || "");
  const change = (set: (v: string) => void) => (v: string) => {
    set(v);
    level.clear();
  };
  const go = () => {
    const time = Number(minutes);
    if (minutes && !(time >= 0 && time <= 1440)) return level.setError("Minutes should be a number up to 1,440.");
    if (discharge ? !minutes : !problems || !data || !risk) return level.setError(discharge ? "Fill in the minutes first." : "Answer all three questions first.");
    void level.run(hospitalId, {
      setting,
      patient_type: patientType,
      ...(discharge ? {} : { problems, data, risk }),
      minutes: minutes ? time : null,
    });
  };

  return (
    <div className="space-y-4">
      <Panel title="Visit level">
        <div className="grid gap-3">
          <SelectField label="What kind of visit was it?" value={kind} onChange={change(setKind)} options={KINDS} />
          {!discharge && (
            <>
              <SelectField label="How serious were the problems?" value={problems} onChange={change(setProblems)} options={PROBLEMS} placeholder="Choose the closest" />
              <SelectField label="What did you order or review?" value={data} onChange={change(setData)} options={DATA} placeholder="Choose the closest" />
              <SelectField label="How risky was the treatment?" value={risk} onChange={change(setRisk)} options={RISK} placeholder="Choose the closest" />
            </>
          )}
          {setting !== "emergency" && (
            <TextField
              label={discharge ? "Minutes spent that day" : "Minutes spent that day (optional)"}
              value={minutes}
              onChange={change(setMinutes)}
              type="number"
              min={0}
              max={1440}
              hint={discharge ? undefined : "Time can raise the level. It never lowers it."}
            />
          )}
        </div>
        <div className="mt-4">
          <ActionButton onClick={go} busy={level.busy} icon={Hash}>
            Find the visit code
          </ActionButton>
        </div>
      </Panel>
      {level.error && <ErrorNote onDismiss={() => level.setError(null)}>{level.error}</ErrorNote>}
      {level.data && (
        <Outcome tone="good" title={`CPT ${level.data.code}`} aside={<CopyButton text={level.data.code} label="Copy code" />}>
          <p>
            {level.data.based_on === "time"
              ? `This goes by time. ${level.data.code === "99238" ? "It covers 30 minutes or less." : `It starts at ${level.data.minutes_needed} minutes, and you spent ${minutes}.`}`
              : `This goes by decision-making, which came out ${level.data.decision_making}. Two of your three answers have to reach a level for it to count.`}
          </p>
          <p className="text-sm text-text-muted">Your note has to back up each answer. Nothing is sent to an insurer from here.</p>
        </Outcome>
      )}

      <Panel title="Codes from your note">
        <AreaField
          label="Note"
          value={text}
          onChange={setNote}
          rows={7}
          placeholder="Paste the note for this visit, or write one in the Scribe tab first."
        />
        <div className="mt-4">
          <ActionButton
            onClick={() => (text.trim() ? void ideas.run(hospitalId, text.trim(), patientType !== "new") : ideas.setError("Add a note first."))}
            busy={ideas.busy}
            icon={Sparkles}
            variant="dark"
          >
            Suggest diagnosis and procedure codes
          </ActionButton>
        </div>
      </Panel>
      {ideas.error && <ErrorNote onDismiss={() => ideas.setError(null)}>{ideas.error}</ErrorNote>}
      {ideas.data && <Ideas found={ideas.data} hospitalId={hospitalId} />}
    </div>
  );
}

function Ideas({ found, hospitalId }: { found: Suggestion; hospitalId: string }) {
  if (!found.available)
    return (
      <Outcome tone="watch" title="Code suggestions need the AI, and it isn't connected">
        <p>
          The visit level above works without it. For Medicare risk codes, use{" "}
          <Link to={`/${hospitalId}/clinician/tools?tab=codes`} className="underline underline-offset-4">
            Medicare codes
          </Link>
          .
        </p>
      </Outcome>
    );
  const visit = found.em_ranked?.[0];
  const flags = found.ncci_validation?.flags ?? [];
  const notes = found.modifiers ?? [];
  return (
    <Outcome title="Codes to check" aside="Nothing is sent to an insurer from here">
      {visit && (
        <p>
          The note reads like a <strong className="font-medium">{visit.code}</strong> visit, with {visit.mdm} decision-making.
        </p>
      )}
      <Codes title="Diagnoses" items={found.icd10 ?? []} none="No diagnosis in this note was clear enough to code." />
      <Codes title="Procedures" items={found.cpt_ranked ?? []} none="No procedures in this note." />
      {flags.length > 0 && (
        <div>
          <h3 className="font-medium text-warning">These may be rejected together</h3>
          <List items={flags.map((f) => f.message)} />
        </div>
      )}
      {notes.length > 0 && (
        <div>
          <h3 className="font-medium">Modifiers to think about</h3>
          <List items={notes.map((m) => `${m.modifier} on ${m.attach_to}. ${m.reason} ${m.requires}`)} />
        </div>
      )}
    </Outcome>
  );
}

function Codes({ title, items, none }: { title: string; items: CodeIdea[]; none: string }) {
  return (
    <div>
      <h3 className="font-medium">{title}</h3>
      {items.length === 0 ? (
        <p className="text-text-muted">{none}</p>
      ) : (
        <ul className="mt-1 space-y-2">
          {items.map((c) => (
            <li key={c.code} className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0">
                <p>
                  <span className="font-medium tabular-nums">{c.code}</span> {c.name}
                </p>
                {c.support && <p className="text-sm text-text-muted">From the note: {c.support}</p>}
              </div>
              <CopyButton text={c.code} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
