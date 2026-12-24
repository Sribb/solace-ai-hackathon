import { api } from "./api";

// Letters, forms and patient handouts.

export type LetterTemplate = {
  key: string;
  name: string;
  audience: string;
  category: string;
  category_label: string;
  slots: string[];
  required: string[];
  guidance: string;
};

export type LetterResult = {
  slots: Record<string, string>;
  rendered: string;
  missing_required: string[];
  error?: string | null;
};

export async function listLetterTemplates(hospitalId: string): Promise<LetterTemplate[]> {
  const { data } = await api.get<{ templates: LetterTemplate[] }>(`/api/${hospitalId}/letters/templates`);
  return data.templates;
}

/** Fills the blanks the chart can answer and leaves the rest for the clinician. */
export async function generateLetter(
  hospitalId: string,
  body: { template_key: string; chart_context: Record<string, unknown> },
): Promise<LetterResult> {
  const { data } = await api.post<LetterResult>(`/api/${hospitalId}/letters/generate`, body);
  if (data.error) throw new Error("We couldn't open that letter.");
  return data;
}

export async function renderLetter(hospitalId: string, template_key: string, slots: Record<string, string>): Promise<string> {
  const { data } = await api.post<{ rendered: string }>(`/api/${hospitalId}/letters/render`, { template_key, slots });
  return data.rendered;
}

export async function letterPdf(hospitalId: string, template_key: string, slots: Record<string, string>): Promise<Blob> {
  const { data } = await api.post<Blob>(`/api/${hospitalId}/letters/pdf`, { template_key, slots }, { responseType: "blob" });
  return data;
}

export type Handout = {
  condition: string;
  title: string;
  overview: string;
  why_it_happens: string;
  what_to_expect: string;
  self_care: string[];
  medication_notes: string;
  red_flags: string[];
  when_to_seek_care: string;
  follow_up: string;
  closing: string;
  /** The language the words are really in. Standard sheets are English only. */
  language: string;
  /** False when this is a standard sheet and not written for this patient. */
  ai_generated?: boolean;
  /** False when we had no sheet for this condition and used the general one. */
  matched?: boolean;
};

export async function generateHandout(
  hospitalId: string,
  body: { condition: string; patient_context?: string; reading_level?: string; patient_language?: string },
): Promise<Handout> {
  const { data } = await api.post<Handout>(`/api/${hospitalId}/education/handout`, body);
  return data;
}
