import { useEffect, useState } from "react";
import { AlertTriangle, Check, Loader2, Plus, ShieldAlert, Sparkles } from "lucide-react";
import {
  createPrescription,
  listPrescriptions,
  suggestPrescriptions,
} from "../../lib/api";
import type { Prescription, PrescriptionSuggestion } from "../../types";
import { errorText } from "../../lib/errors";
import { ErrorNote, Section } from "../ui/kit";

type Props = {
  hospitalId: string;
  patientId: string;
};

type DrugWarning = { severity: string; text: string };

/** The server refuses a drug that clashes with the chart until someone has read why. */
function warningsIn(e: unknown): DrugWarning[] | null {
  const detail = (e as { response?: { data?: { detail?: { code?: string; warnings?: DrugWarning[] } } } }).response?.data?.detail;
  return detail?.code === "drug_warnings" ? (detail.warnings ?? []) : null;
}

const EMPTY_MANUAL: PrescriptionSuggestion = {
  drug: "",
  dose: "",
  route: "",
  frequency: "",
  duration: "",
  indication: "",
  cautions: "",
};

export function PrescriptionPanel({ hospitalId, patientId }: Props) {
  const [items, setItems] = useState<Prescription[]>([]);
  const [loading, setLoading] = useState(true);
  const [suggestions, setSuggestions] = useState<PrescriptionSuggestion[]>([]);
  const [suggestBusy, setSuggestBusy] = useState(false);
  const [manualOpen, setManualOpen] = useState(false);
  const [manualDraft, setManualDraft] = useState<PrescriptionSuggestion>(EMPTY_MANUAL);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [suggestNote, setSuggestNote] = useState("");
  /** A drug the server stopped, waiting for the clinician to read why. */
  const [stopped, setStopped] = useState<{ draft: PrescriptionSuggestion; source: Prescription["source"]; warnings: DrugWarning[] } | null>(null);

  async function refresh() {
    try {
      setItems(await listPrescriptions(hospitalId, patientId));
    } catch (e) {
      setError(errorText(e, "We couldn't load the prescriptions."));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    setLoading(true);
    refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [patientId]);

  async function fetchSuggestions() {
    setSuggestBusy(true);
    setError(null);
    setSuggestNote("");
    try {
      const found = await suggestPrescriptions(hospitalId, patientId);
      setSuggestions(found);
      if (found.length === 0) setSuggestNote("No suggestions for this patient. The AI may not be connected, or it found nothing safe to suggest. You can write one yourself.");
    } catch (e) {
      setError(errorText(e, "We couldn't get suggestions."));
    } finally {
      setSuggestBusy(false);
    }
  }

  async function prescribe(draft: PrescriptionSuggestion, source: Prescription["source"], warningsRead = false) {
    if (!draft.drug.trim()) return;
    setSaving(true);
    setError(null);
    setStopped(null);
    try {
      await createPrescription(hospitalId, patientId, { ...draft, source, warnings_read: warningsRead });
      if (source === "manual") {
        setManualDraft(EMPTY_MANUAL);
        setManualOpen(false);
      } else {
        setSuggestions((prev) => prev.filter((x) => x !== draft));
      }
      await refresh();
    } catch (e) {
      const warnings = warningsIn(e);
      if (warnings) setStopped({ draft, source, warnings });
      else setError(errorText(e, "We couldn't save that prescription."));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Section
      title="Prescriptions"
      aside={
        <div className="flex gap-1">
          <button type="button" onClick={fetchSuggestions} disabled={suggestBusy} className="btn btn-quiet btn-sm">
            {suggestBusy ? <Loader2 size={14} className="animate-spin" aria-hidden /> : <Sparkles size={14} aria-hidden />}
            Suggest
          </button>
          <button type="button" onClick={() => setManualOpen((o) => !o)} className="btn btn-quiet btn-sm">
            <Plus size={14} aria-hidden /> Write one
          </button>
        </div>
      }
    >
      {error && <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>}
      {suggestNote && (
        <p role="status" className="well mb-3 p-4 text-[15px] text-text-muted">
          {suggestNote}
        </p>
      )}
      {loading ? (
        <div className="text-sm text-text-muted">Loading</div>
      ) : items.length === 0 && suggestions.length === 0 && !manualOpen && !suggestNote ? (
        <div className="well p-4 text-[15px] text-text-muted">
          Nothing written yet. Ask for suggestions, or write one yourself.
        </div>
      ) : null}

      {items.length > 0 && (
        <div className="flex flex-col gap-2">
          {items.map((p) => (
            <PrescriptionCard key={p.prescription_id} p={p} />
          ))}
        </div>
      )}

      {suggestions.length > 0 && (
        <div className="mt-3 flex flex-col gap-2">
          <div className="text-[13px] text-primary font-medium">
            AI suggestions. Check each one before you prescribe it.
          </div>
          {suggestions.map((s, i) => {
            return (
              <div key={i} className="rounded-xl bg-primary-fixed p-4 flex flex-col gap-1.5">
                <div className="flex items-center justify-between gap-2">
                  <div className="text-[17px] font-medium tracking-editorial">
                    {s.drug} {s.dose && <span className="text-sm font-normal">{s.dose}</span>}
                  </div>
                  <button
                    type="button"
                    onClick={() => prescribe(s, "ai_suggested_accepted")}
                    disabled={saving}
                    className="btn btn-primary btn-sm"
                  >
                    <Check size={14} /> Accept
                  </button>
                </div>
                <div className="text-xs tabular-nums text-text-muted">
                  {[s.route, s.frequency, s.duration].filter(Boolean).join(", ")}
                </div>
                {s.indication && <div className="text-sm">{s.indication}</div>}
                {s.cautions && (
                  <div className="text-xs text-error flex items-start gap-1">
                    <AlertTriangle size={12} className="mt-0.5 shrink-0" />
                    <span>{s.cautions}</span>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {stopped && (
        <div role="alert" className="mt-3 rounded-xl bg-error-container p-4">
          <div className="flex items-center gap-2 text-[17px] font-medium text-error">
            <ShieldAlert size={17} aria-hidden /> Check {stopped.draft.drug} before you prescribe it
          </div>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-[15px] leading-relaxed">
            {stopped.warnings.map((w) => (
              <li key={w.text}>{w.text}</li>
            ))}
          </ul>
          <div className="mt-3 flex flex-wrap gap-2">
            <button type="button" onClick={() => setStopped(null)} className="btn btn-primary btn-sm">
              Don't prescribe it
            </button>
            <button type="button" disabled={saving} onClick={() => prescribe(stopped.draft, stopped.source, true)} className="btn btn-danger btn-sm">
              I've read this, prescribe anyway
            </button>
          </div>
        </div>
      )}

      {manualOpen && (
        <div className="panel mt-3 p-5 flex flex-col gap-2">
          <ManualField label="Drug" value={manualDraft.drug} onChange={(v) => setManualDraft({ ...manualDraft, drug: v })} />
          <div className="grid grid-cols-2 gap-2">
            <ManualField label="Dose" value={manualDraft.dose} onChange={(v) => setManualDraft({ ...manualDraft, dose: v })} />
            <ManualField label="How it is taken" value={manualDraft.route} onChange={(v) => setManualDraft({ ...manualDraft, route: v })} />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <ManualField label="How often" value={manualDraft.frequency} onChange={(v) => setManualDraft({ ...manualDraft, frequency: v })} />
            <ManualField label="For how long" value={manualDraft.duration} onChange={(v) => setManualDraft({ ...manualDraft, duration: v })} />
          </div>
          <ManualField label="What it is for" value={manualDraft.indication} onChange={(v) => setManualDraft({ ...manualDraft, indication: v })} />
          <div className="flex gap-2 mt-1">
            <button
              type="button"
              onClick={() => prescribe(manualDraft, "manual")}
              disabled={!manualDraft.drug.trim() || saving}
              className="btn btn-primary"
            >
              {saving ? <Loader2 size={14} className="animate-spin" /> : "Save prescription"}
            </button>
            <button
              type="button"
              onClick={() => {
                setManualOpen(false);
                setManualDraft(EMPTY_MANUAL);
              }}
              className="btn btn-quiet"
            >
              Cancel
            </button>
          </div>
        </div>
      )}
    </Section>
  );
}

function PrescriptionCard({ p }: { p: Prescription }) {
  return (
    <div className="panel p-4">
      <div className="flex items-center justify-between gap-2">
        <div className="text-[17px] font-medium tracking-editorial">
          {p.drug} {p.dose && <span className="text-sm font-normal">{p.dose}</span>}
        </div>
        <span className="text-[13px] text-text-muted">{p.source === "manual" ? "Written by hand" : "From a suggestion"}</span>
      </div>
      <div className="text-xs tabular-nums text-text-muted">
        {[p.route, p.frequency, p.duration].filter(Boolean).join(", ")}
      </div>
      {p.indication && <div className="text-sm mt-1">{p.indication}</div>}
      {p.cautions && (
        <div className="text-xs text-error flex items-start gap-1 mt-1">
          <AlertTriangle size={12} className="mt-0.5 shrink-0" />
          <span>{p.cautions}</span>
        </div>
      )}
      <div className="text-xs text-text-muted mt-1">
        {p.prescribed_by}, {new Date(p.prescribed_at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}
      </div>
    </div>
  );
}

function ManualField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
}) {
  return (
    <label className="block">
      <span className="label mb-1.5 block">{label}</span>
      <input
        type="text"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="field w-full"
      />
    </label>
  );
}
