import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { Loader2 } from "lucide-react";
import { lookupEHR, type EHRLookupResult, type EHRRecord } from "../../lib/api";
import { errorText } from "../../lib/errors";
import { looksLikeSomeoneElse } from "../../lib/ehr";
import { Doubt } from "../ehr/FindPerson";
import { AskAboutAllergies, listed } from "../ehr/RecordFacts";
import { Section } from "../ui/kit";

type Props = {
  hospitalId: string;
  patientId: string;
  /** Who this chart is, to check the record against. */
  chart: { name: string | null | undefined; age: number | null | undefined };
};

/** Auto-fires an EHR lookup on mount. Shows match method + rich record or a clear "not in EHR" state. */
export function EHRPanel({ hospitalId, patientId, chart }: Props) {
  const { pathname, search } = useLocation();
  const [loading, setLoading] = useState(true);
  const [result, setResult] = useState<EHRLookupResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    lookupEHR(hospitalId, patientId)
      .then((r) => {
        if (!cancelled) setResult(r);
      })
      .catch((e) => {
        if (!cancelled) setError(errorText(e, "We couldn't look this patient up. Try again in a moment."));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [hospitalId, patientId]);

  const doubt = result?.record && looksLikeSomeoneElse(chart, result.record);
  return (
    <Section
      title="Hospital record"
      aside={result?.match_method && result.record ? <MatchBadge method={result.match_method} /> : undefined}
    >
      <div className="panel p-4 text-[15px]">
        {loading && (
          <div className="flex items-center gap-2 text-text-muted" role="status">
            <Loader2 size={15} className="animate-spin" aria-hidden /> Looking for a match
          </div>
        )}
        {!loading && error && <div className="text-error">{error}</div>}
        {!loading && result?.reason === "not_connected" && (
          <p className="leading-relaxed text-text-muted">
            You're not connected to a hospital's records, so everything here came from check-in.{" "}
            <Link to={`/${hospitalId}/ehr?back=${encodeURIComponent(pathname + search)}`} className="font-medium text-primary underline underline-offset-2">
              Connect your hospital
            </Link>
          </p>
        )}
        {!loading && !result?.record && result?.reason && result.reason !== "not_connected" && (
          <p className="leading-relaxed text-text-muted">
            <span className="font-medium text-ink">No match found.</span> This may be a new patient, or
            the name or insurance may be spelled differently. You can search by MRN in the EHR.
          </p>
        )}
        {!loading && <AskAboutAllergies gaps={result?.allergies_to_ask_about} />}
        {!loading && result?.record && <RecordView r={result.record} />}
        {!loading && doubt && <Doubt>{doubt}</Doubt>}
      </div>
    </Section>
  );
}

const MATCHED_BY: Record<string, string> = {
  "insurance_member_id+provider": "Matched by insurance",
  insurance_member_id: "Matched by member ID",
  fhir_stored_id: "Linked record",
};

function MatchBadge({ method }: { method: NonNullable<EHRLookupResult["match_method"]> }) {
  return <span className="tag bg-primary-fixed text-primary">{MATCHED_BY[method] ?? "Matched by name"}</span>;
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="py-2">
      <dt className="text-[13px] text-text-muted">{label}</dt>
      <dd className="mt-0.5 leading-relaxed">{children}</dd>
    </div>
  );
}

/** Older records use a dash for "nothing here". */
const known = (text: string | null | undefined) => !!text && text !== "-";

function age(dob: string): number {
  const b = new Date(dob);
  const now = new Date();
  let a = now.getFullYear() - b.getFullYear();
  const m = now.getMonth() - b.getMonth();
  if (m < 0 || (m === 0 && now.getDate() < b.getDate())) a--;
  return a;
}

function RecordView({ r }: { r: EHRRecord }) {
  const list = (xs: string[] | undefined) => (xs ?? []).join(", ");
  const size = [r.height_cm && `${r.height_cm} cm`, r.weight_kg && `${r.weight_kg} kg`, r.bmi && `BMI ${r.bmi}`].filter(Boolean).join(", ");
  // Records differ in what they hold. Leave out what this one doesn't have, except the three
  // lists, where having none is itself worth knowing.
  const extras: [string, string | null][] = [
    ["Family history", list(r.family_history)],
    ["Social history", r.social_history],
    ["Usual size", size],
    ["Regular doctor", r.primary_care_provider],
    ["Insurance", r.insurance],
    ["Emergency contact", r.emergency_contact],
    ["Vaccines", list(r.immunizations)],
  ];

  return (
    <div>
      <div className="text-[17px] font-medium tracking-editorial">{r.name}</div>
      <div className="mt-0.5 text-[13px] text-text-muted">
        {[r.mrn && `Record ${r.mrn}`, r.dob && `${age(r.dob)} years old`, r.sex, known(r.blood_type) && `blood type ${r.blood_type}`].filter(Boolean).join(", ")}
      </div>

      <dl className="mt-2 divide-y divide-line">
        <Row label="Allergies">{listed(r, "allergies")}</Row>
        <Row label="Medicines">{listed(r, "medications")}</Row>
        <Row label="Conditions">{listed(r, "conditions")}</Row>
        {extras.map(([label, value]) => value && <Row key={label} label={label}>{value}</Row>)}
      </dl>

      {r.prior_visits && r.prior_visits.length > 0 ? (
        <details className="mt-2 border-t border-line pt-3">
          <summary className="cursor-pointer font-medium text-primary">
            {r.prior_visits.length} earlier visit{r.prior_visits.length === 1 ? "" : "s"}
          </summary>
          <ul className="mt-3 space-y-3">
            {r.prior_visits.map((v, i) => (
              <li key={i} className="well p-3">
                <div className="font-medium">{[v.date, v.type].filter(known).join(", ")}</div>
                {known(v.facility) && <div className="text-[13px] text-text-muted">{v.facility}</div>}
                {(known(v.chief_complaint) || known(v.disposition)) && (
                  <div className="mt-1.5 text-[13px]">
                    {known(v.chief_complaint) && `Came in for ${v.chief_complaint}. `}
                    {known(v.disposition) && `Outcome: ${v.disposition}.`}
                  </div>
                )}
                {known(v.note) && <div className="mt-1 leading-relaxed">{v.note}</div>}
              </li>
            ))}
          </ul>
        </details>
      ) : (
        <p className="mt-2 text-[13px] text-text-muted">
          {r.missing?.includes("prior_visits") ? "Earlier visits couldn't be read." : "No earlier visits on file."}
        </p>
      )}
    </div>
  );
}
