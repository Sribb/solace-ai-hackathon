import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { Hospital, Mail } from "lucide-react";
import { loginClinician, needsSecondStep, requestMagicLink, type SecondStep as Step } from "../../lib/api";
import { getRuntimeConfig } from "../../lib/runtime-config";
import { saveSession, sessionEndedBecause } from "../../lib/session";
import { EntryLayout } from "../shell/EntryLayout";
import { Button, CtaButton } from "../ui/Button";
import { errorText } from "../../lib/errors";
import { SecondStep } from "./SecondStep";

const DEMO_CLINICIANS = ["Dr. Chen", "Dr. Patel", "Dr. Kim"];

/** Saving the session is what lets the visitor in: the shell is listening for it. */
export default function SignIn({ hospitalId }: { hospitalId: string }) {
  const notice = sessionEndedBecause();
  // PIN sign-in is a demo-only convenience; real tenants use email links.
  const isDemo = hospitalId === "demo";
  // The public demo has no mail service, so it offers the PIN sign-in alone.
  const { publicDemo } = getRuntimeConfig();
  const { pathname, search } = useLocation();
  const [step, setStep] = useState<Step | null>(null);

  if (step) {
    return (
      <EntryLayout>
        <SecondStep hospitalId={hospitalId} step={step} onDone={saveSession} onStartOver={() => setStep(null)} />
      </EntryLayout>
    );
  }

  return (
    <EntryLayout
      headline="Know who needs you first."
      sub="Every patient's story, in English, sorted by need, before the room is ready."
    >
      <h1 className="text-[28px] font-medium leading-tight">Sign in</h1>
      <p className="mt-2 text-[15px] leading-relaxed text-text-muted">
        {publicDemo
          ? "Use a demo PIN, or try a practice hospital's sign-in. Every patient here is made up."
          : "We'll email you a link that signs you in once. There's no password to remember."}
      </p>
      {notice && (
        <p role="status" className="mt-4 rounded-md bg-warning-container px-3.5 py-2.5 text-sm text-warning">
          {notice}
        </p>
      )}

      <div className="mt-6 flex flex-col gap-5">
        {!publicDemo && <MagicLink hospitalId={hospitalId} />}

        {!publicDemo && <Divider>or</Divider>}
        <Link to={`/${hospitalId}/ehr?back=${encodeURIComponent(pathname + search)}`} className="btn btn-secondary btn-lg w-full">
          <Hospital size={18} strokeWidth={1.75} aria-hidden />
          Sign in with your hospital
        </Link>

        {isDemo && (
          <>
            <Divider>or use a demo PIN</Divider>
            <PinForm hospitalId={hospitalId} onSecondStep={setStep} />
          </>
        )}
      </div>

      <p className="mt-6 text-[13px] leading-relaxed text-text-muted">
        You'll be signed out after 15 minutes away, or 30 minutes in total.
      </p>
    </EntryLayout>
  );
}

function Divider({ children }: { children: string }) {
  return (
    <div className="flex items-center gap-3 text-[13px] text-text-muted">
      <span className="h-px flex-1 bg-line" />
      {children}
      <span className="h-px flex-1 bg-line" />
    </div>
  );
}

function PinForm({ hospitalId, onSecondStep }: { hospitalId: string; onSecondStep: (step: Step) => void }) {
  const [name, setName] = useState(DEMO_CLINICIANS[0]);
  const [pin, setPin] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);

  async function submit() {
    if (checking || pin.length < 4) return;
    setError(null);
    setChecking(true);
    try {
      const answer = await loginClinician(hospitalId, name, pin);
      if (needsSecondStep(answer)) onSecondStep(answer);
      else saveSession(answer);
    } catch (e) {
      const said = errorText(e, "We couldn't sign you in. Try again in a moment.");
      if ((e as { response?: { status?: number } }).response?.status === 401 || /incorrect/i.test(said)) {
        setError("That name and PIN don't match. Check the PIN and try again.");
      } else {
        setError(said);
      }
      setPin("");
      setChecking(false);
    }
  }

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <label className="flex flex-col gap-1.5">
        <span className="label">Name</span>
        <select value={name} onChange={(e) => setName(e.target.value)} className="field field-lg w-full">
          {DEMO_CLINICIANS.map((n) => (
            <option key={n} value={n}>
              {n}
            </option>
          ))}
        </select>
      </label>
      <label className="flex flex-col gap-1.5">
        <span className="label">PIN</span>
        <input
          type="password"
          inputMode="numeric"
          autoComplete="off"
          value={pin}
          aria-invalid={!!error}
          onChange={(e) => {
            setPin(e.target.value);
            if (error) setError(null);
          }}
          placeholder="6 digits"
          className="field field-lg w-full"
        />
      </label>
      {error && (
        <p role="alert" className="-mt-1 text-sm text-error">
          {error}
        </p>
      )}
      <p className="well px-3.5 py-2.5 text-[13px] leading-relaxed text-text-muted">
        <span className="font-medium text-ink">Demo PINs:</span> Dr. Chen 224466, Dr. Patel 113355, Dr. Kim 667788
      </p>
      <CtaButton type="submit" fullWidth disabled={pin.length < 4} loading={checking}>
        {checking ? "Signing in" : "Sign in"}
      </CtaButton>
    </form>
  );
}

function MagicLink({ hospitalId }: { hospitalId: string }) {
  const [email, setEmail] = useState("");
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [devLink, setDevLink] = useState<string | null>(null);

  async function submit() {
    const addr = email.trim();
    if (sending) return;
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(addr)) {
      setError("Enter a full email address, like you@hospital.org.");
      return;
    }
    setError(null);
    setSending(true);
    try {
      const resp = await requestMagicLink(hospitalId, addr);
      setSent(true);
      // dev_link only present in local/sandbox: lets us follow the link without email.
      if (resp.dev_link) setDevLink(resp.dev_link);
    } catch (e) {
      setError(errorText(e, "We couldn't send your link. Try again in a moment."));
    } finally {
      setSending(false);
    }
  }

  if (sent) {
    return (
      <div className="well flex flex-col gap-2 p-4">
        <p className="flex items-center gap-2 font-medium">
          <Mail size={17} strokeWidth={1.75} className="text-primary" aria-hidden /> Check your inbox
        </p>
        <p className="text-sm leading-relaxed text-text-muted">
          If <span className="font-medium text-ink">{email.trim()}</span> is registered here, a sign-in link is on its
          way. It works once and expires soon.
        </p>
        {devLink && (
          <a href={devLink} className="break-all text-sm font-medium text-primary underline underline-offset-2">
            Dev mode: open your sign-in link
          </a>
        )}
        <button
          type="button"
          onClick={() => {
            setSent(false);
            setDevLink(null);
          }}
          className="self-start text-sm text-text-muted underline underline-offset-2 hover:text-ink"
        >
          Use a different email
        </button>
      </div>
    );
  }

  return (
    <form
      noValidate
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <label className="flex flex-col gap-1.5">
        <span className="label">Work email</span>
        <input
          type="email"
          inputMode="email"
          autoComplete="email"
          value={email}
          aria-invalid={!!error}
          onChange={(e) => {
            setEmail(e.target.value);
            if (error) setError(null);
          }}
          placeholder="you@hospital.org"
          className="field field-lg w-full"
        />
      </label>
      {error && (
        <p role="alert" className="text-sm text-error">
          {error}
        </p>
      )}
      <Button type="submit" fullWidth loading={sending}>
        {sending ? "Sending your link" : "Email me a sign-in link"}
      </Button>
    </form>
  );
}
