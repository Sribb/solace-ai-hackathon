import { useRef } from "react";
import { Trash2 } from "lucide-react";
import type { Step, StepKind, WorkflowEvent } from "../../lib/api-workflows";
import { AreaField, SelectField, TextField } from "../ui/forms";

/** One thing a workflow does: what kind of step, and the words that go with it. */
export function StepEditor({
  number,
  step,
  event,
  kinds,
  onChange,
  onRemove,
}: {
  number: number;
  step: Step;
  event: WorkflowEvent;
  kinds: StepKind[];
  onChange: (step: Step) => void;
  onRemove: () => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const kind = kinds.find((k) => k.type === step.type);
  const words = kind ? step.config[kind.main] ?? "" : "";
  const unknown = [...words.matchAll(/\[([a-z][a-z ]{1,30})\]/gi)].map((m) => m[1]).filter((name) => !event.blanks.includes(name.toLowerCase()));

  const put = (name: string, value: string) => onChange({ ...step, config: { ...step.config, [name]: value } });
  const insert = (blank: string) => {
    if (!kind) return;
    const field = box.current?.querySelector("textarea");
    const at = field?.selectionStart ?? words.length;
    put(kind.main, `${words.slice(0, at)}[${blank}]${words.slice(field?.selectionEnd ?? at)}`);
  };

  return (
    <div ref={box} className="rounded-xl bg-surface-low p-4">
      <div className="flex items-end gap-2">
        <SelectField
          label={`Step ${number}`}
          value={kind ? step.type : ""}
          onChange={(type) => onChange({ type, config: { ...(kind && { [kinds.find((k) => k.type === type)?.main ?? ""]: words }) } })}
          options={kinds.map((k) => ({ value: k.type, label: k.label }))}
          placeholder={kind ? undefined : "Choose a step"}
          className="flex-1"
        />
        <button type="button" onClick={onRemove} aria-label={`Remove step ${number}`} className="btn btn-quiet mb-0.5">
          <Trash2 size={16} aria-hidden />
        </button>
      </div>
      {!kind && <p className="mt-2 text-sm text-text-muted">This step doesn't work here. Choose another one, or remove it.</p>}
      {kind?.description && <p className="mt-2 text-sm leading-relaxed text-text-muted">{kind.description}</p>}
      <div className="mt-3 space-y-3">
        {kind?.fields.map((f) => {
          const shared = {
            label: f.required ? f.label : `${f.label} (optional)`,
            hint: f.help || undefined,
            value: step.config[f.name] ?? "",
            onChange: (v: string) => put(f.name, v),
          };
          return f.type === "textarea" ? (
            <div key={f.name}>
              <AreaField {...shared} rows={3} maxLength={4000} />
              {f.name === kind.main && event.blanks.length > 0 && (
                <div className="mt-2 flex flex-wrap items-center gap-1.5">
                  <span className="text-sm text-text-muted">Fill in for me:</span>
                  {event.blanks.map((b) => (
                    <button
                      key={b}
                      type="button"
                      // Keeps the cursor where it was, so the blank lands there.
                      onMouseDown={(e) => e.preventDefault()}
                      onClick={() => insert(b)}
                      className="btn btn-secondary btn-sm"
                    >
                      {b}
                    </button>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <TextField key={f.name} {...shared} type={f.type} maxLength={500} {...(f.type === "number" && { min: 0, max: 365, step: 1 })} />
          );
        })}
      </div>
      {unknown.length > 0 && <p className="mt-2 text-sm text-warning">We can't fill in [{unknown[0]}] for this event, so it will show up just like that.</p>}
    </div>
  );
}
