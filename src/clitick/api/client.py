from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import requests
import warnings
from pyticktick import Client as PyTickTickClient

from clitick.api.auth import (
    DEFAULT_TOKEN_PATH,
    OAuthToken,
    authenticate_and_save,
    load_token,
    refresh_token,
    save_token,
)
from clitick.config.settings import TickTickSettings
from clitick.core.project import Project
from clitick.core.task import Task, TaskCreate
from clitick.core.task_parser import ParsedTaskText, parse_task_text


class TickTickAPIError(RuntimeError):
    pass


class TickTickClient:
    def __init__(
        self,
        settings: TickTickSettings,
        token: OAuthToken | None = None,
        token_path: str | Path = DEFAULT_TOKEN_PATH,
    ) -> None:
        self.settings = settings
        self.token_path = Path(token_path)
        self.token = token or load_token(self.token_path)
        self._client: PyTickTickClient | None = None

    @classmethod
    def from_env(cls, env_file: str | Path = ".env") -> "TickTickClient":
        return cls(settings=TickTickSettings.from_env(env_file))

    def authenticate(self) -> OAuthToken:
        self.token = authenticate_and_save(self.settings, self.token_path)
        self._client = None
        return self.token

    def create_task(self, task: TaskCreate) -> Task:
        created = self._require_client().create_task_v1(
            data=task.model_dump(exclude_none=True, mode="json"),
        )
        return Task.model_validate(created.model_dump(mode="json"))

    def create_task_from_text(
        self,
        text: str,
        *,
        default_project_id: str | None = None,
    ) -> Task:
        parsed = self.parse_task_text(text, default_project_id=default_project_id)
        return self.create_task(parsed.to_task_create())

    def parse_task_text(
        self,
        text: str,
        *,
        default_project_id: str | None = None,
    ) -> ParsedTaskText:
        resolved_default_project_id = (
            default_project_id
            if default_project_id is not None
            else self.inbox_project_id()
        )
        return parse_task_text(
            text,
            projects=self.project_name_to_id_map(),
            default_project_id=resolved_default_project_id,
        )

    def list_projects(self) -> list[Project]:
        projects = self._require_client().get_projects_v1().root
        return [
            Project(
                id=project.id,
                name=project.name,
                kind=project.kind,
            )
            for project in projects
        ]

    def project_name_to_id_map(self) -> dict[str, str]:
        return {project.name: project.id for project in self.list_projects()}

    def list_tasks(self, project_id: str | None = None) -> list[Task]:
        if project_id is not None:
            return self._list_project_tasks(project_id)

        return self._list_active_tasks_v2()

    def list_ongoing_tasks(self, now: datetime | None = None) -> list[Task]:
        return [task for task in self.list_tasks() if task.is_ongoing(now)]

    def stop_ongoing_tasks(self, now: datetime | None = None) -> list[Task]:
        ongoing_tasks = self.list_ongoing_tasks(now)
        if not ongoing_tasks:
            return []

        stopped_tasks: list[Task] = []
        for task in ongoing_tasks:
            if task.id is None or task.project_id is None:
                continue

            stop_time = _matching_now(task.due_date or task.start_date or now)
            updated = self._require_client().update_task_v1(
                task_id=task.id,
                data={
                    "id": task.id,
                    "project_id": task.project_id,
                    "due_date": _format_ticktick_datetime(stop_time),
                },
            )
            self._require_client().complete_task_v1(task.project_id, task.id)
            stopped_tasks.append(Task.model_validate(updated.model_dump(mode="json")))

        return stopped_tasks

    def inbox_project_id(self) -> str:
        return ""

    def _require_token(self) -> OAuthToken:
        if self.token is None:
            raise TickTickAPIError(
                "No OAuth token is available. Authenticate first and save a token."
            )

        if self.token.is_expired():
            self._refresh_token()

        if self.token is None:
            raise TickTickAPIError("OAuth token refresh failed.")

        return self.token

    def _refresh_token(self) -> None:
        if self.token is None:
            raise TickTickAPIError("Cannot refresh a missing OAuth token.")

        self.token = refresh_token(self.settings, self.token)
        save_token(self.token, self.token_path)
        self._client = None

    def _list_project_tasks(self, project_id: str) -> list[Task]:
        project_data = self._require_client().get_project_with_data_v1(project_id)
        payload = project_data.model_dump(mode="json")
        tasks = payload.get("tasks", [])
        return [Task.model_validate(item) for item in tasks]

    def _list_active_tasks_v2(self) -> list[Task]:
        batch = self._require_client().get_batch_v2()
        payload = batch.model_dump(mode="json")
        task_payloads = payload.get("sync_task_bean", {}).get("update", [])

        tasks: list[Task] = []
        for item in task_payloads:
            try:
                tasks.append(Task.model_validate(item))
            except Exception:
                continue
        return tasks

    def _require_client(self) -> PyTickTickClient:
        if self._client is None:
            token = self._require_token()
            client_kwargs: dict[str, Any] = {
                "v1_client_id": self.settings.client_id,
                "v1_client_secret": self.settings.client_secret,
                "v1_token": {
                    "value": token.access_token,
                    "expiration": int(token.expires_at.timestamp()),
                },
                "override_forbid_extra": True,
            }

            try:
                with warnings.catch_warnings():
                    warnings.filterwarnings(
                        "ignore",
                        message="Cannot signon to v2 without `v2_username` and `v2_password`",
                        category=UserWarning,
                    )
                    bootstrap_client = PyTickTickClient(**client_kwargs)
                if self.settings.v2_username and self.settings.v2_password:
                    client_kwargs["v2_token"] = self._get_v2_token(bootstrap_client)
                    self._client = PyTickTickClient(**client_kwargs)
                else:
                    self._client = bootstrap_client
            except Exception as exc:
                raise TickTickAPIError(str(exc)) from exc

        return self._client

    def _get_v2_token(self, bootstrap_client: PyTickTickClient) -> str:
        if self.settings.v2_username is None or self.settings.v2_password is None:
            raise TickTickAPIError(
                "V2 task retrieval requires TICKTICK_V2_USERNAME and TICKTICK_V2_PASSWORD."
            )

        response = requests.post(
            f"{bootstrap_client.v2_base_url}user/signon?wc=true&remember=true",
            headers=bootstrap_client.v2_headers,
            json={
                "username": self.settings.v2_username,
                "password": self.settings.v2_password,
            },
            timeout=30,
        )
        response.raise_for_status()
        payload = response.json()

        auth_id = payload.get("authId")
        if auth_id is not None:
            if not self.settings.v2_totp_secret:
                raise TickTickAPIError(
                    "TickTick V2 sign-on requires TOTP. Set TICKTICK_V2_TOTP_SECRET."
                )

            verification = bootstrap_client._v2_mfa_verify(
                totp_secret=self.settings.v2_totp_secret,
                auth_id=auth_id,
                base_url=str(bootstrap_client.v2_base_url).rstrip("/"),
                headers=bootstrap_client.v2_headers,
            )
            token = verification.get("token")
        else:
            token = payload.get("token")

        if not token:
            raise TickTickAPIError("TickTick V2 sign-on did not return a token.")

        return token


def _matching_now(reference: datetime | None) -> datetime:
    if reference is not None and reference.tzinfo is not None:
        return datetime.now(reference.tzinfo)
    return datetime.now()


def _format_ticktick_datetime(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.astimezone()
    return value.strftime("%Y-%m-%dT%H:%M:%S%z")
