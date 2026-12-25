/**
 * Runtime config fetched from /config.json at app boot.
 *
 * Baked env vars (VITE_API_BASE_URL / VITE_PUBLIC_URL) remain the fallback,
 * but config.json wins if present. This means changing the API URL no longer
 * requires a full bundle rebuild — just redeploy config.json.
 */
import { api } from "./api";

export type RuntimeConfig = {
  apiBaseUrl: string;
  publicUrl: string;
  /** The backend is the public demo: no vision model, no email, shared board. */
  publicDemo: boolean;
};

let cached: RuntimeConfig | null = null;

export function getRuntimeConfig(): RuntimeConfig {
  if (cached) return cached;
  cached = {
    apiBaseUrl: import.meta.env.VITE_API_BASE_URL || "",
    publicUrl: import.meta.env.VITE_PUBLIC_URL || "",
    publicDemo: false,
  };
  return cached;
}

export async function loadRuntimeConfig(): Promise<RuntimeConfig> {
  try {
    const r = await fetch("/config.json", { cache: "no-store" });
    if (r.ok) {
      const j = await r.json();
      cached = {
        apiBaseUrl: j.apiBaseUrl ?? import.meta.env.VITE_API_BASE_URL ?? "",
        publicUrl: j.publicUrl ?? import.meta.env.VITE_PUBLIC_URL ?? "",
        publicDemo: j.publicDemo === true,
      };
      // Override axios baseURL so existing code in api.ts picks up the runtime value
      if (cached.apiBaseUrl) api.defaults.baseURL = cached.apiBaseUrl;
      // The demo's backend sleeps when nobody is using it and takes about ten
      // seconds to load its models. Wake it while the visitor reads the page.
      // Read the answer: an unread one keeps its connection open.
      if (cached.publicDemo) void fetch(`${cached.apiBaseUrl}/health`).then((h) => h.text()).catch(() => undefined);
      return cached;
    }
  } catch {
    /* ignore, fall through to env-var defaults */
  }
  return getRuntimeConfig();
}
