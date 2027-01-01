import subprocess
from pathlib import Path

import pytest

from afk.runner import capped_runner

PATH = {"PATH": "/usr/bin:/bin"}


def is_running(pid: int) -> bool:
    """Return whether `pid` still runs; a killed process may wait as a zombie."""
    stat = Path(f"/proc/{pid}/stat")
    return stat.exists() and stat.read_text().split()[2] != "Z"


class TestCappedRunner:
    def test_returns_the_program_s_output(self, tmp_path: Path) -> None:
        run = capped_runner("bash", tmp_path, timeout=10)

        assert run(["-c", "echo done"], PATH) == "done\n"

    def test_fails_a_program_that_exits_with_an_error(self, tmp_path: Path) -> None:
        run = capped_runner("bash", tmp_path, timeout=10)

        with pytest.raises(subprocess.CalledProcessError) as failed:
            run(["-c", "echo partial; exit 3"], PATH)

        assert (failed.value.returncode, failed.value.output) == (3, "partial\n")

    def test_waits_for_the_cleanup_of_a_command_in_its_own_group(
        self, tmp_path: Path
    ) -> None:
        run = capped_runner("bash", tmp_path, timeout=0.5, grace=10)
        (tmp_path / "command").write_text(
            "trap 'sleep 0.5; echo cleaned > trapped; exit' TERM; sleep 30 & wait"
        )

        with pytest.raises(subprocess.TimeoutExpired):
            run(["-c", "setsid bash command & wait"], PATH)

        assert (tmp_path / "trapped").read_text() == "cleaned\n"

    def test_kills_a_command_that_ignores_sigterm_after_the_grace(
        self, tmp_path: Path
    ) -> None:
        run = capped_runner("bash", tmp_path, timeout=0.5, grace=0.5)
        script = "trap '' TERM; setsid sleep 30 & echo $! > sleeper; wait"

        with pytest.raises(subprocess.TimeoutExpired):
            run(["-c", script], PATH)

        assert not is_running(int((tmp_path / "sleeper").read_text()))
