import { api } from "./api";

/** Refills and prior authorization. Messages are in api-messages, results in api-results. */

export type RefillFacts = {
  medication: string;
  last_visit_iso?: string;
  relevant_lab_iso?: string;
  relevant_lab_value?: number;
  on_anticoagulant?: boolean;
  recent_hospitalization?: boolean;
};

export type RefillAnswer = {
  decision: "protocol_approved" | "needs_visit" | "needs_labs" | "physician_required";
  reason: string;
  check_first: string;
  patient_message: string;
  medicine: string;
  lab: string;
};

export async function checkRefill(hospitalId: string, facts: RefillFacts): Promise<RefillAnswer> {
  const { data } = await api.post<RefillAnswer>(`/api/${hospitalId}/refills/triage`, facts);
  return data;
}

export type PriorAuthOrder = {
  note_text: string;
  diagnosis: string;
  icd10: string;
  requested_service: string;
  cpt_or_hcpcs_or_ndc: string;
  urgency: string;
  prior_treatments: { name: string; dates: string; outcome: string }[];
  patient: { name: string; dob: string; sex: string; member_id: string };
  payer: { name: string; plan: string };
  provider: { name: string; npi: string };
};

export type Gap = { field: string; message: string; fix: string };
export type PageSection = { heading: string; body: string };
export type PriorAuthResult = {
  /** Handed back as it came when an appeal is written. */
  packet: Record<string, unknown>;
  check: { ready_to_submit: boolean; blockers: Gap[]; warnings: Gap[] };
  document: { title: string; sections: PageSection[] };
  electronic: Record<string, unknown>;
};

export async function buildPriorAuth(hospitalId: string, order: PriorAuthOrder): Promise<PriorAuthResult> {
  const { data } = await api.post<PriorAuthResult>(`/api/${hospitalId}/pa/packet`, order);
  return data;
}

export type AppealRequest = { packet: Record<string, unknown>; denial_reason: string; denial_date?: string; additional_context?: string };
export type Appeal = { letter: { full_text: string }; rebuttal_points: string[]; additional_evidence_requested: string[] };

export async function writeAppeal(hospitalId: string, request: AppealRequest): Promise<Appeal> {
  const { data } = await api.post<Appeal>(`/api/${hospitalId}/pa/appeal`, request);
  return data;
}

export async function pagesAsPdf(hospitalId: string, sections: PageSection[]): Promise<Blob> {
  const { data } = await api.post<Blob>(`/api/${hospitalId}/documents/pdf`, { sections }, { responseType: "blob" });
  return data;
}
