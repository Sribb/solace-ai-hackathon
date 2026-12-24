import { useCallback, useEffect, useState } from "react";
import { FlaskConical, Send } from "lucide-react";
import {
  advanceResult,
  detectAbnormal,
  draftResultMessage,
  listTracked,
  trackResult,
  type AbnormalResult,
  type LabResult,
  type ResultState,
  type ResultSummary,
  type TrackedResult,
} from "../../lib/api-results";
import { errorText } from "../../lib/errors";
import { num, when } from "../../lib/format";
import { useRequest } from "../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../ui/kit";
import { AreaField, RowsEditor, makeRow, type Row } from "../ui/forms";
import { Pill, type Tone } from "../ui/outcome";
import { PatientPicker } from "./PatientPicker";

const STEP: Record<ResultState, [string, Tone]> = {
  outstanding: ["Patient not told", "bad"],
  communicated: ["Patient told, not read yet", "watch"],
  acknowledged: ["Patient has read it", "good"],
  dismissed: ["Closed by the team", "calm"],
};

const nameOf = (r: LabResult) => [r.name, r.value, r.unit].filter((x) => x !== "" && x != null).join(" ");

/**
 * Enter results, see which ones are abnormal, and follow each to the end. Saved on the
 * server, so the list is the same in the chart, in the Inbox and for everybody.
 */
