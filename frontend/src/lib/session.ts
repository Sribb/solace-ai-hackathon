/**
 * Clinician session management.
 *
 * Token + metadata in localStorage so opening the printable patient note in a
 * new tab can re-use the same session. The 30-min absolute JWT expiry + 15-min
 * idle timeout below still enforce automatic logout — moving from sessionStorage
 * to localStorage trades "browser-close clears" for "multi-tab works", which
 * matches a real clinical workflow (clinician opens a chart in tab A, hits
 * Print, the print preview opens in tab B and just works).
 */

const STORAGE_KEY = "solace.session.v1";
const IDLE_TIMEOUT_MS = 15 * 60 * 1000; // 15 min

/** Fired on this window whenever the session is saved or cleared. See useSession. */
export const SESSION_EVENT = "solace:session";
function announce() {
  window.dispatchEvent(new Event(SESSION_EVENT));
}

export type Session = {
  token: string;
  clinician_id: string;
  name: string;
  role: string;
  hospital_id: string;
  expires_at: number; // unix seconds
  /** The hospital record system this session is connected to. Its tokens stay on the server. */
  ehr?: { vendor: string; label: string; color: string; place: string; test: boolean };
};

// Read from localStorage primarily; fall back to sessionStorage for any clinician
// who's still mid-session under the old storage model. Same-tab logic is unchanged.
export function readRawSession(): string | null {
  return _read(STORAGE_KEY);
}

function _read(key: string): string | null {
  return localStorage.getItem(key) ?? sessionStorage.getItem(key);
}

export function loadSession(): Session | null {
  try {
    const raw = _read(STORAGE_KEY);
    if (!raw) return null;
    const sess = JSON.parse(raw) as Session;
    if (!sess.token || !sess.expires_at) return null;
    if (sess.expires_at * 1000 < Date.now()) {
      clearSession();
      return null;
    }
    return sess;
  } catch {
    return null;
  }
}

export function saveSession(sess: Session): void {
  endedBecause = null;
  localStorage.setItem(STORAGE_KEY, JSON.stringify(sess));
  // Drop any leftover sessionStorage copy from older builds so loadSession is unambiguous.
  sessionStorage.removeItem(STORAGE_KEY);
  bumpActivity();
  announce();
}

// Why the last session ended, for the sign-in screen to explain. In memory only: the
// board that knows the reason is unmounted by the time sign-in appears.
let endedBecause: string | null = null;
export function sessionEndedBecause(): string | null {
  return endedBecause;
}

export function clearSession(reason: string | null = null): void {
  endedBecause = reason;
  localStorage.removeItem(STORAGE_KEY);
  localStorage.removeItem(STORAGE_KEY + ".lastActivity");
  sessionStorage.removeItem(STORAGE_KEY);
  sessionStorage.removeItem(STORAGE_KEY + ".lastActivity");
  lastBump = 0;
  announce();
}

// localStorage writes are synchronous, and this runs on every mousemove. Recording
// activity to within five seconds is plenty for a 15 minute timeout.
const BUMP_EVERY_MS = 5_000;
let lastBump = 0;

export function bumpActivity(): void {
  const now = Date.now();
  if (now - lastBump < BUMP_EVERY_MS) return;
  lastBump = now;
  localStorage.setItem(STORAGE_KEY + ".lastActivity", String(now));
}

export function isIdleExpired(): boolean {
  const last = Number(_read(STORAGE_KEY + ".lastActivity") || 0);
  if (!last) return false;
  return Date.now() - last > IDLE_TIMEOUT_MS;
}
