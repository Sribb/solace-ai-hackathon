import { useEffect, useRef, useState } from "react";
import { FileCheck, Gavel } from "lucide-react";
import { buildPriorAuth, writeAppeal, type Gap, type PageSection, type PriorAuthResult } from "../../lib/api-inbox";
import { latestNote, rankedCauses } from "../../lib/chart-context";
import { useRequest } from "../../hooks/useRequest";
import { useSession } from "../../hooks/useSession";
import type { PatientDetail } from "../../types";
import { ActionButton, ErrorNote, Panel } from "../ui/kit";
import { AreaField, RowsEditor, SelectField, TextField, makeRow, type Row } from "../ui/forms";
import { List, Outcome, RawDetails } from "../ui/outcome";
import { PagesToSend } from "./PagesToSend";

const URGENCY = [
  { value: "routine", label: "Routine" },
  { value: "urgent", label: "Urgent, waiting could harm them" },
  { value: "emergent", label: "Emergency" },
];

const fromChart = (p: PatientDetail) => {
  const cause = rankedCauses(p)[0];
  return {
    dob: "",
    member: p.insurance_info?.member_id ?? "",
    insurer: p.insurance_info?.provider ?? "",
    plan: p.insurance_info?.plan_name ?? "",
    diagnosis: cause?.diagnosis ?? "",
    icd10: cause?.icd10 ?? "",
    service: "",
    code: "",
    urgency: "routine",
    why: latestNote(p) || p.clinical_scribe_note || "",
  };
};

/** Asks an insurer to approve something, and argues back if they say no. */
export function PriorAuth({ hospitalId, patient }: { hospitalId: string; patient: PatientDetail }) {
  const clinician = useSession()?.name ?? "";
  const [form, setForm] = useState(() => fromChart(patient));
  const [npi, setNpi] = useState("");
  const [tried, setTried] = useState<Row[]>(() => [makeRow()]);
  const build = useRequest(buildPriorAuth, "We couldn't put that request together.");
  const { clear } = build;

  // The chart reloads in the background. Only a different patient should start this over.
  const chart = useRef(patient);
  chart.current = patient;
  useEffect(() => {
    setForm(fromChart(chart.current));
    setTried([makeRow()]);
    clear();
  }, [patient.patient_id, clear]);

  const field = (key: keyof typeof form) => ({
    value: form[key],
    onChange: (v: string) => setForm((now) => ({ ...now, [key]: v })),
  });

  const go = () => {
    if (!form.service.trim()) return build.setError("Say what you're asking the insurer to approve.");
    void build.run(hospitalId, {
      note_text: form.why.trim(),
      diagnosis: form.diagnosis.trim(),
      icd10: form.icd10.trim(),
      requested_service: form.service.trim(),
      cpt_or_hcpcs_or_ndc: form.code.trim(),
      urgency: form.urgency,
      prior_treatments: tried.filter((r) => r.name?.trim()).map((r) => ({ name: r.name.trim(), dates: r.dates?.trim() ?? "", outcome: r.outcome?.trim() ?? "" })),
      patient: { name: patient.name, dob: form.dob, sex: patient.medical_info?.sex ?? "", member_id: form.member.trim() },
      payer: { name: form.insurer.trim(), plan: form.plan.trim() },
      provider: { name: clinician, npi: npi.trim() },
    });
  };

  return (
    <div className="space-y-4">
      <Panel title="What are you asking for?">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <TextField label="Test, treatment or drug" {...field("service")} maxLength={300} placeholder="MRI of the lower spine without contrast" className="sm:col-span-2" />
          <TextField label="Its code" {...field("code")} maxLength={20} placeholder="72148" hint="CPT, HCPCS or NDC." />
          <SelectField label="How urgent is it?" {...field("urgency")} options={URGENCY} />
          <TextField label="Diagnosis" {...field("diagnosis")} maxLength={300} placeholder="Lumbar radiculopathy" />
          <TextField label="ICD-10 code" {...field("icd10")} maxLength={12} placeholder="M54.16" />
          <AreaField label="Why they need it" {...field("why")} rows={6} maxLength={20000} className="sm:col-span-2" hint="Symptoms, exam findings, and how long it has gone on." />
        </div>
        <h3 className="mb-2 mt-5 text-[15px] font-medium">What's already been tried</h3>
        <RowsEditor
          label="Already tried"
          rows={tried}
          onChange={setTried}
          addLabel="Add a treatment"
          max={20}
          columns={[
            { key: "name", label: "Treatment", placeholder: "Physical therapy", grow: 1.4 },
            { key: "dates", label: "When", placeholder: "August to October" },
            { key: "outcome", label: "What happened", placeholder: "No lasting relief", grow: 1.4 },
          ]}
        />
      </Panel>
      <Panel title="Insurance and you">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <TextField label="Insurer" {...field("insurer")} maxLength={200} />
          <TextField label="Plan (optional)" {...field("plan")} maxLength={200} />
          <TextField label="Member ID" {...field("member")} maxLength={60} />
          <TextField label={`${patient.name || "Patient"}'s date of birth`} type="date" {...field("dob")} />
          <TextField label="Your NPI" value={npi} onChange={setNpi} maxLength={20} placeholder="10 digits" />
        </div>
        <ActionButton onClick={go} busy={build.busy} icon={FileCheck} className="mt-4">
          {build.data ? "Update the request" : "Put the request together"}
        </ActionButton>
      </Panel>
      {build.error && <ErrorNote onDismiss={() => build.setError(null)}>{build.error}</ErrorNote>}
      {build.data && <Request hospitalId={hospitalId} result={build.data} />}
    </div>
  );
}

