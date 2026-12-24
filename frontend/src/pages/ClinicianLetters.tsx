import { useState } from "react";
import { useParams } from "react-router-dom";
import { BookOpen, FileText } from "lucide-react";
import { PageBody, PageHeader } from "../components/shell/PageHeader";
import { Tabs, type TabItem } from "../components/ui/Tabs";
import { Panel } from "../components/ui/kit";
import { PatientPicker, useChart } from "../components/clinician/PatientPicker";
import { LetterWriter } from "../components/clinician/LetterWriter";
import { HandoutMaker } from "../components/clinician/HandoutMaker";
import { useTabParam } from "../hooks/useTabParam";

type Tab = "letters" | "handouts";
const TABS: TabItem<Tab>[] = [
  { key: "letters", label: "Letters and forms", icon: FileText },
  { key: "handouts", label: "Patient handouts", icon: BookOpen },
];

export default function ClinicianLetters() {
  const { hospitalId = "demo" } = useParams();
  const [tab, setTab] = useTabParam(TABS, "letters");
  const [patientId, setPatientId] = useState("");
  const chart = useChart(hospitalId, patientId);
  return (
    <div className="glow min-h-full">
      <PageHeader title="Letters and forms" description="Pick a patient and a letter. We fill in what the chart already says, and you check it before it goes out.">
        <Tabs id="letters" label="Letters and forms" items={TABS} value={tab} onChange={setTab} />
      </PageHeader>
      <PageBody>
        <div key={tab} role="tabpanel" id={`letters-panel-${tab}`} aria-labelledby={`letters-tab-${tab}`} className="animate-rise space-y-4">
          <Panel className="print:hidden">
            <PatientPicker hospitalId={hospitalId} value={patientId} onChange={setPatientId} label="Who is it about?" optional />
          </Panel>
          {tab === "letters" ? <LetterWriter hospitalId={hospitalId} patient={chart} /> : <HandoutMaker hospitalId={hospitalId} patient={chart} />}
        </div>
      </PageBody>
    </div>
  );
}
