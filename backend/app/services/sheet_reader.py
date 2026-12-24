"""Read a day's practice sheet (Word, text, Markdown or Jupyter notebook) into an assignment form.

parse(filename, data) returns
  {day, title, subtitle, topics, instructions, questions: [{title, marks, bonus, text}], checklist, file_prefix, warnings}
The mentor always checks the result in the editor before saving, so this reads generously and reports what it guessed.
Standard library only. Ported unchanged from the first VybeLab (tests check it gives the same results).
"""
import io
import json
import re
import zipfile
import xml.etree.ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MAX_TEXT = 4000

QUESTION = re.compile(r"^\s*(?:question|q|exercise|task|problem|program|activity)\s*[-#.]?\s*(\d+)\s*[:.)\-–—]?\s*(.*)$", re.I)
MARKS = re.compile(r"[(\[]\s*(\d+(?:\.\d+)?)\s*(?:marks?|points?|pts?)\s*(?:\+\s*(\d+(?:\.\d+)?)\s*bonus)?\s*[)\]]", re.I)
BONUS = re.compile(r"\bbonus\s*\(?\s*(\d+(?:\.\d+)?)\s*(?:marks?|points?)\s*\)?\s*[:.\-–]?\s*", re.I)
DAY = re.compile(r"\bday\s*[-_ ]?\s*(\d{1,3})\b", re.I)
BYLINE = re.compile(r"^(?=.{0,80}$).*(@\w|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.? \d{1,2},? \d{4}\b|\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b)", re.I)   # "Dec 18, 2026 · @Siva"
TICK = re.compile(r"^\s*(?:☐|□|▢|❑|☑|✓|✔|\[\s?[xX ]?\s?\])\s*")
SECTIONS = [
    ("instructions", re.compile(r"^(instructions?|how to (do|submit|solve).*|rules|guidelines)$", re.I)),
    ("topics", re.compile(r"^(topics?( covered)?|what you('ll| will) (learn|practi[cs]e)|concepts?( covered)?|syllabus)$", re.I)),
    ("marks", re.compile(r"^(marks?( summary| breakdown| scheme)?|marking( scheme)?|grading|scoring|scheme of marks)$", re.I)),
    ("checklist", re.compile(r"^(before you submit.*|checklist|submission checklist|final checks?)$", re.I)),
]


class SheetError(Exception):
    pass


# ---------- turn every format into blocks: (kind, text, extra) ----------
# kinds: h1 h2 (headings), p (paragraph), li (list item; extra = "1" numbered or "-"), code, table (extra = rows)

def docx_blocks(data):
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        root = ET.fromstring(z.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ET.ParseError):
        raise SheetError("That Word file couldn't be opened. Save it again as .docx and retry.")
    numbered = docx_numbering(z)
    styles = docx_style_names(z)
    body = root.find(W + "body")
    out = []
    for el in body if body is not None else []:
        tag = el.tag[len(W):]
        if tag == "p":
            out += docx_para(el, numbered, styles)
        elif tag == "tbl":
            rows = []
            for tr in el.iter(W + "tr"):
                rows.append([" ".join("".join(t.text or "" for t in p.iter(W + "t")) for p in tc.iter(W + "p")).strip()
                             for tc in tr.findall(W + "tc")])
            if rows:
                out.append(("table", "", rows))
    return out


def docx_numbering(z):
    """(numId, level) -> True when that list is numbered (1. 2. 3.) rather than bullets."""
    try:
        root = ET.fromstring(z.read("word/numbering.xml"))
    except (KeyError, ET.ParseError):
        return {}
    abstract = {}
    for a in root.findall(W + "abstractNum"):
        for lvl in a.findall(W + "lvl"):
            fmt = lvl.find(W + "numFmt")
            abstract[(a.get(W + "abstractNumId"), lvl.get(W + "ilvl"))] = fmt is not None and fmt.get(W + "val") not in ("bullet", "none")
    out = {}
    for n in root.findall(W + "num"):
        aid = n.find(W + "abstractNumId")
        if aid is None:
            continue
        for (a, lvl), v in abstract.items():
            if a == aid.get(W + "val"):
                out[(n.get(W + "numId"), lvl)] = v
    return out


def docx_style_names(z):
    try:
        root = ET.fromstring(z.read("word/styles.xml"))
    except (KeyError, ET.ParseError):
        return {}
    out = {}
    for s in root.findall(W + "style"):
        name = s.find(W + "name")
        out[s.get(W + "styleId")] = (name.get(W + "val") if name is not None else s.get(W + "styleId") or "").lower()
    return out


