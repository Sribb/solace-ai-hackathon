import { useState } from "react";
import { usePatientWorkspace } from "../PatientWorkspaceContext";
import {
  copilotAsk,
  copilotSummary,
  copilotScan,
  copilotAutopopulate,
} from "../../../lib/api-copilot";
import type {
  CopilotScanItem,
  CopilotAutopopulate,
} from "../../../lib/api-copilot";
import { errorText } from "../../../lib/errors";

/**
 * CopilotTab — an in-app EHR Copilot. Crawls the chart via the agent backend
 * and supports four flows: ask (grounded Q&A), catch-me-up summary, a proactive
 * fixable-issue scan, and an EHR→chart autopopulation review.
 *
 * Read-only with respect to the chart — it proposes, the clinician decides.
 */

const SUGGESTIONS = [
  "Any prior cardiac workup or admissions?",
  "Is the patient on blood thinners? Any bleeding risk?",
  "Summarize the relevant history for this complaint.",
  "Any medication interactions I should know about?",
];

function severityClasses(sev: string): string {
  const s = sev.toLowerCase();
  if (s === "high" || s === "critical")
    return "bg-error-container text-error border-error/30";
  if (s === "moderate" || s === "medium")
    return "bg-secondary-container text-ink border-line";
  return "bg-surface-low text-text-muted border-line";
}

/** Minimal **bold** rendering so model markdown reads cleanly without a lib. */
function RichText({ text }: { text: string }) {
  return (
    <div className="whitespace-pre-wrap text-sm leading-relaxed text-ink">
      {text.split(/(\*\*[^*]+\*\*)/g).map((seg, i) =>
        seg.startsWith("**") && seg.endsWith("**") ? (
          <strong key={i}>{seg.slice(2, -2)}</strong>
        ) : (
          <span key={i}>{seg}</span>
        ),
      )}
    </div>
  );
}

