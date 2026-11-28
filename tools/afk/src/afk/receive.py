"""Take an AFK agent's commits and output into the publish job's checkout."""

import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import assert_never

from afk.agent import refuse_protected_changes, refuse_protected_merge
from afk.git import contains, head_contains, read_head, run_git
from afk.runner import Runner
from afk.workflow import Workflow
from afk.writer import Writer


def _not_on(base: str) -> SystemExit:
    return SystemExit(f"Refused to publish: the agent's commits do not sit on {base}.")


def _refuse_unless_on(git: Runner, env: Mapping[str, str], *bases: str) -> None:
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


def _run_base(git: Runner, env: Mapping[str, str]) -> str:
    # The agent's job switched to the branch when it existed, as this does.
    branch = f"refs/remotes/origin/{env['AFK_BRANCH']}"
    try:
        return run_git(git, env, ["rev-parse", "-q", "--verify", branch]).strip()
    except subprocess.CalledProcessError:
        return read_head(git, env)


def _refuse_merge(git: Runner, env: Mapping[str, str], head: str) -> None:
    main = env["AFK_MAIN_SHA"]
    # Commits on a forged main would pass the merge's protected-path check.
    if not contains(git, env, "refs/remotes/origin/main", main):
        msg = f"Refused to publish: the merged commit {main} is not on main."
        raise SystemExit(msg)
    _refuse_unless_on(git, env, head, main)
    refuse_protected_merge(git, env, head, main)


def run(git: Runner, env: Mapping[str, str], writer: Writer) -> None:
    """Move HEAD to the agent's commits, refusing them off their base or protected."""
    work = Path(env["AFK_AGENT_WORK"])
    writer.set_output("agent-output", (work / "agent-output.json").read_text())
    workflow = Workflow(env["AFK_WORKFLOW"])
    match workflow:
        case Workflow.AFK_RUN:
            base = _run_base(git, env)
        case Workflow.AFK_RUN_PR | Workflow.AFK_UPDATE_BRANCH:
            base = env["AFK_HEAD_SHA"]
        case _:
            assert_never(workflow)
    tip = _fetch(git, env, work, base)
    # Writes none of the agent's files, so nothing in this job can run them.
    run_git(git, env, ["update-ref", "--no-deref", "HEAD", tip])
    if workflow == Workflow.AFK_UPDATE_BRANCH:
        _refuse_merge(git, env, base)
    else:
        _refuse_unless_on(git, env, base)
        refuse_protected_changes(git, env, base)
