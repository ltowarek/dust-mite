"""Guards how an agent's `gh` gets a read-only token that outlives its hour."""

import subprocess
import threading
from collections.abc import Callable
from pathlib import Path

import pytest

from afk.read_token import renewed_gh_config

RENEWAL_S = 0.001
DEADLINE_S = 5


def make_hosts(token: str) -> str:
    return f"github.com:\n    oauth_token: {token}\n"


class MintStub:
    """Answer each mint with the next of `answers`; then report the file and repeat."""

    def __init__(self, folder: Path, answers: list[Callable[[], str]]) -> None:
        self._hosts = folder / "hosts.yml"
        self._answers = iter(answers)
        self.renewed = threading.Event()
        self.hosts_after = ""

    def __call__(self) -> str:
        answer = next(self._answers, None)
        if answer is not None:
            return answer()
        if not self.renewed.is_set():
            self.hosts_after = self._hosts.read_text()
            self.renewed.set()
        return "ghs_later"


def fail() -> str:
    raise subprocess.CalledProcessError(1, ["gh"])


class TestRenewedGhConfig:
    def test_holds_the_token_in_a_file_that_only_the_maintainer_reads(
        self, tmp_path: Path
    ) -> None:
        with renewed_gh_config(lambda: "ghs_first", tmp_path / "gh-config"):
            hosts = tmp_path / "gh-config" / "hosts.yml"
            held = (hosts.read_text(), hosts.stat().st_mode & 0o777)

        assert held == (make_hosts("ghs_first"), 0o600)

    @pytest.mark.parametrize(
        "answers",
        [
            pytest.param([lambda: "ghs_1", lambda: "ghs_2"], id="renews the token"),
            pytest.param(
                [lambda: "ghs_1", fail, lambda: "ghs_2"],
                id="renews the token after a failed renewal",
            ),
        ],
    )
    def test_while_the_agent_runs(
        self, tmp_path: Path, answers: list[Callable[[], str]]
    ) -> None:
        mint = MintStub(tmp_path, answers)

        with renewed_gh_config(mint, tmp_path, RENEWAL_S):
            assert mint.renewed.wait(DEADLINE_S)

        assert mint.hosts_after == make_hosts("ghs_2")
