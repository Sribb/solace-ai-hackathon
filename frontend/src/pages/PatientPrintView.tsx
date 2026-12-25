import { useEffect, useState, type ReactNode } from "react";
import { useParams } from "react-router-dom";
import { Loader2, Printer, X } from "lucide-react";
import { getPatientDetail } from "../lib/api";
import { rankedCauses } from "../lib/chart-context";
import { errorText } from "../lib/errors";
import { plain } from "../lib/format";
import { LANGUAGES } from "../lib/i18n";
import { isIdleExpired, loadSession, SESSION_EVENT } from "../lib/session";
import type { MedicalInfo, PatientDetail } from "../types";

const PRINT_CSS = `
  @page { size: letter; margin: 0.6in; }
  @media print {
    .no-print { display: none !important; }
    body { background: white !important; }
    .print-page { box-shadow: none !important; padding: 0 !important; max-width: none !important; margin: 0 !important; }
    .print-page, .print-page * { -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; }
    .print-keep, tr, li { break-inside: avoid; }
    h1, h2 { break-after: avoid; }
  }
`;

/** Paper outlives the day, so the date is always written out. */
const stamp = (iso: string) => new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });

const GOES: Record<string, string> = { admit: "Admit", observe: "Keep and watch", discharge: "Go home", transfer: "Transfer" };

/** The whole chart on paper. Loaded fresh, so it matches the moment it was printed. */
export default function PatientPrintView() {
  const { hospitalId = "demo", patientId = "" } = useParams<{ hospitalId: string; patientId: string }>();
  const [chart, setChart] = useState<PatientDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!loadSession() || isIdleExpired()) {
      setError("Sign in on the clinician page first, then open this again.");
      return;
    }
    getPatientDetail(hospitalId, patientId).then(setChart, (e) => setError(errorText(e, "We couldn't open that chart.")));
  }, [hospitalId, patientId]);

  // This tab sits outside the clinician frame, so it watches the session itself.
  useEffect(() => {
    const check = () => {
      if (loadSession() && !isIdleExpired()) return;
      setChart(null);
      setError("You were signed out, so this chart was closed.");
    };
    const timer = window.setInterval(check, 30_000);
    window.addEventListener(SESSION_EVENT, check);
    window.addEventListener("storage", check);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener(SESSION_EVENT, check);
      window.removeEventListener("storage", check);
    };
  }, []);

  // Let the page settle for a moment, then open the print window.
  useEffect(() => {
    if (!chart) return;
    const t = window.setTimeout(() => window.print(), 350);
    return () => window.clearTimeout(t);
  }, [chart]);

  if (error || !chart)
    return (
      <div className="flex min-h-[100dvh] items-center justify-center px-6 text-center text-text-muted" role={error ? "alert" : "status"}>
        {error ?? (
          <>
            <Loader2 className="mr-2 animate-spin" size={18} aria-hidden /> Opening the chart
          </>
        )}
      </div>
    );

  return (
    <>
      <style>{PRINT_CSS}</style>
      <div className="no-print sticky top-0 z-10 border-b border-line bg-surface-lowest">
        <div className="mx-auto flex max-w-[8.5in] items-center justify-between px-4 py-3">
          <span className="text-sm text-text-muted">This is what will print.</span>
          <div className="flex items-center gap-2">
            <button type="button" onClick={() => window.print()} className="btn btn-primary btn-sm">
              <Printer size={14} aria-hidden /> Print
            </button>
            <button type="button" onClick={() => window.close()} className="btn btn-quiet btn-sm">
              <X size={14} aria-hidden /> Close
            </button>
          </div>
        </div>
      </div>
      <main className="print-page mx-auto my-6 max-w-[8.5in] bg-white p-6 text-[14px] leading-relaxed text-ink shadow-soft sm:p-10">
        <Chart chart={chart} />
      </main>
    </>
  );
}

