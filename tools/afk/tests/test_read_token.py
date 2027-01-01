"""Guards how an agent's `gh` gets a read-only token that outlives its hour."""

import json
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path

import pytest

from afk.read_token import renewed_gh_config
from tests.test_doubles import make_gh_hosts

RENEWAL_S = 0.001
DEADLINE_S = 5


class MintSpy:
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


def refused_mint_stub() -> str:
    raise subprocess.CalledProcessError(1, ["gh"])


def garbled_mint_stub() -> str:
    return str(json.loads("<html>"))


class TestRenewedGhConfig:
    def test_holds_the_token_in_a_file_that_only_the_maintainer_reads(
        self, tmp_path: Path
    ) -> None:
        with renewed_gh_config(lambda: "ghs_first", tmp_path / "gh-config"):
            hosts = tmp_path / "gh-config" / "hosts.yml"
            held = (hosts.read_text(), hosts.stat().st_mode & 0o777)

        assert held == (make_gh_hosts("ghs_first"), 0o600)

    @pytest.mark.parametrize(
        "answers",
        [
            pytest.param([lambda: "ghs_1", lambda: "ghs_2"], id="renews the token"),
            pytest.param(
                [lambda: "ghs_1", refused_mint_stub, lambda: "ghs_2"],
                id="renews the token after GitHub refuses one",
            ),
            pytest.param(
                [lambda: "ghs_1", garbled_mint_stub, lambda: "ghs_2"],
                id="renews the token after an answer that is not JSON",
            ),
        ],
    )
    def test_while_the_agent_runs(
        self, tmp_path: Path, answers: list[Callable[[], str]]
    ) -> None:
        mint = MintSpy(tmp_path, answers)

        with renewed_gh_config(mint, tmp_path, RENEWAL_S):
            assert mint.renewed.wait(DEADLINE_S)

        assert mint.hosts_after == make_gh_hosts("ghs_2")

    def test_ends_without_waiting_for_a_renewal_that_hangs(
        self, tmp_path: Path
    ) -> None:
        answers = iter(["ghs_1"])
        renewing, released, renewed = (threading.Event() for _ in range(3))

        def hanging_mint_stub() -> str:
            if (first := next(answers, None)) is not None:
                return first
            renewing.set()
            released.wait(DEADLINE_S)
            renewed.set()
            return "ghs_2"

        with renewed_gh_config(hanging_mint_stub, tmp_path, RENEWAL_S):
            assert renewing.wait(DEADLINE_S)
        ended_first = not renewed.is_set()
        released.set()

        assert ended_first
