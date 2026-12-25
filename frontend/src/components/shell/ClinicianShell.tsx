import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useParams } from "react-router-dom";
import { QRCodeSVG } from "qrcode.react";
import {
  BookOpen,
  FileText,
  Hospital,
  Inbox,
  LogOut,
  Menu,
  Mic,
  Network,
  ShieldCheck,
  Users2,
  Workflow,
  X,
  type LucideIcon,
} from "lucide-react";
import { useInboxCount } from "../../hooks/useInboxCount";
import { useSession } from "../../hooks/useSession";
import * as pages from "../../lib/pages";
import { getRuntimeConfig } from "../../lib/runtime-config";
import { signOut } from "../../lib/ehr";
import { bumpActivity, clearSession, isIdleExpired, loadSession, type Session } from "../../lib/session";
import { FinishLink } from "../ehr/FinishLink";
import { Logo } from "../ui/Logo";

const SignIn = lazy(() => import("../clinician/SignIn"));

const ACTIVITY_EVENTS = ["mousemove", "keydown", "click", "touchstart"] as const;

type NavItem = { to: string; label: string; icon: LucideIcon; preload: () => void; end?: boolean };

const NAV: NavItem[] = [
  { to: "", label: "Waiting room", icon: Users2, preload: pages.ClinicianDashboard.preload, end: true },
  { to: "/scribe", label: "Scribe", icon: Mic, preload: pages.ClinicianScribe.preload },
  { to: "/inbox", label: "Inbox", icon: Inbox, preload: pages.ClinicianInbox.preload },
  { to: "/letters", label: "Letters and forms", icon: FileText, preload: pages.ClinicianLetters.preload },
  { to: "/tools", label: "Clinical tools", icon: BookOpen, preload: pages.ClinicianTools.preload },
  { to: "/ops", label: "Operations", icon: Network, preload: pages.ClinicianOps.preload },
  { to: "/workflows", label: "Workflows", icon: Workflow, preload: pages.WorkflowsAdmin.preload },
];

/**
 * The frame around every clinician page. It stays mounted while the page inside it
 * changes, so moving between tools swaps one panel instead of rebuilding the screen.
 */
export default function ClinicianShell() {
  const { hospitalId = "demo" } = useParams<{ hospitalId: string }>();
  const session = useSession();
  const { pathname } = useLocation();
  const scrollRef = useRef<HTMLElement>(null);
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    scrollRef.current?.scrollTo(0, 0);
    setMenuOpen(false);
  }, [pathname]);

  // Opening a patient is the most common next step, so have it ready.
  useEffect(() => {
    if (!session) return;
    const t = window.setTimeout(() => {
      pages.PatientDetailPage.preload();
      void import("../workspace/tabs/OverviewTab");
    }, 1200);
    return () => window.clearTimeout(t);
  }, [session]);

  // Sign out after 15 minutes away, on whichever page was left open.
  const signedIn = !!session;
  const inbox = useInboxCount(hospitalId, signedIn);
  useEffect(() => {
    if (!signedIn) return;
    const check = () => {
      if (isIdleExpired()) signOut("You were signed out after 15 minutes away.");
      else if (!loadSession()) clearSession("Your session ended. Sign in again to carry on.");
      else return true;
      return false;
    };
    // Before counting this visit as activity, or reopening a tab would undo the timeout.
    if (!check()) return;
    // A laptop that slept wakes with its timers behind, so the first touch checks too.
    const onActivity = () => check() && bumpActivity();
    ACTIVITY_EVENTS.forEach((evt) => window.addEventListener(evt, onActivity, { passive: true }));
    bumpActivity();
    const timer = window.setInterval(check, 60_000);
    return () => {
      clearInterval(timer);
      ACTIVITY_EVENTS.forEach((evt) => window.removeEventListener(evt, onActivity));
    };
  }, [signedIn]);

  useEffect(() => {
    if (!menuOpen) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setMenuOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [menuOpen]);

  // Every clinician URL asks for sign-in in place, so a link to a chart still opens that
  // chart afterwards.
  if (!session) {
    return (
      <Suspense fallback={<div className="min-h-[100dvh] bg-night" />}>
        <SignIn hospitalId={hospitalId} />
      </Suspense>
    );
  }

  return (
    <div className="flex h-[100dvh] flex-col bg-bed lg:flex-row">
      <div className="flex h-14 shrink-0 items-center justify-between px-4 lg:hidden">
        <Logo size={17} />
        <button
          type="button"
          onClick={() => setMenuOpen(true)}
          aria-label="Open menu"
          aria-expanded={menuOpen}
          className="btn btn-quiet h-10 w-10 px-0"
        >
          <Menu size={20} aria-hidden />
        </button>
      </div>

      <aside className="hidden w-[244px] shrink-0 lg:block">
        <Sidebar session={session} inbox={inbox} />
      </aside>

      {menuOpen && (
        <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label="Menu">
          <button
            type="button"
            aria-label="Close menu"
            onClick={() => setMenuOpen(false)}
            className="absolute inset-0 h-full w-full bg-night/50"
          />
          <div className="absolute inset-y-0 left-0 w-[280px] animate-rise rounded-r-2xl bg-bed shadow-lifted">
            <button
              type="button"
              onClick={() => setMenuOpen(false)}
              aria-label="Close menu"
              className="btn btn-quiet absolute right-2 top-3 z-10 h-10 w-10 px-0"
            >
              <X size={18} aria-hidden />
            </button>
            <Sidebar session={session} inbox={inbox} />
          </div>
        </div>
      )}

      <div className="min-h-0 min-w-0 flex-1 lg:py-2 lg:pr-2">
        <main
          ref={scrollRef}
          className="relative h-full overflow-y-auto overflow-x-hidden rounded-t-2xl bg-surface shadow-soft lg:rounded-2xl"
        >
          <FinishLink hospitalId={hospitalId} name={session.name} />
          <Suspense fallback={<PageSkeleton />}>
            <Outlet />
          </Suspense>
        </main>
      </div>
    </div>
  );
}

