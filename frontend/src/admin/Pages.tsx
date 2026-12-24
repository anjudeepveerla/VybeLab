// The admin panel's pages: overview, cohorts, students, mentors, assignments, insights, settings.
import { useEffect, useState, type FormEvent } from "react";
import { api as baseApi, type ApiOptions } from "../lib/api";
import { csvLine, downloadText } from "../lib/format";
import { Arrow, DropZone, Loading, toast } from "../lib/ui";
import { ago, ColumnChart, dialog, Down, Feed, fmtDate, fmtDay, HBars, hrs, LineChart, pc, plural, StatusBar, type Activity } from "./kit";

/* A 401 or 403 sends the admin back to the login screen. */
let onOut: () => void = () => {};
export const setLoggedOut = (f: () => void) => (onOut = f);
export async function api<T = any>(path: string, opts: ApiOptions = {}): Promise<T> {
  try {
    return await baseApi<T>(path, { ...opts, isLogin: true });
  } catch (e: any) {
    if ((e.status === 401 || e.status === 403) && !opts.isLogin) onOut();
    throw e;
  }
}
export const post = <T = any>(path: string, body: unknown = {}) => api<T>(path, { method: "POST", body });

/** Load data for a page, with its loading and error screens. */
function useLoad<T>(path: string | (() => Promise<T>), deps: unknown[] = []) {
  const [d, setD] = useState<T | null>(null);
  const [err, setErr] = useState<Error | null>(null);
  const [n, setN] = useState(0);
  useEffect(() => {
    (typeof path === "string" ? api<T>(path) : path()).then(setD, setErr);
  }, [n, ...deps]); // eslint-disable-line react-hooks/exhaustive-deps
  return { d, err, reload: () => setN((x) => x + 1) };
}

export function Fail({ e }: { e: Error }) {
  return (
    <div className="page">
      <p className="kicker">/ Something went wrong</p>
      <h1 className="h1">Couldn't load this</h1>
      <p className="lead">{e.message}</p>
      <p style={{ marginTop: 22 }}><a className="btn" href="#/overview">Back to overview</a></p>
    </div>
  );
}

type Student = {
  id: number; name: string; username: string | null; email: string | null; cohort: string | null; active: boolean; last_login_at: string | null;
  assigned: number; submitted: number; graded: number; to_review: number; returned: number; average: number | null; grade: string | null;
  completion: number | null; leaves: number; pastes: number; locked: number;
};
type CohortRow = {
  id: number; name: string; code: string; created_at: string; students: number; inactive: number; assigned: number; own_assignments: number;
  submitted: number; graded: number; to_review: number; completion: number | null; average: number | null; locked: number; leaves: number;
};
type Mentor = {
  id: number; name: string; email: string | null; active: boolean; created_at: string; last_login_at: string | null; days_created: number; days_updated: number;
  graded: number; returned: number; graded_7d: number; avg_hours: number | null; unlocks: number; students_added: number; logins: number;
};
type ARow = {
  id: string; day: number; title: string; cohort: string | null; total: number; bonus: number; questions: number; strict: boolean; due_at: string | null;
  publish_at: string | null; state: string; created_by: string | null; created_at: string | null; submitted: number; graded: number; to_review: number;
  average: number | null; students?: number;
};

/* ---------- overview ---------- */

