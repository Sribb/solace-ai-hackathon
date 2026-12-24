import { useParams } from "react-router-dom";
import { FlaskConical, MessageCircle, Pill, ShieldCheck } from "lucide-react";
import { PageBody, PageHeader } from "../components/shell/PageHeader";
import { Tabs, type TabItem } from "../components/ui/Tabs";
import { ResultTracker } from "../components/clinician/ResultTracker";
import { useTabParam } from "../hooks/useTabParam";
import MessagesPane from "./inbox/MessagesPane";
import PriorAuthPane from "./inbox/PriorAuthPane";
import RefillsPane from "./inbox/RefillsPane";

const PANES = { messages: MessagesPane, results: ResultTracker, refills: RefillsPane, priorauth: PriorAuthPane };
type Tab = keyof typeof PANES;

const TABS: TabItem<Tab>[] = [
  { key: "messages", label: "Messages", icon: MessageCircle },
  { key: "results", label: "Results", icon: FlaskConical },
  { key: "refills", label: "Refills", icon: Pill },
  { key: "priorauth", label: "Prior auth", icon: ShieldCheck },
];

export default function ClinicianInbox() {
  const { hospitalId = "demo" } = useParams();
  const [tab, setTab] = useTabParam(TABS, "messages");
  const Pane = PANES[tab];
  return (
    <div className="glow min-h-full">
      <PageHeader title="Inbox" description="Everything waiting on an answer from you.">
        <Tabs id="inbox" label="Inbox" items={TABS} value={tab} onChange={setTab} />
      </PageHeader>
      <PageBody>
        <div key={tab} role="tabpanel" id={`inbox-panel-${tab}`} aria-labelledby={`inbox-tab-${tab}`} className="animate-rise">
          <Pane hospitalId={hospitalId} />
        </div>
      </PageBody>
    </div>
  );
}
