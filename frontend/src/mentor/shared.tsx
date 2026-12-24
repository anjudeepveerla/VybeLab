// State and helpers shared by the mentor dashboard's tabs.
import { api as baseApi, type ApiOptions } from "../lib/api";
import { createStore } from "../lib/ui";

export const MINUS = "\u2212";
export const n2 = (v: number) => Math.round(v * 100) / 100;
export const gradeOf = (p: number) => (p >= 97 ? "A+" : p >= 93 ? "A" : p >= 90 ? "A" + MINUS : p >= 80 ? "B" : p >= 70 ? "C" : p >= 60 ? "D" : "F");
export const move = (m: number | null) => (m == null ? "NEW" : m > 0 ? "+" + m : m < 0 ? MINUS + Math.abs(m) : "=");

export const fmtDate = (iso?: string | null) => {
  if (!iso) return "";
  try {
    return new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
  } catch {
    return iso;
  }
};
export const fmtDay = (iso?: string | null) => {
  if (!iso) return "";
  try {
    return new Intl.DateTimeFormat(undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
  } catch {
    return iso;
  }
};

/* The dashboard's own API call: a 403 (logged in as a student) also goes back to the login screen. */
let onOut: (note?: string) => void = () => {};
export const setLoggedOut = (f: (note?: string) => void) => (onOut = f);
export async function api<T = any>(path: string, opts: ApiOptions = {}): Promise<T> {
  try {
    return await baseApi<T>(path, { ...opts, isLogin: true });
  } catch (e: any) {
    if ((e.status === 401 || e.status === 403) && !opts.isLogin) onOut();
    throw e;
  }
}
export const post = <T = any>(path: string, body: unknown = {}) => api<T>(path, { method: "POST", body });

export type Cohort = { name: string; code: string; students: number };

/* The cohort every tab shows ("" = all), remembered on this computer. */
const saved = (() => {
  try {
    return localStorage.getItem("vl-m-cohort") || "";
  } catch {
    return "";
  }
})();
export const cohortStore = createStore<string>(saved);
export const cohortsStore = createStore<Cohort[] | null>(null);
export const queueCount = createStore<number>(0);

export function setCohort(c: string) {
  try {
    if (c) localStorage.setItem("vl-m-cohort", c);
    else localStorage.removeItem("vl-m-cohort");
  } catch {
    /* private mode */
  }
  cohortStore.set(c);
}

export async function loadCohorts() {
  let list = cohortsStore.get() || [];
  try {
    list = (await api<{ cohorts: Cohort[] }>("/api/mentor/cohorts")).cohorts;
  } catch {
    /* keep what we had */
  }
  const c = cohortStore.get();
  if (c && !list.some((x) => x.name === c)) setCohort("");
  cohortsStore.set(list);
}

export const cq = (pre = "?") => (cohortStore.get() ? pre + "cohort=" + encodeURIComponent(cohortStore.get()) : "");

export function Fail({ e, back = "#/review", label = "Back to review" }: { e: Error; back?: string; label?: string }) {
  return (
    <div className="page">
      <p className="kicker">/ Something went wrong</p>
      <h1 className="h1">Couldn't load this</h1>
      <p className="lead">{e.message}</p>
      <p style={{ marginTop: 22 }}><a className="btn" href={back}>{label}</a></p>
    </div>
  );
}

export function StatusChip({ s }: { s: { status: string; grade: string | null; score: number | null; total: number } }) {
  if (s.status === "graded") return <span className="chip graded">{s.grade || ""} · {s.score}/{s.total}</span>;
  if (s.status === "returned") return <span className="chip ret"><i />Changes requested</span>;
  return <span className="chip sub"><i />To review</span>;
}
