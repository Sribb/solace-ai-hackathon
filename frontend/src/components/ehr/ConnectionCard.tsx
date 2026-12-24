import { useState } from "react";
import { Link } from "react-router-dom";
import { Hospital, Unplug } from "lucide-react";
import { disconnect, type MyConnection } from "../../lib/ehr";
import { errorText } from "../../lib/errors";
import { ActionButton, ErrorNote } from "../ui/kit";
import { Facts } from "../ui/outcome";
import { VendorMark } from "./VendorMark";

export const connectPath = (hospitalId: string, back: string) => `/${hospitalId}/ehr?back=${encodeURIComponent(back)}`;

/** Whether this clinician is connected to their hospital's records, and the way to change it. */
export function ConnectionCard({ hospitalId, connection, back, onChange }: { hospitalId: string; connection: MyConnection; back: string; onChange: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!("place" in connection) || !connection.connected) {
    return (
      <section className="panel flex flex-wrap items-center gap-x-6 gap-y-4 p-5">
        <Hospital size={26} strokeWidth={1.5} className="shrink-0 text-primary" aria-hidden />
        <div className="min-w-0 flex-1 basis-72">
          <h2 className="text-[17px] font-medium">
            {"place" in connection ? `Your sign-in to ${connection.place} has ended` : "Connect your hospital's records"}
          </h2>
          <p className="mt-0.5 text-[15px] leading-relaxed text-text-muted">
            {"place" in connection
              ? "Hospitals only keep these open for a while. Connect again to carry on."
              : "Sign in once with your hospital login to see past allergies, medicines and visits, and to save notes back."}
          </p>
        </div>
        <Link to={connectPath(hospitalId, back)} className="btn btn-primary">
          {"place" in connection ? "Connect again" : "Connect"}
        </Link>
      </section>
    );
  }

  const stop = async () => {
    setBusy(true);
    setError(null);
    try {
      await disconnect(hospitalId);
      onChange();
    } catch (e) {
      setError(errorText(e, "We couldn't disconnect. Try again in a moment."));
    }
    setBusy(false);
  };
  return (
    <section className="panel p-5">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
        <VendorMark vendor={connection.vendor} size={44} />
        <div className="min-w-0 flex-1 basis-56">
          <h2 className="text-[17px] font-medium">Connected to {connection.place}</h2>
          <p className="text-[15px] text-text-muted">{connection.test ? "A test system with made-up patients" : `Through ${connection.vendor.label}`}</p>
        </div>
        <ActionButton onClick={() => void stop()} busy={busy} variant="dark" icon={Unplug}>
          Disconnect
        </ActionButton>
      </div>
      <div className="mt-4 border-t border-line pt-4">
        <Facts
          items={[
            ["Signed in there as", connection.who],
            ["Solace can read", connection.reads.join(", ") || "Nothing"],
            ["Solace can add", connection.saves.join(", ") || connection.vendor.why_not || "Nothing. Your hospital hasn't allowed it."],
          ]}
        />
      </div>
      {error && (
        <div className="mt-4">
          <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>
        </div>
      )}
    </section>
  );
}
