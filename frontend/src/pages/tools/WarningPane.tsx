import { useEffect, useState } from "react";
import { Activity } from "lucide-react";
import { scoreChange, scoreSepsis, type VitalSet, type WarningScore } from "../../lib/api-tools";
import { num } from "../../lib/format";
import { useRequest } from "../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../../components/ui/kit";
import { CheckField, SelectField, TextField } from "../../components/ui/forms";
import { List, Outcome, type Tone } from "../../components/ui/outcome";
import { PatientPicker, useChart } from "../../components/clinician/PatientPicker";

const NUMBERS = [
  ["hr", "Heart rate"],
  ["rr", "Breaths a minute"],
  ["temp_c", "Temperature, °C"],
  ["sbp", "Blood pressure, top"],
  ["spo2", "Oxygen, %"],
] as const;
const LABS = [
  ["wbc", "White cells, K/µL"],
  ["lactate", "Lactate, mmol/L"],
] as const;
type Form = Record<string, string>;
const ALERTNESS = [
  { value: "alert", label: "Alert" },
  { value: "confused", label: "Newly confused" },
  { value: "drowsy", label: "Drowsy" },
  { value: "unresponsive", label: "Not responding" },
];

const BAND: Record<string, [string, Tone]> = {
  low: ["Low risk", "good"],
  elevated: ["Raised risk", "watch"],
  high: ["High risk", "bad"],
  critical: ["Critical", "bad"],
};

const numbers = (form: Form, keys: readonly (readonly [string, string])[]): VitalSet =>
  Object.fromEntries(keys.map(([k]) => [k, num(form[k] ?? "")]).filter(([, v]) => v !== undefined));

type Measured = Record<string, number | string | boolean | undefined>;
function parse(measured: string | null | undefined): Measured {
  try {
    return (JSON.parse(measured || "{}") as Measured | null) ?? {};
  } catch {
    return {};
  }
}

function fromChart(v: Measured): Form {
  const pairs: [string, unknown][] = [
    ["hr", v.heart_rate],
    ["rr", v.respiratory_rate],
    ["temp_c", v.temperature_c],
    ["sbp", v.systolic_bp],
    ["spo2", v.spo2],
  ];
  return Object.fromEntries(pairs.filter(([, x]) => x != null).map(([k, x]) => [k, String(x)]));
}

async function check(hospitalId: string, now: VitalSet, before: VitalSet | null, signs: { oxygen: boolean; drop: boolean; rhythm: boolean }) {
  const { hr, rr, temp_c, sbp, spo2 } = now;
  const trend = before && Object.keys(before).length > 0;
  const [sepsis, change] = await Promise.all([
    scoreSepsis(hospitalId, now),
    trend
      ? scoreChange(hospitalId, {
          vitals_now: Object.fromEntries(Object.entries({ hr, rr, temp_c, sbp, spo2 }).filter(([, v]) => v !== undefined)),
          vitals_4h_ago: before,
          new_oxygen_requirement: signs.oxygen,
          gcs_drop_at_least_2: signs.drop,
          new_arrhythmia: signs.rhythm,
        })
      : null,
  ]);
  return { sepsis, change };
}

