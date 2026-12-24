import { useState } from "react";
import { Check, Loader2, MessageSquare, Mic, Printer } from "lucide-react";
import { Link } from "react-router-dom";
import type { PatientDetail } from "../../types";
import { formatWait } from "../../lib/constants";
import { markSeen, sendDischargeSMS } from "../../lib/api";
import { ErrorNote, Section } from "../ui/kit";
import { PrescriptionPanel } from "./PrescriptionPanel";
import { NotesPanel } from "./NotesPanel";
import { VitalsPanel } from "./VitalsPanel";
import { EHRPanel } from "./EHRPanel";
import { LANGUAGES } from "../../lib/i18n";
import { DifferentialPanel } from "./DifferentialPanel";
import { WorkupPanel } from "./WorkupPanel";
import { DispositionPanel } from "./DispositionPanel";
import { errorText } from "../../lib/errors";

type Row = { label: string; value: string | null | undefined };

function Rows({ rows }: { rows: Row[] }) {
  return (
    <dl className="panel divide-y divide-line px-4">
      {rows
        .filter((r) => r.value)
        .map((r) => (
          <div key={r.label} className="flex items-baseline justify-between gap-6 py-2.5 text-[15px]">
            <dt className="shrink-0 text-text-muted">{r.label}</dt>
            <dd className="min-w-0 break-words text-right">{r.value}</dd>
          </div>
        ))}
    </dl>
  );
}

const real = (xs: string[] | undefined) => (xs || []).filter((x) => x.toLowerCase() !== "none");

function historyRows(info: NonNullable<PatientDetail["medical_info"]>): Row[] {
  const about = [
    info.pregnant ? (info.gestational_weeks ? `Pregnant, ${info.gestational_weeks} weeks` : "Pregnant") : null,
    info.smoker ? "Smokes" : null,
  ].filter(Boolean);
  const allergies = real(info.allergies).map((a) => {
    const severity = info.allergy_severity?.[a];
    return severity ? `${a} (${severity})` : a;
  });
  const meds = real(info.medications).map((m) =>
    m === "Blood thinners" && info.blood_thinner_name ? `${m} (${info.blood_thinner_name})` : m
  );
  const conditions = real(info.conditions).map((c) => {
    if (c === "Diabetes" && info.diabetes_type) return `${c} (${info.diabetes_type})`;
    if (c === "Heart failure" && info.heart_failure_class) return `${c} (NYHA ${info.heart_failure_class})`;
    return c;
  });
  return [
    { label: "Allergies", value: allergies.join(", ") || "None reported" },
    { label: "Medicines", value: meds.join(", ") || "None reported" },
    { label: "Conditions", value: conditions.join(", ") || "None reported" },
    { label: "Also", value: about.join(", ") },
  ];
}

const SCORES = [
  { key: "news2", label: "NEWS2", of: 20 },
  { key: "qsofa", label: "qSOFA", of: 3 },
  { key: "sirs", label: "SIRS, no lab", of: 3 },
  { key: "shock_index", label: "Shock index", of: null },
] as const;

function RiskScores({ detail }: { detail: PatientDetail }) {
  const scores = detail.risk_scores;
  if (!scores) {
    return (
      <p className="well p-4 text-[15px] leading-relaxed text-text-muted">
        {detail.measured_vitals
          ? "NEWS2, qSOFA and SIRS are adult scores, so none are shown for a child. The priority score uses limits for their age."
          : "Enter heart rate, blood pressure, breathing rate and oxygen, and these fill in on their own."}
      </p>
    );
  }
  return (
    <dl className="panel grid grid-cols-2 gap-px overflow-hidden bg-line">
      {SCORES.map(({ key, label, of }) => (
        <div key={key} className="flex flex-col-reverse justify-end gap-1 bg-surface-lowest p-4">
          <dt className="text-[13px] text-text-muted">{label}</dt>
          <dd className="text-2xl font-medium leading-none tabular-nums tracking-editorial">
            {scores[key] == null ? (
              <span className="text-[13px] font-normal tracking-normal text-text-muted">Needs more vitals</span>
            ) : (
              <>
                {scores[key]}
                {of && <span className="text-[13px] font-normal text-text-muted"> / {of}</span>}
              </>
            )}
          </dd>
        </div>
      ))}
    </dl>
  );
}

