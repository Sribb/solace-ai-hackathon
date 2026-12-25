import axios from "axios";
import type {
  ChosenOrders,
  ClinicianNote,
  InsuranceFields,
  IntakeResponse,
  MedicalInfo,
  PatientDetail,
  PatientEducation,
  PatientSummary,
  Prescription,
  PrescriptionSuggestion,
  PublicPatient,
  RefinedTriage,
  TranscribeResponse,
  Vitals,
} from "../types";

// If VITE_API_BASE_URL is empty, axios uses relative URLs — served same-origin
// via Vite's proxy. Set explicitly only when you need to bypass the proxy.
const BASE_URL =
  import.meta.env.VITE_API_BASE_URL !== undefined && import.meta.env.VITE_API_BASE_URL !== ""
    ? import.meta.env.VITE_API_BASE_URL
    : "";

export const api = axios.create({
  baseURL: BASE_URL,
  timeout: 120_000,
});

// Attach Bearer token on every request. Reads localStorage first (primary store)
// then sessionStorage (legacy fallback). This is the ONLY auth mechanism —
// legacy X-Clinician-PIN has been removed.
api.interceptors.request.use((config) => {
  try {
    const raw =
      localStorage.getItem("solace.session.v1") ??
      sessionStorage.getItem("solace.session.v1");
    if (raw) {
      const sess = JSON.parse(raw);
      if (sess?.token) {
        config.headers = config.headers ?? {};
        (config.headers as Record<string, string>).Authorization = `Bearer ${sess.token}`;
      }
    }
  } catch {
    /* ignore */
  }
  return config;
});

