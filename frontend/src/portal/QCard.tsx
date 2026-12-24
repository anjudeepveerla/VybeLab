// One question in the code editor: its text, a code box, Run / Stop / Clear, and the output.
import { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore, type KeyboardEvent } from "react";
import type { EditorModel } from "./editor";
import { runner } from "./runner";
import type { Output, Question } from "./types";

function insertText(ta: HTMLTextAreaElement, text: string) {
  ta.focus();
  let ok = false;
  try {
    ok = document.execCommand("insertText", false, text); // keeps the browser's undo history
  } catch {
    /* old browser */
  }
  if (!ok) {
    ta.setRangeText(text, ta.selectionStart, ta.selectionEnd, "end");
    ta.dispatchEvent(new Event("input", { bubbles: true }));
  }
}

function shiftLines(ta: HTMLTextAreaElement, outdent: boolean) {
  const v = ta.value, s = ta.selectionStart, e = ta.selectionEnd;
  const start = v.lastIndexOf("\n", s - 1) + 1;
  const endNl = v.indexOf("\n", e > s && v[e - 1] === "\n" ? e - 1 : e);
  const end = endNl === -1 ? v.length : endNl;
  const out = v.slice(start, end).split("\n").map((l) => (outdent ? l.replace(/^ {1,4}/, "") : "    " + l)).join("\n");
  ta.setSelectionRange(start, end);
  insertText(ta, out);
  ta.setSelectionRange(start, start + out.length);
}

export function OutputView({ outputs }: { outputs: Output[] }) {
  return (
    <>
      {outputs.map((o, i) => {
        if (o.output_type === "stream") return <span key={i} className={o.name === "stderr" ? "stderr" : ""}>{o.text}</span>;
        if (o.output_type === "execute_result")
          return (
            <span key={i} className="res">
              <i>Out[{o.execution_count}]:</i> {(o.data || {})["text/plain"]}
              {"\n"}
            </span>
          );
        if (o.output_type === "error")
          return (
            <span key={i} className="e">
              {o.traceback && o.traceback.length ? o.traceback.join("\n") : `${o.ename}: ${o.evalue}`}
              {"\n"}
            </span>
          );
        return null;
      })}
    </>
  );
}

