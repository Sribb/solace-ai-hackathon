import { useEffect, useRef, useState } from "react";
import { CheckCircle2, CreditCard, ImagePlus, Loader2, RefreshCw, X } from "lucide-react";
import { InAppCamera } from "../ui/InAppCamera";
import { scanInsurance } from "../../lib/api";
import type { InsuranceFields } from "../../types";
import { errorText } from "../../lib/errors";

type Props = {
  hospitalId: string;
  value: InsuranceFields | null;
  onChange: (fields: InsuranceFields | null) => void;
  onSkip?: () => void;
};

const EMPTY: InsuranceFields = {
  provider: null,
  plan_name: null,
  member_id: null,
  group_number: null,
  name_on_card: null,
  bin: null,
  pcn: null,
  rx_group: null,
  effective_date: null,
  phone: null,
};

function hasGetUserMedia(): boolean {
  return typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia;
}

export function InsuranceScanner({ hospitalId, value, onChange, onSkip }: Props) {
  const [cameraOpen, setCameraOpen] = useState(false);
  const [photo, setPhoto] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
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
    setBusy(true);
    setError(null);
    try {
      const { resizeImageIfNeeded } = await import("../../lib/image");
      const sized = await resizeImageIfNeeded(file);
      const resp = await scanInsurance(hospitalId, sized);
      if (!resp.success || !resp.fields) {
        setError(
          resp.error === "not_an_insurance_card"
            ? "Couldn't read this as an insurance card. Try a clearer, well-lit photo."
            : "We couldn't read the card. Retake or fill in the fields manually."
        );
        onChange({ ...EMPTY });
      } else {
        onChange({ ...EMPTY, ...resp.fields });
      }
    } catch (e) {
      const status = (e as { response?: { status?: number } }).response?.status;
      const msg =
        status === 415
          ? "That photo type won't open here. Try a JPEG or PNG."
          : status === 413
          ? "That photo is too big. Try moving closer."
          : errorText(e, "Couldn't send the photo. Check your connection and retake.");
      setError(msg);
      onChange({ ...EMPTY });
    } finally {
      setBusy(false);
    }
  }

  function openPrimaryCamera() {
    if (hasGetUserMedia()) {
      setCameraOpen(true);
    } else {
      fileInputRef.current?.click();
    }
  }

  function update<K extends keyof InsuranceFields>(key: K, val: string) {
    onChange({ ...(value || EMPTY), [key]: val || null });
  }

  const scanned = !!value;

  return (
    <div className="flex flex-col gap-4">
      {!scanned && !busy && (
        <>
          <button
            type="button"
            onClick={openPrimaryCamera}
            className="slab flex w-full flex-col items-center gap-1 px-6 py-9 transition-shadow hover:shadow-card"
          >
            <CreditCard size={30} strokeWidth={1.5} className="mb-2 text-primary" aria-hidden />
            <div className="text-[19px] font-medium tracking-editorial">Scan your insurance card</div>
            <div className="max-w-xs text-center text-[15px] leading-relaxed text-text-muted">
              We'll read the fields automatically.
            </div>
          </button>
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="btn btn-quiet self-center"
          >
            <ImagePlus size={16} aria-hidden /> Upload a photo instead
          </button>
        </>
      )}

      {busy && (
        <div className="slab flex w-full flex-col items-center gap-3 py-12">
          <Loader2 size={32} className="animate-spin text-primary" />
          <div className="text-[17px] font-medium">Reading your card</div>
        </div>
      )}

      {preview && !busy && (
        <div className="relative">
          <img src={preview} alt="Insurance card" className="w-full rounded-xl shadow-soft" />
          <div className="absolute top-3 right-3 flex gap-2">
            <button
              type="button"
              onClick={openPrimaryCamera}
              className="flex h-11 w-11 items-center justify-center rounded-full bg-surface-lowest shadow-card"
              aria-label="Rescan"
            >
              <RefreshCw size={18} />
            </button>
            <button
              type="button"
              onClick={() => {
                setPhoto(null);
                onChange(null);
                setError(null);
              }}
              className="flex h-11 w-11 items-center justify-center rounded-full bg-surface-lowest shadow-card"
              aria-label="Remove"
            >
              <X size={18} />
            </button>
          </div>
        </div>
      )}

      {error && !busy && (
        <div className="rounded-xl bg-error-container px-4 py-3 text-[15px] text-error">{error}</div>
      )}

      {scanned && !busy && (
        <div className="flex flex-col gap-3">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <div className="flex items-center gap-2 text-sm text-primary">
              <CheckCircle2 size={16} /> Confirm the details
            </div>
            <button
              type="button"
              onClick={openPrimaryCamera}
              className="inline-flex items-center gap-1 text-sm text-primary font-medium hover:text-primary-hover"
            >
              <RefreshCw size={14} /> Rescan card
            </button>
          </div>
          <Row label="Insurer" value={value!.provider} onChange={(v) => update("provider", v)} />
          <Row label="Plan" value={value!.plan_name} onChange={(v) => update("plan_name", v)} />
          <Row label="Member ID" value={value!.member_id} onChange={(v) => update("member_id", v)} />
          <Row label="Group" value={value!.group_number} onChange={(v) => update("group_number", v)} />
          <Row
            label="Name on card"
            value={value!.name_on_card}
            onChange={(v) => update("name_on_card", v)}
          />
        </div>
      )}

      {!scanned && !busy && onSkip && (
        <button
          type="button"
          onClick={onSkip}
          className="btn btn-quiet self-center"
        >
          Skip, I don't have it with me
        </button>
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
          label="Scan your insurance card"
          aspectHint="card"
          onCapture={handleCapture}
          onClose={() => setCameraOpen(false)}
        />
      )}
    </div>
  );
}

function Row({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string | null;
  onChange: (v: string) => void;
}) {
  return (
    <label className="block">
      <span className="label mb-1.5 block">{label}</span>
      <input
        type="text"
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value)}
        className="field field-lg w-full"
      />
    </label>
  );
}
