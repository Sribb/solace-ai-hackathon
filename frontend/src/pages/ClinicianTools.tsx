import { useParams } from "react-router-dom";
import { Activity, ArrowRightLeft, BookOpen, Calculator, ClipboardList, Database, FileCheck, Scale, ShieldCheck } from "lucide-react";
import { PageBody, PageHeader } from "../components/shell/PageHeader";
import { Tabs, type TabItem } from "../components/ui/Tabs";
import { useTabParam } from "../hooks/useTabParam";
import EvidencePane from "./tools/EvidencePane";
import ScoresPane from "./tools/ScoresPane";
import WarningPane from "./tools/WarningPane";
import OrderSafetyPane from "./tools/OrderSafetyPane";
import HandoffPane from "./tools/HandoffPane";
import DischargePane from "./tools/DischargePane";
import RiskCodesPane from "./tools/RiskCodesPane";
import RecordSystemPane from "./tools/RecordSystemPane";
import FairnessPane from "./tools/FairnessPane";

const PANES = {
  evidence: EvidencePane,
  scores: ScoresPane,
  warning: WarningPane,
  safety: OrderSafetyPane,
  handoff: HandoffPane,
  discharge: DischargePane,
  codes: RiskCodesPane,
  records: RecordSystemPane,
  fairness: FairnessPane,
};
type Tab = keyof typeof PANES;

const TABS: TabItem<Tab>[] = [
  { key: "evidence", label: "Guidelines", icon: BookOpen },
  { key: "scores", label: "Scores", icon: Calculator },
  { key: "warning", label: "Early warning", icon: Activity },
  { key: "safety", label: "Order safety", icon: ShieldCheck },
  { key: "handoff", label: "Handoff", icon: ArrowRightLeft },
  { key: "discharge", label: "Going home", icon: ClipboardList },
  { key: "codes", label: "Medicare codes", icon: FileCheck },
  { key: "records", label: "Record system", icon: Database },
  { key: "fairness", label: "Fairness", icon: Scale },
];

export default function ClinicianTools() {
  const { hospitalId = "demo" } = useParams();
  const [tab, setTab] = useTabParam(TABS, "evidence");
  const Pane = PANES[tab];
  return (
    <div className="glow min-h-full">
      <PageHeader title="Clinical tools" description="Quick checks for one patient or one question. Pick a patient and we fill in what the chart knows.">
        <Tabs id="tools" label="Clinical tools" items={TABS} value={tab} onChange={setTab} />
      </PageHeader>
      <PageBody>
        <div key={tab} role="tabpanel" id={`tools-panel-${tab}`} aria-labelledby={`tools-tab-${tab}`} className="animate-rise">
          <Pane hospitalId={hospitalId} />
        </div>
      </PageBody>
    </div>
  );
}
