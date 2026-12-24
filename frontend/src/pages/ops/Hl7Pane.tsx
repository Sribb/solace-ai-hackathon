import { useEffect, useState } from "react";
import { FileText } from "lucide-react";
import { renderHl7 } from "../../lib/api-ops";
import { useRequest } from "../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../../components/ui/kit";
import { AreaField, SelectField, TextField } from "../../components/ui/forms";
import { CopyButton } from "../../components/ui/outcome";
import { PatientPicker, useChart } from "../../components/clinician/PatientPicker";

const BLANK = { mrn: "", family_name: "", given_name: "", dob: "", sex: "U", provider_given: "", provider_family: "", npi: "", receiving_facility: "", note_text: "" };

export default function Hl7Pane({ hospitalId }: { hospitalId: string }) {
  const [patientId, setPatientId] = useState("");
  const [form, setForm] = useState(BLANK);
  const chart = useChart(hospitalId, patientId);
  const { data, busy, error, setError, run, clear } = useRequest(renderHl7, "We couldn't build that message.");
  const set = (key: keyof typeof BLANK) => (value: string) => setForm((f) => ({ ...f, [key]: value }));

  // Fill in what the chart knows, and leave the rest for the clinician.
  useEffect(() => {
    if (!chart) return;
    const names = (chart.name || "").trim().split(/\s+/);
    const sex = String(chart.medical_info?.sex ?? "").charAt(0).toUpperCase();
    setForm((f) => ({
      ...f,
      given_name: names[0] ?? "",
      family_name: names.slice(1).join(" "),
      sex: ["F", "M", "O"].includes(sex) ? sex : "U",
      note_text: chart.clinical_scribe_note || chart.notes?.[0]?.text || chart.transcript || "",
    }));
  }, [chart]);

  const build = () => {
    const missing = [
      ["record number", form.mrn],
      ["last name", form.family_name],
      ["first name", form.given_name],
      ["date of birth", form.dob],
      ["note", form.note_text],
    ].filter(([, v]) => !v.trim());
    if (missing.length) {
      clear();
      return setError(`Still needed: ${missing.map(([n]) => n).join(", ")}.`);
    }
    const optional = Object.fromEntries(
      (["provider_given", "provider_family", "npi", "receiving_facility"] as const).filter((k) => form[k].trim()).map((k) => [k, form[k].trim()]),
    );
    void run(hospitalId, {
      ...optional,
      mrn: form.mrn.trim(),
      family_name: form.family_name.trim(),
      given_name: form.given_name.trim(),
      dob: form.dob.replace(/-/g, ""),
      sex: form.sex,
      note_text: form.note_text.trim(),
    });
  };
  const message = data?.hl7_message.replace(/\r/g, "\n") ?? "";

  return (
    <div className="space-y-4">
      <Panel>
        <p className="mb-4 max-w-2xl text-[15px] leading-relaxed text-text-muted">
          Older record systems take notes as an HL7 message. Build one here, then paste it into your interface engine.
        </p>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <PatientPicker hospitalId={hospitalId} value={patientId} onChange={setPatientId} label="Fill in from a patient" optional />
          <TextField label="Record number (MRN)" value={form.mrn} onChange={set("mrn")} />
          <TextField label="Date of birth" type="date" value={form.dob} onChange={set("dob")} />
          <TextField label="First name" value={form.given_name} onChange={set("given_name")} />
          <TextField label="Last name" value={form.family_name} onChange={set("family_name")} />
          <SelectField
            label="Sex"
            value={form.sex}
            onChange={set("sex")}
            options={[
              { value: "F", label: "Female" },
              { value: "M", label: "Male" },
              { value: "O", label: "Other" },
              { value: "U", label: "Not recorded" },
            ]}
          />
          <TextField label="Your first name" value={form.provider_given} onChange={set("provider_given")} />
          <TextField label="Your last name" value={form.provider_family} onChange={set("provider_family")} />
          <TextField label="Your NPI" value={form.npi} onChange={set("npi")} />
        </div>
        <AreaField label="Note" value={form.note_text} onChange={set("note_text")} rows={5} className="mt-3" />
        <ActionButton onClick={build} busy={busy} icon={FileText} className="mt-4">
          Build the message
        </ActionButton>
      </Panel>
      {error && <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>}
      {message && (
        <Panel>
          <div className="mb-3 flex items-center justify-between gap-3">
            <h2 className="text-[17px] font-medium tracking-editorial">HL7 message</h2>
            <CopyButton text={data?.hl7_message ?? ""} />
          </div>
          <pre className="well overflow-auto whitespace-pre-wrap break-all p-4 text-[13px] leading-relaxed">{message}</pre>
        </Panel>
      )}
    </div>
  );
}
