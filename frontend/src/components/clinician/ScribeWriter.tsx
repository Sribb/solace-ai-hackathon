import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { FileText, Mic, Save, Square } from "lucide-react";
import { createNote, postTranscribe } from "../../lib/api";
import { writeNote, type ScribeNote } from "../../lib/api-scribe";
import { plain } from "../../lib/format";
import { recordingName, useAudioRecorder } from "../../hooks/useAudioRecorder";
import { useRequest } from "../../hooks/useRequest";
import { useSession } from "../../hooks/useSession";
import { ActionButton, ErrorNote, Panel } from "../ui/kit";
import { AreaField } from "../ui/forms";
import { CopyButton, Outcome } from "../ui/outcome";
import { PatientPicker } from "./PatientPicker";

const LONGEST_VISIT = 90 * 60;
const clock = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
const SECTION: Record<string, string> = { HPI: "What happened", ROS: "Other symptoms", PMH: "Past conditions" };

type Who = { id: string; name: string };

/** Record or paste a visit, get a note, fix it, and save it to the right chart. */
export function ScribeWriter({ hospitalId, patient, onSaved }: { hospitalId: string; patient?: Who; onSaved?: () => void }) {
  const clinician = useSession()?.name || "Clinician";
  const [picked, setPicked] = useState<Who | null>(null);
  const who = patient ?? picked;
  const recorder = useAudioRecorder(LONGEST_VISIT);
  const { liveTranscript, audioBlob, isRecording } = recorder;
  const [transcript, setTranscript] = useState("");
  const [note, setNote] = useState("");
  const [saved, setSaved] = useState(false);
  const [reading, setReading] = useState(false);
  const write = useRequest(writeNote, "We couldn't write that note.");
  const save = useRequest(createNote, "We couldn't save the note. It's still here, so try again.");
  const { setError } = write;

  // New speech is added under whatever was already in the box.
  const before = useRef("");
  useEffect(() => {
    if (liveTranscript) setTranscript([before.current, liveTranscript].filter(Boolean).join("\n"));
  }, [liveTranscript]);

  // Some browsers record sound but can't write it down. Then the server has a go.
  const heard = useRef("");
  heard.current = liveTranscript;
  useEffect(() => {
    if (!audioBlob || heard.current) return;
    let live = true;
    const form = new FormData();
    form.append("audio_file", audioBlob, recordingName(audioBlob));
    form.append("consent_granted", "true");
    form.append("preferred_language", "en");
    setReading(true);
    postTranscribe(hospitalId, form)
      .then(
        (r) => live && setTranscript([before.current, r.transcript].filter(Boolean).join("\n")),
        () => live && setError("We couldn't turn that recording into words. Type or paste what was said instead."),
      )
      .finally(() => live && setReading(false));
    return () => {
      live = false;
    };
  }, [audioBlob, hospitalId, setError]);

  // Closing the page mid-visit would lose the words, so the browser asks first.
  const unsaved = !saved && (isRecording || transcript.trim() !== "" || note.trim() !== "");
  useEffect(() => {
    if (!unsaved) return;
    const ask = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", ask);
    return () => window.removeEventListener("beforeunload", ask);
  }, [unsaved]);

  const start = () => {
    before.current = transcript.trim();
    setError(null);
    void recorder.start("en");
  };
  const go = async () => {
    if (transcript.trim().length < 10) return setError("Record or type what was said first.");
    const result = await write.run(hospitalId, transcript.trim());
    if (!result) return;
    setNote(result.soap_text);
    setSaved(false);
    save.clear();
  };
  const startOver = () => {
    recorder.reset();
    write.clear();
    save.clear();
    setTranscript("");
    setNote("");
    setSaved(false);
  };
  const choose = (id: string, name: string) => {
    if (who && unsaved) return setError(`Save or clear ${who.name}'s note before you switch to someone else.`);
    if (who) startOver();
    setPicked(id ? { id, name } : null);
  };
  const store = async () => {
    if (!who) return;
    if (!note.trim()) return save.setError("The note is empty.");
    if (await save.run(hospitalId, who.id, note.trim(), clinician)) {
      setSaved(true);
      onSaved?.();
    }
  };
  const chart = who && `/${hospitalId}/clinician/patient/${who.id}`;

  return (
    <div className="space-y-4">
      <Panel>
        {!patient && (
          <div className="mb-4">
            <PatientPicker hospitalId={hospitalId} value={picked?.id ?? ""} onChange={(id, p) => choose(id, p?.name || "this patient")} label="Who is the visit with?" />
          </div>
        )}
        <div className="flex flex-wrap items-center gap-3">
          {isRecording ? (
            <button type="button" onClick={recorder.stop} className="btn btn-danger">
              <Square size={15} aria-hidden />
              Stop recording
            </button>
          ) : (
            <ActionButton onClick={start} busy={reading} icon={Mic} variant="dark">
              {reading ? "Writing down what was said" : transcript ? "Record more" : "Start recording"}
            </ActionButton>
          )}
          <p className="text-[15px] text-text-muted" role="status">
            {isRecording ? `Listening, ${clock(recorder.elapsed)}` : "Ask the patient if it's OK to record first."}
          </p>
        </div>
        {recorder.permissionDenied && (
          <p className="mt-3 rounded-xl bg-warning-container px-4 py-3 text-[15px] text-warning">
            We can't use the microphone. Allow it in your browser, or type what was said below.
          </p>
        )}
        {isRecording && !recorder.webSpeechSupported && (
          <p className="mt-3 text-[15px] text-text-muted">This browser can't show the words as you talk. We'll write them down when you stop.</p>
        )}
        <AreaField
          label="What was said"
          value={transcript}
          onChange={(v) => !isRecording && setTranscript(v)}
          rows={8}
          placeholder={"Doctor: What brings you in today?\nPatient: I've had chest pain since this morning."}
          className="mt-4"
          hint="You can fix anything here, or paste a conversation. Start each line with who is speaking if you can."
        />
        <div className="mt-4 flex flex-wrap gap-3">
          <ActionButton onClick={() => void go()} busy={write.busy} icon={FileText}>
            {note ? "Write the note again" : "Write the note"}
          </ActionButton>
          {(transcript || note) && !isRecording && (
            <button type="button" onClick={startOver} className="btn btn-quiet">
              Clear
            </button>
          )}
        </div>
      </Panel>
      {write.error && <ErrorNote onDismiss={() => setError(null)}>{write.error}</ErrorNote>}
      {write.data && (
        <Panel>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-[17px] font-medium tracking-editorial">Your note</h2>
            <CopyButton text={note} />
          </div>
          <AreaField
            label="Check it and change anything before you save"
            value={note}
            onChange={(v) => {
              setNote(v);
              setSaved(false);
            }}
            rows={16}
          />
          <Sources note={write.data} />
          <div className="mt-4">
            {saved && who && chart ? (
              <Outcome tone="good" title={`Saved to ${who.name}'s chart`}>
                <div className="flex flex-wrap gap-2">
                  <Link to={`/${hospitalId}/clinician/tools?tab=discharge&patient=${who.id}`} className="btn btn-secondary btn-sm">
                    Write the going-home plan
                  </Link>
                  <Link to={`${chart}?tab=coding`} className="btn btn-secondary btn-sm">
                    Billing codes
                  </Link>
                  <Link to={chart} className="btn btn-secondary btn-sm">
                    Open the chart
                  </Link>
                </div>
              </Outcome>
            ) : who ? (
              <ActionButton onClick={() => void store()} busy={save.busy} icon={Save}>
                Save to {who.name}'s chart
              </ActionButton>
            ) : (
              <p className="text-[15px] text-text-muted">Choose who the visit was with, at the top, to save this to their chart.</p>
            )}
          </div>
          {save.error && (
            <div className="mt-3">
              <ErrorNote onDismiss={() => save.setError(null)}>{save.error}</ErrorNote>
            </div>
          )}
        </Panel>
      )}
    </div>
  );
}

