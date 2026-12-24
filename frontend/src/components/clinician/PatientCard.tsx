import { memo } from "react";
import { AlertCircle, Check, ChevronRight } from "lucide-react";
import { motion } from "framer-motion";
import type { PatientSummary } from "../../types";
import { formatWait } from "../../lib/constants";
import { ESIBadge } from "../patient/ESIBadge";

type Props = {
  patient: PatientSummary;
  onOpen: (patientId: string) => void;
};

/**
 * One row on the waiting-room board. The bedside score, once taken, replaces the check-in
 * one. Rows glide to their new place when the order changes, so a patient moving up is
 * something you see happen.
 */
function PatientCardInner({ patient, onOpen }: Props) {
  const acked =
    !!patient.pain_flag_acknowledged_at &&
    !!patient.pain_flagged_at &&
    patient.pain_flag_acknowledged_at >= patient.pain_flagged_at;
  const alarm = patient.pain_flagged && !acked;
  const refined = patient.refined_esi_level != null;
  const level = (refined ? patient.refined_esi_level : patient.esi_level) as number;
  const confidence = refined ? patient.refined_confidence ?? null : patient.esi_confidence;

  return (
    <motion.li layout="position" transition={{ duration: 0.4, ease: [0.191, 0.703, 0.704, 0.952] }}>
      <button
        type="button"
        onClick={() => onOpen(patient.patient_id)}
        className={`group flex w-full items-center gap-4 rounded-xl px-4 py-3.5 text-left shadow-soft transition-shadow hover:shadow-card sm:px-5 ${
          alarm ? "bg-error-container ring-1 ring-error/40" : "bg-surface-lowest"
        }`}
      >
        <ESIBadge esiLevel={level} showLabel={false} />

        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
            <span className="truncate text-[17px] font-medium tracking-editorial">{patient.name}</span>
            {alarm && (
              <span className="tag bg-error text-white">
                <AlertCircle size={12} strokeWidth={2.25} aria-hidden /> Pain got worse
              </span>
            )}
            {patient.pain_flagged && acked && <span className="tag bg-surface-low text-text-muted">Pain seen to</span>}
          </span>
          <span className="mt-0.5 line-clamp-2 text-[15px] leading-snug text-text-muted">
            {patient.clinician_prebrief || "Summary not ready yet"}
          </span>
        </span>

        <span className="hidden w-40 shrink-0 text-[13px] text-text-muted md:block">
          <span className={`flex items-center gap-1.5 ${refined ? "text-primary" : ""}`}>
            {refined && <Check size={14} strokeWidth={2.25} aria-hidden />}
            {refined ? "Vitals taken" : "Needs vitals"}
          </span>
          <span className="mt-0.5 block">
            {patient.language.toUpperCase()}
            {confidence != null && (
              <span title={refined ? "How sure the bedside model is" : patient.confidence_band || ""}>
                , {Math.round(confidence * 100)}% sure
              </span>
            )}
          </span>
        </span>

        <span className="shrink-0 text-right">
          <span className="block text-[17px] font-medium tabular-nums tracking-editorial">
            {formatWait(patient.waited_minutes)}
          </span>
          <span className="block text-[13px] text-text-muted">{patient.status === "seen" ? "seen" : "waiting"}</span>
        </span>
        <ChevronRight
          size={18}
          className="hidden shrink-0 text-text-muted/60 transition-transform group-hover:translate-x-0.5 sm:block"
          aria-hidden
        />
      </button>
    </motion.li>
  );
}

/** Rows only repaint when something about that patient changed. */
export const PatientCard = memo(
  PatientCardInner,
  (a, b) =>
    a.onOpen === b.onOpen &&
    (Object.keys(b.patient) as (keyof PatientSummary)[]).every((k) => Object.is(a.patient[k], b.patient[k]))
);
