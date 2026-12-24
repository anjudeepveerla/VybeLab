# The first VybeLab (reference only)

These are the files of the first VybeLab: a Python standard-library server (`server.py`) with hand-written pages.
They are kept here as the specification the new app was ported from, and the backend tests compare against
`db.py` (password hashes) and `sheet_reader.py` (worksheet reading).

They don't run from this folder: the styles, fonts and Python runtime they used now live in `frontend/`.
To run the first version, check out the `main` branch.

The current app is in `backend/` (FastAPI) and `frontend/` (React). See `README.md` at the top of the repo.
