// One assignment: the questions, the code editor (or the notebook upload), strict mode, and the side panel.
import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { fmtDate, fmtSize, marksText, pad2, toBase64 } from "../lib/format";
import { store } from "../lib/store";
import { Arrow, closeModal, Loading, showModal, toast, UploadIcon, useStore } from "../lib/ui";
import { current, EditorModel, type Draft } from "./editor";
import { guard, guardState } from "./guard";
import { api, flushQueue, localKey, queuedLeaves, session } from "./net";
import { buildNotebook, clip, inspect, srcOf, textOf } from "./notebook";
import { QCard } from "./QCard";
import { pyStatus } from "./runner";
import type { Assignment, Report, Submission } from "./types";

type Pending = { name: string; size: number; b64: string; nb: any; report: Report; fromEditor?: boolean };

let mode: "write" | "upload" = "write";
try {
  mode = localStorage.getItem("vl-mode") === "upload" ? "upload" : "write";
} catch {
  /* private mode */
}
const isWrite = (a: Assignment | null) => !!(a && a.strict) || mode === "write";

/* A reload straight after Start (within a few seconds) goes back to the editor. Set by the start-up code. */
export const resume = { aid: null as string | null };

export function Chip({ latest, locked }: { latest: Submission | null; locked?: boolean }) {
  if (locked && !(latest && latest.status === "graded")) return <span className="chip lock"><i />Locked</span>;
  if (!latest) return <span className="chip"><i />Not submitted</span>;
  if (latest.status === "graded")
    return <span className="chip graded">Graded{latest.score != null ? " · " + latest.score : ""}{latest.grade ? " · " + latest.grade : ""}</span>;
  if (latest.status === "returned") return <span className="chip ret"><i />Changes requested</span>;
  return <span className="chip sub"><i />Submitted · awaiting review</span>;
}

