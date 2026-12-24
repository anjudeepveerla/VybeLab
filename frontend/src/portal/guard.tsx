// Strict mode: no copy and paste, and leaving the page is counted. Three leaves lock the day.
import { closeModal, createStore, showModal } from "../lib/ui";
import { store } from "../lib/store";
import { current } from "./editor";
import { meKey, sendIntegrity, UNLOAD } from "./net";
import type { Assignment, Integrity } from "./types";

export const guardState = createStore<Integrity | null>(null);

class Guard {
  page: Assignment | null = null; // the strict assignment on screen (copy and paste are blocked while it's set)
  active = false; // the student pressed Start: leaving the page counts
  away = false;
  pending: Promise<any> | null = null;
  timer: number | undefined;
  hideTimer: number | null = null;
  lastPaste = 0;
  unloading = 0;
  onLocked: (() => void) | null = null;

  report(kind: string, detail?: string, keepalive = false) {
    const a = this.page;
    if (!a) return Promise.resolve(null);
    return sendIntegrity(a.id, kind, detail, keepalive);
  }

  watch(a: Assignment, onLocked: () => void) {
    this.page = a;
    this.onLocked = onLocked;
    new Image().src = "/img/sorry-pal.gif";
    new Image().src = "/img/left-portal.gif";
  }

  start(a: Assignment) {
    this.page = a;
    this.active = true;
    this.away = false;
    guardState.set(a.integrity);
  }

  stop() {
    this.page = null;
    this.active = false;
    this.away = false;
    this.pending = null;
    this.onLocked = null;
    clearTimeout(this.timer);
    if (this.hideTimer) clearTimeout(this.hideTimer);
    this.hideTimer = null;
    guardState.set(null);
    closeModal();
  }

  leave(reason: string) {
    if (!this.active || this.away) return;
    this.away = true;
    clearTimeout(this.timer);
    this.commit(reason);
  }

  // The page went out of sight. Wait a moment before counting it: when the page is being reloaded
  // or closed, pagehide arrives first and a reload isn't counted (see the pagehide handler).
  hide() {
    if (!this.active || this.away) return;
    this.away = true;
    clearTimeout(this.timer);
    this.hideTimer = window.setTimeout(() => this.commit("switched to another tab or app"), 700);
  }

  commit(reason: string) {
    if (this.hideTimer) clearTimeout(this.hideTimer);
    this.hideTimer = null;
    this.pending = this.report("leave", reason);
    current.ed?.flush();
  }

  async back() {
    if (!this.active || !this.away || document.hidden || !document.hasFocus()) return;
    if (this.hideTimer) this.commit("switched to another tab or app");
    this.away = false;
    const a = this.page;
    let s = await this.pending;
    if (s && s.queued) {
      // offline: count it here; VybeLab gets it when the internet is back
      const st = guardState.get() || ({ leaves: 0, limit: 3 } as Integrity);
      s = { ...st, leaves: st.leaves + 1 };
      s.locked = s.leaves >= s.limit;
    }
    if (!s || this.page !== a || !a) return;
    guardState.set(s);
    if (s.locked) {
      this.active = false;
      const onLocked = this.onLocked;
      showModal({
        title: `Day ${a.day} is locked`, tone: "bad", button: "OK", onClose: () => onLocked?.(),
        body: (
          <>
            <p>You left the portal {s.limit} times while working on Day {a.day}.</p>
            <p>Your code can't be changed or submitted now. If you think this is a mistake, talk to your mentor. Only they can unlock it.</p>
          </>
        ),
      });
      return;
    }
    const left = s.limit - s.leaves;
    showModal({
      title: `Warning ${s.leaves} of ${s.limit}: you left the portal`,
      button: "I understand, continue",
      tone: s.leaves === 1 ? "warn meme" : "warn",
      // the GIF only on the first warning; the second one is plain
      top: s.leaves === 1 ? <img className="memeimg" src="/img/left-portal.gif" alt="A man smiling with his eyes closed and shaking his head" width={220} height={121} /> : null,
      body: (
        <>
          <p>You switched to another tab, window or app while working on Day {a.day}. This has been recorded and your mentor can see it.</p>
          <p>
            <b>{left === 1 ? "If you leave one more time" : `If you leave ${left} more times`}, Day {a.day} will be locked and you won't be able to submit it.</b>
          </p>
        </>
      ),
    });
  }

  blocked(what: string) {
    if (!this.page) return;
    const now = Date.now();
    if (now - this.lastPaste > 1500) this.report("paste", what);
    this.lastPaste = now;
    showModal({
      title: "Sorry pal, you can't copy paste like that",
      button: "Okay, I'll type it",
      tone: "meme",
      top: <img className="memeimg" src="/img/sorry-pal.gif" alt="A man in the audience shaking his finger: no no no" width={220} height={227} />,
      body: (
        <>
          <p>Nice try! {what === "drop" ? "Dragging text in" : what === "paste" ? "Pasting" : what === "cut" ? "Cutting" : "Copying"} is turned off in the portal.</p>
          <p>Type your code yourself. That's how it sticks.</p>
          <p className="dim" style={{ fontSize: 13 }}>Your mentor can see how many times this was tried.</p>
        </>
      ),
    });
  }
}

export const guard = new Guard();

document.addEventListener("visibilitychange", () => {
  if (document.hidden) guard.hide();
  else guard.back();
});
addEventListener("blur", () => {
  if (!guard.active || guard.away) return;
  clearTimeout(guard.timer);
  // a short click outside (such as the address bar) is allowed; staying outside counts as leaving
  guard.timer = window.setTimeout(() => {
    if (!document.hasFocus() && Date.now() - guard.unloading > 3000) guard.leave("moved to another window");
  }, 1500);
});
addEventListener("focus", () => {
  clearTimeout(guard.timer);
  guard.back();
});
// Reloading or closing the page: note when it happened. If the page is back within a few seconds it was
// a reload, which isn't counted. If it comes back later, that counts as leaving (see the start-up code).
addEventListener("pagehide", () => {
  if (!guard.active || !guard.page) return;
  const counted = guard.away && !guard.hideTimer; // already counted as a tab switch
  if (guard.hideTimer) clearTimeout(guard.hideTimer);
  guard.hideTimer = null;
  store.set(UNLOAD, { email: meKey(), aid: guard.page.id, at: Date.now(), counted });
});
addEventListener("beforeunload", (e) => {
  if (guard.active) {
    guard.unloading = Date.now();
    e.preventDefault();
    e.returnValue = "";
  }
});
for (const type of ["copy", "cut", "paste", "drop", "dragstart"]) {
  document.addEventListener(
    type,
    (e) => {
      if (!guard.page) return;
      e.preventDefault();
      if (type !== "dragstart") guard.blocked(type);
    },
    true,
  );
}
document.addEventListener(
  "beforeinput",
  (e) => {
    const t = (e as InputEvent).inputType || "";
    if (guard.page && /^insertFrom(Paste|Drop)/.test(t)) {
      e.preventDefault();
      guard.blocked(t.includes("Drop") ? "drop" : "paste");
    }
  },
  true,
);
