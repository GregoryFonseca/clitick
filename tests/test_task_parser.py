from datetime import datetime, time, timedelta

import pytest

from clitick.api.client import TickTickClient
from clitick.config.settings import TickTickSettings
from clitick.core.project import Project
from clitick.core.task_parser import parse_task_text


def _now() -> datetime:
    return datetime.now().replace(second=0, microsecond=0)


def _assert_task_create_matches_parsed(parsed) -> None:
    task = parsed.to_task_create()

    assert task.project_id == parsed.project_id
    assert task.title == parsed.clean_title
    assert task.start_date == parsed.start_date
    assert task.due_date == parsed.due_date
    assert task.is_all_day == parsed.is_all_day


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TickTickClient:
    client = TickTickClient(
        settings=TickTickSettings(
            client_id="test-client-id",
            client_secret="test-client-secret",
            redirect_uri="http://127.0.0.1:8080/",
        )
    )

    projects = [
        Project(id="work-id", name="Work"),
        Project(id="personal-id", name="Personal"),
        Project(id="deep-work-id", name="Deep Work"),
    ]
    monkeypatch.setattr(client, "list_projects", lambda: projects)
    return client


def test_matches_project_name_without_tilde_case_insensitively(
    client: TickTickClient,
) -> None:
    parsed = client.parse_task_text("review docs work", default_project_id="")

    assert parsed.clean_title == "review docs"
    assert parsed.project_name == "Work"
    assert parsed.project_id == "work-id"
    _assert_task_create_matches_parsed(parsed)


def test_matches_project_name_with_tilde_case_insensitively(
    client: TickTickClient,
) -> None:
    parsed = client.parse_task_text("buy milk ~personal", default_project_id="")

    assert parsed.clean_title == "buy milk"
    assert parsed.project_name == "Personal"
    assert parsed.project_id == "personal-id"
    _assert_task_create_matches_parsed(parsed)


def test_uses_default_project_when_no_project_matches(client: TickTickClient) -> None:
    now = _now()
    parsed = client.parse_task_text("plain inbox task", default_project_id="")

    assert parsed.project_name is None
    assert parsed.project_id == ""
    assert parsed.start_date is None
    assert parsed.due_date == datetime.combine(now.date(), time(hour=9))
    assert parsed.is_all_day is True
    _assert_task_create_matches_parsed(parsed)


def test_parses_now_as_timed_start_with_default_duration() -> None:
    parsed = parse_task_text("start timer now", default_project_id="")

    assert parsed.start_date
    assert parsed.due_date == parsed.start_date + timedelta(minutes=15)
    assert parsed.is_all_day is False
    _assert_task_create_matches_parsed(parsed)


def test_parses_single_datetime_as_start_time() -> None:
    now = _now()
    tomorrow = now.date() + timedelta(days=1)

    parsed = parse_task_text("review tomorrow 2pm", default_project_id="", now=now)

    assert parsed.start_date == datetime.combine(tomorrow, time(hour=14))
    assert parsed.due_date == datetime.combine(tomorrow, time(hour=14, minute=15))
    assert parsed.is_all_day is False
    _assert_task_create_matches_parsed(parsed)


def test_parses_all_day_date_without_from_or_to() -> None:
    now = _now()
    tomorrow = now.date() + timedelta(days=1)

    parsed = parse_task_text("holiday tomorrow", default_project_id="", now=now)

    assert parsed.start_date is None
    assert parsed.due_date == datetime.combine(tomorrow, time(hour=9))
    assert parsed.is_all_day is True
    _assert_task_create_matches_parsed(parsed)


def test_parses_from_to_range() -> None:
    now = _now()
    tomorrow = now.date() + timedelta(days=1)

    parsed = parse_task_text(
        "focus from tomorrow 2pm to tomorrow 4pm",
        default_project_id="",
        now=now,
    )

    assert parsed.start_date == datetime.combine(tomorrow, time(hour=14))
    assert parsed.due_date == datetime.combine(tomorrow, time(hour=16))
    assert parsed.duration_minutes is None
    assert parsed.is_all_day is False
    _assert_task_create_matches_parsed(parsed)


def test_parses_until_as_alias_for_to() -> None:
    now = _now()
    tomorrow = now.date() + timedelta(days=1)

    parsed = parse_task_text(
        "focus from tomorrow 2pm until tomorrow 4pm",
        default_project_id="",
        now=now,
    )

    assert parsed.start_date == datetime.combine(tomorrow, time(hour=14))
    assert parsed.due_date == datetime.combine(tomorrow, time(hour=16))
    _assert_task_create_matches_parsed(parsed)