export function Overview() {
  const { d, err } = useLoad<any>("/api/admin/overview");
  if (err) return <Fail e={err} />;
  if (!d) return <Loading text="Loading the overview" />;
  const k = d.kpis;
  const cohorts: CohortRow[] = d.cohorts;
  const mentors: Mentor[] = d.mentors.filter((m: Mentor) => m.active);
  const maxGraded = Math.max(1, ...mentors.map((m) => m.graded));
  return (
    <div className="page">
      <div className="head-row">
        <div>
          <p className="kicker">/ Admin · {new Intl.DateTimeFormat(undefined, { weekday: "long", day: "numeric", month: "long" }).format(new Date())}</p>
          <h1 className="h1">Overview</h1>
        </div>
        <div className="btns" style={{ margin: 0 }}>
          <a className="btn" href="#/cohorts/new">+ New cohort</a>
          <a className="btn main" href="#/insights"><Down /> Download insights</a>
        </div>
      </div>
      {d.first_password ? (
        <div className="banner"><span>You're still using the first admin password. Change it before VybeLab goes online.</span><a className="btn" href="#/settings">Change password</a></div>
      ) : null}
      <div className="kpis">
        <div className="kpi"><b>{k.cohorts}</b><span>Cohorts</span></div>
        <div className="kpi"><b>{k.students}</b><span>Active students</span><small>{k.active_7d} logged in this week</small></div>
        <div className="kpi"><b>{k.mentors}</b><span>Mentors</span></div>
        <div className="kpi"><b>{k.assignments}</b><span>Assignments</span><small>{k.scheduled ? k.scheduled + " scheduled" : "all open"}</small></div>
        <div className="kpi"><b>{k.submissions}</b><span>Submissions</span><small>{k.graded} graded</small></div>
        <div className={"kpi " + (k.to_review ? "hot" : "")}><b>{k.to_review}</b><span>Waiting for review</span></div>
        <div className="kpi"><b>{pc(k.average)}</b><span>Average score</span></div>
        <div className={"kpi " + (k.locked ? "hot" : "")}><b>{k.locked}</b><span>Locked days</span><small>{plural(k.leaves, "page leave")} · {plural(k.pastes, "paste attempt")}</small></div>
      </div>
      <div className="cards">
        <section className="box c8">
          <h3>Submissions and grading <span className="r">last 30 days</span></h3>
          <LineChart series={[{ name: "Handed in", color: "var(--s2)", data: d.daily.submitted }, { name: "Graded", color: "var(--s1)", data: d.daily.graded }]} />
        </section>
        <section className="box c4">
          <h3>Grades given</h3>
          <ColumnChart items={d.grades.map((g: any) => ({ label: g.grade, n: g.n, tipTitle: "Grade " + g.grade, tip: plural(g.n, "submission") }))} empty="No grades yet." />
        </section>
        <section className="box c6">
          <h3>Cohort progress <span className="r">share of open work handed in</span></h3>
          <HBars empty="No cohorts yet. Create one to get started." rows={cohorts.map((c) => ({
            label: c.name, value: c.completion || 0, max: 100, text: pc(c.completion), href: "#/cohorts/" + c.id, tipTitle: c.name,
            tip: `${plural(c.students, "student")} · ${c.assigned} open\n${c.submitted} handed in · ${c.graded} graded\nAverage ${pc(c.average)}`,
          }))} />
        </section>
        <section className="box c6">
          <h3>Mentor grading <span className="r">submissions graded</span></h3>
          <HBars empty="No mentors yet." rows={mentors.map((m) => ({
            label: m.name, value: m.graded, max: maxGraded, text: String(m.graded), href: "#/mentors/" + m.id, tipTitle: m.name,
            tip: `${m.graded} graded · ${m.returned} sent back\n${m.days_created} days uploaded\nAvg time to grade: ${hrs(m.avg_hours)}`,
          }))} />
        </section>
        <section className="box c12"><h3>Where submissions stand</h3><StatusBar graded={k.graded} review={k.to_review} returned={k.returned} /></section>
        <section className="box c4">
          <h3>Top students <span className="r"><a href="#/students">All</a></span></h3>
          {d.top.length ? (
            <ul className="mini">{d.top.map((s: Student, i: number) => <li key={s.id}><span>{i + 1}. {s.name} <span className="pct">{s.cohort || ""}</span></span><b>{pc(s.average)}</b></li>)}</ul>
          ) : <div className="empty-chart" style={{ minHeight: 100 }}>No graded work yet.</div>}
        </section>
        <section className="box c4">
          <h3>Needs attention</h3>
          {d.attention.length ? (
            <ul className="mini">
              {d.attention.map((s: Student) => (
                <li key={s.id}><span>{s.name} <span className="pct">{s.cohort || ""}</span></span><span className={s.locked ? "w" : "pct"}>{s.locked ? plural(s.locked, "locked day") : pc(s.completion) + " done"}</span></li>
              ))}
            </ul>
          ) : <div className="empty-chart" style={{ minHeight: 100 }}>Everyone is on track.</div>}
        </section>
        <section className="box c4"><h3>Recent activity <span className="r"><a href="#/insights">Full log</a></span></h3><Feed items={d.activity.slice(0, 8)} /></section>
      </div>
    </div>
  );
}

/* ---------- cohorts ---------- */

export function newCohort() {
  dialog({
    title: "New cohort",
    ok: "Create cohort",
    body: (
      <>
        <p>Give it a name, like Cohort 4. You can rename it later.</p>
        <label className="field"><span>Name</span><input className="input" name="name" maxLength={40} required placeholder="Cohort 4" /></label>
        <label className="field"><span>Short code (optional)</span><input className="input" name="code" maxLength={8} placeholder="Made from the name, e.g. C4" /></label>
        <p className="small" style={{ marginTop: 10 }}>The code starts each new username VybeLab makes up, like C4-001.</p>
      </>
    ),
    onOk: async (f) => {
      const c = await post("/api/admin/cohorts", { name: f.name, code: f.code });
      toast(c.name + " created.");
      location.hash = "#/cohorts/" + c.id;
    },
  });
}

export function Cohorts({ openNew }: { openNew?: boolean }) {
  const { d, err } = useLoad<{ cohorts: CohortRow[] }>("/api/admin/cohorts");
  useEffect(() => {
    if (openNew) newCohort();
  }, [openNew]);
  if (err) return <Fail e={err} />;
  if (!d) return <Loading text="Loading cohorts" />;
  return (
    <div className="page">
      <div className="head-row">
        <div><p className="kicker">/ Admin</p><h1 className="h1">Cohorts</h1><p className="lead">Each cohort is a class. Open one to upload its students from a CSV, add or remove students, rename it or delete it.</p></div>
        <button className="btn main" onClick={newCohort}>+ New cohort</button>
      </div>
      <div className="coh-list">
        {d.cohorts.map((c) => (
          <a className="coh" href={`#/cohorts/${c.id}`} key={c.id}>
            <div className="t"><h2>{c.name}</h2><code>{c.code}</code></div>
            <div className="nums"><div><b>{c.students}</b><span>Students</span></div><div><b>{c.assigned}</b><span>Open days</span></div><div><b>{pc(c.average)}</b><span>Average</span></div></div>
            <div className="bar" data-tip-title={c.name} data-tip={`${c.submitted} of ${c.assigned * c.students} handed in`}><span className="g" style={{ width: (c.completion || 0) + "%" }} /></div>
            <p>{pc(c.completion)} of open work handed in · {c.to_review} waiting for review{c.locked ? <> · <span className="w">{c.locked} locked</span></> : null}</p>
          </a>
        ))}
        <button className="coh new" type="button" onClick={newCohort}><span><b>+</b>New cohort</span></button>
      </div>
    </div>
  );
}

