import { useParams } from "react-router-dom";
import { CalendarClock, ClipboardList, FileText, Globe, HeartHandshake, History, Phone, Timer, UserCog, Users, Video } from "lucide-react";
import { PageBody, PageHeader } from "../components/shell/PageHeader";
import { Tabs, type TabItem } from "../components/ui/Tabs";
import { useTabParam } from "../hooks/useTabParam";
import FindPatientsPane from "./ops/FindPatientsPane";
import SepsisPane from "./ops/SepsisPane";
import HistoryPane from "./ops/HistoryPane";
import PhoneTriagePane from "./ops/PhoneTriagePane";
import OutsideRecordsPane from "./ops/OutsideRecordsPane";
import VideoVisitPane from "./ops/VideoVisitPane";
import Hl7Pane from "./ops/Hl7Pane";
import SocialNeedsPane from "./ops/SocialNeedsPane";
import CareGapsPane from "./ops/CareGapsPane";
import MissedVisitsPane from "./ops/MissedVisitsPane";
import TeamPane from "./ops/TeamPane";
import { useSession } from "../hooks/useSession";

const PANES = {
  find: FindPatientsPane,
  caregaps: CareGapsPane,
  needs: SocialNeedsPane,
  missed: MissedVisitsPane,
  phone: PhoneTriagePane,
  video: VideoVisitPane,
  sepsis: SepsisPane,
  history: HistoryPane,
  records: OutsideRecordsPane,
  hl7: Hl7Pane,
  team: TeamPane,
};
type Tab = keyof typeof PANES;

const TABS: TabItem<Tab>[] = [
  { key: "find", label: "Find patients", icon: Users },
  { key: "caregaps", label: "Care gaps", icon: ClipboardList },
  { key: "needs", label: "Social needs", icon: HeartHandshake },
  { key: "missed", label: "Missed visits", icon: CalendarClock },
  { key: "phone", label: "Phone triage", icon: Phone },
  { key: "video", label: "Video visits", icon: Video },
  { key: "sepsis", label: "Sepsis hour", icon: Timer },
  { key: "history", label: "Visit history", icon: History },
  { key: "records", label: "Outside records", icon: Globe },
  { key: "hl7", label: "HL7 messages", icon: FileText },
];
const ADMIN_TABS: TabItem<Tab>[] = [...TABS, { key: "team", label: "Your team", icon: UserCog }];
// The server decides who is an admin. This only hides a tab that would refuse everyone else.
const ADMIN_ROLES = ["admin", "chief"];

export default function ClinicianOps() {
  const { hospitalId = "demo" } = useParams();
  const tabs = ADMIN_ROLES.includes(useSession()?.role ?? "") ? ADMIN_TABS : TABS;
  const [tab, setTab] = useTabParam(tabs, "find");
  const Pane = PANES[tab];
  return (
    <div className="glow min-h-full">
      <PageHeader title="Operations" description="Follow-up and records for all of your patients, not only the ones here now.">
        <Tabs id="ops" label="Operations" items={tabs} value={tab} onChange={setTab} />
      </PageHeader>
      <PageBody>
        <div key={tab} role="tabpanel" id={`ops-panel-${tab}`} aria-labelledby={`ops-tab-${tab}`} className="animate-rise">
          <Pane hospitalId={hospitalId} />
        </div>
      </PageBody>
    </div>
  );
}
