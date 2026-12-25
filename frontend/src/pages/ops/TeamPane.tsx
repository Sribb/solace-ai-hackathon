import { TeamManager } from "../../components/clinician/TeamManager";
import { Panel } from "../../components/ui/kit";

export default function TeamPane({ hospitalId }: { hospitalId: string }) {
  return (
    <Panel className="max-w-2xl">
      <TeamManager hospitalId={hospitalId} />
    </Panel>
  );
}
