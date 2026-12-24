import { useParams } from "react-router-dom";
import { PageBody, PageHeader } from "../components/shell/PageHeader";
import { ScribeWriter } from "../components/clinician/ScribeWriter";
import { useChart } from "../components/clinician/PatientPicker";

export default function ClinicianScribe() {
  const { hospitalId = "demo", patientId = "" } = useParams();
  const chart = useChart(hospitalId, patientId);
  return (
    <div className="glow min-h-full">
      <PageHeader title="Scribe" description="Record the visit or paste what was said. Solace turns it into a note, and you check it before it goes on the chart." />
      <PageBody>
        <ScribeWriter key={patientId} hospitalId={hospitalId} patient={patientId ? { id: patientId, name: chart?.name || "this patient" } : undefined} />
      </PageBody>
    </div>
  );
}
