import { useEffect, useState } from "react";
import { Check, Loader2, Send, StickyNote } from "lucide-react";
import { createNote, publishPatientSummary } from "../../lib/api";
import type { ClinicianNote, PatientEducation } from "../../types";
import { Section } from "../ui/kit";
import { errorText } from "../../lib/errors";

type Props = {
  hospitalId: string;
  patientId: string;
  initialNotes: ClinicianNote[];
  initialEducation: PatientEducation | null;
  publishedAt: string | null;
};

export function NotesPanel({
  hospitalId,
  patientId,
  initialNotes,
  initialEducation,
  publishedAt,
}: Props) {
  const [notes, setNotes] = useState<ClinicianNote[]>(initialNotes);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [education, setEducation] = useState<PatientEducation | null>(initialEducation);
  const [publishedTs, setPublishedTs] = useState<string | null>(publishedAt);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setNotes(initialNotes);
    setEducation(initialEducation);
    setPublishedTs(publishedAt);
  }, [initialNotes, initialEducation, publishedAt, patientId]);

  async function saveNote() {
    if (!draft.trim() || saving) return;
    setSaving(true);
    setError(null);
    try {
      const note = await createNote(hospitalId, patientId, draft.trim());
      setNotes((prev) => [...prev, note]);
      setDraft("");
    } catch (e) {
      setError(errorText(e, "Your note didn't save. Please try again."));
    } finally {
      setSaving(false);
    }
  }

  async function publish() {
    setPublishing(true);
    setError(null);
    try {
      const summary = await publishPatientSummary(hospitalId, patientId);
      setEducation(summary);
      setPublishedTs(new Date().toISOString());
    } catch (e) {
      setError(errorText(e, "The summary wasn't sent. Please try again."));
    } finally {
      setPublishing(false);
    }
  }

  return (
    <Section
      title="Your notes"
      aside={notes.length > 0 && (
          <button
            type="button"
            onClick={publish}
            disabled={publishing}
            className="btn btn-primary btn-sm"
          >
            {publishing ? <Loader2 size={14} className="animate-spin" /> : <Send size={14} />}
            {publishedTs ? "Send the update to the patient" : "Send to the patient"}
          </button>
        )}
    >

      <div className="flex flex-col gap-2">
        {notes.length === 0 ? (
          <div className="text-sm text-text-muted bg-surface-low rounded-lg p-3 flex items-start gap-2">
            <StickyNote size={14} className="mt-0.5 shrink-0" />
            No notes yet. Add what you observed, what you're ordering, or how you explained it.
          </div>
        ) : (
          notes.map((n) => (
            <div key={n.note_id} className="panel p-4">
              <div className="text-[15px] whitespace-pre-wrap leading-relaxed">{n.text}</div>
              <div className="text-xs text-text-muted mt-1 tabular-nums">
                {n.author}, {new Date(n.created_at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}
              </div>
            </div>
          ))
        )}
      </div>

      <div className="mt-3">
        <textarea
          aria-label="New note"
          rows={3}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="What you saw, your plan, what you told the patient"
          className="field w-full resize-y"
        />
        <div className="flex items-center gap-2 mt-2">
          <button
            type="button"
            onClick={saveNote}
            disabled={!draft.trim() || saving}
            className="btn btn-primary"
          >
            {saving ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />}
            Save note
          </button>
        </div>
      </div>

      {education && (
        <div className="mt-4 rounded-xl bg-primary-fixed p-4">
          <div className="text-[13px] text-primary font-medium mb-1">
            What the patient sees{publishedTs && `, sent ${new Date(publishedTs).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}`}
          </div>
          <div className="text-sm font-semibold">{education.headline}</div>
          <div className="text-sm mt-1">{education.what_we_are_doing}</div>
          {education.things_to_do_at_home?.length > 0 && (
            <ul className="text-sm mt-2 list-disc ml-5">
              {education.things_to_do_at_home.map((t, i) => (
                <li key={i}>{t}</li>
              ))}
            </ul>
          )}
          <div className="text-sm mt-2">
            <span className="font-semibold">When to come back: </span>
            {education.when_to_come_back}
          </div>
          <div className="mt-2 text-sm text-text-muted">{education.closing}</div>
        </div>
      )}

      {error && (
        <div className="mt-3 p-3 rounded-md bg-error-container text-error text-sm">{error}</div>
      )}
    </Section>
  );
}
