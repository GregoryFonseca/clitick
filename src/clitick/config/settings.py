import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel


class TickTickSettings(BaseModel):
    client_id: str
    client_secret: str
    redirect_uri: str
    api_base_url: str = "https://api.ticktick.com/open/v1"
    auth_base_url: str = "https://ticktick.com/oauth"
    v2_username: str | None = None
    v2_password: str | None = None
    v2_totp_secret: str | None = None

    @classmethod
    def from_env(cls, env_file: str | Path = ".env") -> "TickTickSettings":
        load_dotenv(env_file)

        return cls(
            client_id=_require_env("TICKTICK_CLIENT_ID"),
            client_secret=_require_env("TICKTICK_CLIENT_SECRET"),
            redirect_uri=_require_env("TICKTICK_REDIRECT_URI"),
            api_base_url=os.getenv(
                "TICKTICK_API_BASE_URL", "https://api.ticktick.com/open/v1"
            ),
            auth_base_url=os.getenv(
                "TICKTICK_AUTH_BASE_URL", "https://ticktick.com/oauth"
            ),
            v2_username=os.getenv("TICKTICK_V2_USERNAME")
            or os.getenv("PYTICKTICK_V2_USERNAME"),
            v2_password=os.getenv("TICKTICK_V2_PASSWORD")
            or os.getenv("PYTICKTICK_V2_PASSWORD"),
            v2_totp_secret=os.getenv("TICKTICK_V2_TOTP_SECRET")
            or os.getenv("PYTICKTICK_V2_TOTP_SECRET"),
        )


def _require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise ValueError(f"Missing required environment variable: {name}")
    return value
