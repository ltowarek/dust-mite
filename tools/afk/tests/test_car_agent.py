"""Guards how a car agent session starts its agent for one target."""

import json
import re
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import jwt
import pytest

from afk.car_agent import (
    AgentExit,
    AgentInputs,
    AgentRun,
    AgentTask,
    AgentTools,
    Checkout,
    launch_on_host,
    mint_gh_token,
    mint_read_token,
    read_plugin_folder,
    start_agent,
)
from afk.runner import Runner, runner
from tests.app_token import (
    ACCESS_TOKENS,
    INSTALLATION,
    MINTED,
    TOKEN_ANSWERS,
    make_app_env,
)
from tests.car_key import CarKey
from tests.git_repository import Repository, make_origin
from tests.test_doubles import GhSpy, GitCall, GitSpy

HOST_ENV = {"HOME": "/home/maintainer", "PATH": "/usr/bin"}
ENV = {
    "GH_REPO": "ltowarek/dust-mite",
    "GH_TOKEN": "gho_maintainer",
}
EXIT_STATUS = 3
TIMED_OUT = 124
PLUGIN = Path("/plugins/mattpocock-skills/1.3.1")
SCHEMA = '{"type": "object"}'
TASK = AgentTask("Run.", SCHEMA, PLUGIN)
OUTPUT = {"outcome": {"passed": {}}}
RESULT = json.dumps({"type": "result", "structured_output": OUTPUT})
CHECKOUT = Checkout("afk/issue-7", "head111", "afk/issue-7")


@dataclass(frozen=True)
class ClaudeCall:
    """One `claude` call's arguments, the folder it ran in, and its environment."""

    args: list[str]
    cwd: Path
    env: dict[str, str]


class ClaudeSpy:
    """Record every `claude` call, and end each with `stdout` and `exit_status`."""

    def __init__(self, stdout: str = RESULT, exit_status: int = 0) -> None:
        self._stdout = stdout
        self._exit_status = exit_status
        self.calls: list[ClaudeCall] = []

    def __call__(self, cwd: Path) -> Runner:
        def run(args: Sequence[str], env: Mapping[str, str]) -> str:
            self.calls.append(ClaudeCall(list(args), cwd, dict(env)))
            if self._exit_status != 0:
                raise subprocess.CalledProcessError(
                    self._exit_status, args, self._stdout
                )
            return self._stdout

        return run


class LauncherSpy:
    """Record each launch with the `git` calls made and the drop folder before it."""

    def __init__(self, git: GitSpy, exit_status: int = 0) -> None:
        self._git = git
        self._exit_status = exit_status
        self.launches: list[AgentInputs] = []
        self.git_calls_before: list[GitCall] = []
        self.drop_existed: bool = False

    def __call__(self, _: Mapping[str, str], agent: AgentInputs) -> AgentExit:
        self.launches.append(agent)
        self.git_calls_before = list(self._git.calls)
        self.drop_existed = agent.drop.is_dir()
        return AgentExit(self._exit_status)


@dataclass(frozen=True)
class Started:
    run: AgentRun
    launcher: LauncherSpy


def start(
    tmp_path: Path, exit_status: int = 0, checkout: Checkout = CHECKOUT
) -> Started:
    git = GitSpy()
    launcher = LauncherSpy(git, exit_status)
    run = start_agent(
        AgentTools(git, launcher),
        ENV,
        checkout,
        tmp_path,
        TASK,
    )
    return Started(run, launcher)


