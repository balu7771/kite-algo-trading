"""Application configuration and file paths for the FastAPI backend."""

from pathlib import Path
import os

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT_DIR / ".env"
SESSION_FILE = Path(__file__).resolve().parent / ".kite_session.json"

ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]