type ImportResult = { cohort: string; created: { line: number; name: string; email: string; username: string; password: string; made_password: boolean }[]; problems: { line: number; name: string; error: string }[] };
let lastImport: { cohortId: number; r: ImportResult } | null = null;

function parseCsvRows(text: string): string[][] {
  // only for the preview; the server reads the file again
  const rows: string[][] = [];
  let row: string[] = [], cell = "", q = false;
  text = text.replace(/^﻿/, "");
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (q) {
      if (ch === '"') {
        if (text[i + 1] === '"') { cell += '"'; i++; } else q = false;
      } else cell += ch;
    } else if (ch === '"') q = true;
    else if (ch === ",") { row.push(cell); cell = ""; }
    else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && text[i + 1] === "\n") i++;
      row.push(cell); rows.push(row); row = []; cell = "";
    } else cell += ch;
  }
  if (cell || row.length) { row.push(cell); rows.push(row); }
  return rows.filter((r) => r.some((c) => c.trim()));
}

function CredCard({ list }: { list: { name: string; cohort?: string | null; username: string; password: string }[] }) {
  return (
    <div className="idcard" role="status">
      {list.map((s, i) => (
        <div key={i}>
          <p className="kicker" style={{ margin: 0 }}>{s.name}{s.cohort ? " · " + s.cohort : ""}</p>
          <div className="id"><span className="small">Username</span> <code>{s.username}</code></div>
          <div className="id"><span className="small">Password</span> <code>{s.password}</code></div>
        </div>
      ))}
      <p>Give these to the student. The password isn't shown again; you can always set a new one.</p>
    </div>
  );
}