function Chart({ chart }: { chart: PatientDetail }) {
  const ranked = rankedCauses(chart);
  const watchFor = (chart.differential ?? []).filter((d) => d.likelihood === "unranked");
  const orders = chart.workup_orders;
  const plan = chart.disposition;
  const card = chart.insurance_info;
  const language = LANGUAGES.find((l) => l.code === chart.language)?.english ?? chart.language;
  return (
    <>
      <header className="mb-5 border-b border-line pb-4">
        <h1 className="text-[32px] font-medium leading-tight">{chart.name}</h1>
        <p className="mt-1 text-text-muted">
          Arrived {stamp(chart.created_at)}. Speaks {language}. Record {chart.patient_id.slice(0, 8)}. Printed {stamp(new Date().toISOString())}.
        </p>
        <p className="mt-2 font-medium text-error">Draft. A clinician must check everything here before anyone acts on it.</p>
      </header>

      <Part title="How urgent">
        <Rows
          items={[
            ["At check-in", `Level ${chart.esi_level} of 5`],
            ["With vitals", chart.refined_esi_level ? `Level ${chart.refined_esi_level} of 5` : ""],
            ["Danger signs", chart.clinical_flags?.join(", ")],
            ["Next step", chart.triage_recommendation],
          ]}
        />
      </Part>
      <Part title="In their words" show={!!chart.transcript}>
        <p>“{chart.transcript}”</p>
      </Part>
      <Part title="Questions we asked" show={chart.followup_qa?.length > 0}>
        <Rows items={(chart.followup_qa ?? []).map((q) => [q.question, q.answer])} />
      </Part>
      <Part title="Summary" show={!!chart.clinician_prebrief && chart.clinician_prebrief.trim() !== chart.transcript?.trim()}>
        <p>{chart.clinician_prebrief}</p>
      </Part>
      <Part title="History they gave" show={!!chart.medical_info}>
        {chart.medical_info && <Rows items={history(chart.medical_info)} />}
      </Part>
      <Part title="Clinician notes" show={chart.notes?.length > 0}>
        {(chart.notes ?? []).map((n) => (
          <div key={n.note_id} className="mb-3">
            <p className="text-text-muted">
              {n.author}, {stamp(n.created_at)}
            </p>
            <p className="whitespace-pre-wrap">{n.text}</p>
          </div>
        ))}
      </Part>
      <Part title="Drafted note" show={!!chart.clinical_scribe_note}>
        <p className="whitespace-pre-wrap">{chart.clinical_scribe_note}</p>
      </Part>
      <Part title="What it could be" show={ranked.length > 0}>
        <ol className="list-decimal space-y-1.5 pl-5">
          {ranked.map((d) => (
            <li key={d.diagnosis}>
              <span className="font-medium">{d.diagnosis}</span>
              {d.icd10 && ` (${d.icd10})`}, {d.likelihood} likelihood{d.must_not_miss && ". Don't miss this one"}
              {d.rule_in?.length > 0 && <p>For: {d.rule_in.join(", ")}</p>}
              {d.rule_out?.length > 0 && <p>Against: {d.rule_out.join(", ")}</p>}
            </li>
          ))}
        </ol>
      </Part>
      <Part title="Don't miss these" show={watchFor.length > 0}>
        <p>{watchFor.map((d) => d.diagnosis).join(", ")}</p>
        <p className="text-text-muted">A standard list for this complaint, not a guess at what's likely.</p>
      </Part>
      <Part title={`Orders picked by ${chart.chosen_orders?.by || "the team"}`} show={!!chart.chosen_orders?.orders.length}>
        <p>{chart.chosen_orders?.orders.join(", ")}</p>
      </Part>
      <Part title="Suggested orders" show={[orders?.labs, orders?.imaging, orders?.monitoring, orders?.consults].some((x) => x?.length)}>
        <Rows
          items={[
            ["Labs", orders?.labs?.join(", ")],
            ["Imaging", orders?.imaging?.join(", ")],
            ["Watch", orders?.monitoring?.join(", ")],
            ["Call", orders?.consults?.join(", ")],
          ]}
        />
        {orders?.rationale && <p className="mt-1 text-text-muted">{orders.rationale}</p>}
      </Part>
      <Part title="Prescriptions" show={chart.prescriptions?.length > 0}>
        <Rows
          items={(chart.prescriptions ?? []).map((p) => [
            p.drug,
            [[p.dose, p.route, p.frequency, p.duration].filter(Boolean).join(", "), p.indication && `For ${p.indication}`, p.cautions].filter(Boolean).join(". "),
          ])}
        />
      </Part>
      <Part title="Where they go next" show={!!plan?.disposition}>
        <Rows
          items={[
            ["Plan", [GOES[plan?.disposition] ?? plain(plan?.disposition ?? ""), plan?.level_of_care].filter(Boolean).join(", ")],
            ["On hold", plan?.on_hold],
            ["Why", plan?.rationale],
            ["Time here", plan?.expected_los_hours > 0 ? `About ${plan.expected_los_hours} hours` : ""],
            ["Before they leave", plan?.discharge_criteria?.join(". ")],
            ["Come back if", plan?.return_precautions?.join(". ")],
          ]}
        />
      </Part>
      <Part title="Insurance" show={!!card && Object.values(card).some(Boolean)}>
        <Rows
          items={[
            ["Insurer", card?.provider],
            ["Plan", card?.plan_name],
            ["Member ID", card?.member_id],
            ["Group", card?.group_number],
            ["Name on card", card?.name_on_card],
            ["Pharmacy BIN", card?.bin],
            ["Pharmacy PCN", card?.pcn],
            ["Pharmacy group", card?.rx_group],
            ["Starts", card?.effective_date],
            ["Phone", card?.phone],
          ]}
        />
      </Part>
      <footer className="print-keep mt-12 grid grid-cols-2 gap-8 text-text-muted">
        <p className="border-t border-ink pt-1">Clinician signature</p>
        <p className="border-t border-ink pt-1">Date and time</p>
      </footer>
    </>
  );
}