def docx_para(p, numbered, styles):
    ppr = p.find(W + "pPr")
    sid = ""
    if ppr is not None and ppr.find(W + "pStyle") is not None:
        sid = ppr.find(W + "pStyle").get(W + "val") or ""
    style = styles.get(sid, sid.lower())
    text, mono, runs, bold = "", True, 0, True
    for r in p.iter(W + "r"):
        rtext = ""
        for n in r:
            if n.tag == W + "t":
                rtext += n.text or ""
            elif n.tag in (W + "br", W + "cr"):
                rtext += "\n"
            elif n.tag == W + "tab":
                rtext += "    "
        if rtext.strip():
            runs += 1
            fonts = r.find(f"{W}rPr/{W}rFonts")
            face = " ".join(v for v in (fonts.attrib.values() if fonts is not None else []) if v).lower()
            if not re.search(r"courier|consolas|mono|menlo|code", face):
                mono = False
            b = r.find(f"{W}rPr/{W}b")
            if b is None or b.get(W + "val") in ("0", "false"):
                bold = False
        text += rtext
    text = text.replace("\u00a0", " ").rstrip()
    if not text.strip():
        return []
    m = re.match(r"(?:heading|title)\s*(\d)?", style)
    if style == "title" or (m and (m.group(1) or "1") == "1"):
        return [("h1", text.strip(), None)]
    if m:
        return [("h2", text.strip(), None)]
    if "code" in style or "source" in style or "preformatted" in style or (runs and mono):
        return [("code", text, None)]
    num = ppr.find(W + "numPr") if ppr is not None else None
    if num is not None or "list" in style:
        nid = num.find(W + "numId").get(W + "val") if num is not None and num.find(W + "numId") is not None else ""
        lvl = num.find(W + "ilvl").get(W + "val") if num is not None and num.find(W + "ilvl") is not None else "0"
        return [("li", text.strip(), "1" if numbered.get((nid, lvl)) else "-")]
    if bold and runs and len(text) < 90 and "\n" not in text:
        return [("h2", text.strip(), "bold")]
    return [("p", text.strip(), None)]


def text_blocks(text):
    """Markdown or plain text."""
    out, para, code = [], [], None
    def flush():
        if para:
            out.append(("p", " ".join(s.strip() for s in para), None))
            para.clear()
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if code is not None:
            if line.strip().startswith("```"):
                out.append(("code", "\n".join(code).rstrip(), None))
                code = None
            else:
                code.append(line)
            continue
        s = line.strip()
        if s.startswith("```"):
            flush()
            code = []
        elif not s:
            flush()
        elif re.match(r"^#{1,6}\s", s):
            flush()
            level = len(s) - len(s.lstrip("#"))
            out.append(("h1" if level == 1 else "h2", s.lstrip("#").strip(), None))
        elif s.startswith("|") and s.endswith("|"):
            flush()
            cells = [c.strip() for c in s.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                continue
            if out and out[-1][0] == "table":
                out[-1][2].append(cells)
            else:
                out.append(("table", "", [cells]))
        elif re.match(r"^([-*+•]|\d{1,2}[.)])\s+", s) and not TICK.match(s):
            flush()
            kind = "1" if s[0].isdigit() else "-"
            out.append(("li", re.sub(r"^([-*+•]|\d{1,2}[.)])\s+", "", s), kind))
        elif line.startswith("    ") or line.startswith("\t"):
            flush()
            if out and out[-1][0] == "code" and out[-1][2] == "indent":
                out[-1] = ("code", out[-1][1] + "\n" + line[4:] if line.startswith("    ") else line[1:], "indent")
            else:
                out.append(("code", line[4:] if line.startswith("    ") else line[1:], "indent"))
        else:
            if TICK.match(s):
                flush()
                out.append(("li", s, "-"))
                continue
            # a short line on its own that looks like a heading ("Question 2: Loops (5 marks)", "Instructions:")
            if not para and (QUESTION.match(s) or section_of(s)) and len(s) < 120:
                out.append(("h2", s.rstrip(":"), None))
                continue
            if BONUS.match(s):
                flush()
            para.append(s)
    flush()
    if code is not None:
        out.append(("code", "\n".join(code).rstrip(), None))
    for i, b in enumerate(out):   # **bold** and `code` marks are just noise in plain text
        if b[0] in ("p", "li", "h1", "h2"):
            out[i] = (b[0], re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m.group(1) or m.group(2), b[1]).replace("`", ""), b[2])
    return out


