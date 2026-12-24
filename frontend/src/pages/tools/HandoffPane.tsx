import { useEffect, useState } from "react";
import { ArrowRightLeft } from "lucide-react";
import { writeConsult, writeSignOut } from "../../lib/api-tools";
import { useRequest } from "../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../../components/ui/kit";
import { AreaField, SelectField, TextField } from "../../components/ui/forms";
import { CopyButton, List } from "../../components/ui/outcome";
import { PatientPicker } from "../../components/clinician/PatientPicker";

const write = (hospitalId: string, kind: string, patientId: string, specialty: string, reason: string) =>
  kind === "signout" ? writeSignOut(hospitalId, patientId) : writeConsult(hospitalId, patientId, specialty, reason);

export default function HandoffPane({ hospitalId }: { hospitalId: string }) {
  const [patientId, setPatientId] = useState("");
  const [kind, setKind] = useState("signout");
  const [specialty, setSpecialty] = useState("");
  const [reason, setReason] = useState("");
  const [text, setText] = useState("");
  const { data, busy, error, setError, run, clear } = useRequest(write, "We couldn't write that handoff.");
  useEffect(() => setText(data?.rendered_text ?? ""), [data]);

  const go = () => {
    if (!patientId) return setError("Choose a patient first.");
    if (kind === "consult" && (!specialty.trim() || !reason.trim())) return setError("Say which specialty you're calling, and what you need from them.");
    void run(hospitalId, kind, patientId, specialty.trim(), reason.trim());
  };

  return (
    <div className="space-y-4">
      <Panel>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <PatientPicker
            hospitalId={hospitalId}
            value={patientId}
            onChange={(id) => {
              setPatientId(id);
              clear();
            }}
          />
          <SelectField
            label="What is it for?"
            value={kind}
            onChange={(v) => {
              setKind(v);
              clear();
            }}
            options={[
              { value: "signout", label: "End of shift (I-PASS)" },
              { value: "consult", label: "Calling a specialist (SBAR)" },
            ]}
          />
          {kind === "consult" && (
            <>
              <TextField label="Specialty" value={specialty} onChange={setSpecialty} placeholder="Cardiology" maxLength={80} />
              <TextField label="What you need from them" value={reason} onChange={setReason} onEnter={go} placeholder="an opinion on admission" maxLength={300} />
            </>
          )}
        </div>
        <ActionButton onClick={go} busy={busy} icon={ArrowRightLeft} className="mt-4">
          Write the handoff
        </ActionButton>
      </Panel>
      {error && <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>}
      {data && (
        <Panel>
          <div className="mb-3 flex items-center justify-between gap-3">
            <h2 className="text-[17px] font-medium tracking-editorial">Your handoff</h2>
            <CopyButton text={text} />
          </div>
          <AreaField label="Edit anything before you use it" value={text} onChange={setText} rows={16} />
          {data.context_gaps?.length > 0 && (
            <div className="mt-4 text-[15px]">
              <p className="mb-1 font-medium">Missing from the chart</p>
              <List items={data.context_gaps} />
            </div>
          )}
        </Panel>
      )}
    </div>
  );
}
