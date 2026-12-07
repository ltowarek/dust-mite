"""Guards how a car agent session starts its agent for one item."""

import base64
import json
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from afk.car_agent import AgentLaunch, AgentRun, AgentTools, host_launcher, start_agent
from afk.runner import Runner
from tests.test_doubles import GhSpy, GitCall, GitSpy

MINTED = "ghs_ro"
HOST_ENV = {"HOME": "/home/maintainer", "PATH": "/usr/bin"}
ENV = {
    "GH_REPO": "ltowarek/dust-mite",
    "GH_TOKEN": "gho_maintainer",
    "AFK_APP_CLIENT_ID": "Iv23client",
    "AFK_APP_KEY_FILE": "/keys/afk-car.pem",
}
INSTALLATION = ("api", "repos/ltowarek/dust-mite/installation")
ACCESS_TOKENS = ("api", "--method", "POST", "app/installations/42/access_tokens")
GH_ANSWERS = {INSTALLATION: '{"id": 42}', ACCESS_TOKENS: json.dumps({"token": MINTED})}
# The hex signature that the openssl spy prints, and its base64url form.
SIGNATURE_HEX, SIGNATURE = "ab01", "qwE"
EXIT_STATUS = 3


@dataclass(frozen=True)
class ClaudeCall:
    """One `claude` call's arguments, the folder it ran in, and its environment."""

    args: list[str]
    cwd: Path
    env: dict[str, str]


class ClaudeSpy:
    """Record every `claude` call, and end each with `exit_status`."""

    def __init__(self, exit_status: int = 0) -> None:
        self._exit_status = exit_status
        self.calls: list[ClaudeCall] = []

    def __call__(self, cwd: Path) -> Runner:
        def run(args: Sequence[str], env: Mapping[str, str]) -> str:
            self.calls.append(ClaudeCall(list(args), cwd, dict(env)))
            if self._exit_status != 0:
                raise subprocess.CalledProcessError(self._exit_status, args)
            return ""

        return run


@dataclass(frozen=True)
class OpensslCall:
    """One `openssl` call's arguments, and the content of the file it signs."""

    args: list[str]
    data: str


class OpensslSpy:
    """Record every `openssl` call, and print SIGNATURE_HEX as its signature."""

    def __init__(self) -> None:
        self.calls: list[OpensslCall] = []

    def __call__(self, args: Sequence[str], _env: Mapping[str, str]) -> str:
        self.calls.append(OpensslCall(list(args), Path(args[-1]).read_text()))
        return f"{SIGNATURE_HEX} *{args[-1]}"


class LauncherSpy:
    """Record each launch with the `git` calls made and the drop folder before it."""

    def __init__(self, git: GitSpy, exit_status: int = 0) -> None:
        self._git = git
        self._exit_status = exit_status
        self.launches: list[AgentLaunch] = []
        self.git_calls_before: list[GitCall] = []
        self.drop_existed: bool = False

    def __call__(self, agent: AgentLaunch) -> int:
        self.launches.append(agent)
        self.git_calls_before = list(self._git.calls)
        self.drop_existed = agent.drop.is_dir()
        return self._exit_status


@dataclass(frozen=True)
class Started:
    run: AgentRun
    gh: GhSpy
    openssl: OpensslSpy
    launcher: LauncherSpy


def start(tmp_path: Path, exit_status: int = 0) -> Started:
    gh, git, openssl = GhSpy(GH_ANSWERS), GitSpy(), OpensslSpy()
    launcher = LauncherSpy(git, exit_status)
    tools = AgentTools(gh, git, openssl, launcher)
    run = start_agent(tools, ENV, "afk/issue-7", tmp_path, "Run the DUT run.")
    return Started(run, gh, openssl, launcher)


def jwt_parts(started: Started) -> list[str]:
    return started.gh.calls[0].token.split(".")


def decode(part: str) -> dict[str, Any]:
    claims: dict[str, Any] = json.loads(base64.urlsafe_b64decode(part + "=="))
    return claims


