// The in-portal code editor's state: one cell per question, autosaved to this computer at once
// and to VybeLab shortly after (or when the internet is back).
import { fmtClock } from "../lib/format";
import { store } from "../lib/store";
import { toast } from "../lib/ui";
import { localKey, setOnline } from "./net";
import { runner } from "./runner";
import type { Assignment, Output } from "./types";

export type Cell = {
  n: number; code: string; inputs: string[]; count: number | null; ran: string | null; outputs: Output[];
  running?: "starting" | "running" | null; live?: { name: string; text: string }[]; waiting?: { prompt: boolean } | null;
  fatal?: boolean;
};
type DraftCell = Pick<Cell, "n" | "code" | "inputs" | "count" | "ran" | "outputs">;
export type Draft = { cells: DraftCell[] | null; updated_at: string | null; local?: boolean };

const clipText = (s: string) => (s.length > 20000 ? s.slice(0, 20000) + "\n[… output shortened]" : s);

export class EditorModel {
  a: Assignment;
  cells: Record<number, Cell> = {};
  dirty = false;
  ver = 0;
  count = 0;
  saveText = "";
  version = 0; // bumps on every change, for React
  closed = false;
  private timer: number | undefined;
  private ltimer: number | undefined;
  private subs = new Set<() => void>();

  constructor(a: Assignment, draft: Draft | null) {
    this.a = a;
    const saved: Record<number, Partial<DraftCell>> = {};
    (draft?.cells || []).forEach((c) => {
      if (c && c.n != null) saved[c.n] = c;
    });
    for (const q of a.questions || []) {
      const s = saved[q.n] || {};
      const st: Cell = {
        n: q.n,
        code: typeof s.code === "string" ? s.code : "",
        inputs: Array.isArray(s.inputs) ? s.inputs.map(String) : [],
        count: Number.isInteger(s.count) ? (s.count as number) : null,
        ran: typeof s.ran === "string" ? s.ran : null,
        outputs: Array.isArray(s.outputs) ? s.outputs : [],
      };
      this.count = Math.max(this.count, st.count || 0);
      this.cells[q.n] = st;
    }
    this.saveText = draft?.updated_at ? "Saved " + fmtClock(draft.updated_at) : "Your code saves automatically as you type.";
    if (draft?.local) {
      // code from this computer that hadn't reached VybeLab yet
      this.dirty = true;
      this.ver = 1;
      this.saveText = "Restored your latest code from this computer. Saving…";
      this.save();
    }
    runner.start().catch(() => {});
  }

  subscribe = (f: () => void) => {
    this.subs.add(f);
    return () => this.subs.delete(f);
  };
  snapshot = () => this.version;
  emit() {
    this.version++;
    this.subs.forEach((f) => f());
  }
  setSave(text: string) {
    this.saveText = text;
    this.emit();
  }

  setCode(n: number, code: string) {
    this.cells[n].code = code;
    this.markDirty();
  }

  clear(n: number) {
    Object.assign(this.cells[n], { outputs: [], count: null, ran: null, inputs: [], waiting: null });
    this.markDirty();
  }

  draftCells(): DraftCell[] {
    return Object.values(this.cells).map((c) => ({ n: c.n, code: c.code, inputs: c.inputs, count: c.count, ran: c.ran, outputs: c.outputs }));
  }

  saveLocal() {
    clearTimeout(this.ltimer);
    store.set(localKey(this.a.id), { cells: this.draftCells(), synced: false, at: Date.now() });
  }

  markSynced() {
    const k = localKey(this.a.id);
    const cur = store.get(k);
    if (cur) store.set(k, Object.assign(cur, { synced: true }));
  }

  markDirty(now = false) {
    this.dirty = true;
    this.ver++;
    clearTimeout(this.ltimer);
    this.ltimer = window.setTimeout(() => this.saveLocal(), 250); // on this computer first, straight away
    clearTimeout(this.timer);
    this.timer = window.setTimeout(() => this.save(), now ? 0 : 1200);
    this.setSave("Saving…");
  }