export function CohortPage({ id }: { id: number }) {
  const { d, err, reload } = useLoad<{ cohort: CohortRow; students: Student[]; assignments: ARow[]; cohorts: string[] }>("/api/admin/cohorts/" + id, [id]);
  const [preview, setPreview] = useState<{ fname: string; text: string; rows: string[][] } | null>(null);
  const [importing, setImporting] = useState(false);
  const [result, setResult] = useState<ImportResult | null>(lastImport && lastImport.cohortId === id ? lastImport.r : null);
  const [added, setAdded] = useState<any>(null);
  const [form, setForm] = useState({ name: "", email: "", username: "", password: "" });
  const [addErr, setAddErr] = useState("");
  useEffect(() => {
    if (d) document.title = "VybeLab | " + d.cohort.name;
  }, [d]);
  if (err) return <Fail e={err} />;
  if (!d) return <Loading text="Loading the cohort" />;
  const c = d.cohort;

  const rename = () =>
    dialog({
      title: "Rename cohort",
      ok: "Rename",
      body: (
        <>
          <label className="field"><span>New name</span><input className="input" name="name" maxLength={40} defaultValue={c.name} required /></label>
          <p className="small" style={{ marginTop: 10 }}>Students keep their usernames and passwords.</p>
        </>
      ),
      onOk: async (f) => {
        await post(`/api/admin/cohorts/${id}/rename`, { name: f.name });
        toast("Renamed.");
        reload();
      },
    });
  const del = () =>
    dialog({
      title: "Delete " + c.name + "?",
      ok: "Delete for good",
      tone: "bad",
      body: (
        <>
          <p>Everything in this cohort goes: students, their submissions and grades, and its own assignments. Type <b>{c.name}</b> to confirm.</p>
          <label className="field"><span>Cohort name</span><input className="input" name="confirm" autoComplete="off" required /></label>
        </>
      ),
      onOk: async (f) => {
        const r = await post(`/api/admin/cohorts/${id}/delete`, { confirm: f.confirm });
        toast(`Deleted. ${plural(r.students, "student")} removed. Backup saved.`);
        location.hash = "#/cohorts";
      },
    });
  const add = async (e: FormEvent) => {
    e.preventDefault();
    setAddErr("");
    try {
      const r = await post(`/api/admin/cohorts/${id}/students`, form);
      toast(r.name + " added.");
      setAdded(r);
      setForm({ name: "", email: "", username: "", password: "" });
      reload();
    } catch (e2) {
      setAddErr((e2 as Error).message);
    }
  };
  const take = async (file: File) => {
    if (!/\.(csv|txt)$/i.test(file.name)) return toast("Choose a .csv file. In Excel or Google Sheets use File → Save as / Download → CSV.");
    const text = await file.text();
    setPreview({ fname: file.name, text, rows: parseCsvRows(text) });
    setResult(null);
  };
  const doImport = async () => {
    if (!preview) return;
    setImporting(true);
    try {
      const r = await post<ImportResult>(`/api/admin/cohorts/${id}/import`, { csv: preview.text });
      lastImport = { cohortId: id, r };
      toast(`${plural(r.created.length, "account")} created${r.problems.length ? `, ${r.problems.length} skipped` : ""}.`);
      setPreview(null);
      setResult(r);
      reload();
      requestAnimationFrame(() => document.getElementById("imp")?.scrollIntoView({ behavior: "smooth", block: "start" }));
    } catch (e) {
      toast((e as Error).message);
    }
    setImporting(false);
  };

  let imp = null;
  if (preview) {
    const rows = preview.rows;
    if (!rows.length) imp = <p className="err">That file is empty.</p>;
    else {
      const hasHead = /name/i.test(rows[0].join(","));
      const body = hasHead ? rows.slice(1) : rows;
      imp = (
        <div className="result">
          <p className="small" style={{ fontSize: 13 }}>
            <b>{preview.fname}</b> · {plural(body.length, "student")} found{hasHead ? " (header row skipped)" : ""}. Check the first rows, then import into <b>{c.name}</b>.
          </p>
          <div className="tbl-wrap">
            <table className="tbl" style={{ minWidth: 0 }}>
              <thead><tr>{(hasHead ? rows[0] : ["name", "email", "username", "password"]).slice(0, 4).map((h, i) => <th key={i}>{h}</th>)}</tr></thead>
              <tbody>
                {body.slice(0, 6).map((r, i) => (
                  <tr key={i}>{[0, 1, 2, 3].map((j) => <td key={j}>{j === 3 && r[j] ? "•".repeat(Math.min(10, r[j].length)) : r[j] || ""}</td>)}</tr>
                ))}
              </tbody>
            </table>
          </div>
          {body.length > 6 ? <p className="small" style={{ marginTop: 6 }}>…and {body.length - 6} more.</p> : null}
          <div className="btns">
            <button className="btn main" disabled={importing} onClick={doImport}>{importing ? <><span className="spin" /> Creating accounts</> : `Import ${plural(body.length, "student")}`}</button>
            <button className="btn" onClick={() => setPreview(null)}>Cancel</button>
          </div>
        </div>
      );
    }
  } else if (result) {
    const r = result;
    imp = (
      <div className="result">
        <div className="notice" style={{ marginBottom: 12 }}>
          <b>{plural(r.created.length, "account")} created in {r.cohort}.</b>{r.problems.length ? ` ${plural(r.problems.length, "row")} skipped, listed below.` : ""} Download the logins now: made-up passwords are only shown here.
        </div>
        {r.created.length ? (
          <>
            <div className="tbl-wrap">
              <table className="tbl" style={{ minWidth: 0 }}>
                <thead><tr><th>Line</th><th>Name</th><th>Username</th><th>Password</th></tr></thead>
                <tbody>
                  {r.created.map((s) => (
                    <tr key={s.line}><td>{s.line}</td><td>{s.name}</td><td>{s.username}</td><td className="pwcell">{s.made_password ? s.password : <span className="pct">as in your file</span>}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="btns">
              <button className="btn main" onClick={() => downloadText(`vybelab-logins-${r.cohort.replace(/[^A-Za-z0-9]+/g, "-").toLowerCase()}.csv`,
                "name,email,username,password,cohort\n" + r.created.map((s) => csvLine([s.name, s.email || "", s.username, s.password, r.cohort])).join("\n") + "\n")}>
                <Down /> Download logins CSV
              </button>
              <button className="btn" onClick={() => { lastImport = null; setResult(null); }}>Done</button>
            </div>
          </>
        ) : null}
        {r.problems.length ? (
          <>
            <h3 style={{ marginTop: 18 }}>Skipped rows</h3>
            <ul className="mini">{r.problems.map((p) => <li key={p.line}><span>Line {p.line}{p.name ? " · " + p.name : ""}</span><span className="w">{p.error}</span></li>)}</ul>
          </>
        ) : null}
      </div>
    );
  }

  return (
    <div className="page">
      <a className="crumb" href="#/cohorts">&larr; All cohorts</a>
      <div className="head-row" style={{ marginTop: 14 }}>
        <div><p className="kicker">/ Cohort · {c.code} · created {fmtDay(c.created_at)}</p><h1 className="h1">{c.name}</h1></div>
        <div className="btns" style={{ margin: 0 }}>
          <button className="btn" onClick={rename}>Rename</button>
          <a className="btn" href={`/api/admin/export/students.csv?cohort=${encodeURIComponent(c.name)}`}><Down /> Students CSV</a>
        </div>
      </div>
      <div className="kpis">
        <div className="kpi"><b>{c.students}</b><span>Active students</span>{c.inactive ? <small>{c.inactive} deactivated</small> : null}</div>
        <div className="kpi"><b>{c.assigned}</b><span>Open assignments</span><small>{c.own_assignments} only for this cohort</small></div>
        <div className="kpi"><b>{pc(c.completion)}</b><span>Handed in</span></div>
        <div className="kpi"><b>{pc(c.average)}</b><span>Average score</span></div>
        <div className={"kpi " + (c.to_review ? "hot" : "")}><b>{c.to_review}</b><span>Waiting for review</span></div>
        <div className={"kpi " + (c.locked ? "hot" : "")}><b>{c.locked}</b><span>Locked days</span></div>
      </div>
      <div className="cards">
        <section className="box c7">
          <h3>Upload students from a CSV</h3>
          <DropZone accept=".csv,text/csv" onFile={take} id="drop">
            <b>Drop a .csv file here</b>
            <p>or click to choose · Excel and Google Sheets can save as CSV</p>
          </DropZone>
          <p className="small" style={{ marginTop: 12 }}>Columns: <b>name, email, username, password</b>. A header row is optional. Leave username or password empty and VybeLab makes one up. Email is optional.</p>
          <pre className="sample">{"name,email,username,password\nPriya Shah,priya@example.com,priya.shah,Welcome@123\nArjun Rao,,arjun.rao,"}</pre>
          <p className="small" style={{ marginTop: 8 }}>
            <a href="#" onClick={(e) => { e.preventDefault(); downloadText("vybelab-students-template.csv", "name,email,username,password\n"); }}>Download a blank template</a>
          </p>
          <div id="imp">{imp}</div>
        </section>
        <section className="box c5">
          <h3>Add one student</h3>
          <form id="addF" onSubmit={add} noValidate>
            <label className="field"><span>Name</span><input className="input" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
            <label className="field"><span>Email (optional)</span><input className="input" type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></label>
            <div className="formgrid">
              <label className="field"><span>Username</span><input className="input" placeholder="Made up if empty" spellCheck={false} autoCapitalize="off" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} /></label>
              <label className="field"><span>Password</span><input className="input" placeholder="Made up if empty" spellCheck={false} autoCapitalize="off" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></label>
            </div>
            {addErr ? <p className="err" role="alert">{addErr}</p> : null}
            <button className="btn main" style={{ marginTop: 18, width: "100%" }}>Add student</button>
          </form>
          <div id="added">{added ? <CredCard list={[added]} /> : null}</div>
        </section>
        <section className="box c12"><h3>Students <span className="r">{d.students.length} in total</span></h3><StudentTable list={d.students} cohorts={d.cohorts} reload={reload} showCohort={false} /></section>
        <section className="box c12"><h3>Assignments this cohort sees</h3><AssignTable list={d.assignments} compact /></section>
        <section className="box c12 danger-zone">
          <h3>Delete cohort</h3>
          <p className="small" style={{ fontSize: 13 }}>
            This removes the cohort, its {plural(c.students + c.inactive, "student")} with all their work, and the {plural(c.own_assignments, "assignment")} made only for it. VybeLab saves a backup copy first.
          </p>
          <div className="btns"><button className="btn bad" onClick={del}>Delete {c.name}</button></div>
        </section>
      </div>
    </div>
  );
}

/* ---------- students ---------- */

function StudentTable({ list, cohorts, reload, showCohort }: { list: Student[]; cohorts: string[]; reload: () => void; showCohort: boolean }) {
  if (!list.length) return <div className="empty">No students here yet. Upload a CSV or add one.</div>;
  const act = (s: Student, a: string) => {
    const url = `/api/admin/students/${s.id}/`;
    if (a === "password")
      dialog({
        title: "New password for " + s.name,
        ok: "Set password",
        body: (
          <>
            <p>Their old password stops working and they're logged out.</p>
            <label className="field"><span>New password</span><input className="input" name="pw" placeholder="Leave empty to make one up" spellCheck={false} autoCapitalize="off" /></label>
          </>
        ),
        onOk: async (f) => {
          const r = await post(url + "password", { password: f.pw });
          setTimeout(() => dialog({ title: "New login for " + s.name, body: <CredCard list={[{ ...r, cohort: s.cohort }]} />, cancel: "", ok: "Done" }));
        },
      });
    if (a === "move")
      dialog({
        title: "Move " + s.name,
        ok: "Move",
        body: (
          <>
            <label className="field"><span>To cohort</span><select className="input" name="c" defaultValue={s.cohort || ""}>{cohorts.map((c) => <option key={c}>{c}</option>)}</select></label>
            <p className="small" style={{ marginTop: 10 }}>Their work and login stay the same.</p>
          </>
        ),
        onOk: async (f) => {
          await post(url + "move", { cohort: f.c });
          toast(s.name + " moved to " + f.c + ".");
          reload();
        },
      });
    if (a === "active")
      post(url + "active", { active: !s.active }).then(
        () => { toast(s.name + (s.active ? " deactivated. They can't log in." : " can log in again.")); reload(); },
        (e) => toast(e.message),
      );
    if (a === "delete")
      dialog({
        title: "Remove " + s.name + "?",
        ok: "Remove for good",
        tone: "bad",
        body: (
          <>
            <p>This deletes the account and everything they handed in. To keep their work, deactivate them instead. Type their username <b>{s.username}</b> to confirm.</p>
            <label className="field"><span>Username</span><input className="input" name="c" autoComplete="off" /></label>
          </>
        ),
        onOk: async (f) => {
          await post(url + "delete", { confirm: f.c });
          toast(s.name + " removed.");
          reload();
        },
      });
  };
  return (
    <div className="tbl-wrap" style={{ marginTop: 0 }}>
      <table className="tbl">
        <thead><tr><th>Student</th>{showCohort ? <th>Cohort</th> : null}<th className="num">Handed in</th><th className="num">Average</th><th className="num">Integrity</th><th>Last login</th><th className="num">Actions</th></tr></thead>
        <tbody>
          {list.map((s) => (
            <tr key={s.id} className={s.active ? "" : "off"}>
              <td className="nm"><b>{s.name}</b><span>{s.username || ""}{s.email ? " · " + s.email : ""}{s.active ? "" : " · deactivated"}</span></td>
              {showCohort ? <td>{s.cohort || "—"}</td> : null}
              <td className="num" data-tip-title={s.name} data-tip={`${s.submitted} of ${s.assigned} handed in\n${s.graded} graded · ${s.to_review} waiting · ${s.returned} sent back`}>{s.submitted}/{s.assigned}</td>
              <td className="num">{s.average == null ? "—" : <><span className="gl">{s.grade}</span> {s.average}%</>}</td>
              <td className={"num " + (s.locked ? "w" : "")} data-tip={`${s.leaves} page leaves · ${s.pastes} paste tries · ${s.locked} locked days`}>{s.locked ? plural(s.locked, "lock") : s.leaves + " / " + s.pastes}</td>
              <td>{ago(s.last_login_at)}</td>
              <td>
                <div className="acts">
                  <button className="btn" onClick={() => act(s, "password")}>Password</button>
                  <button className="btn" onClick={() => act(s, "move")}>Move</button>
                  <button className="btn" onClick={() => act(s, "active")}>{s.active ? "Deactivate" : "Reactivate"}</button>
                  <button className="btn bad" onClick={() => act(s, "delete")}>Remove</button>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const stuFilt = { cohort: "", q: "", show: "active" };

export function Students() {
  const { d, err, reload } = useLoad<{ students: Student[]; cohorts: string[] }>("/api/admin/students");
  const [f, setF] = useState(stuFilt);
  const set = (p: Partial<typeof stuFilt>) => {
    Object.assign(stuFilt, p);
    setF({ ...stuFilt });
  };
  if (err) return <Fail e={err} />;
  if (!d) return <Loading text="Loading students" />;
  const q = f.q.toLowerCase();
  const list = d.students.filter(
    (s) => (!f.cohort || s.cohort === f.cohort) && (f.show === "all" || (f.show === "active") === s.active) && (!q || [s.name, s.username, s.email].some((v) => (v || "").toLowerCase().includes(q))),
  );
  return (
    <div className="page">
      <div className="head-row">
        <div><p className="kicker">/ Admin</p><h1 className="h1">Students</h1><p className="lead">Everyone in every cohort. To add students, open their cohort.</p></div>
        <a className="btn" href={"/api/admin/export/students.csv" + (f.cohort ? "?cohort=" + encodeURIComponent(f.cohort) : "")}><Down /> Download CSV</a>
      </div>
      <div className="filters">
        <select className="input" value={f.cohort} onChange={(e) => set({ cohort: e.target.value })}>
          <option value="">All cohorts</option>
          {d.cohorts.map((c) => <option key={c}>{c}</option>)}
        </select>
        <div className="seg" role="group" aria-label="Show">
          {[["active", "Active"], ["off", "Deactivated"], ["all", "All"]].map(([v, l]) => <button key={v} type="button" aria-pressed={f.show === v} onClick={() => set({ show: v })}>{l}</button>)}
        </div>
        <input className="input search" type="search" placeholder="Search name, username or email" value={f.q} onChange={(e) => set({ q: e.target.value })} />
      </div>
      <div style={{ marginTop: 16 }}><StudentTable list={list} cohorts={d.cohorts} reload={reload} showCohort /></div>
    </div>
  );
}

/* ---------- mentors ---------- */

function MentorCard({ r }: { r: { name: string; email: string; password: string } }) {
  return (
    <div className="idcard">
      <p className="kicker" style={{ margin: 0 }}>{r.name}</p>
      <div className="id"><span className="small">Email</span> <code style={{ fontSize: 15 }}>{r.email}</code></div>
      <div className="id"><span className="small">Login ID</span> <code>{r.password}</code></div>
      <p>Give these to the mentor. The login ID isn't shown again.</p>
    </div>
  );
}

export function Mentors() {
  const { d, err, reload } = useLoad<{ mentors: Mentor[] }>("/api/admin/mentors");
  if (err) return <Fail e={err} />;
  if (!d) return <Loading text="Loading mentors" />;
  const act = d.mentors.filter((m) => m.active);
  const sum = (k: keyof Mentor) => act.reduce((a, m) => a + ((m[k] as number) || 0), 0);
  const newId = (m: Mentor) =>
    dialog({
      title: "New login ID for " + m.name + "?",
      ok: "Make new login ID",
      body: <p>Their current login ID stops working and they're logged out.</p>,
      onOk: async () => {
        const r = await post(`/api/admin/mentors/${m.id}/password`);
        setTimeout(() => dialog({ title: "New login for " + m.name, cancel: "", ok: "Done", body: <MentorCard r={r} /> }));
      },
    });
  const toggle = (m: Mentor) =>
    post(`/api/admin/mentors/${m.id}/active`, { active: !m.active }).then(
      () => { toast(m.name + (m.active ? " deactivated." : " reactivated.")); reload(); },
      (e) => toast(e.message),
    );
  const add = () =>
    dialog({
      title: "Add a mentor",
      ok: "Add mentor",
      body: (
        <>
          <p>Mentors log in at /mentor with their email and a login ID that VybeLab makes.</p>
          <label className="field"><span>Name</span><input className="input" name="name" required /></label>
          <label className="field"><span>Email</span><input className="input" name="email" type="email" required /></label>
        </>
      ),
      onOk: async (f) => {
        const r = await post("/api/admin/mentors", { name: f.name, email: f.email });
        reload();
        setTimeout(() => dialog({ title: "Mentor added", cancel: "", ok: "Done", body: <MentorCard r={r} /> }));
      },
    });
  return (
    <div className="page">
      <div className="head-row">
        <div><p className="kicker">/ Admin</p><h1 className="h1">Mentors</h1><p className="lead">What every mentor has uploaded and graded, and how fast.</p></div>
        <div className="btns" style={{ margin: 0 }}>
          <a className="btn" href="/api/admin/export/mentors.csv"><Down /> Download CSV</a>
          <button className="btn main" onClick={add}>+ Add mentor</button>
        </div>
      </div>
      <div className="kpis">
        <div className="kpi"><b>{act.length}</b><span>Active mentors</span></div>
        <div className="kpi"><b>{sum("days_created")}</b><span>Days uploaded</span></div>
        <div className="kpi"><b>{sum("graded")}</b><span>Graded</span></div>
        <div className="kpi"><b>{sum("returned")}</b><span>Sent back</span></div>
        <div className="kpi"><b>{sum("graded_7d")}</b><span>Graded this week</span></div>
      </div>
      <div className="tbl-wrap" style={{ marginTop: 18 }}>
        <table className="tbl">
          <thead><tr><th>Mentor</th><th className="num">Days uploaded</th><th className="num">Graded</th><th className="num">Sent back</th><th className="num">This week</th><th className="num">Avg to grade</th><th className="num">Unlocks</th><th>Last login</th><th className="num">Actions</th></tr></thead>
          <tbody>
            {d.mentors.map((m) => (
              <tr key={m.id} className={"link " + (m.active ? "" : "off")} onClick={(e) => { if (!(e.target as HTMLElement).closest("button")) location.hash = "#/mentors/" + m.id; }}>
                <td className="nm"><b>{m.name}</b><span>{m.email || ""}{m.active ? "" : " · deactivated"}</span></td>
                <td className="num">{m.days_created}</td><td className="num">{m.graded}</td><td className="num">{m.returned}</td><td className="num">{m.graded_7d}</td>
                <td className="num">{hrs(m.avg_hours)}</td><td className="num">{m.unlocks}</td><td>{ago(m.last_login_at)}</td>
                <td><div className="acts"><button className="btn" onClick={() => newId(m)}>New login ID</button><button className="btn" onClick={() => toggle(m)}>{m.active ? "Deactivate" : "Reactivate"}</button></div></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {d.mentors.length ? null : <div className="empty">No mentors yet.</div>}
    </div>
  );
}

export function MentorPage({ id }: { id: number }) {
  const { d, err } = useLoad<any>("/api/admin/mentors/" + id, [id]);
  if (err) return <Fail e={err} />;
  if (!d) return <Loading text="Loading the mentor" />;
  const m: Mentor = d.mentor;
  const maxN = Math.max(1, ...d.per_assignment.map((a: any) => a.n));
  return (
    <div className="page">
      <a className="crumb" href="#/mentors">&larr; All mentors</a>
      <div className="head-row" style={{ marginTop: 14 }}>
        <div><p className="kicker">/ Mentor · added {fmtDay(m.created_at)} · last login {ago(m.last_login_at)}</p><h1 className="h1">{m.name}</h1><p className="lead">{m.email || ""}{m.active ? "" : " · deactivated"}</p></div>
      </div>
      <div className="kpis">
        <div className="kpi"><b>{m.days_created}</b><span>Days uploaded</span><small>{m.days_updated} edits</small></div>
        <div className="kpi"><b>{m.graded}</b><span>Graded</span><small>{m.graded_7d} this week</small></div>
        <div className="kpi"><b>{m.returned}</b><span>Sent back</span></div>
        <div className="kpi"><b>{hrs(m.avg_hours)}</b><span>Avg time to grade</span><small>from hand-in to grade</small></div>
        <div className="kpi"><b>{m.unlocks}</b><span>Days unlocked</span></div>
        <div className="kpi"><b>{m.logins}</b><span>Logins</span></div>
      </div>
      <div className="cards">
        <section className="box c7"><h3>Graded per day <span className="r">last 30 days</span></h3><LineChart series={[{ name: "Graded", color: "var(--s1)", data: d.daily }]} /></section>
        <section className="box c5">
          <h3>Graded per assignment</h3>
          <HBars empty="Hasn't graded anything yet." rows={d.per_assignment.map((a: any) => ({
            label: "Day " + a.day + " · " + a.title, value: a.n, max: maxN, text: String(a.n), tipTitle: `Day ${a.day}: ${a.title}`,
            tip: `${a.n} reviewed · average ${a.avg == null ? "—" : Math.round(a.avg) + "%"}`,
          }))} />
        </section>
        <section className="box c6">
          <h3>Days uploaded</h3>
          {d.created.length ? (
            <ul className="mini">{d.created.map((a: any) => <li key={a.id}><span>Day {a.day} · {a.title} <span className="pct">{a.cohort || "all cohorts"}</span></span><span className="pct">{fmtDay(a.created_at)}</span></li>)}</ul>
          ) : <div className="empty-chart" style={{ minHeight: 100 }}>No days uploaded yet.</div>}
        </section>
        <section className="box c6"><h3>Activity</h3><Feed items={d.activity.slice(0, 30)} /></section>
      </div>
    </div>
  );
}

/* ---------- assignments ---------- */

function AssignTable({ list, compact }: { list: ARow[]; compact: boolean }) {
  if (!list.length) return <div className="empty">No assignments yet. Mentors add them in the mentor dashboard.</div>;
  const state = (a: ARow) =>
    a.state === "open" ? <span className="tag">Open</span> : a.state === "scheduled" ? <span className="tag warn" data-tip={`Opens ${fmtDate(a.publish_at)}`}>Scheduled</span> : <span className="tag">Draft</span>;
  return (
    <div className="tbl-wrap" style={{ marginTop: 0 }}>
      <table className="tbl">
        <thead><tr><th>Day</th><th>Title</th>{compact ? null : <th>Cohort</th>}<th>Status</th><th className="num">Handed in</th><th className="num">Graded</th><th className="num">Waiting</th><th className="num">Average</th>{compact ? null : <th>Uploaded by</th>}<th>Due</th></tr></thead>
        <tbody>
          {list.map((a) => (
            <tr key={a.id}>
              <td><b>{a.day}</b></td>
              <td>{a.title}<div className="small">{a.questions} questions · {a.total} marks{a.bonus ? ` +${a.bonus} bonus` : ""}{a.strict ? " · strict" : ""}</div></td>
              {compact ? null : <td>{a.cohort || "All cohorts"}</td>}
              <td>{state(a)}</td>
              <td className="num">{a.submitted}{a.students ? "/" + a.students : ""}</td>
              <td className="num">{a.graded}</td>
              <td className={"num " + (a.to_review ? "gl" : "")}>{a.to_review}</td>
              <td className="num">{pc(a.average)}</td>
              {compact ? null : <td>{a.created_by || "—"}<div className="small">{fmtDay(a.created_at)}</div></td>}
              <td>{fmtDate(a.due_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Assignments() {
  const { d, err } = useLoad<{ assignments: ARow[]; cohorts: string[] }>("/api/admin/assignments");
  const [cf, setCf] = useState("");
  if (err) return <Fail e={err} />;
  if (!d) return <Loading text="Loading assignments" />;
  return (
    <div className="page">
      <div className="head-row">
        <div><p className="kicker">/ Admin</p><h1 className="h1">Assignments</h1><p className="lead">Every day's worksheet, who uploaded it and how each one is going. To add or change one, open the mentor tools.</p></div>
        <div className="btns" style={{ margin: 0 }}>
          <a className="btn" href="/api/admin/export/assignments.csv"><Down /> Download CSV</a>
          <a className="btn main" href="/mentor#/assignments" target="_blank" rel="noopener">Open mentor tools <Arrow /></a>
        </div>
      </div>
      <div className="filters">
        <select className="input" value={cf} onChange={(e) => setCf(e.target.value)}>
          <option value="">All cohorts</option>
          {d.cohorts.map((c) => <option key={c}>{c}</option>)}
        </select>
      </div>
      <div style={{ marginTop: 16 }}><AssignTable list={d.assignments.filter((a) => !cf || a.cohort == null || a.cohort === cf)} compact={false} /></div>
    </div>
  );
}

/* ---------- insights ---------- */

const LINKS: [string, string, string][] = [
  ["students", "Students", "Every student: progress, average, grade, integrity, last login"],
  ["cohorts", "Cohorts", "Each cohort's size, completion, average and locked days"],
  ["mentors", "Mentors", "Days uploaded, graded, sent back, time to grade, logins"],
  ["assignments", "Assignments", "Each day: status, hand-ins, grading, average, who uploaded it"],
  ["activity", "Activity log", "Everything admins and mentors did, with times"],
];

export function Insights() {
  const { d, err } = useLoad<[{ activity: Activity[] }, { cohorts: CohortRow[] }]>(() => Promise.all([api("/api/admin/activity"), api("/api/admin/cohorts")]));
  const [c, setC] = useState("");
  if (err) return <Fail e={err} />;
  if (!d) return <Loading text="Loading insights" />;
  const [act, coh] = d;
  return (
    <div className="page">
      <p className="kicker">/ Admin</p>
      <h1 className="h1">Insights</h1>
      <p className="lead">Download any report as a CSV that opens in Excel or Google Sheets.</p>
      <div className="filters">
        <span className="small">Cohort</span>
        <select className="input" value={c} onChange={(e) => setC(e.target.value)}>
          <option value="">All cohorts</option>
          {coh.cohorts.map((x) => <option key={x.id}>{x.name}</option>)}
        </select>
      </div>
      <section className="box" style={{ marginTop: 16 }}>
        <h3>Downloads</h3>
        <div className="dl">
          {LINKS.map(([k, t, s]) => {
            const scoped = c && ["students", "assignments"].includes(k);
            return (
              <a key={k} href={`/api/admin/export/${k}.csv${scoped ? "?cohort=" + encodeURIComponent(c) : ""}`}>
                <Down /> <b style={{ display: "inline" }}>{t}</b>
                <span style={{ display: "block", marginTop: 6 }}>{s}{scoped ? ` · ${c} only` : ""}</span>
              </a>
            );
          })}
        </div>
      </section>
      <section className="box" style={{ marginTop: 14 }}><h3>Activity log <span className="r">latest {act.activity.length}</span></h3><Feed items={act.activity} /></section>
    </div>
  );
}

/* ---------- settings ---------- */

export function Settings() {
  const [f, setF] = useState({ cur: "", nw: "", nw2: "" });
  const [err, setErr] = useState("");
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setErr("");
    if (f.nw !== f.nw2) return setErr("The two new passwords don't match.");
    try {
      await post("/api/admin/password", { current: f.cur, new: f.nw });
      setF({ cur: "", nw: "", nw2: "" });
      toast("Password changed.");
    } catch (e2) {
      setErr((e2 as Error).message);
    }
  };
  return (
    <div className="page" style={{ maxWidth: 640 }}>
      <p className="kicker">/ Admin</p>
      <h1 className="h1">Settings</h1>
      <form className="box" style={{ marginTop: 26 }} onSubmit={submit} noValidate>
        <h3>Change the admin password</h3>
        <label className="field"><span>Current password</span><input className="input" type="password" autoComplete="current-password" required value={f.cur} onChange={(e) => setF({ ...f, cur: e.target.value })} /></label>
        <label className="field"><span>New password (8 characters or more)</span><input className="input" type="password" autoComplete="new-password" required minLength={8} value={f.nw} onChange={(e) => setF({ ...f, nw: e.target.value })} /></label>
        <label className="field"><span>New password again</span><input className="input" type="password" autoComplete="new-password" required value={f.nw2} onChange={(e) => setF({ ...f, nw2: e.target.value })} /></label>
        {err ? <p className="err" role="alert">{err}</p> : null}
        <button className="btn main" style={{ marginTop: 18 }}>Change password</button>
      </form>
    </div>
  );
}
