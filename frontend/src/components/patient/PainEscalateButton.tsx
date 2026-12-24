import { useEffect, useState } from "react";
import { AlertCircle, Check } from "lucide-react";
import { postPainFlag } from "../../lib/api";
import type { PatientWords } from "../../lib/patient-words";

const QUIET_FOR = 30_000;

export function PainEscalateButton({ hospitalId, patientId, words }: { hospitalId: string; patientId: string; words: PatientWords }) {
  const [state, setState] = useState<"ready" | "sending" | "sent" | "failed">("ready");

  useEffect(() => {
    if (state !== "sent") return;
    const timer = window.setTimeout(() => setState("ready"), QUIET_FOR);
    return () => window.clearTimeout(timer);
  }, [state]);

  async function send() {
    setState("sending");
    try {
      await postPainFlag(hospitalId, patientId);
      setState("sent");
    } catch {
      setState("failed");
    }
  }

  const sent = state === "sent";
  return (
    <div>
      <button
        type="button"
        disabled={sent || state === "sending"}
        onClick={send}
        className={`btn h-auto min-h-14 w-full whitespace-normal py-3 text-[17px] ${sent ? "bg-primary-fixed text-primary-container" : "btn-danger"} disabled:opacity-100`}
      >
        {sent ? <Check size={19} className="shrink-0" aria-hidden /> : <AlertCircle size={19} className="shrink-0" aria-hidden />}
        <span aria-live="polite">{sent ? words.pain_sent : words.pain}</span>
      </button>
      {state === "failed" && (
        <p role="alert" className="mt-2 rounded-lg bg-error-container p-4 text-[17px] leading-relaxed text-error">
          {words.pain_failed}
        </p>
      )}
    </div>
  );
}
