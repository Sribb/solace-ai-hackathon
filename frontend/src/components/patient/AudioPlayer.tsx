import { useEffect, useRef, useState } from "react";
import { Play, Pause } from "lucide-react";

type Props = { audioUrl: string | null };

export function AudioPlayer({ audioUrl }: Props) {
  const [playing, setPlaying] = useState(false);
  const [failed, setFailed] = useState(false);
  const ref = useRef<HTMLAudioElement | null>(null);

  useEffect(() => {
    setFailed(false);
    if (!audioUrl) return;
    const t = window.setTimeout(() => {
      ref.current?.play().catch(() => {
        /* autoplay may be blocked by the browser; user can tap play */
      });
    }, 1500);
    return () => window.clearTimeout(t);
  }, [audioUrl]);

  // Everything it would say is already on the page.
  if (!audioUrl || failed) return null;

  return (
    <div className="sticky bottom-0 flex w-full items-center gap-4 bg-surface-lowest px-5 pt-3 shadow-glass" style={{ paddingBottom: "calc(0.75rem + env(safe-area-inset-bottom, 0px))" }}>
      <button
        type="button"
        className="flex h-12 w-12 items-center justify-center rounded-full bg-primary text-white transition-colors hover:bg-primary-hover"
        aria-label={playing ? "Pause audio" : "Play audio"}
        onClick={() => {
          const el = ref.current;
          if (!el) return;
          if (playing) {
            el.pause();
          } else {
            const p = el.play();
            if (p && typeof p.catch === "function") p.catch(() => setFailed(true));
          }
        }}
      >
        {playing ? <Pause size={22} /> : <Play size={22} fill="white" />}
      </button>
      <div className={`flex items-end gap-1 h-8 flex-1 ${playing ? "opacity-100" : "opacity-40"}`}>
        {[0, 1, 2, 3, 4].map((i) => (
          <span
            key={i}
            className="w-1.5 bg-primary rounded"
            style={{
              height: `${12 + (i % 3) * 8}px`,
              animation: playing ? `pulse 1.2s ease-in-out ${i * 0.15}s infinite` : undefined,
            }}
          />
        ))}
      </div>
      <audio
        ref={ref}
        src={audioUrl}
        preload="auto"
        crossOrigin="anonymous"
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={() => setPlaying(false)}
        onError={() => setFailed(true)}
      />
    </div>
  );
}
