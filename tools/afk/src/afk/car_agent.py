"""Start a car agent session's agent for one item, through a launcher."""

import base64
import json
import logging
import subprocess
import tempfile
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from afk.git import run_git
from afk.runner import Runner, runner

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AgentLaunch:
    """What the agent starts with: its workspace, drop folder, prompt and token."""

    workspace: Path
    drop: Path
    prompt: str
    token: str


# Starts the agent and returns its exit status.
Launcher = Callable[[AgentLaunch], int]


def host_launcher(
    env: Mapping[str, str],
    claude: Callable[[Path], Runner] = lambda cwd: runner("claude", cwd),
) -> Launcher:
    """Return a launcher that runs `claude -p` on this host, as the maintainer."""

    def launch(agent: AgentLaunch) -> int:
        args = ["-p", agent.prompt, "--permission-mode", "auto"]
        # The item's read-only token is the only token the agent holds.
        clean = {key: value for key, value in env.items() if not key.endswith("_TOKEN")}
        agent_env = {
            **clean,
            "GH_TOKEN": agent.token,
            "AFK_AGENT_WORK_PATH": str(agent.drop),
        }
        try:
            output = claude(agent.workspace)(args, agent_env)
        except subprocess.CalledProcessError as error:
            logger.info("The agent exited with %d: %s", error.returncode, error.stdout)
            return error.returncode
        logger.info("The agent exited with 0: %s", output)
        return 0

    return launch


@dataclass(frozen=True)
class AgentTools:
    """The programs that prepare an item's agent, and the launcher that starts it."""

    gh: Runner
    git: Runner
    openssl: Runner
    launcher: Launcher


@dataclass(frozen=True)
class AgentRun:
    """How the agent's run ended, and the folder that holds its hand-off."""

    exit_status: int
    drop: Path


def _base64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _encode(claims: Mapping[str, object]) -> str:
    return _base64url(json.dumps(claims, separators=(",", ":")).encode())


def _app_jwt(openssl: Runner, env: Mapping[str, str]) -> str:
    """Return a JWT that signs in as the App with the car agent session's key."""
    now = int(time.time())
    # Backdated a minute against clock drift; GitHub takes at most ten minutes.
    claims = {"iat": now - 60, "exp": now + 540, "iss": env["AFK_APP_CLIENT_ID"]}
    signing_input = f"{_encode({'alg': 'RS256', 'typ': 'JWT'})}.{_encode(claims)}"
    with tempfile.TemporaryDirectory() as folder:
        data = Path(folder) / "jwt"
        data.write_text(signing_input)
        key = env["AFK_APP_KEY_FILE"]
        # -hex -r prints the signature in hex, then the file name.
        args = ["dgst", "-sha256", "-sign", key, "-hex", "-r", str(data)]
        signature = bytes.fromhex(openssl(args, env).split()[0])
    return f"{signing_input}.{_base64url(signature)}"


def mint_read_only_token(gh: Runner, openssl: Runner, env: Mapping[str, str]) -> str:
    """Return a new read-only App installation token for the repository alone."""
    owner_repo = env["GH_REPO"]
    jwt = _app_jwt(openssl, env)
    # GitHub takes an App's JWT as a bearer token; GH_TOKEN keeps gh off any login.
    bearer = ["-H", f"Authorization: Bearer {jwt}"]
    app_env = {**env, "GH_TOKEN": jwt}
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
    token: str = json.loads(gh(args, app_env))["token"]
    return token


def start_agent(
    tools: AgentTools, env: Mapping[str, str], branch: str, parent: Path, prompt: str
) -> AgentRun:
    """Start the agent on `branch` in a fresh clone under `parent`."""
    token = mint_read_only_token(tools.gh, tools.openssl, env)
    workspace, drop = parent / "workspace", parent / "drop"
    # A full clone, not a worktree, so the DUT run's rule against worktrees holds.
    url = f"https://github.com/{env['GH_REPO']}.git"
    clone = ["clone", "--quiet", "--branch", branch, url, str(workspace)]
    run_git(tools.git, env, clone)
    drop.mkdir(parents=True)
    exit_status = tools.launcher(AgentLaunch(workspace, drop, prompt, token))
    return AgentRun(exit_status, drop)
