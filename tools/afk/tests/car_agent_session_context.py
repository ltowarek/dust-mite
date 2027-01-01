"""A car agent session run on test doubles, that its test modules share."""

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from subprocess import CalledProcessError
from typing import Any

from afk.car_agent import AgentInputs
from afk.car_agent_session import SessionTools, run
from afk.effects import CreateCheckRun, Effect
from afk.runner import Runner
from afk.writer import Writer
from tests.car_key import CarKey
from tests.test_doubles import GhSpy, GitSpy, read_outputs

__test__ = False

HEAD = "1" * 40
TIP = "2" * 40
FIX = "3" * 40
REWRITTEN = "4" * 40
REPOSITORY = "ltowarek/dust-mite"
NOW = datetime(2027, 1, 2, 3, 4, 5, tzinfo=UTC)
PLUGIN_ID = "mattpocock-skills@claude-plugins-official"
INSTALLATION = ("api", f"repos/{REPOSITORY}/installation")
ACCESS_TOKENS = ("api", "--method", "POST", "app/installations/42/access_tokens")
ISSUE = ("api", f"repos/{REPOSITORY}/issues/7")
VIEW = ("pr", "view", "7")
NEEDS_CAR = "needs-car:copper"
PASS = {"suite": "car", "result": "pass", "output": ""}
FAIL = {"suite": "car", "result": "fail", "output": "boom"}


def make_dut_run(commit: str, *suites: Mapping[str, str]) -> dict[str, Any]:
    return {"commit": commit, "suites": list(suites)}


def make_check_run(
    commit: str, conclusion: str, title: str, rows: str, text: str = ""
) -> CreateCheckRun:
    return CreateCheckRun(
        name="DUT run",
        commit=commit,
        conclusion=conclusion,
        title=title,
        summary=f"| Suite | Result |\n|---|---|\n{rows}",
        text=text,
    )


def make_failed_check_run(commit: str) -> CreateCheckRun:
    text = "### car\n\n```\nboom\n```"
    return make_check_run(commit, "failure", "1 failed", "| car | fail |", text)


def as_json(effects: Sequence[Effect]) -> list[dict[str, Any]]:
    """Return `effects` as a dry run's `effects` output lists them."""
    listed = [{"type": type(effect).__name__, **asdict(effect)} for effect in effects]
    return list(json.loads(json.dumps(listed)))


@dataclass
class AgentLauncherSpy:
    """Record each prompt, and hand over the output and, if committed, a bundle."""

    output: Mapping[str, Any] | str | None
    committed: bool = False
    exit_status: int = 0
    interrupted: bool = False
    prompts: list[str] = field(default_factory=list)

    def __call__(self, _: Mapping[str, str], agent: AgentInputs) -> int:
        self.prompts.append(agent.task.prompt)
        if self.interrupted:
            raise KeyboardInterrupt
        if self.output is not None:
            text = (
                self.output if isinstance(self.output, str) else json.dumps(self.output)
            )
            (agent.drop / "agent-output.json").write_text(text)
        if self.committed:
            (agent.drop / "agent.bundle").write_bytes(b"bundle")
        return self.exit_status


@dataclass(frozen=True)
class Car:
    """What a session finds: the agent, and what `gh` and `git` answer."""

    agent: AgentLauncherSpy
    gh_reads: Mapping[tuple[str, ...], str]
    git_reads: Mapping[tuple[str, ...], str] = field(default_factory=dict)
    git_failing: tuple[str, ...] | None = None
    gh_failing: tuple[str, ...] | None = None
    dry_run: bool = True
    plugins: str = json.dumps([{"id": PLUGIN_ID, "installPath": "/plugins/matt"}])


@dataclass(frozen=True)
class Session:
    """A session's planned writes, the spies it ran with, and how it ended."""

    effects: list[dict[str, Any]]
    gh: GhSpy
    git: GitSpy
    ended: BaseException | None


def run_session(tmp_path: Path, car_key: CarKey, car: Car) -> Session:
    """Run a session on `car`; return its writes and how it ended."""
    gh = GhSpy(
        {
            INSTALLATION: '{"id": 42}',
            ACCESS_TOKENS: '{"token": "ghs_minted"}',
            **car.gh_reads,
        },
        car.gh_failing,
    )
    reads: dict[tuple[str, ...], str] = {
        ("rev-parse", "HEAD"): f"{TIP if car.agent.committed else HEAD}\n",
        ("rev-list", "--count"): "0\n",
        ("rev-list", f"{HEAD}..{TIP}"): f"{TIP}\n",
    }
    git = GitSpy({**reads, **car.git_reads}, car.git_failing)
    env = {
        "GH_REPO": REPOSITORY,
        "AFK_NUMBER": "7",
        "AFK_APP_CLIENT_ID": "Iv23client",
        "AFK_APP_KEY_FILE": str(car_key.file),
        "AFK_DRY_RUN": "true" if car.dry_run else "false",
    }
    output = tmp_path / "output"
    writer = Writer(gh, git, env, output)

    def git_in(_: Path) -> Runner:
        return git

    def claude_stub(_: Sequence[str], __: Mapping[str, str]) -> str:
        return car.plugins

    ended: BaseException | None = None
    try:
        run(SessionTools(gh, git_in, claude_stub, car.agent, lambda: NOW), env, writer)
    except (KeyboardInterrupt, SystemExit, CalledProcessError) as error:
        ended = error
    writer.report()
    effects = json.loads(read_outputs(output).get("effects", "[]"))
    return Session(effects, gh, git, ended)


def mints(session: Session) -> list[list[str]]:
    """Return the permissions that each token mint requested, sorted."""
    return [
        sorted(arg for arg in call.args if arg.startswith("permissions["))
        for call in session.gh.calls
        if tuple(call.args[: len(ACCESS_TOKENS)]) == ACCESS_TOKENS
    ]


def writes(session: Session) -> list[list[str]]:
    """Return the `gh` calls that wrote, leaving out the token mints and the reads."""
    reads = (INSTALLATION, ACCESS_TOKENS, ("api", "graphql"), ("issue", "view"))
    reads += (("pr", "view"), ("pr", "list"))
    return [
        call.args
        for call in session.gh.calls
        # A write through `gh api` names its method before its endpoint.
        if not call.args[1].startswith("repos/")
        and not any(tuple(call.args[: len(read)]) == read for read in reads)
    ]
