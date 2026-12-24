import { useEffect, useRef, useState } from "react";
import { Camera, ImagePlus, RefreshCw, X } from "lucide-react";
import { InAppCamera } from "../ui/InAppCamera";

type Props = {
  file: File | null;
  onChange: (file: File | null) => void;
  label: string;
  description: string;
  uploadLabel: string;
};

function hasGetUserMedia(): boolean {
  return typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia;
}

export function PhotoCapture({
  file,
  onChange,
  label,
  description,
  uploadLabel,
}: Props) {
  const [preview, setPreview] = useState<string | null>(null);
  const [cameraOpen, setCameraOpen] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!file) {
      setPreview(null);
      return;
    }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  function openPrimaryCamera() {
    if (hasGetUserMedia()) {
      setCameraOpen(true);
    } else {
      fileInputRef.current?.click();
    }
  }

  if (preview) {
    return (
      <>
        <div className="relative">
          <img src={preview} alt="Injury preview" className="w-full rounded-xl shadow-soft" />
          <div className="absolute top-3 right-3 flex gap-2">
            <button
              type="button"
              onClick={openPrimaryCamera}
              className="flex h-11 w-11 items-center justify-center rounded-full bg-surface-lowest shadow-card"
              aria-label="Retake photo"
            >
              <RefreshCw size={18} />
            </button>
            <button
              type="button"
              onClick={() => onChange(null)}
              className="flex h-11 w-11 items-center justify-center rounded-full bg-surface-lowest shadow-card"
              aria-label="Remove photo"
            >
              <X size={18} />
            </button>
          </div>
        </div>
        <input
          ref={fileInputRef}
          type="file"
          accept="image/*"
          capture="environment"
          className="hidden"
          onChange={(e) => onChange(e.target.files?.[0] || null)}
        />
        {cameraOpen && (
          <InAppCamera
            label={label}
            onCapture={(f) => {
              onChange(f);
              setCameraOpen(false);
            }}
            onClose={() => setCameraOpen(false)}
          />
        )}
      </>
    );
  }

  return (
    <div className="flex flex-col gap-2">
      <button
        type="button"
        onClick={openPrimaryCamera}
        className="slab flex w-full flex-col items-center gap-1 px-6 py-9 transition-shadow hover:shadow-card"
      >
        <Camera size={30} strokeWidth={1.5} className="mb-2 text-primary" aria-hidden />
        <div className="text-[19px] font-medium tracking-editorial">{label}</div>
        <div className="max-w-xs text-center text-[15px] leading-relaxed text-text-muted">{description}</div>
      </button>
      <button
        type="button"
        onClick={() => fileInputRef.current?.click()}
        className="btn btn-quiet self-center"
      >
        <ImagePlus size={16} aria-hidden /> {uploadLabel}
      </button>
      <input
        ref={fileInputRef}
        type="file"
        accept="image/*"
        capture="environment"
        className="hidden"
        onChange={(e) => onChange(e.target.files?.[0] || null)}
      />
      {cameraOpen && (
        <InAppCamera
          label={label}
          onCapture={(f) => {
            onChange(f);
            setCameraOpen(false);
          }}
          onClose={() => setCameraOpen(false)}
        />
      )}
    </div>
  );
}
