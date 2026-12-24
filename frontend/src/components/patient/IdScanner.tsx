import { useEffect, useRef, useState } from "react";
import { CheckCircle2, IdCard, ImagePlus, Loader2, RefreshCw, X, UserCheck } from "lucide-react";
import { InAppCamera } from "../ui/InAppCamera";
import { scanID, identityLookup, type IdFields, type IdentityLookupResult } from "../../lib/api";
import { errorText } from "../../lib/errors";

type Props = {
  hospitalId: string;
  onMatched: (result: IdentityLookupResult) => void;
  onSkip: () => void;
  language: string;
};

function hasGetUserMedia(): boolean {
  return typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia;
}

/**
 * Optional first step in patient intake. Patient scans their driver's license,
 * we OCR via Claude vision, then look up against the connected EHR. If we get
 * a match, we surface "welcome back" and pre-fill demographics + medical info
 * so the rest of the intake is a confirmation flow rather than a data-entry one.
 */
export function IdScanner({ hospitalId, onMatched, onSkip, language }: Props) {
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
      const lk = await identityLookup(hospitalId, {
        first_name: resp.fields.first_name,
        last_name: resp.fields.last_name,
        dob: resp.fields.dob,
        license_number: resp.fields.license_number,
        issuing_state: resp.fields.issuing_state,
      });
      setLookup(lk);
      setStage(lk.matched ? "matched" : "no-match");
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
    setStage("capture");
  }

  // dir attr for RTL languages (Arabic / Persian / Urdu)
  const isRTL = ["ar", "fa", "ur"].includes(language);

  return (
    <div className="flex flex-col gap-4" dir={isRTL ? "rtl" : "ltr"}>
      {stage === "capture" && (
        <>
          <button
            type="button"
            onClick={openCamera}
            className="slab flex w-full flex-col items-center gap-1 px-6 py-9 transition-shadow hover:shadow-card"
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

      {stage === "matched" && lookup?.matched && lookup.ehr_record && fields && (
        <div className="rounded-xl bg-primary-fixed p-5 flex flex-col gap-3">
          <div className="flex items-center gap-2 text-primary">
            <UserCheck size={20} />
            <div className="text-[22px] font-medium tracking-editorial">
              Welcome back, {fields.first_name}.
            </div>
          </div>
          <div className="text-[15px] leading-relaxed">
            We found your record. Your{" "}
            <span className="font-semibold">
              {lookup.prefill?.allergies?.length ?? 0} allergies
            </span>
            ,{" "}
            <span className="font-semibold">
              {lookup.prefill?.medications?.length ?? 0} medicines
            </span>
            , and{" "}
            <span className="font-semibold">
              {lookup.prefill?.conditions?.length ?? 0} conditions
            </span>{" "}
            are filled in for you to check.
            {lookup.prefill?.prior_visits_count
              ? ` ${lookup.prefill.prior_visits_count} prior visit${
                  lookup.prefill.prior_visits_count === 1 ? "" : "s"
                } on file.`
              : ""}
          </div>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => onMatched(lookup)}
              className="btn btn-primary flex-1"
            >
              Continue with this record
            </button>
            <button
              type="button"
              onClick={() => onSkip()}
              className="btn btn-secondary"
              title="Continue without using this record"
            >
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
            onClick={() => onMatched({ matched: false, prefill: undefined, ehr_record: undefined })}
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
