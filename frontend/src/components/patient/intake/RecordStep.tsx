import { Keyboard, Mic } from "lucide-react";
import type { useAudioRecorder } from "../../../hooks/useAudioRecorder";
import { t, type LangCode } from "../../../lib/i18n";
import { usePatientWords } from "../../../lib/patient-words";
import { Tabs } from "../../ui/Tabs";
import { MicButton } from "../MicButton";
import { PhotoCapture } from "../PhotoCapture";
import { StepHeading } from "./StepHeading";

export type InputMode = "voice" | "type";

type Props = {
  language: LangCode;
  recorder: ReturnType<typeof useAudioRecorder>;
  mode: InputMode;
  onMode: (mode: InputMode) => void;
  text: string;
  onText: (text: string) => void;
  photo: File | null;
  onPhoto: (photo: File | null) => void;
  /** Off on the public demo: anyone can open its board, and nothing there can read a photo. */
  allowPhoto: boolean;
};

export function RecordStep({ language, recorder, mode, onMode, text, onText, photo, onPhoto, allowPhoto }: Props) {
  const words = usePatientWords(language);
  const typing = mode === "type" || recorder.permissionDenied;
  return (
    <>
      <StepHeading
        title={t("record_title", language)}
        subtitle={t(typing ? "record_subtitle_type" : "record_subtitle_voice", language)}
      />

      {!recorder.permissionDenied && (
        <div className="self-start">
          <Tabs
            id="record"
            label={t("record_title", language)}
            value={mode}
            onChange={onMode}
            items={[
              { key: "voice", label: t("record_voice_tab", language), icon: Mic },
              { key: "type", label: t("record_type_tab", language), icon: Keyboard },
            ]}
          />
        </div>
      )}

      {typing ? (
        <div className="flex flex-col gap-2">
          <label htmlFor="symptoms-text" className="sr-only">
            {t("record_title", language)}
          </label>
          <textarea
            id="symptoms-text"
            value={text}
            onChange={(e) => onText(e.target.value)}
            rows={7}
            className="field w-full !text-[17px]"
            placeholder={t("record_textarea_placeholder", language)}
            autoFocus
          />
          {recorder.permissionDenied && <p className="text-[13px] text-text-muted">{t("record_mic_denied", language)}</p>}
        </div>
      ) : (
        <div className="aurora flex flex-col items-center gap-5 rounded-2xl px-6 py-12">
          {words && (
            <MicButton
              words={words}
              isRecording={recorder.isRecording}
              elapsed={recorder.elapsed}
              onStart={() => recorder.start(language)}
              onStop={recorder.stop}
            />
          )}
          {recorder.isRecording && recorder.liveTranscript && (
            <div className="max-w-md text-center text-[17px] leading-snug">"{recorder.liveTranscript}"</div>
          )}
          {recorder.audioBlob && !recorder.isRecording && (
            <div className="flex items-center gap-3 text-[15px]">
              {t("record_captured", language)} ({recorder.elapsed}s)
              <button type="button" className="underline underline-offset-4" onClick={recorder.reset}>
                {t("record_rerecord", language)}
              </button>
            </div>
          )}
        </div>
      )}

      {allowPhoto && words && (
        <PhotoCapture file={photo} onChange={onPhoto} label={words.photo} description={words.photo_hint} uploadLabel={words.photo_upload} />
      )}
    </>
  );
}