function Drivers({ detail }: { detail: PatientDetail }) {
  const top = Object.entries(detail.shap_values ?? {})
    .sort(([, a], [, b]) => Math.abs(b) - Math.abs(a))
    .slice(0, 8);
  if (!top.length) return null;
  return (
    <Section title="What drove the check-in score">
      <div className="panel flex flex-col gap-2.5 p-4 text-[13px]">
        {top.map(([feature, value]) => (
          <div key={feature}>
            <div className="flex justify-between gap-3">
              <span className="truncate">{feature.replace(/_/g, " ")}</span>
              <span className="tabular-nums text-text-muted">{value.toFixed(2)}</span>
            </div>
            <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-surface-high">
              <div
                className={`h-full rounded-full ${value >= 0 ? "bg-warning" : "bg-primary"}`}
                style={{ width: `${Math.min(100, Math.abs(value) * 100)}%` }}
              />
            </div>
          </div>
        ))}
        <p className="text-text-muted">
          Orange made it more urgent, green made it less.
          {detail.triage_source === "heuristic_stub" && " These are estimates until vitals are taken."}
        </p>
      </div>
    </Section>
  );
}

const SMS_PROBLEM: Record<string, string> = {
  not_configured: "Texting isn't set up for this hospital yet.",
  invalid_number: "That number didn't work. Use a 10-digit US number.",
};

function TextDischarge({ hospitalId, patientId }: { hospitalId: string; patientId: string }) {
  const [open, setOpen] = useState(false);
  const [phone, setPhone] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function send() {
    setBusy(true);
    setError(null);
    try {
      const r = await sendDischargeSMS(hospitalId, patientId, phone.trim() || undefined);
      if (r.success) setSent(true);
      else setError(SMS_PROBLEM[r.reason ?? ""] || `It didn't send: ${r.message || r.reason}`);
    } catch (e) {
      setError(errorText(e, "It didn't send. Try again in a moment."));
    } finally {
      setBusy(false);
    }
  }

  if (sent) {
    return (
      <p role="status" className="flex h-10 items-center justify-center gap-2 text-sm font-medium text-success">
        <Check size={15} aria-hidden /> Discharge plan sent
      </p>
    );
  }
  if (!open) {
    return (
      <button type="button" onClick={() => setOpen(true)} className="btn btn-secondary w-full">
        <MessageSquare size={15} aria-hidden /> Text the discharge plan
      </button>
    );
  }
  return (
    <form
      className="well flex flex-col gap-2 p-3"
      onSubmit={(e) => {
        e.preventDefault();
        void send();
      }}
    >
      <label htmlFor="discharge-phone" className="label">
        Phone number. Leave it empty to use the one on file.
      </label>
      <div className="flex gap-2">
        <input
          id="discharge-phone"
          type="tel"
          value={phone}
          onChange={(e) => setPhone(e.target.value)}
          placeholder="(512) 555-0177"
          className="field min-w-0 flex-1"
          autoFocus
        />
        <button type="submit" disabled={busy} className="btn btn-primary">
          {busy ? <Loader2 size={15} className="animate-spin" aria-hidden /> : "Send"}
        </button>
      </div>
      {error && <p role="alert" className="text-sm text-error">{error}</p>}
    </form>
  );
}

type Props = {
  detail: PatientDetail;
  hospitalId: string;
  authenticated: boolean;
  showScribeLink?: boolean;
  onDetailChange: (updater: (d: PatientDetail | null) => PatientDetail | null) => void;
  onAfterMarkSeen: () => void | Promise<void>;
};

/**
 * One patient at a glance. The left column is the story and the work: what happened, vitals,
 * what to do, notes. The right column is reference: scores, history, records.
 */
