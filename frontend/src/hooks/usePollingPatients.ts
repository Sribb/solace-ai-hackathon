import { useCallback, useEffect, useRef, useState } from "react";
import { getPatients } from "../lib/api";
import type { PatientSummary } from "../types";
import { errorText } from "../lib/errors";

export function usePollingPatients(
  hospitalId: string,
  authenticated: boolean,
  intervalMs = 10_000,
  status: "waiting" | "all" = "waiting"
) {
  const [patients, setPatients] = useState<PatientSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const failuresRef = useRef(0);
  const lastPayloadRef = useRef("");

  const fetchOnce = useCallback(async () => {
    if (!authenticated) return;
    try {
      const { patients } = await getPatients(hospitalId, status);
      // Most polls bring back exactly what is already on screen. Handing React a new
      // array each time re-rendered the whole board every few seconds for nothing.
      const payload = JSON.stringify(patients);
      if (payload !== lastPayloadRef.current) {
        lastPayloadRef.current = payload;
        setPatients(patients);
      }
      setError(null);
      failuresRef.current = 0;
    } catch (err) {
      failuresRef.current += 1;
      setError(errorText(err, "We can't load the waiting room right now."));
    } finally {
      setLoading(false);
    }
  }, [hospitalId, authenticated, status]);

  useEffect(() => {
    if (!authenticated) return;
    let cancelled = false;
    let timer: number | null = null;

    const loop = async () => {
      if (cancelled) return;
      if (!document.hidden) await fetchOnce();
      if (cancelled) return;
      const wait = failuresRef.current ? Math.min(1_000 * 2 ** failuresRef.current, 30_000) : intervalMs;
      timer = window.setTimeout(loop, wait);
    };
    // Coming back to the tab should show the current board, not one up to a poll old.
    const onVisible = () => {
      if (document.hidden) return;
      if (timer) window.clearTimeout(timer);
      loop();
    };

    loop();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [authenticated, fetchOnce, intervalMs]);

  return { patients, loading, error, refetch: fetchOnce };
}
