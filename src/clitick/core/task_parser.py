from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Mapping

from clitick.core.task import TaskCreate

_RANGE_PATTERN = re.compile(
    r"\bfrom\s+(?P<start>.+?)\s+(?:to|until)\s+(?P<end>.+?)(?=$|\s+(?:for|lasts)\s+\d|\s+~|$)",
    re.IGNORECASE,
)
_FROM_PATTERN = re.compile(
    r"\bfrom\s+(?P<start>.+?)(?=$|\s+(?:for|lasts)\s+\d|\s+~|$)",
    re.IGNORECASE,
)
_UNTIL_PATTERN = re.compile(
    r"\buntil\s+(?P<end>.+?)(?=$|\s+(?:for|lasts)\s+\d|\s+~|$)",
    re.IGNORECASE,
)
_DURATION_PATTERN = re.compile(
    r"\b(?:for|lasts)\s+(?P<value>\d+)\s*(?P<unit>m|mins?|minutes?|h|hrs?|hours?)\b",
    re.IGNORECASE,
)
_AT_TIME_PATTERN = re.compile(
    r"\bat\s+(?P<time>\d{1,2}(?::\d{2})?\s*(?:am|pm)?)\b",
    re.IGNORECASE,
)
_IN_PATTERN = re.compile(
    r"\bin\s+(?P<value>\d+)\s*(?P<unit>min|mins?|minutes?|h|hr|hrs?|hours?|d|day|days|w|wk|wks|week|weeks?)"
    r"(?:\s+at\s+(?P<time>\d{1,2}(?::\d{2})?\s*(?:am|pm)?))?\b",
    re.IGNORECASE,
)
_SINGLE_DATETIME_PATTERN = re.compile(
    r"\b(?P<value>now|today(?:\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?)?|tomorrow(?:\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?)?|"
    r"(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)(?:\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?)?|"
    r"\d{4}-\d{2}-\d{2}(?:\s+\d{1,2}(?::\d{2})?(?:\s*(?:am|pm))?)?|"
    r"\d{1,2}/\d{1,2}(?:/\d{4})?(?:\s+\d{1,2}(?::\d{2})?(?:\s*(?:am|pm))?)?)\b",
    re.IGNORECASE,
)


@dataclass(slots=True)
class ParsedTaskText:
    raw_text: str
    clean_title: str
    project_name: str | None = None
    project_id: str | None = None
    start_date: datetime | None = None
    due_date: datetime | None = None
    duration_minutes: int | None = None
    is_all_day: bool = True

    def to_task_create(self) -> TaskCreate:
        return TaskCreate(
            project_id=self.project_id,
            title=self.clean_title,
            is_all_day=self.is_all_day,
            start_date=self.start_date,
            due_date=self.due_date,
        )


