import subprocess
from pathlib import Path

import pytest

from afk.runner import capped_runner

PATH = {"PATH": "/usr/bin:/bin"}


class TestCappedRunner:
    def test_returns_the_program_s_output(self, tmp_path: Path) -> None:
        run = capped_runner("bash", tmp_path, timeout=10)

        assert run(["-c", "echo done"], PATH) == "done\n"

    def test_fails_a_program_that_exits_with_an_error(self, tmp_path: Path) -> None:
        run = capped_runner("bash", tmp_path, timeout=10)

        with pytest.raises(subprocess.CalledProcessError) as failed:
            run(["-c", "echo partial; exit 3"], PATH)

        assert (failed.value.returncode, failed.value.output) == (3, "partial\n")

    def test_sends_sigterm_at_the_timeout_and_waits_for_the_program(
        self, tmp_path: Path
    ) -> None:
        run = capped_runner("bash", tmp_path, timeout=0.5)
        trap = "trap 'sleep 0.2; echo stopped > trapped; exit' TERM"

        with pytest.raises(subprocess.TimeoutExpired):
            run(["-c", f"{trap}; while :; do sleep 0.1; done"], PATH)

        assert (tmp_path / "trapped").read_text() == "stopped\n"
