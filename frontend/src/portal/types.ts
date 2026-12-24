export type Question = { n: number; title: string; marks: number; bonus: number; text?: string };
export type Checks = {
  code_cells: number; markdown_cells?: number; not_run: number; error_cells: number[]; comment_lines: number;
  name_ok: boolean; expected_cells: number; late?: boolean; source?: string; changes_asked?: string;
};
export type Submission = {
  id: number; version: number; filename: string; size: number; note: string | null; checks: Checks; submitted_at: string;
  status: "submitted" | "graded" | "returned"; score: number | null; grade: string | null; feedback: string | null;
  graded_at: string | null; marks: { n: number; marks: number; bonus: number }[] | null;
};
export type Integrity = { leaves: number; pastes: number; locked: boolean; locked_at: string | null; unlocks: number; limit: number; queued?: boolean };
export type AssignmentSummary = {
  id: string; day: number; title: string; subtitle: string | null; total: number; bonus: number; due_at: string | null;
  late: boolean; questions: number; strict: boolean; locked: boolean; latest: Submission | null;
};
export type Assignment = Omit<AssignmentSummary, "questions"> & {
  questions: Question[]; topics: string[]; instructions: string[]; checklist: string[]; integrity: Integrity;
  worksheet_url: string | null; file_prefix: string | null; expected_filename: string; submissions: Submission[];
};
export type Output =
  | { output_type: "stream"; name: string; text: string }
  | { output_type: "execute_result"; execution_count: number; data: { "text/plain": string }; metadata: object }
  | { output_type: "error"; ename: string; evalue: string; traceback: string[] };
export type Report = Omit<Checks, "markdown_cells" | "late" | "source" | "changes_asked">;
