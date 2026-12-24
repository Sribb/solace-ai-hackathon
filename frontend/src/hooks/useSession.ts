import { useSyncExternalStore } from "react";
import { loadSession, readRawSession, SESSION_EVENT, type Session } from "../lib/session";

function subscribe(onChange: () => void) {
  window.addEventListener(SESSION_EVENT, onChange);
  window.addEventListener("storage", onChange);
  return () => {
    window.removeEventListener(SESSION_EVENT, onChange);
    window.removeEventListener("storage", onChange);
  };
}

// useSyncExternalStore needs the same object back until something really changed.
let cachedRaw: string | null | undefined;
let cached: Session | null = null;
function snapshot(): Session | null {
  const raw = readRawSession();
  if (raw !== cachedRaw) {
    cachedRaw = raw;
    // An expired session reads as signed out. loadSession clears it, which would
    // notify subscribers mid-render, so check the clock here instead.
    cached = raw && !isExpired(raw) ? loadSession() : null;
  }
  return cached;
}

function isExpired(raw: string): boolean {
  try {
    return Number(JSON.parse(raw).expires_at) * 1000 < Date.now();
  } catch {
    return true;
  }
}

/** The signed-in clinician, shared by the shell and every page inside it. */
export function useSession(): Session | null {
  return useSyncExternalStore(subscribe, snapshot);
}
