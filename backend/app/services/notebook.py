"""Notebook checks (shown to the student before submitting and to the mentor) and the mentor's read-only view."""
import json
import re


def _src(cell) -> str:
    s = cell.get("source", "")
    return "".join(s) if isinstance(s, list) else (s or "")


def inspect_notebook(nb: dict, filename: str, file_prefix: str | None, question_count: int) -> dict:
    """Mirror of the checks the browser shows before upload. Warnings never block a submission."""
    cells = nb.get("cells") or []
    code = [c for c in cells if isinstance(c, dict) and c.get("cell_type") == "code"]
    filled = [c for c in code if _src(c).strip()]
    error_cells = [i + 1 for i, c in enumerate(filled)
                   if any(o.get("output_type") == "error" for o in c.get("outputs") or [] if isinstance(o, dict))]
    not_run = sum(1 for c in filled if c.get("execution_count") is None)
    comments = sum(1 for c in filled for line in _src(c).splitlines() if line.strip().startswith("#"))
    name_ok = bool(file_prefix) and filename.lower().startswith(file_prefix.lower()) and filename.lower().endswith(".ipynb") \
        and len(filename) > len(file_prefix) + len(".ipynb")
    return {
        "code_cells": len(filled),
        "markdown_cells": sum(1 for c in cells if isinstance(c, dict) and c.get("cell_type") == "markdown"),
        "not_run": not_run,
        "error_cells": error_cells,
        "comment_lines": comments,
        "name_ok": name_ok,
        "expected_cells": question_count,
    }


def warnings_of(checks: dict | None) -> int:
    c = checks or {}
    n = 0
    n += 1 if c.get("not_run") else 0
    n += 1 if c.get("error_cells") else 0
    n += 1 if c.get("code_cells", 0) < c.get("expected_cells", 0) else 0
    n += 1 if c.get("comment_lines", 0) < c.get("expected_cells", 0) else 0
    n += 0 if c.get("name_ok", True) else 1
    return n


def parse_notebook(content: bytes) -> dict | None:
    """The notebook as a dict, or None when it isn't a valid .ipynb (JSON with a cells list)."""
    try:
        nb = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(nb, dict) or not isinstance(nb.get("cells"), list):
        return None
    return nb


def notebook_for_review(content: bytes | None) -> list[dict] | None:
    """Cells and outputs as plain data. Outputs are untrusted: only text, and PNG/JPEG images as data URLs."""
    if content is None:
        return None
    try:
        nb = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(nb, dict):
        return None
    text = lambda v: ("".join(str(x) for x in v) if isinstance(v, list) else str(v or ""))[:20000]
    cells = []
    for c in (nb.get("cells") or [])[:400]:
        if not isinstance(c, dict) or c.get("cell_type") not in ("code", "markdown", "raw"):
            continue
        outs = []
        for o in (c.get("outputs") or [])[:20] if c.get("cell_type") == "code" else []:
            if not isinstance(o, dict):
                continue
            kind = o.get("output_type")
            if kind == "stream":
                outs.append({"type": "stream", "name": o.get("name"), "text": text(o.get("text"))})
            elif kind == "error":
                outs.append({"type": "error", "ename": str(o.get("ename", ""))[:200], "evalue": str(o.get("evalue", ""))[:2000]})
            elif kind in ("execute_result", "display_data"):
                data = o.get("data") or {}
                out = {"type": "data", "text": text(data.get("text/plain"))}
                for mime in ("image/png", "image/jpeg"):
                    img = text(data.get(mime)).replace("\n", "") if data.get(mime) else ""
                    if img and len(img) < 3_000_000 and re.fullmatch(r"[A-Za-z0-9+/=]+", img):
                        out["image"] = "data:%s;base64,%s" % (mime, img)
                        break
                outs.append(out)
        cells.append({"type": c["cell_type"], "source": text(c.get("source")),
                      "count": c.get("execution_count") if isinstance(c.get("execution_count"), int) else None,
                      "outputs": outs})
    return cells
