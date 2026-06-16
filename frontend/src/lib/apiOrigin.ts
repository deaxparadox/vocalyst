/**
 * Origin (scheme + host) of the FastAPI backend, without the /api/v1 prefix.
 *
 * OAuth routes (/auth/google, /auth/google/email) are mounted outside /api/v1
 * on the API host (e.g. api.tellaigent.ai), not on the SPA host.
 */
export function getApiOrigin(): string {
  const apiV1 =
    import.meta.env.VITE_API_URL ?? "http://localhost:8001/api/v1";

  if (apiV1.startsWith("http://") || apiV1.startsWith("https://")) {
    return apiV1.replace(/\/api\/v1\/?$/, "");
  }

  const configured = import.meta.env.VITE_API_ORIGIN;
  if (configured) {
    return String(configured).replace(/\/$/, "");
  }

  if (typeof window !== "undefined") {
    const host = window.location.hostname;
    if (host === "tellaigent.ai" || host === "www.tellaigent.ai") {
      return "https://api.tellaigent.ai";
    }
    return window.location.origin;
  }

  return "http://localhost:8000";
}
