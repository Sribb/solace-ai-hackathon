import { useEffect, useMemo, useState } from "react";
import { Check, Eye, Plus, Trash2 } from "lucide-react";
import { deleteWorkflow, previewWorkflow, saveWorkflow, type Catalog, type Step, type Workflow, type WorkflowContent } from "../../lib/api-workflows";
import { useRequest } from "../../hooks/useRequest";
import { ActionButton, ErrorNote, Panel } from "../ui/kit";
import { CheckField, SelectField, TextField } from "../ui/forms";
import { Outcome } from "../ui/outcome";
import { StepEditor } from "./StepEditor";

const LEVEL = "patient.esi_level_lte";
const WHO = [
  { value: "", label: "Every patient" },
  { value: "1", label: "Only level 1" },
  { value: "2", label: "Only levels 1 and 2" },
  { value: "3", label: "Only levels 1 to 3" },
  { value: "4", label: "Only levels 1 to 4" },
];
const MAX_STEPS = 10;
let made = 0;
const withKey = (step: Step) => ({ ...step, key: ++made });

export type Draft = WorkflowContent & { id: string | null };

/** Change one workflow. Nothing counts until Save. */
export function WorkflowEditor({
  hospitalId,
  catalog,
  start,
  onDirty,
  onSaved,
  onDeleted,
}: {
  hospitalId: string;
  catalog: Catalog;
  start: Draft;
  onDirty: (dirty: boolean) => void;
  onSaved: (workflow: Workflow) => void;
  onDeleted: () => void;
}) {
  const [draft, setDraft] = useState(start);
  const [steps, setSteps] = useState(() => start.steps.map(withKey));
  const [sure, setSure] = useState(false);
  const save = useRequest(saveWorkflow, "We couldn't save that.");
  const remove = useRequest(deleteWorkflow, "We couldn't delete that.");
  const preview = useRequest(previewWorkflow, "We couldn't show that.");
  const { clear: clearPreview } = preview;
  const { clear: clearSave } = save;

  const event = catalog.triggers.find((t) => t.name === draft.trigger) ?? catalog.triggers[0];
  const kinds = useMemo(() => catalog.actions.filter((a) => event.has_chart || !a.needs_chart), [catalog, event]);
  const content: WorkflowContent = {
    name: draft.name.trim(),
    trigger: event.name,
    enabled: draft.enabled,
    filters: event.has_level ? draft.filters : {},
    steps: steps.map(({ type, config }) => ({ type, config })),
  };

  // How it looked when it was opened or last saved, so we know if anything changed since.
  const [saved, setSaved] = useState(() => JSON.stringify(content));
  const now = JSON.stringify(content);
  const dirty = now !== saved;
  useEffect(() => onDirty(dirty), [dirty, onDirty]);
  useEffect(() => clearPreview(), [now, clearPreview]);

  const change = (part: Partial<Draft>) => {
    clearSave();
    setDraft((d) => ({ ...d, ...part }));
  };
  const go = async () => {
    const done = await save.run(hospitalId, draft.id, content);
    if (!done) return;
    setSaved(now);
    setDraft((d) => ({ ...d, id: done.workflow_id }));
    onSaved(done);
  };
  const error = save.error || remove.error || preview.error;

  return (
    <div className="space-y-4">
      <Panel>
        <div className="space-y-4">
          <TextField label="Name" value={draft.name} onChange={(name) => change({ name })} maxLength={120} placeholder="Tell the charge nurse about bad pain" />
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <SelectField
              label="When this happens"
              value={event.name}
              onChange={(trigger) => change({ trigger })}
              options={catalog.triggers.map((t) => ({ value: t.name, label: t.label }))}
              className={event.has_level ? "" : "sm:col-span-2"}
            />
            {event.has_level && (
              <SelectField
                label="For which patients?"
                value={String(draft.filters[LEVEL] ?? "")}
                onChange={(v) => change({ filters: v ? { [LEVEL]: Number(v) } : {} })}
                options={WHO}
              />
            )}
          </div>
          <div>
            <h3 className="mb-2 text-[15px] font-medium">Do this</h3>
            <div className="space-y-3">
              {steps.map((step, i) => (
                <StepEditor
                  key={step.key}
                  number={i + 1}
                  step={step}
                  event={event}
                  kinds={kinds}
                  onChange={(next) => {
                    clearSave();
                    setSteps((all) => all.map((s) => (s.key === step.key ? { ...next, key: s.key } : s)));
                  }}
                  onRemove={() => {
                    clearSave();
                    setSteps((all) => all.filter((s) => s.key !== step.key));
                  }}
                />
              ))}
            </div>
            {steps.length < MAX_STEPS && kinds.length > 0 && (
              <button type="button" className="btn btn-secondary mt-3" onClick={() => setSteps((all) => [...all, withKey({ type: kinds[0].type, config: {} })])}>
                <Plus size={15} aria-hidden />
                Add a step
              </button>
            )}
          </div>
          <CheckField checked={draft.enabled} onChange={(enabled) => change({ enabled })}>
            Turn it on
          </CheckField>
          <div className="flex flex-wrap items-center gap-2">
            <ActionButton onClick={() => void go()} busy={save.busy} icon={Check}>
              Save
            </ActionButton>
            <button type="button" className="btn btn-secondary" disabled={preview.busy || !steps.length} onClick={() => void preview.run(hospitalId, event.name, content.steps)}>
              <Eye size={15} aria-hidden />
              See what it would say
            </button>
            {draft.id &&
              (sure ? (
                <span className="flex flex-wrap items-center gap-2 sm:ml-auto">
                  <span className="text-[15px]">Delete it for good?</span>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    disabled={remove.busy}
                    onClick={async () => {
                      if (draft.id && (await remove.run(hospitalId, draft.id))) onDeleted();
                    }}
                  >
                    Yes, delete it
                  </button>
                  <button type="button" className="btn btn-quiet" onClick={() => setSure(false)}>
                    Keep it
                  </button>
                </span>
              ) : (
                <button type="button" className="btn btn-quiet sm:ml-auto" onClick={() => setSure(true)}>
                  <Trash2 size={15} aria-hidden />
                  Delete
                </button>
              ))}
          </div>
          {save.data && !dirty && (
            <p role="status" className="text-[15px] font-medium text-success">
              {save.data.enabled ? "Saved. It's on." : "Saved. It's off until you turn it on."}
            </p>
          )}
        </div>
      </Panel>
      {error && (
        <ErrorNote onDismiss={() => [save, remove, preview].forEach((r) => r.setError(null))}>{error}</ErrorNote>
      )}
      {preview.data && (
        <Outcome title="Here's an example" aside="Nothing was sent">
          <ol className="space-y-4">
            {preview.data.map((p, i) => (
              <li key={i}>
                <p className="font-medium">{p.label || `Step ${i + 1}`}</p>
                {p.text && <p className="whitespace-pre-wrap break-words">{p.text}</p>}
                {p.problem && <p className="text-error">{p.problem}</p>}
              </li>
            ))}
          </ol>
        </Outcome>
      )}
    </div>
  );
}