/** Every line of the note beside the words it came from, so nothing invented slips through. */
function Sources({ note }: { note: ScribeNote }) {
  const said = new Map(note.structured.transcript_segments.map((s) => [s.id, s]));
  const loose = note.structured.sections.some((s) => s.summary.some((l) => l.evidence_segments.length === 0));
  return (
    <details className="mt-4" open={loose}>
      <summary className="cursor-pointer text-[15px] font-medium text-text-muted hover:text-ink">See where each line came from</summary>
      <div className="well mt-3 space-y-4 p-4 text-[15px] leading-relaxed">
        {note.structured.sections
          .filter((s) => s.summary.length)
          .map((s) => (
            <section key={s.name}>
              <h3 className="font-medium">{SECTION[s.name] ?? plain(s.name.toLowerCase())}</h3>
              <ul className="mt-1 space-y-2">
                {s.summary.map((line, i) => {
                  const sources = line.evidence_segments.flatMap((id) => said.get(id) ?? []);
                  return (
                    <li key={i}>
                      <p>{line.text}</p>
                      {sources.length ? (
                        sources.map((x) => (
                          <p key={x.id} className="text-sm text-text-muted">
                            {x.speaker.toUpperCase().startsWith("CLIN") ? "You" : "Patient"}
                            {x.content.trim() === line.text.trim() ? " said this" : `: "${x.content}"`}
                          </p>
                        ))
                      ) : (
                        <p className="text-sm text-warning">Nobody said this in the recording. Check it before you save.</p>
                      )}
                    </li>
                  );
                })}
              </ul>
            </section>
          ))}
      </div>
    </details>
  );
}
