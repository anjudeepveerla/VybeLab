// Admin panel building blocks: tooltips, form dialogs, plain-SVG charts, the activity feed.
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { closeModal, showModal } from "../lib/ui";

/* ---------- formatting ---------- */
export const fmtDate = (iso?: string | null) => {
  if (!iso) return "—";
  try {
    return new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
  } catch {
    return iso;
  }
};
export const fmtDay = (iso?: string | null) => {
  if (!iso) return "—";
  try {
    return new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", year: "numeric" }).format(new Date(iso));
  } catch {
    return iso;
  }
};
const shortDay = (k: string) => {
  const [y, m, d] = k.split("-").map(Number);
  return new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short" }).format(new Date(y, m - 1, d));
};
export const ago = (iso?: string | null) => {
  if (!iso) return "never";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return Math.floor(s / 60) + " min ago";
  if (s < 86400) return Math.floor(s / 3600) + " h ago";
  if (s < 86400 * 30) return Math.floor(s / 86400) + " d ago";
  return fmtDay(iso);
};
export const hrs = (h: number | null) => (h == null ? "—" : h < 1 ? Math.max(1, Math.round(h * 60)) + " min" : h + " h");
export const pc = (v: number | null | undefined) => (v == null ? "—" : v + "%");
export const plural = (n: number, w: string) => n + " " + w + (n === 1 ? "" : "s");

export const Down = () => (
  <svg className="ico" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 2v9M4 7l4 4 4-4M3 14h10" /></svg>
);

/* ---------- tooltips: any element with data-tip (text; "\n" breaks a line) and optional data-tip-title ---------- */
export function TipHost() {
  const ref = useRef<HTMLDivElement>(null);
  const [tip, setTip] = useState<{ title: string; text: string } | null>(null);
  useEffect(() => {
    const over = (e: MouseEvent) => {
      const el = (e.target as Element)?.closest?.("[data-tip],[data-tip-title]") as HTMLElement | null;
      setTip(el ? { title: el.dataset.tipTitle || "", text: el.dataset.tip || "" } : null);
    };
    const move = (e: MouseEvent) => {
      const t = ref.current;
      if (!t || !t.classList.contains("on")) return;
      const w = t.offsetWidth, h = t.offsetHeight;
      let x = e.clientX + 14, y = e.clientY - h - 12;
      if (x + w > innerWidth - 8) x = e.clientX - w - 14;
      if (y < 8) y = e.clientY + 18;
      t.style.left = x + "px";
      t.style.top = y + "px";
    };
    const hide = () => setTip(null);
    document.addEventListener("mouseover", over);
    document.addEventListener("mousemove", move);
    document.addEventListener("scroll", hide, true);
    addEventListener("hashchange", hide);
    return () => {
      document.removeEventListener("mouseover", over);
      document.removeEventListener("mousemove", move);
      document.removeEventListener("scroll", hide, true);
      removeEventListener("hashchange", hide);
    };
  }, []);
  const lines = (tip?.text || "").split("\n");
  return (
    <div className={"tip" + (tip && (tip.title || tip.text) ? " on" : "")} ref={ref} role="tooltip">
      {tip?.title ? <b>{tip.title}</b> : null}
      {lines.map((l, i) => <span key={i}>{i ? <br /> : null}{l}</span>)}
    </div>
  );
}

/* ---------- dialogs with a form ---------- */
type DialogOpts = {
  title: string;
  body: ReactNode;
  ok?: string;
  tone?: string;
  cancel?: string;
  /** Runs on submit with the form's values. Return true to keep the dialog open. Throwing shows the error. */
  onOk?: (values: Record<string, string>) => Promise<boolean | void> | boolean | void;
};

