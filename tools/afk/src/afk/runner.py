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
