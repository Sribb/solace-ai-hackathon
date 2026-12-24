import { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { Plus, Workflow as WorkflowIcon } from "lucide-react";
import { getCatalog, listWorkflows, type Workflow } from "../lib/api-workflows";
import { when } from "../lib/format";
import { useRequest } from "../hooks/useRequest";
import { PageBody, PageHeader } from "../components/shell/PageHeader";
import { EmptyState, ErrorNote, Panel } from "../components/ui/kit";
import { Pill } from "../components/ui/outcome";
import { WorkflowEditor, type Draft } from "../components/workflows/WorkflowEditor";

const REFRESH_MS = 30_000;
let opened = 0;

export default function WorkflowsAdmin() {
  const { hospitalId = "demo" } = useParams();
  const catalog = useRequest(getCatalog, "We couldn't load your workflows.");
  const list = useRequest(listWorkflows, "We couldn't load your workflows.");
  const { run: loadCatalog } = catalog;
  const { run: loadList } = list;
  const [open, setOpen] = useState<{ draft: Draft; key: number } | null>(null);
  const [next, setNext] = useState<Draft | null>(null);
  const [dirty, setDirty] = useState(false);

  const refresh = useCallback(() => void loadList(hospitalId), [loadList, hospitalId]);
  useEffect(() => {
    void loadCatalog(hospitalId);
    refresh();
    // Runs happen in the background, so their "last ran" times change on their own.
    const timer = window.setInterval(() => !document.hidden && refresh(), REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [loadCatalog, refresh, hospitalId]);

  const show = (draft: Draft) => {
    setNext(null);
    setDirty(false);
    setOpen({ draft, key: ++opened });
  };
  const ask = (draft: Draft) => (dirty && open ? setNext(draft) : show(draft));
  const edit = (w: Workflow) => ask({ id: w.workflow_id, name: w.name, trigger: w.trigger, enabled: w.enabled, filters: w.filters ?? {}, steps: w.steps });

  const events = catalog.data?.triggers ?? [];
  const mine = list.data ?? [];
  const error = catalog.error || list.error;

  return (
    <div className="glow min-h-full">
      <PageHeader
        title="Workflows"
        description="When something happens, Solace does the next step for you. Names and phone numbers are never included."
        actions={
          <button
            type="button"
            className="btn btn-primary"
            disabled={!catalog.data}
            onClick={() => ask({ id: null, name: "", trigger: events[0].name, enabled: false, filters: {}, steps: [{ type: "create_clinician_note", config: {} }] })}
          >
            <Plus size={15} aria-hidden />
            New workflow
          </button>
        }
      />
      <PageBody className="grid items-start gap-4 lg:grid-cols-[320px_minmax(0,1fr)]">
        <div className="space-y-4">
          <Panel title="Yours">
            {list.data === null && !error && <p className="text-[15px] text-text-muted">Loading workflows</p>}
            {list.data?.length === 0 && <p className="text-[15px] leading-relaxed text-text-muted">None yet. Start from an idea below, or make your own.</p>}
            <ul className="-mx-2 space-y-0.5">
              {mine.map((w) => (
                <li key={w.workflow_id}>
                  <button
                    type="button"
                    onClick={() => edit(w)}
                    aria-current={open?.draft.id === w.workflow_id || undefined}
                    className={`w-full rounded-lg px-3 py-2.5 text-left transition-colors ${open?.draft.id === w.workflow_id ? "bg-primary-fixed" : "hover:bg-surface-low"}`}
                  >
                    <span className="flex items-start justify-between gap-2">
                      <span className="min-w-0 text-[15px] font-medium leading-snug">{w.name}</span>
                      <Pill tone={w.enabled ? "good" : "calm"}>{w.enabled ? "On" : "Off"}</Pill>
                    </span>
                    {w.last_run && (
                      <span className={`mt-1 block text-sm ${w.last_run.problem ? "text-error" : "text-text-muted"}`}>
                        {w.last_run.problem ? `Didn't work, ${when(w.last_run.at)}. ${w.last_run.problem}` : `Last ran ${when(w.last_run.at)}`}
                      </span>
                    )}
                  </button>
                </li>
              ))}
            </ul>
          </Panel>
          {catalog.data && (
            <Panel title="Ideas">
              <ul className="-mx-2 space-y-0.5">
                {catalog.data.ideas.map((idea) => (
                  <li key={idea.id}>
                    <button
                      type="button"
                      onClick={() => ask({ id: null, name: idea.label, trigger: idea.trigger, enabled: false, filters: idea.filters, steps: idea.steps })}
                      className="w-full rounded-lg px-3 py-2.5 text-left text-[15px] leading-snug transition-colors hover:bg-surface-low"
                    >
                      {idea.label}
                    </button>
                  </li>
                ))}
              </ul>
            </Panel>
          )}
        </div>
        <div className="min-w-0 space-y-4">
          {error && <ErrorNote>{error}</ErrorNote>}
          {next && (
            <div role="alert" className="flex flex-wrap items-center gap-3 rounded-xl bg-warning-container p-4 text-[15px]">
              <span className="flex-1">You have changes you haven't saved.</span>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setNext(null)}>
                Keep editing
              </button>
              <button type="button" className="btn btn-quiet btn-sm" onClick={() => show(next)}>
                Leave without saving
              </button>
            </div>
          )}
          {open && catalog.data ? (
            <WorkflowEditor
              key={open.key}
              hospitalId={hospitalId}
              catalog={catalog.data}
              start={open.draft}
              onDirty={setDirty}
              onSaved={(w) => {
                setOpen((o) => o && { ...o, draft: { ...o.draft, id: w.workflow_id } });
                refresh();
              }}
              onDeleted={() => {
                setOpen(null);
                setDirty(false);
                refresh();
              }}
            />
          ) : (
            <EmptyState icon={WorkflowIcon} title="Pick one to see how it works">
              Open one of yours, start from an idea, or make a new one.
            </EmptyState>
          )}
        </div>
      </PageBody>
    </div>
  );
}