function DialogForm({ o }: { o: DialogOpts }) {
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const ref = useRef<HTMLFormElement>(null);
  useEffect(() => {
    const f = ref.current;
    (f?.querySelector("input,select") as HTMLElement | null || f?.querySelector("button[type=submit]") as HTMLElement | null)?.focus();
    const esc = (e: KeyboardEvent) => e.key === "Escape" && closeModal();
    addEventListener("keydown", esc);
    return () => removeEventListener("keydown", esc);
  }, []);
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!o.onOk) return closeModal();
    setErr("");
    setBusy(true);
    const values: Record<string, string> = {};
    new FormData(e.currentTarget).forEach((v, k) => (values[k] = String(v)));
    try {
      const keep = await o.onOk(values);
      if (!keep) closeModal();
    } catch (e2) {
      setErr((e2 as Error).message);
    }
    setBusy(false);
  };
  const cancel = o.cancel ?? "Cancel";
  return (
    <form ref={ref} onSubmit={submit} noValidate>
      {o.body}
      {err ? <p className="err" role="alert">{err}</p> : null}
      <div className="row2">
        {cancel ? <button type="button" className="btn" onClick={closeModal}>{cancel}</button> : null}
        <button className={"btn main" + (o.tone === "bad" ? " danger" : "")} type="submit" disabled={busy}>{o.ok || "OK"}</button>
      </div>
    </form>
  );
}

export function dialog(o: DialogOpts) {
  showModal({ title: o.title, tone: o.tone, body: null, render: () => <DialogForm key={Math.random()} o={o} /> });
}

/* ---------- charts (plain SVG) ---------- */
function niceMax(v: number) {
  if (v <= 4) return 4;
  const p = Math.pow(10, Math.floor(Math.log10(v))), n = v / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p;
}

type Series = { name: string; color: string; data: { day: string; n: number }[] };

export function LineChart({ series, height = 210 }: { series: Series[]; height?: number }) {
  const days = series[0].data.map((d) => d.day);
  const W = 640, H = height, L = 34, R = 10, T = 12, B = 26;
  const max = niceMax(Math.max(1, ...series.flatMap((s) => s.data.map((d) => d.n))));
  const x = (i: number) => L + (W - L - R) * (days.length === 1 ? 0.5 : i / (days.length - 1));
  const y = (v: number) => T + (H - T - B) * (1 - v / max);
  const legend = series.length > 1 ? (
    <div className="legend">{series.map((s) => <span key={s.name}><i style={{ background: s.color }} />{s.name}</span>)}</div>
  ) : null;
  const total = series.reduce((a, s) => a + s.data.reduce((b, d) => b + d.n, 0), 0);
  if (!total) return <>{legend}<div className="empty-chart">Nothing in the last 30 days yet.<br />This fills in as students hand in work and mentors grade it.</div></>;
  const step = Math.ceil(days.length / 6);
  const cw = (W - L - R) / Math.max(1, days.length - 1);
  return (
    <>
      {legend}
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={series.map((s) => s.name).join(" and ") + " per day, last 30 days"}>
        {[0, 1, 2, 3, 4].map((k) => {
          const v = (max * k) / 4, yy = y(v);
          return (
            <g key={"g" + k}>
              <line className={k ? "grid" : "axis"} x1={L} x2={W - R} y1={yy} y2={yy} />
              <text x={L - 8} y={yy + 4} textAnchor="end">{Math.round(v)}</text>
            </g>
          );
        })}
        {days.map((d, i) => (i % step === 0 || i === days.length - 1 ? <text key={"d" + i} x={x(i)} y={H - 6} textAnchor="middle">{shortDay(d)}</text> : null))}
        {series.map((s) => {
          const last = s.data.length - 1;
          return (
            <g key={s.name}>
              <polyline points={s.data.map((d, i) => `${x(i).toFixed(1)},${y(d.n).toFixed(1)}`).join(" ")} fill="none" stroke={s.color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
              <circle cx={x(last)} cy={y(s.data[last].n)} r={4} fill={s.color} stroke="var(--panel)" strokeWidth={2} />
            </g>
          );
        })}
        {days.map((d, i) => (
          <rect key={"h" + i} className="hit" x={x(i) - cw / 2} y={T} width={cw} height={H - T - B} data-tip-title={shortDay(d)} data-tip={series.map((s) => `${s.name}: ${s.data[i].n}`).join("\n")} />
        ))}
      </svg>
    </>
  );
}

export function ColumnChart({ items, height = 230, color = "var(--s1)", empty = "No data yet." }: { items: { label: string; n: number; tipTitle?: string; tip?: string }[]; height?: number; color?: string; empty?: string }) {
  if (!items.some((i) => i.n)) return <div className="empty-chart">{empty}</div>;
  const W = 300, H = height, L = 26, R = 4, T = 16, B = 22;
  const max = niceMax(Math.max(...items.map((i) => i.n)));
  const bw = (W - L - R) / items.length, gap = Math.min(14, bw * 0.3);
  const y = (v: number) => T + (H - T - B) * (1 - v / max);
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img">
      {[0, 1, 2].map((k) => {
        const v = (max * k) / 2, yy = y(v);
        return (
          <g key={"g" + k}>
            <line className={k ? "grid" : "axis"} x1={L} x2={W - R} y1={yy} y2={yy} />
            <text x={L - 6} y={yy + 4} textAnchor="end">{Math.round(v)}</text>
          </g>
        );
      })}
      {items.map((it, i) => {
        const x0 = L + i * bw + gap / 2, w = bw - gap, top = y(it.n), h = Math.max(0, y(0) - top);
        return (
          <g key={i}>
            {it.n ? <path d={`M${x0},${y(0)} V${top + Math.min(4, h)} q0,-4 4,-4 h${w - 8} q4,0 4,4 V${y(0)} Z`} fill={color} /> : null}
            {it.n ? <text x={x0 + w / 2} y={top - 5} textAnchor="middle" style={{ fill: "var(--text)" }}>{it.n}</text> : null}
            <text x={x0 + w / 2} y={H - 6} textAnchor="middle">{it.label}</text>
            <rect className="hit" x={L + i * bw} y={T} width={bw} height={H - T - B} data-tip-title={it.tipTitle ?? it.label} data-tip={it.tip ?? String(it.n)} />
          </g>
        );
      })}
    </svg>
  );
}

