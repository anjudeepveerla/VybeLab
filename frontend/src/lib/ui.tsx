// Toasts, the in-page dialog (never a browser confirm(): in strict mode that would count as leaving), icons.
import React, { useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from "react";

/* ---------- a tiny shared store ---------- */
export function createStore<T>(initial: T) {
  let value = initial;
  const subs = new Set<() => void>();
  return {
    get: () => value,
    set(v: T) {
      value = v;
      subs.forEach((f) => f());
    },
    subscribe(f: () => void) {
      subs.add(f);
      return () => subs.delete(f);
    },
  };
}
export function useStore<T>(s: ReturnType<typeof createStore<T>>): T {
  return useSyncExternalStore(s.subscribe, s.get, s.get);
}

/* ---------- toast ---------- */
const toastStore = createStore<{ msg: string; id: number } | null>(null);
let toastTimer: number | undefined;
export function toast(msg: string) {
  toastStore.set({ msg, id: Date.now() });
  clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => toastStore.set(null), 3200);
}
let lastToast = "";
export function Toast() {
  const t = useStore(toastStore);
  if (t) lastToast = t.msg;
  return (
    <div className={"toast" + (t ? " on" : "")} role="status" aria-live="polite">
      {t ? t.msg : lastToast}
    </div>
  );
}

/* ---------- dialog ---------- */
export type ModalSpec = {
  title: string;
  body: ReactNode;
  tone?: string;
  top?: ReactNode;
  /** One button that closes the dialog (the portal's warnings), or custom content via `render`. */
  button?: string;
  onClose?: () => void;
  render?: (close: () => void) => ReactNode;
};
const modalStore = createStore<ModalSpec | null>(null);
export const showModal = (m: ModalSpec) => modalStore.set(m);
export const closeModal = () => modalStore.set(null);
export const modalOpen = () => modalStore.get() !== null;

export function ModalHost({ className = "gmodal", boxClass = "gbox" }: { className?: string; boxClass?: string }) {
  const m = useStore(modalStore);
  const btn = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    btn.current?.focus();
  }, [m]);
  if (!m) return null;
  const close = () => {
    closeModal();
    m.onClose?.();
  };
  return (
    <div className={className} id="gModal">
      <div className={`${boxClass} ${m.tone || ""}`} role="alertdialog" aria-modal="true" aria-labelledby="gTitle">
        {m.top}
        <h2 id="gTitle">{m.title}</h2>
        {m.body}
        {m.render ? (
          m.render(closeModal)
        ) : (
          <button className="btn main" type="button" ref={btn} onClick={close}>
            {m.button || "OK"}
          </button>
        )}
      </div>
    </div>
  );
}

/* ---------- small pieces ---------- */
export const Arrow = () => (
  <svg className="ico" viewBox="0 0 16 16" aria-hidden="true">
    <path d="M2 8h11M9 4l4 4-4 4" />
  </svg>
);

export const UploadIcon = () => (
  <svg viewBox="0 0 40 40" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
    <path d="M20 27V8M12 15l8-8 8 8" strokeLinecap="square" />
    <path d="M7 25v8h26v-8" />
  </svg>
);

export const Spin = () => <span className="spin" />;

export function Loading({ text = "Loading" }: { text?: string }) {
  return (
    <p className="loading">
      <Spin />
      &nbsp; {text}
    </p>
  );
}

/** The location hash, kept in React state (the pages route with #/... like the first VybeLab). */
export function useHash(): string {
  const [h, setH] = useState(location.hash);
  useEffect(() => {
    const f = () => setH(location.hash);
    addEventListener("hashchange", f);
    return () => removeEventListener("hashchange", f);
  }, []);
  return h;
}

