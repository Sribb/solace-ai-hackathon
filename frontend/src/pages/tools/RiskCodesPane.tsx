import { useEffect, useState } from "react";
import { FileCheck, Plus } from "lucide-react";
import { findDiagnosis, reviewRiskCodes, type RiskCondition } from "../../lib/api-tools";
import { num } from "../../lib/format";
import { useRequest } from "../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../../components/ui/kit";
import { AreaField, RowsEditor, TextField, makeRow, type Row } from "../../components/ui/forms";
import { Outcome, Pill, type Tone } from "../../components/ui/outcome";

const STATUS: Record<RiskCondition["status"], [string, Tone]> = {
  needs_note: ["Needs a note this year", "watch"],
  done: ["Written up this year", "good"],
  covered: ["Covered by another", "calm"],
  not_counted: ["Not on Medicare's list", "calm"],
};

const isBlank = (r: Row) => !r.code?.trim() && !r.name?.trim();

export default function RiskCodesPane({ hospitalId }: { hospitalId: string }) {
  const [query, setQuery] = useState("");
  const [rows, setRows] = useState<Row[]>(() => [makeRow()]);
  const [notes, setNotes] = useState("");
  const found = useRequest(findDiagnosis, "We couldn't search the list.");
  const { data, busy, error, setError, run } = useRequest(reviewRiskCodes, "We couldn't review those.");
  const { run: find, clear: clearFound } = found;

  // Search as they type, once they pause.
  useEffect(() => {
    if (query.trim().length < 2) return clearFound();
    const t = window.setTimeout(() => void find(hospitalId, query.trim()), 250);
    return () => window.clearTimeout(t);
  }, [query, hospitalId, find, clearFound]);

  const add = (code: string, name: string) => {
    setRows((all) => [...all.filter((r) => !isBlank(r) && r.code !== code), makeRow({ code, name })]);
    setQuery("");
  };
  const review = () => {
    const list = rows.filter((r) => r.code?.trim());
    if (!list.length) return setError("Add at least one diagnosis.");
    if (list.some((r) => r.code.trim().length < 3)) return setError("A diagnosis code has at least three characters, like I10.");
    void run(
      hospitalId,
      list.map((r) => ({ icd10: r.code.trim(), display: r.name?.trim() ?? "", last_documented_year: num(r.year ?? "") })),
      notes,
    );
  };
  const open = data?.conditions.filter((c) => c.status === "needs_note").length ?? 0;

  return (
    <div className="space-y-4">
      <Panel>
        <p className="mb-4 max-w-2xl text-[15px] leading-relaxed text-text-muted">
          Medicare Advantage needs each long-term condition written up again every calendar year. See which ones are still missing.
        </p>
        <TextField label="Find a diagnosis" value={query} onChange={setQuery} placeholder="kidney disease stage 4" className="max-w-xl" maxLength={80} />
        {found.data && query.trim().length >= 2 && (
          <ul className="well mt-2 max-h-64 max-w-xl overflow-auto p-1.5" aria-label="Matching diagnoses">
            {found.data.length === 0 && <li className="px-3 py-2 text-[15px] text-text-muted">Nothing on Medicare's list matches.</li>}
            {found.data.map((c) => (
              <li key={c.icd10}>
                <button type="button" onClick={() => add(c.icd10, c.description)} className="flex w-full items-start gap-2.5 rounded-lg px-3 py-2 text-left text-[15px] hover:bg-surface-high">
                  <Plus size={16} className="mt-0.5 shrink-0 text-primary" aria-hidden />
                  <span>
                    {c.description} <span className="text-text-muted">{c.icd10}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
        {found.error && <p className="mt-2 text-sm text-error">{found.error}</p>}
        <div className="mt-5">
          <RowsEditor
            label="Diagnoses"
            rows={rows}
            onChange={setRows}
            addLabel="Add a row"
            max={60}
            columns={[
              { key: "code", label: "Code", placeholder: "N18.4" },
              { key: "name", label: "Name", grow: 3 },
              { key: "year", label: "Last written up", type: "number", placeholder: "2025", grow: 1.2 },
            ]}
          />
        </div>
        <AreaField label="Past notes, if you have them" value={notes} onChange={setNotes} rows={4} className="mt-4" hint="We look for conditions the notes name that aren't on the list above." />
        <ActionButton onClick={review} busy={busy} icon={FileCheck} className="mt-4">
          Check this list
        </ActionButton>
      </Panel>
      {error && <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>}
      {data && (
        <>
          <Outcome
            tone={open ? "watch" : "good"}
            title={open ? `${open} still ${open === 1 ? "needs" : "need"} a note in ${data.current_year}` : `Nothing is missing for ${data.current_year}`}
            aside={`Risk weight: ${data.written_up_weight.toFixed(3)} written up, ${data.still_open_weight.toFixed(3)} open`}
          />
          <Panel title="Each diagnosis">
            <ul className="divide-y divide-line">
              {data.conditions.map((c, i) => (
                <li key={i} className="py-3.5 first:pt-0 last:pb-0">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <h3 className="text-[15px] font-medium">
                      {c.display} <span className="font-normal text-text-muted">{c.icd10}</span>
                    </h3>
                    <Pill tone={STATUS[c.status][1]}>{STATUS[c.status][0]}</Pill>
                  </div>
                  <p className="mt-1 text-sm leading-relaxed text-text-muted">
                    {c.status === "not_counted"
                      ? "It still belongs in the chart. It doesn't change the Medicare risk score."
                      : c.status === "covered"
                        ? `Medicare counts the more serious one instead: ${c.covered_by}.`
                        : c.categories.map((x) => `${x.label}, weight ${x.factor}`).join(". ")}
                  </p>
                  {c.status === "needs_note" && c.evidence.missing.length > 0 && (
                    <p className="mt-1 text-sm leading-relaxed">
                      {c.evidence.found.length ? "Your notes don't show yet: " : "A note should show at least one of: "}
                      {c.evidence.missing.map((m) => m.toLowerCase()).join("; ")}.
                    </p>
                  )}
                </li>
              ))}
            </ul>
          </Panel>
          {data.mentioned_in_notes.length > 0 && (
            <Panel title="Named in the notes, not on the list">
              <ul className="space-y-3">
                {data.mentioned_in_notes.map((m) => (
                  <li key={m.icd10} className="text-[15px] leading-relaxed">
                    <span className="font-medium">{m.description}</span> <span className="text-text-muted">{m.icd10}</span>
                    <p className="text-text-muted">The note says: “{m.quote}”</p>
                    <button type="button" className="btn btn-secondary btn-sm mt-1.5" onClick={() => add(m.icd10, m.description)}>
                      Add to the list
                    </button>
                  </li>
                ))}
              </ul>
              <p className="mt-4 text-sm text-text-muted">Only add one if you agree the patient has it.</p>
            </Panel>
          )}
          <p className="text-sm text-text-muted">{data.source}</p>
        </>
      )}
    </div>
  );
}
