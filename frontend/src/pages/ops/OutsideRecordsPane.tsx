import { useState } from "react";
import { Search } from "lucide-react";
import { findOutsideRecords } from "../../lib/api-ops";
import { plain } from "../../lib/format";
import { useRequest } from "../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../../components/ui/kit";
import { CheckField, TextField } from "../../components/ui/forms";
import { List, Outcome, Pill } from "../../components/ui/outcome";

const SAMPLE = { name: "Jane Doe", dob: "1985-03-21" };

export default function OutsideRecordsPane({ hospitalId }: { hospitalId: string }) {
  const [name, setName] = useState("");
  const [dob, setDob] = useState("");
  const [agreed, setAgreed] = useState(false);
  const { data, busy, error, setError, run, clear } = useRequest(findOutsideRecords, "We couldn't reach the record network.");

  const search = () => {
    if (!name.trim() || !dob) return setError("Enter the patient's name and date of birth.");
    if (!agreed) return setError("Confirm that the patient agreed before you search.");
    void run(hospitalId, name.trim(), dob);
  };
  const record = data?.record;
  const groups: [string, string[]][] = record
    ? [
        ["Allergies", record.allergies.map((a) => [a.substance, a.reaction, a.severity].filter(Boolean).join(", "))],
        ["Medicines", record.medications.map((m) => m.name)],
        ["Conditions", record.conditions.map((c) => c.display)],
        ["Recent visits", record.recent_visits.map((v) => `${v.date}, ${v.reason}. ${v.facility}, ${v.type === "ED" ? "emergency" : v.type}`)],
        ["Vaccines", record.immunizations.map((i) => `${i.name}, ${i.date}`)],
        ["Seen at", record.outside_facilities.map((f) => `${f.name}, ${f.city}`)],
      ]
    : [];

  return (
    <div className="space-y-4">
      <Panel>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <TextField label="Full name" value={name} onChange={setName} onEnter={search} />
          <TextField label="Date of birth" type="date" value={dob} onChange={setDob} />
        </div>
        <CheckField checked={agreed} onChange={setAgreed} className="mt-4">
          The patient agreed to let us look up their records from other hospitals.
        </CheckField>
        <div className="mt-4 flex flex-wrap gap-2.5">
          <ActionButton onClick={search} busy={busy} icon={Search}>
            Find records
          </ActionButton>
          <ActionButton
            variant="dark"
            onClick={() => {
              clear();
              setName(SAMPLE.name);
              setDob(SAMPLE.dob);
            }}
          >
            Fill in the sample patient
          </ActionButton>
        </div>
      </Panel>
      {error && <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>}
      {data?.error && <ErrorNote>{data.error}</ErrorNote>}
      {data?.found === false && (
        <Outcome title="No records found">
          <p>
            {data.reason}
            {data.synthetic && " This workspace isn't connected to the national network yet, so only the sample patient has records."}
          </p>
        </Outcome>
      )}
      {record && (
        <Panel>
          <div className="mb-4 flex flex-wrap items-center gap-2.5">
            <h2 className="text-xl font-medium tracking-editorial">{record.patient.name}</h2>
            {data?.synthetic && <Pill tone="watch">Sample record, not a real person</Pill>}
          </div>
          <div className="grid grid-cols-1 gap-x-8 gap-y-5 text-[15px] sm:grid-cols-2">
            {groups.map(([title, items]) => (
              <div key={title}>
                <h3 className="mb-1 font-medium">{plain(title)}</h3>
                {items.length ? <List items={items} /> : <p className="text-text-muted">None on file</p>}
              </div>
            ))}
          </div>
        </Panel>
      )}
    </div>
  );
}
