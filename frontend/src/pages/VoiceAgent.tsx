import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertOctagon, Globe2, Loader2, MessageSquare, Phone, PhoneCall, PhoneOff, Send, Sparkles,
} from "lucide-react";
import {
  voiceSimulatorStart,
  voiceSimulatorTurn,
  voiceSimulatorEnd,
  type VoiceTurnResponse,
} from "../lib/api";
import { LANGUAGES, type LangCode } from "../lib/i18n";
import { Logo } from "../components/ui/Logo";
import { errorText } from "../lib/errors";

type Message = {
  role: "agent" | "caller";
  text: string;
  audioUrl?: string | null;
  tool?: string | null;
  escalate?: "human" | "911" | null;
};

const HOSPITAL_PHONE = "+1 (512) 555-0177"; // demo number — flip when Twilio is provisioned
const HOSPITAL_ID = "demo";

export default function VoiceAgent() {
  const [language, setLanguage] = useState<LangCode>("en");
  const [callId, setCallId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [autoplay, setAutoplay] = useState(true);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  // Always scroll to the latest line.
  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages]);

  // End the simulator session if the user navigates away.
  useEffect(() => {
    return () => {
      if (callId) voiceSimulatorEnd(callId).catch(() => {});
    };
  }, [callId]);

  function playAudio(url: string | null | undefined) {
    if (!url || !autoplay) return;
    if (!audioRef.current) audioRef.current = new Audio();
    audioRef.current.src = url;
    audioRef.current.play().catch(() => {
      // Browsers block autoplay until first user gesture — that's fine here,
      // the first `playAudio` call comes from a button click.
    });
  }

  async function startCall() {
    setError(null);
    setBusy(true);
    setMessages([]);
    try {
      const r = await voiceSimulatorStart(HOSPITAL_ID, language);
      setCallId(r.call_id);
      const msg: Message = { role: "agent", text: r.say, audioUrl: r.audio_url };
      setMessages([msg]);
      playAudio(r.audio_url);
    } catch (e) {
      setError(errorText(e, "The call didn't start. Please try again."));
    } finally {
      setBusy(false);
    }
  }

  async function sendTurn() {
    if (!callId || !input.trim() || busy) return;
    const userText = input.trim();
    setInput("");
    setMessages((prev) => [...prev, { role: "caller", text: userText }]);
    setBusy(true);
    try {
      const r: VoiceTurnResponse = await voiceSimulatorTurn(callId, userText);
      const reply: Message = {
        role: "agent",
        text: r.say,
        audioUrl: r.audio_url,
        tool: r.tool,
        escalate: r.escalate,
      };
      setMessages((prev) => [...prev, reply]);
      playAudio(r.audio_url);
      if (r.escalate) {
        // Conversation ended on the agent side. Lock further input.
        setTimeout(() => endCall(`escalate_${r.escalate}`), 1500);
      }
    } catch (e) {
      setError(errorText(e, "That didn't send. Please try again."));
    } finally {
      setBusy(false);
    }
  }

  async function endCall(disposition = "ended_by_user") {
    if (!callId) return;
    try {
      await voiceSimulatorEnd(callId, disposition);
    } catch {
      /* swallow */
    }
    setCallId(null);
  }

  return (
    <div className="min-h-[100dvh] bg-bed">
      <div className="aurora rounded-b-[40px]">
        <header className="mx-auto flex w-full max-w-6xl items-center justify-between gap-4 px-6 py-6">
          <Link to="/demo" aria-label="Solace home">
            <Logo size={21} />
          </Link>
          <nav className="flex gap-1" aria-label="Primary">
            <Link to="/demo" className="btn text-white hover:bg-white/10">Patient</Link>
            <Link to="/demo/clinician" className="btn text-white hover:bg-white/10">Clinician</Link>
          </nav>
        </header>

        <section className="mx-auto grid w-full max-w-6xl items-center gap-12 px-6 pb-16 pt-10 lg:grid-cols-[1.1fr_1fr] lg:pb-24 lg:pt-16">
          <div>
            <h1 className="text-[46px] font-normal leading-[1] sm:text-[64px] lg:text-[76px]">
              <span className="block">Patients call.</span> Solace answers in their language.
            </h1>
            <p className="mt-6 max-w-lg text-lg leading-relaxed text-white/85">
              It asks what's wrong, books visits and answers common questions, day or night. A person on your team is
              always one transfer away.
            </p>
            <div className="mt-8 flex flex-wrap items-center gap-x-6 gap-y-4">
              <a
                href={`tel:${HOSPITAL_PHONE.replace(/[^\d+]/g, "")}`}
                aria-label={`Call the demo hospital line at ${HOSPITAL_PHONE}`}
                className="btn btn-lg bg-white text-primary-container hover:bg-primary-fixed"
              >
                <Phone size={17} aria-hidden="true" /> Call {HOSPITAL_PHONE}
              </a>
              <span className="text-[15px] text-white/85">Or try it right here.</span>
            </div>
          </div>

          <Simulator
            language={language}
            setLanguage={setLanguage}
            messages={messages}
            input={input}
            setInput={setInput}
            busy={busy}
            callId={callId}
            error={error}
            autoplay={autoplay}
            setAutoplay={setAutoplay}
            scrollRef={scrollRef}
            onStart={startCall}
            onSend={sendTurn}
            onEnd={() => endCall("ended_by_user")}
          />
        </section>
      </div>

      <main className="mx-auto w-full max-w-6xl px-6 pb-20">
        <section className="pt-20 md:pt-28">
          <h2 className="text-[34px] font-medium leading-[1.08] md:text-[48px]">What it can do on a call</h2>
          <div className="slab mt-10 grid gap-2 p-2 md:grid-cols-2">
            <Capability
              Icon={Sparkles}
              title="Sort by need"
              body="The caller says what's wrong. Solace uses the same scoring as check-in, then says to stay home, book a visit, come in, or call 911."
            />
            <Capability
              Icon={MessageSquare}
              title="Book visits"
              body="It finds a time, reads back a code they can write down, and cancels with that code. Phone bookings show up beside web ones."
            />
            <Capability
              Icon={Globe2}
              title="Answer common questions"
              body="Hours, address, parking, billing, what to bring and how long the wait is, from your own hospital's answers."
            />
            <Capability
              Icon={AlertOctagon}
              title="Catch an emergency"
              body={`Words like "chest pain", "stroke" or "can't breathe" skip the AI. The agent says to dial 911 right away and transfers to a clinician.`}
            />
          </div>
        </section>

        <section className="pt-20 md:pt-28">
          <h2 className="text-[34px] font-medium leading-[1.08] md:text-[48px]">How a call works</h2>
          <ol className="mt-10 grid gap-x-8 gap-y-10 sm:grid-cols-2 lg:grid-cols-4">
            <Step n={1} title="They call" body="Twilio matches the number they dialed to your hospital." />
            <Step n={2} title="It listens" body="Whisper turns speech into text, in the caller's language." />
            <Step n={3} title="It decides" body="Claude picks the next step: triage, book, answer or transfer." />
            <Step n={4} title="It speaks" body="ElevenLabs reads the reply out loud. Common lines are saved and reused." />
          </ol>
        </section>

        <section className="panel mt-20 p-6 sm:p-8 md:mt-28">
          <h2 className="text-[24px] font-medium">What a call costs</h2>
          <p className="mt-2 max-w-2xl text-[17px] leading-relaxed text-text-muted">
            About 5 cents, plus a cent and a half for each minute. A 4-minute call comes to roughly 11 cents. A phone
            number is $1 a month, and nothing runs between calls.
          </p>
        </section>
      </main>
    </div>
  );
}

