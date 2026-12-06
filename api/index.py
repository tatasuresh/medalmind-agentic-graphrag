"""Vercel function entrypoint; the FastAPI app lives in service/web.py (one file per route so the platform's native path matches)."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("NO_TIKTOKEN", "1")

from service.web import app  # noqa: E402,F401