export default function CopilotTab() {
  const { hospitalId, patientId, patient } = usePatientWorkspace();

  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<string>("");
  const [sources, setSources] = useState<string[]>([]);
  const [busy, setBusy] = useState<"" | "ask" | "summary">("");
  const [error, setError] = useState<string | null>(null);

  const [scanItems, setScanItems] = useState<CopilotScanItem[] | null>(null);
  const [scanning, setScanning] = useState(false);

  const [auto, setAuto] = useState<CopilotAutopopulate | null>(null);
  const [autoLoading, setAutoLoading] = useState(false);
  const [accepted, setAccepted] = useState<Record<string, boolean>>({});

  async function runAsk(q: string) {
    const text = q.trim();
    if (!text) return;
    setBusy("ask");
    setError(null);
    setAnswer("");
    setSources([]);
    try {
      const r = await copilotAsk(hospitalId, patientId, text);
      setAnswer(r.answer || "Copilot had no answer for that.");
      setSources(Array.from(new Set((r.sources || []).map((s) => s.resource || s.tool))));
    } catch (e) {
      setError(errorText(e, "Copilot can't answer right now. Please try again."));
    } finally {
      setBusy("");
    }
  }

  async function runSummary() {
    setBusy("summary");
    setError(null);
    setAnswer("");
    setSources([]);
    try {
      const r = await copilotSummary(hospitalId, patientId);
      setAnswer(r.answer || "Copilot had no summary for this patient.");
      setSources(Array.from(new Set((r.sources || []).map((s) => s.resource || s.tool))));
    } catch (e) {
      setError(errorText(e, "Copilot can't answer right now. Please try again."));
    } finally {
      setBusy("");
    }
  }

  async function runScan() {
    setScanning(true);
    setError(null);
    try {
      const r = await copilotScan(hospitalId, patientId);
      setScanItems(r.items || []);
    } catch (e) {
      setError(errorText(e, "The scan didn't finish. Please try again."));
    } finally {
      setScanning(false);
    }
  }

  async function runAutopopulate() {
    setAutoLoading(true);
    setError(null);
    try {
      const r = await copilotAutopopulate(hospitalId, patientId);
      setAuto(r);
    } catch (e) {
      setError(errorText(e, "That didn't fill in. Please try again."));
    } finally {
      setAutoLoading(false);
    }
  }

  return (
    <div className="space-y-6">
      <header>
        <h2 className="text-lg font-medium text-ink">EHR Copilot</h2>
        <p className="text-sm text-text-muted">
          Ask anything about {patient?.name || "this patient"}, get a catch-me-up
          summary, scan for fixable issues, or pull data in from the linked EHR.
          The Copilot only uses data it retrieves from the chart.
        </p>
      </header>

      {error && (
        <div className="rounded-lg bg-error-container px-4 py-3 text-sm text-error">
          {error}
        </div>
      )}

      {/* Quick actions */}
      <div className="flex flex-wrap gap-2">
        <button
          onClick={runSummary}
          disabled={busy !== ""}
          className="btn btn-primary"
        >
          {busy === "summary" ? "Summarizing…" : "Catch me up"}
        </button>
        <button
          onClick={runScan}
          disabled={scanning}
          className="btn btn-secondary"
        >
          {scanning ? "Scanning…" : "Scan for fixes"}
        </button>
        <button
          onClick={runAutopopulate}
          disabled={autoLoading}
          className="btn btn-secondary"
        >
          {autoLoading ? "Reading EHR…" : "Autopopulate from EHR"}
        </button>
      </div>

      {/* Ask box */}
      <div className="panel p-5">
        <div className="flex gap-2">
          <input
            aria-label="Ask the chart a question"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && runAsk(question)}
            placeholder="Ask the chart a question…"
            className="field flex-1"
          />
          <button
            onClick={() => runAsk(question)}
            disabled={busy !== "" || !question.trim()}
            className="btn btn-primary"
          >
            {busy === "ask" ? "Thinking…" : "Ask"}
          </button>
        </div>
        <div className="mt-2 flex flex-wrap gap-1.5">
          {SUGGESTIONS.map((s) => (
            <button
              key={s}
              onClick={() => {
                setQuestion(s);
                runAsk(s);
              }}
              className="btn btn-secondary btn-sm !rounded-full"
            >
              {s}
            </button>
          ))}
        </div>

        {answer && (
          <div className="mt-4 rounded-lg bg-surface-low p-4">
            <RichText text={answer} />
            {sources.length > 0 && (
              <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-line pt-2">
                <span className="text-[13px] font-medium text-text-muted">Sources:</span>
                {sources.map((s) => (
                  <span
                    key={s}
                    className="rounded-full bg-surface-high px-2 py-0.5 text-[13px] text-text-muted"
                  >
                    {s}
                  </span>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Scan results */}
      {scanItems && (
        <section className="panel p-5">
          <h3 className="mb-3 text-[17px] font-medium tracking-editorial text-ink">
            Fixable issues {scanItems.length > 0 && `(${scanItems.length})`}
          </h3>
          {scanItems.length === 0 ? (
            <p className="text-sm text-text-muted">No open issues detected.</p>
          ) : (
            <ul className="space-y-2">
              {scanItems.map((it, i) => (
                <li
                  key={i}
                  className={`rounded-lg border px-3 py-2 ${severityClasses(it.severity)}`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium">{it.title}</span>
                    <span className="text-[13px] font-medium">
                      {it.severity}
                    </span>
                  </div>
                  {it.detail && <p className="mt-0.5 text-[13px] opacity-90">{it.detail}</p>}
                  {it.action && (
                    <p className="mt-1 text-[13px] font-medium">Next: {it.action}</p>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {/* Autopopulate review */}
      {auto && (
        <section className="panel p-5">
          <h3 className="mb-1 text-[17px] font-medium tracking-editorial text-ink">
            Autopopulate from EHR
          </h3>
          {!auto.linked ? (
            <p className="text-sm text-text-muted">
              {auto.note || "No linked EHR record."}
            </p>
          ) : (
            <>
              <p className="mb-3 text-[13px] text-text-muted">
                Review what the EHR has that isn't on the chart, then accept the
                additions you want. {auto.source && `Source: ${auto.source}.`}
              </p>
              <div className="space-y-3">
                {auto.fields.map((f) => (
                  <div key={f.field} className="rounded-lg bg-surface-low p-3">
                    <div className="mb-1 flex items-center justify-between">
                      <span className="text-sm font-medium capitalize text-ink">
                        {f.field}
                      </span>
                      {f.has_changes ? (
                        <label className="flex items-center gap-1.5 text-[13px] text-primary">
                          <input
                            type="checkbox"
                            checked={!!accepted[f.field]}
                            onChange={(e) =>
                              setAccepted((a) => ({ ...a, [f.field]: e.target.checked }))
                            }
                          />
                          Accept {f.additions.length} from EHR
                        </label>
                      ) : (
                        <span className="text-[13px] text-text-muted">in sync</span>
                      )}
                    </div>
                    <div className="grid grid-cols-2 gap-3 text-[13px]">
                      <div>
                        <div className="mb-1 text-text-muted">On chart</div>
                        {f.current.length ? (
                          f.current.map((c) => <div key={c} className="text-ink">{c}</div>)
                        ) : (
                          <div className="text-text-muted">Nothing</div>
                        )}
                      </div>
                      <div>
                        <div className="mb-1 text-text-muted">In EHR</div>
                        {f.ehr.length ? (
                          f.ehr.map((c) => (
                            <div
                              key={c}
                              className={
                                f.additions.includes(c)
                                  ? "font-medium text-primary"
                                  : "text-ink"
                              }
                            >
                              {c}
                              {f.additions.includes(c) && " (new)"}
                            </div>
                          ))
                        ) : (
                          <div className="text-text-muted">Nothing</div>
                        )}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </>
          )}
        </section>
      )}
    </div>
  );
}

CopilotTab.displayName = "CopilotTab";
