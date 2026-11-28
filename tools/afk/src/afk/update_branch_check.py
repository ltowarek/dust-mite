"""Decide whether an AFK update-branch run refuses or proceeds."""

import json
from collections.abc import Mapping

from afk import pr_target
from afk.effects import EditLabels
from afk.github import Token, run_gh
from afk.labels import Label
from afk.pr_target import Target
from afk.runner import Runner
from afk.writer import Writer


def check(decision: Target | str | None) -> Target | str:
    """Refuse an issue, whose decision is None, or pass on the PR's decision."""
    if decision is None:
        return (
            "Refused to run: this is not a PR, and `/afk update-branch` "
            "works only on a PR."
        )
    return decision


def _read_decision(
    gh: Runner, env: Mapping[str, str], number: str
) -> Target | str | None:
    # `gh pr view` fails on an issue, so the issues API tells the two apart.
    issue = json.loads(
        run_gh(
            gh, env, Token.WORKFLOW, ["api", f"repos/{env['GH_REPO']}/issues/{number}"]
        )
    )
    if issue.get("pull_request") is None:
        return None
    view_fields = ",".join(pr_target.VIEW_FIELDS)
    view = json.loads(
        run_gh(gh, env, Token.WORKFLOW, ["pr", "view", number, "--json", view_fields])
    )
    return pr_target.check(view, env.get("AFK_HEAD_SHA", ""))


def run(gh: Runner, env: Mapping[str, str], writer: Writer) -> None:
    """Mark the target in progress, then decide whether its run goes ahead."""
    number = env["AFK_PR"]
    # A run started from the Actions tab has no dispatcher to add the label.
    writer.write(EditLabels(number=int(number), add=(Label.IN_PROGRESS,)))
    decision = check(_read_decision(gh, env, number))
    for name, value in pr_target.outputs(decision).items():
        writer.set_output(name, value)
