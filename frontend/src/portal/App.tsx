// The student portal: login, the list of assignments, one assignment.
import { useEffect, useState, type FormEvent } from "react";
import { fmtDate, marksText, pad2 } from "../lib/format";
import { store } from "../lib/store";
import { Arrow, Loading, ModalHost, PasswordInput, Toast, useHash, useStore } from "../lib/ui";
import type { Me } from "../lib/api";
import { AssignmentPage, Chip, resume } from "./Assignment";
import { current } from "./editor";
import { guard } from "./guard";
import { api, flushQueue, meKey, online, RELOAD_MS, sendIntegrity, session, setLoggedOutHandler, setOnline, UNLOAD } from "./net";
import type { AssignmentSummary } from "./types";

export default function App() {
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  const hash = useHash();

  useEffect(() => {
    setLoggedOutHandler(() => setMe(null));
    (async () => {
      // offline support (production builds only: the dev server serves changing files)
      if (import.meta.env.PROD && "serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
      let user: Me | null = null;
      try {
        user = (await api<{ user: Me | null }>("/api/me", { isLogin: true })).user;
      } catch {
        user = null;
      }
      session.me = user;
      const u = store.get(UNLOAD);
      store.del(UNLOAD);
      if (u && user && u.email === meKey()) {
        if (Date.now() - u.at < RELOAD_MS) resume.aid = u.aid; // a reload: not counted
        else if (!u.counted) await sendIntegrity(u.aid, "leave", "closed the page and came back later");
      }
      if (user) flushQueue();
      setMe(user);
    })();
    const on = () => {
      setOnline(true);
      flushQueue();
      if (current.ed && current.ed.dirty) current.ed.save();
    };
    const off = () => setOnline(false);
    addEventListener("online", on);
    addEventListener("offline", off);
    const t = setInterval(() => {
      if (session.me && (store.get(`vl-q:${meKey()}`) || []).length) flushQueue();
    }, 15000);
    return () => {
      removeEventListener("online", on);
      removeEventListener("offline", off);
      clearInterval(t);
    };
  }, []);

  useEffect(() => {
    if (me && (me.role === "mentor" || me.role === "admin")) location.replace("/" + me.role);
  }, [me]);

  const logout = async () => {
    guard.stop();
    await current.ed?.flush();
    current.ed?.close();
    current.ed = null;
    try {
      await api("/api/logout", { method: "POST", body: {} });
    } catch {
      /* offline: the cookie ends on its own */
    }
    store.keys("vl-c:").forEach(store.del);
    store.keys(`vl-d:${meKey()}:`).forEach((k) => {
      const d = store.get(k);
      if (!d || d.synced) store.del(k);
    });
    session.me = null;
    history.replaceState(null, "", "/login");
    setMe(null);
  };

  let page;
  if (me === undefined) page = <Loading />;
  else if (!me) page = <Login onIn={(u) => { session.me = u; history.replaceState(null, "", "/portal#/assignments"); setMe(u); }} />;
  else if (me.role !== "student") page = <Loading />;
  else if (hash.startsWith("#/a/")) page = <Routed key={hash} id={decodeURIComponent(hash.slice(4))} />;
  else page = <Routed key="list" />;

  return (
    <>
      {me && me.role === "student" ? (
        <header className="top" id="top">
          <a className="brand" href="/" aria-label="VybeLab home"><b>VYBELAB</b><span>Powered by<br />VybeSchool</span></a>
          <div className="who">
            <div className="who-n"><b>{me.name}</b><span>{me.batch || me.email || ""}</span></div>
            <button className="btn" onClick={logout}>Log out</button>
          </div>
        </header>
      ) : null}
      <OfflineBar />
      <main id="app">{page}</main>
      <Toast />
      <ModalHost />
    </>
  );
}

function OfflineBar() {
  const on = useStore(online);
  return (
    <div className="offbar" role="status" hidden={on}>
      {on ? null : <><b>You're offline.</b> Keep working: Python still runs and your code is saved on this computer. Submitting will work when the internet is back.</>}
    </div>
  );
}

/** A page with its own error screen. */
function Routed({ id }: { id?: string }) {
  const [err, setErr] = useState<Error | null>(null);
  useEffect(() => {
    window.scrollTo(0, 0);
  }, []);
  if (err)
    return (
      <div className="page">
        <p className="kicker">/ Something went wrong</p>
        <h1 className="h1">Couldn't load this</h1>
        <p className="lead">{err.message}</p>
        <p style={{ marginTop: 22 }}><a className="btn" href="#/assignments">Back to assignments</a></p>
      </div>
    );
  return id ? <AssignmentPage id={id} onFail={setErr} /> : <List onFail={setErr} />;
}

function Login({ onIn }: { onIn: (u: Me) => void }) {
  const [email, setEmail] = useState("");
  const [pw, setPw] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    document.title = "VybeLab | Student login";
  }, []);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setErr("");
    if (!email.trim() || !pw) return setErr("Enter both your username and your password.");
    setBusy(true);
    try {
      await api("/api/login", { method: "POST", body: { username: email.trim(), password: pw }, isLogin: true });
      const u = (await api<{ user: Me }>("/api/me")).user;
      onIn(u);
    } catch (e2) {
      setErr((e2 as Error).message);
      setBusy(false);
    }
  };
  return (
    <section className="login">
      <div className="login-top">
        <a className="brand" href="/"><b>VYBELAB</b><span>Powered by<br />VybeSchool</span></a>
        <a className="back" href="/">&larr; Back to site</a>
      </div>
      <form className="card" onSubmit={submit} noValidate>
        <p className="kicker">/ Student login</p>
        <h1>WELCOME BACK</h1>
        <p>Log in with the username and password that VybeSchool gave you.</p>
        <label className="field">
          <span>Username or email</span>
          <input className="input" id="email" name="email" autoComplete="username" required spellCheck={false} autoCapitalize="off" autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label className="field">
          <span>Password</span>
          <PasswordInput id="loginId" value={pw} onChange={setPw} />
        </label>
        {err ? <p className="err" role="alert">{err}</p> : null}
        <button className="btn main" type="submit" disabled={busy}>{busy ? <><span className="spin" /> Logging in</> : <>Log in <Arrow /></>}</button>
        <p className="foot">Forgot your password? Ask your mentor or VybeSchool for a new one.<br />Mentor? <a href="/mentor">Log in here</a>.</p>
      </form>
    </section>
  );
}

