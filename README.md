# VybeLab: student portal and mentor dashboard

The landing page, student uploads and mentor grading for VybeLab, powered by VybeSchool.

- `frontend/`: the pages, in React and TypeScript (Vite). Four pages, each its own small React app: the landing page (`src/landing/`), the student portal (`src/portal/`), the mentor dashboard (`src/mentor/`) and the admin panel (`src/admin/`). Shared code is in `src/lib/`.
- `backend/`: the API, in Python with FastAPI and SQLAlchemy. SQLite while developing; the SQL is written so MySQL can replace it later.
  - `app/routers/`: the routes (`public`, `student`, `mentor`, `admin`). `app/services/`: grading, notebooks, worksheet reading, stats, CSV.
  - `alembic/`: the database schema and its migrations.
  - `scripts/`: `seed.py` (demo data), `manage.py` (command line), `cleanup.py` (housekeeping).
  - `tests/`: `unit/` for the rules, `api/` for every route.
- `assignments.json`: Day 1 and Day 2, added on the first run.
- `sample_students.csv`: an example class list for the CSV upload.
- `legacy/`: the first VybeLab (a standard-library Python server), kept only as a reference. It doesn't run from there.

## Run it while developing

You need Python 3.13 or later with [uv](https://docs.astral.sh/uv/), and Node.js 20 or later. Once:

```
copy .env.example .env            (then set VYBELAB_ADMIN_PASSWORD in .env)
uv sync
cd frontend && npm install && cd ..
uv run python backend/scripts/seed.py      (optional: demo cohort, students, mentor)
```

Then two terminals:

```
uv run uvicorn app.main:app --app-dir backend --reload --port 8000
```
```
cd frontend
npm run dev
```

Open **http://localhost:5173**. The page server (Vite) reloads as you edit and passes `/api` calls to the API on port 8000.
If the API is on another address, set `VYBELAB_API` (for example `VYBELAB_API=http://127.0.0.1:3000`) before `npm run dev`.

The database is created and brought up to date (Alembic migrations) each time the API starts, so there is no separate migrate step.
The API's own reference is at http://localhost:8000/api/docs.

| Page | Address |
|---|---|
| Landing page with the live leaderboard | http://localhost:5173 |
| Student login | http://localhost:5173/login |
| Mentor dashboard | http://localhost:5173/mentor |
| Admin panel | http://localhost:5173/admin |

To try it the way a server runs it, build the pages once (`npm run build` in `frontend/`) and open http://localhost:8000: FastAPI then serves the built pages itself.
Rebuild after changing the frontend, or the old pages keep showing.

## Logins

| Who | Page | Logs in with |
|---|---|---|
| Admin | `/admin` | username `vadmb` (or `VYBELAB_ADMIN_USERNAME`) and the password in `VYBELAB_ADMIN_PASSWORD` (if it isn't set, a random one is printed when the server first starts) |
| Mentor | `/mentor` | email and a login ID starting `VM-` |
| Student | `/login` | username (or email) and password |

The admin can also open the mentor dashboard. A student account opens neither.
With `ENV=production` the server refuses to start unless `VYBELAB_ADMIN_PASSWORD` is set and at least 12 characters long.
The admin account is created only on the first start; after that, change the password in the admin panel's **Settings**.

Demo accounts made by `seed.py` (local only): students `asha` / `asha1234` and `ravi` / `ravi1234`, mentor `mentor@vybeschool.test` / `VM-DEMO-2026`.

## Settings

All settings are environment variables, or lines in `.env` (see `.env.example`):

| Name | What it does |
|---|---|
| `ENV` | `production` on a server: secure cookies, no development shortcuts |
| `DATABASE_URL` | default: SQLite at `data/vybelab.db` |
| `DB_POOL_SIZE` | database connections kept open, for a server database such as MySQL (default 10) |
| `VYBELAB_ADMIN_USERNAME` | the admin's username (default `vadmb`) |
| `VYBELAB_ADMIN_PASSWORD` | the first admin password (required in production, at least 12 characters) |
| `SESSION_DAYS` | how long a login lasts (default 14) |
| `COOKIE_SECURE` | force secure (HTTPS-only) cookies on or off (default: on in production) |
| `PUBLIC_URL` | the site's address on a server, for the request origin check |
| `APP_TIMEZONE` | for "this week" and daily charts (default `Asia/Kolkata`) |
| `LEADERBOARD_CACHE_SECONDS` | how long the landing page's leaderboard is cached (default 45) |

`.env` is read from the repo root, or from `backend/`.

## Tests

```
uv run pytest                    (backend: rules, every API route, permissions)
cd frontend && npm run build     (type-checks and builds the pages)
cd frontend && npm run lint      (oxlint)
```

The backend tests use a fresh, throwaway SQLite file, so they never touch `data/`.
The API tests can also check another backend (for example the planned Node.js one): `API_BASE_URL=http://127.0.0.1:3000 uv run pytest backend/tests/api`.
Set `ADMIN_USERNAME` and `ADMIN_PASSWORD` to that backend's admin login.

## Run it on a server

1. Set `ENV=production`, `VYBELAB_ADMIN_PASSWORD` and `PUBLIC_URL` (and `DATABASE_URL` for a server database).
2. `uv sync --no-dev`, then `npm ci && npm run build` in `frontend/`.
3. Start the API without `--reload`: `uv run uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000`, behind HTTPS.
   It serves the built pages, the API and the worksheets from one address.
4. Run `uv run python backend/scripts/cleanup.py` from a daily cron job. It deletes expired logins and old failed-login records.

Never run `seed.py` on a server: it refuses when `ENV=production`.

## Where data lives

| What | Where |
|---|---|
| Everything: users, assignments, submissions, code drafts, strict-mode warnings | `data/vybelab.db` (SQLite) |
| Uploaded notebooks and worksheets | in the database too (`submission_files`, `worksheet_files`), so they move with it |
| Worksheets that ship with the app | `frontend/public/worksheets/` |

`data/` and `.env` are private and are not in Git. Back up `data/`.
Generated passwords are shown once (with a download button) and are never stored in plain text.

## Admin panel

Open `/admin`. It has:

- **Overview**: totals, a 30-day chart of hand-ins and grading, grades given, each cohort's progress, each mentor's grading, top students, students who need attention, and recent activity.
- **Cohorts**: create, rename and delete cohorts (deleting saves a backup copy in the database first, in the `cohort_backups` table). Inside a cohort, upload a CSV of students or add one by hand.
- **Students**: everyone, filterable by cohort. Set a new password, move to another cohort, deactivate, or remove.
- **Mentors**: days uploaded, graded, sent back, time to grade, unlocks and logins for each mentor. Add mentors and issue new login IDs.
- **Assignments**: every day's worksheet, who uploaded it and how it's going.
- **Insights**: CSV downloads of students, cohorts, mentors, assignments and the activity log.
- **Settings** (the link next to your name, top right): change the admin password.

CSV upload columns: `name,email,username,password` (see `sample_students.csv`). The header row is optional, and email is optional.
Leave username or password empty and VybeLab makes one up; the made-up ones are shown once, with a button to download them.
Rows with a problem (no name, username taken, password under 4 characters) are skipped and listed; the rest are created.

Command line:

```
uv run python backend/scripts/manage.py add-mentor "Priya Shah" priya@example.com
uv run python backend/scripts/manage.py reset-login priya@example.com      (a mentor's email, or a student's username)
uv run python backend/scripts/manage.py list-students [cohort]
```

New logins are printed once and never saved in plain text.

## How a submission flows

1. **Student hands in.** The student does one of two things on the assignment page:
   - **Write code here** (the default): writes each answer in the portal's code editor and runs it there (see below).
     **Check & submit** turns the code and its output into a notebook.
   - **Upload a notebook:** uploads a `.ipynb` from Jupyter or Colab (up to 10 MB).

   Before submitting they see checks: a cell per question, cells run, errors, comments, and the file name.
2. **Mentor reviews.** The mentor sees it in the **Review** queue, oldest first, and opens the notebook with its outputs.
3. **Mentor decides.** The mentor does one of two things:
   - **Grade:** gives marks for each question plus any bonus, and writes feedback.
     The letter grade comes from the percentage, as listed in the grade scale below.
   - **Send back for changes:** writes feedback, and the student uploads a fixed version.
     That version goes back into the queue.
4. **Student sees the result.** The student sees their grade, the marks for each question and the feedback, or the requested changes.
   Once a grade is given they can't submit again.

Each student has only one submission per assignment. Submitting again (before it's graded) deletes the old submission and its file, and the mentor only sees the new one, tagged **Resubmitted**.
If the mentor had sent it back, the changes they asked for are shown alongside the new submission.
Until it's graded, a student can also **Delete submission** (on the assignment page). It's removed for good, along with its file, and the mentor no longer sees it.
Once a mentor has graded it, it can't be deleted. On a strict day that is locked, it can't be deleted either.

## Grade scale

| Grade | Percentage |
|---|---|
| A+ | 97–100 |
| A | 93–96 |
| A− | 90–92 |
| B | 80–89 |
| C | 70–79 |
| D | 60–69 |
| F | below 60 |

## Leaderboard

**Score** is marks earned divided by marks available, across the assignments graded so far, or this week for the weekly view.

- Work a student didn't hand in counts as 0.
- An upload still waiting for review doesn't count until it's graded.
- Bonus marks can make up lost marks, up to 100%, and break ties.

The landing page shows the top 10 as first name and last initial. When there are no grades yet, it shows the sample rows.
Mentors see full names, can filter by batch, and can export every grade as a CSV.

## Code editor

Students can write and run Python on the assignment page, with nothing to install and no other website.

- Python runs inside the student's browser using Pyodide (Python 3.14), served by VybeLab from `frontend/public/pyodide/`.
  The first time, the browser loads about 13 MB. After that it's cached.
- Each question has its own box: **Run** or Ctrl + Enter runs it, and the output shows underneath.
  When the code calls `input()`, an input box appears.
- A run stops after 10 seconds, or with **Stop**, so a loop that never ends can't freeze the page.
- Code saves to the server by itself as the student types, so it's still there on another day or another computer.
- On submit, VybeLab builds a normal `.ipynb` file. Mentors grade it like any upload, tagged **Written here**.
- Only the Python standard library is available, which covers the Day 1 and Day 2 work.

## Strict mode

Strict mode is on for every assignment by default. Mentors can turn it off per day in **Assignments** with the **Strict mode** box.
When it's on:

- **Code editor only.** Students must type their code in the portal. Notebook uploads are refused, by the page and by the server.
- **No copy and paste.** Copy, cut, paste and drag-and-drop are blocked on the day's page, and the student sees a warning.
  Each attempt is counted.
- **Start first.** The questions stay hidden until the student presses **Start Day N**, which shows the rules.
- **Leaving is counted.** After Start, each time the student leaves the page, the server records it straight away and the student sees "Warning 1 of 3" when they come back. Leaving means:
  - switching to another tab, window or app;
  - closing the page or reloading it;
  - staying outside the page for more than 1.5 seconds. A quick click on the address bar doesn't count.
- **Locked after 3.** On the third leave the day locks for malpractice.
  - The student can't change their code or submit it. The server refuses both.
  - The mentor sees the student under **Locked for malpractice** on the Review page, with the time and the number of paste attempts.
  - The mentor can press **Unlock**, which resets the warnings to 0. The full history is kept.
- **Mentors see it on every submission.** Each submission shows how many times the student left the page and how many pastes were blocked.
  The queue shows **Left 2×**, **Paste ×N** or **Locked** tags.

All of this runs in the student's browser, so it stops the normal ways to copy and to switch away.
A student who knows how to use the browser's developer tools could still get around it.
Browsers don't let a page stop someone switching tabs, or warn them beforehand. So the rules are shown before Start, a bar stays on screen while they work, and the warning comes the moment they return.

## Assignments

Mentors add and edit assignments on the **Assignments** tab: day, title, questions with marks and bonus, topics, instructions, checklist, due date and worksheet.
Each question also has a details box for the full question, expected output and hints. Students see it above their code box.
**Fill from the day's sheet**: drop the day's Word (.docx), text, Markdown or notebook file at the top of a new assignment.
VybeLab reads the day number, title, topics, instructions, each "Question N: Title (5 marks)" with its text and bonus, the marks table and the checklist, and fills the form.
Check it and save; the sheet is attached for students to download. PDFs can't be read: upload the Word version.

**When students see it**: publish now, open at a set date and time, or save as a draft.
**Cohort**: an assignment is for one cohort or for all of them. Students only see their own cohort's work.

The cohort menu at the top of the mentor dashboard switches every tab (review, students, leaderboard, assignments) to one cohort, and **+ New cohort** adds one.
The **Students** tab can import a whole class from a CSV (`name,email,username,password`).
`assignments.json` only seeds Day 1 and Day 2 on first run (when there are no assignments yet). After that the dashboard is where assignments are edited.
