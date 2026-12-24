import { useState } from "react";
import { Link2 } from "lucide-react";
import { claimHeld, dropHeld, heldFor } from "../../lib/ehr";
import { errorText } from "../../lib/errors";
import { ActionButton, ErrorNote } from "../ui/kit";

/**
 * Shown after someone signs in at their hospital first and to Solace second. It asks, because
 * on a shared computer those can be two different people.
 */
export function FinishLink({ hospitalId, name }: { hospitalId: string; name: string }) {
  const [held, setHeld] = useState(() => heldFor(hospitalId));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (error) {
    return (
      <div className="p-4 pb-0">
        <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>
      </div>
    );
  }
  if (!held) return null;

  const claim = async () => {
    setBusy(true);
    try {
      await claimHeld(held);
    } catch (e) {
      setError(errorText(e, "We couldn't connect your hospital account. You can try again from Clinical tools, Record system."));
    }
    setHeld(null);
  };
  return (
    <div role="region" aria-label="Connect your hospital account" className="m-4 mb-0 flex flex-wrap items-center gap-x-4 gap-y-3 rounded-xl bg-primary-fixed p-4 text-primary-container">
      <Link2 size={20} className="shrink-0" aria-hidden />
      <p className="min-w-0 flex-1 basis-72 text-[15px] leading-snug">
        <span className="font-medium">
          Are you {held.who} at {held.place}?
        </span>{" "}
        If so, we'll connect that account to {name}, and you can sign in with it next time.
      </p>
      <div className="flex gap-2">
        <ActionButton onClick={() => void claim()} busy={busy}>
          Yes, connect it
        </ActionButton>
        <ActionButton
          variant="dark"
          onClick={() => {
            dropHeld();
            setHeld(null);
          }}
        >
          No
        </ActionButton>
      </div>
    </div>
  );
}
