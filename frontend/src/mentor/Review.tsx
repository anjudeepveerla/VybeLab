// The review queue, and grading one submission.
import { useEffect, useMemo, useRef, useState } from "react";
import { fmtSize, pad2 } from "../lib/format";
import { Arrow, ask, Loading, toast, useStore } from "../lib/ui";
import { api, cohortStore, cq, Fail, fmtDate, fmtDay, gradeOf, n2, post, queueCount, StatusChip } from "./shared";

type Filter = { status: string; assignment: string; batch: string; q: string; student: string };
const filt: Filter = { status: "submitted", assignment: "", batch: "", q: "", student: "" }; // kept between visits

type OvAssignment = { id: string; day: number; title: string; total: number; published: boolean; due_at: string | null; students: number; submitted: number; to_review: number; graded: number; returned: number; missing: number; average: number | null };
type Locked = { user_id: number; assignment_id: string; name: string; batch: string | null; day: number; title: string; pastes: number; locked_at: string };
type Overview = { students: number; assignments: OvAssignment[]; locked: Locked[]; to_review: number; graded: number; returned: number };
type QItem = {
  id: number; name: string; email: string; batch: string | null; day: number; title: string; total: number; version: number; submitted_at: string;
  status: string; score: number | null; grade: string | null; late: boolean; warnings: number; has_note: boolean; editor: boolean; leaves: number; pastes: number; locked: boolean;
};

export async function unlockDay(uid: number, aid: string, after: () => void) {
  if (!(await ask("Unlock this day?", "The student's warnings reset to 0 and they can continue and submit.", "Unlock"))) return;
  try {
    await post("/api/mentor/unlock", { user_id: uid, assignment_id: aid });
    toast("Unlocked");
    after();
  } catch (e) {
    toast((e as Error).message);
  }
}

