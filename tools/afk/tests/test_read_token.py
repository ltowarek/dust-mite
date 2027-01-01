"""Guards that the `gh` on an agent's PATH runs with a new read-only token."""

import logging
from collections.abc import Mapping, Sequence
from pathlib import Path
from subprocess import CalledProcessError

import pytest

from afk.car_agent import AgentExit, AgentInputs, AgentTask, launch_on_host
from afk.read_token import main
from afk.runner import Runner, runner
from tests.app_token import MINTED, TOKEN_ANSWERS, make_app_env
from tests.car_key import CarKey
from tests.test_doubles import GhSpy, GitSpy

# Answers the two calls that mint a token, and prints the token and arguments of others.
GH_STUB = """#!/bin/sh
case "$*" in
  *access_tokens*) echo '{"token": "ghs_minted"}' ;;
  *installation*) echo '{"id": 42}' ;;
  *) echo "$GH_TOKEN"; printf '%s\\n' "$@" ;;
esac
"""
REFUSING_GH_STUB = """#!/bin/sh
echo 'HTTP 401' >&2
exit 1
"""


def run_agent_gh(
    tmp_path: Path, car_key: CarKey, gh_stub: str, args: Sequence[str]
) -> AgentExit:
    """Run `gh` as a launched agent does, with `gh_stub` as the host's own `gh`."""
    host_bin, workspace = tmp_path / "host bin", tmp_path / "workspace"
    host_bin.mkdir()
    workspace.mkdir(exist_ok=True)
    (host_bin / "gh").write_text(gh_stub)
    (host_bin / "gh").chmod(0o755)

    def claude_stub(cwd: Path) -> Runner:
        def run(_: Sequence[str], env: Mapping[str, str]) -> str:
            return runner("gh", cwd)(args, env)

        return run

    def git_stub(_: Path) -> Runner:
        return GitSpy({("rev-list", "--count"): "0\n"})

    host_env = {
        **make_app_env(car_key),
        "PATH": f"{host_bin}:/usr/bin:/bin",
    }
    agent = AgentInputs(workspace, tmp_path / "drop", AgentTask("Run.", "{}", None))
    return launch_on_host(claude_stub, git_stub, host_env, agent)


def refusing_gh_stub(args: Sequence[str], _: Mapping[str, str]) -> str:
    raise CalledProcessError(1, ["gh", *args])


class TestMain:
    def test_prints_the_minted_token_alone(
        self, car_key: CarKey, capsys: pytest.CaptureFixture[str]
    ) -> None:
        main(GhSpy(TOKEN_ANSWERS), make_app_env(car_key))

        assert capsys.readouterr().out == MINTED

    def test_exits_with_an_error_when_github_refuses(self, car_key: CarKey) -> None:
        with pytest.raises(SystemExit) as error:
            main(refusing_gh_stub, make_app_env(car_key))

        assert error.value.code == "Could not get a read-only GitHub token."


class TestGhWrapper:
    def test_reaches_the_host_s_gh_with_the_agent_s_arguments(
        self, tmp_path: Path, car_key: CarKey, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO)

        run_agent_gh(
            tmp_path, car_key, GH_STUB, ["issue", "list", "--search", "lock files"]
        )

        assert caplog.messages == [
            "The agent exited with 0: ghs_minted\nissue\nlist\n--search\nlock files\n"
        ]

    def test_works_in_a_folder_with_a_module_named_like_a_standard_one(
        self, tmp_path: Path, car_key: CarKey
    ) -> None:
        workspace = tmp_path / "workspace"
        workspace.mkdir()
        (workspace / "logging.py").write_text("raise ImportError\n")

        ended = run_agent_gh(tmp_path, car_key, GH_STUB, ["issue", "list"])

        assert ended == AgentExit(0)

    def test_fails_without_showing_the_app_s_jwt_when_github_refuses(
        self, tmp_path: Path, car_key: CarKey, capfd: pytest.CaptureFixture[str]
    ) -> None:
        ended = run_agent_gh(tmp_path, car_key, REFUSING_GH_STUB, ["issue", "list"])

        assert (ended, capfd.readouterr().err) == (
            AgentExit(1),
            "HTTP 401\nCould not get a read-only GitHub token.\n",
        )
