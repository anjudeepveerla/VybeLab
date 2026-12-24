// Students: add one, import a class from a CSV, new passwords, deactivate.
import { useEffect, useState, type FormEvent } from "react";
import { csvLine, downloadText } from "../lib/format";
import { ask, CopyBtn, DropZone, Loading, toast, useStore } from "../lib/ui";
import { api, cohortsStore, cohortStore, cq, Fail, fmtDate, post } from "./shared";

type Student = {
  id: number; name: string; email: string | null; batch: string | null; username: string | null; active: boolean; assignments: number;
  submitted: number; graded: number; to_review: number; last_submitted: string | null; rank: number | null; score: number | null; grade: string | null;
};
type Issued = { r: { name: string; cohort?: string; username?: string; login_id: string }; what: string };
type ImportResult = { cohort: string; created: { line: number; name: string; email: string; username: string; password: string; made_password: boolean }[]; problems: { line: number; name: string; error: string }[] };

function IdCard({ r, what }: Issued) {
  return (
    <div className="idcard" role="status">
      <p className="kicker" style={{ color: "var(--accent)" }}>{what} for {r.name}{r.cohort ? " · " + r.cohort : ""}</p>
      {r.username ? <div className="id"><span className="small">Username</span> <code>{r.username}</code></div> : null}
      <div className="id"><span className="small">Password</span> <code>{r.login_id}</code><CopyBtn text={r.login_id} style={{ minHeight: 36 }} /></div>
      <p>Give these to the student. They log in at <b>/login</b>. The password is shown only once here; you can always make a new one.</p>
    </div>
  );
}

export function CohortOptions() {
  const cohorts = useStore(cohortsStore) || [];
  if (!cohorts.length) return <option value="">No cohorts yet</option>;
  return <>{cohorts.map((c) => <option key={c.name} value={c.name}>{c.name}</option>)}</>;
}

