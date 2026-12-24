import { useState } from "react";
import { ShieldCheck } from "lucide-react";
import { PatientPicker, useChart } from "../../components/clinician/PatientPicker";
import { PriorAuth } from "../../components/clinician/PriorAuth";
import { EmptyState, Panel } from "../../components/ui/kit";

export default function PriorAuthPane({ hospitalId }: { hospitalId: string }) {
  const [patientId, setPatientId] = useState("");
  const chart = useChart(hospitalId, patientId);
  return (
    <div className="space-y-4">
      <Panel>
        <PatientPicker hospitalId={hospitalId} value={patientId} onChange={setPatientId} label="Who is it for?" />
      </Panel>
      {chart ? (
        <PriorAuth hospitalId={hospitalId} patient={chart} />
      ) : (
        <EmptyState icon={ShieldCheck} title={patientId ? "Opening the chart" : "Pick a patient to start"}>
          We'll fill in what the chart already says.
        </EmptyState>
      )}
    </div>
  );
}
