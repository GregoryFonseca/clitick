from datetime import datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_serializer, model_validator
from rich import box
from rich.panel import Panel
from rich.table import Table


class Task(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str | None = None
    project_id: str | None = Field(
        default=None, validation_alias="projectId", serialization_alias="projectId"
    )
    title: str | None = None
    content: str | None = None
    status: int | None = None
    is_all_day: bool | None = Field(
        default=None, validation_alias="isAllDay", serialization_alias="isAllDay"
    )
    due_date: datetime | None = Field(
        default=None, validation_alias="dueDate", serialization_alias="dueDate"
    )
    start_date: datetime | None = Field(
        default=None, validation_alias="startDate", serialization_alias="startDate"
    )

    @field_serializer("start_date", "due_date", when_used="json")
    def serialize_datetime(self, value: datetime | None) -> str | None:
        if value is None:
            return None

        return value.astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")

    def to_rich_renderable(self) -> Panel:
        table = Table(show_header=False, box=None, pad_edge=False)
        table.add_column("Field", style="bright_cyan", no_wrap=True)
        table.add_column("Value", style="white")

        rows = [
            ("Project ID", self.project_id if self.project_id != "" else "Inbox"),
            ("All Day", _format_value(self.is_all_day)),
            ("Start", _format_value(self.start_date)),
            ("Due", _format_value(self.due_date)),
        ]
        if self.id:
            rows.insert(0, ("ID", self.id))

        for label, value in rows:
            table.add_row(label, value)

        return Panel(
            table,
            title=f"[bold bright_white]{self.title or 'Task'}[/bold bright_white]",
            title_align="left",
            border_style="bright_cyan",
            box=box.HEAVY,
            expand=False,
        )

    def is_ongoing(self, now: datetime | None = None) -> bool:
        if self.status == 2:
            return False
        if self.start_date is None or self.due_date is None:
            return False

        current = _matching_datetime_kind(now, self.start_date)
        due = _matching_datetime_kind(self.due_date, self.start_date)

        return self.start_date <= current < due


class TaskCreate(Task):
    @model_validator(mode="after")
    def validate_requirements(self) -> Self:
        if not self.title:
            raise ValueError("title is required for task creation")
        if self.project_id is None:
            raise ValueError("project_id is required for task creation")
        return self


def _format_value(value: object) -> str:
    if value is None:
        return "-"
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _matching_datetime_kind(value: datetime | None, reference: datetime) -> datetime:
    if value is None:
        return datetime.now(reference.tzinfo) if reference.tzinfo is not None else datetime.now()
    if reference.tzinfo is not None:
        return value.astimezone(reference.tzinfo) if value.tzinfo is not None else value.replace(tzinfo=reference.tzinfo)
    if value.tzinfo is not None:
        return value.replace(tzinfo=None)
    return value
