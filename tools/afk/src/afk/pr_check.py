"""Decide whether an AFK run on a PR may work on it, and at which head."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, assert_never

from afk.comment import CommentBody
from afk.github import PullRequest

VIEW_FIELDS = (
    "number",
    "state",
    "url",
    "isCrossRepository",
    "autoMergeRequest",
    "headRefName",
    "headRefOid",
)


@dataclass(frozen=True)
class Refusal:
    """Refuse the AFK run with a comment."""

    body: str


@dataclass(frozen=True)
class Target:
    """The PR that an AFK run works on, at the head that the run starts from."""

    url: str
    pull_request: PullRequest


def check(view: Mapping[str, Any], head_sha: str) -> Target | Refusal:
    """Return the PR from `gh pr view` at `head_sha` or its head, or the refusal."""
    if view["state"] != "OPEN":
        return Refusal(
            CommentBody(
                summary=f"Refused to run: this PR is {view['state'].lower()}."
            ).render()
        )
    if view["autoMergeRequest"] is not None:
        return Refusal(
            CommentBody(
                summary="Refused to run: this PR has auto-merge on, so an AFK push "
                "would merge without review.",
                next_step="Turn auto-merge off and send the command again.",
            ).render()
        )
    if view["isCrossRepository"]:
        return Refusal(
            CommentBody(
                summary="Refused to run: this PR's branch is in a fork, and an AFK "
                "run never runs a fork's code with the repository's secrets."
            ).render()
        )
    return Target(
        url=view["url"],
        pull_request=PullRequest(
            number=view["number"],
            branch=view["headRefName"],
            head_sha=head_sha or view["headRefOid"],
        ),
    )


def outputs(decision: Target | Refusal) -> dict[str, str]:
    """Return the check job's step outputs of a refusal or of the PR it works on."""
    match decision:
        case Refusal(body=body):
            return {"refusal": body}
        case Target(url=url, pull_request=pr):
            return {"url": url, "branch": pr.branch, "head-sha": pr.head_sha}
        case _:
            assert_never(decision)