/** A password box with a SHOW/HIDE button. */
export function PasswordInput(props: { id: string; value: string; onChange: (v: string) => void; label?: string }) {
  const [shown, setShown] = useState(false);
  return (
    <span className="pw">
      <input
        className="input"
        id={props.id}
        type={shown ? "text" : "password"}
        autoComplete="current-password"
        required
        spellCheck={false}
        autoCapitalize="off"
        value={props.value}
        onChange={(e) => props.onChange(e.target.value)}
      />
      <button type="button" aria-label={(shown ? "Hide " : "Show ") + (props.label || "password")} onClick={() => setShown(!shown)}>
        {shown ? "HIDE" : "SHOW"}
      </button>
    </span>
  );
}

/* ---------- in-page confirm() and prompt() ---------- */
function AskButtons({ yes, no, tone, done }: { yes: string; no: string; tone?: string; done: (v: boolean) => void }) {
  const ref = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    ref.current?.focus();
  }, []);
  return (
    <div className="actions" style={{ marginTop: 20 }}>
      <button className={"btn main" + (tone === "bad" ? " danger" : "")} type="button" onClick={() => done(true)}>{yes}</button>
      <button className="btn" type="button" ref={ref} onClick={() => done(false)}>{no}</button>
    </div>
  );
}

/** Ask a yes/no question in the page. Resolves true for yes. */
export function ask(title: string, body: ReactNode, yes = "Yes", opts: { no?: string; tone?: string } = {}): Promise<boolean> {
  return new Promise((resolve) => {
    showModal({
      title,
      tone: opts.tone,
      body: typeof body === "string" ? <p>{body}</p> : body,
      render: () => (
        <AskButtons yes={yes} no={opts.no || "Cancel"} tone={opts.tone} done={(v) => { closeModal(); resolve(v); }} />
      ),
    });
  });
}

function AskTextForm({ label, placeholder, yes, done }: { label: string; placeholder?: string; yes: string; done: (v: string | null) => void }) {
  const [v, setV] = useState("");
  return (
    <form onSubmit={(e) => { e.preventDefault(); done(v.trim() || null); }}>
      <label className="field"><span>{label}</span><input className="input" autoFocus value={v} placeholder={placeholder} onChange={(e) => setV(e.target.value)} /></label>
      <div className="actions" style={{ marginTop: 20 }}>
        <button className="btn main" type="submit">{yes}</button>
        <button className="btn" type="button" onClick={() => done(null)}>Cancel</button>
      </div>
    </form>
  );
}

/** Ask for one line of text in the page. Resolves null when cancelled. */
export function askText(title: string, label: string, opts: { placeholder?: string; yes?: string } = {}): Promise<string | null> {
  return new Promise((resolve) => {
    showModal({
      title,
      body: null,
      render: () => <AskTextForm label={label} placeholder={opts.placeholder} yes={opts.yes || "Create"} done={(v) => { closeModal(); resolve(v); }} />,
    });
  });
}

/** A Copy button that says Copied for a moment. */
export function CopyBtn({ text, style }: { text: string; style?: React.CSSProperties }) {
  const [label, setLabel] = useState("Copy");
  return (
    <button className="btn" type="button" style={style} onClick={async () => {
      try { await navigator.clipboard.writeText(text); setLabel("Copied"); } catch { setLabel("Select it"); }
      setTimeout(() => setLabel("Copy"), 1600);
    }}>{label}</button>
  );
}

/** A drop zone for one file (click, keyboard or drag and drop). */
export function DropZone(props: { accept: string; onFile: (f: File) => void; children: ReactNode; style?: React.CSSProperties; id?: string }) {
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  return (
    <label className={"drop" + (over ? " over" : "")} id={props.id} tabIndex={0} style={props.style}
      onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.current?.click(); } }}
      onDragEnter={(e) => { e.preventDefault(); setOver(true); }}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }}
      onDragLeave={(e) => { e.preventDefault(); setOver(false); }}
      onDrop={(e) => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files[0]; if (f) props.onFile(f); }}>
      {props.children}
      <input ref={input} type="file" accept={props.accept} hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) props.onFile(f); e.target.value = ""; }} />
    </label>
  );
}
