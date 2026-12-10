"""Start a car agent session's agent for one item, through a launcher."""

import json
import logging
import subprocess
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

import jwt

from afk.git import run_git
from afk.runner import Runner

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AgentInputs:
    """What the agent starts with: its workspace, drop folder, prompt and gh token."""

    workspace: Path
    drop: Path
    prompt: str
    read_only_gh_token: str


# Starts the agent and returns its exit status.
AgentLauncher = Callable[[AgentInputs], int]


def launch_on_host(
    claude: Callable[[Path], Runner], env: Mapping[str, str], agent: AgentInputs
) -> int:
    """Run `claude -p` in the agent's workspace on this host, as the maintainer."""
    args = ["-p", agent.prompt, "--permission-mode", "auto"]
    # The item's read-only gh token is the only token the agent holds.
    clean = {key: value for key, value in env.items() if not key.endswith("_TOKEN")}
    agent_env = {
        **clean,
        "GH_TOKEN": agent.read_only_gh_token,
        "AFK_AGENT_WORK_PATH": str(agent.drop),
    }
    try:
        output = claude(agent.workspace)(args, agent_env)
    except subprocess.CalledProcessError as error:
        logger.info("The agent exited with %d: %s", error.returncode, error.stdout)
        return error.returncode
    logger.info("The agent exited with 0: %s", output)
    return 0


@dataclass(frozen=True)
class AgentTools:
    """The programs that prepare an item's agent, and the launcher that starts it."""

    gh: Runner
    git: Runner
    launcher: AgentLauncher


@dataclass(frozen=True)
class AgentRun:
    """How the agent's run ended, and the folder that holds its hand-off."""

    exit_status: int
    drop: Path


def _app_jwt(env: Mapping[str, str]) -> str:
    """Return a JWT that signs in as the App with the car agent session's key."""
    now = int(time.time())
    # Backdated a minute against clock drift; GitHub takes at most ten minutes.
    claims = {"iat": now - 60, "exp": now + 540, "iss": env["AFK_APP_CLIENT_ID"]}
    key = Path(env["AFK_APP_KEY_FILE"]).read_text()
    return jwt.encode(claims, key, algorithm="RS256")


def mint_read_only_gh_token(gh: Runner, env: Mapping[str, str]) -> str:
    """Return a new read-only App installation token for the repository alone."""
    owner_repo = env["GH_REPO"]
    app_jwt = _app_jwt(env)
    # GitHub takes an App's JWT as a bearer token; GH_TOKEN keeps gh off any login.
    bearer = ["-H", f"Authorization: Bearer {app_jwt}"]
    app_env = {**env, "GH_TOKEN": app_jwt}
    installation_args = ["api", f"repos/{owner_repo}/installation", *bearer]
    installation = json.loads(gh(installation_args, app_env))
    # Every permission the AFK GitHub App holds, downgraded to read.
    names = ("contents", "pull_requests", "issues", "checks", "actions", "metadata")
    permissions = [arg for name in names for arg in ("-f", f"permissions[{name}]=read")]
    args = [
        "api",
        "--method",
        "POST",
        f"app/installations/{installation['id']}/access_tokens",
        *bearer,
        "-f",
        f"repositories[]={owner_repo.split('/')[1]}",
        *permissions,
    ]
    token = json.loads(gh(args, app_env))["token"]
    if not isinstance(token, str):
        msg = f"Expected a string token, got {type(token).__name__}"
        raise TypeError(msg)
    return token


def start_agent(
    tools: AgentTools, env: Mapping[str, str], branch: str, parent: Path, prompt: str
) -> AgentRun:
    """Start the agent on `branch` in a fresh clone under `parent`."""
    gh_token = mint_read_only_gh_token(tools.gh, env)
    workspace, drop = parent / "workspace", parent / "drop"
    # A full clone, not a worktree, so the DUT run's rule against worktrees holds.
    url = f"https://github.com/{env['GH_REPO']}.git"
    clone = ["clone", "--quiet", "--branch", branch, url, str(workspace)]
    run_git(tools.git, env, clone)
    drop.mkdir(parents=True)
    exit_status = tools.launcher(AgentInputs(workspace, drop, prompt, gh_token))
    return AgentRun(exit_status, drop)