def ipynb_blocks(data):
    try:
        nb = json.loads(data.decode("utf-8-sig"))
        cells = nb["cells"]
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        raise SheetError("That notebook couldn't be read. Open it in Jupyter, save it and try again.")
    out = []
    for c in cells:
        src = c.get("source", "")
        src = "".join(src) if isinstance(src, list) else str(src)
        if not src.strip():
            continue
        if c.get("cell_type") == "markdown":
            out += text_blocks(src)
        elif c.get("cell_type") == "code":
            out.append(("code", src.rstrip(), None))
    return out


# ---------- blocks -> assignment ----------

def section_of(text):
    t = re.sub(r"[:\s]+$", "", text.strip()).strip()
    for name, rx in SECTIONS:
        if rx.match(t):
            return name
    return None


def num(s):
    v = float(s)
    return int(v) if v == int(v) else v


def join_body(blocks):
    parts, n = [], 0
    for kind, text, extra in blocks:
        if kind == "li":
            n = n + 1 if extra == "1" else n
            line = ("%d. " % n if extra == "1" else "- ") + text
            if parts and parts[-1][0] == "li":
                parts[-1] = ("li", parts[-1][1] + "\n" + line)
            else:
                parts.append(("li", line))
            continue
        n = 0
        if kind == "table":
            parts.append(("p", "\n".join(" | ".join(r) for r in extra)))
        elif text:
            parts.append((kind, text))
    return "\n\n".join(t for _, t in parts).strip()[:MAX_TEXT]


def lines_of(blocks):
    out = []
    for kind, text, extra in blocks:
        if kind == "table":
            out += [" — ".join(c for c in r if c) for r in extra if any(r)]
        elif kind in ("li", "p", "code"):
            out += [s.strip() for s in text.split("\n") if s.strip()] if kind == "code" else [text]
    return [TICK.sub("", s).strip()[:300] for s in out if TICK.sub("", s).strip()][:30]


def parse(filename, data):
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext == "docx":
        blocks = docx_blocks(data)
    elif ext in ("txt", "md", "markdown", "text"):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("latin-1")
        blocks = text_blocks(text)
    elif ext == "ipynb":
        blocks = ipynb_blocks(data)
    elif ext == "pdf":
        raise SheetError("VybeLab can't read the text inside a PDF. Upload the Word (.docx) version, or paste the sheet into a .txt file.")
    elif ext == "doc":
        raise SheetError("That's an old Word file (.doc). Open it in Word or Google Docs and save it as .docx.")
    else:
        raise SheetError("Upload the sheet as a Word (.docx), text (.txt), Markdown (.md) or notebook (.ipynb) file.")
    if not blocks:
        raise SheetError("That file looks empty.")
    return build(blocks, filename)


