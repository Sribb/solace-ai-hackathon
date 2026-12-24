import { useEffect, useMemo, useRef, useState } from "react";
import { Download, FileText } from "lucide-react";
import { generateLetter, letterPdf, listLetterTemplates, renderLetter, type LetterTemplate } from "../../lib/api-letters";
import { buildChartContext } from "../../lib/chart-context";
import { saveFile } from "../../lib/download";
import { errorText } from "../../lib/errors";
import { plain } from "../../lib/format";
import { useRequest } from "../../hooks/useRequest";
import { useSession } from "../../hooks/useSession";
import type { PatientDetail } from "../../types";
import { ActionButton, EmptyState, ErrorNote, FieldLabel, Panel, inputClass } from "../ui/kit";
import { AreaField, TextField } from "../ui/forms";
import { CopyButton } from "../ui/outcome";

/** Blanks whose key alone doesn't read as a question. */
const LABELS: Record<string, string> = {
  patient_name: "Patient's name",
  patient_dob: "Patient's date of birth",
  provider_name: "Your name",
  provider_credentials: "Your credentials",
  provider_signature_date: "Date you sign",
  referring_provider: "Your name",
  license_number: "Your license number",
  today: "Date on the letter",
  icd10: "ICD-10 code",
  cpt_or_hcpcs: "CPT or HCPCS code",
  dea_number: "DEA number",
  reason_lay: "Reason, in everyday words",
  diagnosis_lay: "Diagnosis, in everyday words",
  diagnosis_general: "Diagnosis, in general terms",
  medical_reason_brief: "Medical reason, kept short",
  absence_dates: "Days missed",
  absence_or_clearance: "Absence or clearance",
  relevant_imaging_labs: "Imaging and lab results that matter",
  relevant_meds_allergies: "Medicines and allergies that matter",
  esa_benefit_summary: "How the animal helps",
  incapacity_episodic: "Flare-ups that stop them working",
  relationship: "Relationship to the patient",
  member_id: "Insurance member ID",
};
const LONG = /rationale|summary|response|history|findings|limitation|restrict|accommodation|alternatives|treatment_summary|red_flags|reason_for|labs|meds|tasks|statement|question|care_needed|determination|service$/;

const labelFor = (slot: string) => LABELS[slot] ?? plain(slot);

export function LetterWriter({ hospitalId, patient }: { hospitalId: string; patient: PatientDetail | null }) {
  const clinician = useSession()?.name ?? "";
  const templates = useRequest(listLetterTemplates, "We couldn't load the letters.");
  const [key, setKey] = useState("");
  const [slots, setSlots] = useState<Record<string, string>>({});
  const [preview, setPreview] = useState("");
  const [downloading, setDownloading] = useState(false);
  const fill = useRequest(generateLetter, "We couldn't open that letter.");
  const { run: load } = templates;
  const { run: open, setError } = fill;
  const edited = useRef(false);
  // The chart reloads in the background. Only a different patient should start the letter over.
  const patientId = patient?.patient_id ?? "";
  const chart = useRef(patient);
  chart.current = patient;

  useEffect(() => void load(hospitalId), [hospitalId, load]);

  const template = templates.data?.find((t) => t.key === key) ?? null;
  const groups = useMemo(() => {
    const byLabel = new Map<string, LetterTemplate[]>();
    for (const t of templates.data ?? []) byLabel.set(t.category_label, [...(byLabel.get(t.category_label) ?? []), t]);
    return [...byLabel];
  }, [templates.data]);

  // A new letter or a new patient starts from what the chart knows.
  useEffect(() => {
    edited.current = false;
    setSlots({});
    setPreview("");
    if (!key) return;
    let live = true;
    const chart_context = chart.current ? buildChartContext(chart.current, clinician) : { provider_name: clinician };
    void open(hospitalId, { template_key: key, chart_context }).then((r) => {
      if (!r || !live || edited.current) return;
      setSlots(r.slots);
      setPreview(r.rendered);
    });
    return () => {
      live = false;
    };
  }, [hospitalId, key, patientId, clinician, open]);

  // Keep the letter on the right in step with the boxes on the left.
  useEffect(() => {
    if (!key || !edited.current) return;
    let live = true;
    const t = window.setTimeout(() => {
      renderLetter(hospitalId, key, slots).then(
        (text) => live && setPreview(text),
        (e) => live && setError(errorText(e, "We couldn't update the letter.")),
      );
    }, 350);
    return () => {
      live = false;
      window.clearTimeout(t);
    };
  }, [hospitalId, key, slots, setError]);

  const set = (slot: string) => (value: string) => {
    edited.current = true;
    setSlots((now) => ({ ...now, [slot]: value }));
  };
  const missing = template?.required.filter((s) => !slots[s]?.trim()) ?? [];

  const download = async () => {
    setDownloading(true);
    try {
      saveFile(await letterPdf(hospitalId, key, slots), `${key.replace(/_/g, "-")}.pdf`);
    } catch (e) {
      setError(errorText(e, "We couldn't make the PDF."));
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div className="space-y-4">
      <Panel>
        <label className="flex min-w-0 flex-col gap-1.5">
          <FieldLabel>What do you need to write?</FieldLabel>
          <select value={key} onChange={(e) => setKey(e.target.value)} disabled={!templates.data} className={inputClass}>
            <option value="">{templates.data ? "Choose a letter or form" : "Loading letters"}</option>
            {groups.map(([label, items]) => (
              <optgroup key={label} label={label}>
                {items.map((t) => (
                  <option key={t.key} value={t.key}>
                    {t.name}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
        </label>
        {template && <p className="mt-2 text-sm text-text-muted">Goes to: {template.audience}</p>}
      </Panel>
      {templates.error && <ErrorNote>{templates.error}</ErrorNote>}
      {fill.error && <ErrorNote onDismiss={() => setError(null)}>{fill.error}</ErrorNote>}
      {!template && !templates.error && (
        <EmptyState icon={FileText} title="Choose a letter to start">
          {patient ? `We'll fill in what ${patient.name}'s chart already says.` : "Pick a patient too, and we'll fill in what the chart already says."}
        </EmptyState>
      )}
      {template && (
        <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-2">
          <Panel title="Fill in the blanks">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {template.slots.map((slot) => {
                const field = {
                  label: `${labelFor(slot)}${template.required.includes(slot) ? "" : " (optional)"}`,
                  value: slots[slot] ?? "",
                  onChange: set(slot),
                };
                return LONG.test(slot) ? (
                  <AreaField key={slot} {...field} rows={3} className="sm:col-span-2" />
                ) : (
                  <TextField key={slot} {...field} />
                );
              })}
            </div>
          </Panel>
          <Panel className="lg:sticky lg:top-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-[17px] font-medium tracking-editorial">Your letter</h2>
              <div className="flex gap-2">
                <CopyButton text={preview} />
                <ActionButton onClick={() => void download()} busy={downloading} icon={Download} className="btn-sm">
                  Download PDF
                </ActionButton>
              </div>
            </div>
            {missing.length > 0 && !fill.busy && (
              <p className="mb-3 rounded-xl bg-warning-container px-4 py-3 text-[15px] text-warning">
                Still needed: {missing.map((s) => labelFor(s).toLowerCase()).join(", ")}.
              </p>
            )}
            <div className="well max-h-[70vh] overflow-auto whitespace-pre-wrap break-words p-4 text-[15px] leading-relaxed" aria-live="polite">
              {preview || "Writing"}
            </div>
          </Panel>
        </div>
      )}
    </div>
  );
}
