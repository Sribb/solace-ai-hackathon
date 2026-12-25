import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { AlertCircle, Bell, Users2, X } from "lucide-react";
import OnboardingWizard from "../components/clinician/OnboardingWizard";
import { PainAlarm } from "../components/clinician/PainAlarm";
import { PatientCard } from "../components/clinician/PatientCard";
import { PageBody, PageHeader } from "../components/shell/PageHeader";
import { ResetDemoButton } from "../components/ui/ResetDemoButton";
import { TourLauncher } from "../components/tour/TourLauncher";
import { Tabs } from "../components/ui/Tabs";
import { usePollingPatients } from "../hooks/usePollingPatients";
import { useSession } from "../hooks/useSession";
import { getOnboarding, refillDemo } from "../lib/api";
import { formatWait } from "../lib/constants";
import { getRuntimeConfig } from "../lib/runtime-config";
import { heldFor } from "../lib/ehr";
import { clearSession } from "../lib/session";
import type { PatientSummary } from "../types";

function hasActiveAlarm(p: PatientSummary): boolean {
  return Boolean(
    p.pain_flagged &&
      p.pain_flagged_at &&
      (!p.pain_flag_acknowledged_at || p.pain_flag_acknowledged_at < p.pain_flagged_at)
  );
}

export default function ClinicianDashboard() {
  const { hospitalId = "demo" } = useParams<{ hospitalId: string }>();
  const session = useSession();
  const navigate = useNavigate();
  const isDemo = hospitalId === "demo";
  const { publicDemo } = getRuntimeConfig();
  const [status, setStatus] = useState<"waiting" | "all">("waiting");
  // First-run admin setup wizard, gated by the workspace's onboarded flag.
  // Null until the server says whether this workspace is set up.
  const [showOnboarding, setShowOnboarding] = useState<boolean | null>(null);
  const [arrivals, setArrivals] = useState<string[]>([]);
  const seenIdsRef = useRef<Set<string>>(new Set());

  // 4s polling so new patients show up "live-ish" without manual refresh.
  const { patients, loading, error, refetch } = usePollingPatients(hospitalId, !!session, 4_000, status);

  const openPatient = useCallback(
    (id: string) => navigate(`/${hospitalId}/clinician/patient/${id}`),
    [navigate, hospitalId]
  );

  useEffect(() => {
    if (!publicDemo || !isDemo) return;
    refillDemo(hospitalId)
      .then(refetch)
      .catch(() => {
        /* the board still works, only without sample patients */
      });
    // refetch changes identity with the filter; this should run once per sign-in.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [publicDemo, isDemo, hospitalId]);

  // Say who just walked in. The first load only seeds the list.
  useEffect(() => {
    if (!patients.length) return;
    const seen = seenIdsRef.current;
    const fresh = seen.size === 0 ? [] : patients.filter((p) => p.status === "waiting" && !seen.has(p.patient_id));
    patients.forEach((p) => seen.add(p.patient_id));
    if (fresh.length) setArrivals(fresh.map((p) => p.name || p.patient_id.slice(0, 8)));
  }, [patients]);
  useEffect(() => {
    if (!arrivals.length) return;
    const t = window.setTimeout(() => setArrivals([]), 8000);
    return () => window.clearTimeout(t);
  }, [arrivals]);

  // Any 401 in polling = token expired or revoked → back to sign-in.
  useEffect(() => {
    if (error && /401|unauthorized|expired|incorrect/i.test(error)) {
      clearSession("Your session ended. Sign in again to carry on.");
    }
  }, [error]);

  // Admins of a real (non-demo) workspace see the setup wizard until they
  // complete it. Non-admins and the demo workspace never see it.
  useEffect(() => {
    if (isDemo || session?.role !== "admin") return setShowOnboarding(false);
    getOnboarding(hospitalId)
      .then((s) => setShowOnboarding(!s.onboarded))
      .catch(() => setShowOnboarding(false));
  }, [session?.role, hospitalId, isDemo]);

  const stats = useMemo(() => {
    const waiting = patients.filter((p) => p.status === "waiting");
    const total = waiting.reduce((sum, p) => sum + (p.waited_minutes || 0), 0);
    return {
      waiting: waiting.length,
      alarms: patients.filter(hasActiveAlarm).length,
      withVitals: patients.filter((p) => p.refined_esi_level != null).length,
      avgWait: waiting.length ? Math.round(total / waiting.length) : 0,
    };
  }, [patients]);

  const empty = !loading && !error && patients.length === 0;

  return (
    <div className="glow relative min-h-full">
      <TourLauncher
        tourId="clinician-dashboard-v1"
        autoStart={showOnboarding === false && !heldFor(hospitalId)} // one thing at a time: those are waiting on them
        subjectId={session?.clinician_id}
        buttonPosition="bottom-right"
        buttonClassName="max-lg:!absolute max-lg:!bottom-auto max-lg:!right-3 max-lg:!top-5 max-lg:!bg-transparent max-lg:!shadow-none lg:!bottom-6 lg:!right-6"
      />
      {showOnboarding && <OnboardingWizard hospitalId={hospitalId} onDone={() => setShowOnboarding(false)} />}

      <PageHeader
        title="Waiting room"
        description="Sorted by need, not by who came in first. You make the final call."
        actions={
          <>
            {isDemo && (
              <ResetDemoButton
                hospitalId={hospitalId}
                onDone={() => {
                  seenIdsRef.current = new Set();
                  void refetch();
                }}
              />
            )}
            <Tabs
              id="queue"
              label="Which patients to show"
              value={status}
              onChange={setStatus}
              items={[
                { key: "waiting", label: "Waiting" },
                { key: "all", label: "Everyone" },
              ]}
            />
          </>
        }
      >
        <dl className="slab grid grid-cols-2 lg:grid-cols-4" data-tour="stat-strip">
          <Stat label="Waiting now" value={stats.waiting} />
          <Stat label="Pain alarms" value={stats.alarms} alert={stats.alarms > 0} />
          <Stat label="Average wait" value={formatWait(stats.avgWait)} />
          <Stat label="Vitals taken" value={`${stats.withVitals} of ${patients.length}`} />
        </dl>
      </PageHeader>

      <PageBody>
        <PainAlarm hospitalId={hospitalId} patients={patients} onOpenPatient={openPatient} onAfterAck={refetch} />

        {arrivals.length > 0 && (
          <div
            role="status"
            className="mb-3 flex animate-rise items-center gap-3 rounded-xl bg-night-soft px-4 py-3 text-white"
          >
            <Bell size={16} className="shrink-0 text-primary-bright" aria-hidden />
            <span className="min-w-0 truncate text-[15px]">
              {arrivals.length === 1
                ? `${arrivals[0]} just checked in.`
                : `${arrivals.length} people just checked in: ${arrivals.join(", ")}.`}
            </span>
            <button
              type="button"
              onClick={() => setArrivals([])}
              aria-label="Dismiss"
              className="ml-auto flex h-8 w-8 shrink-0 items-center justify-center rounded text-white/70 transition-colors hover:bg-white/10 hover:text-white"
            >
              <X size={16} aria-hidden />
            </button>
          </div>
        )}

        {error && (
          <div role="alert" className="mb-3 flex items-start gap-2.5 rounded-xl bg-error-container p-4 text-[15px] text-error">
            <AlertCircle size={17} className="mt-0.5 shrink-0" aria-hidden />
            {error}
          </div>
        )}

        {loading && patients.length === 0 && (
          <div className="grid gap-2.5" role="status" aria-label="Loading patients">
            {[0, 1, 2, 3, 4].map((i) => (
              <div key={i} className="h-[76px] animate-pulse rounded-xl bg-surface-lowest shadow-soft" />
            ))}
          </div>
        )}

        {empty && (
          <div className="slab flex flex-col items-center gap-2 px-6 py-16 text-center">
            <Users2 size={26} strokeWidth={1.5} className="text-primary" aria-hidden />
            <p className="mt-2 text-xl font-medium tracking-editorial">
              {status === "waiting" ? "Nobody is waiting" : "No patients yet"}
            </p>
            <p className="max-w-sm text-[15px] leading-relaxed text-text-muted">
              When someone scans the check-in code, they show up here on their own.
            </p>
          </div>
        )}

        <ul className="grid gap-2.5" data-tour="patient-queue">
          {patients.map((p) => (
            <PatientCard key={p.patient_id} patient={p} onOpen={openPatient} />
          ))}
        </ul>
      </PageBody>
    </div>
  );
}

function Stat({ label, value, alert = false }: { label: string; value: string | number; alert?: boolean }) {
  return (
    <div className="flex flex-col-reverse justify-end gap-1 px-5 py-4 [&:nth-child(even)]:border-l [&:nth-child(n+3)]:border-t lg:[&:nth-child(n+2)]:border-l lg:[&:nth-child(n+3)]:border-t-0 border-line">
      <dt className="text-[13px] text-text-muted">{label}</dt>
      <dd
        className={`text-[28px] font-medium leading-none tabular-nums tracking-editorial ${alert ? "text-error" : ""}`}
      >
        {value}
      </dd>
    </div>
  );
}
