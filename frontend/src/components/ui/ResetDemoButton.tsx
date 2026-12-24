import { useState } from "react";
import { RotateCcw } from "lucide-react";
import { resetDemo } from "../../lib/api";
import { useRequest } from "../../hooks/useRequest";

/** Puts the demo hospital back to its sample patients. Asks first, on the page. */
export function ResetDemoButton({ hospitalId, onDone }: { hospitalId: string; onDone: () => void }) {
  const [sure, setSure] = useState(false);
  const reset = useRequest(async () => (await resetDemo(hospitalId), true), "The demo wasn't reset. Please try again.");

  if (!sure && !reset.busy) {
    return (
      <span className="flex flex-wrap items-center gap-2">
        {reset.error && (
          <span role="alert" className="text-[15px] text-error">
            {reset.error}
          </span>
        )}
        <button type="button" className="btn btn-quiet" onClick={() => setSure(true)}>
          <RotateCcw size={15} aria-hidden /> Reset demo
        </button>
      </span>
    );
  }
  return (
    <span className="flex flex-wrap items-center gap-2">
      <span className="text-[15px]">Remove walk-ins and clear notes?</span>
      <button
        type="button"
        className="btn btn-secondary"
        disabled={reset.busy}
        onClick={async () => {
          const done = await reset.run();
          setSure(false);
          if (done) onDone();
        }}
      >
        {reset.busy ? "Resetting" : "Yes, reset it"}
      </button>
      <button type="button" className="btn btn-quiet" disabled={reset.busy} onClick={() => setSure(false)}>
        Keep it
      </button>
    </span>
  );
}