def test_parses_from_without_end_as_fifteen_minutes() -> None:
    now = _now()
    tomorrow = now.date() + timedelta(days=1)

    parsed = parse_task_text(
        "stretch from tomorrow 2pm", default_project_id="", now=now
    )

    assert parsed.start_date == datetime.combine(tomorrow, time(hour=14))
    assert parsed.due_date == datetime.combine(tomorrow, time(hour=14, minute=15))
    assert parsed.is_all_day is False
    _assert_task_create_matches_parsed(parsed)


def test_parses_for_duration_from_start() -> None:
    now = _now()
    tomorrow = now.date() + timedelta(days=1)

    parsed = parse_task_text(
        "meeting from tomorrow 2pm for 90m",
        default_project_id="",
        now=now,
    )

    assert parsed.start_date == datetime.combine(tomorrow, time(hour=14))
    assert parsed.due_date == datetime.combine(tomorrow, time(hour=15, minute=30))
    assert parsed.duration_minutes == 90
    _assert_task_create_matches_parsed(parsed)


def test_parses_lasts_duration_keyword() -> None:
    now = _now()
    tomorrow = now.date() + timedelta(days=1)

    parsed = parse_task_text(
        "workshop from tomorrow 2pm lasts 2h",
        default_project_id="",
        now=now,
    )

    assert parsed.start_date == datetime.combine(tomorrow, time(hour=14))
    assert parsed.due_date == datetime.combine(tomorrow, time(hour=16))
    assert parsed.duration_minutes == 120
    _assert_task_create_matches_parsed(parsed)


def test_back_computes_start_when_duration_and_end_are_given() -> None:
    now = _now()
    tomorrow = now.date() + timedelta(days=1)

    parsed = parse_task_text(
        "wrap up until tomorrow 4pm for 30m", default_project_id="", now=now
    )

    assert parsed.start_date == datetime.combine(tomorrow, time(hour=15, minute=30))
    assert parsed.due_date == datetime.combine(tomorrow, time(hour=16))
    assert parsed.duration_minutes == 30
    _assert_task_create_matches_parsed(parsed)


def test_parses_at_time_as_timed_start() -> None:
    now = _now()

    parsed = parse_task_text("call alice at 18:30", default_project_id="", now=now)

    assert parsed.start_date == datetime.combine(now.date(), time(hour=18, minute=30))
    assert parsed.due_date == datetime.combine(now.date(), time(hour=18, minute=45))
    assert parsed.is_all_day is False
    _assert_task_create_matches_parsed(parsed)


def test_parses_in_minutes_as_timed_start() -> None:
    now = _now()

    parsed = parse_task_text(
        "water plants in 30 minutes", default_project_id="", now=now
    )

    assert parsed.start_date == now + timedelta(minutes=30)
    assert parsed.due_date == now + timedelta(minutes=45)
    assert parsed.is_all_day is False
    _assert_task_create_matches_parsed(parsed)


def test_parses_in_hours_as_timed_start() -> None:
    now = _now()

    parsed = parse_task_text("call back in 2 hours", default_project_id="", now=now)

    assert parsed.start_date == now + timedelta(hours=2)
    assert parsed.due_date == now + timedelta(hours=2, minutes=15)
    assert parsed.is_all_day is False
    _assert_task_create_matches_parsed(parsed)


def test_parses_in_days_as_all_day_by_default() -> None:
    now = _now()

    parsed = parse_task_text("pay rent in 3 days", default_project_id="", now=now)

    assert parsed.start_date is None
    assert parsed.due_date == datetime.combine(
        now.date() + timedelta(days=3), time(hour=9)
    )
    assert parsed.is_all_day is True
    _assert_task_create_matches_parsed(parsed)


def test_parses_in_weeks_with_explicit_time_as_timed_start() -> None:
    now = _now()

    parsed = parse_task_text("doctor in 2 weeks at 9am", default_project_id="", now=now)

    expected_start = datetime.combine(now.date() + timedelta(weeks=2), time(hour=9))
    assert parsed.start_date == expected_start
    assert parsed.due_date == expected_start + timedelta(minutes=15)
    assert parsed.is_all_day is False
    _assert_task_create_matches_parsed(parsed)


def test_raises_when_only_metadata_is_left() -> None:
    with pytest.raises(ValueError, match="did not contain a title"):
        parse_task_text(
            "from tomorrow 2pm to tomorrow 4pm", default_project_id="", now=_now()
        )
