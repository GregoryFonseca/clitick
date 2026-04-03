import time
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from secrets import token_urlsafe
from threading import Thread
from typing import cast
from urllib.parse import parse_qs, urlencode, urlparse

import requests
from pydantic import BaseModel

from clitick.config.settings import TickTickSettings

DEFAULT_TOKEN_PATH = Path.home() / ".clitick" / "auth.json"


class OAuthToken(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "Bearer"
    expires_at: datetime

    def is_expired(self, skew_seconds: int = 60) -> bool:
        now = datetime.now(timezone.utc)
        return now >= self.expires_at - timedelta(seconds=skew_seconds)


def load_token(path: str | Path = DEFAULT_TOKEN_PATH) -> OAuthToken | None:
    token_path = Path(path)
    if not token_path.exists():
        return None

    return OAuthToken.model_validate_json(token_path.read_text())


def save_token(token: OAuthToken, path: str | Path = DEFAULT_TOKEN_PATH) -> None:
    token_path = Path(path)
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(token.model_dump_json(indent=2))


def exchange_code_for_token(
    settings: TickTickSettings,
    code: str,
) -> OAuthToken:
    response = requests.post(
        f"{settings.auth_base_url}/token",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data={
            "client_id": settings.client_id,
            "client_secret": settings.client_secret,
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": settings.redirect_uri,
            "scope": "tasks:read tasks:write",
        },
        timeout=30,
    )
    response.raise_for_status()
    return _token_from_response(response.json())


def build_authorization_url(settings: TickTickSettings, state: str) -> str:
    query = urlencode(
        {
            "client_id": settings.client_id,
            "response_type": "code",
            "redirect_uri": settings.redirect_uri,
            "scope": "tasks:read tasks:write",
            "state": state,
        }
    )
    return f"{settings.auth_base_url}/authorize?{query}"


def authenticate(settings: TickTickSettings) -> OAuthToken:
    state = token_urlsafe(24)
    code = _receive_authorization_code(settings, state)
    return exchange_code_for_token(settings, code)


def refresh_token(
    settings: TickTickSettings,
    token: OAuthToken,
) -> OAuthToken:
    response = requests.post(
        f"{settings.auth_base_url}/token",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data={
            "client_id": settings.client_id,
            "client_secret": settings.client_secret,
            "refresh_token": token.refresh_token,
            "grant_type": "refresh_token",
            "scope": "tasks:read tasks:write",
        },
        timeout=30,
    )
    response.raise_for_status()
    refreshed_token = _token_from_response(response.json())
    if not refreshed_token.refresh_token:
        refreshed_token.refresh_token = token.refresh_token
    return refreshed_token


def authenticate_and_save(
    settings: TickTickSettings,
    path: str | Path = DEFAULT_TOKEN_PATH,
) -> OAuthToken:
    token = authenticate(settings)
    save_token(token, path)
    return token


def _token_from_response(payload: dict) -> OAuthToken:
    expires_in = int(payload["expires_in"])
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in)

    return OAuthToken(
        access_token=payload["access_token"],
        refresh_token=payload.get("refresh_token", ""),
        token_type=payload.get("token_type", "Bearer"),
        expires_at=expires_at,
    )


def _receive_authorization_code(settings: TickTickSettings, expected_state: str) -> str:
    redirect_uri = urlparse(settings.redirect_uri)
    if redirect_uri.hostname is None or redirect_uri.port is None:
        raise ValueError(
            "redirect_uri must include an explicit host and port for local OAuth login"
        )

    callback_server = _OAuthCallbackServer(
        (redirect_uri.hostname, redirect_uri.port),
        _OAuthCallbackHandler,
    )
    callback_server.expected_state = expected_state

    server_thread = Thread(target=callback_server.serve_forever, daemon=True)
    server_thread.start()

    authorization_url = build_authorization_url(settings, expected_state)
    browser_opened = webbrowser.open(authorization_url, new=2)
    if not browser_opened:
        print("Open this URL in your browser to continue authentication:")
        print(authorization_url)

    deadline = time.monotonic() + 300
    try:
        while time.monotonic() < deadline:
            if callback_server.code is not None or callback_server.error is not None:
                break
            time.sleep(0.1)
    finally:
        callback_server.shutdown()
        callback_server.server_close()
        server_thread.join(timeout=1)

    if callback_server.error is not None:
        raise ValueError(callback_server.error)
    if callback_server.code is None:
        raise TimeoutError("Timed out waiting for the OAuth callback.")

    return callback_server.code


class _OAuthCallbackServer(HTTPServer):
    code: str | None = None
    error: str | None = None
    expected_state: str


class _OAuthCallbackHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        server = cast(_OAuthCallbackServer, self.server)

        query = parse_qs(urlparse(self.path).query)
        error = query.get("error", [None])[0]
        state = query.get("state", [None])[0]
        code = query.get("code", [None])[0]

        if error:
            server.error = f"TickTick OAuth returned an error: {error}"
            self._respond(400, "Authentication failed. You can close this window.")
        elif state != server.expected_state:
            server.error = "TickTick OAuth state mismatch."
            self._respond(400, "Authentication failed. You can close this window.")
        elif code is None:
            server.error = "TickTick OAuth callback did not include a code."
            self._respond(400, "Authentication failed. You can close this window.")
        else:
            server.code = code
            self._respond(200, "Authentication complete. You can close this window.")

        Thread(target=server.shutdown, daemon=True).start()

    def log_message(self, format: str, *args: object) -> None:
        return

    def _respond(self, status_code: int, message: str) -> None:
        body = message.encode()
        self.send_response(status_code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
