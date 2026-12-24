import { useState } from "react";
import { cancelBooking, findBooking, type Booking } from "../../lib/api-booking";
import { useRequest } from "../../hooks/useRequest";
import { CtaButton } from "../ui/Button";
import { ErrorNote } from "../ui/kit";

/** Look up a visit by its code, and cancel it if plans changed. */
export function FindBooking({ hospitalId, onCancelled }: { hospitalId: string; onCancelled: () => void }) {
  const [code, setCode] = useState("");
  const [sure, setSure] = useState(false);
  const [gone, setGone] = useState<Booking | null>(null);
  const find = useRequest(findBooking, "We couldn't look that up. Check the code and try again.");
  const cancel = useRequest(async (id: string, c: string) => (await cancelBooking(id, c), true), "We couldn't cancel that visit. Please call the clinic.");
  const visit = find.data;
  const clean = code.trim().toUpperCase();

  if (gone)
    return (
      <div role="status" className="panel animate-rise p-5">
        <h2 className="text-[22px] font-medium tracking-editorial">Your visit is cancelled</h2>
        <p className="mt-1 text-[17px] leading-relaxed">{gone.slot_label} is open for someone else now. You can book a new time any time.</p>
      </div>
    );

  return (
    <form
      className="panel flex animate-rise flex-col gap-3 p-5"
      onSubmit={(e) => {
        e.preventDefault();
        setSure(false);
        if (clean) void find.run(hospitalId, clean);
      }}
    >
      <label htmlFor="booking-code" className="text-[17px] font-medium">
        Your 6-letter code
      </label>
      <div className="flex gap-2">
        <input
          id="booking-code"
          value={code}
          onChange={(e) => {
            setCode(e.target.value);
            find.clear();
          }}
          maxLength={12}
          autoComplete="off"
          autoCapitalize="characters"
          className="field field-lg min-w-0 flex-1 uppercase tabular-nums"
        />
        <button type="submit" disabled={clean.length < 6 || find.busy} className="btn btn-primary btn-lg">
          Find it
        </button>
      </div>
      {find.error && <ErrorNote onDismiss={() => find.setError(null)}>{find.error}</ErrorNote>}
      {visit && (
        <div role="status" className="well p-4">
          <p className="text-[19px] font-medium">{visit.slot_label}</p>
          <p className="text-[15px] text-text-muted">
            {visit.patient_name}
            {visit.reason_short && `, ${visit.reason_short}`}
          </p>
          {visit.status !== "booked" ? (
            <p className="mt-2 text-[15px]">This visit is already cancelled.</p>
          ) : sure ? (
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <CtaButton
                type="button"
                loading={cancel.busy}
                onClick={async () => {
                  if (await cancel.run(hospitalId, clean)) {
                    setGone(visit);
                    onCancelled();
                  }
                }}
              >
                Yes, cancel it
              </CtaButton>
              <button type="button" onClick={() => setSure(false)} className="btn btn-quiet">
                Keep it
              </button>
            </div>
          ) : (
            <button type="button" onClick={() => setSure(true)} className="btn btn-secondary mt-3">
              Cancel this visit
            </button>
          )}
        </div>
      )}
      {cancel.error && <ErrorNote onDismiss={() => cancel.setError(null)}>{cancel.error}</ErrorNote>}
    </form>
  );
}
