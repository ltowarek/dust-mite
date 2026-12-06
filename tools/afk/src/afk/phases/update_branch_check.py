"""Decide whether an AFK update-branch run refuses or proceeds."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import assert_never

from afk import pr_check
from afk.comment import CommentBody
from afk.effects import EditLabels
from afk.github import Token, run_gh
from afk.labels import Label
from afk.pr_check import Refusal, Target
from afk.runner import Runner
from afk.writer import Writer


@dataclass(frozen=True)
class Issue:
    """A target that is an issue, not a PR."""


def check(decision: Issue | Target | Refusal) -> Target | Refusal:
    """Refuse an issue, or pass on the PR's decision."""
    match decision:
        case Issue():
            return Refusal(
                CommentBody(
                    summary="Refused to run: this is not a PR, and "
                    "`/afk update-branch` works only on a PR."
                ).render()
            )
        case Target() | Refusal():
            return decision
        case _:
            assert_never(decision)


def _read_decision(
    gh: Runner, env: Mapping[str, str], number: str
) -> Issue | Target | Refusal:
    # `gh pr view` fails on an issue, so the issues API tells the two apart.
    issue = json.loads(
        run_gh(
            gh, env, Token.WORKFLOW, ["api", f"repos/{env['GH_REPO']}/issues/{number}"]
        )
    )
    if issue.get("pull_request") is None:
        return Issue()
    view_fields = ",".join(pr_check.VIEW_FIELDS)
    view = json.loads(
        run_gh(gh, env, Token.WORKFLOW, ["pr", "view", number, "--json", view_fields])
    )
    return pr_check.check(view, env.get("AFK_HEAD_SHA", ""))


def run(gh: Runner, env: Mapping[str, str], writer: Writer) -> None:
    """Mark the target in progress, then decide whether its run goes ahead."""
    number = env["AFK_PR"]
    # A run started from the Actions tab has no dispatcher to add the label.
    writer.write(EditLabels(number=int(number), add=(Label.IN_PROGRESS,)))
    decision = check(_read_decision(gh, env, number))
    for name, value in pr_check.outputs(decision).items():
        writer.set_output(name, value)
