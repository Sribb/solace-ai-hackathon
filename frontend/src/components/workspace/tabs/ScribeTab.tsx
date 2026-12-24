import { usePatientWorkspace } from "../PatientWorkspaceContext";
import { ScribeWriter } from "../../clinician/ScribeWriter";

/** Write this visit's note, straight onto the open chart. */
export default function ScribeTab() {
  const { hospitalId, patientId, patient, reloadPatient } = usePatientWorkspace();
  return <ScribeWriter hospitalId={hospitalId} patient={{ id: patientId, name: patient?.name || "this patient" }} onSaved={reloadPatient} />;
}