function Part({ title, show = true, children }: { title: string; show?: boolean; children: ReactNode }) {
  if (!show) return null;
  return (
    <section className="mb-5">
      <h2 className="mb-2 border-b border-line pb-1 text-[17px] font-medium tracking-editorial">{title}</h2>
      {children}
    </section>
  );
}

/** Blank rows are left off the page. */
function Rows({ items }: { items: [string, string | null | undefined][] }) {
  return (
    <table className="w-full">
      <tbody>
        {items.map(([name, value], i) =>
          value ? (
            <tr key={i}>
              <th scope="row" className="w-44 py-0.5 pr-4 text-left align-top font-medium text-text-muted">
                {name}
              </th>
              <td className="py-0.5">{value}</td>
            </tr>
          ) : null,
        )}
      </tbody>
    </table>
  );
}

function history(info: MedicalInfo): [string, string][] {
  const known = (list: string[] | undefined) => (list ?? []).filter((x) => x && x.toLowerCase() !== "none");
  const yesNo = (v: boolean | null) => (v == null ? "" : v ? "Yes" : "No");
  return [
    ["Age", info.age != null ? String(info.age) : ""],
    ["Sex", info.sex ?? ""],
    ["Pregnant", info.pregnant ? (info.gestational_weeks ? `Yes, ${info.gestational_weeks} weeks` : "Yes") : ""],
    ["Allergies", known(info.allergies).map((a) => (info.allergy_severity?.[a] ? `${a} (${info.allergy_severity[a]})` : a)).join(", ") || "None reported"],
    ["Medicines", known(info.medications).map((m) => (/thinner/i.test(m) && info.blood_thinner_name ? `${m} (${info.blood_thinner_name})` : m)).join(", ") || "None reported"],
    ["Conditions", known(info.conditions).join(", ") || "None reported"],
    ["Smokes", yesNo(info.smoker)],
  ];
}
