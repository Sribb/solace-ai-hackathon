import { api } from "./api";

/** Everything on the Clinical tools page, plus the record-system calls the chart uses. */

async function post<T>(hospitalId: string, path: string, body: unknown): Promise<T> {
  const { data } = await api.post<T>(`/api/${hospitalId}${path}`, body);
  return data;
}

// --- Evidence -----------------------------------------------------------------------

export type EvidenceSnippet = { index: number; title: string; body: string; source: string; year: number; url: string };
export type EvidenceAnswer = { snippets: EvidenceSnippet[]; answer: string; key_recommendations: string[]; uncertainty: string };

export const askEvidence = (hospitalId: string, question: string) => post<EvidenceAnswer>(hospitalId, "/evidence/answer", { question, k: 5 });

export type PlanCheck = {
  /** "unchecked" when there is no AI to compare the plan with the guidelines. */
  verdict: "supported" | "partial" | "unsupported" | "unchecked";
  rationale: string;
  supporting_evidence: EvidenceSnippet[];
};

export const checkPlan = (hospitalId: string, recommendation: string, context: string) =>
  post<PlanCheck>(hospitalId, "/evidence/ground", { recommendation, context });

// --- Early warning scores -----------------------------------------------------------

export type WarningScore = {
  score: number;
  band: string;
  action: string;
  contributions: { feature: string; points: number; why: string }[];
};

export type VitalSet = {
  hr?: number;
  rr?: number;
  temp_c?: number;
  sbp?: number;
  spo2?: number;
  wbc?: number;
  lactate?: number;
  mental_status?: string;
  on_oxygen?: boolean;
  suspected_infection?: boolean;
};

export const scoreSepsis = (hospitalId: string, vitals: VitalSet) => post<WarningScore>(hospitalId, "/ews/sepsis", vitals);

export const scoreChange = (
  hospitalId: string,
  body: {
    vitals_now: VitalSet;
    vitals_4h_ago: VitalSet;
    new_oxygen_requirement: boolean;
    gcs_drop_at_least_2: boolean;
    new_arrhythmia: boolean;
  },
) => post<WarningScore>(hospitalId, "/ews/deterioration", body);

// --- Medicare risk coding -----------------------------------------------------------

export type RiskCondition = {
  icd10: string;
  display: string;
  description: string;
  last_documented_year: number | null;
  status: "done" | "needs_note" | "covered" | "not_counted";
  covered_by?: string;
  categories: { number: string; label: string; factor: number }[];
  evidence: { found: string[]; missing: string[] };
};

export type RiskReview = {
  current_year: number;
  source: string;
  conditions: RiskCondition[];
  written_up_weight: number;
  still_open_weight: number;
  mentioned_in_notes: { icd10: string; description: string; quote: string }[];
};

export const reviewRiskCodes = (
  hospitalId: string,
  conditions: { icd10: string; display: string; last_documented_year?: number }[],
  notes: string,
) => post<RiskReview>(hospitalId, "/hcc/evaluate", { conditions, prior_notes: notes.trim() ? [notes] : [] });

export async function findDiagnosis(hospitalId: string, q: string): Promise<{ icd10: string; description: string }[]> {
  const { data } = await api.get(`/api/${hospitalId}/hcc/codes`, { params: { q } });
  return data.codes;
}

// --- Handoffs -----------------------------------------------------------------------

export type Handoff = { rendered_text: string; context_gaps: string[]; ai_generated: boolean };

export const writeSignOut = (hospitalId: string, patientId: string) => post<Handoff>(hospitalId, "/handoff/ipass", { patient_id: patientId });

export const writeConsult = (hospitalId: string, patientId: string, specialty: string, reason: string) =>
  post<Handoff>(hospitalId, "/handoff/sbar", { patient_id: patientId, consult_specialty: specialty, reason });

// --- The hospital's record system ---------------------------------------------------

export type EhrVendorStatus = { vendor: string; backend: string; adapter_available: boolean; online: boolean; configured: boolean };

export async function ehrVendorStatus(hospitalId: string): Promise<EhrVendorStatus> {
  const { data } = await api.get<EhrVendorStatus>(`/api/${hospitalId}/ehr/vendor-status`);
  return data;
}

/** A FHIR record. Only its type is guaranteed. */
export type FhirResource = { resourceType: string; [key: string]: unknown };

export type EhrWriteBackResult = {
  ok: boolean;
  vendor?: string;
  stored?: string;
  id?: string;
  url?: string;
  dry_run?: boolean;
  resource_type?: string;
  /** From a preview: the item in the form this record system files, which may not look like ours. */
  sends?: FhirResource;
};

export const ehrWriteBack = (hospitalId: string, patientId: string, resource: FhirResource) =>
  post<EhrWriteBackResult>(hospitalId, "/ehr/write-back", { resource, patient_id: patientId });

/** What pressing Save would send, without sending it. */
export const ehrPreview = (hospitalId: string, patientId: string, resource: FhirResource) =>
  post<EhrWriteBackResult>(hospitalId, "/ehr/write-back", { resource, patient_id: patientId, dry_run: true });

/** Ties a chart to a record in the hospital's system. A blank id takes the link off. */
export const linkRecord = (hospitalId: string, patientId: string, fhirId: string) =>
  post<{ patient_id: string; ehr_fhir_id: string | null }>(hospitalId, "/ehr/link", { patient_id: patientId, fhir_id: fhirId });

export type PatientMatchQuery = { given?: string; family?: string; birth_date?: string; gender?: string; phone?: string; mrn?: string };

export type PatientMatchResult = {
  status: "matched" | "needs_review" | "no_match";
  confidence: number;
  reason: string;
  patient: FhirResource | null;
};

export const ehrPatientMatch = (hospitalId: string, query: PatientMatchQuery, candidates: FhirResource[]) =>
  post<PatientMatchResult>(hospitalId, "/ehr/patient-match", { query, candidates });

// --- Order safety -------------------------------------------------------------------

export type Orders = { labs: string[]; imaging: string[]; monitoring: string[]; consults: string[] };

export type OrderSafety = {
  contraindications: { order: string; section: string; severity: string; reason: string }[];
  has_critical_contraindication: boolean;
};

export const checkOrders = (
  hospitalId: string,
  body: { orders: Partial<Orders>; medical_info: { allergies: string[]; medications: string[]; conditions: string[]; pregnant?: boolean; age?: number } },
) => post<OrderSafety>(hospitalId, "/workup/safety-check", body);

// --- Discharge plan -----------------------------------------------------------------

export type DischargePlan = {
  language: string;
  sections: { key: string; title: string; body: string[] }[];
  tiered_precautions: { tiers: Record<string, string[]>; labels: Record<string, string> };
  follow_up_text: string;
  ai_generated: boolean;
};

export const writeDischarge = (
  hospitalId: string,
  body: { patient_id?: string; condition: string; clinician_note: string; follow_up: string; patient_language: string },
) => post<DischargePlan>(hospitalId, "/discharge/detailed-plan", body);

// --- Fairness -----------------------------------------------------------------------

export type FairnessResult = {
  count: number;
  strata: Record<string, { groups: { group: string; n: number; mean_score: number; high_band_rate: number; flagged: boolean; underpowered: boolean }[] }>;
  flags: unknown[];
  fair: boolean;
};

export const checkScoreFairness = (hospitalId: string, cohort: Record<string, unknown>[], strata: string[]) =>
  post<FairnessResult>(hospitalId, "/early-warning/bias-audit", { cohort, strata });
