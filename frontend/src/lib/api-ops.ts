import { api } from "./api";

/** Everything on the Operations page, apart from messages and results. */

async function post<T>(hospitalId: string, path: string, body: unknown): Promise<T> {
  const { data } = await api.post<T>(`/api/${hospitalId}${path}`, body);
  return data;
}

// --- Finding patients ---------------------------------------------------------------

export type PatientQuery = {
  text?: string;
  age_min?: number;
  age_max?: number;
  language?: string;
  max_esi?: number;
  include_seen?: boolean;
};

export type FoundPatient = {
  patient_id: string;
  name: string;
  age: number | null;
  esi_level: number;
  language: string;
  status: string;
  conditions: string[];
  medications: string[];
  why: string[];
};

export type PatientSearchResult = { count: number; searched: number; left_out_no_age: number; patients: FoundPatient[] };

export const searchPatients = (hospitalId: string, query: PatientQuery) =>
  post<PatientSearchResult>(hospitalId, "/cohort/query", query);

// --- Sepsis bundle ------------------------------------------------------------------

export type SepsisBundleInput = {
  sepsis_recognition_iso: string;
  lactate_drawn_iso?: string;
  initial_lactate_value?: number;
  blood_cultures_drawn_iso?: string;
  antibiotics_given_iso?: string;
  fluids_started_iso?: string;
  fluids_dose_ml_per_kg?: number;
  vasopressors_started_iso?: string;
  hypotension?: boolean;
  persistent_hypotension_after_fluids?: boolean;
};

export type SepsisBundle = {
  deadline_iso: string;
  elements: { id: string; name: string; completed: boolean; minutes: number | null; required?: boolean; why_not?: string }[];
  all_complete: boolean;
};

export const checkSepsisBundle = (hospitalId: string, body: SepsisBundleInput) =>
  post<SepsisBundle>(hospitalId, "/sepsis/bundle/evaluate", body);

// --- Visit history and rounds -------------------------------------------------------

export type VisitNote = { date: string; chief_complaint: string; note_text: string };

export type VisitHistory = {
  available: boolean;
  narrative_summary: string;
  threads: { thread_id: string; chief_complaint: string; trajectory: string; summary: string }[];
};

export const joinVisits = (hospitalId: string, notes: VisitNote[]) => post<VisitHistory>(hospitalId, "/encounter/stitch", { notes });

export type Rounds = {
  available: boolean;
  patients: {
    patient_label: string;
    team_decisions: (string | { decision?: string })[];
    action_items: { action: string; owner?: string; by_when?: string }[];
    ipass?: { patient_summary?: string };
  }[];
  team_followups: (string | { action?: string })[];
};

export const readRounds = (hospitalId: string, transcript: string) => post<Rounds>(hospitalId, "/encounter/huddle", { transcript });

// --- Phone triage -------------------------------------------------------------------

export type TriageProtocol = {
  protocol: string;
  chief_complaint: string;
  questions: { key: string; prompt: string }[];
};

export type TriageAdvice = {
  disposition: string;
  reason: string;
  sla: string;
  instructions: string;
  red_flags_triggered: { key: string; prompt: string }[];
};

export async function listProtocols(hospitalId: string): Promise<TriageProtocol[]> {
  const { data } = await api.get<{ protocols: TriageProtocol[] }>(`/api/${hospitalId}/nurse-triage/protocols`);
  return data.protocols;
}

export const triageCall = (hospitalId: string, protocol: string, answers: Record<string, boolean>) =>
  post<TriageAdvice>(hospitalId, "/nurse-triage/evaluate", { protocol_key: protocol, answers });

// --- Records from other hospitals ---------------------------------------------------

export type OutsideRecord = {
  patient: { name: string; dob: string; sex: string };
  outside_facilities: { name: string; city: string }[];
  conditions: { icd10: string; display: string; first_documented?: string }[];
  medications: { name: string; last_filled?: string }[];
  allergies: { substance: string; reaction?: string; severity?: string }[];
  recent_visits: { date: string; type: string; facility: string; reason: string }[];
  immunizations: { name: string; date: string }[];
};

