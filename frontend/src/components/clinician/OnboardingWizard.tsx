import { useEffect, useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import { ArrowRight, Building2, Check, Copy, QrCode } from "lucide-react";
import { Button } from "../ui/Button";
import { completeOnboarding, getOnboarding, type OnboardingStatus } from "../../lib/api";
import { getRuntimeConfig } from "../../lib/runtime-config";
import { TeamManager } from "./TeamManager";

// First-run admin setup, shown over the dashboard until the workspace is marked
// onboarded. Three steps: confirm workspace, invite the team (and clear any
// pending join requests), share the patient QR. No emojis — clinical product.
type Props = {
  hospitalId: string;
  onDone: () => void;
};

const STEPS = ["Workspace", "Your team", "Patient check-in"] as const;

export default function OnboardingWizard({ hospitalId, onDone }: Props) {
  const [step, setStep] = useState(0);
  const [status, setStatus] = useState<OnboardingStatus | null>(null);

  const [finishing, setFinishing] = useState(false);
  const [copied, setCopied] = useState(false);

  const patientUrl = `${getRuntimeConfig().publicUrl || window.location.origin}/h/${hospitalId}`;

  useEffect(() => {
    // Only the name on screen comes from this, so the steps still work without it.
    getOnboarding(hospitalId).then(setStatus, () => undefined);
  }, [hospitalId]);

  async function handleFinish() {
    setFinishing(true);
    try {
      await completeOnboarding(hospitalId);
      onDone();
    } finally {
      setFinishing(false);
    }
  }

  async function copyPatientUrl() {
    try {
      await navigator.clipboard.writeText(patientUrl);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      /* ignore */
    }
  }

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-night/60" role="dialog" aria-modal="true" aria-labelledby="setup-title">
      <div
        className="max-h-[90dvh] w-full max-w-lg animate-rise overflow-y-auto rounded-2xl bg-surface-lowest shadow-lifted"
        style={{ paddingBottom: "env(safe-area-inset-bottom, 0px)" }}
      >
        <div className="p-7 flex flex-col gap-6">
          <div>
            <h1 id="setup-title" className="text-[30px] font-medium leading-tight">Set up {status?.name || "your workspace"}</h1>
            <p className="mt-1.5 text-[15px] text-text-muted">Three short steps, and you can change any of it later.</p>
          </div>

          <ol className="grid grid-cols-3 gap-2" aria-label="Setup steps">
            {STEPS.map((label, i) => (
              <li key={label} aria-current={i === step ? "step" : undefined}>
                <span className={`block h-1.5 rounded-full transition-colors ${i <= step ? "bg-primary" : "bg-surface-high"}`} />
                <span className={`mt-2 block text-[13px] ${i === step ? "font-medium" : "text-text-muted"}`}>{label}</span>
              </li>
            ))}
          </ol>

          {/* Step 0 — workspace */}
          {step === 0 && (
            <div className="flex flex-col gap-4">
              <div className="flex items-start gap-3 well p-4">
                <Building2 size={20} className="text-primary mt-0.5 shrink-0" aria-hidden />
                <div>
                  <div className="text-[17px] font-medium">{status?.name || hospitalId}</div>
                  <div className="text-[13px] text-text-muted mt-0.5">
                    Your private workspace, at /h/{hospitalId}. Nobody outside your team can see it.
                  </div>
                </div>
              </div>
              <p className="text-[15px] leading-relaxed text-text-muted">
                You&apos;re signed in as the admin. Next, invite your care team and share the patient
                check-in link. You can change your team later in Operations, under Your team.
              </p>
            </div>
          )}

          {/* Step 1 — team + requests */}
          {step === 1 && <TeamManager hospitalId={hospitalId} />}

          {/* Step 2 — patient QR */}
          {step === 2 && (
            <div className="flex flex-col items-center gap-4">
              <div className="flex items-center gap-2 text-[17px] font-medium self-start">
                <QrCode size={16} className="text-primary" aria-hidden />
                Patients check in here
              </div>
              <div className="panel p-4">
                <QRCodeSVG value={patientUrl} size={168} fgColor="#0D211B" />
              </div>
              <div className="flex items-center gap-2 w-full">
                <code className="flex-1 flex items-center h-11 px-3 truncate rounded-md bg-surface-low tabular-nums text-xs">
                  {patientUrl}
                </code>
                <Button variant="secondary" onClick={copyPatientUrl} className="px-3 shrink-0">
                  {copied ? <Check size={16} aria-hidden /> : <Copy size={16} aria-hidden />}
                  {copied ? "Copied" : "Copy"}
                </Button>
              </div>
              <p className="text-[13px] text-text-muted leading-relaxed text-center">
                Print this code for your waiting room, or share the link. Patients scan it to start
                checking in. There's no app to download.
              </p>
            </div>
          )}

          {/* Footer nav */}
          <div className="flex items-center justify-between gap-3 pt-1">
            <button
              onClick={() => (step === 0 ? onDone() : setStep((s) => s - 1))}
              className="btn btn-quiet"
            >
              {step === 0 ? "Skip for now" : "Back"}
            </button>
            {step < STEPS.length - 1 ? (
              <Button onClick={() => setStep((s) => s + 1)}>
                Continue <ArrowRight size={16} aria-hidden />
              </Button>
            ) : (
              <Button onClick={handleFinish} loading={finishing}>
                Finish setup <Check size={16} aria-hidden />
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
