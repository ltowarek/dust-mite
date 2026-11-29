"""Take an AFK run's commits on its branch into the publish job's checkout."""

import subprocess
from collections.abc import Mapping

from afk.git import read_head, run_git
from afk.receive import receive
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
    """Take in the agent's commits on the run's branch, or on the checkout."""
    receive(git, env, writer, _base(git, env))
