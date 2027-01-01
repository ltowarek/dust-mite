"""Run `gh`, `git` or another program as a subprocess; tests pass a spy in its place."""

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


def capped_runner(program: str, cwd: Path, timeout: float) -> Runner:
    """Return a runner that sends `program` SIGTERM at `timeout` or at Ctrl-C."""

    def run(args: Sequence[str], env: Mapping[str, str]) -> str:
        process = subprocess.Popen(  # noqa: S603 - ADR 0008 makes the command lines the shell's interface
            [program, *args],
            env=dict(env),
            cwd=cwd,
            stdout=subprocess.PIPE,
            text=True,
        )
        try:
            stdout, _ = process.communicate(timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            process.terminate()
            process.wait()
            raise
        if process.returncode != 0:
            raise subprocess.CalledProcessError(process.returncode, args, stdout)
        return stdout

    return run
