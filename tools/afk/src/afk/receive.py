"""Take an AFK agent's commits and output into the publish job's checkout."""

import subprocess
from collections.abc import Mapping
from pathlib import Path

from afk.agent import refuse_protected_changes
from afk.git import head_contains, run_git
from afk.runner import Runner
from afk.writer import Writer


def _not_on(base: str) -> SystemExit:
    return SystemExit(f"Refused to publish: the agent's commits do not sit on {base}.")


def refuse_unless_on(git: Runner, env: Mapping[str, str], *bases: str) -> None:
    """Fail unless HEAD holds each of `bases`."""
    for base in bases:
        if not head_contains(git, env, base):
            raise _not_on(base)


def _fetch(git: Runner, env: Mapping[str, str], work: Path, base: str) -> str:
    """Return the agent's last commit from the bundle, or `base` without one."""
    bundle = work / "agent.bundle"
    if not bundle.exists():
        return base
    try:
        run_git(git, env, ["fetch", "--quiet", str(bundle), "HEAD"])
    except subprocess.CalledProcessError as error:
        # The bundle needs a commit that the checkout lacks.
        raise _not_on(base) from error
    return "FETCH_HEAD"


def take_in(git: Runner, env: Mapping[str, str], writer: Writer, base: str) -> None:
    """Set the agent's output, and move HEAD to its commits, which build on `base`."""
    work = Path(env["AFK_AGENT_WORK"])
    writer.set_output("agent-output", (work / "agent-output.json").read_text())
    tip = _fetch(git, env, work, base)
    # Writes none of the agent's files, so nothing in this job can run them.
    run_git(git, env, ["update-ref", "--no-deref", "HEAD", tip])


def receive(git: Runner, env: Mapping[str, str], writer: Writer, base: str) -> None:
    """Move HEAD to the agent's commits, refusing them off `base` or protected."""
    take_in(git, env, writer, base)
    refuse_unless_on(git, env, base)
    refuse_protected_changes(git, env, base)
