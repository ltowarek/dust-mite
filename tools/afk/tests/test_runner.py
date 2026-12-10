import subprocess
from pathlib import Path

import pytest

from afk.runner import group_runner

PATH = {"PATH": "/usr/bin:/bin"}


def is_running(pid: int) -> bool:
    """Return whether `pid` still runs; a killed process may wait as a zombie."""
    stat = Path(f"/proc/{pid}/stat")
    return stat.exists() and stat.read_text().split()[2] != "Z"


class TestGroupRunner:
    def test_returns_the_program_s_output(self, tmp_path: Path) -> None:
        run = group_runner("bash", tmp_path, timeout=10)

        assert run(["-c", "echo done"], PATH) == "done\n"

    def test_fails_a_program_that_exits_with_an_error(self, tmp_path: Path) -> None:
        run = group_runner("bash", tmp_path, timeout=10)

        with pytest.raises(subprocess.CalledProcessError) as failed:
            run(["-c", "echo partial; exit 3"], PATH)

        assert (failed.value.returncode, failed.value.output) == (3, "partial\n")

    def test_sends_sigterm_to_the_group_at_the_timeout(self, tmp_path: Path) -> None:
        run = group_runner("bash", tmp_path, timeout=0.5)
        script = "trap 'echo stopped > trapped; exit' TERM; sleep 30 & wait"

        with pytest.raises(subprocess.TimeoutExpired):
            run(["-c", script], PATH)

        assert (tmp_path / "trapped").read_text() == "stopped\n"

    def test_kills_a_group_that_ignores_sigterm_after_the_grace(
        self, tmp_path: Path
    ) -> None:
        run = group_runner("bash", tmp_path, timeout=0.5, grace=0.5)
        script = "trap '' TERM; sleep 30 & echo $! > sleeper; wait"

        with pytest.raises(subprocess.TimeoutExpired):
            run(["-c", script], PATH)

        assert not is_running(int((tmp_path / "sleeper").read_text()))
