import { useState } from "react";
import { Check, Upload } from "lucide-react";
import { ehrPreview, ehrWriteBack, type FhirResource } from "../../lib/api-tools";
import { latestNote, rankedCauses } from "../../lib/chart-context";
import type { MyConnection } from "../../lib/ehr";
import { errorText } from "../../lib/errors";
import { useRequest } from "../../hooks/useRequest";
import type { PatientDetail } from "../../types";
import { ActionButton, ErrorNote, Panel } from "../ui/kit";
import { CopyButton, RawDetails } from "../ui/outcome";

type Item = {
  key: string;
  name: string;
  /** Which kind of thing it is, in the words a connection uses for what it takes. */
  kind: "Notes" | "Diagnoses" | "Triage level";
  detail: string;
  /** What to paste, for a system that won't take it from us. */
  words: string;
  resource: FhirResource;
};

/** FHIR carries file contents as base64. */
const base64 = (text: string) => btoa(Array.from(new TextEncoder().encode(text), (b) => String.fromCharCode(b)).join(""));

const LOINC = "http://loinc.org";

/** What this chart has that a record system can store. Coded, because most refuse plain words alone. */
function itemsToSave(p: PatientDetail, fhirId: string, takesLevel: boolean): Item[] {
  const subject = { reference: `Patient/${fhirId}` };
  const document = (title: string, loinc: string, kind: string, text: string): FhirResource => ({
    resourceType: "DocumentReference",
    status: "current",
    type: { coding: [{ system: LOINC, code: loinc, display: kind }], text: title },
    category: [{ coding: [{ system: "http://hl7.org/fhir/us/core/CodeSystem/us-core-documentreference-category", code: "clinical-note", display: "Clinical Note" }] }],
    date: new Date().toISOString(),
    subject,
    content: [{ attachment: { contentType: "text/plain", title, data: base64(text) } }],
  });
  const items: Item[] = [];
  const level = p.refined_esi_level ?? p.esi_level;
  const note = latestNote(p);
  if (note) items.push({ key: "note", name: "Latest note", kind: "Notes", detail: note, words: note, resource: document("Clinical note", "11506-3", "Progress note", note) });
  if (p.clinician_prebrief) {
    // Most systems have no place for a triage level from outside, so it travels in the summary.
    const text = level && !takesLevel ? `Triage level: ${level} of 5\n\n${p.clinician_prebrief}` : p.clinician_prebrief;
    items.push({ key: "checkin", name: "Check-in summary", kind: "Notes", detail: text.replace(/\n+/g, ". "), words: text, resource: document("Check-in summary", "51848-0", "Evaluation note", text) });
  }
  const dx = rankedCauses(p)[0];
  if (dx) {
    items.push({
      key: "diagnosis",
      name: "Most likely diagnosis",
      kind: "Diagnoses",
      words: [dx.diagnosis, dx.icd10 && `(${dx.icd10})`].filter(Boolean).join(" "),
      detail: `${dx.diagnosis}, saved as provisional`,
      resource: {
        resourceType: "Condition",
        clinicalStatus: { coding: [{ system: "http://terminology.hl7.org/CodeSystem/condition-clinical", code: "active" }] },
        verificationStatus: { coding: [{ system: "http://terminology.hl7.org/CodeSystem/condition-ver-status", code: "provisional" }] },
        category: [{ coding: [{ system: "http://terminology.hl7.org/CodeSystem/condition-category", code: "encounter-diagnosis", display: "Encounter Diagnosis" }] }],
        code: { ...(dx.icd10 && { coding: [{ system: "http://hl7.org/fhir/sid/icd-10-cm", code: dx.icd10 }] }), text: dx.diagnosis },
        subject,
      },
    });
  }
  if (level && (takesLevel || !p.clinician_prebrief)) {
    items.push({
      key: "level",
      name: "Triage level",
      kind: "Triage level",
      words: `Triage level: ${level} of 5 (ESI)`,
      detail: `Level ${level} of 5`,
      resource: {
        resourceType: "Observation",
        status: "preliminary",
        category: [{ coding: [{ system: "http://terminology.hl7.org/CodeSystem/observation-category", code: "survey", display: "Survey" }] }],
        code: { coding: [{ system: LOINC, code: "75636-1", display: "Emergency severity index [ESI]" }], text: "Emergency Severity Index" },
        effectiveDateTime: new Date().toISOString(),
        valueInteger: level,
        subject,
      },
    });
  }
  return items;
}

