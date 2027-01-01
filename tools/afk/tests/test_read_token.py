"""Guards that the `gh` on an agent's PATH runs with a new read-only token."""

import logging
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from afk.car_agent import AgentInputs, AgentTask, launch_on_host
from afk.runner import Runner, runner
from tests.car_key import CarKey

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
) -> int:
    """Run `gh` as a launched agent does, with `gh_stub` as the host's own `gh`."""
    host_bin, workspace = tmp_path / "host bin", tmp_path / "workspace"
    host_bin.mkdir()
    workspace.mkdir()
    (host_bin / "gh").write_text(gh_stub)
    (host_bin / "gh").chmod(0o755)

    def claude_stub(cwd: Path) -> Runner:
        def run(_: Sequence[str], env: Mapping[str, str]) -> str:
            return runner("gh", cwd)(args, env)

        return run

    host_env = {
        "PATH": f"{host_bin}:/usr/bin:/bin",
        "GH_REPO": "ltowarek/dust-mite",
        "AFK_APP_CLIENT_ID": "Iv23client",
        "AFK_APP_KEY_FILE": str(car_key.file),
    }
    agent = AgentInputs(workspace, tmp_path / "drop", AgentTask("Run.", None))
    return launch_on_host(claude_stub, host_env, agent)


class TestReadToken:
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

    def test_fails_without_showing_the_app_s_jwt_when_github_refuses(
        self, tmp_path: Path, car_key: CarKey, capfd: pytest.CaptureFixture[str]
    ) -> None:
        status = run_agent_gh(tmp_path, car_key, REFUSING_GH_STUB, ["issue", "list"])

        assert (status, capfd.readouterr().err) == (
            1,
            "HTTP 401\nCould not get a read-only GitHub token.\n",
        )
