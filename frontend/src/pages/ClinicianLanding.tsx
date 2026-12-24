import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Activity,
  Building2,
  Check,
  ClipboardList,
  Copy,
  LogIn,
  Mail,
  Mic,
  ShieldCheck,
} from "lucide-react";
import { Button, CtaButton } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { Logo } from "../components/ui/Logo";
import { Tabs } from "../components/ui/Tabs";
import { provisionHospital, requestMagicLink, type ProvisionedHospital } from "../lib/api";
import { errorText } from "../lib/errors";

// Marketing / entry landing page for the clinician side of Solace.
// Hero -> value props -> "for hospitals" workspace provisioning -> sign-in CTA.
// Clinical product, so no emoji.

type ValueProp = {
  icon: typeof Mic;
  title: string;
  body: string;
};

const VALUE_PROPS: ValueProp[] = [
  {
    icon: Mic,
    title: "It writes the note",
    body: "Visit audio becomes a structured note while you stay with the patient. You read it, fix it and sign it.",
  },
  {
    icon: Activity,
    title: "It sorts by need",
    body: "Each patient gets a priority from 1 to 5, with the reasons shown, so you can check the call before you trust it.",
  },
  {
    icon: ClipboardList,
    title: "It works with your chart",
    body: "Notes, orders and next steps go back through SMART on FHIR, so the record stays in one place.",
  },
  {
    icon: ShieldCheck,
    title: "It drafts the paperwork",
    body: "Eligibility checks, prior auth packets, coding ideas and inbox replies are ready for you to review.",
  },
];

