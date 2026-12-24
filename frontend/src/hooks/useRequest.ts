import { useCallback, useRef, useState } from "react";
import { errorText } from "../lib/errors";

/**
 * One request and everything a screen has to show about it. The last call wins, so a slow
 * answer to an old question can never replace the answer to a newer one.
 */
export function useRequest<A extends unknown[], T>(call: (...args: A) => Promise<T>, fallback?: string) {
  const [data, setData] = useState<T | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const latest = useRef(0);
  const callRef = useRef(call);
  callRef.current = call;

  const run = useCallback(
    async (...args: A): Promise<T | null> => {
      const mine = ++latest.current;
      setBusy(true);
      setError(null);
      try {
        const result = await callRef.current(...args);
        if (mine === latest.current) setData(result);
        return result;
      } catch (e) {
        if (mine === latest.current) setError(errorText(e, fallback));
        return null;
      } finally {
        if (mine === latest.current) setBusy(false);
      }
    },
    [fallback],
  );

  const clear = useCallback(() => {
    latest.current += 1;
    setData(null);
    setBusy(false);
    setError(null);
  }, []);

  return { data, setData, busy, error, setError, run, clear };
}