export function AssignmentPage({ id, onFail }: { id: string; onFail: (e: Error) => void }) {
  const [a, setA] = useState<Assignment | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [ed, setEd] = useState<EditorModel | null>(null);
  const [pending, setPending] = useState<Pending | null>(null);
  const [reloads, setReloads] = useState(0);
  const reload = useCallback(() => setReloads((n) => n + 1), []);
  const sideRef = useRef<HTMLElement>(null);

  // load the assignment (and the saved code)
  useEffect(() => {
    let gone = false;
    (async () => {
      guard.stop();
      setPending(null);
      if (current.ed) {
        await current.ed.flush();
        current.ed.close();
        current.ed = null;
      }
      setEd(null);
      setA(null);
      await flushQueue();
      let x: Assignment;
      try {
        x = await api<Assignment>("/api/assignments/" + encodeURIComponent(id));
      } catch (e) {
        if (!gone) onFail(e as Error);
        return;
      }
      const waiting = queuedLeaves(x.id);
      if (waiting && x.integrity) {
        // leaves recorded while offline, not on VybeLab yet
        x.integrity = { ...x.integrity, leaves: x.integrity.leaves + waiting };
        x.integrity.locked = x.integrity.locked || x.integrity.leaves >= x.integrity.limit;
      }
      const graded = x.latest && x.latest.status === "graded";
      const writing = isWrite(x) && !graded;
      const strict = x.strict && !graded;
      const locked = strict && x.integrity && x.integrity.locked;
      let d: Draft | null = null;
      if (writing && !locked) {
        try {
          d = await api<Draft>(`/api/assignments/${encodeURIComponent(id)}/draft`);
        } catch {
          d = null;
        }
        const mine = store.get(localKey(id));
        if (mine && !mine.synced && Array.isArray(mine.cells)) d = { cells: mine.cells, updated_at: null, local: true };
      }
      if (gone) return;
      document.title = `VybeLab | Day ${x.day}: ${x.title}`;
      setA(x);
      setDraft(d);
      if (strict) guard.watch(x, reload); // copy and paste are blocked on a strict day, even before Start
      if (writing && !locked && !strict) startEditor(x, d);
      if (strict && !locked && resume.aid === x.id) begin(x, d); // back from a reload: straight to the editor
      resume.aid = null;
    })();
    return () => {
      gone = true;
    };
  }, [id, reloads]); // eslint-disable-line react-hooks/exhaustive-deps

  // leaving the page: stop the guard, save the code
  useEffect(
    () => () => {
      guard.stop();
      const e = current.ed;
      if (e) {
        e.flush();
        e.close();
        current.ed = null;
      }
    },
    [],
  );

  function startEditor(x: Assignment, d: Draft | null) {
    const model = new EditorModel(x, d);
    current.ed = model;
    setEd(model);
    return model;
  }

  function begin(x: Assignment, d: Draft | null) {
    guard.start(x);
    startEditor(x, d);
    requestAnimationFrame(() => {
      (document.querySelector(".qcard .code") as HTMLTextAreaElement | null)?.focus({ preventScroll: true });
    });
    if (document.hidden) guard.hide();
  }

  if (!a) return <Loading />;

  const qs = a.questions || [];
  const graded = !!(a.latest && a.latest.status === "graded");
  const writing = isWrite(a) && !graded;
  const strict = a.strict && !graded;
  const locked = strict && a.integrity && a.integrity.locked;
  const iu = a.integrity || { leaves: 0, limit: 3, locked_at: null };

  const switchMode = async (m: "write" | "upload") => {
    if (m === mode) return;
    mode = m;
    try {
      localStorage.setItem("vl-mode", mode);
    } catch {
      /* private mode */
    }
    await current.ed?.flush();
    reload();
  };

  const checkFromEditor = async () => {
    if (!ed || !session.me) return;
    await ed.flush();
    const nb = buildNotebook(a, ed, session.me.name);
    const bytes = new TextEncoder().encode(JSON.stringify(nb, null, 1));
    setPending({ name: a.expected_filename, size: bytes.length, b64: toBase64(bytes), nb, report: inspect(nb, a.expected_filename, a), fromEditor: true });
    requestAnimationFrame(() => sideRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
  };

  const worksheet = a.worksheet_url ? (
    <p style={{ marginTop: 16 }}>
      <a className="btn" href={a.worksheet_url} download>Download worksheet</a>
    </p>
  ) : null;

  return (
    <div className="page">
      <a className="crumb" href="#/assignments">&larr; All assignments</a>
      <div className="head">
        <div>
          <p className="kicker">Day {pad2(a.day)} · {marksText(a)}</p>
          <h1 className="h1">{a.title}</h1>
          <p className="lead">{a.subtitle || ""}</p>
        </div>
        <Chip latest={a.latest} locked={a.locked} />
      </div>
      {graded || a.strict ? null : (
        <div className="modes" role="group" aria-label="How to hand in">
          <button type="button" aria-pressed={writing} onClick={() => switchMode("write")}>Write code here</button>
          <button type="button" aria-pressed={!writing} onClick={() => switchMode("upload")}>Upload a notebook</button>
        </div>
      )}
      <div className={"grid" + (writing ? " writing" : "")}>
        <div>
          {writing ? (
            <section className="box">
              <h3>How this works</h3>
              <ol className="steps">
                <li>Write your answer to each question in its box below.</li>
                <li>Press <b>Run</b> (or Ctrl + Enter) to run it here. If your code uses input(), type the answer in the box that appears.</li>
                <li>Your code saves by itself. When every answer runs, press <b>Check &amp; submit</b>.</li>
              </ol>
              {worksheet}
            </section>
          ) : (
            <>
              <section className="box">
                <h3>What to hand in</h3>
                <p className="dim" style={{ fontSize: 14, marginBottom: 12 }}>
                  One Jupyter notebook (from Jupyter or Google Colab) with all {qs.length} questions solved and run. Name it like this:
                </p>
                <div className="fname">
                  <span>{a.expected_filename}</span>
                  <CopyButton text={a.expected_filename} />
                </div>
                {worksheet}
              </section>
              <section className="box">
                <h3>Questions and marks</h3>
                <ol className="qs">
                  {qs.map((q) => (
                    <li key={q.n}>
                      <span className="n">Q{q.n}</span>
                      <span>{q.title}</span>
                      <span className="mk">{q.marks}{q.bonus ? <em>+{q.bonus}</em> : null}</span>
                    </li>
                  ))}
                </ol>
                <div className="qs-total">
                  <span>Total</span>
                  <span>{a.total}{a.bonus ? <> <span style={{ color: "var(--accent)" }}>+{a.bonus}</span></> : null}</span>
                </div>
              </section>
            </>
          )}
          {!writing ? null : locked ? (
            <section className="box lockbox">
              <h3>Day {a.day} is locked</h3>
              <p>
                You left the portal {iu.limit} times while working on this day{a.integrity && a.integrity.locked_at ? " (locked " + fmtDate(a.integrity.locked_at) + ")" : ""}, so it
                was locked for malpractice.
              </p>
              <p>You can't change or submit Day {a.day} now. If you think this is a mistake, talk to your mentor. Only they can unlock it.</p>
            </section>
          ) : ed ? (
            <div className="editor">
              {strict ? <GuardBar day={a.day} /> : null}
              <PyStatus />
              {qs.map((q) => <QCard key={q.n} q={q} ed={ed} />)}
            </div>
          ) : strict ? (
            <section className="box gate" id="gate">
              <h3>Before you start</h3>
              <p className="gate-t">Day {a.day} is in strict mode</p>
              <ol className="steps">
                <li><b>Type all your code yourself.</b> Copy and paste are turned off on this page.</li>
                <li><b>Stay on this page until you submit.</b> Switching to another tab, window or app, or closing the page, counts as leaving.</li>
                <li><b>Leaving {iu.limit} times locks Day {a.day}</b> and you can't submit it. Only your mentor can unlock it.</li>
              </ol>
              <p className="dim" style={{ fontSize: 13, marginTop: 12 }}>
                Warnings used so far: {iu.leaves} of {iu.limit}. The questions appear when you start.
              </p>
              <div className="actions">
                <button className="btn main" type="button" onClick={() => begin(a, draft)}>Start Day {a.day} <Arrow /></button>
              </div>
            </section>
          ) : null}
          <section className="box"><h3>Topics</h3><div className="topics">{(a.topics || []).map((t, i) => <span key={i}>{t}</span>)}</div></section>
          <section className="box"><h3>Instructions</h3><ol className="steps">{(a.instructions || []).map((t, i) => <li key={i}>{t}</li>)}</ol></section>
          <section className="box"><h3>Before you submit</h3><ol className="steps">{(a.checklist || []).map((t, i) => <li key={i}>{t}</li>)}</ol></section>
        </div>
        <aside className="side" id="side" ref={sideRef}>
          <Side a={a} ed={ed} pending={pending} setPending={setPending} onCheck={checkFromEditor} reload={reload} />
        </aside>
      </div>
    </div>
  );
}

function CopyButton({ text }: { text: string }) {
  const [label, setLabel] = useState("Copy");
  return (
    <button
      className="btn"
      type="button"
      style={{ minHeight: 36, padding: "0 12px" }}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setLabel("Copied");
        } catch {
          setLabel("Select it");
        }
        setTimeout(() => setLabel("Copy"), 1600);
      }}
    >
      {label}
    </button>
  );
}

