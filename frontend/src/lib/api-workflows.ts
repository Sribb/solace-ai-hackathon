import { api } from "./api";

/** Workflows: when something happens, Solace does the next step. */

export type WorkflowEvent = {
  name: string;
  label: string;
  /** False for a booking, which happens before there is a chart. */
  has_chart: boolean;
  has_level: boolean;
  /** Words that get filled in when it runs, typed as [level]. */
  blanks: string[];
};

export type StepField = { name: string; label: string; type: "text" | "textarea" | "number" | "tel"; required: boolean; help: string };
export type StepKind = { type: string; label: string; description: string; needs_chart: boolean; main: string; fields: StepField[] };
export type Step = { type: string; config: Record<string, string> };
export type WorkflowContent = { name: string; trigger: string; enabled: boolean; filters: Record<string, number>; steps: Step[] };
export type Workflow = WorkflowContent & { workflow_id: string; last_run?: { at: string; problem: string } | null };
export type Idea = { id: string; label: string; trigger: string; filters: Record<string, number>; steps: Step[] };
export type Catalog = { triggers: WorkflowEvent[]; actions: StepKind[]; ideas: Idea[] };
export type StepPreview = { label: string; text: string; problem: string };

export async function getCatalog(hospitalId: string): Promise<Catalog> {
  const { data } = await api.get<Catalog>(`/api/${hospitalId}/workflows/catalog`);
  return data;
}

export async function listWorkflows(hospitalId: string): Promise<Workflow[]> {
  const { data } = await api.get<{ workflows: Workflow[] }>(`/api/${hospitalId}/workflows`);
  return data.workflows;
}

/** Saves over an old one when it has an id, and makes a new one when it doesn't. */
export async function saveWorkflow(hospitalId: string, id: string | null, content: WorkflowContent): Promise<Workflow> {
  const base = `/api/${hospitalId}/workflows`;
  const { data } = id ? await api.put<{ workflow: Workflow }>(`${base}/${id}`, content) : await api.post<{ workflow: Workflow }>(base, content);
  return data.workflow;
}

export async function deleteWorkflow(hospitalId: string, id: string): Promise<true> {
  await api.delete(`/api/${hospitalId}/workflows/${id}`);
  return true;
}

export async function previewWorkflow(hospitalId: string, trigger: string, steps: Step[]): Promise<StepPreview[]> {
  const { data } = await api.post<{ steps: StepPreview[] }>(`/api/${hospitalId}/workflows/preview`, { trigger, steps });
  return data.steps;
}
