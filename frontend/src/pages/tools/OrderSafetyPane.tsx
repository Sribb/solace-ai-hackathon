import { useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";
import { checkOrders } from "../../lib/api-tools";
import { useRequest } from "../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../../components/ui/kit";
import { AreaField, CheckField, TextField } from "../../components/ui/forms";
import { Outcome, Pill } from "../../components/ui/outcome";
import { PatientPicker, useChart } from "../../components/clinician/PatientPicker";

const split = (text: string) => text.split(/[\n,;]+/).map((x) => x.trim()).filter(Boolean);
const lines = (text: string) => text.split("\n").map((x) => x.trim()).filter(Boolean);
const LEVEL = { critical: ["Do not give without review", "bad"], warning: ["Be careful", "watch"], info: ["Good to know", "calm"] } as const;

export default function OrderSafetyPane({ hospitalId }: { hospitalId: string }) {
  const [patientId, setPatientId] = useState("");
  const [medicines, setMedicines] = useState("");
  const [tests, setTests] = useState("");
  const [allergies, setAllergies] = useState("");
  const [taking, setTaking] = useState("");
  const [conditions, setConditions] = useState("");
  const [pregnant, setPregnant] = useState(false);
  const chart = useChart(hospitalId, patientId);
  const { data, busy, error, setError, run, clear } = useRequest(checkOrders, "We couldn't check those orders.");

  useEffect(() => {
    clear();
    const info = chart?.medical_info;
    setAllergies((info?.allergies ?? []).join(", "));
    setTaking((info?.medications ?? []).join(", "));
    setConditions((info?.conditions ?? []).join(", "));
    setPregnant(!!info?.pregnant);
  }, [chart, clear]);

  const check = () => {
    const orders = { medications: lines(medicines), imaging: lines(tests) };
    if (!orders.medications.length && !orders.imaging.length) return setError("Type at least one order.");
    const info = { allergies: split(allergies), medications: split(taking), conditions: split(conditions), pregnant };
    if (!info.allergies.length && !info.medications.length && !info.conditions.length && !pregnant) {
      return setError("There is nothing about the patient to check against. Add their allergies, medicines or conditions.");
    }
    void run(hospitalId, { orders, medical_info: info });
  };
  const flags = data?.contraindications ?? [];

  return (
    <div className="space-y-4">
      <Panel title="The patient">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <PatientPicker hospitalId={hospitalId} value={patientId} onChange={setPatientId} label="Fill in from a patient" optional />
          <TextField label="Allergies" value={allergies} onChange={setAllergies} placeholder="penicillin, contrast" />
          <TextField label="Medicines they take" value={taking} onChange={setTaking} placeholder="apixaban, metformin" />
          <TextField label="Conditions" value={conditions} onChange={setConditions} placeholder="kidney disease" />
        </div>
        <CheckField checked={pregnant} onChange={setPregnant} className="mt-4">
          Pregnant
        </CheckField>
      </Panel>
      <Panel title="What you want to order">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <AreaField label="Medicines, one per line" value={medicines} onChange={setMedicines} rows={4} placeholder={"Ketorolac 15 mg IV\nAmoxicillin 500 mg"} />
          <AreaField label="Tests and scans, one per line" value={tests} onChange={setTests} rows={4} placeholder={"CT abdomen with IV contrast\nBasic metabolic panel"} />
        </div>
        <ActionButton onClick={check} busy={busy} icon={ShieldCheck} className="mt-4">
          Check these orders
        </ActionButton>
      </Panel>
      {error && <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>}
      {data && (
        <Outcome
          tone={data.has_critical_contraindication ? "bad" : flags.some((f) => f.severity === "warning") ? "watch" : flags.length ? "calm" : "good"}
          title={flags.length ? `${flags.length} ${flags.length === 1 ? "thing" : "things"} to look at` : "No conflicts found"}
        >
          {flags.length > 0 && (
            <ul className="space-y-3">
              {flags.map((f, i) => {
                const [label, tone] = LEVEL[f.severity as keyof typeof LEVEL] ?? LEVEL.info;
                return (
                  <li key={i}>
                    <span className="flex flex-wrap items-center gap-2.5">
                      <span className="font-medium">{f.order}</span>
                      <Pill tone={tone === "calm" ? "calm" : tone}>{label}</Pill>
                    </span>
                    {f.reason}
                  </li>
                );
              })}
            </ul>
          )}
          <p className="text-sm text-text-muted">
            We check common conflicts: allergies, kidney and liver disease, pregnancy, blood thinners and contrast. This is not a full drug interaction check.
          </p>
        </Outcome>
      )}
    </div>
  );
}