class TestStartAgent:
    def test_launches_the_agent_with_the_token_minted_for_the_item(
        self, tmp_path: Path
    ) -> None:
        started = start(tmp_path)

        workspace, drop = tmp_path / "workspace", tmp_path / "drop"
        assert started.launcher.launches == [
            AgentLaunch(workspace, drop, "Run the DUT run.", MINTED)
        ]

    def test_reports_the_agent_s_exit_status_and_its_drop_folder(
        self, tmp_path: Path
    ) -> None:
        started = start(tmp_path, exit_status=EXIT_STATUS)

        assert started.run == AgentRun(EXIT_STATUS, tmp_path / "drop")

    def test_signs_the_jwt_with_the_car_key(self, tmp_path: Path) -> None:
        started = start(tmp_path)

        header, payload, _ = jwt_parts(started)
        [sign] = started.openssl.calls
        assert (sign.args[:-1], sign.data) == (
            ["dgst", "-sha256", "-sign", "/keys/afk-car.pem", "-hex", "-r"],
            f"{header}.{payload}",
        )

    def test_the_jwt_carries_openssl_s_signature(self, tmp_path: Path) -> None:
        started = start(tmp_path)

        assert jwt_parts(started)[2] == SIGNATURE

    def test_the_jwt_is_rs256(self, tmp_path: Path) -> None:
        started = start(tmp_path)

        assert decode(jwt_parts(started)[0]) == {"alg": "RS256", "typ": "JWT"}

    def test_the_jwt_names_the_app_for_ten_minutes(self, tmp_path: Path) -> None:
        started = start(tmp_path)

        claims = decode(jwt_parts(started)[1])
        issued = claims["iat"]
        assert claims == {"iat": issued, "exp": issued + 600, "iss": "Iv23client"}

    def test_asks_as_the_app_for_a_read_only_token_for_the_repository_alone(
        self, tmp_path: Path
    ) -> None:
        started = start(tmp_path)

        jwt = started.gh.calls[0].token
        bearer = ["-H", f"Authorization: Bearer {jwt}"]
        assert [(call.args, call.token) for call in started.gh.calls] == [
            ([*INSTALLATION, *bearer], jwt),
            (
                [
                    *ACCESS_TOKENS,
                    *bearer,
                    "-f",
                    "repositories[]=dust-mite",
                    "-f",
                    "permissions[contents]=read",
                    "-f",
                    "permissions[pull_requests]=read",
                    "-f",
                    "permissions[issues]=read",
                    "-f",
                    "permissions[checks]=read",
                    "-f",
                    "permissions[actions]=read",
                    "-f",
                    "permissions[metadata]=read",
                ],
                jwt,
            ),
        ]

    def test_clones_the_item_s_branch_in_full_before_the_agent_starts(
        self, tmp_path: Path
    ) -> None:
        started = start(tmp_path)

        clone = [
            "clone",
            "--quiet",
            "--branch",
            "afk/issue-7",
            "https://github.com/ltowarek/dust-mite.git",
            str(tmp_path / "workspace"),
        ]
        assert started.launcher.git_calls_before == [GitCall(clone, {})]

    def test_makes_the_drop_folder_before_the_agent_starts(
        self, tmp_path: Path
    ) -> None:
        started = start(tmp_path)

        assert started.launcher.drop_existed


def launch_on_host(
    tmp_path: Path, host_env: Mapping[str, str], claude: ClaudeSpy
) -> int:
    launch = host_launcher(host_env, claude)
    agent = AgentLaunch(tmp_path / "workspace", tmp_path / "drop", "Run.", MINTED)
    return launch(agent)


class TestHostLauncher:
    def test_runs_claude_on_the_prompt_in_auto_mode_in_the_workspace(
        self, tmp_path: Path
    ) -> None:
        claude = ClaudeSpy()

        launch_on_host(tmp_path, HOST_ENV, claude)

        agent_env = {
            **HOST_ENV,
            "GH_TOKEN": MINTED,
            "AFK_AGENT_WORK_PATH": str(tmp_path / "drop"),
        }
        assert claude.calls == [
            ClaudeCall(
                ["-p", "Run.", "--permission-mode", "auto"],
                tmp_path / "workspace",
                agent_env,
            )
        ]

    def test_gives_the_agent_no_token_but_the_item_s(self, tmp_path: Path) -> None:
        claude = ClaudeSpy()
        host_env = {**HOST_ENV, "GH_TOKEN": "gho_me", "AFK_APP_TOKEN": "ghs_rw"}

        launch_on_host(tmp_path, host_env, claude)

        [call] = claude.calls
        tokens = {key: value for key, value in call.env.items() if "TOKEN" in key}
        assert tokens == {"GH_TOKEN": MINTED}

    def test_returns_the_agent_s_exit_status(self, tmp_path: Path) -> None:
        claude = ClaudeSpy(exit_status=EXIT_STATUS)

        status = launch_on_host(tmp_path, HOST_ENV, claude)

        assert status == EXIT_STATUS
