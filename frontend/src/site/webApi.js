const BASE = "/api/webcontent";
const TOKEN = "pa_web_editor_token";
const TIMEOUT_MS = 15000;

export const getToken = () => localStorage.getItem(TOKEN);
export const setToken = (t) => (t ? localStorage.setItem(TOKEN, t) : localStorage.removeItem(TOKEN));

export function errText(detail) {
  if (detail == null) return "Something went wrong. Please try again.";
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((e) => e?.msg || JSON.stringify(e)).join(" ");
  return detail.msg || String(detail);
}

const fail = (msg, status) => Object.assign(new Error(msg), { status });

export async function web(path, { method = "GET", body, auth = false } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (auth && getToken()) headers.Authorization = `Bearer ${getToken()}`;
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), TIMEOUT_MS);
  let r;
  try {
    r = await fetch(`${BASE}${path}`, { method, headers, body: body ? JSON.stringify(body) : undefined, cache: "no-store", signal: ctrl.signal });
  } catch (e) {
    throw fail(e.name === "AbortError" ? "The server took too long to respond." : "Could not reach the server.", 0);
  } finally {
    clearTimeout(timer);
  }
  const isJson = (r.headers.get("content-type") || "").includes("application/json");
  const data = isJson ? await r.json().catch(() => null) : null;
  if (!r.ok) throw fail(errText(data?.detail), r.status);
  if (!data) throw fail("The server sent an unexpected response.", r.status);
  return data;
}
