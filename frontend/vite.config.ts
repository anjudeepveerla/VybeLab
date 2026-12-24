import { resolve } from "node:path";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

// Four separate pages, as in the first VybeLab: each has its own styles and its own small React app.
const PAGES: Record<string, string> = {
  "/login": "/portal.html", "/portal": "/portal.html", "/app": "/portal.html",
  "/mentor": "/mentor.html", "/mentor/login": "/mentor.html",
  "/admin": "/admin.html", "/admin/login": "/admin.html",
};

// In development, serve /login, /mentor, /admin ... from their HTML pages (FastAPI does this in production).
function pageRoutes(): Plugin {
  return {
    name: "vybelab-page-routes",
    configureServer(server) {
      server.middlewares.use((req, _res, next) => {
        const [path, query] = (req.url || "/").split("?");
        const page = PAGES[path.replace(/\/+$/, "") || "/"];
        if (page) req.url = page + (query ? "?" + query : "");
        next();
      });
    },
  };
}

const API = process.env.VYBELAB_API || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react(), pageRoutes()],
  server: {
    host: "127.0.0.1", // reachable as http://localhost:5173 and http://127.0.0.1:5173
    port: 5173,
    proxy: { "/api": API, "/health": API, "/worksheets": API },
  },
  build: {
    rollupOptions: {
      input: {
        index: resolve(import.meta.dirname, "index.html"),
        portal: resolve(import.meta.dirname, "portal.html"),
        mentor: resolve(import.meta.dirname, "mentor.html"),
        admin: resolve(import.meta.dirname, "admin.html"),
      },
    },
  },
});