type Live = Extract<MyConnection, { vendor: unknown }>;

/** What this visit has for the hospital's record: saved there, or copied where saving isn't allowed. */
export function SaveToRecord({
  hospitalId,
  patient,
  connection,
  system,
  online,
  fhirId,
}: {
  hospitalId: string;
  patient: PatientDetail;
  connection: Live | null;
  system: string;
  online: boolean;
  /** The record this chart is linked to, in the system we are connected to. */
  fhirId: string | null;
}) {
  const takes = (kind: Item["kind"]) => !connection || connection.saves.includes(kind);
  const items = itemsToSave(patient, fhirId ?? "not-linked", takes("Triage level"));
  if (!items.length) return null;
  const some = items.some((item) => takes(item.kind));
  const title = !online ? "What Solace would save there" : some ? `Save to ${system}` : `Copy into ${system}`;
  const lead = !some
    ? `${connection?.vendor.why_not || "Your hospital hasn't allowed Solace to add to the record."} Copy these and paste them into the chart.`
    : online && !fhirId
      ? "Link their record first, so this goes to the right person."
      : connection?.save_tip;
  return (
    <Panel title={title}>
      {lead && <p className="mb-3 text-[15px] text-text-muted">{lead}</p>}
      <ul className="divide-y divide-line">
        {items.map((item) => (
          <SaveRow
            key={item.key}
            hospitalId={hospitalId}
            patientId={patient.patient_id}
            item={item}
            how={!takes(item.kind) ? "copy" : online && fhirId ? "save" : "wait"}
            live={!!connection}
          />
        ))}
      </ul>
    </Panel>
  );
}

function SaveRow({ hospitalId, patientId, item, how, live }: { hospitalId: string; patientId: string; item: Item; how: "save" | "copy" | "wait"; live: boolean }) {
  const [state, setState] = useState<"idle" | "busy" | "saved">("idle");
  const [error, setError] = useState<string | null>(null);
  const save = async () => {
    setState("busy");
    setError(null);
    try {
      await ehrWriteBack(hospitalId, patientId, item.resource);
      setState("saved");
    } catch (e) {
      setError(errorText(e, "That didn't reach the record system. Please try again."));
      setState("idle");
    }
  };
  return (
    <li className="py-4 first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 basis-64">
          <p className="font-medium">{item.name}</p>
          <p className="line-clamp-2 text-[15px] text-text-muted">{item.detail}</p>
        </div>
        {how === "copy" && <CopyButton text={item.words} />}
        {how === "save" &&
          (state === "saved" ? (
            <span role="status" className="flex items-center gap-1.5 text-[15px] font-medium text-success">
              <Check size={16} aria-hidden /> Saved
            </span>
          ) : (
            <ActionButton onClick={() => void save()} busy={state === "busy"} icon={Upload}>
              Save
            </ActionButton>
          ))}
      </div>
      {error && (
        <div className="mt-3">
          <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>
        </div>
      )}
      {how === "save" && live ? (
        state !== "saved" && <WhatIsSent hospitalId={hospitalId} patientId={patientId} resource={item.resource} />
      ) : (
        how !== "copy" && <RawDetails label="See the data" text={JSON.stringify(item.resource, null, 2)} />
      )}
    </li>
  );
}

/** Each system files things its own way, so the server is asked what would really go. */
function WhatIsSent({ hospitalId, patientId, resource }: { hospitalId: string; patientId: string; resource: FhirResource }) {
  const { data, busy, error, run } = useRequest(ehrPreview, "We couldn't work out what would be sent.");
  return (
    <details className="mt-4 text-sm" onToggle={(e) => e.currentTarget.open && !data && !busy && void run(hospitalId, patientId, resource)}>
      <summary className="cursor-pointer font-medium text-text-muted hover:text-ink">See exactly what is sent</summary>
      {error ? (
        <p role="alert" className="well mt-2 p-3.5 text-[15px]">{error}</p>
      ) : (
        <pre className="well mt-2 max-h-80 overflow-auto whitespace-pre-wrap break-words p-3.5 text-[13px] leading-relaxed">
          {data?.sends ? JSON.stringify(data.sends, null, 2) : "Checking with the record system"}
        </pre>
      )}
    </details>
  );
}
