// VybeLab offline support.
// Keeps the student portal and the Python editor working when the page is reloaded
// while the internet (or the VybeLab server) is down. API calls are never cached here:
// the portal keeps its own copy of the data it needs (see src/portal/net.ts).
const PAGES = "vl-pages-v2";        // portal page and Python worker: refreshed from the network when it's there
const FILES = "vl-files-v2";        // Python runtime, fonts, pictures, built /assets/ (hashed names): never change

const PAGE_FILES = ["/portal", "/py-worker.mjs"];
const RUNTIME_FILES = [
  "/fonts/sometype-mono.woff2", "/img/sorry-pal.gif", "/img/left-portal.gif",
  "/pyodide/pyodide.mjs", "/pyodide/pyodide.asm.mjs", "/pyodide/pyodide.asm.wasm",
  "/pyodide/python_stdlib.zip", "/pyodide/pyodide-lock.json",
];

self.addEventListener("install", event => {
  event.waitUntil((async () => {
    const pages = await caches.open(PAGES);
    await pages.addAll(PAGE_FILES);
    const files = await caches.open(FILES);
    // the portal page's built styles and scripts (their names change with every build)
    const html = await (await pages.match("/portal")).text();
    const assets = [...new Set([...html.matchAll(/(?:src|href)="(\/assets\/[^"]+)"/g)].map(m => m[1]))];
    for (const url of [...RUNTIME_FILES, ...assets]) {
      if (!(await files.match(url))) await files.add(url);
    }
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", event => {
  event.waitUntil((async () => {
    for (const key of await caches.keys()) {
      if (key !== PAGES && key !== FILES) await caches.delete(key);
    }
    await self.clients.claim();
  })());
});

// Network first, but don't wait forever on a dead connection.
async function fromNetwork(request, ms) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), ms);
  try {
    return await fetch(request, { signal: ctrl.signal });
  } finally {
    clearTimeout(timer);
  }
}

self.addEventListener("fetch", event => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin || url.pathname.startsWith("/api/")) return;

  // Never-changing files: from the cache, fetched once (Python packages added later are kept too).
  if (/^\/(pyodide|fonts|img|assets)\//.test(url.pathname)) {
    event.respondWith((async () => {
      const cache = await caches.open(FILES);
      const hit = await cache.match(req, { ignoreSearch: true });
      if (hit) return hit;
      const res = await fetch(req);
      if (res.ok) cache.put(req, res.clone());
      return res;
    })());
    return;
  }

  // The student portal page and the Python worker: newest from the server, saved copy when offline.
  const isPortalPage = req.mode === "navigate" && /^\/(portal|login|app)\/?$/.test(url.pathname);
  const isAsset = url.pathname === "/py-worker.mjs";
  if (!isPortalPage && !isAsset) return;
  const key = isPortalPage ? "/portal" : url.pathname;
  event.respondWith((async () => {
    const cache = await caches.open(PAGES);
    try {
      const res = await fromNetwork(req, 4000);
      if (res.ok) cache.put(key, res.clone());
      return res;
    } catch (e) {
      const hit = await cache.match(key);
      if (hit) return hit;
      throw e;
    }
  })());
});