export function Review({ params, me }: { params: URLSearchParams | null; me: { first_name: string } }) {
  const cohort = useStore(cohortStore);
  const [ov, setOv] = useState<Overview | null>(null);
  const [err, setErr] = useState<Error | null>(null);
  const [f, setF] = useState<Filter>(() => {
    if (params) {
      if (params.has("student")) Object.assign(filt, { status: params.get("status") || "", assignment: "", batch: "", q: "", student: params.get("student") || "" });
      if (params.has("assignment")) filt.assignment = params.get("assignment") || "";
    }
    return { ...filt, batch: cohort };
  });
  const [n, setN] = useState(0);
  const [q, setQ] = useState(f.q);

  useEffect(() => {
    document.title = "VybeLab | Review queue";
    api<Overview>("/api/mentor/overview" + cq()).then((d) => {
      queueCount.set(d.to_review);
      if (f.assignment && !d.assignments.some((a) => a.id === f.assignment)) update({ assignment: "" });
      setOv(d);
    }, setErr);
  }, [cohort, n]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (f.batch !== cohort) update({ batch: cohort });
  }, [cohort]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const t = setTimeout(() => q.trim() !== f.q && update({ q: q.trim() }), 250);
    return () => clearTimeout(t);
  }, [q]); // eslint-disable-line react-hooks/exhaustive-deps

  function update(p: Partial<Filter>) {
    Object.assign(filt, p);
    setF((old) => ({ ...old, ...p }));
  }

  if (err) return <Fail e={err} />;
  if (!ov) return <Loading text="Loading the review queue" />;
  const pub = ov.assignments.filter((a) => a.published);
  return (
    <div className="page">
      <p className="kicker">/ Review queue · {cohort || "All cohorts"}</p>
      <h1 className="h1">Hi, {me.first_name}</h1>
      <p className="lead">{ov.to_review ? `${ov.to_review} notebook${ov.to_review > 1 ? "s are" : " is"} waiting for review. Oldest first.` : "You're all caught up. New uploads will show up here."}</p>
      <div className="stats four">
        <div className={"stat " + (ov.to_review ? "hot" : "")}><b>{ov.to_review}</b><span>To review</span></div>
        <div className="stat"><b>{ov.returned}</b><span>Changes requested</span></div>
        <div className="stat"><b>{ov.graded}</b><span>Graded</span></div>
        <div className="stat"><b>{ov.students}</b><span>Active students</span></div>
      </div>
      {ov.locked && ov.locked.length ? (
        <section className="box locked-list">
          <h3>Locked for malpractice</h3>
          <p className="small" style={{ marginBottom: 10 }}>These students left the portal 3 times while working, so the day was locked. Unlocking resets their warnings and lets them continue.</p>
          {ov.locked.map((l) => (
            <div className="lrow" key={l.user_id + l.assignment_id}>
              <div>
                <b>{l.name}</b> <span className="dim">{l.batch || ""}</span>
                <br />
                <span className="small">Day {pad2(l.day)} · {l.title} · locked {fmtDate(l.locked_at)}{l.pastes ? ` · ${l.pastes} paste attempt${l.pastes > 1 ? "s" : ""}` : ""}</span>
              </div>
              <button className="btn" type="button" onClick={() => unlockDay(l.user_id, l.assignment_id, () => setN(n + 1))}>Unlock</button>
            </div>
          ))}
        </section>
      ) : null}
      <div className="prog-list">
        {pub.map((a) => {
          const s = Math.max(a.students, a.submitted, 1);
          return (
            <button key={a.id} className="prog" type="button" aria-pressed={f.assignment === a.id} onClick={() => update({ assignment: f.assignment === a.id ? "" : a.id })}>
              <span className="t"><span>Day {pad2(a.day)}</span><span>{a.due_at ? "Due " + fmtDate(a.due_at) : ""}</span></span>
              <b>{a.title}</b>
              <span className="bar" aria-hidden="true">
                <span className="g" style={{ width: (a.graded / s) * 100 + "%" }} />
                <span className="r" style={{ width: (a.to_review / s) * 100 + "%" }} />
                <span className="x" style={{ width: (a.returned / s) * 100 + "%" }} />
              </span>
              <p>{a.to_review} to review · {a.graded} graded · {a.missing} not submitted{a.average != null ? ` · avg ${a.average}%` : ""}</p>
            </button>
          );
        })}
      </div>
      <div className="filters">
        <div className="seg" role="group" aria-label="Status">
          {[["submitted", "To review"], ["returned", "Changes requested"], ["graded", "Graded"], ["", "All"]].map(([v, l]) => (
            <button key={v} type="button" aria-pressed={f.status === v} onClick={() => update({ status: v })}>{l}</button>
          ))}
        </div>
        <select className="input" aria-label="Assignment" value={f.assignment} onChange={(e) => update({ assignment: e.target.value })}>
          <option value="">All assignments</option>
          {ov.assignments.map((a) => <option key={a.id} value={a.id}>Day {pad2(a.day)}: {a.title}</option>)}
        </select>
        <input className="input search" type="search" placeholder="Search student name or email" aria-label="Search students" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      {f.student ? (
        <p className="small" style={{ marginTop: 12 }}>
          Showing one student's work.{" "}
          <a href="#/review" onClick={(e) => { e.preventDefault(); update({ student: "", status: "submitted" }); history.replaceState(null, "", "#/review"); }}>Show everyone</a>
        </p>
      ) : null}
      <div className="tbl-wrap"><Queue f={f} /></div>
    </div>
  );
}

