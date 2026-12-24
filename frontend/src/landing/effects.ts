// The landing page's animation: loader, hero intro, smooth scroll, "how it works" panels, the leaderboard
// and the 3D retro computer. Ported unchanged from the first VybeLab page, with GSAP, Lenis and three.js
// bundled from npm instead of loaded from a CDN. It works on the DOM directly (GSAP splits text into
// characters), so React renders the markup once and never re-renders it.
// @ts-nocheck -- imperative DOM animation code, kept as the original for identical behaviour
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { ScrambleTextPlugin } from "gsap/ScrambleTextPlugin";
import Lenis from "lenis";

let started = false;

export function startLanding() {
if (started) return;
started = true;
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
const cl = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const ss = t => t * t * (3 - 2 * t);
const wait = ms => new Promise(r => setTimeout(r, ms));
const easeQuart = x => x < .5 ? 8 * x ** 4 : 1 - (-2 * x + 2) ** 4 / 2;

history.scrollRestoration = "manual";
scrollTo(0, 0);
gsap.registerPlugin(ScrollTrigger, ScrambleTextPlugin);

const setVh = () => document.documentElement.style.setProperty("--vh", innerHeight * .01 + "px");
setVh();
addEventListener("resize", setVh);

/* ---------- text splitting + binary decode ---------- */
function split(el) {
  if (el.dataset.split) return;
  el.dataset.split = 1;
  const walk = node => {
    [...node.childNodes].forEach(n => {
      if (n.nodeType === 3) {
        const txt = n.textContent.replace(/\s+/g, " ");
        if (!txt.trim()) { n.textContent = txt ? " " : ""; return; }
        const frag = document.createDocumentFragment();
        txt.split(/( )/).forEach(part => {
          if (part === " ") frag.append(" ");
          else if (part) {
            const w = document.createElement("span");
            w.className = "w";
            for (const ch of part) {
              const c = document.createElement("span");
              c.className = "c"; c.dataset.o = ch; c.textContent = ch;
              w.append(c);
            }
            frag.append(w);
          }
        });
        n.replaceWith(frag);
      } else if (n.nodeType === 1 && !/^(svg|br)$/i.test(n.tagName)) walk(n);
    });
  };
  walk(el);
}
$$("[data-transition-scramble],[data-dec],[data-hover-scramble],.menu-list a").forEach(split);

const SCR = { speed: 0, chars: "01", tweenLength: false };
function decode(el, S, o = {}) {
  const ch = $$(".c", el);
  if (!ch.length) return;
  gsap.killTweensOf(ch);
  ch.forEach(c => (c.textContent = c.dataset.o));
  if (reduce) { gsap.set(ch, { opacity: 1 }); return; }
  const delay = o.delay || 0;
  gsap.set(ch, { opacity: 0 });
  gsap.to(ch, { duration: o.duration ?? .3, stagger: S, delay, scrambleText: { text: "{original}", ...SCR, revealDelay: o.revealDelay ?? .2 } });
  gsap.to(ch, { opacity: 1, duration: 0, stagger: S, delay });
}
function showNow(el) {
  const ch = $$(".c", el);
  gsap.killTweensOf(ch);
  ch.forEach(c => (c.textContent = c.dataset.o));
  gsap.set(ch, { opacity: 1 });
}
$$("[data-hover-scramble]").forEach(el => el.addEventListener("mouseenter", () => {
  if (reduce) return;
  $$(".c", el).forEach((c, i) => setTimeout(() => {
    gsap.to(c, { duration: .3, overwrite: true, scrambleText: { text: c.dataset.o, ...SCR, revealDelay: .2 } });
  }, 20 * i));
}));

/* ---------- smooth scroll ---------- */
const lenis = new Lenis({ duration: 1 });
lenis.on("scroll", ScrollTrigger.update);
gsap.ticker.add(t => lenis.raf(t * 1000));
gsap.ticker.lagSmoothing(0);
lenis.stop();

/* ---------- elements ---------- */
const hero = $("#top"), loop = $("#loop"), loopV = $("#loopV"), dive = $("#dive"), diveV = $("#diveV"), retV = $("#retV"), shade = $("#shade");
const boot = $("#boot"), clickL = $("#clickL"), [l1, l2] = $$(".hl-l"), corner = $("#corner"), skipA = $("#skipA"), hair = $("#hair");
const aboutT = $("#aboutT"), aboutEl = $("#about"), aboutChars = $$(".c", aboutT);
const how = $("#offer"), panels = $$(".panel", how), sceneEl = $("#scene"), track = $("#track"), trackIn = $("#trackIn");
const cwrap = $("#cwrap");
[loopV, diveV, retV].forEach(v => { v.muted = true; });
loopV.play().catch(() => {});

/* ---------- cursor bubble ---------- */
const cursor = $("#cursor"), bubble = $("#bubble"), btxt = $(".bt", bubble);
let mx = -200, my = -200, px = -200, py = -200, bubbleTxt = null, dragging = false;
function setBubble(t) {
  if (t === bubbleTxt) return;
  bubbleTxt = t;
  if (!t) { bubble.classList.remove("on"); return; }
  bubble.classList.add("on");
  gsap.killTweensOf(btxt);
  btxt.textContent = "";
  gsap.to(btxt, { duration: .8, delay: .4, scrambleText: { text: t, speed: .8, chars: "01" } });
}
addEventListener("pointermove", e => {
  if (e.pointerType !== "mouse") return;
  mx = e.clientX; my = e.clientY;
  const el = e.target.closest && e.target.closest("[data-cursor-bubble-text]");
  setBubble(el && !el.hidden ? el.dataset.cursorBubbleText : null);
});
document.addEventListener("mouseleave", () => setBubble(null));
gsap.ticker.add(() => {
  const k = 1 - Math.pow(1 - (dragging ? .75 : .15), gsap.ticker.deltaRatio(60));
  px += (mx - px) * k; py += (my - py) * k;
  cursor.style.transform = `translate3d(${px}px,${py}px,0)`;
});

/* ---------- menu ---------- */
const menu = $("#menu"), menuTab = $("#menuTab"), menuList = $("#menuList");
let menuOpen = false;
function openMenu() {
  if (menuOpen) return;
  menuOpen = true; menu.classList.add("open"); menuTab.setAttribute("aria-expanded", "true");
  gsap.set($$(".c", menuList), { opacity: 0 });
  decode(menuList, .02, { delay: .4 });
}
function closeMenu() {
  if (!menuOpen) return;
  menuOpen = false; menu.classList.remove("open"); menuTab.setAttribute("aria-expanded", "false");
}
menu.addEventListener("pointerenter", e => { if (e.pointerType === "mouse") openMenu(); });
menu.addEventListener("pointerleave", e => { if (e.pointerType === "mouse") closeMenu(); });
menuTab.addEventListener("click", () => (menuOpen ? closeMenu() : openMenu()));

/* ---------- CRT boot text ---------- */
const BL = ["> loading assignments...", "> syncing mentor grades...", "> ready."];
let bootGen = 0;
const esc = s => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
function renderBoot(lines) {
  boot.innerHTML = lines.map(l => l[0] === ">" ? '<span class="pr">&gt;</span>' + esc(l.slice(1)) : esc(l)).join("\n") + '<span class="cur">_</span>';
}
async function typeBoot() {
  const g = ++bootGen;
  if (reduce) { renderBoot(BL); return; }
  const done = [];
  renderBoot([""]);
  for (const line of BL) {
    let s = "";
    for (const ch of line) {
      if (g !== bootGen) return;
      s += ch; renderBoot([...done, s]);
      await wait(34);
    }
    done.push(s);
    await wait(260);
  }
}
function placeBoot() {
  const vw = hero.clientWidth || innerWidth, vh = hero.clientHeight || innerHeight;
  const s = Math.max(vw / 1920, vh / 1080), ox = (vw - 1920 * s) / 2, oy = (vh - 1080 * s) / 2;
  boot.style.left = ox + 820 * s + "px";
  boot.style.top = oy + 408 * s + "px";
  boot.style.fontSize = Math.max(7, 19 * s) + "px";
}
placeBoot();
addEventListener("resize", placeBoot);

/* ---------- hero: enter / dive / return / skip ---------- */
let state = "loading", entered = false, diveCall = null, autoCall = null, scrollStartedAt = 0;
const vidDur = v => (isFinite(v.duration) && v.duration > 0 ? v.duration : 6.16);

function startScroll() {
  state = "done";
  lenis.start();
  scrollStartedAt = performance.now();
}
function hideHero() {
  hero.style.display = "none";
  diveV.pause();
  try { diveV.currentTime = 0; } catch (e) {}
}
function enter() {
  if (state !== "idle") return;
  state = "diving"; entered = true; autoCall && autoCall.kill();
  clickL.hidden = true; setBubble(null); closeMenu();
  gsap.killTweensOf(aboutChars); gsap.set(aboutChars, { opacity: 0 });
  if (reduce) {
    gsap.to(hero, { autoAlpha: 0, duration: .6, onComplete: hideHero });
    gsap.delayedCall(.6, () => { state = "diving"; land(true); });
    return;
  }
  diveV.style.visibility = "visible"; retV.style.visibility = "hidden"; retV.pause();
  if (diveV.currentTime > .05) diveV.currentTime = 0;
  gsap.set(shade, { opacity: 1 });
  diveV.play().catch(() => {});
  gsap.to(dive, { opacity: 1, duration: .45, ease: "sine.inOut", onComplete: () => gsap.delayedCall(.6, () => {
    if (state === "diving" || state === "landing") { gsap.set(loop, { visibility: "hidden" }); loopV.pause(); }
  }) });
  gsap.to(shade, { opacity: 0, duration: 1.8, delay: .35, ease: "sine.inOut" });
  gsap.to(boot, { autoAlpha: 0, duration: .35 });
  gsap.to(l1, { xPercent: -100, duration: 1.5, ease: "power4.in" });
  gsap.to(l2, { xPercent: 100, duration: 1.5, ease: "power4.in" });
  gsap.to([corner, hair, skipA], { autoAlpha: 0, duration: 1.5, ease: "power4.in" });
  gsap.to(cwrap, { scale: .8, opacity: 0, duration: .5, ease: "power4.inOut" });
  diveCall = gsap.delayedCall(vidDur(diveV) - 1, () => land(false));
}
function land(fast) {
  if (state !== "diving") return;
  state = "landing";
  diveCall && diveCall.kill();
  if (fast) {
    showNow(aboutT);
    gsap.to(hero, { opacity: 0, duration: reduce ? 0 : .8, ease: "power2.inOut", onComplete: () => { hideHero(); startScroll(); } });
  } else {
    decode(aboutT, .015, { duration: .15, revealDelay: .15 });
    gsap.to(hero, { opacity: 0, duration: 2, ease: "none", delay: .5, onComplete: hideHero });
    gsap.delayedCall(1.5, startScroll);
  }
}
function skipIntro() {
  if (state !== "idle") return;
  state = "landing"; entered = true; autoCall && autoCall.kill();
  clickL.hidden = true; setBubble(null);
  startScroll();
  gsap.to([loop, l1, l2, corner, skipA, hair, boot, cwrap], { autoAlpha: 0, duration: 1, ease: "power4.inOut" });
  gsap.to(hero, { backgroundColor: "rgba(11,9,8,0)", duration: 1, ease: "power4.inOut" });
  showNow(aboutT);
  gsap.fromTo(aboutT, { opacity: 0 }, { opacity: 1, duration: 1, ease: "power4.inOut" });
  gsap.delayedCall(1, () => { if (state === "done") { hideHero(); loopV.pause(); } });
}
function goBack() {
  if (state !== "done" || performance.now() - scrollStartedAt < 700) return;
  state = "returning"; closeMenu();
  lenis.stop();
  lenis.scrollTo(0, { immediate: true, force: true });
  scrollTo(0, 0);
  gsap.killTweensOf([hero, loop, l1, l2, corner, skipA, hair, boot, dive, shade, cwrap, aboutT]);
  gsap.set(aboutT, { opacity: 1 });
  hero.style.display = "";
  gsap.set(hero, { backgroundColor: "#0b0908", visibility: "visible" });
  gsap.set(loop, { autoAlpha: 1 });
  loopV.pause();
  try { loopV.currentTime = 0; } catch (e) {}
  gsap.set([l1, l2], { autoAlpha: 1 });
  gsap.set(l1, { xPercent: -100 }); gsap.set(l2, { xPercent: 100 });
  gsap.set([corner, skipA, hair, boot], { autoAlpha: 0 });
  if (reduce) {
    gsap.set([l1, l2], { xPercent: 0 }); gsap.set(dive, { opacity: 0 });
    gsap.fromTo(hero, { opacity: 0 }, { opacity: 1, duration: .6, onComplete: () => heroLanded(true) });
    return;
  }
  gsap.fromTo(hero, { opacity: 0 }, { opacity: 1, duration: .5, ease: "sine.inOut" });
  gsap.set(dive, { opacity: 1 }); gsap.set(shade, { opacity: 0 });
  diveV.pause(); diveV.style.visibility = "hidden"; retV.style.visibility = "visible";
  if (Math.abs(retV.currentTime - 1) > .05) retV.currentTime = 1;
  retV.playbackRate = 1.4;
  retV.play().catch(() => {});
  const rd = (vidDur(retV) - 1) / 1.4;
  gsap.to(shade, { opacity: 1, duration: 1.6, delay: Math.max(0, rd - 1.7), ease: "sine.inOut" });
  gsap.delayedCall(rd - .55, () => heroLanded(false));
  gsap.to(dive, { opacity: 0, duration: .45, delay: rd - .45, ease: "sine.inOut", onComplete: () => {
    retV.pause(); retV.style.visibility = "hidden";
    try { retV.currentTime = 1; } catch (e) {}
  } });
}
function heroLanded(instant) {
  loopV.play().catch(() => {});
  gsap.to(l1, { xPercent: 0, duration: instant ? 0 : 1.5, ease: "power4.out" });
  gsap.to(l2, { xPercent: 0, duration: instant ? 0 : 1.5, ease: "power4.out" });
  gsap.to([corner, skipA, hair], { autoAlpha: 1, duration: .8 });
  decode(corner, .0125);
  gsap.to(boot, { autoAlpha: 1, duration: .4 });
  typeBoot();
  gsap.set(cwrap, { scale: 1, opacity: 1 });
  clickL.hidden = false;
  state = "idle";
}
clickL.addEventListener("click", enter);
skipA.addEventListener("click", e => { e.preventDefault(); skipIntro(); });

const atTop = () => lenis.scroll < 1 && lenis.targetScroll < 1 && scrollY < 1;
addEventListener("wheel", e => {
  if (state === "idle") { if (e.deltaY > 0) enter(); return; }
  if (state === "diving") { if (diveV.currentTime > 3.2) land(true); return; }
  if (state === "done" && e.deltaY < 0 && atTop()) goBack();
}, { passive: true });
let ty = null;
addEventListener("touchstart", e => { ty = e.touches[0].clientY; }, { passive: true });
addEventListener("touchmove", e => {
  if (ty == null) return;
  const dy = ty - e.touches[0].clientY;
  if (Math.abs(dy) < 30) return;
  ty = null;
  const down = dy > 0;
  if (state === "idle" && down) enter();
  else if (state === "diving" && diveV.currentTime > 3.2) land(true);
  else if (state === "done" && !down && scrollY < 1) goBack();
}, { passive: true });
addEventListener("keydown", e => {
  if (e.key === "Escape") closeMenu();
  const onBody = e.target === document.body;
  if (state === "idle" && onBody && ["ArrowDown", "PageDown", " "].includes(e.key)) { e.preventDefault(); enter(); }
  else if (state === "diving" && ["ArrowDown", "PageDown", " "].includes(e.key) && diveV.currentTime > 3.2) land(true);
  else if (state === "done" && ["ArrowUp", "PageUp", "Home"].includes(e.key) && atTop()) goBack();
});

/* ---------- anchors ---------- */
const docTop = el => el.getBoundingClientRect().top + scrollY;
function goTo(getY, cb) {
  closeMenu();
  const run = () => lenis.scrollTo(getY(), { duration: 1, easing: easeQuart, force: true, onComplete: cb });
  if (state === "idle") { skipIntro(); requestAnimationFrame(run); }
  else if (state === "diving") { land(true); run(); }
  else if (state === "returning" || state === "loading") return;
  else run();
}
const targets = {
  offer: () => docTop(how) + innerHeight,
  leaderboard: () => docTop($("#leaderboard")),
};
$$("[data-go]").forEach(a => a.addEventListener("click", e => {
  e.preventDefault();
  const k = a.dataset.go;
  if (k === "top") {
    closeMenu();
    if (state !== "done") return;
    if (scrollY < 1) { scrollStartedAt = Math.min(scrollStartedAt, performance.now() - 700); goBack(); return; }
    lenis.scrollTo(0, { duration: 1, easing: easeQuart, force: true, onComplete: () => {
      scrollStartedAt = Math.min(scrollStartedAt, performance.now() - 700); goBack();
    } });
    return;
  }
  goTo(targets[k]);
}));
$$(".p-down").forEach(b => b.addEventListener("click", () => {
  const n = +b.dataset.next;
  goTo(n >= 4 ? targets.leaderboard : () => docTop(how) + (n + 1) * innerHeight);
}));
$$("[data-nolink]").forEach(a => a.addEventListener("click", e => e.preventDefault()));

/* ---------- loader + page enter ---------- */
function pageEnter() {
  scrollTo(0, 0);
  lenis.scrollTo(0, { immediate: true, force: true });
  state = "idle";
  gsap.delayedCall(reduce ? 0 : .5, () => {
    $$("[data-transition-scramble]").forEach(el => decode(el, +el.dataset.s || .03));
    gsap.delayedCall(.7, typeBoot);
  });
  autoCall = gsap.delayedCall(4.3, () => { if (state === "idle" && !entered) enter(); });
}
{
  const ld = $("#loader"), vis = $(".ld", ld), pct = $(".ld-pct", ld), segs = $$(".ld-bar i", ld), word = $(".ld-word", ld);
  if (reduce) {
    gsap.set(vis, { opacity: 1 }); gsap.set(segs, { opacity: 1 }); pct.textContent = "100%";
    gsap.delayedCall(.2, () => { ld.remove(); pageEnter(); });
  } else {
    const o = { v: 0 };
    gsap.timeline()
      .to(vis, { opacity: 1, duration: .5 }, 0)
      .to(o, { v: 100, duration: 2.2, snap: { v: 1 }, onUpdate: () => (pct.textContent = o.v + "%") }, .3)
      .to(segs, { opacity: 1, duration: 0, stagger: .075 }, .6)
      .to(word, { duration: .8, scrambleText: { text: "Loading the lab ...", speed: .8 } }, 1.6)
      .to(vis, { scale: .5, duration: 1.4, ease: "power4.in" }, 2.6)
      .to(ld, { autoAlpha: 0, duration: .8, ease: "power2.inOut", onComplete: () => ld.remove() }, 3)
      .call(pageEnter, null, 3);
  }
}

/* ---------- offer section: desktop + mobile ---------- */
const P = () => -how.getBoundingClientRect().top / innerHeight;
const decodedPanels = new Set();
function decodePanel(p) {
  if (!p || decodedPanels.has(p)) return;
  decodedPanels.add(p);
  $$("[data-dec]", p).forEach(el => decode(el, +el.dataset.s));
}
const mm = gsap.matchMedia();
mm.add("(min-width: 991px)", () => {
  gsap.timeline({ scrollTrigger: { trigger: how, start: "0% 0%", end: "0% -100%", scrub: true } })
    .fromTo(panels[0], { xPercent: 110 }, { xPercent: 0, ease: "power1.out", duration: 1 }, 0)
    .fromTo(aboutEl, { autoAlpha: 1, filter: "blur(0em)", scale: 1 }, { autoAlpha: 0, filter: "blur(0.5em)", scale: .8, ease: "none", duration: .75 }, 0)
    .fromTo(sceneEl, { xPercent: -100 }, { xPercent: 0, ease: "power1.out", duration: 1 }, 0);
  panels.forEach(p => $$("[data-dec]", p).forEach(el => ScrollTrigger.create({
    trigger: el, start: "0% 90%", once: true, onEnter: () => decode(el, +el.dataset.s),
  })));
});
mm.add("(max-width: 990px)", () => {
  panels.forEach(p => trackIn.append(p));
  gsap.timeline({ scrollTrigger: { trigger: how, start: "0% 0%", end: "0% -100%", scrub: true } })
    .fromTo(track, { yPercent: 100 }, { yPercent: 0, ease: "power1.out", duration: 1 }, 0)
    .fromTo(aboutEl, { autoAlpha: 1, filter: "blur(0em)", scale: 1 }, { autoAlpha: 0, filter: "blur(0.5em)", scale: .8, ease: "none", duration: .75 }, 0)
    .fromTo(sceneEl, { xPercent: -100 }, { xPercent: 0, ease: "power1.out", duration: 1 }, 0);
  let cur = 0, act = -1;
  const tick = (t, dt) => {
    const p = P();
    const seg = Math.floor(p - 1), f = p - 1 - seg;
    const tg = cl(seg + ss(cl((f - .18) / .64)), 0, 3);
    cur += (tg - cur) * (1 - Math.pow(.88, dt / 16.7));
    trackIn.style.transform = `translate3d(${-cur * 100}%,0,0)`;
    const a = Math.round(cur);
    if (a !== act && p > -.2) { act = a; decodePanel(panels[a]); }
  };
  gsap.ticker.add(tick);
  return () => {
    gsap.ticker.remove(tick);
    trackIn.style.transform = "";
    panels.forEach(p => how.append(p));
  };
});

/* ---------- leaderboard ---------- */
{
  const lb = $("#leaderboard"), lbT = $("#lbT"), tabs = { week: $("#lbWeek"), all: $("#lbAll") };
  const DATA = {
    week: [["@NOVA.K", "12/12", 98.4, 2], ["@DEVRAJ.CODES", "12/12", 97.1, 0], ["@MIRA.BUILDS", "11/12", 95.6, 1], ["@TANMAY_AI", "12/12", 93.2, -3], ["@ZOE.PIXELS", "10/12", 91.0, 4], ["@ARJUN.SHIPS", "12/12", 88.5, 0], ["@LENA.LOOPS", "11/12", 84.0, -1], ["@KOFI.DEV", "9/12", 76.9, 2]],
    all: [["@DEVRAJ.CODES", "34/34", 96.8, 0], ["@NOVA.K", "33/34", 96.1, 1], ["@TANMAY_AI", "34/34", 94.0, -1], ["@MIRA.BUILDS", "32/34", 92.7, 2], ["@ARJUN.SHIPS", "34/34", 89.9, 0], ["@ZOE.PIXELS", "30/34", 88.2, 3], ["@KOFI.DEV", "33/34", 83.5, -2], ["@LENA.LOOPS", "31/34", 81.0, -1]],
  };
  const MINUS = "\u2212";
  const grade = s => s >= 97 ? "A+" : s >= 93 ? "A" : s >= 90 ? "A" + MINUS : s >= 80 ? "B" : s >= 70 ? "C" : s >= 60 ? "D" : "F";
  const move = m => m == null ? "NEW" : m > 0 ? "+" + m : m < 0 ? MINUS + Math.abs(m) : "=";
  const escH = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const EMPTY = '<div class="lb-r" role="row"><span role="cell"></span><span class="lb-nm" role="cell">NOTHING GRADED THIS WEEK YET</span></div>';
  let current = "week";
  const head = '<div class="lb-r hd" role="row"><span role="columnheader">RANK</span><span role="columnheader">BUILDER</span><span class="lb-c3" role="columnheader">GRADED</span><span class="lb-c4" role="columnheader">PROGRESS</span><span class="lb-sc" role="columnheader">SCORE</span><span style="text-align:center" role="columnheader">GRADE</span><span class="lb-mv lb-c7" role="columnheader">MOVE</span></div>';
  const row = (r, i) => `<div class="lb-r${i < 3 ? " top" : ""}" role="row"><span class="lb-rk" role="cell">${String(i + 1).padStart(2, "0")}</span><span class="lb-nm" role="cell">${escH(r[0])}</span><span class="lb-n" role="cell">${escH(r[1])}</span><span class="lb-meter" role="cell" aria-hidden="true"><i style="--w:${cl((r[2] - 60) / 40) * 100}%"></i></span><span class="lb-sc" role="cell">${r[2].toFixed(1)}</span><span class="lb-gr" role="cell">${grade(r[2])}</span><span class="lb-mv${r[3] > 0 ? " up" : ""}" role="cell">${move(r[3])}</span></div>`;
  let shown = false;
  const reveal = () => {
    $$(".lb-r", lbT).forEach((r, i) => decode(r, .008, { delay: i * .07 }));
    lb.classList.remove("on"); void lbT.offsetWidth; lb.classList.add("on");
  };
  const render = k => {
    current = k;
    lbT.innerHTML = head + (DATA[k].length ? DATA[k].map(row).join("") : EMPTY);
    $$(".lb-r", lbT).forEach(split);
    Object.entries(tabs).forEach(([key, b]) => b.setAttribute("aria-pressed", String(key === k)));
    if (shown) reveal();
  };
  render("week");
  // live grades from the VybeLab server; the sample rows stay when the page is opened without it
  fetch("/api/leaderboard", { headers: { "X-VybeLab": "1" } }).then(r => r.ok ? r.json() : null).then(d => {
    if (!d || !Array.isArray(d.all) || !d.all.length) return;
    const conv = rows => rows.map(p => [String(p.name).toUpperCase(), p.graded, Math.min(100, Number(p.score) || 0), p.move]);
    DATA.week = conv(d.week || []); DATA.all = conv(d.all);
    $(".lb-note").textContent = "LIVE MENTOR GRADES. SCORE = MARKS EARNED \u00f7 MARKS AVAILABLE ACROSS GRADED ASSIGNMENTS.";
    render(DATA.week.length ? current : "all");
  }).catch(() => {});
  tabs.week.addEventListener("click", () => render("week"));
  tabs.all.addEventListener("click", () => render("all"));
  ScrollTrigger.create({ trigger: "#lbH", start: "0% 90%", once: true, onEnter: () => { decode($("#lbH"), .06); decode($("#lbSub"), .0125); } });
  ScrollTrigger.create({ trigger: lbT, start: "0% 85%", once: true, onEnter: () => { shown = true; reveal(); } });
}

addEventListener("load", () => ScrollTrigger.refresh());

/* ---------- 3D retro computer ---------- */
init3D().catch(err => console.warn("3D scene unavailable:", err));
async function init3D() {
  const THREE = await import("three");
  const [{ GLTFLoader }, { MeshoptDecoder }, { RoomEnvironment }] = await Promise.all([
    import("three/examples/jsm/loaders/GLTFLoader.js"),
    import("three/examples/jsm/libs/meshopt_decoder.module.js"),
    import("three/examples/jsm/environments/RoomEnvironment.js"),
  ]);
  await document.fonts.load('700 42px "Sometype Mono"').catch(() => {});
  const canvas = $("#gl");
  const R = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  R.setPixelRatio(Math.min(2, devicePixelRatio));
  R.outputColorSpace = THREE.SRGBColorSpace;
  R.toneMapping = THREE.ACESFilmicToneMapping;
  R.toneMappingExposure = 1.05;
  const scene = new THREE.Scene();
  const pm = new THREE.PMREMGenerator(R);
  scene.environment = pm.fromScene(new RoomEnvironment(), .04).texture;
  scene.environmentIntensity = .55;
  const key = new THREE.DirectionalLight(0xffe1c4, 2.4); key.position.set(-1.6, 2.4, 2.2);
  const rim = new THREE.DirectionalLight(0xff8a3d, 2.2); rim.position.set(2.2, 1.2, -1.8);
  const fill = new THREE.DirectionalLight(0xff9d5c, .6); fill.position.set(1.5, -.4, 2);
  scene.add(key, rim, fill, new THREE.AmbientLight(0x6b3a20, .6));
  const cam = new THREE.PerspectiveCamera(26, 1, .01, 50);

  const pc = new THREE.Group(); pc.rotation.order = "YXZ";
  const raw = new THREE.Group(); raw.position.set(.004, -.2985, -.045);
  pc.add(raw); scene.add(pc);

  /* live screen */
  const SC = { cx: -0.02, cy: 0.4055, cz: 0.008 };
  const sc = document.createElement("canvas"); sc.width = 640; sc.height = 400;
  const g = sc.getContext("2d");
  const tex = new THREE.CanvasTexture(sc); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 4;
  const geo = new THREE.PlaneGeometry(.43, .252, 24, 16), pos = geo.attributes.position, v0 = -.01;
  for (let i = 0; i < pos.count; i++) {
    const u = pos.getX(i), v = pos.getY(i);
    pos.setY(i, v + v0);
    pos.setZ(i, .0958 - .66 * u * u - .87 * (v + v0 + .028) ** 2 + .0035);
  }
  geo.computeVertexNormals();
  const screen = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ map: tex, transparent: true, toneMapped: false }));
  screen.position.set(SC.cx, SC.cy, SC.cz); screen.rotation.x = -.199;
  raw.add(screen);
  const sLight = new THREE.PointLight(0xff6a1a, .45, 1.4, 1.6);
  sLight.position.set(SC.cx, SC.cy - .05, .35);
  raw.add(sLight);

  const F = '"Sometype Mono", ui-monospace, monospace';
  const COIN = ["....RRRRRR....", "..RRFFFFFFRR..", ".RFHHFFFFFFFR.", ".RHHMFFFFMFFR.", "RFHFMFFFFMFFFR", "RFHFFMFFMFFFFR", "RFFFFMFFMFFFFR", "RFFFFFMMFFFFFR", "RFFFFFMMFFFFFR", ".RFFFFFFFFFFR.", ".RFFFFFFFFFFR.", "..RRFFFFFFRR..", "....RRRRRR...."];
  const CC = { R: "#c2500e", M: "#c2500e", F: "#ffb347", H: "#fff0c9" };
  let mode = "load", glitch = 0;
  function drawScreen(t) {
    const W = 640, H = 400;
    g.clearRect(0, 0, W, H);
    g.save();
    g.beginPath(); g.roundRect(6, 6, W - 12, H - 12, 46); g.clip();
    const bg = g.createRadialGradient(W / 2, H / 2, 0, W / 2, H / 2, W * .6);
    bg.addColorStop(0, "#4a1a06"); bg.addColorStop(1, "#120400");
    g.fillStyle = bg; g.fillRect(0, 0, W, H);
    const glow = () => { g.fillStyle = "#ffb36b"; g.shadowColor = "#ff5a10"; g.shadowBlur = 14; };
    glow();
    if (mode === "load") {
      g.textAlign = "left";
      g.font = `700 42px ${F}`;
      g.fillText("> UPLOAD HW_06", 104, 140);
      g.fillText("> SENT TO MENTOR", 104, 200);
      if (Math.floor(t * 2) % 2 === 0) g.fillRect(106, 228, 24, 8);
      g.globalAlpha = .7; g.font = `500 20px ${F}`;
      g.fillText("FILE HW_06.ZIP  2.4MB  OK", 106, 318);
      g.globalAlpha = 1;
    } else if (mode === "logo") {
      g.textAlign = "center";
      g.font = `700 82px ${F}`; g.fillText("VYBELAB", 320, 205);
      g.globalAlpha = .75; g.font = `500 22px ${F}`; g.fillText("POWERED BY VYBESCHOOL", 320, 252); g.globalAlpha = 1;
      const bw = 22, gap = 10, tot = 4 * bw + 3 * gap;
      for (let i = 0; i < 4; i++) {
        g.save(); g.translate(320 - tot / 2 + i * (bw + gap) + bw / 2, 300);
        g.transform(1, 0, -.5, 1, 0, 0); g.fillRect(-bw / 2, -13, bw, 26); g.restore();
      }
    } else {
      g.shadowBlur = 0;
      const cols = 22, cs = 13, x0 = 320 - cols * cs / 2, base = 326;
      for (let i = 0; i < cols; i++) {
        const d = (i - (cols - 1) / 2) / ((cols - 1) / 2);
        const n = Math.max(0, Math.round((1 - d * d) * (9 + 3 * Math.sin(9 * t + 1.7 * i) + 2 * Math.sin(13.3 * t + .6 * i))));
        for (let j = 0; j < n; j++) {
          const r = j / n;
          g.fillStyle = r < .34 ? "#ffd27a" : r < .67 ? "#ff8a3d" : "#d8380c";
          g.fillRect(x0 + i * cs, base - (j + 1) * cs, cs - 1, cs - 1);
        }
      }
      const px0 = 320 - 7 * 12, py0 = 104 + Math.round(Math.sin(t * 4) * 2);
      COIN.forEach((row, y) => [...row].forEach((ch, x) => {
        if (ch === ".") return;
        g.fillStyle = CC[ch]; g.fillRect(px0 + x * 12, py0 + y * 12, 12, 12);
      }));
      glow(); g.textAlign = "center"; g.font = `700 26px ${F}`;
      g.fillText("GRADE A+   +100 XP", 320, 352);
    }
    g.shadowBlur = 0;
    g.fillStyle = "rgba(0,0,0,.35)";
    const off = (t * 30) % 4;
    for (let y = off - 4; y < H; y += 4) g.fillRect(0, y, W, 1.6);
    const vg = g.createRadialGradient(W / 2, H / 2, H * .3, W / 2, H / 2, W * .62);
    vg.addColorStop(0, "rgba(0,0,0,0)"); vg.addColorStop(1, "rgba(0,0,0,.6)");
    g.fillStyle = vg; g.fillRect(0, 0, W, H);
    if (glitch > .02) {
      g.fillStyle = `rgba(255,138,61,${glitch * .85})`;
      for (let i = 0; i < 10; i++) g.fillRect(Math.random() * W * .7, Math.random() * H, 60 + Math.random() * 380, 2 + Math.random() * 10);
      glitch *= .9;
    }
    g.restore();
  }

  /* floppy */
  const floppy = new THREE.Group();
  floppy.add(new THREE.Mesh(new THREE.BoxGeometry(.112, .0045, .116), new THREE.MeshStandardMaterial({ color: 0x1c1a19, roughness: .55 })));
  {
    const c = document.createElement("canvas"); c.width = 256; c.height = 264;
    const x = c.getContext("2d");
    x.fillStyle = "#1c1a19"; x.fillRect(0, 0, 256, 264);
    x.fillStyle = "#9a9da1"; x.fillRect(66, 0, 132, 94);
    x.fillStyle = "#c3c6ca"; x.fillRect(66, 0, 132, 6);
    x.fillStyle = "#3b3d40"; x.fillRect(150, 16, 30, 62);
    x.fillStyle = "#ff8a3d"; x.beginPath(); x.roundRect(22, 112, 212, 142, 8); x.fill();
    x.fillStyle = "#f2ede6"; x.beginPath(); x.roundRect(22, 112, 212, 36, [8, 8, 0, 0]); x.fill();
    x.fillStyle = "#101010"; x.font = `700 22px ${F}`; x.fillText("VYBELAB", 36, 138);
    x.font = `700 30px ${F}`; x.fillText("HW_06", 36, 196);
    x.font = `500 19px ${F}`; x.fillText("SUBMIT", 36, 232);
    const lt = new THREE.CanvasTexture(c); lt.colorSpace = THREE.SRGBColorSpace; lt.anisotropy = 4;
    const lab = new THREE.Mesh(new THREE.PlaneGeometry(.112, .116), new THREE.MeshStandardMaterial({ map: lt, roughness: .6 }));
    lab.rotation.x = -Math.PI / 2; lab.position.y = .00228;
    floppy.add(lab);
  }
  raw.add(floppy);

  /* model, slot, coin */
  let top = .597, coin = null;
  const loader = new GLTFLoader(); loader.setMeshoptDecoder(MeshoptDecoder);
  loader.load("https://cdn.jsdelivr.net/gh/MahumSamar/crt-dive-studio-model@v1/pc.glb", gl => {
    const m = gl.scene;
    m.updateMatrixWorld(true);
    const hit = new THREE.Raycaster(new THREE.Vector3(-.02, 2, -.12), new THREE.Vector3(0, -1, 0)).intersectObject(m, true)[0];
    if (hit) top = hit.point.y;
    raw.add(m);
    const bz = new THREE.Mesh(new THREE.BoxGeometry(.11, .004, .03), new THREE.MeshStandardMaterial({ color: 0x8d877f, roughness: .5, metalness: .2 }));
    bz.position.set(-.02, top + .002, -.12);
    const sl = new THREE.Mesh(new THREE.BoxGeometry(.092, .005, .011), new THREE.MeshStandardMaterial({ color: 0x050404, roughness: .9 }));
    sl.position.set(-.02, top + .0025, -.12);
    const cg = new THREE.CylinderGeometry(.042, .042, .008, 48); cg.rotateX(Math.PI / 2);
    coin = new THREE.Mesh(cg, new THREE.MeshStandardMaterial({ color: 0xe2a947, metalness: 1, roughness: .28, emissive: 0x3a1200 }));
    coin.position.set(-.02, top + .3, -.12); coin.visible = false;
    raw.add(bz, sl, coin);
  }, undefined, err => console.warn("Model failed to load", err));

  /* sizing */
  function size() {
    const w = sceneEl.clientWidth, h = sceneEl.clientHeight;
    if (!w || !h) return;
    R.setSize(w, h, false);
    const a = w / h, mob = innerWidth < 991;
    const d = mob ? (a >= 1 ? 2.75 : 3.0) : (a < .75 ? 3.45 : 3.05);
    cam.aspect = a; cam.position.set(0, .34 * d, d); cam.lookAt(0, mob ? -.02 : -.03, 0);
    cam.updateProjectionMatrix();
  }
  new ResizeObserver(size).observe(sceneEl);
  size();

  /* scroll states */
  const KF = [[0, -.78, .16, 0, .94], [1, -.55, .2, 0, 1], [2, .38, .12, 0, 1], [3, -.22, .42, -.02, 1], [4.6, -1.05, .18, .2, .96]];
  const kf = p => {
    if (p <= KF[0][0]) return KF[0].slice(1);
    for (let i = 0; i < KF.length - 1; i++) {
      const a = KF[i], b = KF[i + 1];
      if (p <= b[0]) { const t = ss((p - a[0]) / (b[0] - a[0])); return a.slice(1).map((v, j) => v + (b[j + 1] - v) * t); }
    }
    return KF[KF.length - 1].slice(1);
  };
  let st = null, fp = 0, cp = 0, last = performance.now(), lastDraw = 0;
  function frame(now) {
    const dt = Math.min(100, now - last); last = now;
    const t = now / 1000, p = P();
    const tg = kf(p);
    if (!st) st = tg.slice();
    const k = 1 - Math.pow(1 - .085, dt / 16.7), k2 = 1 - Math.pow(1 - .085 * 1.3, dt / 16.7);
    st = st.map((v, i) => v + (tg[i] - v) * k);
    const fT = p < .55 ? 0 : p < 1 ? (p - .55) / .45 * .5 : cl(.5 + (p - 1) / .6 * .5);
    fp += (fT - fp) * k2;
    cp += (cl((p - 2.35) / .65) - cp) * k2;
    const idle = reduce ? 0 : 1;
    pc.rotation.set(st[1], st[0], .012 * Math.sin(.9 * t) * idle);
    pc.position.y = st[2] + .012 * Math.sin(1.4 * t) * idle;
    pc.scale.setScalar(st[3]);
    const h = 1 - cl(2 * fp), ins = cl(2 * (fp - .5));
    floppy.position.set(.205, .054 + .13 * h + .008 * Math.sin(2 * t) * h * idle, .43 + .058 + .16 * h - .136 * ins);
    floppy.rotation.set(.55 * h, -.35 * h, .12 * h);
    floppy.visible = fp < .995;
    if (coin) {
      coin.visible = p > 2.1 && cp < .97;
      coin.position.y = top + .3 - .36 * cp * cp;
      coin.rotation.y = 6 * (1 - cp);
    }
    const m = p < 1.55 ? "load" : p < 2.6 ? "logo" : "coin";
    if (m !== mode) { mode = m; glitch = 1; }
    sLight.intensity = .45 + .1 * Math.sin(7 * t) + glitch * 1.5;
    if (now - lastDraw > 41) { lastDraw = now; drawScreen(t); tex.needsUpdate = true; }
    R.render(scene, cam);
  }
  new IntersectionObserver(([e]) => R.setAnimationLoop(e.isIntersecting ? frame : null)).observe($("#stage"));
}
}