export function PatientDetailBody({
  detail,
  hospitalId,
  authenticated,
  showScribeLink = true,
  onDetailChange,
  onAfterMarkSeen,
}: Props) {
  const [marking, setMarking] = useState(false);
  const [markError, setMarkError] = useState<string | null>(null);
  const ins = detail.insurance_info;

  async function finish() {
    if (!authenticated || marking) return;
    setMarking(true);
    setMarkError(null);
    try {
      await markSeen(hospitalId, detail.patient_id, "Clinician");
      await onAfterMarkSeen();
    } catch (e) {
      setMarkError(errorText(e, "That didn't save. Try again in a moment."));
      setMarking(false);
    }
  }

  return (
    <div className="grid items-start gap-x-6 gap-y-8 xl:grid-cols-[minmax(0,1fr)_340px]">
      <div className="flex min-w-0 flex-col gap-8">
        <div className="panel p-5 sm:p-6">
          {/* With no AI summary the server sends the patient's own words back, which are quoted below. */}
          {detail.clinician_prebrief?.trim() !== detail.transcript?.trim() && (
            <p className="mb-5 text-[19px] leading-relaxed">{detail.clinician_prebrief || "Summary not ready yet."}</p>
          )}
          {detail.clinical_flags.length > 0 && (
            <div className="mb-5 flex flex-wrap gap-2">
              {detail.clinical_flags.map((f) => (
                <span key={f} className="tag bg-error-container text-error">
                  {f}
                </span>
              ))}
            </div>
          )}
          <figure className="well p-4">
            <figcaption className="text-[13px] text-text-muted">
              In their words, waiting {formatWait(detail.waited_minutes)}, speaks {LANGUAGES.find((l) => l.code === detail.language)?.english ?? detail.language}
            </figcaption>
            <blockquote className="mt-1.5 whitespace-pre-wrap text-[15px] leading-relaxed">
              “{detail.transcript}”
            </blockquote>
          </figure>
        </div>

        <VitalsPanel
          hospitalId={hospitalId}
          patientId={detail.patient_id}
          existing={
            detail.refined_esi_level
              ? {
                  esi_level: detail.refined_esi_level,
                  confidence: detail.refined_confidence ?? null,
                  model_esi_level: detail.refined_model_esi_level ?? null,
                  model_confidence: detail.refined_model_confidence ?? null,
                  raised_by_rules:
                    detail.refined_model_esi_level != null &&
                    detail.refined_esi_level < detail.refined_model_esi_level,
                  reasons: detail.refined_reasons ? JSON.parse(detail.refined_reasons) : [],
                  probabilities: detail.refined_probabilities ? JSON.parse(detail.refined_probabilities) : {},
                  conformal_set: detail.refined_conformal_set
                    ? JSON.parse(detail.refined_conformal_set)
                    : [detail.refined_esi_level],
                  conformal_q_hat: 0,
                  top_features: detail.refined_top_features ? JSON.parse(detail.refined_top_features) : [],
                  source: detail.refined_source ?? "lgbm",
                }
              : null
          }
          onRefined={(r, v) =>
            onDetailChange((d) =>
              d
                ? {
                    ...d,
                    refined_esi_level: r.esi_level,
                    refined_confidence: r.confidence,
                    refined_probabilities: JSON.stringify(r.probabilities),
                    refined_conformal_set: JSON.stringify(r.conformal_set),
                    refined_top_features: JSON.stringify(r.top_features),
                    refined_source: r.source,
                    refined_model_esi_level: r.model_esi_level,
                    refined_model_confidence: r.model_confidence,
                    refined_reasons: JSON.stringify(r.reasons ?? []),
                    measured_vitals: d.measured_vitals ?? JSON.stringify(v),
                  }
                : d,
            )
          }
        />

        {detail.triage_recommendation && (
          <Section title="Suggested next steps">
            <div className="panel p-5 text-[15px] leading-relaxed">{detail.triage_recommendation}</div>
          </Section>
        )}

        {detail.workup_orders && <WorkupPanel hospitalId={hospitalId} patientId={detail.patient_id} orders={detail.workup_orders} chosen={detail.chosen_orders} />}

        {detail.differential && detail.differential.length > 0 && <DifferentialPanel entries={detail.differential} />}

        {detail.disposition && (detail.disposition.disposition || detail.disposition.on_hold) && (
          <DispositionPanel disposition={detail.disposition} />
        )}

        {detail.clinical_scribe_note && (
          <Section title="Scribe note" aside={<span className="tag bg-surface-high/70 text-text-muted">AI draft</span>}>
            <div className="panel whitespace-pre-wrap p-5 text-[15px] leading-relaxed">{detail.clinical_scribe_note}</div>
          </Section>
        )}

        <NotesPanel
          hospitalId={hospitalId}
          patientId={detail.patient_id}
          initialNotes={detail.notes}
          initialEducation={detail.patient_education}
          publishedAt={detail.patient_education_published_at}
        />

        <PrescriptionPanel hospitalId={hospitalId} patientId={detail.patient_id} />
      </div>

      <aside className="flex min-w-0 flex-col gap-8">
        <div className="slab flex flex-col gap-2 p-3">
          <button type="button" onClick={finish} disabled={marking} className="btn btn-primary btn-lg w-full">
            {marking ? <Loader2 size={16} className="animate-spin" aria-hidden /> : <Check size={16} aria-hidden />}
            Mark as seen
          </button>
          {showScribeLink && (
            <Link to={`/${hospitalId}/clinician/patient/${detail.patient_id}/scribe`} className="btn btn-secondary w-full">
              <Mic size={15} aria-hidden /> Open scribe
            </Link>
          )}
          <button
            type="button"
            onClick={() => window.open(`/${hospitalId}/clinician/print/${detail.patient_id}`, "_blank", "noopener")}
            className="btn btn-secondary w-full"
          >
            <Printer size={15} aria-hidden /> Print notes
          </button>
          <TextDischarge hospitalId={hospitalId} patientId={detail.patient_id} />
          {markError && <ErrorNote>{markError}</ErrorNote>}
        </div>

        <Section title="Risk scores">
          <RiskScores detail={detail} />
        </Section>

        {detail.medical_info && (
          <Section title="History">
            <Rows rows={historyRows(detail.medical_info)} />
          </Section>
        )}

        {detail.followup_qa.length > 0 && (
          <Section title="Follow-up answers">
            <dl className="panel divide-y divide-line px-4">
              {detail.followup_qa.map((qa, i) => (
                <div key={i} className="py-3">
                  <dt className="text-[13px] leading-snug text-text-muted">{qa.question}</dt>
                  <dd className="mt-0.5 text-[15px]">{qa.answer}</dd>
                </div>
              ))}
            </dl>
          </Section>
        )}

        <EHRPanel hospitalId={hospitalId} patientId={detail.patient_id} chart={{ name: detail.name, age: detail.medical_info?.age }} />

        {ins && (
          <Section title="Insurance">
            <Rows
              rows={[
                { label: "Insurer", value: ins.provider },
                { label: "Plan", value: ins.plan_name },
                { label: "Name on card", value: ins.name_on_card },
                { label: "Member ID", value: ins.member_id },
                { label: "Group", value: ins.group_number },
                { label: "Starts", value: ins.effective_date },
                { label: "BIN", value: ins.bin },
                { label: "PCN", value: ins.pcn },
                { label: "Rx group", value: ins.rx_group },
                { label: "Phone", value: ins.phone },
              ]}
            />
          </Section>
        )}

        {detail.photo_url && (
          <Section title="Photo">
            <img src={detail.photo_url} alt="Photo the patient sent" className="w-full rounded-xl shadow-soft" />
            {detail.photo_analysis?.description && (
              <p className="mt-2 text-[15px] leading-relaxed">{detail.photo_analysis.description}</p>
            )}
          </Section>
        )}

        <Drivers detail={detail} />
      </aside>
    </div>
  );
}
