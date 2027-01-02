"""Take the commits of an AFK run on a PR into the publish job's checkout."""

from collections.abc import Mapping

from afk.agent_output import PR_RUN
from afk.receive import receive, take_in_output
from afk.runner import Runner
from afk.writer import Writer


def run(git: Runner, env: Mapping[str, str], writer: Writer) -> None:
    """Take in the agent's output, and its commits on the PR's head it started from."""
    take_in_output(env, writer, PR_RUN)
    receive(git, env, env["AFK_HEAD_SHA"])
