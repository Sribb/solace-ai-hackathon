import { useEffect, useRef, useState } from "react";
import { BookOpen, Printer } from "lucide-react";
import { generateHandout, type Handout } from "../../lib/api-letters";
import { chartInWords, rankedCauses } from "../../lib/chart-context";
import { LANGUAGES, isRTL } from "../../lib/i18n";
import { useRequest } from "../../hooks/useRequest";
import type { PatientDetail } from "../../types";
import { ActionButton, ErrorNote, Panel } from "../ui/kit";
import { SelectField, TextField } from "../ui/forms";
import { CopyButton, List, Outcome } from "../ui/outcome";

const PARTS: [keyof Handout, string][] = [
  ["overview", "What it is"],
  ["why_it_happens", "Why it happens"],
  ["what_to_expect", "What to expect"],
  ["self_care", "What to do at home"],
  ["medication_notes", "Medicines"],
  ["follow_up", "When to call us"],
];

const asText = (h: Handout) =>
  [
    h.title,
    ...PARTS.map(([key, label]) => {
      const value = h[key];
      const body = Array.isArray(value) ? value.map((x) => `- ${x}`).join("\n") : value;
      return body ? `${label}\n${body}` : "";
    }),
    h.red_flags.length > 0 && `Get help right away\n${h.red_flags.map((x) => `- ${x}`).join("\n")}\n${h.when_to_seek_care}`,
    h.closing,
  ]
    .filter(Boolean)
    .join("\n\n");

export function HandoutMaker({ hospitalId, patient }: { hospitalId: string; patient: PatientDetail | null }) {
  const [condition, setCondition] = useState("");
  const [language, setLanguage] = useState("en");
  const { data, busy, error, setError, run, clear } = useRequest(generateHandout, "We couldn't write that handout.");

  // The chart reloads in the background. Only a different patient should start this over.
  const patientId = patient?.patient_id ?? "";
  const chart = useRef(patient);
  chart.current = patient;
  useEffect(() => {
    clear();
    const p = chart.current;
    if (!p) return;
    setCondition(rankedCauses(p)[0]?.diagnosis || p.medical_info?.conditions?.[0] || "");
    setLanguage(p.language || "en");
  }, [patientId, clear]);

  const make = () => {
    if (!condition.trim()) return setError("Say what the handout is about.");
    void run(hospitalId, {
      condition: condition.trim(),
      patient_context: patient ? chartInWords(patient) : undefined,
      patient_language: language,
    });
  };
  const written = data?.language ?? "en";
  const wanted = LANGUAGES.find((l) => l.code === language)?.english ?? language;
  const standard = data?.ai_generated === false;

  return (
    <div className="space-y-4">
      <Panel className="print:hidden">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <TextField label="What is it about?" value={condition} onChange={setCondition} onEnter={make} placeholder="Asthma" maxLength={200} />
          <SelectField
            label="Patient's language"
            value={language}
            onChange={setLanguage}
            options={LANGUAGES.map((l) => ({ value: l.code as string, label: l.english }))}
          />
        </div>
        <ActionButton onClick={make} busy={busy} icon={BookOpen} className="mt-4">
          Make the handout
        </ActionButton>
      </Panel>
      {error && <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>}
      {data && standard && (
        <div className="print:hidden">
          <Outcome
            tone={written !== language || !data.matched ? "watch" : "calm"}
            title={!data.matched ? "We don't have a sheet on this, so here is our general one" : written !== language ? `This is in English, not ${wanted}` : "This is our standard sheet"}
          >
            <p>
              {written !== language ? "Go through it with an interpreter. " : ""}
              Read it and make sure it fits this patient before you hand it over.
            </p>
          </Outcome>
        </div>
      )}
      {data && (
        <Panel>
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-xl font-medium tracking-editorial">{data.title}</h2>
            <div className="flex gap-2 print:hidden">
              <CopyButton text={asText(data)} />
              <button type="button" onClick={() => window.print()} className="btn btn-secondary btn-sm">
                <Printer size={14} aria-hidden />
                Print
              </button>
            </div>
          </div>
          <article className="space-y-5 text-[15px] leading-relaxed" lang={written} dir={isRTL(written) ? "rtl" : "ltr"}>
            {data.red_flags.length > 0 && (
              <section className="rounded-xl bg-error-container p-4">
                <h3 className="mb-1 font-medium text-error">Get help right away</h3>
                <List items={data.red_flags} />
                {data.when_to_seek_care && <p className="mt-2">{data.when_to_seek_care}</p>}
              </section>
            )}
            {PARTS.map(([key, label]) => {
              const value = data[key];
              if (!value || (Array.isArray(value) && value.length === 0)) return null;
              return (
                <section key={key}>
                  <h3 className="mb-1 font-medium">{label}</h3>
                  {Array.isArray(value) ? <List items={value} /> : <p>{value as string}</p>}
                </section>
              );
            })}
            {data.closing && <p className="text-text-muted">{data.closing}</p>}
          </article>
        </Panel>
      )}
    </div>
  );
}
