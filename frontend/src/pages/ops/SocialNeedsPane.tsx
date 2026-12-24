import { useState } from "react";
import { Panel } from "../../components/ui/kit";
import { PatientPicker } from "../../components/clinician/PatientPicker";
import { SocialNeeds } from "../../components/clinician/SocialNeeds";

export default function SocialNeedsPane({ hospitalId }: { hospitalId: string }) {
  const [patient, setPatient] = useState({ id: "", name: "" });
  return (
    <div className="space-y-4">
      <Panel>
        <div className="max-w-md">
          <PatientPicker hospitalId={hospitalId} value={patient.id} onChange={(id, p) => setPatient({ id, name: p?.name ?? "" })} />
        </div>
      </Panel>
      <SocialNeeds hospitalId={hospitalId} patientId={patient.id} patientName={patient.name} />
    </div>
  );
}