export function HBars({ rows, empty }: { rows: { label: string; value: number; max: number; text: string; tipTitle?: string; tip?: string; href?: string }[]; empty?: string }) {
  if (!rows.length) return <div className="empty-chart">{empty || "No data yet."}</div>;
  return (
    <div className="hbars">
      {rows.map((r, i) => (
        <div className="hb" key={i} data-tip-title={r.tipTitle} data-tip={r.tip || ""}>
          <span className="l">{r.href ? <a href={r.href} style={{ textDecoration: "none" }}>{r.label}</a> : r.label}</span>
          <span className="t"><span style={{ width: (r.max ? Math.min(100, (r.value / r.max) * 100) : 0) + "%" }} /></span>
          <span className="v">{r.text}</span>
        </div>
      ))}
    </div>
  );
}

export function StatusBar({ graded, review, returned }: { graded: number; review: number; returned: number }) {
  const t = graded + review + returned;
  if (!t) return <div className="empty-chart" style={{ minHeight: 90 }}>No submissions yet.</div>;
  const parts: [string, number, string][] = [["Graded", graded, "var(--s1)"], ["Waiting for review", review, "var(--s2)"], ["Changes requested", returned, "var(--s3)"]];
  return (
    <>
      <div className="legend">{parts.map((p) => <span key={p[0]}><i style={{ background: p[2] }} />{p[0]} · {p[1]}</span>)}</div>
      <div className="seg3">
        {parts.filter((p) => p[1]).map((p) => (
          <span key={p[0]} style={{ width: (p[1] / t) * 100 + "%", background: p[2] }} data-tip-title={p[0]} data-tip={`${p[1]} of ${t} (${Math.round((p[1] / t) * 100)}%)`} />
        ))}
      </div>
    </>
  );
}

export type Activity = { at: string; who: string; role: string; text: string; detail: string | null };
export function Feed({ items }: { items: Activity[] }) {
  if (!items.length) return <div className="empty-chart" style={{ minHeight: 100 }}>Nothing has happened yet.</div>;
  return (
    <ul className="feed">
      {items.map((a, i) => (
        <li key={i}>
          <time title={fmtDate(a.at)}>{ago(a.at)}</time>
          <span>
            <b>{a.who}</b> <em>{a.role === "admin" ? "(admin)" : a.role === "mentor" ? "(mentor)" : ""}</em> {a.text} {a.detail ? <em>{a.detail}</em> : null}
          </span>
        </li>
      ))}
    </ul>
  );
}
