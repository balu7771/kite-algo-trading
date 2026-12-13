"""Backend-only persistence for the Kite Connect access token.

Stores credentials strictly on the server (never returned to the browser) so
local development reloads do not require logging in again.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Optional

from dotenv import dotenv_values, set_key

from backend.config import ENV_FILE, SESSION_FILE


@dataclass(frozen=True)
class StoredSession:
    """Server-side Kite Connect session credentials."""

    api_key: str
    access_token: str
    updated_at: Optional[str] = None


def load_session(
    session_file: Path = SESSION_FILE,
    env_file: Path = ENV_FILE,
) -> Optional[StoredSession]:
    """Load the saved Kite session from disk, falling back to `.env`."""
    if session_file.exists():
        try:
            payload = json.loads(session_file.read_text(encoding="utf-8"))
            api_key = str(payload.get("api_key", "")).strip()
            access_token = str(payload.get("access_token", "")).strip()
            if api_key and access_token:
                return StoredSession(
                    api_key=api_key,
                    access_token=access_token,
                    updated_at=payload.get("updated_at"),
                )
        except (OSError, ValueError, TypeError):
            pass

    if env_file.exists():
        env_values = dotenv_values(env_file)
        api_key = str(env_values.get("KITE_API_KEY") or "").strip()
        access_token = str(env_values.get("KITE_ACCESS_TOKEN") or "").strip()
        if api_key and access_token:
            return StoredSession(api_key=api_key, access_token=access_token)

    return None


def save_session(
    api_key: str,
    access_token: str,
    session_file: Path = SESSION_FILE,
    env_file: Path = ENV_FILE,
) -> StoredSession:
    """Persist the Kite API key and access token on the backend."""
    clean_api_key = api_key.strip()
    clean_token = access_token.strip()
    updated_at = datetime.now(timezone.utc).isoformat()

    session_file.parent.mkdir(parents=True, exist_ok=True)
    session_file.write_text(
        json.dumps(
            {
                "api_key": clean_api_key,
                "access_token": clean_token,
                "updated_at": updated_at,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    if env_file.exists():
        set_key(str(env_file), "KITE_ACCESS_TOKEN", clean_token)

    return StoredSession(
        api_key=clean_api_key,
        access_token=clean_token,
        updated_at=updated_at,
    )


def clear_session(
    session_file: Path = SESSION_FILE,
    env_file: Path = ENV_FILE,
) -> None:
    """Remove the saved backend session and clear KITE_ACCESS_TOKEN in `.env`."""
    if session_file.exists():
        session_file.unlink()

    if env_file.exists():
        env_values = dotenv_values(env_file)
        if env_values.get("KITE_ACCESS_TOKEN"):
            set_key(str(env_file), "KITE_ACCESS_TOKEN", "")
