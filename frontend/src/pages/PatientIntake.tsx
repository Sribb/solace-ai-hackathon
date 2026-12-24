import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, Loader2 } from "lucide-react";
import { FollowupQuestions, toAnswerList } from "../components/patient/FollowupQuestions";
import { IdScanner } from "../components/patient/IdScanner";
import { InsuranceScanner } from "../components/patient/InsuranceScanner";
import { LanguageGate } from "../components/patient/LanguageGate";
import { MedicalInfoForm } from "../components/patient/MedicalInfoForm";
import { RecordMatched } from "../components/patient/intake/RecordMatched";
import { RecordStep, type InputMode } from "../components/patient/intake/RecordStep";
import { StepHeading } from "../components/patient/intake/StepHeading";
import { WelcomeStep } from "../components/patient/intake/WelcomeStep";
import { EntryLayout } from "../components/shell/EntryLayout";
import { CtaButton } from "../components/ui/Button";
import { Logo } from "../components/ui/Logo";
import { ProgressDots } from "../components/ui/ProgressDots";
import { recordingName, useAudioRecorder } from "../hooks/useAudioRecorder";
import { usePageLanguage } from "../hooks/usePageLanguage";
import { identityLookup, postIntake, postTranscribe, startIntake, type IdentityLookupResult } from "../lib/api";
import { checkInError, checkInForm, failure, type FollowupAnswer } from "../lib/intake-form";
import { t, type LangCode } from "../lib/i18n";
import { getRuntimeConfig } from "../lib/runtime-config";
import type { FollowupQuestion, InsuranceFields, MedicalInfo } from "../types";

type Step = "language" | "id-scan" | "welcome" | "medical" | "insurance" | "record" | "followups" | "submitting";

const emptyMedical: MedicalInfo = {
  age: null,
  sex: null,
  pregnant: null,
  gestational_weeks: null,
  allergies: [],
  allergy_severity: {},
  medications: [],
  blood_thinner_name: null,
  conditions: [],
  diabetes_type: null,
  heart_failure_class: null,
  smoker: null,
};

const allSteps: Step[] = ["language", "id-scan", "welcome", "medical", "insurance", "record", "followups", "submitting"];
// Reading a card or a photo needs a vision model, which the public demo has not got.
const NEEDS_VISION: Step[] = ["id-scan", "insurance"];

function sleep(ms: number) {
  return new Promise((r) => setTimeout(r, ms));
}