class TestMintGhToken:
    def test_signs_in_as_the_app_for_ten_minutes_with_the_car_key(
        self, car_key: CarKey
    ) -> None:
        gh = GhSpy(TOKEN_ANSWERS)

        mint_gh_token(gh, {**ENV, **make_app_env(car_key)}, {})

        # Decoding with the key's public half verifies the RS256 signature.
        claims: dict[str, Any] = jwt.decode(
            gh.calls[0].token, car_key.public, algorithms=["RS256"]
        )
        issued = claims["iat"]
        assert claims == {"iat": issued, "exp": issued + 600, "iss": "Iv23client"}

    def test_asks_as_the_app_for_a_token_for_the_repository_alone(
        self, car_key: CarKey
    ) -> None:
        gh = GhSpy(TOKEN_ANSWERS)
        env = {**ENV, **make_app_env(car_key)}

        minted = mint_gh_token(gh, env, {"checks": "write", "metadata": "read"})

        token = gh.calls[0].token
        bearer = ["-H", f"Authorization: Bearer {token}"]
        assert (minted, [(call.args, call.token) for call in gh.calls]) == (
            MINTED,
            [
                ([*INSTALLATION, *bearer], token),
                (
                    [
                        *ACCESS_TOKENS,
                        *bearer,
                        "-f",
                        "repositories[]=dust-mite",
                        "-f",
                        "permissions[checks]=write",
                        "-f",
                        "permissions[metadata]=read",
                    ],
                    token,
                ),
            ],
        )


class TestMintReadToken:
    def test_asks_for_read_permissions_alone(self, car_key: CarKey) -> None:
        gh = GhSpy(TOKEN_ANSWERS)

        mint_read_token(gh, {**ENV, **make_app_env(car_key)})

        permissions = [arg for arg in gh.calls[-1].args if "permissions[" in arg]
        assert permissions == [
            "permissions[contents]=read",
            "permissions[issues]=read",
            "permissions[pull_requests]=read",
            "permissions[metadata]=read",
        ]