  async save(keepalive = false): Promise<void> {
    if (!this.dirty) return;
    this.dirty = false;
    clearTimeout(this.timer);
    const ver = this.ver;
    const url = `/api/assignments/${encodeURIComponent(this.a.id)}/draft`;
    const body = JSON.stringify({ cells: this.draftCells() });
    const init: RequestInit = { method: "POST", credentials: "same-origin", headers: { "X-VybeLab": "1", "Content-Type": "application/json" }, body };
    if (keepalive) {
      try {
        fetch(url, { ...init, keepalive: true });
      } catch {
        /* the page is closing */
      }
      return;
    }
    try {
      const r = await fetch(url, init);
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.error || "Couldn't save");
      setOnline(true);
      if (this.ver === ver) this.markSynced();
      if (!this.dirty && !this.closed) this.setSave("Saved " + fmtClock(d.updated_at));
    } catch (err) {
      this.dirty = true;
      const offline = err instanceof TypeError; // fetch itself failed: no connection
      if (offline) setOnline(false);
      if (!this.closed)
        this.setSave(offline ? "Offline: saved on this computer. It will save to VybeLab when the internet is back." : "Not saved yet: " + (err as Error).message + ". Retrying…");
      clearTimeout(this.timer);
      this.timer = window.setTimeout(() => this.save(), 5000);
    }
  }

  async flush() {
    if (this.dirty) await this.save();
  }

  /** On leaving the page: keep what's unsaved, here and (if it gets there) on VybeLab. */
  close() {
    this.closed = true;
    clearTimeout(this.ltimer);
    if (this.dirty) this.saveLocal();
  }

  async run(n: number, fresh = true) {
    const st = this.cells[n];
    if (!st) return;
    if (runner.busy) {
      toast("Another question is still running. Wait for it, or press Stop.");
      return;
    }
    if (!st.code.trim()) {
      toast(`Write some code for Q${n} first.`);
      return;
    }
    if (fresh) st.inputs = [];
    const code = st.code;
    st.live = [];
    st.waiting = null;
    st.fatal = false;
    st.running = runner.status === "ready" ? "running" : "starting";
    this.emit();
    const onOut = (name: string, text: string) => {
      const last = st.live![st.live!.length - 1];
      if (last && last.name === name) last.text += text;
      else st.live!.push({ name, text });
      this.emit();
    };
    let r;
    try {
      r = await runner.run(code, st.inputs, `<Q${n}>`, onOut);
    } catch {
      r = { status: "fatal" as const };
    }
    if (this.closed) return; // the student left this page
    st.running = null;
    if (r.status === "fatal") {
      st.live = undefined;
      st.waiting = null;
      st.fatal = true;
      this.emit();
      return;
    }
    if (r.status === "input") {
      st.waiting = { prompt: !!r.prompt };
      this.emit();
      return;
    }
    const count = ++this.count;
    const outputs: Output[] = (st.live || []).map((s) => ({ output_type: "stream", name: s.name, text: clipText(s.text) }));
    if (r.status === "ok" && r.result != null)
      outputs.push({ output_type: "execute_result", execution_count: count, data: { "text/plain": clipText(String(r.result)) }, metadata: {} });
    if (r.status === "error") outputs.push({ output_type: "error", ename: r.ename || "", evalue: r.evalue || "", traceback: r.traceback || [] });
    if (r.status === "stopped")
      outputs.push({ output_type: "error", ename: "KeyboardInterrupt", evalue: "", traceback: [r.reason === "timeout" ? "Stopped after 10 seconds. Check for a loop that never ends." : "Stopped."] });
    Object.assign(st, { count, ran: code, outputs, live: undefined, fatal: false });
    this.markDirty(true);
  }

  input(n: number, value: string) {
    this.cells[n].inputs.push(value);
    this.run(n, false);
  }
}

/* The editor on screen, if any: page-level events (closing the tab, coming back online) need it. */
export const current = { ed: null as EditorModel | null };

addEventListener("pagehide", () => {
  const ed = current.ed;
  if (ed && ed.dirty) {
    ed.saveLocal();
    ed.save(true);
  }
});
addEventListener("beforeunload", () => {
  if (current.ed && current.ed.dirty) current.ed.save(true);
});
