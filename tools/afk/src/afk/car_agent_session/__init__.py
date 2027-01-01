"""Work one ticket or PR that waits on the car, with one fresh agent."""

import functools
import json
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import jsonschema

from afk.car_agent import (
    AGENT_TIMEOUT_MINUTES,
    MAX_TURNS,
    TIMED_OUT,
    AgentLauncher,
    AgentRun,
    AgentTask,
    AgentTools,
    clone_at_head,
    launch_on_host,
    mint_gh_token,
    mint_read_token,
    read_plugin_folder,
    start_agent,
)
from afk.car_agent_session.pull_request import read_pull_request
from afk.car_agent_session.target import Received, SessionTarget
from afk.car_agent_session.ticket import read_ticket
from afk.effects import EditLabels, Effect
from afk.git import read_head, run_git
from afk.github import Token, run_gh
from afk.labels import Label
from afk.runner import Runner, capped_runner, runner
from afk.sandbox_receive import receive_hand_over
from afk.writer import Writer


@dataclass(frozen=True)
class AgentFailure:
    """Why an agent left nothing that the session can act on."""

    reason: str


def _agent_output(agent_run: AgentRun, schema: str) -> Mapping[str, Any] | AgentFailure:
    """Return the structured output that the agent handed over, or its failure."""
    if agent_run.exit_status == TIMED_OUT:
        minutes = AGENT_TIMEOUT_MINUTES
        return AgentFailure(
            f"The agent ran out of its {minutes} minutes and was stopped."
        )
    if agent_run.exit_status != 0:
        cause = f"from an error or at its {MAX_TURNS}-turn cap"
        status = agent_run.exit_status
        return AgentFailure(f"The agent exited with status {status}, {cause}.")
    path = agent_run.drop / "agent-output.json"
    if not path.exists():
        return AgentFailure("The agent handed over no structured output.")
    try:
        output: dict[str, Any] = json.loads(path.read_text())
        jsonschema.validate(output, json.loads(schema))
    except ValueError:
        return AgentFailure("The agent's structured output is not JSON.")
    except jsonschema.ValidationError as error:
        return AgentFailure(
            "The agent's structured output does not match its schema at "
            f"`{error.json_path}`."
        )
    return output


def _with_token(gh: Runner, env: Mapping[str, str]) -> dict[str, str]:
    """Return `env` with a new write token; a dry run's has read permissions only."""
    access = "read" if env.get("AFK_DRY_RUN") == "true" else "write"
    writes = ("contents", "pull_requests", "issues", "checks")
    permissions = {**dict.fromkeys(writes, access), "metadata": "read"}
    return {**env, Token.APP: mint_gh_token(gh, env, permissions)}


@dataclass(frozen=True)
class SessionTools:
    """The programs and the clock of a session, and the launcher of its agent."""

    gh: Runner
    git_in: Callable[[Path], Runner]
    claude: Runner
    launcher: AgentLauncher
    now: Callable[[], datetime]


def on_host(gh: Runner) -> SessionTools:
    """Return the tools that run a session on this host, with the agent on it too."""

    def git_in(cwd: Path) -> Runner:
        return runner("git", cwd)

    def claude_in(cwd: Path) -> Runner:
        return capped_runner("claude", cwd, AGENT_TIMEOUT_MINUTES * 60)

    launcher = functools.partial(
        launch_on_host, claude_in, functools.partial(mint_read_token, gh)
    )
    return SessionTools(
        gh, git_in, runner("claude"), launcher, functools.partial(datetime.now, UTC)
    )


@dataclass(frozen=True)
class _Clone:
    """The session's clone for `target`, which takes in the agent's commits."""

    git: Runner
    env: Mapping[str, str]
    target: SessionTarget


def _received(clone: _Clone) -> Received:
    """Return the commits that the session's clone took in."""
    git, env = clone.git, clone.env
    tip = read_head(git, env)
    base = clone.target.checkout.commit
    added = run_git(git, env, ["rev-list", f"{base}..{tip}"]).split()
    return Received(tip, frozenset(added))


