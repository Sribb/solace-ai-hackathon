import { api } from "./api";

/** Abnormal results: spot them, tell the patient, and keep each one open until it is closed. */

export type LabResult = { name: string; value: number | string; unit?: string; ref_range?: string };

export type AbnormalResult = LabResult & {
  severity: "critical" | "abnormal";
  direction: "high" | "low" | "";
  reason: string;
};

export type ResultState = "outstanding" | "communicated" | "acknowledged" | "dismissed";

export type TrackedResult = {
  closure_id: string;
  patient_id: string;
  patient_name: string;
  state: ResultState;
  result: AbnormalResult;
  created_at: number;
  updated_at: number;
  patient_message: string | null;
  history: { state: ResultState; at: number; actor: string; note: string }[];
  open: boolean;
  overdue: boolean;
};

export type ResultSummary = { open: number; not_told: number; critical_open: number; overdue: number; closed: number };

export async function detectAbnormal(hospitalId: string, results: LabResult[]): Promise<{ checked: number; abnormal_results: AbnormalResult[] }> {
  const { data } = await api.post(`/api/${hospitalId}/results/detect-abnormal`, { results });
  return data;
}

export async function draftResultMessage(hospitalId: string, result: AbnormalResult, language: string): Promise<string> {
  const { data } = await api.post<{ drafts: { message: string }[] }>(`/api/${hospitalId}/results/review`, {
    abnormal_results: [result],
    language,
  });
  return data.drafts[0]?.message ?? "";
}

export async function trackResult(hospitalId: string, patientId: string, result: AbnormalResult): Promise<TrackedResult> {
  const { data } = await api.post<TrackedResult>(`/api/${hospitalId}/results/closures`, { patient_id: patientId, result });
  return data;
}

export async function listTracked(hospitalId: string, patientId?: string): Promise<{ results: TrackedResult[]; summary: ResultSummary }> {
  const { data } = await api.get(`/api/${hospitalId}/results/closures`, { params: patientId ? { patient_id: patientId } : {} });
  return data;
}

export async function advanceResult(
  hospitalId: string,
  closureId: string,
  body: { to_state: ResultState; note?: string; patient_message?: string },
): Promise<TrackedResult> {
  const { data } = await api.post<TrackedResult>(`/api/${hospitalId}/results/closures/${closureId}/advance`, body);
  return data;
}
