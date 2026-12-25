import { useCallback, useEffect, useRef, useState } from "react";
import {
  GripVertical,
  Monitor,
  PanelLeft,
  PanelRight,
  RefreshCw,
  Smartphone,
} from "lucide-react";
import { loginClinician, needsSecondStep } from "../lib/api";
import { saveSession } from "../lib/session";
import { ResetDemoButton } from "../components/ui/ResetDemoButton";
import { Logo } from "../components/ui/Logo";

// Standalone split-screen showcase: patient intake (left) and the live clinician
// dashboard (right) side by side, each a same-origin iframe of the real /demo
// routes. A draggable divider resizes the two panes; preset buttons jump to
// common splits. On narrow screens the panes stack and the divider is hidden.
//
// The clinician pane is signed in automatically: this shell logs in as a demo
// clinician and writes the session to localStorage (shared across same-origin
// iframes), so the dashboard iframe loads authenticated with no click.
const DEMO_HOSPITAL = "demo";
const DEMO_CLINICIAN = { name: "Dr. Chen", pin: "224466" };
const MIN_PCT = 20; // never let a pane get narrower than this
const MAX_PCT = 80;

export default function ShowcaseDemo() {
  const [ready, setReady] = useState(false);
  const [nonce, setNonce] = useState(0); // bump to remount both iframes

  // Resizable split — leftPct is the patient pane's share of the width.
  const [leftPct, setLeftPct] = useState(45);
  const [dragging, setDragging] = useState(false);
  const [isWide, setIsWide] = useState(
    () => typeof window !== "undefined" && window.matchMedia("(min-width: 1024px)").matches,
  );
  const splitRef = useRef<HTMLDivElement>(null);

  // Track the lg breakpoint so the divider only applies when side-by-side.
  useEffect(() => {
    const mq = window.matchMedia("(min-width: 1024px)");
    const onChange = (e: MediaQueryListEvent) => setIsWide(e.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  useEffect(() => {
    // Best-effort auto-sign-in so the clinician pane is live immediately.
    let cancelled = false;
    loginClinician(DEMO_HOSPITAL, DEMO_CLINICIAN.name, DEMO_CLINICIAN.pin)
      .then((resp) => {
        if (!cancelled && !needsSecondStep(resp)) saveSession(resp);
      })
      .catch(() => {
        /* fall back to the dashboard's own sign-in screen */
      })
      .finally(() => {
        if (!cancelled) setReady(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const onPointerMove = useCallback((clientX: number) => {
    const el = splitRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const pct = ((clientX - rect.left) / rect.width) * 100;
    setLeftPct(Math.min(MAX_PCT, Math.max(MIN_PCT, pct)));
  }, []);

  // Window-level listeners during a drag so the pointer can travel over the
  // iframes (which are made non-interactive while dragging) without losing it.
  useEffect(() => {
    if (!dragging) return;
    const move = (e: PointerEvent) => onPointerMove(e.clientX);
    const up = () => setDragging(false);
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    return () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
    };
  }, [dragging, onPointerMove]);

  function reloadBoth() {
    setNonce((n) => n + 1);
  }

  const leftStyle = isWide ? { width: `${leftPct}%` } : undefined;
  const iframeInteractivity = dragging ? ("none" as const) : ("auto" as const);

  return (
    <div className="flex h-[100dvh] flex-col overflow-hidden bg-bed">
      {/* Top bar */}
      <header className="flex min-h-16 shrink-0 flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-2 sm:px-6">
        <div className="flex min-w-0 items-center gap-4">
          <Logo size={18} />
          <span className="hidden truncate text-[15px] text-text-muted lg:inline">
            Check in on the left, and watch the patient show up on the right.
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {/* Split presets — only meaningful on wide screens */}
          {isWide && (
            <div className="well mr-1 hidden items-center p-1 md:inline-flex">
              <PresetButton label="Bigger patient screen" icon={PanelLeft} active={leftPct >= 60} onClick={() => setLeftPct(65)} />
              <PresetButton label="Even split" icon={null} active={leftPct > 40 && leftPct < 60} onClick={() => setLeftPct(50)} text="Even" />
              <PresetButton label="Bigger clinician screen" icon={PanelRight} active={leftPct <= 40} onClick={() => setLeftPct(32)} />
            </div>
          )}
          <button
            onClick={reloadBoth}
            className="btn btn-quiet"
            title="Reload both panels"
          >
            <RefreshCw size={14} aria-hidden /> Reload
          </button>
          <ResetDemoButton hospitalId={DEMO_HOSPITAL} onDone={reloadBoth} />
        </div>
      </header>

      <h1 className="sr-only">Solace demo: the patient and the clinician, side by side</h1>

      {/* Split panes */}
      <div
        ref={splitRef}
        className={`flex min-h-0 flex-1 flex-col px-2 pb-2 lg:flex-row ${dragging ? "select-none cursor-col-resize" : ""}`}
      >
        {/* Patient — phone-framed on large screens */}
        <section
          style={leftStyle}
          className="flex min-h-0 flex-1 flex-col lg:flex-none"
        >
          <PaneLabel icon={Smartphone} title="Patient" subtitle="On their phone, in the waiting room" />
          <div className="flex min-h-0 flex-1 justify-center">
            <div className="h-full w-full overflow-hidden rounded-2xl bg-surface-lowest shadow-card lg:max-w-[430px]">
              <iframe
                key={`patient-${nonce}`}
                src={`/${DEMO_HOSPITAL}`}
                title="Patient intake"
                className="w-full h-full border-0"
                style={{ pointerEvents: iframeInteractivity }}
                allow="microphone; camera"
              />
            </div>
          </div>
        </section>

        {/* Drag handle — wide screens only */}
        {isWide && (
          <div
            role="separator"
            aria-orientation="vertical"
            aria-label="Resize panels"
            onPointerDown={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDoubleClick={() => setLeftPct(50)}
            className={`group relative w-4 shrink-0 cursor-col-resize`}
            title="Drag to resize. Double-click to split evenly."
          >
            <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 flex h-12 w-4 rounded-full bg-surface-lowest shadow-soft group-hover:shadow-card items-center justify-center">
              <GripVertical size={14} className="text-text-muted" aria-hidden />
            </div>
          </div>
        )}

        {/* Clinician — fills the remaining space */}
        <section className="flex flex-col min-h-0 flex-1">
          <PaneLabel icon={Monitor} title="Clinician" subtitle="Updates on its own" />
          <div className="min-h-0 flex-1 overflow-hidden rounded-2xl bg-surface shadow-card">
            {ready ? (
              <iframe
                key={`clinician-${nonce}`}
                src={`/${DEMO_HOSPITAL}/clinician`}
                title="Clinician dashboard"
                className="w-full h-full border-0"
                style={{ pointerEvents: iframeInteractivity }}
              />
            ) : (
              <div className="w-full h-full flex items-center justify-center text-sm text-text-muted">
                Getting the clinician side ready
              </div>
            )}
          </div>
        </section>
      </div>

    </div>
  );
}

function PaneLabel({
  icon: Icon,
  title,
  subtitle,
}: {
  icon: typeof Smartphone;
  title: string;
  subtitle: string;
}) {
  return (
    <div className="flex shrink-0 items-center gap-2 px-2 py-2">
      <Icon size={15} className="text-primary shrink-0" aria-hidden />
      <span className="text-[15px] font-medium">{title}</span>
      <span className="truncate text-[13px] text-text-muted">{subtitle}</span>
    </div>
  );
}

function PresetButton({
  label,
  icon: Icon,
  active,
  onClick,
  text,
}: {
  label: string;
  icon: typeof PanelLeft | null;
  active: boolean;
  onClick: () => void;
  text?: string;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={label}
      aria-label={label}
      aria-pressed={active}
      className={`inline-flex items-center justify-center gap-1 h-8 rounded-md px-2.5 text-[13px] font-medium transition-colors ${
        active ? "bg-surface-lowest text-ink shadow-soft" : "text-text-muted hover:text-ink"
      }`}
    >
      {Icon ? <Icon size={14} aria-hidden /> : null}
      {text ? <span>{text}</span> : null}
    </button>
  );
}
