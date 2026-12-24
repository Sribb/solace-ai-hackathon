import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { Search } from "lucide-react";
import { searchPatients } from "../../lib/api-ops";
import { num, plain } from "../../lib/format";
import { LANGUAGES } from "../../lib/i18n";
import { useRequest } from "../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../../components/ui/kit";
import { CheckField, SelectField, TextField } from "../../components/ui/forms";
import { Pill } from "../../components/ui/outcome";

const LANGUAGE_NAMES = Object.fromEntries(LANGUAGES.map((l) => [l.code, l.english]));
const LANGUAGE_OPTIONS = LANGUAGES.map((l) => ({ value: l.code as string, label: l.english }));

export default function FindPatientsPane({ hospitalId }: { hospitalId: string }) {
  const base = useLocation().pathname.replace(/\/ops.*$/, "");
  const [text, setText] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [language, setLanguage] = useState("");
  const [urgency, setUrgency] = useState("");
  const [seen, setSeen] = useState(true);
  const { data, busy, error, run } = useRequest(searchPatients, "We couldn't search your patients.");

  const search = () =>
    void run(hospitalId, {
      text: text.trim(),
      age_min: num(from),
      age_max: num(to),
      language: language || undefined,
      max_esi: num(urgency),
      include_seen: seen,
    });
  // Start with everyone, so the page shows real patients before anything is typed.
  useEffect(() => void run(hospitalId, { include_seen: true }), [hospitalId, run]);

  return (
    <div className="space-y-4">
      <Panel>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-[2fr_1fr_1fr_1.2fr_1.4fr]">
          <TextField label="Condition, medicine, allergy or name" value={text} onChange={setText} onEnter={search} placeholder="metformin" />
          <TextField label="Youngest" type="number" min={0} max={130} value={from} onChange={setFrom} onEnter={search} />
          <TextField label="Oldest" type="number" min={0} max={130} value={to} onChange={setTo} onEnter={search} />
          <SelectField label="Language" value={language} onChange={setLanguage} options={LANGUAGE_OPTIONS} placeholder="Any" />
          <SelectField
            label="Urgency"
            value={urgency}
            onChange={setUrgency}
            placeholder="Any"
            options={[
              { value: "1", label: "Level 1 only" },
              { value: "2", label: "Level 2 or more urgent" },
              { value: "3", label: "Level 3 or more urgent" },
            ]}
          />
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-x-6 gap-y-3">
          <ActionButton onClick={search} busy={busy} icon={Search}>
            Search
          </ActionButton>
          <CheckField checked={seen} onChange={setSeen}>
            Include patients who were already seen
          </CheckField>
        </div>
      </Panel>
      {error && <ErrorNote>{error}</ErrorNote>}
      {data && (
        <Panel title={`${data.count} of ${data.searched} ${data.searched === 1 ? "patient" : "patients"}`}>
          {data.left_out_no_age > 0 && (
            <p className="mb-3 text-[15px] text-warning">
              {data.left_out_no_age} more matched, but {data.left_out_no_age === 1 ? "has" : "have"} no age on file.
            </p>
          )}
          {data.count === 0 && <p className="text-[15px] text-text-muted">Nobody matches. Try fewer words or a wider age range.</p>}
          <ul className="divide-y divide-line">
            {data.patients.map((p) => (
              <li key={p.patient_id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-3 first:pt-0 last:pb-0">
                <div className="min-w-0">
                  <Link to={`${base}/patient/${p.patient_id}`} className="text-[15px] font-medium text-primary underline-offset-2 hover:underline">
                    {p.name}
                  </Link>
                  <p className="text-sm text-text-muted">
                    {[
                      p.age != null ? `${p.age} years old` : "Age not recorded",
                      LANGUAGE_NAMES[p.language] ?? p.language,
                      ...(p.why.length ? p.why : p.conditions),
                    ].join(", ")}
                  </p>
                </div>
                <div className="flex gap-1.5">
                  <Pill tone={p.esi_level <= 2 ? "bad" : p.esi_level === 3 ? "watch" : "good"}>Level {p.esi_level}</Pill>
                  <Pill>{plain(p.status || "waiting")}</Pill>
                </div>
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </div>
  );
}
