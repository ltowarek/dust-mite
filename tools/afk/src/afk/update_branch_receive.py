"""Take an AFK update-branch run's merge into the publish job's checkout."""

from collections.abc import Mapping

from afk.agent import refuse_protected_merge
from afk.git import contains, head_contains
from afk.receive import refuse_unless_on, take_in
from afk.runner import Runner
from afk.writer import Writer


def run(git: Runner, env: Mapping[str, str], writer: Writer) -> None:
    """Take in the merge of `main` into the PR's head, refusing it off either."""
    head, main = env["AFK_HEAD_SHA"], env["AFK_MAIN_SHA"]
    take_in(git, env, writer, head)
    # Commits on a forged main would pass the merge's protected-path check.
    if not contains(git, env, "refs/remotes/origin/main", main):
        msg = f"Refused to publish: the merged commit {main} is not on main."
        raise SystemExit(msg)
    refuse_unless_on(git, env, head)
    if not head_contains(git, env, main):
        msg = (
            "Refused to publish: the agent's commits do not contain the merged "
            f"commit `{main}` of main, so the merge is not committed."
        )
        raise SystemExit(msg)
    refuse_protected_merge(git, env, head, main)
