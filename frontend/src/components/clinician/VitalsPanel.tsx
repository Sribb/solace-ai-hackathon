import { useState } from "react";
import { Info, Loader2 } from "lucide-react";
import { refineTriage } from "../../lib/api";
import type { RefinedTriage, Vitals } from "../../types";
import { ESIBadge } from "../patient/ESIBadge";
import { Section } from "../ui/kit";
import { TriageReasons } from "./TriageReasons";

type Props = {
  hospitalId: string;
  patientId: string;
  existing?: RefinedTriage | null;
  onRefined?: (r: RefinedTriage, v: Vitals) => void;
};

const FIELDS: { key: keyof Vitals; label: string; placeholder: string; step?: string }[] = [
  { key: "heart_rate", label: "Heart rate", placeholder: "80", step: "1" },
  { key: "systolic_bp", label: "BP, top", placeholder: "120", step: "1" },
  { key: "diastolic_bp", label: "BP, bottom", placeholder: "80", step: "1" },
  { key: "respiratory_rate", label: "Breaths a minute", placeholder: "16", step: "1" },
  { key: "temperature_c", label: "Temp °C", placeholder: "37.0", step: "0.1" },
  { key: "spo2", label: "Oxygen, SpO₂ %", placeholder: "98", step: "1" },
  { key: "gcs_total", label: "GCS (3 to 15)", placeholder: "15", step: "1" },
  { key: "pain_score", label: "Pain (0 to 10)", placeholder: "3", step: "1" },
];