type ListData = { assignments: AssignmentSummary[]; rank: number | null; ranked: number; score: number | null; grade: string | null };

function List({ onFail }: { onFail: (e: Error) => void }) {
  const [data, setData] = useState<ListData | null>(null);
  useEffect(() => {
    document.title = "VybeLab | Your assignments";
    api<ListData>("/api/assignments").then(setData, onFail);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!data) return <Loading text="Loading assignments" />;
  const list = data.assignments;
  const submitted = list.filter((a) => a.latest).length;
  const graded = list.filter((a) => a.latest && a.latest.status === "graded").length;
  const back = list.filter((a) => a.latest && a.latest.status === "returned").length;
  return (
    <div className="page">
      <p className="kicker">/ Your assignments</p>
      <h1 className="h1">Hi, {session.me?.first_name}</h1>
      <p className="lead">
        {back
          ? `Your mentor sent ${back} assignment${back > 1 ? "s" : ""} back with changes to make. Open ${back > 1 ? "them" : "it"}, fix it and upload again.`
          : "Open a day, upload your Jupyter notebook and submit it. Your mentor reviews it and gives you a grade."}
      </p>
      <div className="stats">
        <div className="stat"><b>{submitted}/{list.length}</b><span>Submitted</span></div>
        <div className="stat"><b>{graded}</b><span>Graded</span></div>
        <div className="stat">
          <b>
            {data.rank ? (
              <>#{data.rank}<small style={{ fontSize: ".45em", color: "var(--dim)", letterSpacing: 0 }}> of {data.ranked} · {data.score}% {data.grade}</small></>
            ) : "—"}
          </b>
          <span>Leaderboard rank</span>
        </div>
      </div>
      <div className="list">
        {list.length ? (
          list.map((a) => (
            <a className="row" href={`#/a/${a.id}`} key={a.id}>
              <span className="day"><small>DAY</small>{pad2(a.day)}</span>
              <span>
                <h2>{a.title}</h2>
                <p className="meta">{a.questions} questions · {marksText(a)}{a.due_at ? " · due " + fmtDate(a.due_at) : ""}</p>
              </span>
              <Chip latest={a.latest} locked={a.locked} />
              <span className="arrow"><Arrow /></span>
            </a>
          ))
        ) : (
          <p className="lead">No assignments yet. Your mentor will add them here.</p>
        )}
      </div>
    </div>
  );
}
