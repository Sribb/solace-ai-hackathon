import { Mic, Square } from "lucide-react";
import type { PatientWords } from "../../lib/patient-words";

type Props = {
  words: PatientWords;
  isRecording: boolean;
  elapsed: number;
  disabled?: boolean;
  onStart: () => void;
  onStop: () => void;
};

export function MicButton({ words, isRecording, elapsed, disabled, onStart, onStop }: Props) {
  return (
    <div className="flex flex-col items-center gap-5">
      <button
        type="button"
        disabled={disabled}
        onClick={isRecording ? onStop : onStart}
        className={`flex h-28 w-28 items-center justify-center rounded-full shadow-lifted transition-transform active:scale-95 disabled:cursor-not-allowed disabled:opacity-50 ${
          isRecording ? "animate-pulse-ring bg-error text-white" : "bg-white text-primary hover:scale-[1.03]"
        }`}
        aria-label={isRecording ? words.mic_stop : words.mic_start}
      >
        {isRecording ? <Square size={34} fill="white" aria-hidden /> : <Mic size={40} strokeWidth={1.6} aria-hidden />}
      </button>
      <div className="text-[15px] tabular-nums text-white/85">
        {isRecording ? `${words.mic_stop} ${elapsed}s` : words.mic_start}
      </div>
    </div>
  );
}
