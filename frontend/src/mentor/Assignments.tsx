// The leaderboard, the list of assignments, and the assignment editor (with "fill from the day's sheet").
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { fileToBase64, pad2 } from "../lib/format";
import { Arrow, DropZone, Loading, toast, useStore } from "../lib/ui";
import { api, cohortsStore, cohortStore, cq, Fail, fmtDate, move, n2, post } from "./shared";

/* ---------- leaderboard ---------- */

type Row = { user_id: number; rank: number; name: string; batch: string | null; graded: number; of: number; earned: number; possible: number; score: number; grade: string; move: number | null };
let lbPeriod: "all" | "week" = "all";

export function Leaderboard() {
  const cohort = useStore(cohortStore);
  const [period, setPeriod] = useState(lbPeriod);
  const [d, setD] = useState<{ rows: Row[] } | null>(null);
  const [err, setErr] = useState<Error | null>(null);
  useEffect(() => {
    document.title = "VybeLab | Leaderboard";
    lbPeriod = period;
    setD(null);
    api<{ rows: Row[] }>(`/api/mentor/leaderboard?period=${period}&batch=${encodeURIComponent(cohort)}`).then(setD, setErr);
  }, [period, cohort]);
  if (err) return <Fail e={err} />;
  if (!d) return <Loading text="Ranking students" />;
  return (
    <div className="page">
      <div className="head-row">
        <div><p className="kicker">/ Leaderboard · {cohort || "All cohorts"}</p><h1 className="h1">{period === "week" ? "This week" : "All time"}</h1></div>
        <a className="btn" href={`/api/mentor/grades.csv${cq()}`} download>Export grades (CSV)</a>
      </div>
      <p className="lead">
        Score is marks earned ÷ marks available across the assignments graded {period === "week" ? "this week (since Monday)" : "so far"}. Work not handed in counts as 0. An upload still waiting for your review isn't
        counted until you grade it. Bonus marks can make up lost marks, up to 100%, and break ties.
      </p>
      <div className="filters">
        <div className="seg" role="group" aria-label="Period">
          <button type="button" aria-pressed={period === "week"} onClick={() => setPeriod("week")}>This week</button>
          <button type="button" aria-pressed={period === "all"} onClick={() => setPeriod("all")}>All time</button>
        </div>
      </div>
      <div className="tbl-wrap">
        {d.rows.length ? (
          <table className="tbl">
            <thead><tr><th>Rank</th><th>Student</th><th>Batch</th><th className="num">Graded</th><th className="num">Marks</th><th className="num">Score</th><th className="num">Grade</th><th className="num">Move</th></tr></thead>
            <tbody>
              {d.rows.map((p) => (
                <tr key={p.user_id}>
                  <td><b style={p.rank <= 3 ? { color: "var(--accent)" } : undefined}>{pad2(p.rank)}</b></td>
                  <td><b>{p.name}</b></td>
                  <td>{p.batch || "—"}</td>
                  <td className="num">{p.graded}/{p.of}</td>
                  <td className="num">{p.earned}/{p.possible}</td>
                  <td className="num">{p.score}%</td>
                  <td className="num"><span className="gl">{p.grade}</span></td>
                  <td className="num"><span className={"mv " + ((p.move || 0) > 0 ? "up" : "")}>{move(p.move)}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="empty">{period === "week" ? "Nothing graded this week yet." : "Nothing graded yet. Grades show up here as soon as you save them."}</p>
        )}
      </div>
      <p className="small" style={{ marginTop: 14 }}>
        The top 10 also show on the <a href="/#leaderboard">public site</a> as first name and last initial (for example "Asha R."). Emails are never shown there.
      </p>
    </div>
  );
}

/* ---------- assignments ---------- */

type Q = { title: string; marks: number | string; bonus: number | string; text?: string };
type A = {
  id: string; day: number; title: string; subtitle: string | null; total: number; bonus: number; due_at: string | null; worksheet: string | null; worksheet_url: string | null;
  file_prefix: string | null; publish_at: string | null; cohort: string | null; published: boolean; strict?: boolean; submissions: number;
  topics: string[]; instructions: string[]; checklist: string[]; questions: Q[];
};

function PubChip({ a }: { a: A }) {
  if (!a.published) return <span className="chip">Draft</span>;
  if (a.publish_at && new Date(a.publish_at) > new Date()) return <span className="chip ret" title={`Opens ${fmtDate(a.publish_at)}`}><i />Opens {fmtDate(a.publish_at)}</span>;
  return <span className="chip sub"><i />Published</span>;
}

export function Assignments() {
  const cohort = useStore(cohortStore);
  const [list, setList] = useState<A[] | null>(null);
  const [err, setErr] = useState<Error | null>(null);
  useEffect(() => {
    document.title = "VybeLab | Assignments";
    api<{ assignments: A[] }>("/api/mentor/assignments").then((d) => setList(d.assignments), setErr);
  }, []);
  if (err) return <Fail e={err} />;
  if (!list) return <Loading text="Loading assignments" />;
  const shown = list.filter((a) => !cohort || !a.cohort || a.cohort === cohort);
  return (
    <div className="page">
      <div className="head-row">
        <div><p className="kicker">/ Assignments · {cohort || "All cohorts"}</p><h1 className="h1">{shown.length} assignment{shown.length === 1 ? "" : "s"}</h1></div>
        <a className="btn main" href="#/assignments/new">New assignment <Arrow /></a>
      </div>
      <p className="lead">Add the next day: upload the day's sheet and VybeLab fills in the questions and marks for you to check. Publish it now, or set a time for it to open.</p>
      <div className="tbl-wrap" style={{ marginTop: 26 }}>
        {shown.length ? (
          <table className="tbl">
            <thead><tr><th>Day</th><th>Title</th><th>Cohort</th><th className="num">Questions</th><th className="num">Marks</th><th>Due</th><th>Worksheet</th><th>Status</th><th className="num">Submitted</th><th /></tr></thead>
            <tbody>
              {shown.map((a) => (
                <tr key={a.id} className="link" onClick={(e) => { if (!(e.target as HTMLElement).closest("a")) location.hash = "#/assignments/" + a.id; }}>
                  <td><b>{pad2(a.day)}</b></td>
                  <td>{a.title}</td>
                  <td>{a.cohort || "All"}</td>
                  <td className="num">{a.questions.length}</td>
                  <td className="num">{a.total}{a.bonus ? <> <span style={{ color: "var(--accent)" }}>+{a.bonus}</span></> : null}</td>
                  <td style={{ whiteSpace: "nowrap" }}>{a.due_at ? fmtDate(a.due_at) : <span className="dim">No due date</span>}</td>
                  <td>{a.worksheet_url ? <a href={a.worksheet_url} download>Download</a> : <span className="dim">None</span>}</td>
                  <td><PubChip a={a} /></td>
                  <td className="num">{a.submissions}</td>
                  <td className="num"><a className="go" href={`#/assignments/${a.id}`}>Edit <Arrow /></a></td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="empty">No assignments yet.</p>
        )}
      </div>
    </div>
  );
}

const toLocalInput = (iso: string | null) => {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return "";
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}T${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
};
const lines = (s: string) => s.split("\n").map((x) => x.trim()).filter(Boolean);
const future = (iso: string | null) => !!iso && new Date(iso) > new Date();

type Form = {
  day: string; title: string; subtitle: string; due: string; prefix: string; cohort: string; when: "now" | "at" | "draft"; at: string; strict: boolean;
  topics: string; instructions: string; checklist: string; questions: Q[];
};

function newAssignment(day: number, cohort: string): A {
  return {
    id: "", day, title: "", subtitle: "", total: 0, bonus: 0, due_at: null, worksheet: null, worksheet_url: null, file_prefix: "", publish_at: null, cohort: cohort || null,
    published: true, submissions: 0, topics: [],
    instructions: [
      "Solve all questions in Jupyter Notebook, one cell (or more) per question.", "Type every program yourself. Do not copy and paste.",
      "Run each program and check that the output matches the example.", "Add a comment (#) above important lines to explain what they do.",
      `Save your notebook as Day${day}_Practice_YourName.ipynb and upload it here.`,
    ],
    checklist: ["All questions are solved and every cell runs.", "Output matches the examples.", "Comments explain the code.", "The file is saved with the correct name."],
    questions: [{ title: "", marks: 5, bonus: 0 }],
  };
}

export function Editor({ id }: { id: string }) {
  const isNew = id === "new";
  const cohort = useStore(cohortStore);
  const [a, setA] = useState<A | null>(null);
  const [err, setErr] = useState<Error | null>(null);
  useEffect(() => {
    (async () => {
      try {
        if (isNew) {
          let next = 1;
          try {
            const d = await api<{ assignments: A[] }>("/api/mentor/assignments");
            next = d.assignments.filter((x) => !cohort || !x.cohort || x.cohort === cohort).reduce((m, x) => Math.max(m, x.day), 0) + 1;
          } catch {
            /* start at Day 1 */
          }
          setA(newAssignment(next, cohort));
        } else setA(await api<A>("/api/mentor/assignments/" + encodeURIComponent(id)));
      } catch (e) {
        setErr(e as Error);
      }
    })();
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (err) return <Fail e={err} back="#/assignments" label="Back to assignments" />;
  if (!a) return <Loading text="Loading assignment" />;
  return <EditorForm a={a} isNew={isNew} />;
}

function EditorForm({ a, isNew }: { a: A; isNew: boolean }) {
  const cohorts = useStore(cohortsStore) || [];
  const [f, setF] = useState<Form>(() => ({
    day: String(a.day), title: a.title, subtitle: a.subtitle || "", due: toLocalInput(a.due_at), prefix: a.file_prefix || "", cohort: a.cohort || "",
    when: !a.published ? "draft" : future(a.publish_at) ? "at" : "now", at: toLocalInput(a.publish_at), strict: a.strict !== false,
    topics: (a.topics || []).join("\n"), instructions: (a.instructions || []).join("\n"), checklist: (a.checklist || []).join("\n"),
    questions: a.questions.length ? a.questions.map((q) => ({ ...q, bonus: q.bonus || 0 })) : [{ title: "", marks: 5, bonus: 0 }],
  }));
  const [heading, setHeading] = useState(isNew ? "Day " + pad2(a.day) : a.title);
  const [sheet, setSheet] = useState<{ file: File | null; status: ReactNode }>({ file: null, status: null });
  const [ws, setWs] = useState<File | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    document.title = isNew ? "VybeLab | New assignment" : `VybeLab | Edit Day ${a.day}`;
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const set = (p: Partial<Form>) => setF((old) => ({ ...old, ...p }));
  const setQ = (i: number, p: Partial<Q>) => set({ questions: f.questions.map((q, j) => (j === i ? { ...q, ...p } : q)) });
  const total = n2(f.questions.reduce((t, q) => t + (Number(q.marks) || 0), 0));
  const bonus = n2(f.questions.reduce((t, q) => t + (Number(q.bonus) || 0), 0));

  const readSheet = async (file: File) => {
    if (file.size > 10 * 1024 * 1024) return setSheet({ file: sheet.file, status: <p className="err">That file is larger than 10 MB.</p> });
    setSheet({ file: sheet.file, status: <p className="small" style={{ marginTop: 12 }}><span className="spin" /> Reading {file.name}</p> });
    try {
      const r = await post("/api/mentor/sheet", { filename: file.name, content: await fileToBase64(file) });
      const p: Partial<Form> = {};
      const keep = (k: keyof Form, v: any) => { if (v != null && v !== "") (p as any)[k] = String(v); };
      keep("day", r.day); keep("title", r.title); keep("subtitle", r.subtitle); keep("prefix", r.file_prefix);
      if (r.topics.length) p.topics = r.topics.join("\n");
      if (r.instructions.length) p.instructions = r.instructions.join("\n");
      if (r.checklist.length) p.checklist = r.checklist.join("\n");
      if (r.questions.length) p.questions = r.questions.map((q: any) => ({ title: q.title, marks: q.marks ?? "", bonus: q.bonus || 0, text: q.text }));
      set(p);
      const t = r.questions.reduce((m: number, q: any) => m + (Number(q.marks) || 0), 0);
      const b = r.questions.reduce((m: number, q: any) => m + (Number(q.bonus) || 0), 0);
      if (isNew) setHeading("Day " + pad2(Number(p.day || f.day)) + (r.title ? ": " + r.title : ""));
      setSheet({
        file: /\.(docx|ipynb|txt|md)$/i.test(file.name) ? file : sheet.file,
        status: (
          <div className="notice" style={{ marginTop: 12 }}>
            <b>Read {file.name}.</b> Day {r.day ?? "?"} · {r.questions.length} question{r.questions.length === 1 ? "" : "s"} · {n2(t)} marks{b ? ` +${n2(b)} bonus` : ""} · {r.topics.length} topics · {r.checklist.length} checklist items. Check the form below, then save.
            {r.warnings.length ? <ul className="warnlist">{r.warnings.map((w: string, i: number) => <li key={i}>{w}</li>)}</ul> : null}
          </div>
        ),
      });
    } catch (e) {
      setSheet({ file: sheet.file, status: <p className="err">{(e as Error).message}</p> });
    }
  };

  const save = async (e: FormEvent) => {
    e.preventDefault();
    setErr("");
    if (f.when === "at" && !f.at) return setErr("Choose the date and time it opens.");
    const file = ws || sheet.file;
    if (file && file.size > 10 * 1024 * 1024) return setErr("The worksheet is larger than 10 MB.");
    const body = {
      day: Number(f.day), title: f.title, subtitle: f.subtitle, due_at: f.due ? new Date(f.due).toISOString() : null, file_prefix: f.prefix.trim(), strict: f.strict,
      cohort: f.cohort || null, topics: lines(f.topics), instructions: lines(f.instructions), checklist: lines(f.checklist),
      questions: f.questions.map((q) => ({ title: q.title, marks: Number(q.marks), bonus: Number(q.bonus) || 0, text: q.text || "" })),
      published: f.when !== "draft", publish_at: f.when === "at" ? new Date(f.at).toISOString() : null,
    };
    setBusy(true);
    try {
      const saved = await post<A>(isNew ? "/api/mentor/assignments" : "/api/mentor/assignments/" + encodeURIComponent(a.id), body);
      if (file) await post(`/api/mentor/assignments/${encodeURIComponent(saved.id)}/worksheet`, { filename: file.name, content: await fileToBase64(file) });
      const opens = saved.published && future(saved.publish_at);
      toast((isNew ? `Day ${saved.day} created` : "Changes saved") + (!saved.published ? " as a draft" : opens ? `. It opens ${fmtDate(saved.publish_at)}` : isNew ? " and published" : ""));
      location.hash = "#/assignments";
    } catch (e2) {
      setErr((e2 as Error).message);
      setBusy(false);
    }
  };

  return (
    <div className="page" style={{ maxWidth: 980 }}>
      <a className="crumb" href="#/assignments">&larr; All assignments</a>
      <p className="kicker" style={{ marginTop: 20 }}>{isNew ? "/ New assignment" : "/ Edit assignment"}</p>
      <h1 className="h1">{heading}</h1>
      {a.submissions ? <div className="notice" style={{ marginTop: 20 }}>{a.submissions} student{a.submissions > 1 ? "s have" : " has"} already submitted. Changing questions or marks doesn't change grades already given.</div> : null}
      <form onSubmit={save} noValidate>
        <section className="box sheetbox" style={{ marginTop: 24 }}>
          <h3>Fill from the day's sheet</h3>
          <DropZone accept=".docx,.txt,.md,.ipynb" onFile={readSheet} style={{ minHeight: 120 }}>
            <b>Drop the day's sheet here</b>
            <p className="small">or click to choose · Word (.docx), text (.txt), Markdown (.md) or notebook (.ipynb)</p>
          </DropZone>
          <p className="small" style={{ marginTop: 10 }}>
            VybeLab reads the title, topics, instructions, each question with its marks and bonus, and the checklist. Check everything below before saving. The sheet is also attached for students to download.
          </p>
          <div id="shRes">{sheet.status}</div>
        </section>
        <section className="box">
          <h3>Basics</h3>
          <div className="formgrid">
            <label className="field"><span>Day</span><input className="input" type="number" min={1} max={999} required value={f.day} onChange={(e) => set({ day: e.target.value })} /></label>
            <label className="field"><span>Due date (optional)</span><input className="input" type="datetime-local" value={f.due} onChange={(e) => set({ due: e.target.value })} /></label>
            <label className="field wide"><span>Title</span><input className="input" maxLength={120} required placeholder="Lists and loops" value={f.title} onChange={(e) => set({ title: e.target.value })} /></label>
            <label className="field wide"><span>Subtitle</span><input className="input" maxLength={240} placeholder="Python basics: lists, for loops and range()" value={f.subtitle} onChange={(e) => set({ subtitle: e.target.value })} /></label>
            <label className="field"><span>File name starts with</span><input className="input" maxLength={60} placeholder={`Day${f.day}_Practice_`} value={f.prefix} onChange={(e) => set({ prefix: e.target.value })} /></label>
            <label className="field">
              <span>Cohort</span>
              <select className="input" value={f.cohort} onChange={(e) => set({ cohort: e.target.value })}>
                <option value="">All cohorts</option>
                {cohorts.map((c) => <option key={c.name} value={c.name}>{c.name}</option>)}
              </select>
            </label>
            <div className="field wide">
              <span>When students see it</span>
              <div className="pubopts">
                <label><input type="radio" name="aWhen" checked={f.when === "now"} onChange={() => set({ when: "now" })} /> Publish now</label>
                <label>
                  <input type="radio" name="aWhen" checked={f.when === "at"} onChange={() => set({ when: "at" })} /> Open at{" "}
                  <input className="input" type="datetime-local" value={f.at} onChange={(e) => set({ at: e.target.value, when: "at" })} />
                </label>
                <label><input type="radio" name="aWhen" checked={f.when === "draft"} onChange={() => set({ when: "draft" })} /> Save as a draft (hidden from students)</label>
              </div>
            </div>
            <label className="check wide strictopt">
              <input type="checkbox" checked={f.strict} onChange={(e) => set({ strict: e.target.checked })} />{" "}
              <span><b>Strict mode</b>: students must type the code in the portal. No notebook uploads, copy and paste are blocked, and leaving the page 3 times locks the day.</span>
            </label>
          </div>
        </section>
        <section className="box">
          <h3>Questions and marks</h3>
          <div className="qe-h"><span>#</span><span>Question</span><span>Marks</span><span>Bonus</span><span /></div>
          <div id="qRows">
            {f.questions.map((q, i) => (
              <div className="qe" key={i}>
                <span className="n">Q{i + 1}</span>
                <input className="input qt" maxLength={160} placeholder="Short title, such as Print and comments" aria-label="Question title" value={q.title} onChange={(e) => setQ(i, { title: e.target.value })} />
                <input className="input qm" type="number" min={0.5} step={0.5} aria-label="Marks" value={q.marks} onChange={(e) => setQ(i, { marks: e.target.value })} />
                <input className="input qb" type="number" min={0} step={0.5} aria-label="Bonus marks" value={q.bonus} onChange={(e) => setQ(i, { bonus: e.target.value })} />
                <button className="rm" type="button" aria-label="Remove question" onClick={() => f.questions.length > 1 && set({ questions: f.questions.filter((_, j) => j !== i) })}>✕</button>
                <textarea className="input qx" rows={3} maxLength={4000} aria-label="Question details" value={q.text || ""} onChange={(e) => setQ(i, { text: e.target.value })}
                  placeholder="Full question for students: what to do, expected output and hints. Students see this above their code box." />
              </div>
            ))}
          </div>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, marginTop: 14, flexWrap: "wrap" }}>
            <button className="btn" type="button" onClick={() => {
              set({ questions: [...f.questions, { title: "", marks: 5, bonus: 0 }] });
              requestAnimationFrame(() => (document.querySelector("#qRows .qe:last-child .qt") as HTMLInputElement | null)?.focus());
            }}>+ Add question</button>
            <b>Total {total} marks{bonus ? ` +${bonus} bonus` : ""}</b>
          </div>
        </section>
        <section className="box">
          <h3>For students</h3>
          <label className="field"><span>Topics (one per line)</span><textarea className="input" rows={4} value={f.topics} onChange={(e) => set({ topics: e.target.value })} /></label>
          <label className="field"><span>Instructions (one per line)</span><textarea className="input" rows={5} value={f.instructions} onChange={(e) => set({ instructions: e.target.value })} /></label>
          <label className="field"><span>Before-you-submit checklist (one per line)</span><textarea className="input" rows={4} value={f.checklist} onChange={(e) => set({ checklist: e.target.value })} /></label>
        </section>
        <section className="box">
          <h3>Worksheet</h3>
          <p className="small" style={{ marginBottom: 12 }}>
            {a.worksheet_url ? <>Current: <a href={a.worksheet_url} download>{a.worksheet}</a>. Choose a file to replace it.</> : "Students can download this from the assignment page. Word, PDF, notebook or text file, up to 10 MB."} A sheet you read above is attached automatically unless you choose a different file here.
          </p>
          <input type="file" accept=".docx,.pdf,.ipynb,.txt,.md" className="input" style={{ padding: 10 }} onChange={(e) => setWs(e.target.files?.[0] || null)} />
        </section>
        {err ? <p className="err" role="alert">{err}</p> : null}
        <div className="actions" style={{ marginTop: 22 }}>
          <button className="btn main" type="submit" disabled={busy}>{busy ? <><span className="spin" /> Saving</> : <>{isNew ? "Create assignment" : "Save changes"} <Arrow /></>}</button>
          <a className="btn" href="#/assignments">Cancel</a>
        </div>
      </form>
    </div>
  );
}