export async function postTranscribe(hospitalId: string, form: FormData): Promise<TranscribeResponse> {
  const { data } = await api.post<TranscribeResponse>(`/api/${hospitalId}/transcribe`, form, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return data;
}

export async function postIntake(hospitalId: string, form: FormData): Promise<IntakeResponse> {
  const { data } = await api.post<IntakeResponse>(`/api/${hospitalId}/intake`, form, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return data;
}

export async function postPainFlag(hospitalId: string, patientId: string): Promise<void> {
  await api.post(`/api/${hospitalId}/pain-flag`, { patient_id: patientId });
}

export async function acknowledgePainFlag(
  hospitalId: string,
  patientId: string,
): Promise<void> {
  await api.post(
    `/api/${hospitalId}/pain-flag/acknowledge`,
    { patient_id: patientId },
  );
}

export async function getPatients(
  hospitalId: string,
  status: "waiting" | "all" = "waiting"
): Promise<{ patients: PatientSummary[] }> {
  const { data } = await api.get(`/api/${hospitalId}/patients`, {
    params: { status },
  });
  return data;
}

export async function getPatientDetail(
  hospitalId: string,
  patientId: string,
): Promise<PatientDetail> {
  const { data } = await api.get<PatientDetail>(`/api/${hospitalId}/patients/${patientId}`);
  return data;
}

export async function markSeen(
  hospitalId: string,
  patientId: string,
  clinicianName: string
): Promise<void> {
  await api.patch(
    `/api/${hospitalId}/patients/${patientId}/resolve`,
    { clinician_name: clinicianName },
  );
}

export async function scanInsurance(
  hospitalId: string,
  imageFile: File,
  consentGranted = true,
): Promise<{ success: boolean; fields?: InsuranceFields; error?: string }> {
  const form = new FormData();
  form.append("image_file", imageFile);
  form.append("consent_granted", consentGranted ? "true" : "false");
  const { data } = await api.post(`/api/${hospitalId}/scan-insurance`, form, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return data;
}

export async function listPrescriptions(
  hospitalId: string,
  patientId: string,
): Promise<Prescription[]> {
  const { data } = await api.get(`/api/${hospitalId}/patients/${patientId}/prescriptions`);
  return data.prescriptions || [];
}

export async function suggestPrescriptions(
  hospitalId: string,
  patientId: string,
): Promise<PrescriptionSuggestion[]> {
  const { data } = await api.post(
    `/api/${hospitalId}/patients/${patientId}/prescriptions/suggest`,
    {},
  );
  return data.suggestions || [];
}

export async function saveChosenOrders(hospitalId: string, patientId: string, orders: string[]): Promise<ChosenOrders> {
  const { data } = await api.put<{ chosen_orders: ChosenOrders }>(`/api/${hospitalId}/patients/${patientId}/orders`, { orders });
  return data.chosen_orders;
}

export async function createPrescription(
  hospitalId: string,
  patientId: string,
  body: Partial<Prescription> & { drug: string; warnings_read?: boolean }
): Promise<Prescription> {
  const { data } = await api.post(
    `/api/${hospitalId}/patients/${patientId}/prescriptions`,
    body,
  );
  return data.prescription;
}

export async function createNote(
  hospitalId: string,
  patientId: string,
  text: string,
  author = "Clinician"
): Promise<ClinicianNote> {
  const { data } = await api.post(
    `/api/${hospitalId}/patients/${patientId}/notes`,
    { text, author },
  );
  return data.note;
}

export async function publishPatientSummary(
  hospitalId: string,
  patientId: string,
  noteId?: string
): Promise<PatientEducation> {
  const { data } = await api.post(
    `/api/${hospitalId}/patients/${patientId}/publish-summary`,
    noteId ? { note_id: noteId } : {},
  );
  return data.summary;
}

export async function getPublicPatient(
  hospitalId: string,
  patientId: string
): Promise<PublicPatient> {
  const { data } = await api.get<PublicPatient>(
    `/api/${hospitalId}/public-patients/${patientId}`
  );
  return data;
}

export type EHRRecord = {
  mrn: string;
  fhir_id?: string;
  /** What the hospital's system failed to send. An empty list with its name here is unknown, not empty. */
  missing?: ("allergies" | "medications" | "conditions" | "prior_visits")[];
  /** Lists too long to show in full. */
  partial?: ("allergies" | "medications" | "conditions")[];
  hospital_id: string;
  name: string;
  dob: string;
  sex: string;
  height_cm: number | null;
  weight_kg: number | null;
  bmi: number | null;
  blood_type: string | null;
  primary_care_provider: string | null;
  insurance: string | null;
  emergency_contact: string | null;
  allergies: string[];
  medications: string[];
  conditions: string[];
  family_history: string[];
  immunizations: string[];
  social_history: string | null;
  prior_visits: {
    date: string;
    type: string;
    facility: string;
    chief_complaint: string;
    disposition: string;
    note: string;
  }[];
};

/** Allergies that only the hospital's record has, and ones only the patient told us about. */
export type AllergyGaps = { not_said: string[]; not_in_record: string[] };

export type EHRLookupResult = {
  record: EHRRecord | null;
  allergies_to_ask_about?: AllergyGaps | null;
  reason?: string;
  match_method?: string;
};

export async function lookupEHR(
  hospitalId: string,
  patientId: string
): Promise<EHRLookupResult> {
  const { data } = await api.get<EHRLookupResult>(
    `/api/${hospitalId}/ehr/lookup-by-patient/${patientId}`
  );
  return data;
}

export async function startIntake(
  hospitalId: string
): Promise<{ token: string; expires_at: number }> {
  const { data } = await api.post(`/api/${hospitalId}/start-intake`);
  return data;
}

export type SignedIn = {
  token: string;
  clinician_id: string;
  name: string;
  role: string;
  hospital_id: string;
  expires_at: number;
};

/** The first step worked, and the server wants a code from their phone before it lets them in. */
export type SecondStep = {
  needs: "code" | "setup";
  ticket: string;
  /** Setting up only: the key to type in, and the same key as a square code (rows of 1 and 0). */
  key?: string;
  qr?: string[];
};

export const needsSecondStep = (r: SignedIn | SecondStep): r is SecondStep => "needs" in r;

export async function finishSignIn(
  hospitalId: string,
  ticket: string,
  code: string,
): Promise<SignedIn & { recovery_codes?: string[] }> {
  const { data } = await api.post(`/api/${hospitalId}/auth/second-step`, { ticket, code });
  return data;
}

export async function loginClinician(
  hospitalId: string,
  clinicianName: string,
  pin: string
): Promise<SignedIn | SecondStep> {
  const { data } = await api.post(`/api/${hospitalId}/auth/login`, {
    clinician_name: clinicianName,
    pin,
  });
  return data;
}

// Passwordless sign-in. Step 1: email a single-use link. The response is
// intentionally generic (no account-enumeration) and may carry `dev_link` in
// local/sandbox mode so the flow is followable without a real mailbox.
export async function requestMagicLink(
  hospitalId: string,
  email: string,
): Promise<{ status: string; message: string; dev_link?: string }> {
  const { data } = await api.post(`/api/${hospitalId}/auth/magic/request`, { email });
  return data;
}

// Step 2: redeem the token from the emailed link for a session.
export async function verifyMagicLink(
  hospitalId: string,
  token: string,
): Promise<SignedIn | SecondStep> {
  const { data } = await api.post(`/api/${hospitalId}/auth/magic/verify`, { token });
  return data;
}

/** Public demo only: put the made-up patients back if theirs have expired. */
export async function refillDemo(hospitalId: string): Promise<void> {
  await api.post(`/api/${hospitalId}/admin/demo-samples`);
}

export async function resetDemo(
  hospitalId: string,
): Promise<{ deleted_test_patients: string[]; cleared_canonical_patients: string[] }> {
  const { data } = await api.post(
    `/api/${hospitalId}/admin/reset-demo`,
    {},
  );
  return data;
}

// --- SMS ------------------------------------------------------------------------------

export async function sendDischargeSMS(
  hospitalId: string,
  patientId: string,
  phoneOverride?: string
): Promise<{ success: boolean; reason?: string; message?: string }> {
  const { data } = await api.post(
    `/api/${hospitalId}/sms/discharge`,
    { patient_id: patientId, ...(phoneOverride ? { phone: phoneOverride } : {}) },
  );
  return data;
}

export async function sendCareInstructionsSelfServe(
  hospitalId: string,
  patientId: string,
  phone: string
): Promise<{ success: boolean; reason?: string; message?: string }> {
  const { data } = await api.post(`/api/${hospitalId}/sms/care-instructions`, {
    patient_id: patientId,
    phone,
  });
  return data;
}

// --- Identity / ID scan ---------------------------------------------------------------

export type IdFields = {
  first_name: string;
  last_name: string;
  dob: string;
  license_number: string;
  issuing_state: string;
  address: string;
  city: string;
  state: string;
  zip: string;
  expiry: string;
  sex: string;
};

/** Only ever called after the patient agrees to have the photo read. */
export async function scanID(
  hospitalId: string,
  imageFile: File
): Promise<{ success: boolean; fields?: IdFields; error?: string }> {
  const form = new FormData();
  form.append("image_file", imageFile);
  form.append("consent_granted", "true");
  const { data } = await api.post(`/api/${hospitalId}/scan-id`, form, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return data;
}

/** Whether the hospital knows this person. Their history comes only with the right phone digits. */
export type IdentityLookupResult = {
  matched: boolean;
  can_show_history?: boolean;
  prefill?: Pick<MedicalInfo, "age" | "sex" | "allergies" | "medications" | "conditions"> | null;
};

export type IdentityLookupBody = {
  intake_token: string;
  first_name: string;
  last_name: string;
  dob: string;
  phone_last4?: string;
};

export async function identityLookup(
  hospitalId: string,
  body: IdentityLookupBody,
): Promise<IdentityLookupResult> {
  const { data } = await api.post<IdentityLookupResult>(
    `/api/${hospitalId}/identity/lookup`,
    body,
  );
  return data;
}

// --- Voice agent ----------------------------------------------------------------------

export type VoiceTurnResponse = {
  call_id: string;
  say: string;
  audio_url: string | null;
  tool?: string | null;
  escalate?: "human" | "911" | null;
};

export async function voiceSimulatorStart(
  hospitalId: string,
  language: string
): Promise<VoiceTurnResponse> {
  const { data } = await api.post<VoiceTurnResponse>(`/api/voice/simulator/start`, {
    hospital_id: hospitalId,
    language,
  });
  return data;
}

export async function voiceSimulatorTurn(
  callId: string,
  text: string
): Promise<VoiceTurnResponse> {
  const { data } = await api.post<VoiceTurnResponse>(`/api/voice/simulator/turn`, {
    call_id: callId,
    text,
  });
  return data;
}

export async function voiceSimulatorEnd(callId: string, disposition = "ended_by_user"): Promise<void> {
  await api.post(`/api/voice/simulator/end`, { call_id: callId, disposition });
}

export async function refineTriage(
  hospitalId: string,
  patientId: string,
  vitals: Vitals,
): Promise<RefinedTriage> {
  const { data } = await api.post<{ success: boolean; refinement: RefinedTriage; applied_at: string }>(
    `/api/${hospitalId}/patients/${patientId}/refine-triage`,
    vitals,
  );
  return data.refinement;
}

// ============================================================================
// Wave 1+2 — Clinician AI surface
// ============================================================================

export type ScribeSegment = { id: number; speaker: string; begin_ms: number; end_ms: number; content: string };
export type ScribeSection = { name: string; summary: { text: string; evidence_segments: number[] }[] };

export type DdxItem = {
  diagnosis: string;
  icd10: string;
  weight: number;
  supporting: string[];
  refuting: string[];
  must_not_miss: boolean;
};
export type DdxResult = {
  differential: DdxItem[];
  red_flags: { diagnosis: string; icd10: string }[];
};

export async function ddxV2(
  hospitalId: string,
  body: { transcript: string; chief_complaint?: string; specialty?: string; medical_info?: Partial<MedicalInfo>; vitals?: Partial<Vitals> }
): Promise<DdxResult> {
  const { data } = await api.post<DdxResult>(`/api/${hospitalId}/ddx/v2`, body);
  return data;
}

// ---- Hospital workspace provisioning ----------------------------------------
export type ProvisionedHospital = {
  hospital_id: string;
  slug: string;
  name: string;
  onboarded?: boolean;
  admin_invited?: boolean;
  admin_dev_link?: string; // local/sandbox only
  clinician_path: string;
  patient_path: string;
  clinician_url: string;
  patient_url: string;
};

export async function provisionHospital(
  name: string,
  requestedSlug?: string,
  adminEmail?: string,
  adminName?: string,
): Promise<ProvisionedHospital> {
  const { data } = await api.post<ProvisionedHospital>("/hospitals/provision", {
    name,
    requested_slug: requestedSlug || undefined,
    admin_email: adminEmail || undefined,
    admin_name: adminName || undefined,
  });
  return data;
}

// ---- Onboarding wizard + team management (admin) ----------------------------
export type OnboardingStatus = {
  hospital_id: string;
  name: string;
  onboarded: boolean;
  team_size: number;
  pending_requests: number;
  patient_url: string;
};

export type CareTeamMember = {
  clinician_id: string;
  name: string;
  email: string;
  role: string;
  last_login_at: string | null;
};

export type AccessRequest = {
  request_id: string;
  email: string;
  name: string;
  note?: string;
  created_at: string;
};

export async function getOnboarding(hospitalId: string): Promise<OnboardingStatus> {
  const { data } = await api.get(`/api/${hospitalId}/onboarding`);
  return data;
}

export async function completeOnboarding(hospitalId: string): Promise<{ status: string }> {
  const { data } = await api.post(`/api/${hospitalId}/onboarding/complete`);
  return data;
}

export async function inviteTeammate(
  hospitalId: string,
  email: string,
  name: string,
  role: string,
): Promise<{ status: string; email: string; role: string; dev_link?: string }> {
  const { data } = await api.post(`/api/${hospitalId}/invites`, { email, name, role });
  return data;
}

export async function listCareTeam(hospitalId: string): Promise<{ members: CareTeamMember[]; count: number }> {
  const { data } = await api.get(`/api/${hospitalId}/care-team`);
  return data;
}

/** For a lost phone. They're signed out, and connect a new phone at their next sign-in. */
export async function resetSecondStep(hospitalId: string, clinicianId: string): Promise<void> {
  await api.post(`/api/${hospitalId}/care-team/${clinicianId}/reset-second-step`);
}

/** For someone who left. They're signed out everywhere and can't sign in again. */
export async function removeTeammate(hospitalId: string, clinicianId: string): Promise<void> {
  await api.delete(`/api/${hospitalId}/care-team/${clinicianId}`);
}

export async function listAccessRequests(hospitalId: string): Promise<{ requests: AccessRequest[] }> {
  const { data } = await api.get(`/api/${hospitalId}/access-requests`);
  return data;
}

export async function approveAccessRequest(
  hospitalId: string,
  requestId: string,
): Promise<{ status: string; email: string; dev_link?: string }> {
  const { data } = await api.post(`/api/${hospitalId}/access-requests/${requestId}/approve`);
  return data;
}

export async function denyAccessRequest(hospitalId: string, requestId: string): Promise<{ status: string }> {
  const { data } = await api.post(`/api/${hospitalId}/access-requests/${requestId}/deny`);
  return data;
}
