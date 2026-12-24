"""Lets the scripts import the app package when run as `uv run python backend/scripts/<name>.py`."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