class TestStartAgent:
    def test_launches_the_agent_in_its_workspace_with_its_prompt(
        self, tmp_path: Path
    ) -> None:
        started = start(tmp_path)

        workspace, drop = tmp_path / "workspace", tmp_path / "drop"
        assert started.launcher.launches == [AgentInputs(workspace, drop, TASK)]

    def test_reports_the_agent_s_exit_status_and_its_drop_folder(
        self, tmp_path: Path
    ) -> None:
        started = start(tmp_path, exit_status=EXIT_STATUS)

        assert started.run == AgentRun(AgentExit(EXIT_STATUS), tmp_path / "drop")

    def test_clones_the_pr_s_branch_in_full_at_its_commit_before_the_agent_starts(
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
        workspace = str(tmp_path / "workspace")
        fetch = ["-C", workspace, "fetch", "--quiet", "origin", "head111"]
        reset = ["-C", workspace, "reset", "--quiet", "--hard", "head111"]
        assert started.launcher.git_calls_before == [
            GitCall(clone, {}),
            GitCall(fetch, {}),
            GitCall(reset, {}),
        ]

    def test_starts_a_branch_that_github_lacks_from_the_cloned_one(
        self, tmp_path: Path
    ) -> None:
        started = start(
            tmp_path, checkout=Checkout("main", "head111", "car-agent/issue-7")
        )

        workspace = str(tmp_path / "workspace")
        assert started.launcher.git_calls_before[-1] == GitCall(
            ["-C", workspace, "switch", "--quiet", "--create", "car-agent/issue-7"], {}
        )

    def test_makes_the_drop_folder_before_the_agent_starts(
        self, tmp_path: Path
    ) -> None:
        started = start(tmp_path)

        assert started.launcher.drop_existed


def launch(
    tmp_path: Path,
    claude: Callable[[Path], Runner],
    task: AgentTask = TASK,
    host_env: Mapping[str, str] = HOST_ENV,
) -> AgentExit:
    """Launch the agent in an empty workspace, with the maintainer's tokens set."""
    tokens = {"GH_TOKEN": "gho_me", "AFK_APP_TOKEN": "ghs_rw"}
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    agent = AgentInputs(workspace, tmp_path / "drop", task)
    return launch_on_host(claude, git_stub, {**host_env, **tokens}, agent)


def git_stub(_: Path) -> Runner:
    return GitSpy({("rev-list", "--count"): "0\n"})


def launch_in_repository(
    workspace: Repository, tmp_path: Path, claude: ClaudeSpy
) -> Path:
    """Launch the agent in `workspace` with real `git`, and return its drop folder."""
    drop = tmp_path / "drop"
    # As a session runs it: the folder, not a git variable, selects the repository.
    env = {
        key: value
        for key, value in workspace.env.items()
        if key not in ("GIT_DIR", "GIT_WORK_TREE")
    }

    def git_in(cwd: Path) -> Runner:
        return runner("git", cwd)

    launch_on_host(claude, git_in, env, AgentInputs(workspace.path, drop, TASK))
    return drop


ARGS = ["-p", "Run.", "--permission-mode", "auto", "--max-turns", "200"]
ARGS += ["--model", "opus", "--effort", "medium"]
ARGS += ["--output-format", "json", "--json-schema", SCHEMA]


class TestLaunchOnHost:
    @pytest.mark.parametrize(
        ("task", "args"),
        [
            pytest.param(
                TASK, [*ARGS, "--plugin-dir", str(PLUGIN)], id="with its plugin"
            ),
            pytest.param(
                AgentTask("Run.", SCHEMA, None),
                ARGS,
                id="without a plugin it needs not",
            ),
        ],
    )
    def test_runs_claude_capped_in_the_workspace(
        self, tmp_path: Path, task: AgentTask, args: list[str]
    ) -> None:
        claude = ClaudeSpy()

        launch(tmp_path, claude, task)

        [call] = claude.calls
        assert (call.args, call.cwd) == (args, tmp_path / "workspace")

    def test_gives_the_agent_no_token_and_an_empty_gh_config(
        self, tmp_path: Path
    ) -> None:
        claude = ClaudeSpy()

        launch(tmp_path, claude)

        gh_config = tmp_path / "gh-config"
        agent_env = {
            **HOST_ENV,
            "PATH": f"{tmp_path / 'bin'}:/usr/bin",
            "GH_CONFIG_DIR": str(gh_config),
            "GH_TOKEN": "none",
        }
        [call] = claude.calls
        assert (call.env, list(gh_config.iterdir())) == (agent_env, [])

    @pytest.mark.parametrize(
        ("stdout", "expected"),
        [
            pytest.param(RESULT, json.dumps(OUTPUT), id="the structured output"),
            pytest.param(
                f'[{{"type": "system"}}, {RESULT}]',
                json.dumps(OUTPUT),
                id="the structured output that a verbose claude prints last",
            ),
            pytest.param(
                '{"type": "result", "result": "Done."}',
                "",
                id="nothing for a result without structured output",
            ),
            pytest.param("Done.", "", id="nothing for text that is not JSON"),
        ],
    )
    def test_hands_over(self, tmp_path: Path, stdout: str, expected: str) -> None:
        ended = launch(tmp_path, ClaudeSpy(stdout))

        handed_over = (tmp_path / "drop" / "agent-output.json").read_text()
        assert (ended, handed_over) == (AgentExit(0), expected)

    def test_hands_over_the_agent_s_commits(self, tmp_path: Path) -> None:
        workspace = make_origin(tmp_path).clone("workspace")
        head = workspace.commit("docs/b.md")

        drop = launch_in_repository(workspace, tmp_path, ClaudeSpy())

        bundle = str(drop / "agent.bundle")
        assert workspace.git("bundle", "list-heads", bundle) == f"{head} HEAD\n"

    def test_hands_over_an_output_too_large_for_an_environment_variable(
        self, tmp_path: Path
    ) -> None:
        workspace = make_origin(tmp_path).clone("workspace")
        output = {"output": "x" * 200_000}
        claude = ClaudeSpy(json.dumps({"structured_output": output}))

        drop = launch_in_repository(workspace, tmp_path, claude)

        assert json.loads((drop / "agent-output.json").read_text()) == output

    @pytest.mark.parametrize(
        ("stdout", "error"),
        [
            pytest.param(
                '{"type": "result", "is_error": true, "errors": ["No reason."]}',
                "No reason.",
                id="with the error that its result reports",
            ),
            pytest.param("", "", id="without an error when it printed nothing"),
        ],
    )
    def test_reports_a_failed_agent_and_hands_over_nothing(
        self, tmp_path: Path, stdout: str, error: str
    ) -> None:
        ended = launch(tmp_path, ClaudeSpy(stdout, EXIT_STATUS))

        assert (ended, (tmp_path / "drop").exists()) == (
            AgentExit(EXIT_STATUS, error),
            False,
        )

    def test_writes_only_the_telemetry_settings_to_the_workspace_s_env_file(
        self, tmp_path: Path
    ) -> None:
        host_env = {
            **HOST_ENV,
            "WIFI_PASSWORD": "secret",
            "CAR_OTEL_EXPORTER_OTLP_TRACES_ENDPOINT": "http://192.168.0.2:4318/v1/traces",
            "OTEL_EXPORTER_OTLP_ENDPOINT": "http://otel-collector:4318",
            "OTEL_EXPORTER_OTLP_METRICS_ENDPOINT": "http://mimir:8080/otlp/v1/metrics",
        }

        launch(tmp_path, ClaudeSpy(), host_env=host_env)

        assert (tmp_path / "workspace" / ".env").read_text() == (
            "OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector:4318\n"
            "OTEL_EXPORTER_OTLP_METRICS_ENDPOINT=http://mimir:8080/otlp/v1/metrics\n"
        )

    def test_caps_turns_as_the_afk_run_workflows_do(self) -> None:
        workflows = Path(__file__).parents[3] / ".github/workflows"
        caps = {
            path.name: re.findall(r"--max-turns (\d+)", path.read_text())
            for path in workflows.glob("afk-*.yml")
            if "claude_args" in path.read_text()
        }

        assert caps == {
            "afk-run.yml": ["200"],
            "afk-run-pr.yml": ["200"],
            "afk-update-branch.yml": ["200"],
        }

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            pytest.param("model", "opus", id="the model"),
            pytest.param("effort", "medium", id="the effort"),
        ],
    )
    def test_shares_with_the_afk_run_workflows(self, name: str, value: str) -> None:
        workflows = Path(__file__).parents[3] / ".github/workflows"
        default = re.compile(
            rf"^      {name}:\n(?: {{8}}.*\n)*? {{8}}default: (.+)$", re.MULTILINE
        )
        defaults = {
            path.name: set(default.findall(path.read_text()))
            for path in workflows.glob("afk-*.yml")
            if "claude_args" in path.read_text()
        }

        assert defaults == {
            "afk-run.yml": {value},
            "afk-run-pr.yml": {value},
            "afk-update-branch.yml": {value},
        }

    def test_returns_timeout_s_status_when_the_agent_runs_out_of_time(
        self, tmp_path: Path
    ) -> None:
        def out_of_time_stub(_: Path) -> Runner:
            def run(args: Sequence[str], _: Mapping[str, str]) -> str:
                raise subprocess.TimeoutExpired(["claude", *args], 180 * 60)

            return run

        assert launch(tmp_path, out_of_time_stub) == AgentExit(TIMED_OUT)


def make_claude_stub(plugins: list[dict[str, str]]) -> Runner:
    def claude_stub(_: Sequence[str], __: Mapping[str, str]) -> str:
        return json.dumps(plugins)

    return claude_stub


class TestReadPluginFolder:
    def test_returns_the_folder_of_the_installed_skills(self) -> None:
        claude = make_claude_stub(
            [
                {"id": "other@claude-plugins-official", "installPath": "/plugins/o"},
                {
                    "id": "mattpocock-skills@claude-plugins-official",
                    "installPath": str(PLUGIN),
                },
            ]
        )

        assert read_plugin_folder(claude, HOST_ENV) == PLUGIN

    def test_refuses_to_run_without_the_skills(self) -> None:
        with pytest.raises(SystemExit) as refusal:
            read_plugin_folder(make_claude_stub([]), HOST_ENV)

        assert refusal.value.code == (
            "Refused to run: the plugin mattpocock-skills@claude-plugins-official is "
            "not installed. Install it as CONTRIBUTING.md says."
        )