function GuardBar({ day }: { day: number }) {
  const s = useStore(guardState);
  if (!s) return <p className="guardbar" id="guardBar" />;
  const used = s.leaves, left = s.limit - used;
  return (
    <p className={"guardbar" + (used ? " warn" : "")} id="guardBar">
      <b>Strict mode</b>
      <span>Stay on this page until you submit. Copy and paste are off.</span>
      <span className="ct">Warnings {used} of {s.limit}{used ? ` · ${left} left before Day ${day} locks` : ""}</span>
    </p>
  );
}

function PyStatus() {
  const s = useStore(pyStatus);
  return (
    <p className={"pystat " + s.status} id="pyStat">
      <i />
      {s.msg}
    </p>
  );
}

/* ---------- the side panel: grade, receipt, upload and checks ---------- */

function Side(props: { a: Assignment; ed: EditorModel | null; pending: Pending | null; setPending: (p: Pending | null) => void; onCheck: () => void; reload: () => void }) {
  const { a, pending } = props;
  const latest = a.latest;
  const graded = !!(latest && latest.status === "graded");
  const lockedDay = !!(a.strict && a.integrity && a.integrity.locked);
  const out = [];
  if (graded && latest) {
    const got: Record<number, { marks: number; bonus: number }> = {};
    (latest.marks || []).forEach((m) => (got[m.n] = m));
    out.push(
      <section className="box" key="grade">
        <h3>Your grade</h3>
        <div className="gradecard">
          <span className="g">{latest.grade || "—"}</span>
          <div>
            <b>{latest.score ?? "—"}</b>
            <span className="dim"> / {a.total}</span>
            <p className="dim" style={{ fontSize: 12 }}>Graded {latest.graded_at ? fmtDate(latest.graded_at) : ""}</p>
          </div>
        </div>
        {latest.marks ? (
          <ol className="qs" style={{ marginTop: 16, paddingTop: 14, borderTop: "1px solid var(--line)" }}>
            {(a.questions || []).map((q) => {
              const m = got[q.n] || { marks: 0, bonus: 0 };
              return (
                <li key={q.n}>
                  <span className="n">Q{q.n}</span>
                  <span>{q.title}</span>
                  <span className="mk">{m.marks} / {q.marks}{m.bonus ? <em>+{m.bonus}</em> : null}</span>
                </li>
              );
            })}
          </ol>
        ) : null}
        {latest.feedback ? (
          <p className="feedback">
            <b style={{ display: "block", fontSize: 11, letterSpacing: ".08em", textTransform: "uppercase", color: "var(--dim)", marginBottom: 6 }}>Mentor feedback</b>
            {latest.feedback}
          </p>
        ) : null}
      </section>,
    );
  } else if (latest && latest.status === "returned" && !pending) {
    out.push(
      <div className="receipt" key="ret" style={{ borderColor: "rgba(255,196,107,.6)", background: "rgba(255,196,107,.07)" }}>
        <div className="top-r"><h4 style={{ color: "var(--warn)" }}>Changes requested</h4></div>
        <p style={{ color: "var(--text)", whiteSpace: "pre-wrap" }}>{latest.feedback || ""}</p>
        <p>
          Make these changes{isWrite(a) ? " in your code, run it again and submit it below" : " in your notebook, save it and upload the new version below"}.{" "}
          {latest.graded_at ? "Sent back " + fmtDate(latest.graded_at) + "." : ""}
        </p>
        {!lockedDay ? <button className="btn delbtn" type="button" onClick={() => askDelete(a, latest.id, props.reload)}>Delete submission</button> : null}
      </div>,
    );
  } else if (latest && !pending) {
    out.push(
      <div className="receipt" key="rec">
        <div className="top-r"><h4>{latest.version > 1 ? "Resubmitted" : "Submitted"}</h4><span className="chip sub"><i />Awaiting review</span></div>
        <p>
          <b>{latest.filename}</b> · {fmtSize(latest.size)}
          <br />
          {fmtDate(latest.submitted_at)}{latest.checks && latest.checks.late ? " · late" : ""}
        </p>
        <p>Your mentor will review it and your grade will show here. You can submit again until it's graded. A new submission replaces this one.</p>
        <p><a href={`/api/submissions/${latest.id}/file`}>Download what you submitted</a></p>
        {!lockedDay ? <button className="btn delbtn" type="button" onClick={() => askDelete(a, latest.id, props.reload)}>Delete submission</button> : null}
      </div>,
    );
  }
  if (!graded && !lockedDay) {
    const title = isWrite(a)
      ? latest ? (latest.status === "returned" ? "Submit your fixed code" : "Submit again") : "Submit your code"
      : latest ? (latest.status === "returned" ? "Upload the fixed version" : "Replace your submission") : "Upload your notebook";
    out.push(
      <section className="box" key="up" style={latest && !pending ? { marginTop: 18 } : undefined}>
        <h3>{title}</h3>
        <div id="up"><Upload {...props} /></div>
      </section>,
    );
  }
  return <>{out}</>;
}

