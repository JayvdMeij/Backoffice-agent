"""Command line. This is where a run reads the clock and the settings."""

import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from itertools import islice
from pathlib import Path
from typing import Annotated

import typer
import yaml
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError, ProgrammingError

from draftline.core.auth import Accounts, AuthError
from draftline.core.config import Settings, get_settings
from draftline.core.context import RunContext
from draftline.core.daily import AlreadyRunningError, Limits, run_batch
from draftline.core.db.connection import connect, migrate, session_factory
from draftline.core.db.roles import set_up_app_role, set_up_mcp_role
from draftline.core.demo import seed
from draftline.core.evals.cases import Split, load_cases
from draftline.core.evals.harness import run_eval
from draftline.core.evals.report import EvalMeta, load_report, regressions, save_report, to_markdown
from draftline.core.follow_up import follow_up
from draftline.core.llm.budget import Budget
from draftline.core.llm.client import LlmClient
from draftline.core.llm.errors import LlmError
from draftline.core.llm.live import AnthropicBackend
from draftline.core.llm.replay import RecordingBackend, ReplayBackend
from draftline.core.llm.request import Backend
from draftline.core.logs import set_up_logs
from draftline.core.runner import prepare_draft
from draftline.core.trace import MemoryTrace
from draftline.core.workflow import AnyWorkflow, FollowsUp, UnknownWorkflowError, get_workflow
from draftline.mcp_server import create_server

app = typer.Typer(no_args_is_help=True, pretty_exceptions_show_locals=False)
users = typer.Typer(no_args_is_help=True, help="Manage who can sign in to the dashboard.")
app.add_typer(users, name="user")


@app.callback()
def main() -> None:
    """Agents prepare back-office work. People approve it."""
    set_up_logs(as_json=get_settings().environment != "local")


class Mode(StrEnum):
    """Mock replays recorded answers and is free. Live costs money."""

    mock = "mock"
    live = "live"


def _fail(message: str) -> typer.Exit:
    typer.echo(f"Error: {message}", err=True)
    return typer.Exit(2)


def _workflow(name: str) -> AnyWorkflow:
    try:
        return get_workflow(name)
    except UnknownWorkflowError as error:
        raise _fail(str(error)) from error


def _dollars(value: str) -> Decimal:
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise typer.BadParameter("must be an amount in USD, for example 0.10") from None
    if not amount.is_finite() or amount <= 0:
        raise typer.BadParameter("must be more than 0")
    return amount


def _date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise typer.BadParameter("must look like 2026-12-21") from None


def _backend(mode: Mode, settings: Settings, workflow: str, *, record: bool) -> Backend:
    recordings = settings.evals_dir / workflow / "recordings"
    if mode is Mode.mock:
        return ReplayBackend(recordings)
    # A copy outside git, so a draft that is rejected can become an eval case with its answer.
    kept = settings.cache_dir / "recordings" / workflow
    return RecordingBackend(AnthropicBackend(), recordings if record else kept)


