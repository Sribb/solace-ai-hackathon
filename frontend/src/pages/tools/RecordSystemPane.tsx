import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { UserCheck } from "lucide-react";
import { ConnectionCard } from "../../components/ehr/ConnectionCard";
import { FindPerson } from "../../components/ehr/FindPerson";
import { SetupForIT } from "../../components/ehr/SetupForIT";
import { ehrPatientMatch, ehrVendorStatus, type FhirResource } from "../../lib/api-tools";
import { myConnection } from "../../lib/ehr";
import { plain } from "../../lib/format";
import { useRequest } from "../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../../components/ui/kit";
import { SelectField, TextField } from "../../components/ui/forms";
import { Outcome, type Tone } from "../../components/ui/outcome";

type Person = { given: string; family: string; birth_date: string; gender: string; phone: string; mrn: string };
const NOBODY: Person = { given: "", family: "", birth_date: "", gender: "", phone: "", mrn: "" };

const RESULT: Record<string, [string, Tone]> = {
  matched: ["The same person", "good"],
  needs_review: ["Maybe the same person", "watch"],
  no_match: ["Not the same person", "bad"],
};

/** The second record, in the shape a record system would send it. */
const asRecord = (p: Person): FhirResource => ({
  resourceType: "Patient",
  id: "other-record",
  name: [{ given: [p.given.trim()], family: p.family.trim() }],
  ...(p.birth_date && { birthDate: p.birth_date }),
  ...(p.gender && { gender: p.gender }),
  ...(p.phone.trim() && { telecom: [{ system: "phone", value: p.phone.trim() }] }),
  ...(p.mrn.trim() && { identifier: [{ type: { coding: [{ code: "MR" }] }, value: p.mrn.trim() }] }),
});

export default function RecordSystemPane({ hospitalId }: { hospitalId: string }) {
  const [a, setA] = useState(NOBODY);
  const [b, setB] = useState(NOBODY);
  const status = useRequest(ehrVendorStatus, "We couldn't check the connection.");
  const match = useRequest(ehrPatientMatch, "We couldn't compare those records.");
  const connection = useRequest(myConnection, "We couldn't check your connection.");
  const { pathname, search } = useLocation();
  const { run: loadStatus } = status;
  const { run: load } = connection;
  useEffect(() => {
    void loadStatus(hospitalId);
    void load(hospitalId);
  }, [hospitalId, loadStatus, load]);
  const mine = connection.data?.connected ? connection.data : null;

  const compare = () => {
    if (![a, b].every((p) => p.given.trim() && p.family.trim())) return match.setError("Both records need a first and last name.");
    const query = Object.fromEntries(Object.entries(a).map(([k, v]) => [k, v.trim()]).filter(([, v]) => v));
    void match.run(hospitalId, query, [asRecord(b)]);
  };
  const [title, tone] = match.data ? RESULT[match.data.status] ?? [plain(match.data.status), "calm" as Tone] : ["", "calm" as Tone];

  return (
    <div className="space-y-4">
      {connection.error && <ErrorNote>{connection.error}</ErrorNote>}
      {!connection.data && !connection.error && <div className="h-28 animate-pulse rounded-xl bg-surface-lowest shadow-soft" role="status" aria-label="Loading" />}
      {connection.data && <ConnectionCard hospitalId={hospitalId} connection={connection.data} back={pathname + search} onChange={() => void load(hospitalId)} />}
      {mine && <FindPerson hospitalId={hospitalId} place={mine.place} tip={mine.find_tip} />}
      {!mine && status.data?.configured && (
        <Outcome tone={status.data.online ? "good" : "watch"} title={status.data.online ? "This workspace has a shared connection too" : "The shared connection isn't answering"}>
          <p>
            {status.data.online
              ? `Notes and diagnoses you save go to ${plain(status.data.vendor)}, even before you connect your own account.`
              : `${plain(status.data.vendor)} is set up for everyone here but isn't answering. Nothing you save reaches it until it does.`}
          </p>
        </Outcome>
      )}
      <Panel title="Are these two records the same person?">
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <PersonFields title="First record" value={a} onChange={setA} />
          <PersonFields title="Second record" value={b} onChange={setB} />
        </div>
        <ActionButton onClick={compare} busy={match.busy} icon={UserCheck} className="mt-5">
          Compare
        </ActionButton>
        {match.error && (
          <div className="mt-4">
            <ErrorNote onDismiss={() => match.setError(null)}>{match.error}</ErrorNote>
          </div>
        )}
        {match.data && (
          <div className="mt-4">
            <Outcome tone={tone} title={title} aside={`${Math.round(match.data.confidence * 100)}% alike`}>
              <p>{match.data.reason}</p>
              {match.data.status === "needs_review" && <p>Ask the patient to confirm before you link them.</p>}
            </Outcome>
          </div>
        )}
      </Panel>
      <SetupForIT hospitalId={hospitalId} />
    </div>
  );
}

function PersonFields({ title, value, onChange }: { title: string; value: Person; onChange: (p: Person) => void }) {
  const set = (key: keyof Person) => (v: string) => onChange({ ...value, [key]: v });
  return (
    <fieldset>
      <legend className="mb-3 text-[15px] font-medium">{title}</legend>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <TextField label="First name" value={value.given} onChange={set("given")} />
        <TextField label="Last name" value={value.family} onChange={set("family")} />
        <TextField label="Date of birth" type="date" value={value.birth_date} onChange={set("birth_date")} />
        <SelectField
          label="Sex"
          value={value.gender}
          onChange={set("gender")}
          placeholder="Not recorded"
          options={["female", "male", "other"].map((g) => ({ value: g, label: plain(g) }))}
        />
        <TextField label="Phone" type="tel" value={value.phone} onChange={set("phone")} />
        <TextField label="Record number" value={value.mrn} onChange={set("mrn")} />
      </div>
    </fieldset>
  );
}