def parse_task_text(
    text: str,
    *,
    projects: Mapping[str, str] | None = None,
    default_project_id: str | None = None,
    now: datetime | None = None,
) -> ParsedTaskText:
    current_time = now or datetime.now()
    working_text = " ".join(text.split())

    project_name, working_text = _extract_project_name(working_text, projects)
    project_id = _resolve_project_id(project_name, projects) or default_project_id

    range_match = _RANGE_PATTERN.search(working_text)
    start_date: datetime | None = None
    due_date: datetime | None = None
    is_all_day = True

    if range_match:
        start_date = _parse_datetime_fragment(range_match.group("start"), current_time)
        due_date = _parse_datetime_fragment(
            range_match.group("end"),
            current_time,
        )
        if (
            start_date is not None
            and due_date < start_date
            and not _fragment_has_explicit_day(range_match.group("end"))
            and _fragment_has_explicit_time(range_match.group("end"))
        ):
            due_date = datetime.combine(start_date.date(), due_date.time())
            if due_date < start_date:
                due_date += timedelta(days=1)
        working_text = _strip_match(working_text, range_match)
        is_all_day = False
    else:
        from_match = _FROM_PATTERN.search(working_text)
        if from_match:
            start_date = _parse_datetime_fragment(
                from_match.group("start"), current_time
            )
            working_text = _strip_match(working_text, from_match)
            is_all_day = False

        until_match = _UNTIL_PATTERN.search(working_text)
        if until_match and due_date is None:
            due_date = _parse_datetime_fragment(until_match.group("end"), current_time)
            working_text = _strip_match(working_text, until_match)
            is_all_day = False

        if due_date is None and start_date is None:
            relative_in_match = _IN_PATTERN.search(working_text)
            if relative_in_match:
                parsed_datetime, parsed_is_all_day = _parse_in_fragment(
                    relative_in_match,
                    current_time,
                )
                working_text = _strip_match(working_text, relative_in_match)
                if parsed_is_all_day:
                    due_date = parsed_datetime
                    is_all_day = True
                else:
                    start_date = parsed_datetime
                    is_all_day = False
            else:
                single_datetime_match = _SINGLE_DATETIME_PATTERN.search(working_text)
                if single_datetime_match:
                    parsed_datetime = _parse_datetime_fragment(
                        single_datetime_match.group("value"),
                        current_time,
                    )
                    working_text = _strip_match(working_text, single_datetime_match)
                    if _fragment_has_explicit_time(
                        single_datetime_match.group("value")
                    ):
                        start_date = parsed_datetime
                        is_all_day = False
                    else:
                        due_date = parsed_datetime
                        is_all_day = True

        at_time_match = _AT_TIME_PATTERN.search(working_text)
        if at_time_match and start_date is None and due_date is None:
            start_date = _parse_datetime_fragment(
                at_time_match.group("time"), current_time
            )
            working_text = _strip_match(working_text, at_time_match)
            is_all_day = False

    duration_match = _DURATION_PATTERN.search(working_text)
    duration_minutes = (
        _parse_duration_minutes(duration_match) if duration_match else None
    )
    working_text = _strip_match(working_text, duration_match)

    if start_date and due_date is None and duration_minutes is not None:
        due_date = start_date + timedelta(minutes=duration_minutes)
        is_all_day = False
    elif due_date and start_date is None and duration_minutes is not None:
        start_date = due_date - timedelta(minutes=duration_minutes)
        is_all_day = False
    elif start_date and due_date and duration_minutes is not None:
        start_date = due_date - timedelta(minutes=duration_minutes)
        is_all_day = False
    elif start_date and due_date is None:
        due_date = start_date + timedelta(minutes=15)
        is_all_day = False

    clean_title = working_text.strip()
    if not clean_title:
        raise ValueError("Task text did not contain a title after parsing metadata.")

    if start_date is None and due_date is None:
        due_date = datetime.combine(current_time.date(), time(hour=9))
        is_all_day = True

    return ParsedTaskText(
        raw_text=text,
        clean_title=clean_title,
        project_name=project_name,
        project_id=project_id,
        start_date=start_date,
        due_date=due_date,
        duration_minutes=duration_minutes,
        is_all_day=is_all_day,
    )


def _resolve_project_id(
    project_name: str | None,
    projects: Mapping[str, str] | None,
) -> str | None:
    if project_name is None or projects is None:
        return None

    direct_match = projects.get(project_name)
    if direct_match is not None:
        return direct_match

    lowered_name = project_name.casefold()
    for candidate_name, candidate_id in projects.items():
        if candidate_name.casefold() == lowered_name:
            return candidate_id

    return None


def _extract_project_name(
    text: str,
    projects: Mapping[str, str] | None,
) -> tuple[str | None, str]:
    if not projects:
        return _extract_tilde_project_name(text)

    for candidate_name in sorted(projects, key=len, reverse=True):
        pattern = re.compile(
            rf"(?<!\w)~?{re.escape(candidate_name)}(?!\w)",
            re.IGNORECASE,
        )
        match = pattern.search(text)
        if match is not None:
            return candidate_name, _strip_match(text, match)

    return _extract_tilde_project_name(text)


def _extract_tilde_project_name(text: str) -> tuple[str | None, str]:
    match = re.search(r"(?:^|\s)~(?P<folder>[A-Za-z0-9_\-/]+)", text)
    if match is None:
        return None, text
    return match.group("folder"), _strip_match(text, match)


def _parse_datetime_fragment(value: str, reference: datetime) -> datetime:
    cleaned = value.strip().casefold()
    if cleaned == "now":
        return reference

    relative_datetime = _parse_relative_datetime(cleaned, reference)
    if relative_datetime is not None:
        return relative_datetime

    if cleaned == "today":
        return datetime.combine(reference.date(), time(hour=9))
    if cleaned == "tomorrow":
        return datetime.combine(reference.date() + timedelta(days=1), time(hour=9))

    parsed_reference = _parse_relative_day(cleaned, reference.date())
    if parsed_reference is not None:
        return datetime.combine(parsed_reference, time(hour=9))

    dt_with_date = _parse_date_time(cleaned, reference)
    if dt_with_date is not None:
        return dt_with_date

    parsed_time = _parse_time(cleaned)
    if parsed_time is not None:
        return datetime.combine(reference.date(), parsed_time)

    raise ValueError(f"Could not parse datetime fragment: {value!r}")