function Sidebar({ session, inbox }: { session: Session; inbox: { waiting: number; urgent: boolean } }) {
  const { hospitalId = "demo" } = useParams<{ hospitalId: string }>();
  const { pathname, search } = useLocation();
  const base = `/${hospitalId}/clinician`;
  const onPatient = pathname.includes("/clinician/patient/");
  const initials = session.name
    .replace(/^Dr\.\s*/i, "")
    .split(" ")
    .map((s) => s[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  return (
    <div className="flex h-full flex-col overflow-y-auto px-3 pb-3 pt-6">
      <div className="px-3 text-ink">
        <Logo size={19} />
      </div>

      <nav aria-label="Clinician" className="mt-8 flex flex-col gap-0.5" data-tour="admin-nav">
        {NAV.map(({ to, label, icon: Icon, preload, end }) => (
          <NavLink
            key={label}
            to={base + to}
            end={end}
            onPointerEnter={preload}
            onFocus={preload}
            className={({ isActive }) =>
              `flex h-10 items-center gap-3 rounded-md px-3 text-[15px] transition-colors ${
                isActive || (end && onPatient)
                  ? "bg-surface-lowest font-medium text-ink shadow-soft"
                  : "text-text-muted hover:bg-ink/5 hover:text-ink"
              }`
            }
          >
            <Icon size={17} strokeWidth={1.75} aria-hidden />
            {label}
            {to === "/inbox" && inbox.waiting > 0 && (
              <span
                className={`ml-auto min-w-6 rounded-full px-2 py-0.5 text-center text-[13px] font-medium tabular-nums ${
                  inbox.urgent ? "bg-error text-white" : "bg-primary-fixed text-primary-container"
                }`}
              >
                {inbox.waiting}
                <span className="sr-only">{inbox.urgent ? " waiting, at least one urgent" : " waiting for a reply"}</span>
              </span>
            )}
          </NavLink>
        ))}
      </nav>

      <div className="mt-auto flex flex-col gap-2 pt-8">
        <NavLink
          to={`/${hospitalId}/qr`}
          data-tour="checkin-qr"
          className="slab flex items-center gap-3 p-3 transition-shadow hover:shadow-card"
        >
          <span className="rounded bg-white p-1">
            <QRCodeSVG
              value={`${getRuntimeConfig().publicUrl || window.location.origin}/${hospitalId}`}
              size={64}
              bgColor="#FFFFFF"
              fgColor="#0D211B"
            />
          </span>
          <span className="text-[13px] font-medium leading-snug text-ink">
            Patients scan this to check in
          </span>
        </NavLink>

        <Link
          to={session.ehr ? `${base}/tools?tab=records` : `/${hospitalId}/ehr?back=${encodeURIComponent(pathname + search)}`}
          className="flex items-center gap-2 rounded-md px-3 py-1.5 text-[13px] text-text-muted transition-colors hover:bg-ink/5 hover:text-ink"
        >
          {session.ehr ? <ShieldCheck size={14} className="shrink-0 text-primary" aria-hidden /> : <Hospital size={14} className="shrink-0" aria-hidden />}
          <span className="truncate" title={session.ehr?.place}>{session.ehr ? `Connected to ${session.ehr.place}` : "Connect your hospital"}</span>
        </Link>

        <div className="flex items-center gap-2.5 px-2 py-1">
          <span
            aria-hidden
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary-dim text-xs font-semibold text-primary-container"
          >
            {initials}
          </span>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-sm font-medium">{session.name}</span>
            <span className="block truncate text-xs capitalize text-text-muted">{session.role}</span>
          </span>
          <button
            type="button"
            onClick={() => signOut()}
            aria-label="Sign out"
            title="Sign out"
            className="btn btn-quiet h-9 w-9 px-0"
          >
            <LogOut size={16} aria-hidden />
          </button>
        </div>
      </div>
    </div>
  );
}

/** Same bones as a real page, so nothing jumps when it arrives. */
export function PageSkeleton() {
  return (
    <div className="mx-auto w-full max-w-6xl px-5 pt-9 sm:px-8" role="status" aria-label="Loading">
      <div className="h-9 w-64 animate-pulse rounded-md bg-surface-high" />
      <div className="mt-3 h-5 w-96 max-w-full animate-pulse rounded bg-surface-high/70" />
      <div className="mt-8 grid gap-3">
        {[0, 1, 2].map((i) => (
          <div key={i} className="h-[76px] animate-pulse rounded-xl bg-surface-lowest shadow-soft" />
        ))}
      </div>
    </div>
  );
}
