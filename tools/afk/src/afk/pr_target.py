"""Decide whether an AFK run on a PR may work on it, and at which head."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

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
class Target:
    """The PR that an AFK run works on, at the head that the run starts from."""

    url: str
    pull_request: PullRequest


def check(view: Mapping[str, Any], head_sha: str) -> Target | str:
    """Return the PR from `gh pr view` at `head_sha` or its head, or the refusal."""
    if view["state"] != "OPEN":
        return f"Refused to run: this PR is {view['state'].lower()}."
    if view["autoMergeRequest"] is not None:
        return (
            "Refused to run: this PR has auto-merge on, so an AFK push would "
            "merge without review. Turn auto-merge off and send the command again."
        )
    if view["isCrossRepository"]:
        return (
            "Refused to run: this PR's branch is in a fork, and an AFK run "
            "never runs a fork's code with the repository's secrets."
        )
    return Target(
        url=view["url"],
        pull_request=PullRequest(
            number=view["number"],
            branch=view["headRefName"],
            head_sha=head_sha or view["headRefOid"],
        ),
    )


def outputs(decision: Target | str) -> dict[str, str]:
    """Return the check job's step outputs of a refusal or of the PR it works on."""
    if isinstance(decision, str):
        return {"refusal": decision}
    pr = decision.pull_request
    return {"url": decision.url, "branch": pr.branch, "head-sha": pr.head_sha}
