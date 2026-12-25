import { useState } from "react";
import { errorText } from "../../lib/errors";
import { finishSignIn, type SecondStep as Step, type SignedIn } from "../../lib/api";
import { CtaButton } from "../ui/Button";

type Props = { hospitalId: string; step: Step; onDone: (session: SignedIn) => void; onStartOver: () => void };

/**
 * A code from the clinician's phone, after the email link or PIN. The first time, they also
 * connect an authenticator app and write down their spare codes.
 */
export function SecondStep({ hospitalId, step, onDone, onStartOver }: Props) {
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const [done, setDone] = useState<{ session: SignedIn; spares: string[] } | null>(null);
  const settingUp = step.needs === "setup";

  async function submit() {
    if (checking || code.trim().length < 6) return;
    setChecking(true);
    setError(null);
    try {
      const { recovery_codes, ...session } = await finishSignIn(hospitalId, step.ticket, code);
      if (recovery_codes) setDone({ session, spares: recovery_codes });
      else onDone(session);
    } catch (e) {
      if ((e as { response?: { status?: number } }).response?.status === 410) return onStartOver();
      setError(errorText(e, "We couldn't check that code. Try again in a moment."));
      setCode("");
    } finally {
      setChecking(false);
    }
  }

  if (done) {
    return (
      <div className="flex flex-col gap-4">
        <h1 className="text-[28px] font-medium leading-tight">Save your spare codes</h1>
        <p className="text-[15px] leading-relaxed text-text-muted">
          If you lose your phone, one of these signs you in. Each works once. Write them down or put them in a password
          manager. We can't show them again.
        </p>
        <ul className="well grid grid-cols-2 gap-x-6 gap-y-2 px-4 py-3.5 font-mono text-[15px]">
          {done.spares.map((spare) => (
            <li key={spare}>{spare}</li>
          ))}
        </ul>
        <CtaButton type="button" fullWidth onClick={() => onDone(done.session)}>
          I saved them
        </CtaButton>
      </div>
    );
  }

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <h1 className="text-[28px] font-medium leading-tight">{settingUp ? "Protect your account" : "Enter your code"}</h1>
      {settingUp ? (
        <>
          <p className="text-[15px] leading-relaxed text-text-muted">
            Open an authenticator app on your phone, such as Google Authenticator or Apple Passwords. Scan this square, then
            type the six digits it shows.
          </p>
          {step.qr && <SquareCode rows={step.qr} />}
          <p className="text-[13px] leading-relaxed text-text-muted">
            Can't scan it? Type this key into the app instead:{" "}
            <span className="break-all font-mono text-ink">{step.key?.match(/.{1,4}/g)?.join(" ")}</span>
          </p>
        </>
      ) : (
        <p className="text-[15px] leading-relaxed text-text-muted">
          Type the six digits from your authenticator app. No phone? Use one of your spare codes.
        </p>
      )}
      <label className="flex flex-col gap-1.5">
        <span className="label">Code</span>
        <input
          autoFocus
          value={code}
          onChange={(e) => {
            setCode(e.target.value);
            if (error) setError(null);
          }}
          inputMode={settingUp ? "numeric" : "text"}
          autoComplete="one-time-code"
          maxLength={12}
          aria-invalid={!!error}
          className="field field-lg w-full tabular-nums"
        />
      </label>
      {error && (
        <p role="alert" className="-mt-1 text-sm text-error">
          {error}
        </p>
      )}
      <CtaButton type="submit" fullWidth disabled={code.trim().length < 6 || checking}>
        {checking ? "Checking" : "Continue"}
      </CtaButton>
    </form>
  );
}

function SquareCode({ rows }: { rows: string[] }) {
  // Four empty squares on every side, or phones can't find the edges.
  const size = rows.length + 8;
  const path = rows.flatMap((row, y) => [...row].map((dark, x) => (dark === "1" ? `M${x + 4} ${y + 4}h1v1h-1z` : ""))).join("");
  return (
    <svg
      viewBox={`0 0 ${size} ${size}`}
      role="img"
      aria-label="Square code for your authenticator app"
      shapeRendering="crispEdges"
      className="mx-auto w-52 rounded-md bg-white"
    >
      <path d={path} fill="#000" />
    </svg>
  );
}
