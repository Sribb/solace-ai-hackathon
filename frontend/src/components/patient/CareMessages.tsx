import { useCallback, useEffect, useState } from "react";
import { Check, Send } from "lucide-react";
import { confirmMyMessage, getMyMessages, sendMyMessage, type PatientMessage } from "../../lib/api-messages";
import { when } from "../../lib/format";
import { useRequest } from "../../hooks/useRequest";
import type { PatientWords } from "../../lib/patient-words";
import { ErrorNote } from "../ui/kit";

const CHECK_EVERY = 15_000;

/** The patient's side of the conversation with their care team. */
export function CareMessages({ hospitalId, patientId, words }: { hospitalId: string; patientId: string; words: PatientWords }) {
  const [messages, setMessages] = useState<PatientMessage[]>([]);
  const [text, setText] = useState("");
  const [urgent, setUrgent] = useState(false);
  const send = useRequest(sendMyMessage);
  const confirm = useRequest(async (id: string) => (await confirmMyMessage(hospitalId, patientId, id), true));

  const load = useCallback(async () => {
    try {
      setMessages(await getMyMessages(hospitalId, patientId));
    } catch {
      // The next check tries again. What's already on screen stays.
    }
  }, [hospitalId, patientId]);
  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), CHECK_EVERY);
    return () => window.clearInterval(timer);
  }, [load]);

  const go = async () => {
    const body = text.trim();
    if (!body) return;
    const sent = await send.run(hospitalId, patientId, body);
    if (!sent) return;
    // Keep anything they typed while this one was on its way.
    setText((now) => (now.trim() === body ? "" : now));
    setUrgent(sent.urgent);
    await load();
  };

  return (
    <section className="panel p-5">
      <h2 className="text-[19px] font-medium">{words.msg_title}</h2>
      {messages.length > 0 && (
        <ul className="mt-3 flex flex-col gap-2.5" aria-live="polite">
          {messages.map((m) => (
            <li key={m.id} className={`max-w-[88%] rounded-xl px-4 py-2.5 ${m.from_patient ? "self-end bg-primary-fixed" : "self-start bg-surface-high"}`}>
              <p className="whitespace-pre-wrap break-words text-[17px] leading-relaxed">{m.body}</p>
              <p className="mt-0.5 text-[13px] text-text-muted">
                {m.from_patient ? words.you : m.automatic ? words.automatic : words.team}, {when(m.sent_at)}
              </p>
              {m.needs_ok && (
                <button
                  type="button"
                  disabled={confirm.busy}
                  onClick={async () => {
                    if (await confirm.run(m.id)) await load();
                  }}
                  className="btn btn-primary btn-sm mb-1 mt-2"
                >
                  <Check size={15} aria-hidden />
                  {words.read_it}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {urgent && (
        <p role="alert" className="mt-3 rounded-lg bg-error-container p-4 text-[17px] leading-relaxed text-error">
          {words.serious}
        </p>
      )}
      <form
        className="mt-3 flex flex-col gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void go();
        }}
      >
        <label htmlFor="care-message" className="text-[15px] text-text-muted">
          {words.msg_hint}
        </label>
        <textarea id="care-message" value={text} onChange={(e) => setText(e.target.value)} rows={3} maxLength={2000} className="field w-full text-[17px]" />
        <button type="submit" disabled={send.busy || !text.trim()} className="btn btn-primary btn-lg self-start">
          <Send size={16} aria-hidden />
          {words.send}
        </button>
      </form>
      {(send.error || confirm.error) && (
        <div className="mt-3">
          <ErrorNote
            onDismiss={() => {
              send.setError(null);
              confirm.setError(null);
            }}
          >
            {words.msg_failed}
          </ErrorNote>
        </div>
      )}
    </section>
  );
}
