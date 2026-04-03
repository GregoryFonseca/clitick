from datetime import datetime
from typing import Annotated

import typer
from rich.console import Console

from clitick.api.client import TickTickAPIError, TickTickClient

app = typer.Typer()
console = Console()


@app.command()
def add(text: Annotated[list[str], typer.Argument()]) -> None:
    task_text = " ".join(text).strip()
    if not task_text:
        raise typer.BadParameter("Task text is required.")

    client = TickTickClient.from_env()

    try:
        parsed = client.parse_task_text(task_text)
        task_create = parsed.to_task_create()

        created_task = client.create_task(task_create)
        console.print()
        console.print("[bold]Created task[/bold]")
        console.print(created_task.to_rich_renderable())
    except (TickTickAPIError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc


@app.command()
def start(text: Annotated[list[str], typer.Argument()]) -> None:
    task_text = " ".join(text).strip()
    if not task_text:
        raise typer.BadParameter("Task text is required.")

    client = TickTickClient.from_env()

    try:
        stopped_tasks = client.stop_ongoing_tasks()
        if stopped_tasks:
            console.print(f"[bold]Stopped {len(stopped_tasks)} ongoing task(s)[/bold]")
            for task in stopped_tasks:
                console.print(task.to_rich_renderable())
            console.print()

        parsed = client.parse_task_text(task_text)
        task_create = parsed.to_task_create()

        now = _matching_now(task_create.due_date or task_create.start_date)
        task_create.start_date = now
        task_create.is_all_day = False

        if task_create.due_date is None or task_create.due_date <= now:
            task_create.due_date = now.replace(
                hour=23,
                minute=59,
                second=59,
                microsecond=0,
            )

        created_task = client.create_task(task_create)
        console.print()
        console.print("[bold]Created task[/bold]")
        console.print(created_task.to_rich_renderable())
    except (TickTickAPIError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc


@app.command()
def stop():
    client = TickTickClient.from_env()

    try:
        stopped_tasks = client.stop_ongoing_tasks()
        if not stopped_tasks:
            console.print("[bold yellow]No ongoing tasks found.[/bold yellow]")
            return

        console.print(f"[bold]Stopped {len(stopped_tasks)} task(s)[/bold]")
        for task in stopped_tasks:
            console.print(task.to_rich_renderable())
    except (TickTickAPIError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc


@app.command()
def login():
    client = TickTickClient.from_env()
    token = client.authenticate()
    typer.echo(
        f"Authenticated successfully. Token expires at {token.expires_at.isoformat()}"
    )


def _matching_now(reference: datetime | None) -> datetime:
    if reference is not None and reference.tzinfo is not None:
        return datetime.now(reference.tzinfo)
    return datetime.now()


def main():
    app()


if __name__ == "__main__":
    main()
