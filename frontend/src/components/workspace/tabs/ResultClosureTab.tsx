import { usePatientWorkspace } from "../PatientWorkspaceContext";
import { ResultTracker } from "../../clinician/ResultTracker";

/** This patient's results, from "just back" to "the patient has read it". */
export default function ResultClosureTab() {
  const { hospitalId, patientId, patient } = usePatientWorkspace();
  return <ResultTracker hospitalId={hospitalId} patientId={patientId} seed={patient?.workup_orders?.labs} />;
}