const gaps = (items: Gap[]) => items.map((g) => `${g.message} ${g.fix}`);

function Request({ hospitalId, result }: { hospitalId: string; result: PriorAuthResult }) {
  const { blockers, warnings, ready_to_submit: ready } = result.check;
  return (
    <>
      <Outcome tone={ready ? "good" : "watch"} title={ready ? "Ready to send" : `Not ready yet, ${blockers.length} ${blockers.length === 1 ? "thing" : "things"} missing`}>
        {!ready && <List items={gaps(blockers)} />}
        {warnings.length > 0 && (
          <div>
            <h3 className="font-medium">{ready ? "These would make it stronger" : "These would help too"}</h3>
            <List items={gaps(warnings)} />
          </div>
        )}
        <p className="text-text-muted">Solace doesn't send this for you. Upload it to the insurer's website, or fax it.</p>
      </Outcome>
      <PagesToSend hospitalId={hospitalId} title="The request" fileName="prior-authorization" sections={result.document.sections}>
        <RawDetails label="Electronic copy, for your IT team (FHIR)" text={JSON.stringify(result.electronic, null, 2)} />
      </PagesToSend>
      <AppealWriter hospitalId={hospitalId} packet={result.packet} />
    </>
  );
}

function AppealWriter({ hospitalId, packet }: { hospitalId: string; packet: Record<string, unknown> }) {
  const [reason, setReason] = useState("");
  const [date, setDate] = useState("");
  const [facts, setFacts] = useState("");
  const { data, busy, error, setError, run } = useRequest(writeAppeal, "We couldn't write that appeal.");
  const pages: PageSection[] = data ? [{ heading: "", body: data.letter.full_text }] : [];
  return (
    <>
      <Panel title="If the insurer says no">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <AreaField label="The reason they gave" value={reason} onChange={setReason} rows={2} maxLength={4000} className="sm:col-span-2" placeholder="Copy it from their letter" />
          <AreaField label="Anything new since you asked (optional)" value={facts} onChange={setFacts} rows={2} maxLength={8000} className="sm:col-span-2" />
          <TextField label="Date on their letter (optional)" type="date" value={date} onChange={setDate} />
        </div>
        <ActionButton
          onClick={() => {
            if (!reason.trim()) return setError("Add the reason they gave first.");
            void run(hospitalId, { packet, denial_reason: reason.trim(), denial_date: date || undefined, additional_context: facts.trim() });
          }}
          busy={busy}
          icon={Gavel}
          variant="dark"
          className="mt-4"
        >
          Write the appeal
        </ActionButton>
        {error && (
          <div className="mt-4">
            <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>
          </div>
        )}
      </Panel>
      {data && (
        <PagesToSend hospitalId={hospitalId} title="Your appeal" fileName="appeal" sections={pages}>
          {data.additional_evidence_requested.length > 0 && (
            <div className="mt-4 text-[15px]">
              <h3 className="font-medium">Attach these if you have them</h3>
              <List items={data.additional_evidence_requested} />
            </div>
          )}
        </PagesToSend>
      )}
    </>
  );
}
