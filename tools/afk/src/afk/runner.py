"""Run `gh`, `git` or another program as a subprocess; tests pass a spy in its place."""

import os
import signal
import subprocess
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

# Runs one program; its arguments leave out the program name.
Runner = Callable[[Sequence[str], Mapping[str, str]], str]


def runner(program: str, cwd: Path | None = None) -> Runner:
    """Return a runner that runs `program` in `cwd` and returns its standard output."""

    def run(args: Sequence[str], env: Mapping[str, str]) -> str:
        return subprocess.run(  # noqa: S603 - ADR 0008 makes the command lines the shell's interface
            [program, *args],
            env=dict(env),
            cwd=cwd,
            check=True,
            stdout=subprocess.PIPE,
            text=True,
        ).stdout

    return run


def group_runner(program: str, cwd: Path, timeout: float, grace: float = 60) -> Runner:
    """Return a runner that stops `program`'s process group at `timeout` or Ctrl-C.

    The group gets SIGTERM, then SIGKILL if it still runs `grace` seconds later.
    """

    def run(args: Sequence[str], env: Mapping[str, str]) -> str:
        # Its own process group, so Ctrl-C reaches only the session, which stops it.
        process = subprocess.Popen(  # noqa: S603 - ADR 0008 makes the command lines the shell's interface
            [program, *args],
            env=dict(env),
            cwd=cwd,
            stdout=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        try:
            stdout, _ = process.communicate(timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=grace)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
            raise
        if process.returncode != 0:
            raise subprocess.CalledProcessError(process.returncode, args, stdout)
        return stdout

    return run
