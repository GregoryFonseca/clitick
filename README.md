# clitick

Small personal CLI for creating and tracking TickTick tasks from the terminal.

Current use cases:
- quick natural-language task creation
- quick "start now" task switching
- stopping currently ongoing tasks

## Setup

This project uses Pixi.

Install dependencies:

```bash
pixi install
```

Run the CLI with:

```bash
pixi run tt --help
```

## Environment

Create a `.env` file with these values:

```env
TICKTICK_CLIENT_ID=
TICKTICK_CLIENT_SECRET=
TICKTICK_REDIRECT_URI=http://127.0.0.1:8080/
TICKTICK_AUTH_BASE_URL=https://ticktick.com/oauth
TICKTICK_V2_USERNAME=
TICKTICK_V2_PASSWORD=
TICKTICK_V2_TOTP_SECRET=
```

What each one is for:
- `TICKTICK_CLIENT_ID`: TickTick Open API app client id
- `TICKTICK_CLIENT_SECRET`: TickTick Open API app client secret
- `TICKTICK_REDIRECT_URI`: OAuth callback URL configured in the TickTick app
- `TICKTICK_AUTH_BASE_URL`: TickTick OAuth base URL
- `TICKTICK_V2_USERNAME`: TickTick account email for unofficial V2 reads
- `TICKTICK_V2_PASSWORD`: TickTick account password for unofficial V2 reads
- `TICKTICK_V2_TOTP_SECRET`: optional 2FA TOTP secret if the account uses MFA

Notes:
- V1 is used for login and task writes
- V2 is used for reading active tasks, mainly because it can see more than the official V1 project listing
- Tokens are cached locally in `~/.clitick/auth.json`

## Login

Authenticate once with:

```bash
pixi run tt login
```

That opens a browser, completes TickTick OAuth, and stores the V1 token locally.

## Commands

Create a task:

```bash
pixi run tt add review docs work tomorrow 2pm
```

Start a task now:

```bash
pixi run tt start work on parser
```

`start` will stop any currently ongoing tasks first, then create a new task starting now.

Stop ongoing tasks:

```bash
pixi run tt stop
```

## Parsing

The task parser supports a few useful patterns:
- project names by name, case-insensitive, optionally with `~`
- `from ... to ...`
- `until ...`
- `for ...` / `lasts ...`
- `now`
- relative phrases like `in 30 minutes`, `in 2 hours`, `in 3 days`

If no date or time is given, the task defaults to an all-day task for today.

## Tests

Run tests with:

```bash
pixi run pytest
```

## Caveat

This is a personal/internal tool. The read side currently leans on `pyticktick` and TickTick's unofficial V2 API, so it may break if TickTick changes their web API.
