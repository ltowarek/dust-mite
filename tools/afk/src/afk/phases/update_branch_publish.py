"""Push an AFK update-branch run's merge and comment it on the PR."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, assert_never

from afk.agent import already_covered
from afk.agent_output import UPDATE_BRANCH, UpdateBranchOutput
from afk.comment import CommentBody
from afk.effects import Comment, EditLabels, Effect, PushBranch
from afk.github import PullRequest
from afk.labels import needs_car
from afk.phases.update_branch_merge import Merge
from afk.receive import read_output
from afk.writer import Writer


@dataclass(frozen=True)
class Merged:
    """How the run merged `main` into the PR's head; an agent resolved a conflict."""

    main: str
    merge: Literal[Merge.UP_TO_DATE, Merge.CLEAN] | UpdateBranchOutput


def plan(pr: PullRequest, merged: Merged, *, repository: str) -> list[Effect]:
    """Return the writes that push the merge and comment it on the PR."""
    push = PushBranch(repository=repository, branch=pr.branch, lease=pr.head_sha)
    main = f"`main` ({merged.main})"
    match merged.merge:
        case Merge.UP_TO_DATE:
            body = CommentBody(
                summary=f"The branch already contains {main}; this AFK run pushed "
                "nothing."
            )
            return [Comment(number=pr.number, body=body.render())]
        case Merge.CLEAN:
            body = CommentBody(
                summary=f"Merged {main} into the branch with no conflicts."
            )
            return [push, Comment(number=pr.number, body=body.render())]
        case UpdateBranchOutput() as output:
            body = CommentBody(
                summary=f"Conflicts with {main} resolved by an AFK agent session.",
                details=output.conflict_summary,
                covered=already_covered(output.reported_follow_ups),
            )
            effects = [push, Comment(number=pr.number, body=body.render())]
            if output.dut_run is not None:
                label = needs_car(output.dut_run)
                effects.append(EditLabels(number=pr.number, add=(label,)))
            return effects
        case merge:
            assert_never(merge)


def _read_merge(
    env: Mapping[str, str],
) -> Literal[Merge.UP_TO_DATE, Merge.CLEAN] | UpdateBranchOutput:
    match Merge(env["AFK_MERGE"]):
        case Merge.CONFLICT:
            return read_output(UPDATE_BRANCH, env["AFK_AGENT_OUTPUT"])
        case merge:
            return merge


def run(env: Mapping[str, str], writer: Writer) -> None:
    """Push the merge that the receive phase took in, and comment it."""
    pr = PullRequest(
        number=int(env["AFK_PR"]),
        branch=env["AFK_BRANCH"],
        head_sha=env["AFK_HEAD_SHA"],
    )
    merged = Merged(main=env["AFK_MAIN_SHA"], merge=_read_merge(env))
    for effect in plan(pr, merged, repository=env["GH_REPO"]):
        writer.write(effect)