def _push_failed(clone: _Clone) -> list[Effect]:
    """Return the writes that block a target whose fix could not be pushed."""
    target = clone.target
    base = target.checkout.commit
    remote = ["ls-remote", "origin", f"refs/heads/{target.checkout.branch}"]
    remote_head = run_git(clone.git, clone.env, remote).split("\t")[0]
    if target.checkout.source != target.checkout.branch:
        reason = f"The push of the new branch `{target.checkout.branch}` failed."
    elif not remote_head:
        branch = target.checkout.branch
        reason = f"The branch `{branch}` was deleted during the DUT run."
    elif remote_head == base:
        reason = f"The push failed with the {target.head_owner}'s head still at {base}."
    else:
        moved = f"from {base} to {remote_head}"
        reason = f"The {target.head_owner}'s head moved {moved} during the DUT run."
    return target.failed("The car agent session could not push its fix to", reason)


def _write_all(writer: Writer, effects: list[Effect]) -> None:
    for effect in effects:
        writer.write(effect)


def _publish(gh: Runner, clone: _Clone, writer: Writer, agent_run: AgentRun) -> None:
    """Take in the agent's hand-over, and make the writes that it leads to."""
    target = clone.target
    match _agent_output(agent_run, target.schema):
        case AgentFailure(reason=reason):
            summary = "The car agent session's agent failed on"
            _write_all(writer, target.failed(summary, reason))
            return
        case output:
            pass
    receive_env = {**clone.env, "AFK_AGENT_WORK_PATH": str(agent_run.drop)}
    base = target.checkout.commit
    if not receive_hand_over(clone.git, receive_env, writer, base, target.refused):
        return
    planned = target.plan(gh, clone.env, _received(clone), output)
    if planned.push is not None:
        try:
            writer.write(planned.push)
        except subprocess.CalledProcessError:
            _write_all(writer, _push_failed(clone))
            return
    _write_all(writer, planned.writes)


def _read_target(tools: SessionTools, env: Mapping[str, str]) -> SessionTarget:
    """Return the ticket or PR `AFK_NUMBER`, or exit with why it is refused."""
    number = int(env["AFK_NUMBER"])
    endpoint = f"repos/{env['GH_REPO']}/issues/{number}"
    # The issues API returns a PR too, with its `pull_request` field.
    issue = json.loads(run_gh(tools.gh, env, Token.APP, ["api", endpoint]))
    if "pull_request" in issue:
        return read_pull_request(tools.gh, env, number)
    return read_ticket(tools.gh, env, number, tools.now())


def run(tools: SessionTools, env: Mapping[str, str], writer: Writer) -> None:
    """Work the ticket or PR `AFK_NUMBER` on the car, or refuse it without a write."""
    started = _with_token(tools.gh, env)
    target = _read_target(tools, started)
    plugin = read_plugin_folder(tools.claude, env) if target.runs_skills else None
    task = AgentTask(target.prompt(sys.executable), plugin)
    release = EditLabels(number=target.labelled, remove=(Label.IN_PROGRESS,))
    # The DUT run's containers may leave files that only root can delete.
    with tempfile.TemporaryDirectory(
        prefix="car-agent-session-", ignore_cleanup_errors=True
    ) as folder:
        workdir = Path(folder)
        git = tools.git_in(workdir)
        try:
            in_progress = EditLabels(number=target.labelled, add=(Label.IN_PROGRESS,))
            writer.using(git, started).write(in_progress)
            clone_at_head(git, env, target.checkout, workdir / "clone")
            agent_tools = AgentTools(git, tools.launcher)
            agent_run = start_agent(
                agent_tools, env, target.checkout, workdir / "agent", task
            )
            # Minted after the agent, which may outlast a token's hour.
            ended_env = _with_token(tools.gh, env)
            clone = _Clone(tools.git_in(workdir / "clone"), ended_env, target)
            ended = writer.using(clone.git, ended_env)
            _publish(tools.gh, clone, ended, agent_run)
            ended.write(release)
        except BaseException:
            writer.using(git, _with_token(tools.gh, env)).write(release)
            raise
