import { api } from "./api";

// Turning a visit into a note.

export type ScribeLine = { text: string; evidence_segments: number[] };
export type ScribeSection = { name: string; summary: ScribeLine[] };
export type ScribeSegment = { id: number; speaker: string; content: string };

export type ScribeNote = {
  structured: { sections: ScribeSection[]; transcript_segments: ScribeSegment[] };
  soap_text: string;
};

export async function writeNote(hospitalId: string, transcript: string): Promise<ScribeNote> {
  const { data } = await api.post<ScribeNote>(`/api/${hospitalId}/scribe/from-transcript`, { transcript, refine: true });
  return data;
}
