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

import jwt

from afk.git import run_git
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
    """The agent's prompt, and the folder of the skills plugin if it names a skill."""

    prompt: str
    plugin: Path | None


@dataclass(frozen=True)
class AgentInputs:
    """What the agent starts with: its workspace, drop folder and task."""

    workspace: Path
    drop: Path
    task: AgentTask


# Starts the agent with the session's environment and returns its exit status.
AgentLauncher = Callable[[Mapping[str, str], AgentInputs], int]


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
    claude: Callable[[Path], Runner], env: Mapping[str, str], agent: AgentInputs
) -> int:
    """Run `claude -p` in the agent's workspace on this host, as the maintainer."""
    args = ["-p", agent.task.prompt, "--permission-mode", "auto"]
    args += ["--max-turns", str(MAX_TURNS)]
    args += ["--model", "opus", "--effort", "medium"]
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
        "AFK_AGENT_WORK_PATH": str(agent.drop),
    }
    _write_telemetry_settings(env, agent.workspace)
    try:
        output = claude(agent.workspace)(args, agent_env)
    except subprocess.TimeoutExpired:
        logger.info("The agent ran out of its %d minutes.", AGENT_TIMEOUT_MINUTES)
        return TIMED_OUT
    except subprocess.CalledProcessError as error:
        logger.info("The agent exited with %d: %s", error.returncode, error.stdout)
        return error.returncode
    logger.info("The agent exited with 0: %s", output)
    return 0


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

    exit_status: int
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
    exit_status = tools.launcher(env, AgentInputs(workspace, drop, task))
    return AgentRun(exit_status, drop)
