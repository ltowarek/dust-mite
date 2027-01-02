"""Hand an AFK agent's commits and output from its job to the publish job."""

from collections.abc import Mapping
from pathlib import Path

from afk.agent import read_agent_error
from afk.hand_over import write_work
from afk.runner import Runner
from afk.writer import Writer


def run(git: Runner, env: Mapping[str, str], writer: Writer) -> None:
    """Write the agent's output, and a bundle of its commits, into its work folder."""
    if env["AFK_AGENT_OUTCOME"] == "failure":
        writer.set_output("agent-error", read_agent_error(env))
        return
    work_path = Path(env["AFK_AGENT_WORK_PATH"])
    write_work(git, env, work_path, env["AFK_AGENT_OUTPUT"])
