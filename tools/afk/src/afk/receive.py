"""Take an AFK agent's commits and output into the publish job's checkout."""

import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import TypeVar

from afk.agent import refuse_protected_changes
from afk.agent_output import AgentOutput, InvalidOutput, OutputKind
from afk.git import head_contains, run_git
from afk.runner import Runner
from afk.writer import Writer

Output = TypeVar("Output", bound=AgentOutput)


def read_output(kind: OutputKind[Output], text: str) -> Output:
    """Return the agent's output in `text`, or refuse to publish it."""
    match kind.parse(text):
        case InvalidOutput(reason=reason):
            msg = f"Refused to publish: {reason}"
            raise SystemExit(msg)
        case output:
            return output


def take_in_output(
    env: Mapping[str, str], writer: Writer, kind: OutputKind[AgentOutput]
) -> None:
    """Set the agent's output, refused unless it is valid."""
    text = (Path(env["AFK_AGENT_WORK_PATH"]) / "agent-output.json").read_text()
    read_output(kind, text)
    writer.set_output("agent-output", text)


def _not_on(base: str) -> SystemExit:
    return SystemExit(f"Refused to publish: the agent's commits do not sit on {base}.")


def refuse_unless_on(git: Runner, env: Mapping[str, str], base: str) -> None:
    """Fail unless HEAD holds `base`."""
    if not head_contains(git, env, base):
        raise _not_on(base)


def _fetch(git: Runner, env: Mapping[str, str], work_path: Path, base: str) -> str:
    """Return the agent's last commit from the bundle, or `base` without one."""
    bundle = work_path / "agent.bundle"
    if not bundle.exists():
        return base
    try:
        run_git(git, env, ["fetch", "--quiet", str(bundle), "HEAD"])
    except subprocess.CalledProcessError as error:
        # The bundle needs a commit that the checkout lacks.
        raise _not_on(base) from error
    return "FETCH_HEAD"


def take_in(git: Runner, env: Mapping[str, str], base: str) -> None:
    """Move HEAD to the agent's commits, which need `base`."""
    tip = _fetch(git, env, Path(env["AFK_AGENT_WORK_PATH"]), base)
    # Writes none of the agent's files, so nothing in this job can run them.
    run_git(git, env, ["update-ref", "--no-deref", "HEAD", tip])


def receive(git: Runner, env: Mapping[str, str], base: str) -> None:
    """Move HEAD to the agent's commits, refusing them off `base` or protected."""
    take_in(git, env, base)
    refuse_unless_on(git, env, base)
    refuse_protected_changes(git, env, base)
