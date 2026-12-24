import { useEffect, useState } from "react";
import { Pill as PillIcon, Send } from "lucide-react";
import { checkRefill, type RefillAnswer } from "../../lib/api-inbox";
import { sendMessage } from "../../lib/api-messages";
import { num } from "../../lib/format";
import { useRequest } from "../../hooks/useRequest";
import { PatientPicker, useChart } from "../../components/clinician/PatientPicker";
import { ActionButton, ErrorNote, Panel } from "../../components/ui/kit";
import { AreaField, CheckField, TextField } from "../../components/ui/forms";
import { Outcome, type Tone } from "../../components/ui/outcome";

const ANSWER: Record<RefillAnswer["decision"], [string, Tone]> = {
  protocol_approved: ["OK to refill", "good"],
  needs_visit: ["They need a visit first", "watch"],
  needs_labs: ["They need a blood test first", "watch"],
  physician_required: ["A clinician has to decide", "bad"],
};

export default function RefillsPane({ hospitalId }: { hospitalId: string }) {
  const [patientId, setPatientId] = useState("");
  const [medicine, setMedicine] = useState("");
  const [visit, setVisit] = useState("");
  const [labDate, setLabDate] = useState("");
  const [labValue, setLabValue] = useState("");
  const [thinner, setThinner] = useState(false);
  const [hospital, setHospital] = useState(false);
  const [message, setMessage] = useState("");
  const chart = useChart(hospitalId, patientId);
  const check = useRequest(checkRefill, "We couldn't check that refill.");
  const send = useRequest(sendMessage, "Your message wasn't sent. Please try again.");
  const { clear } = check;
  const { clear: clearSent } = send;

  const pick = (id: string) => {
    // One patient's dates and medicine must never carry over to the next.
    if (patientId) [setMedicine, setVisit, setLabDate, setLabValue].forEach((set) => set(""));
    setHospital(false);
    clear();
    clearSent();
    setPatientId(id);
  };
  useEffect(() => {
    const info = chart?.medical_info;
    setThinner(!!info?.blood_thinner_name || !!info?.medications?.some((m) => /thinner/i.test(m)));
  }, [chart]);

  const known = [...new Set([...(chart?.medical_info?.medications ?? []), ...(chart?.prescriptions ?? []).map((p) => p.drug)])].filter(
    (m) => m && !/^none$|thinner/i.test(m),
  );
  // An answer only holds for the facts it was given.
  const change =
    <T,>(set: (v: T) => void) =>
    (v: T) => {
      set(v);
      clear();
      clearSent();
    };

  const go = async () => {
    if (!medicine.trim()) return check.setError("Type the medicine first.");
    clearSent();
    const answer = await check.run(hospitalId, {
      medication: medicine.trim(),
      last_visit_iso: visit || undefined,
      relevant_lab_iso: labDate || undefined,
      relevant_lab_value: num(labValue) ?? undefined,
      on_anticoagulant: thinner,
      recent_hospitalization: hospital,
    });
    if (answer) setMessage(answer.patient_message);
  };

  const answer = check.data;
  return (
    <div className="space-y-4">
      <Panel title="Check a refill request">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <PatientPicker hospitalId={hospitalId} value={patientId} onChange={pick} />
          <TextField label="Medicine" value={medicine} onChange={change(setMedicine)} onEnter={() => void go()} maxLength={200} placeholder="Lisinopril 10 mg" />
        </div>
        {known.length > 0 && (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span className="text-sm text-text-muted">On the chart:</span>
            {known.map((m) => (
              <button key={m} type="button" onClick={() => change(setMedicine)(m)} className="btn btn-secondary btn-sm">
                {m}
              </button>
            ))}
          </div>
        )}
        <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
          <TextField label="Last visit" type="date" value={visit} onChange={change(setVisit)} />
          <TextField label="Last lab for this medicine" type="date" value={labDate} onChange={change(setLabDate)} />
          <TextField label="Its result" type="number" min={0} value={labValue} onChange={change(setLabValue)} placeholder="4.2" />
        </div>
        <p className="mt-2 text-sm text-text-muted">
          Which lab: potassium for blood pressure pills, A1c for metformin, TSH for thyroid pills, LDL for statins. Leave it blank for the rest.
        </p>
        <div className="mt-4 space-y-2.5">
          <CheckField checked={thinner} onChange={change(setThinner)}>
            They take a blood thinner
          </CheckField>
          <CheckField checked={hospital} onChange={change(setHospital)}>
            They were in the hospital recently
          </CheckField>
        </div>
        <ActionButton onClick={() => void go()} busy={check.busy} icon={PillIcon} className="mt-4">
          Check this refill
        </ActionButton>
      </Panel>
      {check.error && <ErrorNote onDismiss={() => check.setError(null)}>{check.error}</ErrorNote>}
      {answer && (
        <>
          <Outcome tone={ANSWER[answer.decision][1]} title={ANSWER[answer.decision][0]}>
            <p>{answer.reason}</p>
            {answer.check_first && <p>Check first that {answer.check_first}.</p>}
            {answer.decision === "protocol_approved" && <p>Solace doesn't send prescriptions. Send this one your usual way, then tell the patient.</p>}
          </Outcome>
          <Panel title="Tell the patient">
            <AreaField label="Message" value={message} onChange={setMessage} rows={3} maxLength={4000} />
            {send.error && (
              <div className="mt-3">
                <ErrorNote onDismiss={() => send.setError(null)}>{send.error}</ErrorNote>
              </div>
            )}
            {send.data ? (
              <p role="status" className="mt-4 text-[15px] font-medium text-success">
                Sent to {chart?.name || "the patient"}. Their reply will show up in Messages.
              </p>
            ) : (
              <ActionButton
                onClick={() => {
                  if (!patientId) return send.setError("Choose the patient first.");
                  if (!message.trim()) return send.setError("Write a message first.");
                  void send.run(hospitalId, patientId, message.trim());
                }}
                busy={send.busy}
                icon={Send}
                className="mt-4"
              >
                Send to patient
              </ActionButton>
            )}
          </Panel>
        </>
      )}
    </div>
  );
}
