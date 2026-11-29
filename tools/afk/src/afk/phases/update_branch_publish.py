"""Push an AFK update-branch run's merge and comment it on the PR."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from afk.agent import already_covered
from afk.effects import Comment, EditLabels, Effect, PushBranch
from afk.github import PullRequest
from afk.labels import needs_car
from afk.phases.update_branch_merge import Merge
from afk.writer import Writer


@dataclass(frozen=True)
class Merged:
    """How the run merged `main` into the PR's head."""

    main: str
    merge: Merge


def _comment(output: Mapping[str, Any], merged: Merged) -> str:
    main = f"`main` ({merged.main})"
    match merged.merge:
        case Merge.UP_TO_DATE:
            text = f"The branch already contains {main}; this AFK run pushed nothing."
        case Merge.CLEAN:
            text = f"Merged {main} into the branch with no conflicts."
        case Merge.CONFLICT:
            covered = already_covered(output)
            section = "\n## Follow-ups already covered\n\n" + "\n".join(covered) + "\n"
            return (
                f"> *Conflicts with {main} resolved by an AFK agent session.*\n\n"
                f"{output['conflict_summary']}\n"
                f"{section if covered else ''}"
            )
    return text


def plan(
    output: Mapping[str, Any], pr: PullRequest, merged: Merged, *, repository: str
) -> list[Effect]:
    """Return the writes that push the merge and comment it on the PR."""
    push = PushBranch(repository=repository, branch=pr.branch, lease=pr.head_sha)
    car = EditLabels(number=pr.number, add=(needs_car(output.get("car_variant", "")),))
    return [
        *([push] if merged.merge != Merge.UP_TO_DATE else []),
        Comment(number=pr.number, body=_comment(output, merged)),
        *([car] if output.get("needs_dut_run") else []),
    ]


def run(env: Mapping[str, str], writer: Writer) -> None:
    """Push the merge that the receive phase took in, and comment it."""
    pr = PullRequest(
        number=int(env["AFK_PR"]),
        branch=env["AFK_BRANCH"],
        head_sha=env["AFK_HEAD_SHA"],
    )
    merged = Merged(
        main=env["AFK_MAIN_SHA"],
        merge=Merge(env["AFK_MERGE"]),
    )
    # Only a conflict runs the agent.
    output: Mapping[str, Any] = {}
    if merged.merge == Merge.CONFLICT:
        output = json.loads(env["AFK_AGENT_OUTPUT"])
    for effect in plan(output, pr, merged, repository=env["GH_REPO"]):
        writer.write(effect)
