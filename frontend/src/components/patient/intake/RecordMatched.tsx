import { useState } from "react";
import { CheckCircle2, X } from "lucide-react";

/** Tells a returning patient that their record filled in the next step. */
export function RecordMatched({ name, filledIn }: { name: string; filledIn: boolean }) {
  const [open, setOpen] = useState(true);
  if (!open) return null;
  return (
    <div className="mx-auto mt-3 w-full max-w-xl px-5">
      <div role="status" className="flex items-start gap-3 rounded-xl bg-success-container px-4 py-3 text-success">
        <CheckCircle2 className="mt-0.5 shrink-0" size={18} aria-hidden />
        <div className="flex-1">
          <div className="text-[15px] font-semibold">We found your record</div>
          <div className="mt-0.5 text-[13px] leading-snug">
            {filledIn
              ? `${name}, we filled in your allergies, medicines and conditions. Please check them on the next step.`
              : `${name}, your care team will see it with your check-in.`}
          </div>
        </div>
        <button type="button" onClick={() => setOpen(false)} aria-label="Dismiss" className="btn btn-quiet -me-1 -mt-1 h-8 w-8 shrink-0 px-0 text-success">
          <X size={16} aria-hidden />
        </button>
      </div>
    </div>
  );
}
