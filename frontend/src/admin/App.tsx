// The admin panel: overview, cohorts, students, mentors, assignments, insights and settings.
import { useEffect, useState, type FormEvent } from "react";
import type { Me } from "../lib/api";
import { Arrow, Loading, ModalHost, PasswordInput, Toast, useHash } from "../lib/ui";
import { TipHost } from "./kit";
import { api, Assignments, CohortPage, Cohorts, Insights, MentorPage, Mentors, Overview, post, setLoggedOut, Settings, Students } from "./Pages";

const TABS: [string, string][] = [["overview", "Overview"], ["cohorts", "Cohorts"], ["students", "Students"], ["mentors", "Mentors"], ["assignments", "Assignments"], ["insights", "Insights"]];

export default function App() {
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  const hash = useHash();
  useEffect(() => {
    setLoggedOut(() => setMe(null));
    api<{ user: Me | null }>("/api/me", { isLogin: true }).then((d) => setMe(d.user && d.user.role === "admin" ? d.user : null), () => setMe(null));
  }, []);
  useEffect(() => {
    window.scrollTo(0, 0);
    document.title = me ? "VybeLab | Admin" : "VybeLab | Admin login";
  }, [hash, me]);

  if (me === undefined) return <main id="app"><Loading /></main>;
  if (!me) return <><main id="app"><Login onIn={setMe} /></main><Toast /></>;

  const h = hash.replace(/^#\/?/, "").split("/");
  let page;
  if (h[0] === "cohorts" && h[1] === "new") page = <Cohorts key="new" openNew />;
  else if (h[0] === "cohorts" && h[1]) page = <CohortPage key={h[1]} id={+h[1]} />;
  else if (h[0] === "cohorts") page = <Cohorts key="list" />;
  else if (h[0] === "students") page = <Students />;
  else if (h[0] === "mentors" && h[1]) page = <MentorPage key={h[1]} id={+h[1]} />;
  else if (h[0] === "mentors") page = <Mentors />;
  else if (h[0] === "assignments") page = <Assignments />;
  else if (h[0] === "insights") page = <Insights />;
  else if (h[0] === "settings") page = <Settings />;
  else page = <Overview />;
  const tab = h[0] === "settings" ? "" : TABS.some(([k]) => k === h[0]) ? h[0] : "overview";

  const logout = async () => {
    try {
      await post("/api/logout");
    } catch {
      /* the cookie ends on its own */
    }
    history.replaceState(null, "", "/admin");
    setMe(null);
  };

  return (
    <>
      <header className="top" id="top">
        <a className="brand" href="#/overview" aria-label="Admin panel"><b>VYBELAB</b><span>Admin<br />panel</span></a>
        <nav className="tabs" aria-label="Admin sections">
          {TABS.map(([k, l]) => <a key={k} href={"#/" + k} aria-current={tab === k ? "page" : undefined}>{l}</a>)}
        </nav>
        <div className="who">
          <div className="who-n"><b>{me.name}</b><span className="arole">Admin · <a href="#/settings" style={{ color: "inherit" }}>Settings</a></span></div>
          <button className="btn" onClick={logout}>Log out</button>
        </div>
      </header>
      <main id="app">{page}</main>
      <Toast />
      <TipHost />
      <ModalHost />
    </>
  );
}

function Login({ onIn }: { onIn: (u: Me) => void }) {
  const [username, setUsername] = useState("");
  const [pw, setPw] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setErr("");
    if (!username.trim() || !pw) return setErr("Enter the admin username and password.");
    setBusy(true);
    try {
      await api("/api/login", { method: "POST", body: { username: username.trim(), password: pw, role: "admin" }, isLogin: true });
      const u = (await api<{ user: Me }>("/api/me", { isLogin: true })).user;
      history.replaceState(null, "", "/admin#/overview");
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
        <p className="kicker">/ Admin login</p>
        <h1>RUN THE LAB</h1>
        <p>Cohorts, students, mentors and insights, all in one place.</p>
        <label className="field"><span>Admin username</span><input className="input" id="username" autoComplete="username" required spellCheck={false} autoCapitalize="off" autoFocus value={username} onChange={(e) => setUsername(e.target.value)} /></label>
        <label className="field"><span>Password</span><PasswordInput id="password" value={pw} onChange={setPw} /></label>
        {err ? <p className="err" role="alert">{err}</p> : null}
        <button className="btn main" type="submit" disabled={busy}>{busy ? <><span className="spin" /> Logging in</> : <>Log in <Arrow /></>}</button>
        <p className="foot">Mentor? <a href="/mentor">Mentor login</a> · Student? <a href="/login">Student login</a></p>
      </form>
    </section>
  );
}
