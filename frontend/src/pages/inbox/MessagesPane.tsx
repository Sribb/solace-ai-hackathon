import { useCallback, useEffect, useRef, useState } from "react";
import { MessageCircle, PenLine, Send } from "lucide-react";
import { getThread, listThreads, replyToMessage, sendMessage, type Thread, type ThreadMessage } from "../../lib/api-messages";
import { errorText } from "../../lib/errors";
import { shareThreads } from "../../hooks/useInboxCount";
import { when } from "../../lib/format";
import { ActionButton, EmptyState, ErrorNote, Panel } from "../../components/ui/kit";
import { AreaField } from "../../components/ui/forms";
import { Pill } from "../../components/ui/outcome";
import { PatientPicker } from "../../components/clinician/PatientPicker";

const REFRESH_MS = 20_000;

export default function MessagesPane({ hospitalId }: { hospitalId: string }) {
  const [threads, setThreads] = useState<Thread[] | null>(null);
  const [active, setActive] = useState<string | null>(null);
  const [messages, setMessages] = useState<ThreadMessage[]>([]);
  const [reply, setReply] = useState("");
  const [writing, setWriting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const activeRef = useRef<string | null>(null);
  activeRef.current = active;

  const refresh = useCallback(async () => {
    try {
      const all = await listThreads(hospitalId);
      setThreads(all);
      shareThreads(all);
      const open = activeRef.current;
      if (open) {
        const latest = await getThread(hospitalId, open);
        if (activeRef.current === open) setMessages(latest);
      }
    } catch (e) {
      setError(errorText(e, "We couldn't load your messages."));
    }
  }, [hospitalId]);

  useEffect(() => {
    void refresh();
    const t = window.setInterval(() => !document.hidden && void refresh(), REFRESH_MS);
    return () => window.clearInterval(t);
  }, [refresh]);

  const open = async (key: string) => {
    setActive(key);
    setWriting(false);
    setMessages([]);
    setReply("");
    setError(null);
    try {
      const latest = await getThread(hospitalId, key);
      if (activeRef.current !== key) return;
      setMessages(latest);
      setThreads((all) => all?.map((t) => (t.thread_key === key ? { ...t, unread_count: 0 } : t)) ?? all);
    } catch (e) {
      setError(errorText(e, "We couldn't open that conversation."));
    }
  };

  const thread = threads?.find((t) => t.thread_key === active);
  const last = messages.filter((m) => !m.automatic).pop();
  const waiting = last?.direction === "inbound" ? last : null;
  const draft = waiting?.ai_draft?.trim() || "";

  const send = async () => {
    const body = reply.trim();
    if (!body || !thread) return;
    setBusy(true);
    setError(null);
    try {
      if (waiting) await replyToMessage(hospitalId, waiting.id, body, body === draft);
      else await sendMessage(hospitalId, thread.patient_id, body);
      setReply("");
      await refresh();
    } catch (e) {
      setError(errorText(e, "Your message wasn't sent. Please try again."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      {error && <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[320px_minmax(0,1fr)]">
        <Panel className="self-start">
          <div className="mb-3 flex items-center justify-between gap-3">
            <h2 className="text-[17px] font-medium tracking-editorial">Conversations</h2>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => {
                setWriting(true);
                setActive(null);
              }}
            >
              <PenLine size={14} aria-hidden />
              New message
            </button>
          </div>
          {threads === null && !error && <p className="text-[15px] text-text-muted">Loading messages</p>}
          {threads?.length === 0 && (
            <p className="text-[15px] leading-relaxed text-text-muted">
              No messages yet. Patients can write to you from their result page, and it shows up here.
            </p>
          )}
          <ul className="-mx-2 space-y-0.5">
            {threads?.map((t) => (
              <li key={t.thread_key}>
                <button
                  type="button"
                  onClick={() => void open(t.thread_key)}
                  aria-current={t.thread_key === active || undefined}
                  className={`w-full rounded-lg px-3 py-2.5 text-left transition-colors ${
                    t.thread_key === active ? "bg-primary-fixed" : "hover:bg-surface-low"
                  }`}
                >
                  <span className="flex items-center justify-between gap-2">
                    <span className={`truncate text-[15px] ${t.unread_count ? "font-semibold" : "font-medium"}`}>{t.patient_name || "Patient"}</span>
                    <span className="shrink-0 text-[13px] text-text-muted">{when(t.last_message_at)}</span>
                  </span>
                  <span className="mt-0.5 block truncate text-sm text-text-muted">{t.last_message}</span>
                  {(t.urgent || t.awaiting_reply) && (
                    <span className="mt-1.5 flex gap-1.5">
                      {t.urgent && <Pill tone="bad">Urgent</Pill>}
                      {t.awaiting_reply && <Pill tone="watch">Needs a reply</Pill>}
                    </span>
                  )}
                </button>
              </li>
            ))}
          </ul>
        </Panel>

        {writing ? (
          <NewMessage
            hospitalId={hospitalId}
            onSent={async (key) => {
              await refresh();
              await open(key);
            }}
          />
        ) : thread ? (
          <Panel title={thread.patient_name || "Patient"}>
            <ol className="max-h-[460px] space-y-3 overflow-y-auto pr-1" aria-label="Messages">
              {messages.map((m) => {
                const mine = m.direction === "outbound";
                return (
                  <li key={m.id} className={`flex flex-col ${mine ? "items-end" : "items-start"}`}>
                    <p
                      className={`max-w-[85%] whitespace-pre-wrap break-words rounded-xl px-4 py-2.5 text-[15px] leading-relaxed ${
                        mine ? "bg-primary text-white" : "bg-surface-low"
                      }`}
                    >
                      {m.body}
                    </p>
                    <span className="mt-1 text-[13px] text-text-muted">
                      {mine ? m.sender_name || "Care team" : thread.patient_name || "Patient"}, {when(m.created_at)}
                    </span>
                  </li>
                );
              })}
            </ol>
            {!!waiting?.ai_draft_red_flags?.length && (
              <p role="alert" className="mt-4 rounded-lg bg-error-container px-4 py-3 text-[15px] text-error">
                This message has danger signs: {waiting.ai_draft_red_flags.join(", ")}. Call the patient instead of writing back.
              </p>
            )}
            {draft && reply.trim() !== draft && (
              <div className="well mt-4 p-4">
                <div className="flex items-center justify-between gap-3">
                  <span className="label">Suggested reply</span>
                  <button type="button" className="btn btn-secondary btn-sm" onClick={() => setReply(draft)}>
                    Use this reply
                  </button>
                </div>
                <p className="mt-2 whitespace-pre-wrap text-[15px] leading-relaxed">{draft}</p>
              </div>
            )}
            <div className="mt-4 space-y-3">
              <AreaField label="Your message" value={reply} onChange={setReply} rows={4} maxLength={4000} />
              <ActionButton onClick={send} busy={busy} icon={Send}>
                Send to patient
              </ActionButton>
            </div>
          </Panel>
        ) : (
          <EmptyState icon={MessageCircle} title="Pick a conversation">
            Open one on the left to read it and write back. Nothing is sent until you press Send.
          </EmptyState>
        )}
      </div>
    </div>
  );
}

function NewMessage({ hospitalId, onSent }: { hospitalId: string; onSent: (threadKey: string) => Promise<void> }) {
  const [patientId, setPatientId] = useState("");
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const send = async () => {
    if (!patientId || !body.trim()) {
      setError(patientId ? "Write a message first." : "Choose a patient first.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const { thread_key } = await sendMessage(hospitalId, patientId, body.trim());
      await onSent(thread_key);
    } catch (e) {
      setError(errorText(e, "Your message wasn't sent. Please try again."));
      setBusy(false);
    }
  };
  return (
    <Panel title="New message">
      <div className="space-y-3">
        <PatientPicker hospitalId={hospitalId} value={patientId} onChange={setPatientId} label="To" />
        <AreaField label="Message" value={body} onChange={setBody} rows={5} maxLength={4000} hint="They read it on the page they got after check-in." />
        {error && <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>}
        <ActionButton onClick={send} busy={busy} icon={Send}>
          Send to patient
        </ActionButton>
      </div>
    </Panel>
  );
}