def _fragment_has_explicit_time(value: str) -> bool:
    cleaned = value.strip().casefold()
    if cleaned == "now":
        return True

    if " " in cleaned:
        _, _, tail = cleaned.partition(" ")
        return _parse_time(tail) is not None

    return _parse_time(cleaned) is not None


def _fragment_has_explicit_day(value: str) -> bool:
    cleaned = value.strip().casefold()
    if cleaned.startswith(("today", "tomorrow")):
        return True

    weekday_prefixes = (
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
    )
    if cleaned.startswith(weekday_prefixes):
        return True

    if re.match(r"^\d{4}-\d{2}-\d{2}\b", cleaned):
        return True
    if re.match(r"^\d{1,2}/\d{1,2}(?:/\d{4})?\b", cleaned):
        return True

    return False


def _parse_in_fragment(
    match: re.Match[str], reference: datetime
) -> tuple[datetime, bool]:
    value = int(match.group("value"))
    unit = match.group("unit").casefold()
    explicit_time = match.group("time")

    if unit.startswith(("min", "m")):
        return reference + timedelta(minutes=value), False
    if unit.startswith(("h", "hr")):
        return reference + timedelta(hours=value), False

    if unit.startswith(("d", "day")):
        target_date = reference.date() + timedelta(days=value)
    elif unit.startswith(("w", "wk", "week")):
        target_date = reference.date() + timedelta(weeks=value)
    else:
        raise ValueError(f"Unsupported relative unit: {unit}")

    if explicit_time:
        parsed_time = _parse_time(explicit_time)
        if parsed_time is None:
            raise ValueError(
                f"Could not parse time in relative fragment: {explicit_time!r}"
            )
        return datetime.combine(target_date, parsed_time), False

    return datetime.combine(target_date, time(hour=9)), True


def _parse_relative_datetime(value: str, reference: datetime) -> datetime | None:
    day_part, _, time_part = value.partition(" ")
    if not time_part:
        return None

    if day_part == "today":
        target_date = reference.date()
    elif day_part == "tomorrow":
        target_date = reference.date() + timedelta(days=1)
    else:
        target_date = _parse_relative_day(day_part, reference.date())

    if target_date is None:
        return None

    parsed_time = _parse_time(time_part)
    if parsed_time is None:
        return None

    return datetime.combine(target_date, parsed_time)


def _parse_relative_day(value: str, reference_date: date) -> date | None:
    weekdays = {
        "monday": 0,
        "tuesday": 1,
        "wednesday": 2,
        "thursday": 3,
        "friday": 4,
        "saturday": 5,
        "sunday": 6,
    }
    if value not in weekdays:
        return None

    target_weekday = weekdays[value]
    days_ahead = (target_weekday - reference_date.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    return reference_date + timedelta(days=days_ahead)


def _parse_date_time(value: str, reference: datetime) -> datetime | None:
    normalized = re.sub(r"\s+", " ", value.strip())
    for pattern in (
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d %H",
        "%Y-%m-%d %I:%M%p",
        "%Y-%m-%d %I%p",
    ):
        try:
            return datetime.strptime(
                normalized.replace(" am", "am").replace(" pm", "pm"), pattern
            )
        except ValueError:
            continue

    day_part, _, time_part = normalized.partition(" ")
    parsed_date = _parse_short_date(day_part, reference.date())
    parsed_time = _parse_time(time_part) if time_part else None
    if parsed_date and parsed_time:
        return datetime.combine(parsed_date, parsed_time)
    if parsed_date:
        return datetime.combine(parsed_date, time(hour=9))

    return None


def _parse_short_date(value: str, reference_date: date) -> date | None:
    for pattern in ("%Y-%m-%d", "%m/%d", "%m/%d/%Y"):
        try:
            parsed = datetime.strptime(value, pattern)
            if pattern == "%m/%d":
                return parsed.date().replace(year=reference_date.year)
            return parsed.date()
        except ValueError:
            continue
    return None


def _parse_time(value: str) -> time | None:
    cleaned = value.strip().lower()
    for pattern in ("%H:%M", "%H", "%I:%M%p", "%I%p"):
        try:
            return datetime.strptime(cleaned.replace(" ", ""), pattern).time()
        except ValueError:
            continue
    return None


def _parse_duration_minutes(match: re.Match[str] | None) -> int | None:
    if match is None:
        return None

    value = int(match.group("value"))
    unit = match.group("unit").casefold()
    if unit.startswith("h"):
        return value * 60
    return value


def _strip_match(text: str, match: re.Match[str] | None) -> str:
    if match is None:
        return text
    return " ".join(f"{text[: match.start()]} {text[match.end() :]}".split())