def _commit() -> str:
    """Return the current commit, marked when there are changes on top of it."""
    try:
        result = subprocess.run(
            ["git", "describe", "--always", "--dirty", "--exclude=*"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return result.stdout.strip()


ModeOption = Annotated[Mode, typer.Option(help="mock is free; live calls the Claude API.")]
BudgetOption = Annotated[
    Decimal | None,
    typer.Option("--budget-usd", parser=_dollars, metavar="USD", help="Most this may cost."),
]


@app.command("migrate")
def migrate_command() -> None:
    """Bring the database tables up to date, and the database users that are set."""
    try:
        settings = get_settings()
        with connect(settings.database_url) as engine:
            migrate(engine)
            if settings.app_database_user and settings.app_database_password:
                set_up_app_role(engine, settings.app_database_user, settings.app_database_password)
            if settings.mcp_database_user and settings.mcp_database_password:
                set_up_mcp_role(engine, settings.mcp_database_user, settings.mcp_database_password)
    except OperationalError as error:
        raise _fail("cannot reach the database; start it with `docker compose up`") from error
    typer.echo("Database is up to date")


@app.command()
def run(
    workflow: str,
    input_file: Annotated[
        Path | None, typer.Option("--input", exists=True, dir_okay=False, help="YAML or JSON.")
    ] = None,
    as_of: Annotated[
        date | None, typer.Option(parser=_date, metavar="DATE", help="Date to use as today.")
    ] = None,
    mode: ModeOption = Mode.mock,
    budget_usd: BudgetOption = None,
    limit: Annotated[int, typer.Option(min=1, help="Most new inputs to prepare.")] = 5,
) -> None:
    """Prepare drafts and put them in the approval queue."""
    settings = get_settings()
    selected = _workflow(workflow)
    today = as_of or datetime.now(UTC).date()
    budget = Budget(budget_usd or settings.run_budget_usd)
    backend = _backend(mode, settings, workflow, record=False)
    try:
        if input_file:
            data = yaml.safe_load(input_file.read_text(encoding="utf-8"))
            items = [selected.input_model.model_validate(data)]
        else:
            llm = LlmClient(backend, settings.model, budget, MemoryTrace())
            found = selected.fetch_inputs(RunContext(as_of=today, llm=llm))
            items = list(islice(found, limit))
        with connect(settings.database_url) as engine:
            for item in items:
                draft_id = prepare_draft(
                    selected,
                    item,
                    sessions=session_factory(engine),
                    backend=backend,
                    model=settings.model,
                    budget=budget,
                    mode=mode.value,
                    as_of=today,
                )
                typer.echo(f"Draft {draft_id} is waiting for approval")
    except ValidationError as error:
        raise _fail(f"the input does not fit this workflow:\n{error}") from error
    except LlmError as error:
        raise _fail(f"{type(error).__name__}: {error}") from error
    except OperationalError as error:
        raise _fail("cannot reach the database; start it with `docker compose up`") from error
    except ProgrammingError as error:
        raise _fail("the database is not ready; run `draftline migrate` first") from error
    if not items:
        typer.echo("Nothing to do: this workflow found no new input. Pass a file with --input.")


@app.command()
def daily(
    workflow: str,
    mode: ModeOption = Mode.mock,
    limit: Annotated[int, typer.Option(min=1, help="Most new inputs to prepare.")] = 5,
) -> None:
    """Prepare drafts for input that was not done before. Meant for a scheduled job."""
    settings = get_settings()
    selected = _workflow(workflow)
    try:
        with connect(settings.database_url) as engine:
            result = run_batch(
                selected,
                engine=engine,
                backend=_backend(mode, settings, workflow, record=False),
                model=settings.model,
                mode=mode.value,
                limits=Limits(settings.daily_budget_usd, settings.monthly_budget_usd, limit),
                now=datetime.now(UTC),
            )
    except AlreadyRunningError as error:
        raise _fail(str(error)) from error
    except OperationalError as error:
        raise _fail("cannot reach the database; start it with `docker compose up`") from error
    except ProgrammingError as error:
        raise _fail("the database is not ready; run `draftline migrate` first") from error
    if result.error or result.failed:
        raise typer.Exit(1)


@app.command("follow-up")
def follow_up_command(workflow: str) -> None:
    """Look at what became of approved drafts, such as a deal in the CRM. Free."""
    selected = _workflow(workflow)
    if not isinstance(selected, FollowsUp):
        raise _fail(f"the results of {workflow} do not live on in another system")
    try:
        with connect(get_settings().database_url) as engine:
            result = follow_up(selected, session_factory(engine))
    except OperationalError as error:
        raise _fail("cannot reach the database; start it with `docker compose up`") from error
    except ProgrammingError as error:
        raise _fail("the database is not ready; run `draftline migrate` first") from error
    typer.echo(f"Looked at {result.checked}, and {result.changed} changed")


@app.command("eval")
def eval_command(
    workflow: str,
    mode: ModeOption = Mode.mock,
    budget_usd: BudgetOption = None,
    only: Annotated[
        list[str] | None, typer.Option("--case", help="Only this case. Can be repeated.")
    ] = None,
    split: Annotated[
        Split | None, typer.Option(help="Only dev or holdout. Improve prompts on dev only.")
    ] = None,
    record: Annotated[bool, typer.Option(help="Save live answers for mock mode.")] = False,
    baseline: Annotated[
        Path | None,
        typer.Option(exists=True, dir_okay=False, help="Fail when a score is lower than here."),
    ] = None,
) -> None:
    """Measure a workflow on its eval cases."""
    settings = get_settings()
    selected = _workflow(workflow)
    if mode is Mode.live and budget_usd is None:
        raise _fail("a live eval costs money and needs --budget-usd")
    if record and mode is Mode.mock:
        raise _fail("--record only works with --mode live")
    try:
        cases = load_cases(settings.evals_dir / workflow / "cases")
    except FileNotFoundError as error:
        raise _fail(str(error)) from error
    if only:
        unknown = set(only) - {case.id for case in cases}
        if unknown:
            raise _fail(f"unknown case: {', '.join(sorted(unknown))}")
        cases = [case for case in cases if case.id in only]
    if split:
        cases = [case for case in cases if case.split == split]
    if not cases:
        raise _fail("no case is left with these options")
    report = run_eval(
        selected,
        cases,
        _backend(mode, settings, workflow, record=record),
        Budget(budget_usd or Decimal(0)),
        EvalMeta(
            workflow=selected.name,
            workflow_version=selected.version,
            mode=mode.value,
            model=settings.model,
            commit=_commit(),
            created_at=datetime.now(UTC),
        ),
    )
    path = save_report(report, settings.evals_dir / "results" / workflow)
    typer.echo(to_markdown(report))
    typer.echo(f"Saved to {path}")
    problems = regressions(load_report(baseline), report) if baseline else []
    for problem in problems:
        typer.echo(f"Worse than the baseline: {problem}", err=True)
    if problems or report.errors:
        raise typer.Exit(1)


@app.command("mcp")
def mcp_command() -> None:
    """Let Claude look at drafts and start examples. It cannot approve. Started by Claude."""
    create_server(get_settings()).run()


@app.command("demo-seed")
def demo_seed() -> None:
    """Fill the public demo with fixed drafts. Free, and safe to repeat."""
    settings = get_settings()
    if not settings.demo:
        raise _fail("this is not the demo; set DRAFTLINE_DEMO=true for its own database")
    try:
        with connect(settings.database_url) as engine:
            made = seed(session_factory(engine), settings)
    except OperationalError as error:
        raise _fail("cannot reach the database; start it with `docker compose up`") from error
    except ProgrammingError as error:
        raise _fail("the database is not ready; run `draftline migrate` first") from error
    typer.echo(f"The demo is ready, with {made} new drafts")


class RoleOption(StrEnum):
    """A reviewer can approve. A viewer can only read."""

    reviewer = "reviewer"
    viewer = "viewer"


PasswordOption = Annotated[
    str,
    typer.Option(
        prompt=True,
        confirmation_prompt=True,
        hide_input=True,
        envvar="DRAFTLINE_NEW_PASSWORD",
        help="Leave this out to type it unseen. On the command line it ends up in your history.",
    ),
]


@contextmanager
def _accounts() -> Iterator[Accounts]:
    try:
        with connect(get_settings().database_url) as engine:
            yield Accounts(session_factory(engine))
    except AuthError as error:
        raise _fail(str(error)) from error
    except OperationalError as error:
        raise _fail("cannot reach the database; start it with `docker compose up`") from error
    except ProgrammingError as error:
        raise _fail("the database is not ready; run `draftline migrate` first") from error


@users.command("add")
def add_user(
    username: str, role: Annotated[RoleOption, typer.Option()], password: PasswordOption
) -> None:
    """Create a user."""
    with _accounts() as accounts:
        accounts.add(username, password, role.value)
    typer.echo(f"User {username} can sign in as {role.value}")


@users.command("password")
def change_password(username: str, password: PasswordOption) -> None:
    """Set a new password. The user has to sign in again."""
    with _accounts() as accounts:
        accounts.set_password(username, password)
    typer.echo(f"User {username} has a new password")


@users.command("disable")
def disable_user(username: str) -> None:
    """Block a user and sign them out."""
    with _accounts() as accounts:
        accounts.disable(username)
    typer.echo(f"User {username} can no longer sign in")