export default function WarningPane({ hospitalId }: { hospitalId: string }) {
  const [patientId, setPatientId] = useState("");
  const [now, setNow] = useState<Form>({});
  const [before, setBefore] = useState<Form>({});
  const [compare, setCompare] = useState(false);
  const [mind, setMind] = useState("alert");
  const [oxygen, setOxygen] = useState(false);
  const [infection, setInfection] = useState(false);
  const [signs, setSigns] = useState({ oxygen: false, drop: false, rhythm: false });
  const chart = useChart(hospitalId, patientId);
  const { data, busy, error, setError, run, clear } = useRequest(check, "We couldn't work out the score.");
  const filled = chart ? Object.keys(fromChart(parse(chart.measured_vitals))).length : 0;

  useEffect(() => {
    clear();
    const measured = parse(chart?.measured_vitals);
    setNow(fromChart(measured));
    setBefore({});
    setOxygen(measured.on_oxygen === true);
    setMind(ALERTNESS.some((o) => o.value === measured.mental_status) ? String(measured.mental_status) : "alert");
  }, [chart, clear]);

  const score = () => {
    const vitals = numbers(now, [...NUMBERS, ...LABS]);
    if (Object.keys(vitals).length < 3) return setError("Enter at least three measurements. A score from fewer would be misleading.");
    void run(hospitalId, { ...vitals, mental_status: mind, on_oxygen: oxygen, suspected_infection: infection }, compare ? numbers(before, NUMBERS) : null, signs);
  };

  return (
    <div className="space-y-4">
      <Panel>
        <div className="mb-4 max-w-md">
          <PatientPicker hospitalId={hospitalId} value={patientId} onChange={setPatientId} label="Fill in from a patient" optional />
          {chart && filled === 0 && <p className="mt-1.5 text-sm text-text-muted">No vitals are on this chart yet. Type them below.</p>}
        </div>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
          {[...NUMBERS, ...LABS].map(([key, label]) => (
            <TextField key={key} label={label} type="number" min={0} value={now[key] ?? ""} onChange={(v) => setNow({ ...now, [key]: v })} onEnter={score} />
          ))}
          <SelectField
            label="Alertness"
            value={mind}
            onChange={setMind}
            options={ALERTNESS}
          />
        </div>
        <div className="mt-4 flex flex-wrap gap-x-6 gap-y-2.5">
          <CheckField checked={oxygen} onChange={setOxygen}>
            On oxygen
          </CheckField>
          <CheckField checked={infection} onChange={setInfection}>
            Infection suspected
          </CheckField>
          <CheckField checked={compare} onChange={setCompare}>
            Compare with 4 hours ago
          </CheckField>
        </div>
        {compare && (
          <div className="mt-5 border-t border-line pt-5">
            <p className="mb-3 text-[15px] font-medium">4 hours ago</p>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
              {NUMBERS.map(([key, label]) => (
                <TextField key={key} label={label} type="number" min={0} value={before[key] ?? ""} onChange={(v) => setBefore({ ...before, [key]: v })} />
              ))}
            </div>
            <div className="mt-4 flex flex-wrap gap-x-6 gap-y-2.5">
              <CheckField checked={signs.oxygen} onChange={(v) => setSigns({ ...signs, oxygen: v })}>
                Newly needs oxygen
              </CheckField>
              <CheckField checked={signs.drop} onChange={(v) => setSigns({ ...signs, drop: v })}>
                Coma score fell by 2 or more
              </CheckField>
              <CheckField checked={signs.rhythm} onChange={(v) => setSigns({ ...signs, rhythm: v })}>
                New irregular heartbeat
              </CheckField>
            </div>
          </div>
        )}
        <ActionButton onClick={score} busy={busy} icon={Activity} className="mt-5">
          Work out the risk
        </ActionButton>
      </Panel>
      {error && <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>}
      {data && (
        <div className={`grid grid-cols-1 items-start gap-4 ${data.change ? "lg:grid-cols-2" : ""}`}>
          <Score name="Sepsis" result={data.sepsis} />
          {data.change && <Score name="Getting worse" result={data.change} />}
        </div>
      )}
      {data && <p className="text-sm text-text-muted">These scores support your judgment. They have not been tested on your patients.</p>}
    </div>
  );
}

function Score({ name, result }: { name: string; result: WarningScore }) {
  const [label, tone] = BAND[result.band] ?? [result.band, "calm" as Tone];
  return (
    <Outcome tone={tone} title={`${name}: ${label.toLowerCase()}`} aside={`${result.score} ${result.score === 1 ? "point" : "points"}`}>
      <p>{result.action}</p>
      {result.contributions.length > 0 && <List items={result.contributions.map((c) => `${c.why}, ${c.points} ${c.points === 1 ? "point" : "points"}`)} />}
    </Outcome>
  );
}
