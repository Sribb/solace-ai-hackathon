import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ClipboardList, Printer } from "lucide-react";
import { writeDischarge, type DischargePlan } from "../../lib/api-tools";
import { latestNote, rankedCauses } from "../../lib/chart-context";
import { LANGUAGES, isRTL } from "../../lib/i18n";
import { plain } from "../../lib/format";
import { useRequest } from "../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../../components/ui/kit";
import { AreaField, SelectField, TextField } from "../../components/ui/forms";
import { CopyButton, List, Outcome } from "../../components/ui/outcome";
import { PatientPicker, useChart } from "../../components/clinician/PatientPicker";

const TIERS = [
  ["emergency_911", "Call 911", "bad"],
  ["emergency_department", "Go to the emergency department", "watch"],
  ["call_office", "Call us", "calm"],
] as const;

const asText = (plan: DischargePlan) =>
  [
    ...plan.sections.map((s) => `${s.title}\n${s.body.map((b) => `- ${b}`).join("\n")}`),
    plan.follow_up_text && `Your next visit\n${plan.follow_up_text}`,
    ...TIERS.map(([key, label]) => {
      const items = plan.tiered_precautions.tiers[key] ?? [];
      return items.length ? `${plan.tiered_precautions.labels[key] ?? label}\n${items.map((b) => `- ${b}`).join("\n")}` : "";
    }),
  ]
    .filter(Boolean)
    .join("\n\n");

export default function DischargePane({ hospitalId }: { hospitalId: string }) {
  // A link from the scribe or a chart can name the patient.
  const [params] = useSearchParams();
  const [patientId, setPatientId] = useState(params.get("patient") ?? "");
  const [condition, setCondition] = useState("");
  const [note, setNote] = useState("");
  const [followUp, setFollowUp] = useState("");
  const [language, setLanguage] = useState("en");
  const chart = useChart(hospitalId, patientId);
  const { data, busy, error, setError, run, clear } = useRequest(writeDischarge, "We couldn't write that plan.");

  useEffect(() => {
    clear();
    if (!chart) return;
    setCondition(rankedCauses(chart)[0]?.diagnosis ?? "");
    setNote(latestNote(chart) || chart.clinical_scribe_note || "");
    setLanguage(chart.language || "en");
  }, [chart, clear]);

  const write = () => {
    if (!condition.trim()) return setError("Say what the patient was treated for.");
    void run(hospitalId, {
      patient_id: patientId || undefined,
      condition: condition.trim(),
      clinician_note: note.trim(),
      follow_up: followUp.trim(),
      patient_language: language,
    });
  };
  // The language of the words on screen, which is not always the one that was asked for.
  const written = data?.language ?? "en";
  const wanted = LANGUAGES.find((l) => l.code === language)?.english ?? language;

  return (
    <div className="space-y-4">
      <Panel className="print:hidden">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <PatientPicker hospitalId={hospitalId} value={patientId} onChange={setPatientId} label="Fill in from a patient" optional />
          <TextField label="Treated for" value={condition} onChange={setCondition} placeholder="Pneumonia" maxLength={200} />
          <TextField label="Next visit" value={followUp} onChange={setFollowUp} placeholder="Dr. Lee in 3 to 5 days" maxLength={500} />
          <SelectField label="Patient's language" value={language} onChange={setLanguage} options={LANGUAGES.map((l) => ({ value: l.code as string, label: l.english }))} />
        </div>
        <AreaField label="Your note" value={note} onChange={setNote} rows={4} className="mt-3" hint="Medicines and instructions from here go into the plan." />
        <ActionButton onClick={write} busy={busy} icon={ClipboardList} className="mt-4">
          Write the plan
        </ActionButton>
      </Panel>
      {error && <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>}
      {data && (
        <>
          {!data.ai_generated && (
            <Outcome tone={written !== language ? "watch" : "calm"} title={written !== language ? `This is in English, not ${wanted}` : "This is our standard sheet"}>
              <p className="print:hidden">
                {written !== language ? "Go through it with an interpreter. " : ""}
                It isn't written around this patient. Read it and change what doesn't fit before you hand it over.
              </p>
            </Outcome>
          )}
          <Panel>
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-xl font-medium tracking-editorial">Going home: {condition}</h2>
              <div className="flex gap-2 print:hidden">
                <CopyButton text={asText(data)} />
                <button type="button" onClick={() => window.print()} className="btn btn-secondary btn-sm">
                  <Printer size={14} aria-hidden />
                  Print
                </button>
              </div>
            </div>
            <div className="space-y-5 text-[15px] leading-relaxed" lang={written} dir={isRTL(written) ? "rtl" : "ltr"}>
              {data.sections
                .filter((s) => s.body.length)
                .map((s) => (
                  <section key={s.key}>
                    <h3 className="mb-1 font-medium">{s.title}</h3>
                    <List items={s.body} />
                  </section>
                ))}
              {data.follow_up_text && (
                <section>
                  <h3 className="mb-1 font-medium">Your next visit</h3>
                  <p>{data.follow_up_text}</p>
                </section>
              )}
            </div>
          </Panel>
          <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-3">
            {TIERS.map(([key, label, tone]) => {
              const items = data.tiered_precautions.tiers[key] ?? [];
              return items.length ? (
                <Outcome key={key} tone={tone} title={data.tiered_precautions.labels[key] ?? plain(label)}>
                  <List items={items} />
                </Outcome>
              ) : null;
            })}
          </div>
        </>
      )}
    </div>
  );
}