export type OutsideRecordResult = { found?: boolean; synthetic?: boolean; reason?: string; error?: string; record?: OutsideRecord };

export const findOutsideRecords = (hospitalId: string, name: string, dob: string) =>
  post<OutsideRecordResult>(hospitalId, "/tefca/query", { patient_name: name, patient_dob: dob, consent_attestation: true });

// --- Video visits -------------------------------------------------------------------

export type VideoLink = { provider: string; url: string; patient_can_join: boolean; patient_message?: string };

export const makeVideoLink = (hospitalId: string, body: { provider: string; room?: string; passcode?: string; subject?: string }) =>
  post<VideoLink>(hospitalId, "/telehealth/session", body);

// --- HL7 messages -------------------------------------------------------------------

export type Hl7Input = {
  note_text: string;
  mrn: string;
  family_name: string;
  given_name: string;
  dob: string;
  sex: string;
  provider_family?: string;
  provider_given?: string;
  npi?: string;
  receiving_app?: string;
  receiving_facility?: string;
  encounter_id?: string;
};

export const renderHl7 = (hospitalId: string, body: Hl7Input) => post<{ hl7_message: string }>(hospitalId, "/hl7/mdm/render", body);

// --- Social needs -------------------------------------------------------------------

export type SocialNeed = { domain: string; resource_category: string; z_code: string; z_label: string; urgent: boolean };

export type SocialScreen = {
  positive_domains: string[];
  risk_count: number;
  risk_level: string;
  urgent: boolean;
  icd10_z_codes: { domain: string; code: string; label: string }[];
  needs: SocialNeed[];
};

export const screenSocialNeeds = (hospitalId: string, answers: Record<string, boolean>) =>
  post<SocialScreen>(hospitalId, "/sdoh/screen", { answers });

export type SocialReferral = {
  referral_id: string;
  domain: string;
  resource_category: string;
  target_organization: string | null;
  status: string;
  urgent: boolean;
};

export const createReferrals = async (hospitalId: string, screen: SocialScreen, patientId: string, consent: boolean) =>
  (await post<{ referrals: SocialReferral[] }>(hospitalId, "/sdoh/referrals", { screen_result: screen, patient_ref: patientId, consent })).referrals;

// --- Care gaps ----------------------------------------------------------------------

export type CareGap = {
  measure: string;
  name: string;
  description: string;
  action: string;
  icd10: string;
  priority: string;
  last_done: string | null;
};

export type CareGaps = { patient_age: number | null; total_open_gaps: number; gaps: CareGap[]; headline: string };

export async function getCareGaps(hospitalId: string, patientId: string): Promise<CareGaps> {
  const { data } = await api.get<CareGaps>(`/api/${hospitalId}/care-gaps/${patientId}/sidebar`, { params: { limit: 20 } });
  return data;
}

// --- Missed appointments ------------------------------------------------------------

export type MissedRisk = { no_show_probability: number; tier: "low" | "medium" | "high"; caveat: string };

export const predictMissed = (
  hospitalId: string,
  body: { appointment_iso: string; prior_no_shows: number; prior_completed: number; visit_type: string; booking_lead_days: number; has_phone: boolean },
) => post<MissedRisk>(hospitalId, "/no-show/predict", body);

export type ReminderPlan = { reminders: { offset_hours: number; channel: string; send_iso: string; due: boolean }[] };

export const planReminders = (hospitalId: string, tier: string, appointmentIso: string) =>
  post<ReminderPlan>(hospitalId, "/no-show/reminder-plan", { tier, appointment_iso: appointmentIso });

export type MissedFairness = {
  n_records: number;
  by_group: Record<string, { n: number; mean_no_show_probability: number; high_risk_share: number }>;
  max_risk_gap: number;
  max_risk_gap_groups: string[];
  flag: boolean;
};

export const checkMissedFairness = (hospitalId: string, records: Record<string, unknown>[]) =>
  post<MissedFairness>(hospitalId, "/no-show/equity-audit", { records, group_key: "group" });
