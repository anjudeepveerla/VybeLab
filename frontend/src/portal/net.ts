// The portal's link to VybeLab. It keeps a copy of what it needs on this computer, so a reload or a dropped
// connection doesn't stop a student: their code, the questions and Python all keep working offline.
import { ApiError, type Me } from "../lib/api";
import { createStore } from "../lib/ui";
import { store } from "../lib/store";
import type { Integrity } from "./types";

export const session = { me: null as Me | null };
export const online = createStore(navigator.onLine);
export const setOnline = (on: boolean) => {
  if (online.get() !== on) online.set(on);
};

const KEEP = /^\/api\/(me|assignments(\/[a-z0-9-]+(\/draft)?)?)$/; // GETs the portal can show from its saved copy
export const meKey = () => session.me && (session.me.username || session.me.email); // whose saved copies these are
const copyKey = (path: string) => (path === "/api/me" ? "vl-c:/api/me" : `vl-c:${meKey()}:${path}`);
export const localKey = (aid: string) => `vl-d:${meKey()}:${aid}`; // the student's code, saved on this computer
export const queueKey = () => `vl-q:${meKey()}`; // strict-mode reports waiting for the internet
export const UNLOAD = "vl-unload";
export const RELOAD_MS = 10000;

let onLoggedOut: () => void = () => {};
export const setLoggedOutHandler = (f: () => void) => (onLoggedOut = f);

export async function api<T = any>(path: string, opts: { method?: string; body?: unknown; isLogin?: boolean } = {}): Promise<T> {
  const headers: Record<string, string> = { "X-VybeLab": "1" };
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  let r: Response;
  try {
    r = await fetch(path, { method: opts.method || "GET", headers, body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined, credentials: "same-origin" });
  } catch {
    setOnline(false);
    const keep = !opts.method && KEEP.test(path) && store.get(copyKey(path));
    if (keep) return Object.assign(keep, { _offline: true });
    throw new ApiError(0, "You're offline, or VybeLab can't be reached right now. Your code is safe on this computer. Try again when the internet is back.");
  }
  setOnline(true);
  let d: any = {};
  try {
    d = await r.json();
  } catch {
    /* not JSON */
  }
  if (r.status === 401 && !opts.isLogin) {
    session.me = null;
    store.del("vl-c:/api/me");
    onLoggedOut();
    throw new ApiError(401, d.error || "Please log in.");
  }
  if (!r.ok) throw new ApiError(r.status, d.error || "Something went wrong. Please try again.");
  if (!opts.method && KEEP.test(path)) {
    if (path === "/api/me" && !d.user) store.del(copyKey(path));
    else store.set(copyKey(path), d);
  }
  return d as T;
}

/* ---------- strict-mode reports ---------- */

type Queued = { aid: string; kind: string; detail?: string; at: number };

export async function sendIntegrity(aid: string, kind: string, detail?: string, keepalive = false): Promise<Integrity | { queued: true } | null> {
  try {
    const r = await fetch(`/api/assignments/${encodeURIComponent(aid)}/integrity`, {
      method: "POST", credentials: "same-origin", keepalive,
      headers: { "X-VybeLab": "1", "Content-Type": "application/json" }, body: JSON.stringify({ kind, detail }),
    });
    return r.ok ? await r.json() : null;
  } catch {
    // no connection: keep it and send it as soon as the internet is back
    const q = store.get<Queued[]>(queueKey()) || [];
    q.push({ aid, kind, detail, at: Date.now() });
    store.set(queueKey(), q.slice(-200));
    setOnline(false);
    return { queued: true };
  }
}

export const queuedLeaves = (aid: string) => (store.get<Queued[]>(queueKey()) || []).filter((x) => x.aid === aid && x.kind === "leave").length;

let flushing: Promise<void> | null = null;
export function flushQueue(): Promise<void> {
  if (!session.me) return Promise.resolve();
  if (flushing) return flushing;
  flushing = (async () => {
    let q = store.get<Queued[]>(queueKey()) || [];
    while (q.length) {
      const x = q[0];
      try {
        const r = await fetch(`/api/assignments/${encodeURIComponent(x.aid)}/integrity`, {
          method: "POST", credentials: "same-origin",
          headers: { "X-VybeLab": "1", "Content-Type": "application/json" }, body: JSON.stringify({ kind: x.kind, detail: x.detail }),
        });
        if (r.status === 401) break; // logged out: keep it for when they log back in
      } catch {
        break; // still offline
      }
      q = (store.get<Queued[]>(queueKey()) || []).slice(1);
      store.set(queueKey(), q);
    }
  })().finally(() => {
    flushing = null;
  });
  return flushing;
}
