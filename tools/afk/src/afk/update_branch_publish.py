"""Push an AFK update-branch run's merge and comment it on the PR."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from afk.agent import already_covered
from afk.effects import Comment, EditLabels, Effect, PushBranch
from afk.github import PullRequest
from afk.labels import needs_car
from afk.update_branch_merge import Merge
from afk.writer import Writer


@dataclass(frozen=True)
class Merged:
    """How the run merged `main` into the PR's head, and the run's URL."""

    main: str
    merge: Merge
    run_url: str


def _comment(output: Mapping[str, Any], merged: Merged) -> str:
    main = f"`main` ({merged.main})"
    match merged.merge:
        case Merge.UP_TO_DATE:
            text = f"The branch already contains {main}; this AFK run pushed nothing."
        case Merge.CLEAN:
            text = f"Merged {main} into the branch with no conflicts."
        case Merge.CONFLICT:
            return (
                f"> *Conflicts with {main} resolved by an AFK agent session.* "
                f"([run]({merged.run_url}))\n\n{output['conflict_summary']}\n"
                f"{already_covered(output)}"
            )
    return f"{text}\n\n**Run:** {merged.run_url}\n"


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
    repository = env["GH_REPO"]
    merged = Merged(
        main=env["AFK_MAIN_SHA"],
        merge=Merge(env["AFK_MERGE"]),
        run_url=f"{env['GITHUB_SERVER_URL']}/{repository}/actions/runs/"
        f"{env['GITHUB_RUN_ID']}",
    )
    # Only a conflict runs the agent.
    output: Mapping[str, Any] = {}
    if merged.merge == Merge.CONFLICT:
        output = json.loads(env["AFK_AGENT_OUTPUT"])
    for effect in plan(output, pr, merged, repository=repository):
        writer.write(effect)
