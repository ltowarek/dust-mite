"""Start a car agent session's agent through a launcher, and mint the App's tokens."""

import json
import logging
import shlex
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import jwt

from afk.agent import agent_error
from afk.git import run_git
from afk.hand_over import write_work
from afk.runner import Runner

logger = logging.getLogger(__name__)

# The exit status of an agent stopped at its time cap, as timeout(1) reports one.
TIMED_OUT = 124
AGENT_TIMEOUT_MINUTES = 180
MAX_TURNS = 200
_PLUGIN = "mattpocock-skills@claude-plugins-official"


@dataclass(frozen=True)
class Checkout:
    """The `branch` that an agent commits to, and the `source` and commit it starts at.

    `source` differs from `branch` only when GitHub does not hold `branch` yet.
    """

    source: str
    commit: str
    branch: str


@dataclass(frozen=True)
class AgentTask:
    """The agent's prompt and output schema, and any skills plugin's folder."""

    prompt: str
    schema: str
    plugin: Path | None


@dataclass(frozen=True)
class AgentInputs:
    """What the agent starts with: its workspace, drop folder and task."""

    workspace: Path
    drop: Path
    task: AgentTask


@dataclass(frozen=True)
class AgentExit:
    """The agent's exit status, and the error that it reports, if any."""

    status: int
    error: str = ""


# Starts the agent with the session's environment, and hands over its work.
AgentLauncher = Callable[[Mapping[str, str], AgentInputs], AgentExit]


def _read_messages(stdout: str | None) -> list[dict[str, Any]]:
    """Return the messages that `claude` printed, of which the result is the last."""
    try:
        printed = json.loads(stdout or "")
    except ValueError:
        return []
    # A maintainer whose Claude Code is verbose gets every message, not the result.
    return printed if isinstance(printed, list) else [printed]


def _write_telemetry_settings(env: Mapping[str, str], workspace: Path) -> None:
    """Write the `OTEL_*` variables to the workspace's `.env`, which Compose reads.

    Claude Code passes no `OTEL_*` variable on to the commands that it runs, so the
    headless stack of the agent's DUT run would export no telemetry.
    """
    settings = {key: value for key, value in env.items() if key.startswith("OTEL_")}
    lines = [f"{key}={value}\n" for key, value in settings.items()]
    (workspace / ".env").write_text("".join(lines))


def _write_gh_wrapper(folder: Path, host_path: str) -> None:
    """Write a `gh` that runs the host's `gh` with a new read-only token."""
    folder.mkdir()
    # Without -P, a module in the agent's folder replaces a standard one of its name.
    wrapper = folder / "gh"
    wrapper.write_text(
        "#!/bin/sh\n"
        f"export PATH={shlex.quote(host_path)}\n"
        f"GH_TOKEN=$({shlex.quote(sys.executable)} -P -m afk.read_token) || exit 1\n"
        "export GH_TOKEN\n"
        'exec gh "$@"\n'
    )
    wrapper.chmod(0o755)


def launch_on_host(
    claude: Callable[[Path], Runner],
    git: Callable[[Path], Runner],
    env: Mapping[str, str],
    agent: AgentInputs,
) -> AgentExit:
    """Run `claude -p` in the workspace as the maintainer, and hand over its work."""
    args = ["-p", agent.task.prompt, "--permission-mode", "auto"]
    args += ["--max-turns", str(MAX_TURNS)]
    args += ["--model", "opus", "--effort", "medium"]
    args += ["--output-format", "json", "--json-schema", agent.task.schema]
    if agent.task.plugin is not None:
        args += ["--plugin-dir", str(agent.task.plugin)]
    gh_config = agent.workspace.parent / "gh-config"
    gh_config.mkdir(exist_ok=True)
    wrapper_folder = agent.workspace.parent / "bin"
    _write_gh_wrapper(wrapper_folder, env["PATH"])
    clean = {key: value for key, value in env.items() if not key.endswith("_TOKEN")}
    agent_env = {
        **clean,
        "PATH": f"{wrapper_folder}:{env['PATH']}",
        "GH_CONFIG_DIR": str(gh_config),
        "GH_TOKEN": "none",
    }
    _write_telemetry_settings(env, agent.workspace)
    try:
        stdout = claude(agent.workspace)(args, agent_env)
    except subprocess.TimeoutExpired:
        logger.info("The agent ran out of its %d minutes.", AGENT_TIMEOUT_MINUTES)
        return AgentExit(TIMED_OUT)
    except subprocess.CalledProcessError as error:
        logger.info("The agent exited with %d: %s", error.returncode, error.stdout)
        return AgentExit(error.returncode, agent_error(_read_messages(error.stdout)))
    logger.info("The agent exited with 0: %s", stdout)
    messages = _read_messages(stdout)
    output = messages[-1].get("structured_output") if messages else None
    text = "" if output is None else json.dumps(output)
    write_work(git(agent.workspace), agent_env, agent.drop, text)
    return AgentExit(0)


