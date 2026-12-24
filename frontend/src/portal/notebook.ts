// Turning the editor's code into a notebook, and the checks shown before submitting.
import type { EditorModel } from "./editor";
import { runner } from "./runner";
import type { Assignment, Report } from "./types";

const randomId = () => Array.from(crypto.getRandomValues(new Uint8Array(4)), (b) => b.toString(16).padStart(2, "0")).join("");
export const srcOf = (c: any): string => (Array.isArray(c.source) ? c.source.join("") : c.source || "");
export const textOf = (v: any): string => (Array.isArray(v) ? v.join("") : v || "");
export const clip = (s: string, n = 18) => {
  const l = s.split("\n");
  return l.length > n ? l.slice(0, n).join("\n") + "\n…" : s;
};

export function buildNotebook(a: Assignment, ed: EditorModel, studentName: string) {
  const cells: any[] = [{ id: randomId(), cell_type: "markdown", metadata: {}, source: `# Day ${a.day} Practice: ${a.title}\n${studentName} · written in the VybeLab editor` }];
  for (const q of a.questions || []) {
    const st = ed.cells[q.n];
    cells.push({ id: randomId(), cell_type: "markdown", metadata: {}, source: `## Q${q.n}: ${q.title} (${q.marks} marks${q.bonus ? ` +${q.bonus} bonus` : ""})` });
    const fresh = st.count != null && st.ran === st.code;
    cells.push({ id: randomId(), cell_type: "code", metadata: {}, execution_count: fresh ? st.count : null, source: st.code, outputs: fresh ? st.outputs : [] });
  }
  return {
    cells, nbformat: 4, nbformat_minor: 5,
    metadata: { kernelspec: { name: "python3", display_name: "Python 3", language: "python" }, language_info: { name: "python", version: runner.python || "3" }, vybelab: { editor: true } },
  };
}

export function inspect(nb: any, filename: string, a: Assignment): Report {
  const code = (nb.cells || []).filter((c: any) => c && c.cell_type === "code");
  const filled = code.filter((c: any) => srcOf(c).trim());
  const error_cells: number[] = [];
  filled.forEach((c: any, i: number) => {
    if ((c.outputs || []).some((o: any) => o && o.output_type === "error")) error_cells.push(i + 1);
  });
  const prefix = (a.file_prefix || "").toLowerCase();
  const lower = filename.toLowerCase();
  return {
    code_cells: filled.length,
    expected_cells: (a.questions || []).length,
    not_run: filled.filter((c: any) => c.execution_count == null).length,
    error_cells,
    comment_lines: filled.reduce((n: number, c: any) => n + srcOf(c).split("\n").filter((l: string) => l.trim().startsWith("#")).length, 0),
    name_ok: !!prefix && lower.startsWith(prefix) && lower.endsWith(".ipynb") && lower.length > prefix.length + 6,
  };
}
