"""Start a car agent session: give each needs-car PR on the car its DUT run."""

import argparse
import functools
import logging
import os
import tempfile
from pathlib import Path

from afk.car_agent import AGENT_TIMEOUT_MINUTES, launch_on_host
from afk.car_session import SessionTools, run_session
from afk.runner import Runner, group_runner, runner
from afk.writer import Writer


def main() -> None:
    """Run one car agent session on the car connected to this host."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="print each write")
    dry_run = parser.parse_args().dry_run
    logging.basicConfig(level=logging.INFO)
    env = {**os.environ, "AFK_DRY_RUN": "true" if dry_run else "false"}
    gh = runner("gh")

    def git_in(cwd: Path) -> Runner:
        return runner("git", cwd)

    def claude_in(cwd: Path) -> Runner:
        return group_runner("claude", cwd, AGENT_TIMEOUT_MINUTES * 60)

    def writer_for(token: str, git: Runner) -> Writer:
        # The writer's outputs file is stdout, where a dry run prints planned writes.
        return Writer(gh, git, {**env, "AFK_APP_TOKEN": token}, Path("/dev/stdout"))

    launcher = functools.partial(launch_on_host, claude_in, env)
    with tempfile.TemporaryDirectory(prefix="car-agent-session-") as workdir:
        run_session(SessionTools(gh, git_in, launcher), env, writer_for, Path(workdir))


if __name__ == "__main__":
    main()