def read_plugin_folder(claude: Runner, env: Mapping[str, str]) -> Path:
    """Return the folder of the installed skills plugin, or exit without one."""
    plugins = json.loads(claude(["plugin", "list", "--json"], env))
    for plugin in plugins:
        if plugin["id"] == _PLUGIN:
            return Path(plugin["installPath"])
    msg = (
        f"Refused to run: the plugin {_PLUGIN} is not installed. "
        "Install it as CONTRIBUTING.md says."
    )
    raise SystemExit(msg)


@dataclass(frozen=True)
class AgentTools:
    """The `git` that clones the agent's workspace, and the launcher that starts it."""

    git: Runner
    launcher: AgentLauncher


@dataclass(frozen=True)
class AgentRun:
    """How the agent's run ended, and the folder that holds its hand-over."""

    exit: AgentExit
    drop: Path


def _app_jwt(env: Mapping[str, str]) -> str:
    """Return a JWT that signs in as the App with the car agent session's key."""
    now = int(time.time())
    # Backdated a minute against clock drift; GitHub takes at most ten minutes.
    claims = {"iat": now - 60, "exp": now + 540, "iss": env["AFK_APP_CLIENT_ID"]}
    key = Path(env["AFK_APP_KEY_FILE"]).read_text()
    return jwt.encode(claims, key, algorithm="RS256")


def mint_gh_token(
    gh: Runner, env: Mapping[str, str], permissions: Mapping[str, str]
) -> str:
    """Return a new App installation token for the repository alone."""
    owner_repo = env["GH_REPO"]
    app_jwt = _app_jwt(env)
    # GitHub takes an App's JWT as a bearer token; GH_TOKEN keeps gh off any login.
    bearer = ["-H", f"Authorization: Bearer {app_jwt}"]
    app_env = {**env, "GH_TOKEN": app_jwt}
    installation_args = ["api", f"repos/{owner_repo}/installation", *bearer]
    installation = json.loads(gh(installation_args, app_env))
    fields = [
        arg
        for name, access in permissions.items()
        for arg in ("-f", f"permissions[{name}]={access}")
    ]
    args = [
        "api",
        "--method",
        "POST",
        f"app/installations/{installation['id']}/access_tokens",
        *bearer,
        "-f",
        f"repositories[]={owner_repo.split('/')[1]}",
        *fields,
    ]
    token = json.loads(gh(args, app_env))["token"]
    if not isinstance(token, str):
        msg = f"Expected a string token, got {type(token).__name__}"
        raise TypeError(msg)
    return token


def mint_read_token(gh: Runner, env: Mapping[str, str]) -> str:
    """Return a new token that reads what an AFK run's agent can read."""
    reads = ("contents", "issues", "pull_requests", "metadata")
    return mint_gh_token(gh, env, dict.fromkeys(reads, "read"))


def clone_at_head(
    git: Runner, env: Mapping[str, str], checkout: Checkout, folder: Path
) -> None:
    """Clone `checkout` in full into `folder`, at the commit that the session read."""
    url = f"https://github.com/{env['GH_REPO']}.git"
    clone = ["clone", "--quiet", "--branch", checkout.source, url, str(folder)]
    run_git(git, env, clone)
    # The branch may have moved, even off this commit, since the session read it.
    in_folder = ["-C", str(folder)]
    run_git(git, env, [*in_folder, "fetch", "--quiet", "origin", checkout.commit])
    run_git(git, env, [*in_folder, "reset", "--quiet", "--hard", checkout.commit])
    if checkout.branch != checkout.source:
        switch = ["switch", "--quiet", "--create", checkout.branch]
        run_git(git, env, [*in_folder, *switch])


def start_agent(
    tools: AgentTools,
    env: Mapping[str, str],
    checkout: Checkout,
    parent: Path,
    task: AgentTask,
) -> AgentRun:
    """Start the agent on `checkout` in a fresh clone under `parent`."""
    workspace, drop = parent / "workspace", parent / "drop"
    # A full clone, not a worktree, so the DUT run's rule against worktrees holds.
    clone_at_head(tools.git, env, checkout, workspace)
    drop.mkdir(parents=True)
    return AgentRun(tools.launcher(env, AgentInputs(workspace, drop, task)), drop)
