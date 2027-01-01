"""Write an agent's work, its output and its commits, for a publisher to take in."""

from collections.abc import Mapping
from pathlib import Path

from afk.git import run_git
from afk.runner import Runner


def write_work(
    git: Runner, env: Mapping[str, str], work_path: Path, output: str
) -> None:
    """Write `output`, and a bundle of the agent's commits, into `work_path`."""
    work_path.mkdir(parents=True, exist_ok=True)
    (work_path / "agent-output.json").write_text(output)
    # The checkout fetched every branch, so these are only the agent's commits.
    revisions = ["HEAD", "--not", "--remotes"]
    if run_git(git, env, ["rev-list", "--count", *revisions]).strip() == "0":
        return
    bundle = ["bundle", "create", "--quiet", str(work_path / "agent.bundle")]
    run_git(git, env, [*bundle, *revisions])