export function QCard({ q, ed }: { q: Question; ed: EditorModel }) {
  useSyncExternalStore(ed.subscribe, ed.snapshot);
  const st = ed.cells[q.n];
  const ta = useRef<HTMLTextAreaElement>(null);
  const esc = useRef(false);
  const [inputValue, setInputValue] = useState("");
  const lines = st.code.split("\n").length;

  const size = () => {
    const el = ta.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = Math.max(96, el.scrollHeight) + "px";
  };
  useLayoutEffect(() => {
    if (ta.current && ta.current.value !== st.code) ta.current.value = st.code;
    size();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (st.waiting) setInputValue("");
  }, [st.waiting]);

  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    const t = e.currentTarget;
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey || e.shiftKey)) {
      e.preventDefault();
      ed.run(q.n);
      return;
    }
    if (e.key === "Escape") {
      esc.current = true;
      return;
    }
    if (e.key === "Tab" && !e.ctrlKey && !e.altKey && !e.metaKey) {
      if (esc.current) {
        esc.current = false; // Esc then Tab leaves the box
        return;
      }
      e.preventDefault();
      if (e.shiftKey || t.value.slice(t.selectionStart, t.selectionEnd).includes("\n")) shiftLines(t, e.shiftKey);
      else insertText(t, "    ");
      return;
    }
    esc.current = false;
    if (e.key === "Enter" && !e.nativeEvent.isComposing) {
      e.preventDefault();
      const before = t.value.slice(0, t.selectionStart);
      const line = before.slice(before.lastIndexOf("\n") + 1);
      let indent = (line.match(/^[ \t]*/) || [""])[0];
      if (line.replace(/#.*$/, "").trimEnd().endsWith(":")) indent += "    ";
      insertText(t, "\n" + indent);
      return;
    }
    if (e.key === "Backspace" && t.selectionStart === t.selectionEnd) {
      const before = t.value.slice(0, t.selectionStart);
      const line = before.slice(before.lastIndexOf("\n") + 1);
      if (line.length && /^ +$/.test(line) && line.length % 4 === 0) {
        e.preventDefault();
        t.setSelectionRange(t.selectionStart - 4, t.selectionStart);
        let ok = false;
        try {
          ok = document.execCommand("delete");
        } catch {
          /* old browser */
        }
        if (!ok) {
          t.setRangeText("", t.selectionStart, t.selectionEnd, "end");
          t.dispatchEvent(new Event("input", { bubbles: true }));
        }
      }
    }
  };

  const running = !!st.running;
  const cnt = st.running
    ? st.running === "running" ? "In [*] running" : "In [*] starting Python…"
    : st.waiting ? "In [*] waiting for input"
    : st.fatal ? "Python isn't available"
    : st.count != null ? `In [${st.count}]` : "Not run yet";
  const showOut = running || !!st.waiting || !!st.fatal || st.count != null;
  const stale = !running && !st.waiting && st.count != null && st.ran !== st.code;

  return (
    <section className="qcard" id={`qc-${q.n}`} data-n={q.n}>
      <header>
        <span className="qn">Q{q.n}</span>
        <b>{q.title}</b>
        <span className="mk">
          {q.marks} marks{q.bonus ? <> <em style={{ fontStyle: "normal", color: "var(--accent)" }}>+{q.bonus} bonus</em></> : null}
        </span>
      </header>
      {q.text ? <div className="qtext">{q.text}</div> : null}
      <div className="ed">
        <div className="gut" aria-hidden="true">{Array.from({ length: lines }, (_, i) => i + 1).join("\n")}</div>
        <textarea
          ref={ta}
          className="code"
          spellCheck={false}
          autoCapitalize="off"
          autoComplete="off"
          autoCorrect="off"
          wrap="off"
          aria-label={`Code for question ${q.n}`}
          placeholder={`# Write your code for Q${q.n} here`}
          defaultValue={st.code}
          onInput={(e) => {
            ed.setCode(q.n, e.currentTarget.value);
            size();
          }}
          onKeyDown={onKey}
        />
      </div>
      <div className="cbar">
        <button className="btn main run" type="button" disabled={running} onClick={() => ed.run(q.n)}>▶ Run</button>
        <button className="btn stop" type="button" hidden={!running} onClick={() => runner.stop("stop")}>■ Stop</button>
        <button className="btn clear" type="button" hidden={st.count == null || running} onClick={() => ed.clear(q.n)}>Clear output</button>
        <span className="cnt">{cnt}</span>
        <span className="kb">Ctrl + Enter runs · Esc then Tab leaves the box</span>
      </div>
      <div className="outp" hidden={!showOut}>
        <pre className="o" aria-live="polite">
          {st.fatal ? (
            <span className="e">Python couldn't start in this browser. Reload the page, or switch to Upload a notebook.</span>
          ) : running || st.waiting ? (
            (st.live || []).map((s, i) => <span key={i} className={s.name === "stderr" ? "stderr" : ""}>{s.text}</span>)
          ) : st.outputs.length ? (
            <OutputView outputs={st.outputs} />
          ) : (
            <span className="empty">(no output)</span>
          )}
        </pre>
        <form
          className="inrow"
          hidden={!st.waiting}
          onSubmit={(e) => {
            e.preventDefault();
            ed.input(q.n, inputValue);
          }}
        >
          <label>{st.waiting?.prompt ? "Your input ↓" : "The program is waiting for input"}</label>
          {st.waiting ? (
            <input type="text" autoComplete="off" spellCheck={false} aria-label="Input for the program" autoFocus value={inputValue} onChange={(e) => setInputValue(e.target.value)} />
          ) : null}
          <button className="btn" type="submit">Enter</button>
        </form>
        <p className="stale-note" hidden={!stale}>You changed the code after running it. Run it again so your mentor sees the new output.</p>
      </div>
    </section>
  );
}
