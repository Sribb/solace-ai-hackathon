/**
 * Acuity levels. `bg` is the flat colour for small text pills, `chip` the lit gradient
 * for the numbered square. The number is always printed, so colour is never the only cue.
 */
export const ESI_COLORS: Record<number, { bg: string; chip: string; label: string; onDark: boolean }> = {
  1: { bg: "#860628", chip: "linear-gradient(180deg, #9F182D 0%, #5B051C 100%)", label: "Critical", onDark: true },
  2: { bg: "#CD0037", chip: "linear-gradient(180deg, #E5173F 0%, #A80A31 100%)", label: "Emergent", onDark: true },
  3: { bg: "#C25000", chip: "linear-gradient(180deg, #D9691A 0%, #A64500 100%)", label: "Urgent", onDark: true },
  4: { bg: "#3C5560", chip: "linear-gradient(180deg, #667F8A 0%, #3C5560 100%)", label: "Less urgent", onDark: true },
  5: { bg: "#66635F", chip: "linear-gradient(180deg, #8D8A86 0%, #66635F 100%)", label: "Not urgent", onDark: true },
};

export const UNKNOWN_ESI = {
  bg: "#66635F",
  chip: "linear-gradient(180deg, #8D8A86 0%, #66635F 100%)",
  label: "Unknown",
  onDark: true,
};

/** "8m", "1h 43m". A bare "103m" makes people do arithmetic. */
export function formatWait(minutes: number | null | undefined): string {
  const m = Math.max(0, Math.round(minutes ?? 0));
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  return m % 60 ? `${h}h ${m % 60}m` : `${h}h`;
}
