"""Hand an AFK agent's commits and output from its job to the publish job."""

import subprocess
from collections.abc import Mapping
from pathlib import Path

from afk.agent import read_agent_error
from afk.git import run_git
from afk.runner import Runner
from afk.update_branch_merge import Merge
from afk.writer import Writer


def unfinished(*, dirty: bool, merging: bool) -> str | None:
    """Return why the agent's merge is unfinished, or None when it is committed."""
    if dirty:
        return "The working tree has uncommitted changes."
    if merging:
        return "The merge is not committed."
    return None


def _merging(git: Runner, env: Mapping[str, str]) -> bool:
    try:
        run_git(git, env, ["rev-parse", "-q", "--verify", "MERGE_HEAD"])
    except subprocess.CalledProcessError:
        return False
    return True


def _refuse_unfinished(git: Runner, env: Mapping[str, str]) -> None:
    error = unfinished(
        dirty=bool(run_git(git, env, ["status", "--porcelain"]).strip()),
        merging=_merging(git, env),
    )
    if error:
        raise SystemExit(error)


def run(git: Runner, env: Mapping[str, str], writer: Writer) -> None:
    """Write the agent's output, and a bundle of its commits, for the artifact."""
    if env["AFK_AGENT_OUTCOME"] == "failure":
        writer.set_output("agent-error", read_agent_error(env))
        return
    # Only an update-branch run sets the merge; its agent must commit the merge.
    if env.get("AFK_MERGE") == Merge.CONFLICT:
        _refuse_unfinished(git, env)
    work = Path(env["AFK_AGENT_WORK"])
    work.mkdir(parents=True, exist_ok=True)
    (work / "agent-output.json").write_text(env["AFK_AGENT_OUTPUT"])
    # The checkout fetched every branch, so these are only the agent's commits.
    revisions = ["HEAD", "--not", "--remotes"]
    if run_git(git, env, ["rev-list", "--count", *revisions]).strip() == "0":
        return
    bundle = ["bundle", "create", "--quiet", str(work / "agent.bundle")]
    run_git(git, env, [*bundle, *revisions])
