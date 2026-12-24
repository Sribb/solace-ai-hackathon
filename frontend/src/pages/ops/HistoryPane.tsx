import { useState } from "react";
import { History, Users } from "lucide-react";
import { joinVisits, readRounds } from "../../lib/api-ops";
import { plain } from "../../lib/format";
import { useRequest } from "../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../../components/ui/kit";
import { AreaField, RowsEditor, makeRow } from "../../components/ui/forms";
import { List, Pill, toneOf } from "../../components/ui/outcome";

export default function HistoryPane({ hospitalId }: { hospitalId: string }) {
  return (
    <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
      <Visits hospitalId={hospitalId} />
      <RoundsNotes hospitalId={hospitalId} />
    </div>
  );
}

function Visits({ hospitalId }: { hospitalId: string }) {
  const [rows, setRows] = useState(() => [makeRow(), makeRow()]);
  const { data, busy, error, setError, run } = useRequest(joinVisits, "We couldn't put those visits together.");
  const join = () => {
    const notes = rows
      .filter((r) => r.note?.trim())
      .map((r) => ({ date: r.date ?? "", chief_complaint: r.reason?.trim() ?? "", note_text: r.note.trim() }));
    if (!notes.length) return setError("Add at least one visit with a note.");
    void run(hospitalId, notes);
  };
  return (
    <Panel title="Put visits in order">
      <p className="mb-4 text-[15px] leading-relaxed text-text-muted">Visits for the same reason are grouped, oldest first, in the words of the notes.</p>
      <RowsEditor
        label="Visits"
        rows={rows}
        onChange={setRows}
        addLabel="Add a visit"
        max={20}
        columns={[
          { key: "date", label: "Date", type: "date", grow: 1.1 },
          { key: "reason", label: "Reason", placeholder: "Knee pain" },
          { key: "note", label: "Note", grow: 2 },
        ]}
      />
      <ActionButton onClick={join} busy={busy} icon={History} className="mt-4">
        Put in order
      </ActionButton>
      {error && (
        <div className="mt-4">
          <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>
        </div>
      )}
      {data?.available && (
        <div role="status" className="mt-5 animate-rise space-y-4 border-t border-line pt-5">
          <p className="text-[15px] leading-relaxed">{data.narrative_summary}</p>
          {data.threads.map((t) => (
            <div key={t.thread_id}>
              <div className="flex items-center gap-2">
                <h3 className="text-[15px] font-medium">{t.chief_complaint}</h3>
                {t.trajectory && t.trajectory !== "unclear" && (
                  <Pill tone={t.trajectory === "worsening" ? "bad" : t.trajectory === "stable" ? "calm" : "good"}>{plain(t.trajectory)}</Pill>
                )}
              </div>
              <p className="mt-1 whitespace-pre-wrap text-[15px] leading-relaxed text-text-muted">{t.summary}</p>
            </div>
          ))}
        </div>
      )}
    </Panel>
  );
}

const text = (x: string | { decision?: string; action?: string }) => (typeof x === "string" ? x : x.decision ?? x.action ?? "");

function RoundsNotes({ hospitalId }: { hospitalId: string }) {
  const [words, setWords] = useState("");
  const { data, busy, error, setError, run } = useRequest(readRounds, "We couldn't read that.");
  const read = () => (words.trim() ? void run(hospitalId, words.trim()) : setError("Paste or type what was said first."));
  return (
    <Panel title="Turn rounds into a to-do list">
      <AreaField
        label="What was said"
        value={words}
        onChange={setWords}
        rows={7}
        maxLength={20000}
        placeholder={"Attending: Bed 4 is better today.\nNurse: Repeat the potassium at noon."}
        hint="One line per person, starting with who spoke."
      />
      <ActionButton onClick={read} busy={busy} icon={Users} className="mt-4">
        Make the list
      </ActionButton>
      {error && (
        <div className="mt-4">
          <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>
        </div>
      )}
      {data?.available && (
        <div role="status" className="mt-5 animate-rise space-y-5 border-t border-line pt-5">
          {data.patients.length === 0 && <p className="text-[15px] text-text-muted">No patients were named, so there's nothing to list.</p>}
          {data.patients.map((p, i) => (
            <div key={i}>
              <h3 className="text-[15px] font-medium">{p.patient_label}</h3>
              {p.ipass?.patient_summary && <p className="mt-1 text-[15px] leading-relaxed text-text-muted">{p.ipass.patient_summary}</p>}
              {p.team_decisions.length > 0 && (
                <div className="mt-2 text-[15px]">
                  <List items={p.team_decisions.map(text)} />
                </div>
              )}
              {p.action_items.map((a, j) => (
                <p key={j} className="mt-2 flex flex-wrap items-center gap-2 text-[15px]">
                  <Pill tone={toneOf("soon")}>To do</Pill>
                  <span>
                    {a.action}
                    {(a.owner || a.by_when) && <span className="text-text-muted"> ({[a.owner, a.by_when].filter(Boolean).join(", ")})</span>}
                  </span>
                </p>
              ))}
            </div>
          ))}
          {data.team_followups.length > 0 && (
            <div className="text-[15px]">
              <h3 className="mb-1 font-medium">For the whole team</h3>
              <List items={data.team_followups.map(text)} />
            </div>
          )}
        </div>
      )}
    </Panel>
  );
}
