/**
 * Signing in with a hospital's record system, and using it afterwards.
 *
 * The browser makes a random secret, keeps it, and sends the server only its fingerprint.
 * To finish, it has to show the secret. So a half-finished sign-in is no use to anyone else,
 * and nobody can be handed someone else's.
 */
import { api, type EHRRecord } from "./api";
import { clearSession, loadSession, saveSession, type Session } from "./session";

export type Vendor = {
  id: string;
  label: string;
  kind: "hospital" | "clinic" | "care_home" | "practice";
  color: string;
  /** Which of their accounts to sign in with, to finish "Sign in with ...". */
  login: string;
  tip: string;
  /** What it lets an outside app add. Empty for most, and then why_not says so. */
  adds: string[];
  why_not: string;
};
export type Place = { name: string; town: string; url: string; test: boolean; ready: boolean; vendor: Vendor };
export type VendorChoice = Vendor & { places: number; note: string; ready: boolean; test: Place | null };
export type Choices = { vendors: VendorChoice[]; practice: Place | null; tests_only: boolean };

// --- Choosing -----------------------------------------------------------------------

export async function getChoices(hospitalId: string): Promise<Choices> {
  const { data } = await api.get<Choices>("/api/auth/ehr/vendors", { params: { hospital_id: hospitalId } });
  return data;
}

export async function findPlaces(q: string, vendor: string): Promise<{ places: Place[]; total: number }> {
  const { data } = await api.get<{ places: Place[]; total: number }>("/api/auth/ehr/places", { params: { q, vendor } });
  return data;
}

const LAST = (hospitalId: string) => `solace.ehr.last.${hospitalId}`;

export function lastPlace(hospitalId: string): Place | null {
  const last = read<Place>(localStorage, LAST(hospitalId));
  return last?.vendor?.adds ? last : null; // saved by an older Solace, and missing what we show now
}

// --- Leaving and coming back --------------------------------------------------------

type Trip = { secret: string; hospitalId: string; place: string; vendor: string; backTo: string };
/** A finished sign-in at the hospital, waiting for its owner to sign in to Solace. */
export type Held = { code: string; secret: string; hospitalId: string; place: string; who: string; until: number };

const TRIP = "solace.ehr.trip"; // this tab only
const HELD = "solace.ehr.held"; // every tab, because an emailed sign-in link opens a new one

function read<T>(store: Storage, key: string): T | null {
  try {
    return JSON.parse(store.getItem(key) ?? "null") as T | null;
  } catch {
    return null;
  }
}

const base64url = (bytes: Uint8Array) =>
  btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

/** Only ever a page of ours. */
export const safePath = (path: string | null, otherwise: string) => (path && /^\/(?![/\\])/.test(path) ? path : otherwise);

/** Opens the hospital's own sign-in page. If it resolves, the browser is on its way. */
export async function leaveFor(
  place: { url: string; name: string },
  { hospitalId, backTo, launch = "" }: { hospitalId: string; backTo: string; launch?: string },
): Promise<void> {
  const secret = base64url(crypto.getRandomValues(new Uint8Array(32)));
  const print = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(secret));
  const { data } = await api.post<{ url: string; place: string; vendor: string }>("/api/auth/ehr/start", {
    hospital_id: hospitalId,
    url: place.url,
    name: place.name,
    launch,
    challenge: base64url(new Uint8Array(print)),
    return_to: `${window.location.origin}/ehr/callback`,
  });
  const trip: Trip = { secret, hospitalId, place: data.place, vendor: data.vendor, backTo };
  sessionStorage.setItem(TRIP, JSON.stringify(trip));
  window.location.assign(data.url);
}

export const currentTrip = () => read<Trip>(sessionStorage, TRIP);

export function rememberPlace(hospitalId: string, place: Place): void {
  localStorage.setItem(LAST(hospitalId), JSON.stringify(place));
}

type Finished =
  | { status: "signed_in"; session: Session; person: string | null }
  | { status: "needs_link"; code: string; who: string; place: string; hospital_id: string };

export async function finishTrip(code: string, trip: Trip): Promise<Finished> {
  const { data } = await api.post<Finished>("/api/auth/ehr/exchange", { code, secret: trip.secret });
  sessionStorage.removeItem(TRIP);
  if (data.status === "signed_in") saveSession(data.session);
  else {
    const held: Held = { code: data.code, secret: trip.secret, hospitalId: data.hospital_id, place: data.place, who: data.who, until: Date.now() + 9 * 60_000 };
    localStorage.setItem(HELD, JSON.stringify(held));
  }
  return data;
}

export function heldFor(hospitalId: string): Held | null {
  const held = read<Held>(localStorage, HELD);
  if (held && held.until < Date.now()) dropHeld();
  return held && held.until >= Date.now() && held.hospitalId === hospitalId ? held : null;
}

