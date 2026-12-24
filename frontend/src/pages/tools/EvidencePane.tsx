import { useState } from "react";
import { BookCheck, ExternalLink, Search } from "lucide-react";
import { askEvidence, checkPlan, type EvidenceSnippet, type PlanCheck } from "../../lib/api-tools";
import { useRequest } from "../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../../components/ui/kit";
import { AreaField, TextField } from "../../components/ui/forms";
import { List, Outcome, type Tone } from "../../components/ui/outcome";

const EXAMPLES = ["When should sepsis antibiotics start?", "Who needs a head CT after a fall?", "First treatment for a COPD flare"];

export default function EvidencePane({ hospitalId }: { hospitalId: string }) {
  const [question, setQuestion] = useState("");
  const { data, busy, error, setError, run } = useRequest(askEvidence, "We couldn't search the guidelines.");
  const ask = (q: string) => {
    if (!q.trim()) return setError("Type a question first.");
    setQuestion(q);
    void run(hospitalId, q.trim());
  };
  return (
    <div className="space-y-4">
      <Panel>
        <div className="flex flex-wrap items-end gap-3">
          <TextField label="Your question" value={question} onChange={setQuestion} onEnter={() => ask(question)} maxLength={500} className="min-w-[min(100%,18rem)] flex-1" />
          <ActionButton onClick={() => ask(question)} busy={busy} icon={Search}>
            Search
          </ActionButton>
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          {EXAMPLES.map((q) => (
            <button key={q} type="button" onClick={() => ask(q)} className="btn btn-secondary btn-sm">
              {q}
            </button>
          ))}
        </div>
      </Panel>
      {error && <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>}
      {data?.answer && (
        <Panel title="Short answer">
          <p className="whitespace-pre-wrap text-[15px] leading-relaxed">{data.answer}</p>
          {data.key_recommendations.length > 0 && (
            <div className="mt-3 text-[15px]">
              <List items={data.key_recommendations} />
            </div>
          )}
        </Panel>
      )}
      {data && (
        <Panel title={data.snippets.length ? "What the guidelines say" : "Nothing found"}>
          {data.snippets.length === 0 && (
            <p className="text-[15px] text-text-muted">Our guideline library is small. Try other words, or check your usual reference.</p>
          )}
          <Sources items={data.snippets} />
        </Panel>
      )}
      <PlanChecker hospitalId={hospitalId} />
    </div>
  );
}

function Sources({ items }: { items: EvidenceSnippet[] }) {
  return (
    <ol className="divide-y divide-line">
      {items.map((s) => (
        <li key={s.index} className="py-4 first:pt-0 last:pb-0">
          <h3 className="text-[15px] font-medium">{s.title}</h3>
          <p className="mt-1 max-w-3xl text-[15px] leading-relaxed">{s.body}</p>
          <p className="mt-1.5 text-sm text-text-muted">
            {[s.source, s.year].filter(Boolean).join(", ")}
            {s.url && (
              <a href={s.url} target="_blank" rel="noreferrer" className="ml-3 inline-flex items-center gap-1 font-medium text-primary hover:underline">
                Open the source <ExternalLink size={13} aria-hidden />
              </a>
            )}
          </p>
        </li>
      ))}
    </ol>
  );
}

const VERDICT: Record<PlanCheck["verdict"], [string, Tone]> = {
  supported: ["The guidelines back this up", "good"],
  partial: ["The guidelines back up part of this", "watch"],
  unsupported: ["The guidelines we have don't back this up", "bad"],
  unchecked: ["Read these against your plan", "calm"],
};

function PlanChecker({ hospitalId }: { hospitalId: string }) {
  const [plan, setPlan] = useState("");
  const [about, setAbout] = useState("");
  const { data, busy, error, setError, run } = useRequest(checkPlan, "We couldn't check that plan.");
  return (
    <>
      <Panel title="Check a plan">
        <div className="space-y-3">
          <AreaField label="What you plan to do" value={plan} onChange={setPlan} rows={2} maxLength={2000} placeholder="Start ceftriaxone for pneumonia in a healthy adult" />
          <TextField label="About the patient (optional)" value={about} onChange={setAbout} maxLength={1000} placeholder="Age, other conditions, allergies" />
          <ActionButton onClick={() => (plan.trim() ? void run(hospitalId, plan.trim(), about.trim()) : setError("Type your plan first."))} busy={busy} icon={BookCheck}>
            Check it
          </ActionButton>
        </div>
      </Panel>
      {error && <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>}
      {data && (
        <>
          <Outcome tone={VERDICT[data.verdict][1]} title={VERDICT[data.verdict][0]}>
            <p>{data.verdict === "unchecked" ? "Comparing them for you needs the AI, and it isn't connected. These are the closest guidelines we have." : data.rationale}</p>
          </Outcome>
          {data.supporting_evidence.length > 0 && (
            <Panel title="The guidelines">
              <Sources items={data.supporting_evidence} />
            </Panel>
          )}
        </>
      )}
    </>
  );
}