type SimulatorProps = {
  language: LangCode;
  setLanguage: (c: LangCode) => void;
  messages: Message[];
  input: string;
  setInput: (s: string) => void;
  busy: boolean;
  callId: string | null;
  error: string | null;
  autoplay: boolean;
  setAutoplay: (b: boolean) => void;
  scrollRef: React.MutableRefObject<HTMLDivElement | null>;
  onStart: () => void;
  onSend: () => void;
  onEnd: () => void;
};

function Simulator(p: SimulatorProps) {
  const supportedLangs = LANGUAGES.filter((l) =>
    ["en", "es", "zh", "vi", "ar", "fr", "pt", "ko", "hi", "ru"].includes(l.code)
  );
  return (
    <div className="flex h-[560px] flex-col overflow-hidden rounded-2xl bg-surface-lowest text-ink shadow-lifted">
      <div className="flex items-center justify-between border-b border-line px-5 py-3.5">
        <span className="text-[17px] font-medium tracking-editorial">Try a call</span>
        <label className="flex cursor-pointer items-center gap-2 text-[13px] text-text-muted">
          <input
            type="checkbox"
            checked={p.autoplay}
            onChange={(e) => p.setAutoplay(e.target.checked)}
            className="h-4 w-4 accent-primary"
          />
          Play the voice
        </label>
      </div>

      <div
        ref={p.scrollRef}
        className="flex-1 overflow-y-auto p-5 flex flex-col gap-3"
        role="log"
        aria-live="polite"
        aria-label="Call transcript"
      >
        {!p.callId && p.messages.length === 0 && (
          <div className="flex flex-col items-center justify-center h-full text-center gap-3">
            <p className="max-w-[260px] text-[17px] leading-relaxed text-text-muted">Pick a language, start the call, and type what a caller would say.</p>
            <div className="flex flex-col items-center gap-2 w-full max-w-xs">
              <label htmlFor="voice-language" className="sr-only">Caller language</label>
              <select
                id="voice-language"
                value={p.language}
                onChange={(e) => p.setLanguage(e.target.value as LangCode)}
                className="field field-lg w-full"
              >
                {supportedLangs.map((l) => (
                  <option key={l.code} value={l.code}>
                    {l.native === l.english ? l.native : `${l.native} (${l.english})`}
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={p.onStart}
                disabled={p.busy}
                className="btn btn-primary btn-lg w-full"
              >
                {p.busy ? <Loader2 size={16} className="animate-spin" aria-hidden="true" /> : <PhoneCall size={16} aria-hidden="true" />}
                Start the call
              </button>
            </div>
          </div>
        )}

                  {p.messages.map((m, i) => (
            <div
              key={i}
              className={`flex animate-rise ${m.role === "caller" ? "justify-end" : "justify-start"}`}
            >
              <div
                className={`max-w-[78%] rounded-xl px-4 py-2.5 text-[15px] leading-snug ${
                  m.role === "caller"
                    ? "bg-primary text-white rounded-br"
                    : m.escalate === "911"
                    ? "bg-error text-white rounded-bl"
                    : m.escalate === "human"
                    ? "bg-warning text-white rounded-bl"
                    : "bg-surface-low text-ink rounded-bl"
                }`}
              >
                <div>{m.text}</div>
                {m.tool && (
                  <div className="mt-1 text-[13px] opacity-80">
                    Used: {m.tool.replace(/_/g, " ")}
                  </div>
                )}
                {m.audioUrl && (
                  <audio
                    controls
                    src={m.audioUrl}
                    aria-label="Agent voice reply"
                    className="mt-1.5 h-7 w-full"
                    style={{ maxWidth: 240 }}
                  />
                )}
              </div>
            </div>
          ))}
      </div>

      {p.error && (
        <div role="alert" className="px-5 py-2 bg-error-container text-error text-[15px]">{p.error}</div>
      )}

      {p.callId && (
        <div className="border-t border-line p-3 flex items-center gap-2">
          <label htmlFor="voice-turn-input" className="sr-only">What the caller says</label>
          <input
            id="voice-turn-input"
            type="text"
            value={p.input}
            onChange={(e) => p.setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") p.onSend();
            }}
            placeholder="What the caller says"
            className="field flex-1"
            disabled={p.busy}
            autoFocus
          />
          <button
            type="button"
            onClick={p.onSend}
            disabled={p.busy || !p.input.trim()}
            className="btn btn-primary w-10 px-0"
            aria-label="Send caller message"
          >
            {p.busy ? <Loader2 size={16} className="animate-spin" aria-hidden="true" /> : <Send size={16} aria-hidden="true" />}
          </button>
          <button
            type="button"
            onClick={p.onEnd}
            aria-label="End simulator call"
            className="btn btn-quiet"
          >
            <PhoneOff size={14} aria-hidden="true" /> End
          </button>
        </div>
      )}
    </div>
  );
}

function Step({ n, title, body }: { n: number; title: string; body: string }) {
  return (
    <li>
      <span aria-hidden className="text-[40px] font-normal leading-none tracking-editorial text-primary">{n}</span>
      <h3 className="mt-4 text-[22px] font-medium leading-tight">{title}</h3>
      <p className="mt-1.5 text-[15px] leading-relaxed text-text-muted">{body}</p>
    </li>
  );
}

function Capability({ title, body, Icon }: { title: string; body: string; Icon: typeof Phone }) {
  return (
    <div className="panel p-6 sm:p-8">
      <Icon size={24} strokeWidth={1.5} className="text-primary" aria-hidden />
      <h3 className="mt-8 text-[24px] font-medium leading-tight">{title}</h3>
      <p className="mt-2 text-[17px] leading-relaxed text-text-muted">{body}</p>
    </div>
  );
}
