import { useEffect, useRef, useState } from "react";
import { CheckCircle2, IdCard, ImagePlus, Loader2, RefreshCw, X, UserCheck } from "lucide-react";
import { InAppCamera } from "../ui/InAppCamera";
import { scanID, identityLookup, type IdFields, type IdentityLookupResult } from "../../lib/api";
import { errorText } from "../../lib/errors";

type Props = {
  hospitalId: string;
  /** This check-in's pass. The server won't look anyone up without one. */
  intakeToken: string | null;
  onMatched: (firstName: string, result: IdentityLookupResult) => void;
  onSkip: () => void;
  language: string;
};

function hasGetUserMedia(): boolean {
  return typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia;
}

/**
 * Optional first step of check-in: photograph a driver's license and see if this hospital
 * already knows them. Finding a record says nothing about what is in it. To have their
 * history filled in, they give the end of the phone number the hospital has.
 */
export function IdScanner({ hospitalId, intakeToken, onMatched, onSkip, language }: Props) {
  const [agreed, setAgreed] = useState(false);
  const [last4, setLast4] = useState("");
  const [checking, setChecking] = useState(false);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [photo, setPhoto] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [fields, setFields] = useState<IdFields | null>(null);
  const [lookup, setLookup] = useState<IdentityLookupResult | null>(null);
  const [stage, setStage] = useState<"capture" | "scanning" | "looking-up" | "matched" | "no-match">(
    "capture"
  );
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!photo) {
      setPreview(null);
      return;
    }
    const url = URL.createObjectURL(photo);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [photo]);

  async function handleCapture(file: File) {
    setCameraOpen(false);
    setPhoto(file);
    setError(null);
    setStage("scanning");
    try {
      const { resizeImageIfNeeded } = await import("../../lib/image");
      const sized = await resizeImageIfNeeded(file);
      const resp = await scanID(hospitalId, sized);
      if (!resp.success || !resp.fields) {
        setError(
          resp.error === "not_an_id_card"
            ? "That doesn't look like a driver's license. Try again with a clearer photo."
            : "Couldn't read the ID. Retake the photo or skip and enter your info manually."
        );
        setStage("capture");
        setFields(null);
        return;
      }
      setFields(resp.fields);
      setStage("looking-up");
      // Not finding them is never a reason to stop someone checking in.
      const found = await lookUp(resp.fields).catch(() => ({ matched: false }));
      setLookup(found);
      setStage(found.matched ? "matched" : "no-match");
    } catch (e) {
      const status = (e as { response?: { status?: number } }).response?.status;
      setError(
        status === 415
          ? "That photo type won't open here. Try a JPEG or PNG."
          : status === 413
          ? "That photo is too big. Try moving closer."
          : errorText(e, "Couldn't send the photo. Check your connection and retake.")
      );
      setStage("capture");
    }
  }

  const lookUp = (id: IdFields, phone_last4?: string) =>
    identityLookup(hospitalId, {
      intake_token: intakeToken ?? "", first_name: id.first_name, last_name: id.last_name, dob: id.dob, phone_last4,
    });

  async function carryOn() {
    if (!fields || !lookup) return;
    if (!last4) return onMatched(fields.first_name, lookup);
    setChecking(true);
    setError(null);
    try {
      const shown = await lookUp(fields, last4);
      if (shown.prefill) onMatched(fields.first_name, shown);
      else setError("Those digits don't match the number we have. Try again, or clear them and carry on.");
    } catch (e) {
      setError(errorText(e, "We couldn't check that just now. Clear the digits to carry on."));
    } finally {
      setChecking(false);
    }
  }

  function openCamera() {
    if (hasGetUserMedia()) setCameraOpen(true);
    else fileInputRef.current?.click();
  }

  function reset() {
    setPhoto(null);
    setPreview(null);
    setFields(null);
    setLookup(null);
    setError(null);
    setLast4("");
    setStage("capture");
  }

  // dir attr for RTL languages (Arabic / Persian / Urdu)
  const isRTL = ["ar", "fa", "ur"].includes(language);

  return (
    <div className="flex flex-col gap-4" dir={isRTL ? "rtl" : "ltr"}>
      {stage === "capture" && (
        <>
          <label className="panel flex cursor-pointer items-start gap-3 p-4">
            <input
              type="checkbox"
              checked={agreed}
              onChange={(e) => setAgreed(e.target.checked)}
              className="mt-0.5 h-5 w-5 shrink-0 accent-primary"
            />
            <span className="flex-1 text-[15px] leading-relaxed">
              You can use AI to read the photo of my ID. The photo isn't kept.
            </span>
          </label>
          <button
            type="button"
            onClick={openCamera}
            disabled={!agreed}
            className="slab flex w-full flex-col items-center gap-1 px-6 py-9 transition-shadow hover:shadow-card disabled:opacity-50"
          >
            <IdCard size={30} strokeWidth={1.5} className="mb-2 text-primary" aria-hidden />
            <div className="text-[19px] font-medium tracking-editorial">Scan your driver's license</div>
            <div className="max-w-xs text-center text-[15px] leading-relaxed text-text-muted">
              We fill in your details, and your history if you've been here before.
            </div>
          </button>
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            disabled={!agreed}
            className="btn btn-quiet self-center"
          >
            <ImagePlus size={16} aria-hidden /> Upload a photo instead
          </button>
          <button
            type="button"
            onClick={onSkip}
            className="btn btn-quiet self-center"
          >
            Skip, I don't have my ID with me
          </button>
        </>
      )}

      {(stage === "scanning" || stage === "looking-up") && (
        <div className="slab flex w-full flex-col items-center gap-3 py-12">
          <Loader2 size={32} className="animate-spin text-primary" />
          <div className="text-[17px] font-medium">
            {stage === "scanning" ? "Reading your ID" : "Looking for your record"}
          </div>
        </div>
      )}

      {preview && stage !== "capture" && stage !== "scanning" && (
        <div className="relative">
          <img src={preview} alt="ID preview" className="w-full rounded-xl shadow-soft" />
          <div className="absolute top-3 right-3 flex gap-2">
            <button
              type="button"
              onClick={reset}
              className="flex h-11 w-11 items-center justify-center rounded-full bg-surface-lowest shadow-card"
              aria-label="Rescan"
            >
              <RefreshCw size={18} />
            </button>
            <button
              type="button"
              onClick={() => {
                setPhoto(null);
                setPreview(null);
                onSkip();
              }}
              className="flex h-11 w-11 items-center justify-center rounded-full bg-surface-lowest shadow-card"
              aria-label="Cancel"
            >
              <X size={18} />
            </button>
          </div>
        </div>
      )}

      {error && (
        <div className="rounded-xl bg-error-container px-4 py-3 text-[15px] text-error">{error}</div>
      )}

      {stage === "matched" && lookup && fields && (
        <div className="rounded-xl bg-primary-fixed p-5 flex flex-col gap-3">
          <div className="flex items-center gap-2 text-primary">
            <UserCheck size={20} aria-hidden />
            <div className="text-[22px] font-medium tracking-editorial">
              Welcome back, {fields.first_name}.
            </div>
          </div>
          {lookup.can_show_history ? (
            <label className="flex flex-col gap-2 text-[15px] leading-relaxed">
              We have a record for you. To fill in your allergies, medicines and conditions, type the last four digits
              of the phone number we have.
              <input
                value={last4}
                onChange={(e) => setLast4(e.target.value.replace(/\D/g, "").slice(0, 4))}
                inputMode="numeric"
                autoComplete="off"
                className="field w-32 text-center tabular-nums"
              />
            </label>
          ) : (
            <p className="text-[15px] leading-relaxed">
              We have a record for you. Your care team will see it with your check-in.
            </p>
          )}
          <div className="flex gap-2">
            <button
              type="button"
              onClick={carryOn}
              disabled={checking || (last4.length > 0 && last4.length < 4)}
              className="btn btn-primary flex-1"
            >
              {last4 || !lookup.can_show_history ? "Continue" : "Continue without it"}
            </button>
            <button type="button" onClick={onSkip} className="btn btn-secondary">
              Not me
            </button>
          </div>
        </div>
      )}

      {stage === "no-match" && fields && (
        <div className="well p-5 flex flex-col gap-3">
          <div className="flex items-center gap-2 text-text-muted">
            <CheckCircle2 size={18} />
            <div className="text-[17px] font-medium">
              We read your ID. This looks like your first visit.
            </div>
          </div>
          <div className="text-[15px] leading-relaxed">
            <span className="font-semibold">{fields.first_name} {fields.last_name}</span>
            {fields.dob && <>, born <span className="tabular-nums">{fields.dob}</span></>}.
            We'll ask you a few questions.
          </div>
          <button
            type="button"
            onClick={onSkip}
            className="btn btn-primary"
          >
            Continue
          </button>
        </div>
      )}

      <input
        ref={fileInputRef}
        type="file"
        accept="image/*"
        capture="environment"
        className="hidden"
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) handleCapture(f);
        }}
      />

      {cameraOpen && (
        <InAppCamera
          label="Scan your driver's license"
          aspectHint="card"
          onCapture={handleCapture}
          onClose={() => setCameraOpen(false)}
        />
      )}
    </div>
  );
}
