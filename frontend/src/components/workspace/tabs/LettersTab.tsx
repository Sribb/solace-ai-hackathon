import { usePatientWorkspace } from "../PatientWorkspaceContext";
import { LetterWriter } from "../../clinician/LetterWriter";
import { HandoutMaker } from "../../clinician/HandoutMaker";

/** Letters about this patient, and something for them to take home. */
export default function LettersTab() {
  const { hospitalId, patient } = usePatientWorkspace();
  return (
    <div className="space-y-8">
      <section className="space-y-3 print:hidden">
        <h2 className="text-xl font-medium tracking-editorial">Letters and forms</h2>
        <LetterWriter hospitalId={hospitalId} patient={patient} />
      </section>
      <section className="space-y-3">
        <h2 className="text-xl font-medium tracking-editorial print:hidden">Something to take home</h2>
        <HandoutMaker hospitalId={hospitalId} patient={patient} />
      </section>
    </div>
  );
}
