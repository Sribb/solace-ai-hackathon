import { useState } from "react";
import { Check, Loader2, MessageSquare } from "lucide-react";
import { sendCareInstructionsSelfServe } from "../../lib/api";
import type { PatientWords } from "../../lib/patient-words";

/** Lets the patient text the care instructions to their own phone. */
export function TextInstructions({ hospitalId, patientId, words }: { hospitalId: string; patientId: string; words: PatientWords }) {
  const [open, setOpen] = useState(false);
  const [phone, setPhone] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function send() {
    setBusy(true);
    setError(null);
    try {
      const r = await sendCareInstructionsSelfServe(hospitalId, patientId, phone);
      if (r.success) setDone(true);
      else setError(r.reason === "not_configured" ? words.text_off : words.msg_failed);
    } catch {
      setError(words.msg_failed);
    } finally {
      setBusy(false);
    }
  }

  if (!open) {
    return (
      <button type="button" onClick={() => setOpen(true)} className="btn btn-secondary btn-lg h-auto min-h-12 w-full whitespace-normal py-3">
        <MessageSquare size={15} className="shrink-0" aria-hidden /> {words.text_me}
      </button>
    );
  }
  if (done) {
    return (
      <div role="status" className="flex min-h-12 items-center justify-center gap-2 rounded-md bg-success-container px-4 py-3 text-[15px] font-medium text-success">
        <Check size={16} aria-hidden /> {words.text_sent}
      </div>
    );
  }
  return (
    <form
      className="panel flex flex-col gap-3 p-4"
      onSubmit={(e) => {
        e.preventDefault();
        void send();
      }}
    >
      <label htmlFor="sms-phone" className="text-[17px] font-medium">
        {words.text_where}
      </label>
      <div className="flex gap-2">
        <input
          id="sms-phone"
          type="tel"
          inputMode="tel"
          dir="ltr"
          autoComplete="tel"
          value={phone}
          onChange={(e) => setPhone(e.target.value)}
          placeholder="(512) 555-0177"
          className="field field-lg min-w-0 flex-1"
          autoFocus
        />
        <button type="submit" disabled={busy || phone.replace(/\D/g, "").length < 7} className="btn btn-primary btn-lg">
          {busy && <Loader2 size={15} className="animate-spin" aria-hidden />}
          {words.send}
        </button>
      </div>
      {error && (
        <div className="text-[15px] text-error" role="alert">
          {error}
        </div>
      )}
      <button type="button" onClick={() => setOpen(false)} className="self-start text-[15px] text-text-muted underline underline-offset-4">
        {words.cancel}
      </button>
    </form>
  );
}
