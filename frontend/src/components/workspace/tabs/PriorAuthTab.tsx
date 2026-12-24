import { usePatientWorkspace } from "../PatientWorkspaceContext";
import { PriorAuth } from "../../clinician/PriorAuth";

export default function PriorAuthTab() {
  const { hospitalId, patient } = usePatientWorkspace();
  return patient ? <PriorAuth hospitalId={hospitalId} patient={patient} /> : null;
}
