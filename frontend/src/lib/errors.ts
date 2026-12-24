type ServerError = {
  code?: string;
  message?: string;
  response?: { status?: number; data?: { detail?: unknown } };
};

/** Field problems arrive as a list of {loc, msg}. Turn the first few into a sentence. */
function fromFields(detail: unknown[]): string {
  const lines = detail.slice(0, 3).flatMap((d) => {
    const item = d as { loc?: unknown[]; msg?: string };
    if (!item?.msg) return [];
    const field = item.loc?.filter((x) => typeof x === "string" && x !== "body").pop();
    const name = String(field ?? "").replace(/_/g, " ");
    return [name ? `Check "${name}": ${item.msg.toLowerCase()}` : item.msg];
  });
  return lines.length ? `${lines.join(". ")}.` : "";
}

/** One plain sentence for anything that can go wrong with a request. */
export function errorText(e: unknown, fallback = "That didn't work. Please try again."): string {
  const err = e as ServerError;
  const detail = err?.response?.data?.detail;
  if (typeof detail === "string" && detail.trim()) return detail.trim();
  if (Array.isArray(detail)) return fromFields(detail) || fallback;
  if (detail && typeof detail === "object") {
    const message = (detail as { message?: unknown }).message;
    if (typeof message === "string" && message.trim()) return message.trim();
  }
  const status = err?.response?.status;
  if (status === 401) return "You've been signed out. Sign in again to carry on.";
  if (status === 429) return "That's a lot of requests at once. Wait a minute, then try again.";
  if (err?.code === "ECONNABORTED") return "That took too long. Please try again.";
  if (err && !err.response && err.message === "Network Error") return "We can't reach Solace. Check your connection and try again.";
  return fallback;
}