function Queue({ f }: { f: Filter }) {
  const [list, setList] = useState<QItem[] | null>(null);
  const [err, setErr] = useState("");
  const key = JSON.stringify(f);
  useEffect(() => {
    setList(null);
    const qs = new URLSearchParams();
    Object.entries(f).forEach(([k, v]) => v && qs.set(k, v));
    api<{ submissions: QItem[] }>("/api/mentor/submissions?" + qs).then((d) => { setErr(""); setList(d.submissions); }, (e) => setErr(e.message));
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  if (err) return <p className="empty">{err}</p>;
  if (!list) return <p className="empty"><span className="spin" /></p>;
  if (!list.length) return <p className="empty">{f.status === "submitted" && !f.q ? "Nothing to review here. Nice." : "No submissions match these filters."}</p>;
  return (
    <table className="tbl">
      <thead><tr><th>Student</th><th>Assignment</th><th>Uploaded</th><th>Checks</th><th>Status</th><th className="num" /></tr></thead>
      <tbody>
        {list.map((s) => (
          <tr key={s.id} className="link" onClick={(e) => { if (!(e.target as HTMLElement).closest("a")) location.hash = "#/s/" + s.id; }}>
            <td className="who"><b>{s.name}</b><span>{s.batch || s.email}</span></td>
            <td>
              Day {pad2(s.day)} · {s.title}
              {s.version > 1 ? <span className="tag">Resubmitted</span> : null}
              {s.editor ? <span className="tag">Written here</span> : null}
              {s.locked ? <span className="tag bad">Locked</span> : s.leaves ? <span className="tag warn">Left {s.leaves}×</span> : null}
              {s.pastes ? <span className="tag warn">Paste ×{s.pastes}</span> : null}
            </td>
            <td style={{ whiteSpace: "nowrap" }}>{fmtDate(s.submitted_at)}{s.late ? <span className="tag late">Late</span> : null}</td>
            <td style={{ whiteSpace: "nowrap" }}>
              {s.warnings ? <span className="w">! {s.warnings} warning{s.warnings > 1 ? "s" : ""}</span> : <span className="okc">✓ Clean</span>}
              {s.has_note ? <span className="tag">Note</span> : null}
            </td>
            <td><StatusChip s={s} /></td>
            <td className="num"><a className="go" href={`#/s/${s.id}`} aria-label={`Open ${s.name}'s Day ${s.day} notebook`}>{s.status === "submitted" ? "Grade " : "Open "}<Arrow /></a></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/* ---------- one submission ---------- */

type Cell = { type: string; source: string; count: number | null; outputs: { type: string; name?: string; text?: string; ename?: string; evalue?: string; image?: string }[] };
type Question = { n: number; title: string; marks: number; bonus: number; text?: string };
type SubView = {
  submission: any; latest_id: number; next_id: number | null; queue_left: number;
  student: { id: number; name: string; email: string; batch: string | null };
  assignment: { id: string; day: number; title: string; total: number; bonus: number; questions: Question[]; expected_filename: string };
  versions: any[]; notebook: Cell[] | null; strict: boolean;
  integrity: { leaves: number; pastes: number; locked: boolean; locked_at: string | null; unlocks: number; limit: number };
};

function Cells({ cells }: { cells: Cell[] | null }) {
  if (!cells) return <p className="empty">This notebook couldn't be opened. Download it to check the file.</p>;
  if (!cells.length) return <p className="empty">This notebook has no cells.</p>;
  let code = 0;
  return (
    <>
      {cells.map((c, i) => {
        if (c.type !== "code") return <div key={i} className="cell md"><div className="lab">{c.type === "markdown" ? "TEXT" : "RAW"}</div><pre>{c.source}</pre></div>;
        if (c.source.trim()) code++;
        const err = c.outputs.some((o) => o.type === "error");
        return (
          <div key={i} className={"cell" + (err ? " err-cell" : "")}>
            <div className="lab">In [{c.count ?? " "}]{c.source.trim() ? ` · code cell ${code}` : ""}{err ? " · error" : ""}{c.count == null && c.source.trim() ? " · not run" : ""}</div>
            <pre>{c.source || " "}</pre>
            {c.outputs.map((o, j) => {
              if (o.type === "stream") return <pre key={j} className={"out" + (o.name === "stderr" ? " e" : "")}>{o.text}</pre>;
              if (o.type === "error") return <pre key={j} className="out e">{o.ename}: {o.evalue}</pre>;
              // outputs are untrusted: only PNG/JPEG data URLs are shown as images, everything else as text
              if (o.image && /^data:image\/(png|jpeg);base64,[A-Za-z0-9+/=]+$/.test(o.image)) return <img key={j} src={o.image} alt="Cell output image" />;
              return o.text ? <pre key={j} className="out">{o.text}</pre> : null;
            })}
          </div>
        );
      })}
    </>
  );
}

function CheckList({ c, expected }: { c: any; expected: string }) {
  if (!c) return null;
  const item = (ok: boolean, text: string, k: string) => <li key={k} className={ok ? "ok" : "warn"}><span className="k">{ok ? "✓" : "!"}</span><span>{text}</span></li>;
  const errs: number[] = c.error_cells || [];
  return (
    <ul className="checks" style={{ marginTop: 0 }}>
      {item(c.code_cells >= c.expected_cells, `${c.code_cells} code cells for ${c.expected_cells} questions`, "c")}
      {item(!c.not_run, c.not_run ? `${c.not_run} cell${c.not_run > 1 ? "s" : ""} not run` : "Every cell was run", "r")}
      {item(!errs.length, errs.length ? `Error output in code cell ${errs.join(", ")}` : "No error output", "e")}
      {item(c.comment_lines >= c.expected_cells, `${c.comment_lines} comment line${c.comment_lines === 1 ? "" : "s"}`, "m")}
      {item(c.name_ok, c.name_ok ? "File name is correct" : `File name doesn't match ${expected}`, "n")}
      {c.late ? item(false, "Uploaded after the due date", "l") : null}
    </ul>
  );
}

export function SubmissionView({ id }: { id: string }) {
  const [d, setD] = useState<SubView | null>(null);
  const [err, setErr] = useState<Error | null>(null);
  const [n, setN] = useState(0);
  useEffect(() => {
    api<SubView>("/api/mentor/submissions/" + encodeURIComponent(id)).then((x) => {
      document.title = `VybeLab | ${x.student.name} · Day ${x.assignment.day}`;
      setD(x);
    }, setErr);
  }, [id, n]);
  if (err) return <Fail e={err} />;
  if (!d) return <Loading text="Opening notebook" />;
  const s = d.submission, a = d.assignment, st = d.student, ig = d.integrity;
  return (
    <div className="page">
      <a className="crumb" href="#/review">&larr; Review queue</a>
      <div className="head-row" style={{ marginTop: 20 }}>
        <div>
          <p className="kicker">Day {pad2(a.day)} · {a.title}</p>
          <h1 className="h1">{st.name}</h1>
          <p className="lead" style={{ marginTop: 10 }}>{st.email}{st.batch ? " · " + st.batch : ""}</p>
        </div>
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
          <StatusChip s={{ ...s, total: a.total }} />
          <a className="btn" href={`/api/mentor/submissions/${s.id}/file`} download>Download .ipynb</a>
        </div>
      </div>
      <div className="gr">
        <div>
          <section className="box">
            <h3>{s.checks && s.checks.source === "editor" ? "Written in the VybeLab editor" : "Upload"}</h3>
            <p style={{ fontSize: 14 }}><b style={{ overflowWrap: "anywhere" }}>{s.filename}</b> · {fmtSize(s.size)}{s.version > 1 ? " · resubmitted" : ""} · {fmtDay(s.submitted_at)}</p>
          </section>
          {d.strict || (ig && (ig.leaves || ig.pastes || ig.unlocks)) ? (
            <section className={"box " + (ig.locked ? "lockbox" : ig.leaves || ig.pastes ? "warnbox" : "")}>
              <h3>Strict mode{ig.locked ? ": locked" : ""}</h3>
              <p style={{ fontSize: 14 }}>
                Left the portal <b>{ig.leaves}</b> of {ig.limit} times · <b>{ig.pastes}</b> copy or paste attempt{ig.pastes === 1 ? "" : "s"} blocked{ig.unlocks ? ` · unlocked ${ig.unlocks}×` : ""}
              </p>
              {ig.locked ? (
                <>
                  <p className="small" style={{ marginTop: 8 }}>Locked {fmtDate(ig.locked_at)}. The student can't change or resubmit until you unlock it.</p>
                  <div className="actions" style={{ marginTop: 12 }}><button className="btn" type="button" onClick={() => unlockDay(st.id, a.id, () => setN(n + 1))}>Unlock</button></div>
                </>
              ) : null}
            </section>
          ) : null}
          {s.checks && s.checks.changes_asked ? <section className="box"><h3>Changes you asked for</h3><p className="notebox">{s.checks.changes_asked}</p></section> : null}
          {s.note ? <section className="box"><h3>Student's note</h3><p className="notebox">{s.note}</p></section> : null}
          <section className="box"><h3>Automatic checks</h3><CheckList c={s.checks} expected={a.expected_filename} /></section>
          <section className="box"><h3>Notebook</h3><div className="nbv"><Cells cells={d.notebook} /></div></section>
        </div>
        <aside className="panel" id="panel">
          {s.id === d.latest_id ? <GradePanel d={d} /> : (
            <>
              <div className="notice">{st.name.split(" ")[0]} has submitted again since this was opened. <a href={`#/s/${d.versions[0].id}`}>Open the new submission</a>.</div>
              {s.feedback ? <><h3 style={{ marginTop: 18 }}>Your earlier feedback</h3><p className="feedback" style={{ border: 0, paddingTop: 6 }}>{s.feedback}</p></> : null}
            </>
          )}
        </aside>
      </div>
    </div>
  );
}

function GradePanel({ d }: { d: SubView }) {
  const s = d.submission, a = d.assignment, st = d.student, qs = a.questions;
  const first = st.name.split(" ")[0];
  const prev = useMemo(() => {
    const p: Record<number, { marks: number; bonus: number }> = {};
    (s.marks || []).forEach((m: any) => (p[m.n] = m));
    return p;
  }, [s]);
  const [marks, setMarks] = useState<Record<number, string>>(() => Object.fromEntries(qs.map((q) => [q.n, prev[q.n] ? String(prev[q.n].marks) : ""])));
  const [bonus, setBonus] = useState<Record<number, string>>(() => Object.fromEntries(qs.map((q) => [q.n, prev[q.n] && prev[q.n].bonus ? String(prev[q.n].bonus) : ""])));
  const [fb, setFb] = useState<string>(s.feedback || "");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState<"" | "grade" | "return">("");
  const fbRef = useRef<HTMLTextAreaElement>(null);
  const maxBonus = qs.reduce((t, q) => t + (q.bonus || 0), 0);

  // totals, as the mentor types
  let total = 0, missing = 0, bad = 0;
  const wrong: Record<string, boolean> = {};
  const check = (key: string, v: string, max: number, required: boolean) => {
    const t = v.trim();
    const num = t === "" ? null : Number(t);
    const isWrong = num != null && (!isFinite(num) || num < 0 || num > max);
    wrong[key] = isWrong;
    if (isWrong) bad++;
    if (num == null) {
      if (required) missing++;
    } else if (!isWrong) total += num;
  };
  qs.forEach((q) => {
    check("q" + q.n, marks[q.n] || "", q.marks, true);
    if (q.bonus) check("b" + q.n, bonus[q.n] || "", q.bonus, false);
  });
  total = n2(total);
  const pct = a.total ? (total / a.total) * 100 : 0;

  const send = async (action: "grade" | "return") => {
    setErr("");
    if (action === "grade" && (missing || bad)) return setErr(bad ? "Fix the marks shown in red." : "Give marks for every question first.");
    const feedback = fb.trim();
    if (action === "return" && !feedback) {
      setErr("Write what needs to change in the feedback box, then send it back.");
      fbRef.current?.focus();
      return;
    }
    const body = qs.map((q) => ({ n: q.n, marks: Number(marks[q.n] || 0), bonus: q.bonus && bonus[q.n] ? Number(bonus[q.n]) : 0 }));
    setBusy(action);
    try {
      const r = await post(`/api/mentor/submissions/${s.id}/review`, { action, marks: body, feedback });
      queueCount.set(r.queue_left);
      toast(action === "grade" ? `Graded ${first}: ${r.submission.grade} (${r.submission.score}/${a.total})` : `Sent back to ${first} for changes`);
      location.hash = r.next_id ? "#/s/" + r.next_id : "#/review";
    } catch (e) {
      setErr((e as Error).message);
      setBusy("");
    }
  };

  return (
    <>
      <div className="panel-h">
        <h3>Marks</h3>
        <button className="btn" type="button" onClick={() => setMarks(Object.fromEntries(qs.map((q) => [q.n, String(q.marks)])))}>All full marks</button>
      </div>
      <ol className="qg">
        {qs.map((q) => (
          <li key={q.n}>
            <span className="qt"><span>Q{q.n}</span>{q.title}</span>
            <span className="ins">
              <input type="number" inputMode="decimal" min={0} max={q.marks} step={0.5} className={wrong["q" + q.n] ? "bad" : ""} value={marks[q.n]} aria-label={`Q${q.n} marks out of ${q.marks}`}
                onChange={(e) => setMarks({ ...marks, [q.n]: e.target.value })} /> / {q.marks}
              <button className="btn full" type="button" onClick={() => setMarks({ ...marks, [q.n]: String(q.marks) })}>Full</button>
            </span>
            {q.bonus ? (
              <span className="bn">
                Bonus <input type="number" inputMode="decimal" min={0} max={q.bonus} step={0.5} className={wrong["b" + q.n] ? "bad" : ""} value={bonus[q.n]} aria-label={`Q${q.n} bonus out of ${q.bonus}`}
                  onChange={(e) => setBonus({ ...bonus, [q.n]: e.target.value })} /> / {q.bonus}
              </span>
            ) : null}
          </li>
        ))}
      </ol>
      <div className="sum">
        <span className="g">{missing || bad ? "—" : gradeOf(pct)}</span>
        <div>
          <b>{total}</b>
          <span className="dim"> / {a.total}{maxBonus ? <> <span style={{ color: "var(--accent)" }}>+{maxBonus}</span></> : null}</span>
          <p>{bad ? "A mark is outside the allowed range" : missing ? `${missing} question${missing > 1 ? "s" : ""} still need marks` : `${n2(pct)}%`}</p>
        </div>
      </div>
      <label className="field">
        <span>Feedback for {first}</span>
        <textarea ref={fbRef} className="note input" maxLength={4000} placeholder="What went well, and what to improve. Students see this with their grade." value={fb} onChange={(e) => setFb(e.target.value)} />
      </label>
      {err ? <p className="err" role="alert">{err}</p> : null}
      <div className="actions">
        <button className="btn main" type="button" disabled={!!busy} onClick={() => send("grade")}>
          {busy === "grade" ? <><span className="spin" /> Saving</> : <>{s.status === "graded" ? "Update grade" : "Save grade"} <Arrow /></>}
        </button>
        <button className="btn" type="button" disabled={!!busy} onClick={() => send("return")}>
          {busy === "return" ? <><span className="spin" /> Saving</> : "Send back for changes"}
        </button>
      </div>
      <p className="state">
        {s.status === "graded" ? `Graded ${fmtDay(s.graded_at)}. The student can see it.` : s.status === "returned" ? `Sent back ${fmtDay(s.graded_at)}. Waiting for a new upload.` : `${d.queue_left} more in the queue after this one.`}
      </p>
    </>
  );
}
