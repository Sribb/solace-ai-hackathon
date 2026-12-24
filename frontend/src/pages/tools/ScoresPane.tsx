import { useState } from "react";
import { Calculator } from "lucide-react";
import { SCORES, calculateScore, missing, type Answers, type Score, type ScoreResult } from "../../lib/scores";
import { useRequest } from "../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../../components/ui/kit";
import { CheckField, SelectField, TextField } from "../../components/ui/forms";
import { Facts, List, Outcome, type Tone } from "../../components/ui/outcome";

/** Work out a bedside score by hand. */
export default function ScoresPane({ hospitalId }: { hospitalId: string }) {
  const [key, setKey] = useState(SCORES[0].key);
  const [answers, setAnswers] = useState<Answers>({});
  const { data, busy, error, setError, run, clear } = useRequest(calculateScore, "We couldn't work out that score.");
  const score = SCORES.find((s) => s.key === key) ?? SCORES[0];
  const answer = (k: string, v: string | boolean) => {
    setAnswers((a) => ({ ...a, [k]: v }));
    clear();
  };
  const go = () => {
    const blank = missing(score, answers);
    if (blank) return setError(`Fill in "${blank}" first.`);
    void run(hospitalId, score, answers);
  };
  const checks = score.fields.filter((f) => f.kind === "check");
  const rest = score.fields.filter((f) => f.kind !== "check");
  return (
    <div className="space-y-4">
      <Panel>
        <SelectField
          label="Which score?"
          value={key}
          onChange={(k) => {
            setKey(k);
            setAnswers({});
            clear();
          }}
          options={SCORES.map((s) => ({ value: s.key, label: s.name }))}
        />
        <p className="mt-2 text-[15px] text-text-muted">{score.use}</p>
        {rest.length > 0 && (
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            {rest.map((f) =>
              f.kind === "choice" ? (
                <SelectField key={f.key} label={f.label} value={String(answers[f.key] ?? "")} onChange={(v) => answer(f.key, v)} options={f.options} placeholder="Choose one" />
              ) : (
                <TextField key={f.key} label={f.label} value={String(answers[f.key] ?? "")} onChange={(v) => answer(f.key, v)} type="number" min={f.kind === "number" ? f.min : undefined} max={f.kind === "number" ? f.max : undefined} onEnter={go} />
              ),
            )}
          </div>
        )}
        {checks.length > 0 && (
          <div className="mt-4 grid gap-2.5 sm:grid-cols-2">
            {checks.map((f) => (
              <CheckField key={f.key} checked={Boolean(answers[f.key])} onChange={(v) => answer(f.key, v)}>
                {f.label}
              </CheckField>
            ))}
          </div>
        )}
        <div className="mt-5">
          <ActionButton onClick={go} busy={busy} icon={Calculator}>
            Work out the score
          </ActionButton>
        </div>
      </Panel>
      {error && <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>}
      {data && <Answer score={score} result={data} />}
    </div>
  );
}

function toneFor(r: ScoreResult): Tone {
  const words = `${r.risk ?? ""} ${r.severity ?? ""} ${r.action ?? ""} ${r.recommendation ?? ""}`.toLowerCase();
  if (r.perc_negative !== undefined) return r.perc_negative ? "good" : "watch";
  if (r.high_risk || /high|severe|\blikely/.test(words)) return "bad";
  if (/moderate|consider|recommended/.test(words) && !/\bno anticoagulation/.test(words)) return "watch";
  return "calm";
}

function Answer({ score, result: r }: { score: Score; result: ScoreResult }) {
  const title =
    r.perc_negative !== undefined
      ? r.perc_negative
        ? "Nothing on the list"
        : `${r.failed_criteria?.length ?? 0} on the list`
      : `${r.score}${score.outOf ? ` out of ${score.outOf}` : " points"}`;
  const level = r.risk ?? r.severity;
  const facts: [string, string][] = [];
  if (r.mace_30d) facts.push(["Chance of a major heart event in 30 days", r.mace_30d]);
  if (r.mortality_30d) facts.push(["Chance of dying in 30 days", r.mortality_30d]);
  if (r.annual_stroke_risk) facts.push(["Chance of a stroke in a year", r.annual_stroke_risk]);
  const failed = score.fields.filter((f) => r.failed_criteria?.includes(f.key)).map((f) => f.label);
  return (
    <Outcome tone={toneFor(r)} title={title} aside={level && level.charAt(0).toUpperCase() + level.slice(1)}>
      <p>{r.action ?? r.recommendation}</p>
      {failed.length > 0 && <List items={failed} />}
      {facts.length > 0 && <Facts items={facts} />}
      <p className="text-sm text-text-muted">Source: {r.citation} This supports your judgment. It doesn't replace it.</p>
    </Outcome>
  );
}