export default function ClinicianLanding() {
  const navigate = useNavigate();
  const [hospitalName, setHospitalName] = useState("");
  const [requestedSlug, setRequestedSlug] = useState("");
  const [adminEmail, setAdminEmail] = useState("");
  const [provisioning, setProvisioning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<ProvisionedHospital | null>(null);
  const [copied, setCopied] = useState(false);

  // Two onboarding paths: start a new practice (provision) vs join an existing one.
  const [path, setPath] = useState<"start" | "join">("start");
  const [joinSlug, setJoinSlug] = useState("");
  const [joinEmail, setJoinEmail] = useState("");
  const [joinSending, setJoinSending] = useState(false);
  const [joinSent, setJoinSent] = useState(false);
  const [joinError, setJoinError] = useState<string | null>(null);

  async function handleJoin(e: React.FormEvent) {
    e.preventDefault();
    const slug = joinSlug.trim().toLowerCase().replace(/^.*\/h\//, "").replace(/\/.*$/, "");
    const addr = joinEmail.trim();
    if (joinSending || !slug || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(addr)) {
      setJoinError("Enter your workspace and a valid work email.");
      return;
    }
    setJoinError(null);
    setJoinSending(true);
    try {
      // If this email is already a clinician at that workspace (e.g. invited by
      // an admin), a sign-in link is emailed. Otherwise nothing is sent. The
      // response is generic, so this never reveals who belongs where.
      await requestMagicLink(slug, addr);
      setJoinSent(true);
    } catch (err) {
      setJoinError(errorText(err, "We could not reach that workspace. Check the name."));
    } finally {
      setJoinSending(false);
    }
  }

  async function handleProvision(e: React.FormEvent) {
    e.preventDefault();
    if (!hospitalName.trim() || provisioning) return;
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(adminEmail.trim())) {
      setError("Enter a full admin email. It's the one you'll sign in with.");
      return;
    }
    setProvisioning(true);
    setError(null);
    try {
      const result = await provisionHospital(
        hospitalName.trim(),
        requestedSlug.trim(),
        adminEmail.trim(),
      );
      setCreated(result);
    } catch (err) {
      setError(
        errorText(err, "We could not create that workspace. Try a different name."),
      );
    } finally {
      setProvisioning(false);
    }
  }

  async function handleCopy() {
    if (!created) return;
    try {
      await navigator.clipboard.writeText(created.clinician_url);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("That didn't copy. Select the link and copy it yourself.");
    }
  }

  return (
    <div className="min-h-[100dvh] bg-bed">
      <div className="aurora rounded-b-[40px]">
        <header className="mx-auto flex w-full max-w-6xl items-center justify-between px-6 py-6">
          <Logo size={21} />
          <Link to="/demo/clinician" className="btn bg-white/10 text-white hover:bg-white/20">
            Sign in
          </Link>
        </header>
        <section className="mx-auto w-full max-w-6xl px-6 pb-20 pt-16 md:pb-32 md:pt-28">
          <h1 className="max-w-4xl text-[46px] font-normal leading-[1] sm:text-[68px] lg:text-[88px]">
            Spend the visit with the patient
          </h1>
          <p className="mt-7 max-w-xl text-lg leading-relaxed text-white/85 md:text-xl">
            Solace listens, sorts by need, writes the note and drafts the paperwork. You check it and make every call.
          </p>
          <div className="mt-10 flex flex-col gap-3 sm:flex-row sm:items-center">
            <CtaButton onClick={() => navigate("/demo/clinician")}>Open the waiting room</CtaButton>
            <Link to="/demo" className="btn btn-lg bg-white/10 text-white hover:bg-white/20">
              See the patient side
            </Link>
          </div>
        </section>
      </div>

      <section className="mx-auto w-full max-w-6xl px-6 py-20 md:py-28">
        <h2 className="max-w-2xl text-[34px] font-medium leading-[1.08] md:text-[48px]">One place for the whole visit</h2>
        <p className="mt-4 max-w-xl text-[17px] leading-relaxed text-text-muted">
          Everything goes back to the chart, and every change is logged.
        </p>
        <div className="slab mt-10 grid gap-2 p-2 md:grid-cols-2">
          {VALUE_PROPS.map(({ icon: Icon, title, body }) => (
            <div key={title} className="panel p-6 sm:p-8">
              <Icon size={24} strokeWidth={1.5} className="text-primary" aria-hidden />
              <h3 className="mt-8 text-[24px] font-medium leading-tight">{title}</h3>
              <p className="mt-2 text-[17px] leading-relaxed text-text-muted">{body}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Get started — two paths: start a new practice, or join an existing one */}
      <section id="get-started" className="mx-auto w-full max-w-6xl px-6 pb-24">
        <div className="mb-10">
          <Tabs
            id="path"
            label="How you want to start"
            value={path}
            onChange={setPath}
            items={[
              { key: "start", label: "Start a new workspace", icon: Building2 },
              { key: "join", label: "Join my hospital", icon: LogIn },
            ]}
          />
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-10 items-start">
          <div>
            {path === "start" ? (
              <>
                <h2 className="text-[34px] font-medium leading-[1.08] md:text-[42px]">
                  Set up your own workspace
                </h2>
                <p className="mt-4 text-[17px] leading-relaxed text-text-muted">
                  You get your own private workspace and become its first admin. Invite
                  your team by email, share the check-in link, and you can start.
                </p>
                <ul className="mt-6 space-y-3">
                  {[
                    "Your own web address",
                    "You choose who joins",
                    "Other hospitals can't see your patients",
                  ].map((item) => (
                    <li key={item} className="flex items-start gap-2 text-text-muted">
                      <Check size={18} className="text-success mt-0.5 shrink-0" aria-hidden />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              <>
                <h2 className="text-[34px] font-medium leading-[1.08] md:text-[42px]">
                  Join your hospital&apos;s workspace
                </h2>
                <p className="mt-4 text-[17px] leading-relaxed text-text-muted">
                  Already on a team that uses Solace? Enter your workspace and work email,
                  and we'll send you a sign-in link.
                </p>
                <ul className="mt-6 space-y-3">
                  {[
                    "No password. We email you a link that works once",
                    "Your admin invites you, and nobody else can see who is on the team",
                    "Not invited yet? Ask your admin to add your email",
                  ].map((item) => (
                    <li key={item} className="flex items-start gap-2 text-text-muted">
                      <Check size={18} className="text-success mt-0.5 shrink-0" aria-hidden />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </div>

          {path === "join" ? (
            <Card tone="lowest" className="flex flex-col gap-5">
              {joinSent ? (
                <div className="flex flex-col gap-3">
                  <div className="flex items-center gap-2 text-ink">
                    <Mail size={20} className="text-primary" aria-hidden />
                    <h3 className="text-[24px] font-medium leading-tight">Check your inbox</h3>
                  </div>
                  <p className="text-text-muted leading-relaxed">
                    If <span className="font-medium text-ink">{joinEmail.trim()}</span> is on the
                    care team at that workspace, a single-use sign-in link is on its way. It
                    expires shortly.
                  </p>
                  <p className="text-sm text-text-muted">
                    Not invited yet? Ask your workspace admin to add your email in the
                    workspace settings.
                  </p>
                  <Button variant="tertiary" onClick={() => setJoinSent(false)} className="self-start">
                    Use a different email
                  </Button>
                </div>
              ) : (
                <form onSubmit={handleJoin} className="flex flex-col gap-5">
                  <h3 className="text-[24px] font-medium leading-tight">Sign in to your workspace</h3>
                  <div>
                    <label htmlFor="join-slug" className="label mb-1.5 block">
                      Workspace name or URL
                    </label>
                    <input
                      id="join-slug"
                      type="text"
                      value={joinSlug}
                      onChange={(e) => setJoinSlug(e.target.value)}
                      placeholder="riverside-general"
                      required
                      className="field field-lg w-full tabular-nums"
                    />
                    <p className="mt-1.5 text-[13px] leading-relaxed text-text-muted">
                      It comes after /h/ in your workspace link.
                    </p>
                  </div>
                  <div>
                    <label htmlFor="join-email" className="label mb-1.5 block">
                      Work email
                    </label>
                    <input
                      id="join-email"
                      type="email"
                      inputMode="email"
                      autoComplete="email"
                      value={joinEmail}
                      onChange={(e) => setJoinEmail(e.target.value)}
                      placeholder="you@hospital.org"
                      required
                      className="field field-lg w-full"
                    />
                  </div>
                  {joinError && (
                    <p className="text-sm text-error" role="alert">
                      {joinError}
                    </p>
                  )}
                  <Button type="submit" loading={joinSending} disabled={!joinSlug.trim() || !joinEmail.trim()}>
                    {joinSending ? "Sending link" : "Email me a sign-in link"}
                  </Button>
                </form>
              )}
            </Card>
          ) : (
          <Card tone="lowest" className="flex flex-col gap-5">
            {created ? (
              <div className="flex flex-col gap-4">
                <div className="flex items-center gap-2 text-success">
                  <Check size={20} aria-hidden />
                  <h3 className="text-[24px] font-medium leading-tight">
                    Workspace created
                  </h3>
                </div>
                <p className="text-text-muted">
                  {created.name} is ready at{" "}
                  <span className="tabular-nums text-ink">{created.slug}</span>.
                </p>

                <div>
                  <span className="label mb-1.5 block">
                    Link for your team
                  </span>
                  <div className="flex items-center gap-2">
                    <code className="flex-1 flex items-center h-11 px-3 truncate rounded-md bg-surface-low tabular-nums text-sm">
                      {created.clinician_url}
                    </code>
                    <Button
                      variant="secondary"
                      onClick={handleCopy}
                      aria-label="Copy clinician URL"
                      className="px-3 shrink-0"
                    >
                      {copied ? <Check size={16} aria-hidden /> : <Copy size={16} aria-hidden />}
                      {copied ? "Copied" : "Copy"}
                    </Button>
                  </div>
                </div>

                <div>
                  <span className="label mb-1.5 block">
                    Link for patients
                  </span>
                  <code className="flex items-center h-11 px-3 truncate rounded-md bg-surface-low tabular-nums text-sm">
                    {created.patient_url}
                  </code>
                </div>

                {created.admin_invited && (
                  <div className="rounded-md bg-surface-low ring-1 ring-line px-4 py-3 flex flex-col gap-2">
                    <div className="flex items-center gap-2 text-sm font-semibold text-ink">
                      <Mail size={16} className="text-primary" aria-hidden />
                      Finish setup from your inbox
                    </div>
                    <p className="text-[13px] text-text-muted leading-relaxed">
                      We emailed a single-use sign-in link to{" "}
                      <span className="font-medium text-ink">{adminEmail.trim()}</span>. Open it to
                      land in your onboarding wizard and invite your team.
                    </p>
                    {created.admin_dev_link && (
                      <a
                        href={created.admin_dev_link}
                        className="text-[13px] font-semibold text-primary hover:underline break-all"
                      >
                        Dev mode: follow your admin sign-in link
                      </a>
                    )}
                  </div>
                )}

                <div className="flex flex-col sm:flex-row gap-3 pt-1">
                  {!created.admin_invited && (
                    <Button onClick={() => navigate(created.clinician_path)}>
                      Open clinician workspace
                    </Button>
                  )}
                  <Button
                    variant="tertiary"
                    onClick={() => {
                      setCreated(null);
                      setHospitalName("");
                      setRequestedSlug("");
                      setAdminEmail("");
                    }}
                  >
                    Create another
                  </Button>
                </div>
              </div>
            ) : (
              <form onSubmit={handleProvision} className="flex flex-col gap-5">
                <h3 className="text-[24px] font-medium leading-tight">
                  Create your workspace
                </h3>

                <div>
                  <label
                    htmlFor="hospital-name"
                    className="label mb-1.5 block"
                  >
                    Hospital name
                  </label>
                  <input
                    id="hospital-name"
                    type="text"
                    value={hospitalName}
                    onChange={(e) => setHospitalName(e.target.value)}
                    placeholder="Riverside General Hospital"
                    required
                    className="field field-lg w-full"
                  />
                </div>

                <div>
                  <label
                    htmlFor="admin-email"
                    className="label mb-1.5 block"
                  >
                    Your work email <span className="text-text-muted/70">(admin)</span>
                  </label>
                  <input
                    id="admin-email"
                    type="email"
                    inputMode="email"
                    autoComplete="email"
                    value={adminEmail}
                    onChange={(e) => setAdminEmail(e.target.value)}
                    placeholder="you@hospital.org"
                    required
                    className="field field-lg w-full"
                  />
                  <p className="mt-1.5 text-[13px] leading-relaxed text-text-muted">
                    You become the workspace admin. We email you a single-use sign-in link to
                    finish setup, so there's no password.
                  </p>
                </div>

                <div>
                  <label
                    htmlFor="hospital-slug"
                    className="label mb-1.5 block"
                  >
                    Web address you'd like{" "}
                    <span className="text-text-muted/70">(optional)</span>
                  </label>
                  <input
                    id="hospital-slug"
                    type="text"
                    value={requestedSlug}
                    onChange={(e) => setRequestedSlug(e.target.value)}
                    placeholder="riverside-general"
                    className="field field-lg w-full tabular-nums"
                  />
                  <p className="mt-1.5 text-[13px] leading-relaxed text-text-muted">
                    If someone already has it, we'll add to it so yours is unique.
                  </p>
                </div>

                {error && (
                  <p className="text-sm text-error" role="alert">
                    {error}
                  </p>
                )}

                <Button type="submit" loading={provisioning} disabled={!hospitalName.trim()}>
                  {provisioning ? "Creating workspace" : "Create workspace"}
                </Button>
              </form>
            )}
          </Card>
          )}
        </div>
      </section>

      <footer className="mx-auto w-full max-w-6xl px-6 pb-10 text-[15px] text-text-muted">
        Solace helps clinicians decide. It doesn't decide for them.
      </footer>
    </div>
  );
}

ClinicianLanding.displayName = "ClinicianLanding";
