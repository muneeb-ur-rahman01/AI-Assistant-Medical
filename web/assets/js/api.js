// API client. Browser sessions use the HttpOnly cookie set at sign-in; state-changing requests echo the
// per-session CSRF token (held in memory only, re-read from /auth/me on each page load).

let csrfToken = null;

export class ApiError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

function detailText(detail, status) {
  if (!detail) return `Request failed (${status})`;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((d) => {
      const field = (d.loc || []).filter((x) => x !== "body").join(" › ");
      return field ? `${field}: ${d.msg}` : d.msg;
    }).join("; ");
  }
  return `Request failed (${status})`;
}

export async function api(path, { method = "GET", json, form, signal } = {}) {
  const headers = { Accept: "application/json" };
  let body;
  if (json !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(json); }
  if (form !== undefined) body = form;
  if (method !== "GET" && csrfToken) headers["X-CSRF-Token"] = csrfToken;
  const res = await fetch(`/api/v1${path}`, { method, headers, body, credentials: "same-origin", signal });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && !path.startsWith("/auth/")) {
    location.href = `/login?next=${encodeURIComponent(location.pathname + location.hash)}`;
    throw new ApiError("Please sign in", 401);
  }
  if (!res.ok) throw new ApiError(detailText(data.detail, res.status), res.status);
  return data;
}

/** Current user or null when signed out. */
export async function currentUser() {
  try {
    const me = await api("/auth/me");
    csrfToken = me.csrf_token;
    return me;
  } catch (e) {
    if (e.status === 401) return null;
    throw e;
  }
}

export function setCsrf(token) { csrfToken = token; }

export async function signOut() {
  try { await api("/auth/logout", { method: "POST" }); } catch { /* already signed out */ }
  csrfToken = null;
  location.href = "/login?signed_out=1";
}

/** Only allow same-site relative redirects after sign-in (no open redirect). */
export function safeNext(next) {
  return next && next.startsWith("/") && !next.startsWith("//") && !next.startsWith("/\\") ? next : "/app";
}