def build(blocks, filename=""):
    warnings = []
    # title: the first top heading, or the first heading, or the first line
    first = next((i for i, b in enumerate(blocks) if b[0] == "h1"), None)
    if first is None:
        first = next((i for i, b in enumerate(blocks) if b[0] == "h2" and not QUESTION.match(b[1]) and not section_of(b[1])), None)
    if first is None and blocks[0][0] == "p" and len(blocks[0][1]) <= 100:
        first = 0   # plain text: the first short line is the title
    head = blocks[first][1] if first is not None else ""
    start = first + 1 if first is not None else 0

    # paragraphs between the title and the first section: subtitle, then intro text
    intro = []
    i = start
    while i < len(blocks) and blocks[i][0] not in ("h1", "h2"):
        intro.append(blocks[i])
        i += 1
    intro = [b for b in intro if not re.match(r"^\s*(name|date|batch|roll|class)\s*[:_]", b[1], re.I) and not BYLINE.search(b[1])]

    day = None
    for src in (head, filename, " ".join(b[1] for b in intro[:2])):
        m = DAY.search(src or "")
        if m:
            day = int(m.group(1))
            break
    title = ""
    m = re.match(r"^\s*day\s*\d+\s*(?:practice\s*)?(?:worksheet|sheet|assignment|exercises?|tasks?|homework|practice)?\s*[:\-–—|]\s*(.+)$", head, re.I)
    if m:
        title = m.group(1).strip()
    elif head and not DAY.fullmatch(head.strip()) and not re.match(r"^\s*day\s*\d+\s*(practice\s*)?(worksheet|sheet|assignment|practice)\s*$", head, re.I):
        title = head.strip()
    subtitle = ""
    if intro and intro[0][0] == "p" and len(intro[0][1]) <= 240:
        subtitle = intro.pop(0)[1]
    if not title and subtitle:
        title = re.split(r"[:—–]", subtitle, maxsplit=1)[-1].strip() if len(subtitle) > 70 and ":" in subtitle else subtitle
        if not re.match(r"^\w+\(", title):
            title = title[:1].upper() + title[1:]

    # split the rest into sections by heading
    sections, cur = [], None
    for b in blocks[i:]:
        if b[0] in ("h1", "h2"):
            q = QUESTION.match(b[1])
            kind = "question" if q else section_of(b[1])
            if kind or b[2] != "bold" or cur is None:
                cur = {"kind": kind or "other", "head": b[1], "q": q, "blocks": []}
                sections.append(cur)
                continue
        if cur is None:
            cur = {"kind": "other", "head": "", "q": None, "blocks": []}
            sections.append(cur)
        cur["blocks"].append(b)

    topics, instructions, checklist, questions, table = [], [], [], [], None
    for s in sections:
        k = s["kind"]
        if k == "topics":
            topics += lines_of(s["blocks"])
        elif k == "instructions":
            instructions += lines_of(s["blocks"])
        elif k == "checklist":
            checklist += lines_of(s["blocks"])
        elif k == "marks":
            table = next((b[2] for b in s["blocks"] if b[0] == "table"), None) or [
                [c.strip() for c in re.split(r"\s*[|\t]\s*|\s{2,}|\s+[—–-]\s+", t)] for t in lines_of(s["blocks"])]
        elif k == "question":
            n = int(s["q"].group(1))
            rest = s["q"].group(2).strip()
            marks = bonus = None
            mm = MARKS.search(rest)
            if mm:
                marks = num(mm.group(1))
                bonus = num(mm.group(2)) if mm.group(2) else None
                rest = (rest[:mm.start()] + rest[mm.end():]).strip(" :-–—")
            body, extra_bonus = [], 0
            for b in s["blocks"]:
                bm = BONUS.search(b[1]) if b[0] in ("p", "li") else None
                if bm:
                    extra_bonus += num(bm.group(1))
                body.append(b)
            questions.append({"n": n, "title": rest[:160] or "Question %d" % n, "marks": marks,
                              "bonus": bonus if bonus is not None else extra_bonus, "text": join_body(body)})
        elif k == "other" and not questions:
            intro += s["blocks"]   # unrecognised sections before the questions: keep as instructions

    if intro and not instructions:
        instructions = lines_of(intro)[:10]

    # fill marks from the summary table when the headings didn't say
    if table:
        for row in table:
            cells = [c for c in row if c is not None]
            if len(cells) < 2 or not re.fullmatch(r"(?:q(?:uestion)?\s*)?(\d+)", cells[0].strip(), re.I):
                continue
            qn = int(re.search(r"\d+", cells[0]).group())
            mk = re.search(r"(\d+(?:\.\d+)?)(?:\s*\(\s*\+\s*(\d+(?:\.\d+)?)\s*bonus\s*\))?", cells[-1])
            q = next((x for x in questions if x["n"] == qn), None)
            if q and mk:
                if q["marks"] is None:
                    q["marks"] = num(mk.group(1))
                if mk.group(2) and not q["bonus"]:
                    q["bonus"] = num(mk.group(2))

    questions.sort(key=lambda q: q["n"])
    for q in questions:
        if q["marks"] is None:
            warnings.append("Question %d: no marks found. Enter them before saving." % q["n"])
    if not questions:
        warnings.append("No questions found. Questions are read from headings like \"Question 1: Title (5 marks)\".")
    if not day:
        warnings.append("No day number found. Enter it before saving.")
    if not title:
        warnings.append("No title found. Enter one before saving.")

    prefix = ""
    m = re.search(r"\b([A-Za-z0-9_-]+?)_?your_?name\b", " ".join(instructions), re.I)
    if m:
        prefix = m.group(1) + "_"
    elif day:
        prefix = "Day%d_Practice_" % day

    return {"day": day, "title": title[:120], "subtitle": subtitle[:240], "topics": topics[:30],
            "instructions": instructions[:30], "checklist": checklist[:30], "file_prefix": prefix,
            "questions": [{k: q[k] for k in ("title", "marks", "bonus", "text")} for q in questions[:60]],
            "warnings": warnings}
