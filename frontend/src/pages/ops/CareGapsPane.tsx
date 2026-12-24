import { useState } from "react";
import { ClipboardList } from "lucide-react";
import { EmptyState, Panel } from "../../components/ui/kit";
import { PatientPicker } from "../../components/clinician/PatientPicker";
import { CareGapList } from "../../components/clinician/CareGapList";

export default function CareGapsPane({ hospitalId }: { hospitalId: string }) {
  const [patientId, setPatientId] = useState("");
  return (
    <div className="space-y-4">
      <Panel>
        <div className="max-w-md">
          <PatientPicker hospitalId={hospitalId} value={patientId} onChange={setPatientId} />
        </div>
      </Panel>
      {patientId ? (
        <CareGapList hospitalId={hospitalId} patientId={patientId} />
      ) : (
        <EmptyState icon={ClipboardList} title="Choose a patient">
          We'll list the checks and vaccines they are due for.
        </EmptyState>
      )}
    </div>
  );
}