export function ResultTracker({ hospitalId, patientId, seed }: { hospitalId: string; patientId?: string; seed?: string[] }) {
  const [chosen, setChosen] = useState("");
  const who = patientId ?? chosen;
  const [rows, setRows] = useState<Row[]>(() => [makeRow()]);
  const [tracked, setTracked] = useState<TrackedResult[] | null>(null);
  const [summary, setSummary] = useState<ResultSummary | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const [showClosed, setShowClosed] = useState(false);
  const check = useRequest(detectAbnormal, "We couldn't check those results.");
  const [following, setFollowing] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const { results, summary } = await listTracked(hospitalId, patientId);
      setTracked(results);
      setSummary(summary);
      setListError(null);
    } catch (e) {
      setListError(errorText(e, "We couldn't load the results being followed."));
    }
  }, [hospitalId, patientId]);
  useEffect(() => void refresh(), [refresh]);

  // Labs already ordered for this patient become empty rows, ready for their values.
  const seedKey = seed?.join("|") ?? "";
  useEffect(() => {
    if (seedKey) setRows(seedKey.split("|").slice(0, 12).map((name) => makeRow({ name })));
  }, [seedKey]);

  const runCheck = () => {
    const results: LabResult[] = rows
      .filter((r) => r.name?.trim() && r.value?.trim())
      .map((r) => ({ name: r.name.trim(), value: num(r.value) ?? r.value.trim(), unit: r.unit?.trim() || undefined, ref_range: r.range?.trim() || undefined }));
    if (!results.length) return check.setError("Enter at least one test and its result.");
    void check.run(hospitalId, results);
  };

  const follow = async (found: AbnormalResult[]) => {
    if (!who) return check.setError("Choose the patient these results belong to.");
    setFollowing(true);
    try {
      for (const r of found) await trackResult(hospitalId, who, r);
      check.clear();
      setRows([makeRow()]);
      await refresh();
    } catch (e) {
      check.setError(errorText(e, "We couldn't save those. Please try again."));
    } finally {
      setFollowing(false);
    }
  };

  const abnormal = check.data?.abnormal_results ?? [];
  const open = tracked?.filter((r) => r.open) ?? [];
  const closed = tracked?.filter((r) => !r.open) ?? [];

  return (
    <div className="space-y-4">
      <Panel title="Check new results">
        {!patientId && (
          <div className="mb-4 max-w-md">
            <PatientPicker hospitalId={hospitalId} value={chosen} onChange={setChosen} />
          </div>
        )}
        <RowsEditor
          label="Results"
          rows={rows}
          onChange={setRows}
          addLabel="Add a result"
          max={30}
          columns={[
            { key: "name", label: "Test", placeholder: "Potassium", grow: 2 },
            { key: "value", label: "Result", placeholder: "6.1" },
            { key: "unit", label: "Unit", placeholder: "mmol/L" },
            { key: "range", label: "Lab's normal range", placeholder: "3.5 to 5.1", grow: 1.3 },
          ]}
        />
        <ActionButton onClick={runCheck} busy={check.busy} icon={FlaskConical} className="mt-4">
          Check these
        </ActionButton>
        {check.error && (
          <div className="mt-4">
            <ErrorNote onDismiss={() => check.setError(null)}>{check.error}</ErrorNote>
          </div>
        )}
        {check.data && abnormal.length === 0 && (
          <p role="status" className="mt-4 text-[15px] font-medium text-success">
            {check.data.checked === 1 ? "That result is" : `All ${check.data.checked} results are`} in the normal range.
          </p>
        )}
        {abnormal.length > 0 && (
          <div role="status" className="mt-5 animate-rise border-t border-line pt-5">
            <h3 className="text-[17px] font-medium tracking-editorial">
              {abnormal.length} of {check.data?.checked} {abnormal.length === 1 ? "needs" : "need"} attention
            </h3>
            <ul className="mt-3 space-y-2.5">
              {abnormal.map((r, i) => (
                <li key={i} className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[15px]">
                  <span className="font-medium">{nameOf(r)}</span>
                  <Pill tone={r.severity === "critical" ? "bad" : "watch"}>{r.severity === "critical" ? "Critical" : "Abnormal"}</Pill>
                  <span className="text-text-muted">{r.reason}</span>
                </li>
              ))}
            </ul>
            <ActionButton onClick={() => void follow(abnormal)} busy={following} className="mt-4">
              Follow {abnormal.length === 1 ? "this result" : "these results"}
            </ActionButton>
          </div>
        )}
      </Panel>

      {listError && <ErrorNote>{listError}</ErrorNote>}
      {tracked && (
        <Panel title={open.length ? `${open.length} still open` : "Nothing is waiting"}>
          {open.length === 0 && <p className="text-[15px] text-text-muted">Every abnormal result has been closed out.</p>}
          {summary && (summary.critical_open > 0 || summary.overdue > 0) && (
            <p className="mb-4 text-[15px] text-error">
              {[summary.critical_open && `${summary.critical_open} critical`, summary.overdue && `${summary.overdue} overdue`].filter(Boolean).join(", ")}
            </p>
          )}
          <ul className="space-y-3">
            {open.map((r) => (
              <Followed key={r.closure_id} hospitalId={hospitalId} record={r} showName={!patientId} onMoved={refresh} />
            ))}
          </ul>
          {closed.length > 0 && (
            <div className="mt-5 border-t border-line pt-4">
              <button type="button" onClick={() => setShowClosed(!showClosed)} aria-expanded={showClosed} className="btn btn-quiet btn-sm -ml-3">
                {showClosed ? "Hide" : "Show"} {closed.length} closed
              </button>
              {showClosed && (
                <ul className="mt-2 space-y-2">
                  {closed.map((r) => (
                    <li key={r.closure_id} className="flex flex-wrap items-center gap-2.5 text-[15px]">
                      <span>
                        {!patientId && `${r.patient_name}: `}
                        {nameOf(r.result)}
                      </span>
                      <Pill tone={STEP[r.state][1]}>{STEP[r.state][0]}</Pill>
                      <span className="text-sm text-text-muted">{when(r.updated_at)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </Panel>
      )}
    </div>
  );
}

function Followed({ hospitalId, record, showName, onMoved }: { hospitalId: string; record: TrackedResult; showName: boolean; onMoved: () => Promise<void> }) {
  const [mode, setMode] = useState<"idle" | "tell" | "close">("idle");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [label, tone] = STEP[record.state];

  const startTelling = async () => {
    setMode("tell");
    setText("");
    setBusy(true);
    setError(null);
    try {
      setText(await draftResultMessage(hospitalId, record.result, "en"));
    } catch {
      // No draft is fine. The box is there to write in.
    } finally {
      setBusy(false);
    }
  };
  const move = async (to: ResultState) => {
    if (!text.trim()) return setError(to === "communicated" ? "Write the message first." : "Say why, so the next person knows.");
    setBusy(true);
    setError(null);
    try {
      await advanceResult(hospitalId, record.closure_id, to === "communicated" ? { to_state: to, patient_message: text.trim() } : { to_state: to, note: text.trim() });
      await onMoved();
    } catch (e) {
      setError(errorText(e, "That wasn't saved. Please try again."));
      setBusy(false);
      return;
    }
    setBusy(false);
    setMode("idle");
  };

  return (
    <li className="well p-4">
      <div className="flex flex-wrap items-center gap-2.5">
        <h3 className="text-[15px] font-medium">
          {showName && `${record.patient_name || "Patient"}: `}
          {nameOf(record.result)}
        </h3>
        {record.result.severity === "critical" && <Pill tone="bad">Critical</Pill>}
        <Pill tone={tone}>{label}</Pill>
        {record.overdue && <Pill tone="bad">Overdue</Pill>}
      </div>
      <p className="mt-1 text-sm leading-relaxed text-text-muted">
        {record.result.reason} Found {when(record.created_at)}.
      </p>
      {record.state === "communicated" && record.patient_message && <p className="mt-2 whitespace-pre-wrap text-[15px] leading-relaxed">Sent: {record.patient_message}</p>}
      {mode === "idle" ? (
        <div className="mt-3 flex flex-wrap gap-2">
          {record.state === "outstanding" && (
            <button type="button" className="btn btn-primary btn-sm" onClick={() => void startTelling()}>
              Tell the patient
            </button>
          )}
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => {
              setMode("close");
              setText("");
              setError(null);
            }}
          >
            Close it
          </button>
        </div>
      ) : (
        <div className="mt-3 space-y-3">
          <AreaField
            label={mode === "tell" ? (busy && !text ? "Writing a first draft" : "Message to the patient") : "Why is it closed?"}
            value={text}
            onChange={setText}
            rows={mode === "tell" ? 5 : 2}
            maxLength={mode === "tell" ? 4000 : 1000}
            placeholder={mode === "tell" ? undefined : "Reached the patient by phone."}
          />
          {error && <ErrorNote>{error}</ErrorNote>}
          <div className="flex flex-wrap gap-2">
            <ActionButton onClick={() => void move(mode === "tell" ? "communicated" : "dismissed")} busy={busy} icon={mode === "tell" ? Send : undefined}>
              {mode === "tell" ? "Send to patient" : "Close it"}
            </ActionButton>
            <ActionButton variant="dark" onClick={() => setMode("idle")}>
              Cancel
            </ActionButton>
          </div>
        </div>
      )}
    </li>
  );
}
