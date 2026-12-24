import type { DifferentialEntry, PatientDetail } from "../types";

/**
 * Causes someone or something actually judged likely for this patient, most likely first.
 * The fixed "don't miss these" list is not that, so it can never fill in a diagnosis.
 */
export function rankedCauses(patient: PatientDetail): DifferentialEntry[] {
  return (patient.differential ?? []).filter((d) => d.likelihood !== "unranked");
}

/** The newest note a clinician saved on this chart, or "" when there is none. */
export function latestNote(patient: PatientDetail): string {
  return [...(patient.notes ?? [])].sort((a, b) => b.created_at.localeCompare(a.created_at))[0]?.text ?? "";
}

/**
 * What the chart already says, in the names the letter and handout writers look for.
 * Blank facts are left out, so they stay blank on the page instead of reading "null".
 */
export function buildChartContext(patient: PatientDetail, clinicianName = ""): Record<string, unknown> {
  const info = patient.medical_info;
  const known = (list: string[] | undefined) => (list ?? []).filter((x) => x && x.toLowerCase() !== "none");
  const differential = rankedCauses(patient);
  const conditions = known(info?.conditions);

  const facts: Record<string, unknown> = {
    patient_name: patient.name,
    patient_age: info?.age,
    patient_sex: info?.sex,
    provider_name: clinicianName,
    diagnosis: differential[0]?.diagnosis || conditions[0],
    icd10: differential[0]?.icd10,
    diagnoses: differential.map((d) => d.diagnosis).filter(Boolean),
    conditions,
    medications: [...known(info?.medications), ...(patient.prescriptions ?? []).map((p) => p.drug).filter(Boolean)],
    allergies: known(info?.allergies),
    visit_date: patient.created_at,
    last_visit_summary: latestNote(patient) || patient.clinical_scribe_note || patient.clinician_prebrief,
    disposition: patient.disposition?.disposition,
    return_precautions: patient.disposition?.return_precautions,
  };
  return Object.fromEntries(Object.entries(facts).filter(([, v]) => v != null && v !== "" && !(Array.isArray(v) && v.length === 0)));
}

/** The same facts as a short paragraph, for tools that read text. */
export function chartInWords(patient: PatientDetail): string {
  const c = buildChartContext(patient);
  const list = (key: string) => (c[key] as string[] | undefined)?.join(", ");
  return [
    c.patient_age != null && `Age: ${c.patient_age}`,
    c.patient_sex && `Sex: ${c.patient_sex}`,
    list("conditions") && `Conditions: ${list("conditions")}`,
    list("medications") && `Medicines: ${list("medications")}`,
    list("allergies") && `Allergies: ${list("allergies")}`,
  ]
    .filter(Boolean)
    .join(". ");
}
