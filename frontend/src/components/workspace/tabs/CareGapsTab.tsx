import { usePatientWorkspace } from "../PatientWorkspaceContext";
import { CareGapList } from "../../clinician/CareGapList";
import { SocialNeeds } from "../../clinician/SocialNeeds";

/** What this patient is due for, and what they need outside the hospital. */
export default function CareGapsTab() {
  const { hospitalId, patientId, patient } = usePatientWorkspace();
  return (
    <div className="space-y-8">
      <section className="space-y-3">
        <h2 className="text-xl font-medium tracking-editorial">Checks and vaccines</h2>
        <CareGapList hospitalId={hospitalId} patientId={patientId} />
      </section>
      <section className="space-y-3">
        <h2 className="text-xl font-medium tracking-editorial">Daily needs</h2>
        <SocialNeeds hospitalId={hospitalId} patientId={patientId} patientName={patient?.name ?? ""} />
      </section>
    </div>
  );
}