export function VitalsPanel({ hospitalId, patientId, existing, onRefined }: Props) {
  const [vitals, setVitals] = useState<Vitals>({});
  const [mentalStatus, setMentalStatus] = useState<string>("alert");
  const [onOxygen, setOnOxygen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<RefinedTriage | null>(existing ?? null);

  function update<K extends keyof Vitals>(key: K, raw: string) {
    const num = raw === "" ? null : Number(raw);
    setVitals((v) => ({ ...v, [key]: isNaN(num as number) ? null : num }));
  }

  async function submit() {
    setLoading(true);
    setError(null);
    try {
      const payload: Vitals = { ...vitals, mental_status: mentalStatus, on_oxygen: onOxygen };
      const refined = await refineTriage(hospitalId, patientId, payload);
      setResult(refined);
      onRefined?.(refined, payload);
    } catch (e) {
      setError(
        (e as { response?: { status?: number } }).response?.status === 422
          ? "One of these numbers is out of range. Check them and try again."
          : "Could not update the score. Check the connection and try again."
      );
    } finally {
      setLoading(false);
    }
  }

  const confidencePct = result?.confidence != null ? Math.round(result.confidence * 100) : null;
  const hasModel = result != null && Object.keys(result.probabilities).length > 0;

  return (
    <Section title="Bedside vitals">
      <div className="panel p-5 sm:p-6">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <div className="grid grid-cols-2 gap-x-3 gap-y-4 sm:grid-cols-4">
          {FIELDS.map(({ key, label, placeholder, step }) => (
            <label key={key} className="flex min-w-0 flex-col gap-1.5">
              <span className="label truncate">{label}</span>
              <input
                type="number"
                inputMode="decimal"
                step={step || "any"}
                placeholder={placeholder}
                value={(vitals[key] as number | null | undefined) ?? ""}
                onChange={(e) => update(key, e.target.value)}
                className="field w-full tabular-nums"
              />
            </label>
          ))}
        </div>
        <div className="mt-4 flex flex-wrap items-end gap-x-5 gap-y-4">
          <label className="flex min-w-[160px] flex-col gap-1.5">
            <span className="label">Mental status</span>
            <select value={mentalStatus} onChange={(e) => setMentalStatus(e.target.value)} className="field capitalize">
              {["alert", "confused", "drowsy", "agitated", "unresponsive"].map((o) => (
                <option key={o} value={o}>
                  {o}
                </option>
              ))}
            </select>
          </label>
          <label className="flex h-10 items-center gap-2.5 text-[15px]">
            <input
              type="checkbox"
              checked={onOxygen}
              onChange={(e) => setOnOxygen(e.target.checked)}
              className="h-5 w-5 accent-primary"
            />
            On oxygen now
          </label>
          <button type="submit" disabled={loading} className="btn btn-primary ml-auto">
            {loading && <Loader2 size={15} className="animate-spin" aria-hidden />}
            {loading ? "Scoring" : "Update score"}
          </button>
        </div>
      </form>

      {error && <p role="alert" className="mt-4 text-[15px] text-error">{error}</p>}

      {result && (
        <div className="mt-6 space-y-5 border-t border-line pt-5">
          <div className="flex items-center gap-4">
            <ESIBadge esiLevel={result.esi_level} />
            <p className="text-[15px] leading-snug text-text-muted">
              {confidencePct != null
                ? result.conformal_set.length > 1
                  ? `The model is ${confidencePct}% sure. It could also be ${result.conformal_set.filter((n) => n !== result.esi_level).join(" or ")}.`
                  : `The model is ${confidencePct}% sure.`
                : "A safety rule set this score."}
            </p>
          </div>

          <TriageReasons result={result} />

          {hasModel && <div>
            <div className="mb-2 text-[15px] font-medium">
              {result.raised_by_rules ? "What the model alone thought" : "How likely each priority is"}
            </div>
            <div className="grid grid-cols-5 gap-1.5">
              {[1, 2, 3, 4, 5].map((esi) => {
                const p = result.probabilities[String(esi)] ?? 0;
                const active = esi === (result.model_esi_level ?? result.esi_level);
                return (
                  <div
                    key={esi}
                    className={`rounded-md p-2 text-center text-xs ${
                      active ? "bg-primary text-white" : "bg-surface-low text-text-muted"
                    }`}
                  >
                    <div className="font-semibold">{esi}</div>
                    <div className="mt-0.5 tabular-nums">{(p * 100).toFixed(1)}%</div>
                  </div>
                );
              })}
            </div>
          </div>}

          {result.top_features.length > 0 && (() => {
            const maxAbs = Math.max(
              ...result.top_features.map((f) => Math.abs(f.shap ?? f.weight ?? 0))
            ) || 1;
            return (
              <div>
                <div className="mb-2.5 text-[15px] font-medium">
                  Why the model said {result.model_esi_level ?? result.esi_level}
                </div>
                <ul className="space-y-1.5">
                  {result.top_features.slice(0, 5).map((f) => {
                    const val = f.shap ?? f.weight ?? 0;
                    const abs = Math.abs(val);
                    const pct = (abs / maxAbs) * 100;
                    const pushing = f.direction === "increases" || val > 0;
                    return (
                      <li key={f.feature} className="flex items-center gap-2">
                        <span className="tabular-nums text-xs text-primary truncate w-[35%]">
                          {f.feature.replace(/_/g, " ")}
                        </span>
                        <span className="tabular-nums text-xs text-text-muted w-[15%] text-right">
                          {f.value.toFixed(1)}
                        </span>
                        <div className="flex-1 h-2 rounded bg-surface-low relative overflow-hidden">
                          <div
                            className={`absolute top-0 h-full rounded ${
                              pushing ? "bg-primary" : "bg-text-muted/50"
                            }`}
                            style={{ width: `${pct}%`, left: 0 }}
                          />
                        </div>
                        <span
                          className={`tabular-nums text-xs w-[14%] text-right ${
                            pushing ? "text-primary" : "text-text-muted"
                          }`}
                        >
                          {val >= 0 ? "+" : ""}
                          {val.toFixed(3)}
                        </span>
                      </li>
                    );
                  })}
                </ul>
                <div className="mt-1 text-[13px] text-text-muted tabular-nums">
                  Plus pushes toward {result.model_esi_level ?? result.esi_level}, minus pushes away.
                </div>
              </div>
            );
          })()}

          {hasModel && <details className="well p-4">
            <summary className="cursor-pointer list-none flex items-center gap-2 text-[13px] font-medium text-primary">
              <Info className="h-3 w-3" />
              How this model was made, and where it falls short
            </summary>
            <div className="mt-2.5 space-y-2 text-xs leading-relaxed text-text-muted">
              <div>
                <span className="font-semibold text-primary">Model:</span>{" "}
                {result.source} , 5-fold LightGBM with split-conformal prediction
              </div>
              {result.model_metrics?.oof_qwk !== undefined && (
                <div>
                  <span className="font-semibold text-primary">Synthetic-validation OOF:</span>{" "}
                  QWK {result.model_metrics.oof_qwk?.toFixed(3)}, accuracy{" "}
                  {(result.model_metrics.oof_accuracy || 0).toFixed(3)}
                </div>
              )}
              {result.dataset && (
                <div>
                  <span className="font-semibold text-primary">Trained on:</span> {result.dataset}
                </div>
              )}
              {result.training_data_note && (
                <div className="text-text-muted">{result.training_data_note}</div>
              )}
              <div>
                <span className="font-semibold text-primary">Conformal q̂:</span>{" "}
                {result.conformal_q_hat.toFixed(4)}, noise-perturbed calibration, 90% coverage
              </div>
            </div>
          </details>}
        </div>
      )}
      </div>
    </Section>
  );
}
