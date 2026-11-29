"""Take the commits of an AFK run on a PR into the publish job's checkout."""

from collections.abc import Mapping

from afk.receive import receive
from afk.runner import Runner
from afk.writer import Writer


def run(git: Runner, env: Mapping[str, str], writer: Writer) -> None:
    """Take in the agent's commits on the PR's head that the agent started from."""
    receive(git, env, writer, env["AFK_HEAD_SHA"])
