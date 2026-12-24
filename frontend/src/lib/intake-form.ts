import type { IdentityLookupResult } from "./api";
import { t } from "./i18n";
import type { InsuranceFields, MedicalInfo } from "../types";

export const CONSENT_VERSION = "1.0";

export type FollowupAnswer = { id: string; question: string; answer: string };

export type CheckIn = {
  name: string;
  medical: MedicalInfo;
  insurance: InsuranceFields | null;
  photo: File | null;
  language: string;
  consent: boolean;
  /** The same key on every try, so a retry can never check someone in twice. */
  key: string;
  record: IdentityLookupResult | null;
};

export async function checkInForm(c: CheckIn, transcript: string, answers: FollowupAnswer[], token: string | null): Promise<FormData> {
  const form = new FormData();
  form.append("patient_name", c.name.trim());
  form.append("pre_transcribed_text", transcript);
  form.append("medical_info", JSON.stringify(c.medical));
  form.append("followup_qa", JSON.stringify(answers));
  if (c.insurance) form.append("insurance_info", JSON.stringify(c.insurance));
  if (token) form.append("intake_token", token);
  form.append("idempotency_key", c.key);
  form.append("consent_granted", c.consent ? "true" : "false");
  form.append("consent_version", CONSENT_VERSION);
  form.append("preferred_language", c.language);
  // Send the matched record's id along, so the clinician opens that same record.
  const matched = c.record?.matched ? c.record.ehr_record : null;
  const recordId = matched?.fhir_id || matched?.mrn;
  if (matched && recordId) {
    form.append("ehr_fhir_id", recordId);
    form.append("ehr_match_source", matched.source || "fhir");
  }
  if (c.photo) {
    const { resizeImageIfNeeded } = await import("./image");
    form.append("image_file", await resizeImageIfNeeded(c.photo));
  }
  return form;
}

type Failure = { code?: string; response?: { status?: number; data?: { detail?: unknown } } };

export function failure(e: unknown): { status?: number; detail: string } {
  const r = (e as Failure)?.response;
  return { status: r?.status, detail: typeof r?.data?.detail === "string" ? r.data.detail : "" };
}

/** What went wrong with a check-in, in the patient's language. */
export function checkInError(e: unknown, language: string): string {
  const { status } = failure(e);
  if (status === 429) return t("error_rate_limited", language);
  // No answer at all, or the gateway gave up waiting. Trying again sends the same answers.
  if (!status || status === 502 || status === 504) return t("error_network", language);
  return t("error_generic", language);
}