export default function PatientIntake() {
  const { hospitalId = "demo" } = useParams<{ hospitalId: string }>();
  const navigate = useNavigate();
  const recorder = useAudioRecorder();

  const { publicDemo } = getRuntimeConfig();
  const stepOrder = publicDemo ? allSteps.filter((s) => !NEEDS_VISION.includes(s)) : allSteps;
  const [step, setStep] = useState<Step>("language");
  const [name, setName] = useState("");
  const [medical, setMedical] = useState<MedicalInfo>(emptyMedical);
  const [insurance, setInsurance] = useState<InsuranceFields | null>(null);
  const [photo, setPhoto] = useState<File | null>(null);
  const [textFallback, setTextFallback] = useState("");
  // The demo has no speech service, only what the visitor's browser can do.
  const [inputMode, setInputMode] = useState<InputMode>(publicDemo ? "type" : "voice");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [transcript, setTranscript] = useState<string>("");
  const [preferredLanguage, setPreferredLanguage] = useState<LangCode>("en");
  const [followups, setFollowups] = useState<FollowupQuestion[]>([]);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [intakeToken, setIntakeToken] = useState<string | null>(null);
  const idempotencyKeyRef = useRef<string>(crypto.randomUUID());
  const [consentGranted, setConsentGranted] = useState(false);

  // A record found from their ID or insurance card. A note stays up on the later steps
  // so they know where the filled-in answers came from.
  const [ehrMatched, setEhrMatched] = useState<IdentityLookupResult | null>(null);
  const ehrAttemptedInsuranceRef = useRef(false);

  const applyEhrMatch = (result: IdentityLookupResult) => {
    if (!result.matched || !result.prefill) return;
    setMedical((cur) => ({
      ...cur,
      age: result.prefill?.age ?? cur.age,
      sex: result.prefill?.sex ?? cur.sex,
      allergies: result.prefill?.allergies ?? cur.allergies,
      medications: result.prefill?.medications ?? cur.medications,
      conditions: result.prefill?.conditions ?? cur.conditions,
    }));
    if (result.ehr_record?.name && !name) {
      setName(result.ehr_record.name.split(" ")[0]);
    }
    setEhrMatched(result);
  };

  // No match from their ID? The member number on the insurance card is the next best thing.
  useEffect(() => {
    if (ehrMatched || ehrAttemptedInsuranceRef.current) return;
    const memberId = (insurance?.member_id || "").trim();
    if (!memberId) return;
    ehrAttemptedInsuranceRef.current = true;
    identityLookup(hospitalId, {
      first_name: "",
      last_name: "",
      dob: "",
      insurance_member_id: memberId,
      insurance_provider: insurance?.provider || "",
    })
      .then((r) => {
        if (r.matched) applyEhrMatch(r);
      })
      .catch(() => {
        // They can still type it in themselves.
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [insurance?.member_id, ehrMatched, hospitalId]);

  usePageLanguage(preferredLanguage);

  useEffect(() => {
    startIntake(hospitalId)
      .then((r) => setIntakeToken(r.token))
      .catch(() => {
        // Submitting asks for a new one.
      });
  }, [hospitalId]);

  // The language and ID screens have no dots, and neither does the spinner at the end.
  const userSteps = stepOrder.filter(
    (s) => s !== "language" && s !== "id-scan" && s !== "submitting"
  );
  const currentUserStep = userSteps.indexOf(step as (typeof userSteps)[number]);

  function canAdvance(): boolean {
    if (step === "language") return true;
    if (step === "welcome") return name.trim().length > 0 && consentGranted;
    if (step === "medical") return medical.age !== null && !!medical.sex;
    if (step === "insurance") return true;
    if (step === "record") {
      if (inputMode === "type" || recorder.permissionDenied) return textFallback.trim().length > 3;
      return !!recorder.audioBlob;
    }
    if (step === "followups") return followups.every((q) => answers[q.id]?.trim());
    return false;
  }

  async function transcribeWithRetry(): Promise<void> {
    const form = new FormData();
    const usingVoice =
      inputMode === "voice" && !recorder.permissionDenied && !!recorder.audioBlob;
    // The browser may already have turned their voice into words. If not, the server does it.
    const liveTxt = (recorder.liveTranscript || "").trim();
    if (usingVoice && liveTxt.length >= 3) {
      form.append("pre_transcribed_text", liveTxt);
    } else if (usingVoice && recorder.audioBlob) {
      form.append("audio_file", recorder.audioBlob, recordingName(recorder.audioBlob));
    } else {
      form.append("pre_transcribed_text", textFallback.trim());
    }
    form.append("medical_info", JSON.stringify(medical));
    form.append("preferred_language", preferredLanguage);
    form.append("consent_granted", consentGranted ? "true" : "false");

    let resp;
    try {
      resp = await postTranscribe(hospitalId, form);
    } catch (e) {
      // A busy server usually clears up in a second or two. Try once more before bothering them.
      if (![429, 502, 503, 504].includes(failure(e).status ?? 0)) throw e;
      await sleep(1500);
      resp = await postTranscribe(hospitalId, form);
    }
    setTranscript(resp.transcript);
    setFollowups(resp.followups);
    if (resp.followups.length === 0) await finalize(resp.transcript, []);
    else setStep("followups");
  }

  async function handleNext() {
    if (!canAdvance() || busy) return;
    setError(null);

    if (step !== "record" && step !== "followups") {
      return setStep(stepOrder[stepOrder.indexOf(step) + 1]);
    }

    if (step === "record") {
      setBusy(true);
      try {
        await transcribeWithRetry();
      } catch (e) {
        const { status, detail } = failure(e);
        const cantHear = status === 503 || /transcri|whisper/i.test(detail);
        if (cantHear && inputMode === "voice") {
          setInputMode("type");
          setError(t("error_transcription_down", preferredLanguage));
        } else {
          setError(checkInError(e, preferredLanguage));
        }
      } finally {
        setBusy(false);
      }
      return;
    }

    if (step === "followups") {
      await finalize(transcript, toAnswerList(followups, answers));
    }
  }

  async function finalize(transcriptText: string, followupAnswers: FollowupAnswer[]) {
    setStep("submitting");
    setBusy(true);
    const checkIn = {
      name,
      medical,
      insurance,
      photo,
      language: preferredLanguage,
      consent: consentGranted,
      key: idempotencyKeyRef.current,
      record: ehrMatched,
    };
    try {
      let result;
      try {
        result = await postIntake(hospitalId, await checkInForm(checkIn, transcriptText, followupAnswers, intakeToken));
      } catch (e) {
        const { status, detail } = failure(e);
        if (status !== 403 || !/intake token|scan the QR/i.test(detail)) throw e;
        // They took longer than the pass lasts. Get a new one and send the same answers.
        const fresh = await startIntake(hospitalId);
        setIntakeToken(fresh.token);
        result = await postIntake(hospitalId, await checkInForm(checkIn, transcriptText, followupAnswers, fresh.token));
      }
      sessionStorage.setItem(`intake:${result.patient_id}`, JSON.stringify(result));
      navigate(`/${hospitalId}/result/${result.patient_id}`);
    } catch (e) {
      setError(checkInError(e, preferredLanguage));
      setStep(followupAnswers.length ? "followups" : "record");
    } finally {
      setBusy(false);
    }
  }

  function handleBack() {
    const idx = stepOrder.indexOf(step);
    if (idx > 0) setStep(stepOrder[idx - 1]);
  }

  if (step === "language") {
    return (
      <LanguageGate
        selected={preferredLanguage}
        onSelect={setPreferredLanguage}
        onContinue={() => setStep(stepOrder[1])}
      />
    );
  }

  // Optional. A returning patient gets their history filled in.
  if (step === "id-scan") {
    return (
      <EntryLayout>
        <h1 className="mb-6 text-[28px] font-medium leading-tight">{t("welcome_title", preferredLanguage)}</h1>
        <IdScanner
          hospitalId={hospitalId}
          language={preferredLanguage}
          onSkip={() => setStep("welcome")}
          onMatched={(result: IdentityLookupResult) => {
            applyEhrMatch(result);
            setStep("welcome");
          }}
        />
      </EntryLayout>
    );
  }

  return (
    <div className="glow relative flex min-h-[100dvh] flex-col">
      <header
        className="mx-auto flex w-full max-w-xl items-center justify-between px-5 pb-2"
        style={{ paddingTop: "calc(1.25rem + env(safe-area-inset-top, 0px))" }}
      >
        <div className="flex h-11 items-center gap-1">
          {step !== "welcome" && step !== "submitting" && (
            <button
              type="button"
              onClick={handleBack}
              aria-label={t("back_button", preferredLanguage)}
              className="btn btn-quiet -ms-3 h-11 w-11 px-0"
            >
              <ArrowLeft size={20} className="rtl:-scale-x-100" aria-hidden="true" />
            </button>
          )}
          <Logo size={18} />
        </div>
        {step !== "submitting" && (
          <ProgressDots total={userSteps.length} current={currentUserStep + 1} />
        )}
      </header>

      {ehrMatched?.matched && step !== "submitting" && <RecordMatched name={ehrMatched.ehr_record?.name} />}

      <main className="mx-auto flex w-full max-w-xl flex-1 flex-col gap-6 px-5 pb-8 pt-6">
        <div key={step} className="flex animate-rise flex-col gap-6">
            {step === "welcome" && (
              <WelcomeStep
                language={preferredLanguage}
                publicDemo={publicDemo}
                name={name}
                onName={setName}
                consent={consentGranted}
                onConsent={setConsentGranted}
                onChangeLanguage={() => setStep("language")}
              />
            )}

            {step === "medical" && (
              <>
                <StepHeading title={t("medical_title", preferredLanguage)} subtitle={t("medical_subtitle", preferredLanguage)} />
                <MedicalInfoForm value={medical} onChange={setMedical} language={preferredLanguage} />
              </>
            )}

            {step === "insurance" && (
              <>
                <StepHeading title={t("insurance_title", preferredLanguage)} subtitle={t("insurance_subtitle", preferredLanguage)} />
                <InsuranceScanner hospitalId={hospitalId} value={insurance} onChange={setInsurance} onSkip={() => setStep("record")} />
              </>
            )}

            {step === "record" && (
              <RecordStep
                language={preferredLanguage}
                recorder={recorder}
                mode={inputMode}
                onMode={setInputMode}
                text={textFallback}
                onText={setTextFallback}
                photo={photo}
                onPhoto={setPhoto}
                allowPhoto={!publicDemo}
              />
            )}

            {step === "followups" && (
              <>
                <StepHeading title={t("followups_title", preferredLanguage)} subtitle={t("followups_subtitle", preferredLanguage)} />
                <FollowupQuestions
                  questions={followups}
                  answers={answers}
                  onAnswer={(id, _q, a) => setAnswers((prev) => ({ ...prev, [id]: a }))}
                  language={preferredLanguage}
                />
              </>
            )}

            {step === "submitting" && (
              <div
                role="status"
                aria-live="polite"
                className="flex flex-col items-center justify-center py-24 gap-4 text-center"
              >
                <Loader2 size={34} strokeWidth={1.75} className="animate-spin text-primary" aria-hidden="true" />
                <div className="text-[26px] font-medium leading-tight tracking-editorial">
                  {t("submitting_title", preferredLanguage)}
                </div>
                <div className="text-[17px] text-text-muted">
                  {t("submitting_subtitle", preferredLanguage)}
                </div>
              </div>
            )}
        </div>

        {error && (
          <div role="alert" className="rounded-xl bg-error-container px-4 py-3 text-[15px] text-error">
            {error}
          </div>
        )}
      </main>

      {step !== "submitting" && (
        <footer
          className="sticky bottom-0 bg-gradient-to-t from-bed from-70% to-transparent px-5 pt-6"
          style={{ paddingBottom: "calc(1rem + env(safe-area-inset-bottom, 0px))" }}
        >
          <div className="mx-auto max-w-xl">
            <CtaButton fullWidth disabled={!canAdvance()} loading={busy} onClick={handleNext}>
              {busy
                ? t("working_button", preferredLanguage)
                : step === "record"
                ? t("continue_button", preferredLanguage)
                : step === "followups"
                ? t("submit_button", preferredLanguage)
                : t("next_button", preferredLanguage)}
            </CtaButton>
            <p className="mt-2.5 text-center text-[13px] leading-relaxed text-text-muted">
              {t("footer_disclaimer", preferredLanguage)}
            </p>
          </div>
        </footer>
      )}
    </div>
  );
}
