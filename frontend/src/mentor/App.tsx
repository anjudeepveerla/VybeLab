// The mentor dashboard: review queue, students, leaderboard, assignments. The admin can use it too.
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import type { Me } from "../lib/api";
import { Arrow, askText, Loading, ModalHost, PasswordInput, toast, Toast, useHash, useStore } from "../lib/ui";
import { Assignments, Editor, Leaderboard } from "./Assignments";
import { Review, SubmissionView } from "./Review";
import { api, cohortsStore, cohortStore, loadCohorts, post, queueCount, setCohort, setLoggedOut } from "./shared";
import { Students } from "./Students";

export default function App() {
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  const [note, setNote] = useState("");
  const [ready, setReady] = useState(false);
  const hash = useHash();

  useEffect(() => {
    setLoggedOut(() => setMe(null));
    api<{ user: Me | null }>("/api/me", { isLogin: true }).then((d) => setMe(d.user), () => setMe(null));
  }, []);

  useEffect(() => {
    if (me && me.role !== "mentor" && me.role !== "admin") {
      setNote("You're logged in as a student. Log in with a mentor account to open the dashboard.");
      setMe(null);
    }
    if (me && !ready) loadCohorts().then(() => setReady(true));
    if (me === null) document.title = "VybeLab | Mentor login";
  }, [me]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    window.scrollTo(0, 0);
  }, [hash]);

  if (me === undefined) return <main id="app"><Loading /></main>;
  if (!me) return <><main id="app"><Login note={note} onIn={setMe} /></main><Toast /></>;

  const [path, query] = hash.slice(1).split("?");
  let m: RegExpMatchArray | null;
  let tab = "review";
  let page;
  if (!ready) page = <Loading />;
  else if ((m = path.match(/^\/s\/(\d+)$/))) page = <SubmissionView key={m[1]} id={m[1]} />;
  else if (path === "/students") (tab = "students"), (page = <Students />);
  else if (path === "/leaderboard") (tab = "leaderboard"), (page = <Leaderboard />);
  else if (path === "/assignments") (tab = "assignments"), (page = <Assignments />);
  else if ((m = path.match(/^\/assignments\/([a-z0-9-]+)$/))) (tab = "assignments"), (page = <Editor key={m[1]} id={m[1]} />);
  else page = <Review key={hash} params={query ? new URLSearchParams(query) : null} me={me} />;

  const logout = async () => {
    try {
      await post("/api/logout");
    } catch {
      /* the cookie ends on its own */
    }
    history.replaceState(null, "", "/mentor");
    setNote("");
    setReady(false);
    setMe(null);
  };

  return (
    <>
      <header className="top" id="top">
        <a className="brand" href="#/review" aria-label="Mentor dashboard"><b>VYBELAB</b><span>Mentor<br />dashboard</span></a>
        <Tabs tab={tab} />
        <div className="who">
          <CohortSelect />
          <div className="who-n"><b>{me.name}</b><span className="mrole">{me.role === "admin" ? "Admin" : "Mentor"}</span></div>
          <button className="btn" onClick={logout}>Log out</button>
        </div>
      </header>
      <main id="app">{page}</main>
      <Toast />
      <ModalHost />
    </>
  );
}

function Tabs({ tab }: { tab: string }) {
  const n = useStore(queueCount);
  const t = (name: string, label: string, extra?: ReactNode) => (
    <a href={"#/" + name} aria-current={tab === name ? "page" : undefined}>{label}{extra}</a>
  );
  return (
    <nav className="tabs" aria-label="Mentor sections">
      {t("review", "Review ", n ? <i id="qCount">{n}</i> : null)}
      {t("students", "Students")}
      {t("leaderboard", "Leaderboard")}
      {t("assignments", "Assignments")}
    </nav>
  );
}

function CohortSelect() {
  const cohort = useStore(cohortStore);
  const cohorts = useStore(cohortsStore) || [];
  const change = async (v: string) => {
    if (v === "__new") {
      const name = await askText("New cohort", "Name of the new cohort", { placeholder: "Cohort 5" });
      if (!name) return;
      try {
        const c = await post("/api/mentor/cohorts", { name });
        toast(c.name + " created. Import its class on the Students tab.");
        v = c.name;
      } catch (e) {
        toast((e as Error).message);
        return;
      }
    }
    setCohort(v);
    await loadCohorts();
  };
  return (
    <select className="input cohort-sel" aria-label="Cohort" value={cohort} onChange={(e) => change(e.target.value)}>
      <option value="">All cohorts</option>
      {cohorts.map((c) => <option key={c.name} value={c.name}>{c.name}</option>)}
      <option value="__new">+ New cohort…</option>
    </select>
  );
}

function Login({ note, onIn }: { note: string; onIn: (u: Me) => void }) {
  const [email, setEmail] = useState("");
  const [id, setId] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setErr("");
    if (!email.trim() || !id.trim()) return setErr("Enter both your email and your login ID.");
    setBusy(true);
    try {
      await api("/api/login", { method: "POST", body: { email: email.trim(), login_id: id.trim(), role: "mentor" }, isLogin: true });
      const u = (await api<{ user: Me }>("/api/me", { isLogin: true })).user;
      history.replaceState(null, "", "/mentor#/review");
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
        <p className="kicker">/ Mentor login</p>
        <h1>REVIEW &amp; GRADE</h1>
        <p>{note || "Log in with your mentor email and login ID."}</p>
        <label className="field"><span>Email</span><input className="input" id="email" type="email" autoComplete="username" required placeholder="you@example.com" autoFocus value={email} onChange={(e) => setEmail(e.target.value)} /></label>
        <label className="field"><span>Mentor login ID</span><PasswordInput id="loginId" value={id} onChange={setId} label="login ID" /></label>
        {err ? <p className="err" role="alert">{err}</p> : null}
        <button className="btn main" type="submit" disabled={busy}>{busy ? <><span className="spin" /> Logging in</> : <>Log in <Arrow /></>}</button>
        <p className="foot">Student? <a href="/login">Log in here</a> to upload assignments.</p>
      </form>
    </section>
  );
}
