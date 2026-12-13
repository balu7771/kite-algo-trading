"""Wrapper around the official Kite Connect Python SDK."""

from __future__ import annotations

from typing import Any, Dict

from kiteconnect import KiteConnect
from kiteconnect.exceptions import (
    InputException,
    KiteException,
    NetworkException,
    PermissionException,
    TokenException,
)


class KiteAuthError(Exception):
    """Raised when Kite Connect rejects credentials or the session token."""

    def __init__(self, message: str, status_code: int = 401) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def create_kite_client(api_key: str, access_token: str | None = None) -> KiteConnect:
    """Create a configured KiteConnect client instance."""
    kite = KiteConnect(api_key=api_key.strip())
    if access_token:
        kite.set_access_token(access_token.strip())
    return kite


def build_login_url(api_key: str) -> str:
    """Generate the official Zerodha Kite Connect login URL via the SDK."""
    kite = create_kite_client(api_key)
    return kite.login_url()


def generate_access_token(api_key: str, api_secret: str, request_token: str) -> str:
    """Exchange a Kite request_token for an access_token via the SDK."""
    kite = create_kite_client(api_key)
    try:
        session_data: Dict[str, Any] = kite.generate_session(
            request_token=request_token.strip(),
            api_secret=api_secret.strip(),
        )
    except (TokenException, InputException, PermissionException) as exc:
        raise KiteAuthError(str(exc), status_code=401) from exc
    except NetworkException as exc:
        raise KiteAuthError(
            f"Unable to reach Kite Connect API: {exc}",
            status_code=502,
        ) from exc
    except KiteException as exc:
        raise KiteAuthError(str(exc), status_code=400) from exc

    access_token = str(session_data.get("access_token") or "").strip()
    if not access_token:
        raise KiteAuthError(
            "Kite Connect did not return an access token.",
            status_code=502,
        )
    return access_token


def fetch_profile(api_key: str, access_token: str) -> Dict[str, Any]:
    """Fetch the authenticated user's Kite profile using a saved access token."""
    kite = create_kite_client(api_key, access_token=access_token)
    try:
        profile = kite.profile()
    except (TokenException, PermissionException) as exc:
        raise KiteAuthError(
            f"Kite session is invalid or expired: {exc}",
            status_code=401,
        ) from exc
    except NetworkException as exc:
        raise KiteAuthError(
            f"Unable to reach Kite Connect API: {exc}",
            status_code=502,
        ) from exc
    except KiteException as exc:
        raise KiteAuthError(str(exc), status_code=400) from exc

    return {
        "user_name": profile.get("user_name") or "",
        "user_id": profile.get("user_id") or "",
        "user_shortname": profile.get("user_shortname") or "",
        "email": profile.get("email") or "",
        "broker": profile.get("broker") or "",
        "user_type": profile.get("user_type") or "",
        "products": list(profile.get("products") or []),
        "exchanges": list(profile.get("exchanges") or []),
        "order_types": list(profile.get("order_types") or []),
    }