function SaveText({ ed }: { ed: EditorModel }) {
  useSyncExternalStore(ed.subscribe, ed.snapshot);
  return <p className="save-st">{ed.saveText}</p>;
}

function Upload({ a, ed, pending, setPending, onCheck, reload }: Parameters<typeof Side>[0]) {
  const [err, setErr] = useState("");
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const input = useRef<HTMLInputElement>(null);

  if (!pending && a.strict && !ed) {
    return <p className="dim" style={{ fontSize: 14 }}>Press <b style={{ color: "var(--text)" }}>Start Day {a.day}</b> to begin. The submit button appears here once you've started.</p>;
  }
  if (!pending && isWrite(a)) {
    return (
      <>
        <p className="dim" style={{ fontSize: 14 }}>
          When your answers run the way you want, VybeLab turns your code and its output into <b style={{ color: "var(--text)", overflowWrap: "anywhere" }}>{a.expected_filename}</b> and checks it before you submit.
          {a.latest ? " This replaces your current submission." : ""}
        </p>
        {ed ? <SaveText ed={ed} /> : <p className="save-st" />}
        <div className="actions"><button className="btn main" type="button" onClick={onCheck}>Check &amp; submit <Arrow /></button></div>
      </>
    );
  }

  const pick = async (file: File) => {
    setErr("");
    if (!/\.ipynb$/i.test(file.name)) return setErr("Choose a Jupyter notebook: a file ending in .ipynb.");
    if (file.size > 10 * 1024 * 1024) return setErr("That file is larger than 10 MB. Clear large outputs, save and try again.");
    if (!file.size) return setErr("That file is empty.");
    let bytes: Uint8Array, nb: any;
    try {
      bytes = new Uint8Array(await file.arrayBuffer());
      nb = JSON.parse(new TextDecoder().decode(bytes));
      if (!nb || !Array.isArray(nb.cells)) throw new Error();
    } catch {
      return setErr("This file isn't a valid Jupyter notebook. Open it in Jupyter, save it, and try again.");
    }
    setPending({ name: file.name, size: file.size, b64: toBase64(bytes), nb, report: inspect(nb, file.name, a) });
  };

  if (!pending) {
    return (
      <>
        <label
          className={"drop" + (over ? " over" : "")}
          id="drop"
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              input.current?.click();
            }
          }}
          onDragEnter={(e) => { e.preventDefault(); setOver(true); }}
          onDragOver={(e) => { e.preventDefault(); setOver(true); }}
          onDragLeave={(e) => { e.preventDefault(); setOver(false); }}
          onDrop={(e) => {
            e.preventDefault();
            setOver(false);
            const f = e.dataTransfer.files[0];
            if (f) pick(f);
          }}
        >
          <UploadIcon />
          <b>Drop your .ipynb here</b>
          <p>or click to choose the file · up to 10 MB</p>
          <input ref={input} type="file" accept=".ipynb,application/x-ipynb+json" hidden onChange={(e) => e.target.files?.[0] && pick(e.target.files[0])} />
        </label>
        {err ? <p className="err" role="alert">{err}</p> : null}
      </>
    );
  }

  const r = pending.report;
  const item = (ok: boolean, text: ReactNode, key: string) => (
    <li key={key} className={ok ? "ok" : "warn"}><span className="k">{ok ? "✓" : "!"}</span><span>{text}</span></li>
  );
  const send = async () => {
    setErr("");
    setBusy(true);
    try {
      await api(`/api/assignments/${encodeURIComponent(a.id)}/submissions`, {
        method: "POST",
        body: { filename: pending.name, content: pending.b64, note, source: pending.fromEditor ? "editor" : undefined },
      });
      setPending(null);
      toast("Submitted. Your mentor will review it.");
      reload();
    } catch (e) {
      setErr((e as Error).message);
      setBusy(false);
    }
  };
  return (
    <>
      <div className="file">
        <span className="nb">IPYNB</span>
        <div><b>{pending.name}</b><span>{pending.fromEditor ? "Made from your code" : fmtSize(pending.size)} · {r.code_cells} code cells</span></div>
      </div>
      <ul className="checks">
        {pending.fromEditor ? null : item(true, "Notebook opens correctly", "open")}
        {item(r.code_cells >= r.expected_cells, r.code_cells >= r.expected_cells ? `${r.code_cells} code cells for ${r.expected_cells} questions` : `Only ${r.code_cells} code cells for ${r.expected_cells} questions. Is every question there?`, "cells")}
        {item(r.not_run === 0, r.not_run === 0 ? "Every cell has been run" : `${r.not_run} cell${r.not_run > 1 ? "s haven't" : " hasn't"} been run${pending.fromEditor ? " since you last changed the code. Press Run on each question." : ". Run all cells and save before uploading."}`, "run")}
        {item(r.error_cells.length === 0, r.error_cells.length === 0 ? "No errors in the output" : `Cell${r.error_cells.length > 1 ? "s" : ""} ${r.error_cells.join(", ")} show${r.error_cells.length > 1 ? "" : "s"} an error. That's fine only if the worksheet asked you to trigger one.`, "err")}
        {item(r.comment_lines >= r.expected_cells, `${r.comment_lines} comment line${r.comment_lines === 1 ? "" : "s"}${r.comment_lines >= r.expected_cells ? "" : ". Add # comments to explain your code."}`, "com")}
        {pending.fromEditor ? null : item(r.name_ok, r.name_ok ? "File name is correct" : `File name should look like ${a.expected_filename}`, "name")}
      </ul>
      <details className="pv">
        <summary>Preview notebook</summary>
        <div className="cells"><Preview nb={pending.nb} /></div>
      </details>
      <label className="field">
        <span>Note for your mentor (optional)</span>
        <textarea className="note" id="noteIn" maxLength={1000} placeholder="Anything they should know, such as a question you got stuck on" value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      {err ? <p className="err" role="alert">{err}</p> : null}
      {a.latest ? <p className="dim" style={{ fontSize: 13, marginTop: 12 }}>This replaces your current submission. Your mentor will only see this new one, and the old one is deleted.</p> : null}
      <div className="actions">
        <button className="btn main" type="button" disabled={busy} onClick={send}>
          {busy ? <><span className="spin" /> Uploading</> : <>{a.latest ? "Replace submission" : "Submit assignment"} <Arrow /></>}
        </button>
        <button className="btn" type="button" onClick={() => setPending(null)}>{pending.fromEditor ? "Keep editing" : "Choose another file"}</button>
      </div>
    </>
  );
}

