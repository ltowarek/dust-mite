"""Guards how a car agent session starts its agent for one item."""

import json
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import jwt

from afk.car_agent import (
    AgentInputs,
    AgentRun,
    AgentTools,
    launch_on_host,
    start_agent,
)
from afk.github import PullRequest
from afk.runner import Runner
from tests.car_key import CarKey
from tests.test_doubles import GhSpy, GitCall, GitSpy

MINTED = "ghs_ro"
HOST_ENV = {"HOME": "/home/maintainer", "PATH": "/usr/bin"}
ENV = {
    "GH_REPO": "ltowarek/dust-mite",
    "GH_TOKEN": "gho_maintainer",
    "AFK_APP_CLIENT_ID": "Iv23client",
}
INSTALLATION = ("api", "repos/ltowarek/dust-mite/installation")
ACCESS_TOKENS = ("api", "--method", "POST", "app/installations/42/access_tokens")
GH_ANSWERS = {INSTALLATION: '{"id": 42}', ACCESS_TOKENS: json.dumps({"token": MINTED})}
EXIT_STATUS = 3
# timeout(1)'s exit status for a command that ran out of time.
TIMED_OUT = 124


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


class LauncherSpy:
    """Record each launch with the `git` calls made and the drop folder before it."""

    def __init__(self, git: GitSpy, exit_status: int = 0) -> None:
        self._git = git
        self._exit_status = exit_status
        self.launches: list[AgentInputs] = []
        self.git_calls_before: list[GitCall] = []
        self.drop_existed: bool = False

    def __call__(self, agent: AgentInputs) -> int:
        self.launches.append(agent)
        self.git_calls_before = list(self._git.calls)
        self.drop_existed = agent.drop.is_dir()
        return self._exit_status


@dataclass(frozen=True)
class Started:
    run: AgentRun
    gh: GhSpy
    launcher: LauncherSpy


def start(tmp_path: Path, car_key: CarKey, exit_status: int = 0) -> Started:
    gh, git = GhSpy(GH_ANSWERS), GitSpy()
    launcher = LauncherSpy(git, exit_status)
    env = {**ENV, "AFK_APP_KEY_FILE": str(car_key.file)}
    run = start_agent(
        AgentTools(gh, git, launcher),
        env,
        PullRequest(7, "afk/issue-7", "head111"),
        tmp_path,
        "Run the DUT run.",
    )
    return Started(run, gh, launcher)


def app_jwt(started: Started) -> str:
    return started.gh.calls[0].token


class TestStartAgent:
    def test_launches_the_agent_with_the_token_minted_for_the_item(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        started = start(tmp_path, car_key)

        workspace, drop = tmp_path / "workspace", tmp_path / "drop"
        assert started.launcher.launches == [
            AgentInputs(workspace, drop, "Run the DUT run.", MINTED)
        ]

    def test_reports_the_agent_s_exit_status_and_its_drop_folder(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        started = start(tmp_path, car_key, exit_status=EXIT_STATUS)

        assert started.run == AgentRun(EXIT_STATUS, tmp_path / "drop")

    def test_signs_in_as_the_app_for_ten_minutes_with_the_car_key(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        started = start(tmp_path, car_key)

        # Decoding with the key's public half verifies the RS256 signature.
        claims: dict[str, Any] = jwt.decode(
            app_jwt(started), car_key.public, algorithms=["RS256"]
        )
        issued = claims["iat"]
        assert claims == {"iat": issued, "exp": issued + 600, "iss": "Iv23client"}

    def test_asks_as_the_app_for_a_read_only_token_for_the_repository_alone(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        started = start(tmp_path, car_key)

        token = app_jwt(started)
        bearer = ["-H", f"Authorization: Bearer {token}"]
        assert [(call.args, call.token) for call in started.gh.calls] == [
            ([*INSTALLATION, *bearer], token),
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
                token,
            ),
        ]

    def test_clones_the_item_s_branch_in_full_at_its_commit_before_the_agent_starts(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        started = start(tmp_path, car_key)

        clone = [
            "clone",
            "--quiet",
            "--branch",
            "afk/issue-7",
            "https://github.com/ltowarek/dust-mite.git",
            str(tmp_path / "workspace"),
        ]
        workspace = str(tmp_path / "workspace")
        reset = ["-C", workspace, "reset", "--quiet", "--hard", "head111"]
        assert started.launcher.git_calls_before == [
            GitCall(clone, {}),
            GitCall(reset, {}),
        ]

    def test_makes_the_drop_folder_before_the_agent_starts(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        started = start(tmp_path, car_key)

        assert started.launcher.drop_existed


def launch(tmp_path: Path, host_env: Mapping[str, str], claude: ClaudeSpy) -> int:
    agent = AgentInputs(tmp_path / "workspace", tmp_path / "drop", "Run.", MINTED)
    return launch_on_host(claude, host_env, agent)


class TestLaunchOnHost:
    def test_runs_claude_on_the_prompt_in_auto_mode_capped_in_the_workspace(
        self, tmp_path: Path
    ) -> None:
        claude = ClaudeSpy()

        launch(tmp_path, HOST_ENV, claude)

        agent_env = {
            **HOST_ENV,
            "GH_TOKEN": MINTED,
            "AFK_AGENT_WORK_PATH": str(tmp_path / "drop"),
        }
        assert claude.calls == [
            ClaudeCall(
                ["-p", "Run.", "--permission-mode", "auto", "--max-turns", "200"],
                tmp_path / "workspace",
                agent_env,
            )
        ]

    def test_gives_the_agent_no_token_but_the_item_s(self, tmp_path: Path) -> None:
        claude = ClaudeSpy()
        host_env = {**HOST_ENV, "GH_TOKEN": "gho_me", "AFK_APP_TOKEN": "ghs_rw"}

        launch(tmp_path, host_env, claude)

        [call] = claude.calls
        tokens = {key: value for key, value in call.env.items() if "TOKEN" in key}
        assert tokens == {"GH_TOKEN": MINTED}

    def test_returns_the_agent_s_exit_status(self, tmp_path: Path) -> None:
        claude = ClaudeSpy(exit_status=EXIT_STATUS)

        status = launch(tmp_path, HOST_ENV, claude)

        assert status == EXIT_STATUS

    def test_returns_timeout_s_status_when_the_agent_runs_out_of_time(
        self, tmp_path: Path
    ) -> None:
        def out_of_time(_: Path) -> Runner:
            def run(args: Sequence[str], _: Mapping[str, str]) -> str:
                raise subprocess.TimeoutExpired(["claude", *args], 180 * 60)

            return run

        agent = AgentInputs(tmp_path / "workspace", tmp_path / "drop", "Run.", MINTED)

        assert launch_on_host(out_of_time, HOST_ENV, agent) == TIMED_OUT
