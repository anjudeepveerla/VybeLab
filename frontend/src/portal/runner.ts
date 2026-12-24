// Python in the browser: one Pyodide worker (public/py-worker.mjs), restarted after Stop or a 10-second timeout.
import { createStore } from "../lib/ui";

export type RunResult = {
  status: "ok" | "error" | "input" | "stopped" | "fatal"; result?: string | null; ename?: string; evalue?: string;
  traceback?: string[]; prompt?: string; reason?: string;
};

type Busy = { id: number; onOut: (name: string, text: string) => void; resolve: (r: RunResult) => void; timer: number; reason?: string };

export const pyStatus = createStore<{ status: "idle" | "loading" | "ready" | "error"; msg: string }>({ status: "idle", msg: "" });

class Runner {
  w: Worker | null = null;
  ready: Promise<void> | null = null;
  busy: Busy | null = null;
  seq = 0;
  python = "";

  get status() {
    return pyStatus.get().status;
  }

  setStatus(status: "idle" | "loading" | "ready" | "error", msg?: string) {
    pyStatus.set({
      status,
      msg: msg || (status === "ready" ? `Python ${this.python} ready · runs in your browser, nothing to install`
        : status === "loading" ? "Starting Python… The first time, your browser loads about 13 MB from VybeLab. After that it starts in a second." : ""),
    });
  }

  start(): Promise<void> {
    if (this.ready) return this.ready;
    this.setStatus("loading");
    this.w = new Worker("/py-worker.mjs", { type: "module" });
    this.ready = new Promise<void>((resolve, reject) => {
      this.w!.onmessage = ({ data: d }) => {
        if (d.type === "ready") {
          this.python = d.python;
          this.setStatus("ready");
          resolve();
        } else if (d.type === "fatal") {
          this.setStatus("error", "Python couldn't start: " + d.error + ". Reload the page, or use Upload a notebook.");
          reject(new Error(d.error));
          this.reset();
        } else if (d.type === "out" && this.busy && d.id === this.busy.id) this.busy.onOut(d.name, d.text);
        else if (d.type === "done" && this.busy && d.id === this.busy.id) {
          const b = this.busy;
          this.busy = null;
          clearTimeout(b.timer);
          b.resolve(d);
        }
      };
      this.w!.onerror = (e) => {
        e.preventDefault();
        this.setStatus("error", "Python couldn't start in this browser. Try an up-to-date Chrome, Edge, Firefox or Safari, or use Upload a notebook.");
        reject(new Error("worker error"));
        this.reset();
      };
    });
    this.ready.catch(() => {});
    return this.ready;
  }

  reset() {
    this.w?.terminate();
    this.w = null;
    this.ready = null;
    const b = this.busy;
    this.busy = null;
    if (b) {
      clearTimeout(b.timer);
      b.resolve({ status: "stopped", reason: b.reason || "stop" });
    }
  }

  async run(code: string, inputs: string[], label: string, onOut: Busy["onOut"]): Promise<RunResult> {
    await this.start();
    return new Promise((resolve) => {
      const id = ++this.seq;
      this.busy = { id, onOut, resolve, timer: window.setTimeout(() => this.stop("timeout"), 10000) };
      this.w!.postMessage({ type: "run", id, code, inputs, label });
    });
  }

  stop(reason: string) {
    if (this.busy) this.busy.reason = reason;
    this.reset();
    this.start(); // warm a fresh Python for the next run
  }
}

export const runner = new Runner();
