"""Run `gh`, `git` or another program as a subprocess; tests pass a spy in its place."""

import contextlib
import os
import signal
import subprocess
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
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


@dataclass(frozen=True)
class _Process:
    """A process, which its start time tells from a later one with the same PID."""

    pid: int
    started: str


def _parents() -> dict[_Process, int]:
    """Return the parent PID of each process that runs, which a zombie does not."""
    parents = {}
    for stat in Path("/proc").glob("[0-9]*/stat"):
        # A process that ends meanwhile takes its file with it.
        with contextlib.suppress(OSError):
            # The name, in parentheses, may hold spaces.
            fields = stat.read_text().rpartition(")")[2].split()
            if fields[0] != "Z":
                parents[_Process(int(stat.parent.name), fields[19])] = int(fields[1])
    return parents


def _tree(root: int) -> set[_Process]:
    """Return the process `root` and everything that it started, still running."""
    parents = _parents()
    tree: set[_Process] = set()
    pids = {root}
    while found := {p for p, up in parents.items() if {p.pid, up} & pids} - tree:
        tree |= found
        pids |= {process.pid for process in found}
    return tree


def _signal(processes: set[_Process], number: signal.Signals) -> None:
    for process in processes:
        with contextlib.suppress(ProcessLookupError):
            os.kill(process.pid, number)


def _stop(process: subprocess.Popen[str], grace: float) -> None:
    """Send SIGTERM to the process tree, and SIGKILL to what runs after `grace`."""
    tree = _tree(process.pid)
    _signal(tree, signal.SIGTERM)
    deadline = time.monotonic() + grace
    while (left := tree & _parents().keys()) and time.monotonic() < deadline:
        time.sleep(0.1)
    _signal(left, signal.SIGKILL)
    process.wait()


def capped_runner(program: str, cwd: Path, timeout: float, grace: float = 60) -> Runner:
    """Return a runner that stops `program`'s process tree at `timeout` or Ctrl-C.

    The tree, not the process group: `claude` starts each command in its own group.
    """

    def run(args: Sequence[str], env: Mapping[str, str]) -> str:
        # Its own session, so the terminal's Ctrl-C reaches only the caller.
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
            _stop(process, grace)
            raise
        if process.returncode != 0:
            raise subprocess.CalledProcessError(process.returncode, args, stdout)
        return stdout

    return run
