import { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, ArrowRight, BellOff, Loader2, VolumeX, Volume2 } from "lucide-react";
import { acknowledgePainFlag } from "../../lib/api";
import { formatWait } from "../../lib/constants";
import type { PatientSummary } from "../../types";

type Props = {
  hospitalId: string;
  patients: PatientSummary[];
  onOpenPatient: (patientId: string) => void;
  onAfterAck?: () => void;        // refetch hook so the row updates immediately
};

/**
 * Active alarm = pain_flagged AND no acknowledgement timestamp newer than
 * the flag timestamp. The same patient can re-trigger the alarm later if
 * their pain worsens again — backend resets the ack on every new flag.
 */
function isActive(p: PatientSummary): boolean {
  if (!p.pain_flagged || !p.pain_flagged_at) return false;
  if (!p.pain_flag_acknowledged_at) return true;
  return p.pain_flag_acknowledged_at < p.pain_flagged_at;
}

export function PainAlarm({ hospitalId, patients, onOpenPatient, onAfterAck }: Props) {
  const active = useMemo(() => patients.filter(isActive), [patients]);
  const [muted, setMuted] = useState<boolean>(() => {
    return sessionStorage.getItem("solace.alarm.muted") === "1";
  });
  const [pendingAck, setPendingAck] = useState<Record<string, boolean>>({});

  // Persist mute preference so refresh doesn't suddenly start beeping.
  useEffect(() => {
    sessionStorage.setItem("solace.alarm.muted", muted ? "1" : "0");
  }, [muted]);

  // ---- audio --------------------------------------------------------------
  // WebAudio gives us a controlled tone with no asset to ship + works offline.
  // The beep loop only runs while at least one alarm is active.
  const ctxRef = useRef<AudioContext | null>(null);
  const oscRef = useRef<OscillatorNode | null>(null);
  const gainRef = useRef<GainNode | null>(null);
  const pulseRef = useRef<number>();
  const userPrimedRef = useRef<boolean>(false);

  // Mark the audio context as primed after any user gesture — autoplay rules
  // require this to start tones at all.
  useEffect(() => {
    const prime = () => {
      userPrimedRef.current = true;
      window.removeEventListener("click", prime);
      window.removeEventListener("keydown", prime);
    };
    window.addEventListener("click", prime, { passive: true });
    window.addEventListener("keydown", prime);
    return () => {
      window.removeEventListener("click", prime);
      window.removeEventListener("keydown", prime);
    };
  }, []);

  useEffect(() => {
    const shouldBeep = active.length > 0 && !muted;
    if (!shouldBeep) {
      stopBeep();
      return;
    }
    if (!userPrimedRef.current) {
      // Browser will reject playback until the clinician interacts with the
      // page once. The banner is still visible, so they'll see it.
      return;
    }
    startBeep();
    return stopBeep;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active.length, muted]);

  function startBeep() {
    if (oscRef.current) return; // already running
    try {
      const ctx = ctxRef.current ?? new (window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext)();
      ctxRef.current = ctx;
      if (ctx.state === "suspended") ctx.resume().catch(() => {});
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      // Two-tone alarm — A5 + E5 alternation, gated so it pulses ~2x/sec.
      osc.type = "sine";
      osc.frequency.value = 880;
      gain.gain.value = 0;
      osc.connect(gain).connect(ctx.destination);
      osc.start();
      oscRef.current = osc;
      gainRef.current = gain;

      let on = false;
      pulseRef.current = window.setInterval(() => {
        if (!gainRef.current || !oscRef.current || !ctxRef.current) return;
        on = !on;
        oscRef.current.frequency.setValueAtTime(on ? 880 : 660, ctxRef.current.currentTime);
        // ramp to avoid clicks
        gainRef.current.gain.cancelScheduledValues(ctxRef.current.currentTime);
        gainRef.current.gain.linearRampToValueAtTime(
          on ? 0.18 : 0,
          ctxRef.current.currentTime + 0.04
        );
      }, 320);
    } catch (e) {
      console.warn("alarm beep failed to start", e);
    }
  }

  function stopBeep() {
    try {
      window.clearInterval(pulseRef.current);
      if (oscRef.current) {
        oscRef.current.stop();
        oscRef.current.disconnect();
      }
      if (gainRef.current) gainRef.current.disconnect();
    } catch {
      /* noop */
    }
    oscRef.current = null;
    gainRef.current = null;
  }

  async function handleAcknowledge(patientId: string) {
    setPendingAck((prev) => ({ ...prev, [patientId]: true }));
    try {
      await acknowledgePainFlag(hospitalId, patientId);
      onAfterAck?.();
    } catch (e) {
      console.error("ack failed", e);
    } finally {
      setPendingAck((prev) => {
        const next = { ...prev };
        delete next[patientId];
        return next;
      });
    }
  }

  if (active.length === 0) return null;

  return (
    <section
      role="alert"
      aria-label="Pain alarm"
      className="sticky top-3 z-40 mb-4 animate-rise overflow-hidden rounded-2xl text-white shadow-lifted"
      style={{ background: "linear-gradient(180deg, #CD0037 0%, #9F182D 100%)" }}
    >
      <div className="flex flex-wrap items-center gap-3 px-5 pb-3 pt-4">
        <AlertTriangle size={20} className="shrink-0" aria-hidden />
        <h2 className="min-w-0 flex-1 text-[19px] font-medium leading-snug">
          {active.length === 1
            ? `${active[0].name || active[0].patient_id.slice(0, 8)} says the pain got worse`
            : `${active.length} patients say their pain got worse`}
        </h2>
        <button
          type="button"
          onClick={() => setMuted((m) => !m)}
          className="btn btn-sm text-white hover:bg-white/10"
          title={muted ? "Turn the alarm sound on" : "Turn the alarm sound off"}
        >
          {muted ? <VolumeX size={15} aria-hidden /> : <Volume2 size={15} aria-hidden />}
          {muted ? "Sound off" : "Sound on"}
        </button>
      </div>
      <ul className="flex flex-col gap-1.5 px-2 pb-2">
        {active.map((p) => {
          const minutesAgo = p.pain_flagged_at
            ? Math.max(0, Math.floor((Date.now() - new Date(p.pain_flagged_at).getTime()) / 60000))
            : 0;
          const isPending = !!pendingAck[p.patient_id];
          return (
            <li key={p.patient_id} className="flex items-center gap-2 rounded-lg bg-white/[0.12] p-2 pl-3">
              <button
                type="button"
                onClick={() => onOpenPatient(p.patient_id)}
                className="group flex min-w-0 flex-1 items-center gap-3 text-left"
              >
                <span
                  className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-white text-lg font-semibold text-error"
                  aria-label={`Priority ${p.refined_esi_level ?? p.esi_level}`}
                >
                  {p.refined_esi_level ?? p.esi_level}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[15px] font-medium">{p.name || p.patient_id.slice(0, 8)}</span>
                  <span className="block truncate text-[13px] text-white/85">
                    Told us {minutesAgo < 1 ? "just now" : `${formatWait(minutesAgo)} ago`}, waiting{" "}
                    {formatWait(p.waited_minutes)}
                  </span>
                </span>
                <ArrowRight
                  size={16}
                  className="shrink-0 transition-transform group-hover:translate-x-0.5"
                  aria-hidden
                />
              </button>
              <button
                type="button"
                onClick={() => handleAcknowledge(p.patient_id)}
                disabled={isPending}
                className="btn shrink-0 bg-white text-error hover:bg-error-container"
              >
                {isPending ? <Loader2 size={15} className="animate-spin" aria-hidden /> : <BellOff size={15} aria-hidden />}
                I'm on it
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
