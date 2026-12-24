import { useEffect, useState } from "react";
import { listThreads, type Thread } from "../lib/api-messages";

const REFRESH_MS = 45_000;

const listeners = new Set<(threads: Thread[]) => void>();

/** The Messages page has fresher news than the timer below, so it passes along what it loads. */
export function shareThreads(threads: Thread[]) {
  listeners.forEach((tell) => tell(threads));
}

/** How many patients are waiting for a reply, and whether any of them said something urgent. */
export function useInboxCount(hospitalId: string, signedIn: boolean) {
  const [count, setCount] = useState({ waiting: 0, urgent: false });
  useEffect(() => {
    if (!signedIn) return;
    let live = true;
    const count = (threads: Thread[]) => {
      const waiting = threads.filter((t) => t.awaiting_reply);
      if (live) setCount({ waiting: waiting.length, urgent: waiting.some((t) => t.urgent) });
    };
    const load = () => listThreads(hospitalId).then(count, () => {});
    listeners.add(count);
    void load();
    const timer = window.setInterval(() => !document.hidden && void load(), REFRESH_MS);
    return () => {
      live = false;
      listeners.delete(count);
      window.clearInterval(timer);
    };
  }, [hospitalId, signedIn]);
  return count;
}