export const dropHeld = () => localStorage.removeItem(HELD);

export async function claimHeld(held: Held): Promise<void> {
  dropHeld(); // it works once, whatever happens next
  const { data } = await api.post<{ session: Session }>("/api/auth/ehr/claim", { code: held.code, secret: held.secret });
  saveSession(data.session);
}

// --- While connected ----------------------------------------------------------------

export type MyConnection =
  | { connected: false; ended?: false }
  | {
      connected: boolean;
      ended: boolean;
      place: string;
      test: boolean;
      who: string;
      vendor: Vendor;
      home: string;
      reads: string[];
      saves: string[];
      find_tip: string;
      save_tip: string;
      until: number;
    };

export async function myConnection(hospitalId: string): Promise<MyConnection> {
  const { data } = await api.get<MyConnection>(`/api/${hospitalId}/ehr/connection`);
  return data;
}

export async function disconnect(hospitalId: string): Promise<void> {
  await api.delete(`/api/${hospitalId}/ehr/connection`);
  const session = loadSession();
  if (session) saveSession({ ...session, ehr: undefined });
}

/** Signs out of Solace, here and on the server, and hands the hospital's permission back. */
export function signOut(reason: string | null = null): void {
  const session = loadSession();
  if (session) void endOnServer(session);
  clearSession(reason);
}

async function endOnServer({ hospital_id, token, ehr }: Session): Promise<void> {
  const headers = { Authorization: `Bearer ${token}` };
  if (ehr) {
    // First, because it needs the session this is about to end. The hospital account
    // stays theirs for next time. Only this sign-in ends.
    await api
      .delete(`/api/${hospital_id}/ehr/connection`, { params: { forget: false }, headers })
      .catch(() => {});
  }
  await api.post(`/api/${hospital_id}/auth/logout`, {}, { headers }).catch(() => {});
}

export type FoundPerson = { fhir_id: string; name: string; dob: string; age: number | null; sex: string; mrn: string; phone: string };
export type PersonQuery = { family: string; given: string; birth_date: string };

export async function findPeople(hospitalId: string, query: PersonQuery): Promise<FoundPerson[]> {
  const { data } = await api.post<{ people: FoundPerson[] }>(`/api/${hospitalId}/ehr/people`, query);
  return data.people;
}

export type PersonRecord = { record: EHRRecord; chart: { patient_id: string; name: string } | null };

export async function openPerson(hospitalId: string, fhirId: string): Promise<PersonRecord> {
  const { data } = await api.get<PersonRecord>(`/api/${hospitalId}/ehr/people/${encodeURIComponent(fhirId)}`);
  return data;
}

const nameWords = (name: string) =>
  name
    .toLowerCase()
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .split(/[^\p{L}]+/u)
    .filter((w) => w.length > 1 && !/^(dr|mr|mrs|ms|jr|sr)$/.test(w));

/**
 * Why a chart here and a record there look like two different people, or null if they don't.
 * A chart tied to the wrong record would show someone else's allergies.
 */
export function looksLikeSomeoneElse(chart: { name: string | null | undefined; age: number | null | undefined }, record: EHRRecord): string | null {
  const here = nameWords(chart.name ?? "");
  const there = nameWords(record.name);
  const born = Date.parse(record.dob);
  const age = Number.isNaN(born) ? null : Math.floor((Date.now() - born) / 31_557_600_000);
  const reasons = [
    here.length > 0 && there.length > 0 && !here.some((w) => there.includes(w)) && `the names are ${chart.name} and ${record.name}`,
    chart.age != null && age != null && Math.abs(chart.age - age) > 1 && `the ages are ${chart.age} and ${age}`,
  ].filter(Boolean);
  return reasons.length ? `These look like two different people: ${reasons.join(", and ")}.` : null;
}

/** How to get this vendor to approve Solace, and what to put on its form. */
export type Approval = {
  door: "online" | "email" | "ask";
  link: string;
  steps: string[];
  then: string;
  cost: string;
  wait: string;
  watch: string;
  answers: { name: string; value: string }[];
  mail_to: string;
  letter: string;
};
export type SetupVendor = Vendor & {
  approval: Approval;
  note: string;
  setting: string;
  ready: boolean;
  test_ready: boolean;
  has_test: boolean;
  proof: "key" | "secret" | "none";
};
export type SetupFacts = { redirect_url: string; keys_url: string; vendors: SetupVendor[] };

export async function setupFacts(hospitalId: string): Promise<SetupFacts> {
  const { data } = await api.get<SetupFacts>(`/api/${hospitalId}/ehr/setup`);
  return data;
}
