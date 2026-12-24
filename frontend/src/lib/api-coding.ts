import { api } from "./api";

// Billing codes for a visit.

export type VisitChoices = {
  setting: "outpatient" | "hospital" | "emergency";
  patient_type: string;
  problems?: string;
  data?: string;
  risk?: string;
  minutes: number | null;
};
export type VisitLevel = {
  code: string;
  level: number;
  decision_making: string | null;
  based_on: "time" | "decision_making";
  minutes_needed: number | null;
};

export async function visitLevel(hospitalId: string, choices: VisitChoices): Promise<VisitLevel> {
  const { data } = await api.post<VisitLevel>(`/api/${hospitalId}/coding/visit-level`, choices);
  return data;
}

export type CodeIdea = { code: string; name?: string; support?: string };
export type Suggestion = {
  available: boolean;
  em_ranked?: { code: string; mdm: string }[];
  icd10?: CodeIdea[];
  cpt_ranked?: CodeIdea[];
  ncci_validation?: { flags: { message: string }[] };
  modifiers?: { modifier: string; attach_to: string; reason: string; requires: string }[];
};

export async function suggestCodes(hospitalId: string, note: string, established: boolean): Promise<Suggestion> {
  const { data } = await api.post<Suggestion>(`/api/${hospitalId}/coding/suggest`, { note_text: note, established_patient: established });
  return data;
}