export function Students() {
  const cohort = useStore(cohortStore);
  const cohorts = useStore(cohortsStore) || [];
  const [d, setD] = useState<{ students: Student[] } | null>(null);
  const [err, setErr] = useState<Error | null>(null);
  const [n, setN] = useState(0);
  const [issued, setIssued] = useState<Issued | null>(null);
  const [imported, setImported] = useState<ImportResult | null>(null);
  const [form, setForm] = useState({ name: "", email: "", batch: cohort || cohorts[0]?.name || "" });
  const [addErr, setAddErr] = useState("");
  const [adding, setAdding] = useState(false);
  const reload = () => setN((x) => x + 1);

  useEffect(() => {
    document.title = "VybeLab | Students";
    api<{ students: Student[] }>("/api/mentor/students" + cq()).then(setD, setErr);
  }, [cohort, n]);
  useEffect(() => {
    setForm((f) => ({ ...f, batch: cohort || f.batch || cohorts[0]?.name || "" }));
  }, [cohort, cohorts.length]); // eslint-disable-line react-hooks/exhaustive-deps

  if (err) return <Fail e={err} />;
  if (!d) return <Loading text="Loading students" />;
  const active = d.students.filter((s) => s.active).length;

  const add = async (e: FormEvent) => {
    e.preventDefault();
    setAddErr("");
    if (!form.name.trim()) return setAddErr("Enter the student's name.");
    setAdding(true);
    try {
      const r = await post("/api/mentor/students", { name: form.name.trim(), email: form.email.trim(), batch: form.batch.trim() });
      setIssued({ r, what: "Login" });
      setForm({ ...form, name: "", email: "" });
      reload();
    } catch (e2) {
      setAddErr((e2 as Error).message);
    }
    setAdding(false);
  };

  const reset = async (s: Student) => {
    if (!(await ask(`Give ${s.name} a new password?`, "Their current one stops working and they're logged out.", "New password"))) return;
    try {
      const r = await post(`/api/mentor/students/${s.id}/reset`);
      setIssued({ r, what: "New password" });
      reload();
      window.scrollTo(0, 0);
    } catch (e) {
      toast((e as Error).message);
    }
  };

  const toggle = async (s: Student) => {
    const on = !s.active;
    if (!on && !(await ask(`Deactivate ${s.name}?`, "They can't log in and drop off the leaderboard. Their work is kept.", "Deactivate", { tone: "bad" }))) return;
    try {
      await post(`/api/mentor/students/${s.id}/active`, { active: on });
      toast(on ? `${s.name} can log in again` : `${s.name} is deactivated`);
      reload();
    } catch (e) {
      toast((e as Error).message);
    }
  };

  return (
    <div className="page">
      <p className="kicker">/ Students · {cohort || "All cohorts"}</p>
      <h1 className="h1">{active} active student{active === 1 ? "" : "s"}</h1>
      <p className="lead">Add a student, or import a whole class from a CSV. Students log in at <b>/login</b> with their username and password.</p>
      <section className="box" style={{ marginTop: 28 }}>
        <h3>Add a student</h3>
        <form className="add-row" onSubmit={add} noValidate>
          <label className="field"><span>Full name</span><input className="input" required autoComplete="off" placeholder="Asha Rao" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
          <label className="field"><span>Email (optional)</span><input className="input" type="email" autoComplete="off" placeholder="asha@example.com" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></label>
          <label className="field"><span>Cohort</span><select className="input" value={form.batch} onChange={(e) => setForm({ ...form, batch: e.target.value })}><CohortOptions /></select></label>
          <button className="btn main" type="submit" disabled={adding} style={{ minHeight: 48 }}>Add student</button>
        </form>
        {addErr ? <p className="err" role="alert">{addErr}</p> : null}
        <div id="issued">{issued ? <IdCard {...issued} /> : null}</div>
      </section>
      <ImportBox onDone={(r) => { setImported(r); reload(); }} result={imported} />
      <div className="tbl-wrap" style={{ marginTop: 22 }}>
        {d.students.length ? (
          <table className="tbl">
            <thead><tr><th>Student</th><th>Batch</th><th className="num">Submitted</th><th className="num">Graded</th><th className="num">Score</th><th className="num">Rank</th><th>Last upload</th><th className="num" /></tr></thead>
            <tbody>
              {d.students.map((s) => (
                <tr key={s.id} className={s.active ? "" : "off"}>
                  <td className="who"><b>{s.name}</b><span>{s.username || ""}{s.email ? " · " + s.email : ""}</span></td>
                  <td>{s.batch || "—"}</td>
                  <td className="num">{s.submitted}/{s.assignments}{s.to_review ? <> <span className="tag" style={{ color: "var(--accent)", borderColor: "rgba(255,138,61,.6)" }}>{s.to_review} new</span></> : null}</td>
                  <td className="num">{s.graded}</td>
                  <td className="num">{s.score != null ? <>{s.score}% <span className="gl">{s.grade}</span></> : "—"}</td>
                  <td className="num">{s.rank ? "#" + s.rank : "—"}</td>
                  <td style={{ whiteSpace: "nowrap" }}>{s.last_submitted ? fmtDate(s.last_submitted) : <span className="dim">Never</span>}</td>
                  <td>
                    <div className="acts">
                      <a className="btn" href={`#/review?student=${s.id}&status=`}>Work</a>
                      <button className="btn" type="button" onClick={() => reset(s)}>New password</button>
                      <button className="btn" type="button" onClick={() => toggle(s)}>{s.active ? "Deactivate" : "Reactivate"}</button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="empty">No students yet. Add the first one above.</p>
        )}
      </div>
    </div>
  );
}

function ImportBox({ onDone, result }: { onDone: (r: ImportResult) => void; result: ImportResult | null }) {
  const cohort = useStore(cohortStore);
  const cohorts = useStore(cohortsStore) || [];
  const [target, setTarget] = useState(cohort || cohorts[0]?.name || "");
  const [file, setFile] = useState<{ name: string; text: string; n: number; head: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    setTarget(cohort || cohorts[0]?.name || "");
  }, [cohort, cohorts.length]); // eslint-disable-line react-hooks/exhaustive-deps

  const take = async (f: File) => {
    if (!/\.(csv|txt)$/i.test(f.name)) return toast("Choose a .csv file. In Excel or Google Sheets: File, then Download or Save as, then CSV.");
    if (!target) return toast("Create a cohort first (the cohort menu at the top).");
    const text = await f.text();
    const all = text.replace(/^\ufeff/, "").split(/\r?\n/).filter((l) => l.trim());
    const head = /name/i.test(all[0] || "");
    setFile({ name: f.name, text, n: all.length - (head ? 1 : 0), head });
  };
  const go = async () => {
    if (!file) return;
    setBusy(true);
    try {
      const r = await post<ImportResult>("/api/mentor/cohorts/import", { cohort: target, csv: file.text });
      setFile(null);
      onDone(r);
    } catch (e) {
      toast((e as Error).message);
    }
    setBusy(false);
  };
  const download = (r: ImportResult) => {
    const text = "name,email,username,password,cohort\n" + r.created.map((s) => csvLine([s.name, s.email || "", s.username, s.password, r.cohort])).join("\n") + "\n";
    downloadText("vybelab-logins-" + r.cohort.replace(/[^A-Za-z0-9]+/g, "-").toLowerCase() + ".csv", text);
  };
  return (
    <section className="box">
      <h3>Import a class</h3>
      <div className="formgrid" style={{ alignItems: "end" }}>
        <label className="field" style={{ marginTop: 0 }}><span>Into cohort</span><select className="input" value={target} onChange={(e) => setTarget(e.target.value)}><CohortOptions /></select></label>
        <p className="small" style={{ paddingBottom: 12 }}>CSV columns: <b>name, email, username, password</b>. Email is optional. Empty username or password: VybeLab makes one up.</p>
      </div>
      <DropZone accept=".csv,text/csv" onFile={take} style={{ marginTop: 14, minHeight: 120 }}>
        <b>Drop the class CSV here</b>
        <p className="small">or click to choose · Excel and Google Sheets can save as CSV</p>
      </DropZone>
      <div id="impRes">
        {file ? (
          <div className="imp-res">
            <p className="small" style={{ fontSize: 13 }}><b>{file.name}</b>: {file.n} student{file.n === 1 ? "" : "s"} found{file.head ? " (header row skipped)" : ""}.</p>
            <div className="actions" style={{ marginTop: 10 }}>
              <button className="btn main" type="button" disabled={busy} onClick={go}>{busy ? <><span className="spin" /> Creating accounts</> : `Import into ${target}`}</button>
              <button className="btn" type="button" onClick={() => setFile(null)}>Cancel</button>
            </div>
          </div>
        ) : result ? (
          <ImportResultView r={result} download={download} />
        ) : null}
      </div>
    </section>
  );
}

export function ImportResultView({ r, download }: { r: ImportResult; download: (r: ImportResult) => void }) {
  return (
    <div className="imp-res">
      <div className="notice">
        <b>{r.created.length} account{r.created.length === 1 ? "" : "s"} created in {r.cohort}.</b>
        {r.problems.length ? ` ${r.problems.length} row${r.problems.length === 1 ? "" : "s"} skipped (below).` : ""} Download the logins now: made-up passwords are only shown here.
      </div>
      {r.created.length ? (
        <>
          <div className="tbl-wrap" style={{ maxHeight: 320, overflow: "auto" }}>
            <table className="tbl" style={{ minWidth: 0 }}>
              <thead><tr><th>Line</th><th>Name</th><th>Username</th><th>Password</th></tr></thead>
              <tbody>
                {r.created.map((s) => (
                  <tr key={s.line}><td>{s.line}</td><td>{s.name}</td><td>{s.username}</td><td className="pwc">{s.made_password ? s.password : <span className="dim" style={{ fontWeight: 400 }}>as in your file</span>}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="actions" style={{ marginTop: 12 }}><button className="btn main" type="button" onClick={() => download(r)}>Download logins CSV</button></div>
        </>
      ) : null}
      {r.problems.length ? (
        <div style={{ marginTop: 12 }}>
          {r.problems.map((p) => <div className="lrow" key={p.line}><span>Line {p.line}{p.name ? " · " + p.name : ""}</span><span className="w">{p.error}</span></div>)}
        </div>
      ) : null}
    </div>
  );
}
