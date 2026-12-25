import { lazy, Suspense, useEffect, useId, type ComponentType } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Link2, Link2Off, TriangleAlert } from "lucide-react";
import { ESIBadge } from "../components/patient/ESIBadge";
import { Tabs } from "../components/ui/Tabs";
import { PatientWorkspaceProvider, usePatientWorkspace } from "../components/workspace/PatientWorkspaceContext";
import { useTabParam } from "../hooks/useTabParam";
import { ESI_COLORS, UNKNOWN_ESI } from "../lib/constants";

function tab(id: string, label: string, load: () => Promise<{ default: ComponentType }>) {
  return { id, label, load, Component: lazy(load) };
}

const TABS = [
  tab("overview", "Overview", () => import("../components/workspace/tabs/OverviewTab")),
  tab("copilot", "Copilot", () => import("../components/workspace/tabs/CopilotTab")),
  tab("scribe", "Scribe", () => import("../components/workspace/tabs/ScribeTab")),
  tab("reasoning", "Reasoning", () => import("../components/workspace/tabs/ReasoningTab")),
  tab("coding", "Coding", () => import("../components/workspace/tabs/CodingTab")),
  tab("letters", "Letters", () => import("../components/workspace/tabs/LettersTab")),
  tab("prior-auth", "Prior auth", () => import("../components/workspace/tabs/PriorAuthTab")),
  tab("ehr", "Hospital record", () => import("../components/workspace/tabs/EhrTab")),
  tab("care-gaps", "Care gaps", () => import("../components/workspace/tabs/CareGapsTab")),
  tab("result-closure", "Results", () => import("../components/workspace/tabs/ResultClosureTab")),
];

const TAB_ITEMS = TABS.map(({ id, label }) => ({ key: id, label }));

/** An acuity score and where it came from. */
function Score({ label, level }: { label: string; level: number | null | undefined }) {
  return (
    <div className="flex items-center gap-2.5">
      {level == null ? (
        <span className="flex h-11 w-11 items-center justify-center rounded-md border border-dashed border-ink/25 text-text-muted">
          <span aria-hidden>?</span>
        </span>
      ) : (
        <ESIBadge esiLevel={level} showLabel={false} />
      )}
      <span className="leading-tight">
        <span className="block text-[13px] text-text-muted">{label}</span>
        <span className="block text-[15px] font-medium">
          {level == null ? "Needs vitals" : (ESI_COLORS[level] || UNKNOWN_ESI).label}
        </span>
      </span>
    </div>
  );
}

/** Who this is and how urgent. Stays in view while the page scrolls. */
function WorkspaceHeader({
  hospitalId,
  activeTab,
  onSelectTab,
  tablistId,
}: {
  hospitalId: string;
  activeTab: string;
  onSelectTab: (id: string) => void;
  tablistId: string;
}) {
  const { patient, loading, ehrLinked } = usePatientWorkspace();
  const info = patient?.medical_info;
  const facts = [
    info?.age != null ? `${info.age} years old` : null,
    info?.sex || null,
    // MRN means the hospital's own number. Ours is only for finding the check-in in Solace.
    patient ? (patient.ehr_mrn ? `MRN ${patient.ehr_mrn}` : `check-in ${patient.patient_id.slice(0, 8)}`) : null,
  ].filter(Boolean);

  return (
    <header className="mx-auto w-full max-w-6xl px-5 pt-5 sm:px-8 sm:pt-6">
      <Link
        to={`/${hospitalId}/clinician`}
        className="-ml-2 inline-flex h-8 items-center gap-1.5 rounded px-2 text-sm text-text-muted transition-colors hover:text-ink"
      >
        <ArrowLeft size={15} aria-hidden /> Waiting room
      </Link>

      <div className="mt-3 flex flex-wrap items-end justify-between gap-x-8 gap-y-5">
        <div className="min-w-0">
          <h1 className="truncate text-[32px] font-medium leading-[1.1] sm:text-[38px]">
            {patient?.name || (loading ? "Loading" : "Patient")}
          </h1>
          <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-2 text-[15px] text-text-muted">
            {facts.length > 0 && (
              <span className="first-letter:uppercase" title={patient ? `Solace check-in ${patient.patient_id}` : undefined}>
                {facts.join(", ")}
              </span>
            )}
            {patient && (
              <span className={`tag ${ehrLinked ? "bg-primary-fixed text-primary" : "bg-surface-high/70 text-text-muted"}`}>
                {ehrLinked ? <Link2 size={12} aria-hidden /> : <Link2Off size={12} aria-hidden />}
                {ehrLinked ? "Linked to EHR" : "Not linked to EHR"}
              </span>
            )}
            {patient?.pain_flagged && (
              <span className="tag bg-error-container text-error">
                <TriangleAlert size={12} aria-hidden /> Pain got worse
              </span>
            )}
          </div>
        </div>
        {patient && (
          <div className="flex flex-wrap items-center gap-x-7 gap-y-3">
            <Score label="At check-in" level={patient.esi_level} />
            <Score label="With vitals" level={patient.refined_esi_level} />
          </div>
        )}
      </div>

      <div className="mt-6">
        <Tabs id={tablistId} label="Patient workspace" items={TAB_ITEMS} value={activeTab} onChange={onSelectTab} />
      </div>
    </header>
  );
}

function WorkspaceBody({ hospitalId, tablistId }: { hospitalId: string; tablistId: string }) {
  const [activeTab, setActiveTab] = useTabParam(TAB_ITEMS, TABS[0].id);
  const { Component } = TABS.find((t) => t.id === activeTab) ?? TABS[0];

  // The other tabs are small. Fetch them once the first one is up, so switching is instant.
  useEffect(() => {
    const t = window.setTimeout(() => TABS.forEach((tab) => void tab.load().catch(() => {})), 1500);
    return () => window.clearTimeout(t);
  }, []);

  return (
    <div className="glow min-h-full">
      <WorkspaceHeader
        hospitalId={hospitalId}
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        tablistId={tablistId}
      />
      <div
        key={activeTab}
        role="tabpanel"
        id={`${tablistId}-panel-${activeTab}`}
        aria-labelledby={`${tablistId}-tab-${activeTab}`}
        className="mx-auto w-full max-w-6xl animate-rise px-5 pb-20 pt-6 sm:px-8"
      >
        <Suspense
          fallback={
            <div className="grid gap-3" role="status" aria-label="Loading">
              <div className="h-40 animate-pulse rounded-xl bg-surface-lowest shadow-soft" />
              <div className="h-64 animate-pulse rounded-xl bg-surface-lowest shadow-soft" />
            </div>
          }
        >
          <Component />
        </Suspense>
      </div>
    </div>
  );
}

export default function PatientDetailPage() {
  const { hospitalId = "demo", patientId = "" } = useParams<{
    hospitalId?: string;
    patientId?: string;
  }>();
  const tablistId = useId();

  return (
    <PatientWorkspaceProvider key={patientId} hospitalId={hospitalId} patientId={patientId}>
      <WorkspaceBody hospitalId={hospitalId} tablistId={tablistId} />
    </PatientWorkspaceProvider>
  );
}
