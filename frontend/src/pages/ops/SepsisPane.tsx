import { useState } from "react";
import { Check, Circle, Timer } from "lucide-react";
import { checkSepsisBundle } from "../../lib/api-ops";
import { localInput, num, toUtc, when } from "../../lib/format";
import { useRequest } from "../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../../components/ui/kit";
import { CheckField, TextField } from "../../components/ui/forms";
import { Outcome } from "../../components/ui/outcome";

const STEPS = [
  ["lactate", "Lactate drawn"],
  ["cultures", "Blood cultures drawn"],
  ["antibiotics", "Antibiotics given"],
  ["fluids", "Fluids started"],
  ["pressors", "Vasopressors started"],
] as const;

export default function SepsisPane({ hospitalId }: { hospitalId: string }) {
  const [start, setStart] = useState(() => localInput());
  const [times, setTimes] = useState<Record<string, string>>({});
  const [lactate, setLactate] = useState("");
  const [dose, setDose] = useState("");
  const [low, setLow] = useState(false);
  const [stillLow, setStillLow] = useState(false);
  const { data, busy, error, setError, run } = useRequest(checkSepsisBundle, "We couldn't check that. Look over the times and try again.");

  const check = () => {
    const recognised = toUtc(start);
    if (!recognised) return setError("Enter the time sepsis was suspected. The hour is counted from there.");
    void run(hospitalId, {
      sepsis_recognition_iso: recognised,
      lactate_drawn_iso: toUtc(times.lactate ?? ""),
      initial_lactate_value: num(lactate),
      blood_cultures_drawn_iso: toUtc(times.cultures ?? ""),
      antibiotics_given_iso: toUtc(times.antibiotics ?? ""),
      fluids_started_iso: toUtc(times.fluids ?? ""),
      fluids_dose_ml_per_kg: num(dose),
      vasopressors_started_iso: toUtc(times.pressors ?? ""),
      hypotension: low,
      persistent_hypotension_after_fluids: stillLow,
    });
  };

  const needed = data?.elements.filter((e) => e.required !== false) ?? [];
  const done = needed.filter((e) => e.completed).length;
  const late = data ? new Date(data.deadline_iso) < new Date() : false;

  return (
    <div className="space-y-4">
      <Panel title="What has been done, and when">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <TextField label="Sepsis suspected at" type="datetime-local" value={start} onChange={setStart} />
          {STEPS.map(([key, label]) => (
            <TextField key={key} label={label} type="datetime-local" value={times[key] ?? ""} onChange={(v) => setTimes({ ...times, [key]: v })} />
          ))}
          <TextField label="First lactate, mmol/L" type="number" min={0} value={lactate} onChange={setLactate} />
          <TextField label="Fluid given, mL per kg" type="number" min={0} value={dose} onChange={setDose} />
        </div>
        <div className="mt-4 flex flex-wrap gap-x-6 gap-y-2.5">
          <CheckField checked={low} onChange={setLow}>
            Blood pressure is low
          </CheckField>
          <CheckField checked={stillLow} onChange={setStillLow}>
            Still low after fluids
          </CheckField>
        </div>
        <ActionButton onClick={check} busy={busy} icon={Timer} className="mt-4">
          Check the first hour
        </ActionButton>
      </Panel>
      {error && <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>}
      {data && (
        <Outcome
          tone={data.all_complete ? "good" : late ? "bad" : "watch"}
          title={data.all_complete ? "Everything was done inside the hour" : `${done} of ${needed.length} steps done in time`}
          aside={`The hour ${late ? "ended" : "ends"} at ${when(data.deadline_iso)}`}
        >
          <ul className="space-y-2">
            {needed.map((e) => (
              <li key={e.id} className="flex items-start gap-2.5">
                {e.completed ? (
                  <Check size={18} className="mt-0.5 shrink-0 text-success" aria-hidden />
                ) : (
                  <Circle size={18} className="mt-0.5 shrink-0 text-text-muted" aria-hidden />
                )}
                <span>
                  {e.name}
                  <span className="text-text-muted">
                    {e.why_not ? `, ${e.why_not}` : e.minutes != null ? `, ${Math.round(e.minutes)} minutes in` : ", no time recorded"}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        </Outcome>
      )}
    </div>
  );
}
