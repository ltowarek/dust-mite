"""Take an AFK run's commits on its branch into the publish job's checkout."""

import subprocess
from collections.abc import Mapping

from afk.agent_output import TICKET_RUN
from afk.git import read_head, run_git
from afk.receive import receive, take_in_output
from afk.runner import Runner
from afk.writer import Writer


def _base(git: Runner, env: Mapping[str, str]) -> str:
    # The agent's job switched to the branch when it existed, as this does.
    branch = f"refs/remotes/origin/{env['AFK_BRANCH']}"
    try:
        return run_git(git, env, ["rev-parse", "-q", "--verify", branch]).strip()
    except subprocess.CalledProcessError:
        return read_head(git, env)


def run(git: Runner, env: Mapping[str, str], writer: Writer) -> None:
    """Take in the agent's output, and its commits on the run's base."""
    take_in_output(env, writer, TICKET_RUN)
    receive(git, env, _base(git, env))