function Preview({ nb }: { nb: any }) {
  const cells = (nb.cells || []).slice(0, 40);
  if (!cells.length) return <p className="dim">This notebook has no cells.</p>;
  return (
    <>
      {cells.map((c: any, i: number) => {
        if (c.cell_type === "markdown")
          return <div className="cell md" key={i}><div className="lab">TEXT</div><pre>{clip(srcOf(c), 10)}</pre></div>;
        if (c.cell_type !== "code") return null;
        return (
          <div className="cell" key={i}>
            <div className="lab">In [{c.execution_count ?? " "}]</div>
            <pre>{clip(srcOf(c)) || " "}</pre>
            {(c.outputs || []).map((o: any, j: number) => {
              if (o.output_type === "stream") return <pre className="out" key={j}>{clip(textOf(o.text))}</pre>;
              if (o.output_type === "error") return <pre className="out e" key={j}>{o.ename}: {o.evalue}</pre>;
              const d = o.data || {};
              return d["text/plain"] ? <pre className="out" key={j}>{clip(textOf(d["text/plain"]))}</pre> : null;
            })}
          </div>
        );
      })}
    </>
  );
}

function askDelete(a: Assignment, sid: number, reload: () => void) {
  // an in-page box, not confirm(): a browser dialog can count as leaving the page in strict mode
  showModal({
    title: `Delete your Day ${a.day} submission?`,
    tone: "bad",
    body: (
      <p>
        Your mentor won't see it any more, and it can't be undone. {isWrite(a) ? "Your code stays in the editor, so you can submit again." : "You can upload a new notebook afterwards."}
      </p>
    ),
    render: () => <DeleteButtons sid={sid} reload={reload} />,
  });
}

function DeleteButtons({ sid, reload }: { sid: number; reload: () => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const no = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    no.current?.focus();
  }, []);
  return (
    <>
      {err ? <p className="err" role="alert">{err}</p> : null}
      <div className="actions" style={{ marginTop: 20 }}>
        <button
          className="btn main danger"
          type="button"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            try {
              await api(`/api/submissions/${sid}/delete`, { method: "POST", body: {} });
              closeModal();
              toast("Submission deleted");
              reload();
            } catch (e) {
              setBusy(false);
              setErr((e as Error).message);
            }
          }}
        >
          Delete submission
        </button>
        <button className="btn" type="button" ref={no} onClick={closeModal}>Keep it</button>
      </div>
    </>
  );
}
