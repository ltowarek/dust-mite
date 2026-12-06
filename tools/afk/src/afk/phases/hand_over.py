"""Hand an AFK agent's commits and output from its job to the publish job."""

from collections.abc import Mapping
from pathlib import Path

from afk.agent import read_agent_error
from afk.git import run_git
from afk.runner import Runner
from afk.writer import Writer


def run(git: Runner, env: Mapping[str, str], writer: Writer) -> None:
    """Write the agent's output, and a bundle of its commits, into its work folder."""
    if env["AFK_AGENT_OUTCOME"] == "failure":
        writer.set_output("agent-error", read_agent_error(env))
        return
    work_path = Path(env["AFK_AGENT_WORK_PATH"])
    work_path.mkdir(parents=True, exist_ok=True)
    (work_path / "agent-output.json").write_text(env["AFK_AGENT_OUTPUT"])
    # The checkout fetched every branch, so these are only the agent's commits.
    revisions = ["HEAD", "--not", "--remotes"]
    if run_git(git, env, ["rev-list", "--count", *revisions]).strip() == "0":
        return
    bundle = ["bundle", "create", "--quiet", str(work_path / "agent.bundle")]
    run_git(git, env, [*bundle, *revisions])
