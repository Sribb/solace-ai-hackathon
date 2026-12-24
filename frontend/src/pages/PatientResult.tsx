import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Loader2, ShieldCheck } from "lucide-react";
import { AudioPlayer } from "../components/patient/AudioPlayer";
import { CareAnswer } from "../components/patient/CareAnswer";
import { CareMessages } from "../components/patient/CareMessages";
import { ComfortProtocol } from "../components/patient/ComfortProtocol";
import { ESIBadge } from "../components/patient/ESIBadge";
import { PainEscalateButton } from "../components/patient/PainEscalateButton";
import { TextInstructions } from "../components/patient/TextInstructions";
import { EntryLayout } from "../components/shell/EntryLayout";
import { Logo } from "../components/ui/Logo";
import { usePageLanguage } from "../hooks/usePageLanguage";
import { getPublicPatient } from "../lib/api";
import { usePatientWords } from "../lib/patient-words";
import type { IntakeResponse, PublicPatient } from "../types";

const POLL_MS = 15_000;

function savedIntake(patientId: string): IntakeResponse | null {
  try {
    return JSON.parse(sessionStorage.getItem(`intake:${patientId}`) ?? "null") as IntakeResponse | null;
  } catch {
    return null;
  }
}

export default function PatientResult() {
  const { hospitalId = "demo", patientId = "" } = useParams<{ hospitalId: string; patientId: string }>();
  // The phone that did the check-in can show its answer at once. Any other phone waits for the server.
  const [fromIntake] = useState(() => savedIntake(patientId));
  const [live, setLive] = useState<PublicPatient | null>(null);
  const [problem, setProblem] = useState<"missing" | "offline" | null>(null);

  useEffect(() => {
    if (!patientId) return;
    let cancelled = false;
    let timer = 0;
    async function tick() {
      try {
        const p = await getPublicPatient(hospitalId, patientId);
        if (cancelled) return;
        setLive(p);
        setProblem(null);
      } catch (e) {
        if (cancelled) return;
        const missing = (e as { response?: { status?: number } }).response?.status === 404;
        setProblem(missing ? "missing" : "offline");
        if (missing) return;
      }
      timer = window.setTimeout(tick, POLL_MS);
    }
    void tick();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [hospitalId, patientId]);

  const result = live ?? fromIntake;
  const language = result?.language || "en";
  const words = usePatientWords(language);
  usePageLanguage(language);

  if (!result || !words) {
    return problem ? (
      <EntryLayout>
        <h1 className="text-[28px] font-medium leading-tight">
          {problem === "missing" ? "We couldn't find this check-in" : "We can't load your page right now"}
        </h1>
        <p className="mt-2 text-[17px] leading-relaxed text-text-muted">
          {problem === "missing"
            ? "The link may be old or cut off. Ask the front desk, or check in again."
            : "We'll keep trying. If you need help now, go to the front desk."}
        </p>
        {problem === "missing" && (
          <Link to={`/${hospitalId}`} className="btn btn-primary btn-lg mt-6 w-full">
            Check in
          </Link>
        )}
      </EntryLayout>
    ) : (
      <div className="glow flex min-h-[100dvh] flex-col items-center justify-center gap-3 p-6 text-center" role="status">
        <Loader2 size={30} strokeWidth={1.75} className="animate-spin text-primary" aria-hidden="true" />
        <div className="mt-1 text-[22px] font-medium tracking-editorial">Getting your answer ready</div>
        <div className="text-[15px] text-text-muted">This only takes a moment.</div>
      </div>
    );
  }

  const education = live?.patient_education;
  const educationPublishedAt = live?.patient_education_published_at;
  // Levels 1 and 2 are told they go next. A number of minutes would only contradict that.
  const waitRange = live?.status === "waiting" && live.esi_level >= 3 ? live.wait_estimate_range : null;
  const seen = live?.status === "seen";
  const level = result.esi_level;
  const [headline, body] = seen
    ? [words.seen_title, words.seen_body]
    : [words[`l${level}_title`], words[`l${level}_body`]];

  return (
    <div className="flex min-h-[100dvh] flex-col">
      <header
        className="aurora rounded-b-[32px] px-5 pb-10"
        style={{ paddingTop: "calc(1.5rem + env(safe-area-inset-top, 0px))" }}
      >
        <div className="mx-auto w-full max-w-xl">
          <Logo size={19} />
          {!seen && (
            <div className="mt-10 flex items-center gap-4">
              <span aria-hidden>
                <ESIBadge esiLevel={level} size="lg" showLabel={false} />
              </span>
              <p className="text-[15px] leading-snug text-white/85">
                {words.priority.replace("{n}", String(level))}
                <br />
                {words.priority_note}
              </p>
            </div>
          )}
          <h1 className={`${seen ? "mt-10" : "mt-6"} text-[34px] font-medium leading-[1.08] sm:text-[42px]`}>{headline}</h1>
          <p className="mt-3 text-[17px] leading-relaxed text-white/85">{body}</p>
        </div>
      </header>

      <main className="mx-auto flex w-full max-w-xl flex-1 flex-col gap-5 px-5 pb-24 pt-6">
        {!seen && result.care_recommendation && (
          <CareAnswer answer={result.care_recommendation} hospitalId={hospitalId} words={words} />
        )}

        <PainEscalateButton hospitalId={hospitalId} patientId={patientId} words={words} />

        {education && (
          <section className="panel flex animate-rise flex-col gap-4 p-5">
            <div>
              <div className="flex items-center gap-2 text-[15px] text-primary">
                <ShieldCheck size={16} aria-hidden />
                {words.from_team}
                {educationPublishedAt && (
                  <span className="tabular-nums text-text-muted">
                    {new Date(educationPublishedAt).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}
                  </span>
                )}
              </div>
              <h2 className="mt-2 text-[24px] font-medium leading-tight">{education.headline}</h2>
              <p className="mt-2 text-[17px] leading-relaxed">{education.what_we_are_doing}</p>
            </div>
            {education.things_to_do_at_home?.length > 0 && (
              <div>
                <h3 className="text-[17px] font-medium">{words.at_home}</h3>
                <ul className="ms-5 mt-1.5 flex list-disc flex-col gap-1.5 text-[17px] leading-relaxed marker:text-primary">
                  {education.things_to_do_at_home.map((step, i) => (
                    <li key={i}>{step}</li>
                  ))}
                </ul>
              </div>
            )}
            <div className="rounded-lg bg-warning-container p-4">
              <h3 className="text-[17px] font-medium">{words.come_back}</h3>
              <p className="mt-1 text-[17px] leading-relaxed">{education.when_to_come_back}</p>
            </div>
            {education.closing && <p className="text-[15px] text-text-muted">{education.closing}</p>}
          </section>
        )}

        {!education && !seen && (
          <section className="flex flex-col gap-3">
            <h2 className="mt-3 text-[26px] font-medium leading-tight">{words.waiting}</h2>
            {waitRange && (
              <div className="panel p-5">
                <div className="text-[15px] text-text-muted">{words.wait_label}</div>
                <div className="mt-1 text-[32px] font-medium leading-none tracking-editorial"><bdi dir="ltr">{waitRange}</bdi></div>
                <div className="mt-2.5 text-[15px] leading-relaxed text-text-muted">
                  {words.wait_note}
                </div>
              </div>
            )}
            <ComfortProtocol actions={result.comfort_protocol} />
          </section>
        )}

        <CareMessages hospitalId={hospitalId} patientId={patientId} words={words} />

        <TextInstructions hospitalId={hospitalId} patientId={patientId} words={words} />

        <footer className="pt-1 text-[13px] leading-relaxed text-text-muted">
          {words.footer}
        </footer>
      </main>

      <AudioPlayer audioUrl={result.audio_url} />
    </div>
  );
}
