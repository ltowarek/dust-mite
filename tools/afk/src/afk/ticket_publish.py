"""Decide what publishes an agent's work on a ticket, or hands the ticket on."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from afk.agent import already_covered
from afk.comment import CommentBody
from afk.effects import (
    Comment,
    CreatePullRequest,
    EditLabels,
    EditPullRequest,
    EditPullRequestLabels,
    Effect,
    MarkPullRequestReady,
    PushBranch,
)
from afk.github import Token, run_gh
from afk.labels import needs_car
from afk.runner import Runner


@dataclass(frozen=True)
class PublishedAfkRun:
    """The AFK agent session whose work is published; only an AFK run has a URL."""

    repository: str
    ticket: int
    worked_ticket: int
    branch: str
    last_run: bool
    url: str | None


def _render_pr_body(pr_body: Mapping[str, Any]) -> str:
    """Render the agent's `pr_body` fields as the pr skill's template."""
    evidence = pr_body["evidence"]
    merge_danger = pr_body["merge_danger"]
    parts = [
        "## Summary",
        pr_body["summary"],
        "## Evidence",
        f"**Before:** {evidence['before']}",
        f"**After:** {evidence['after']}",
        "## Merge Danger",
        f"**Door:** {merge_danger['door']}",
        merge_danger.get("door_note", ""),
        f"**Blast Radius:** {merge_danger['blast_radius']}",
        merge_danger.get("blast_radius_note", ""),
    ]
    return "\n\n".join(part for part in parts if part)


def pull_request(
    output: Mapping[str, Any], run: PublishedAfkRun, open_pr: str | None
) -> list[Effect]:
    """Return the writes, after the push, that open the PR or hand it on."""
    pr_body = _render_pr_body(output["pr_body"])
    link = f"\n[AFK run]({run.url})\n" if run.url is not None else ""
    body = f"Closes #{run.ticket}\n\n{pr_body}\n{link}"
    title = output.get("pr_title", "")
    effects: list[Effect] = []
    if open_pr is None:
        effects.append(CreatePullRequest(branch=run.branch, title=title, body=body))
    elif run.last_run:
        effects.append(EditPullRequest(branch=run.branch, title=title, body=body))
    # Only the last run hands the PR on, so an incomplete spec stays a draft.
    if not run.last_run:
        return effects
    if output["needs_dut_run"]:
        label = needs_car(output.get("car_variant", ""))
        effects.append(EditPullRequestLabels(branch=run.branch, add=(label,)))
    else:
        effects.append(MarkPullRequestReady(branch=run.branch))
    return effects


def _needs_car(output: Mapping[str, Any], run: PublishedAfkRun) -> list[Effect]:
    body = CommentBody(
        summary="Finding the fix needs the car, so this AFK run pushed nothing.",
        reason=output.get("needs_car_reason", ""),
        covered=already_covered(output),
    ).render()
    return [
        EditLabels(
            number=run.worked_ticket,
            add=(needs_car(output.get("car_variant", "")),),
        ),
        Comment(number=run.worked_ticket, body=body),
    ]


def _spec_gap(output: Mapping[str, Any], run: PublishedAfkRun) -> list[Effect]:
    body = CommentBody(
        summary="Spec gap found by an AFK agent session while working this ticket.",
        details=output.get("spec_gaps", ""),
        covered=already_covered(output),
    ).render()
    return [
        EditLabels(
            number=run.worked_ticket,
            add=("needs-triage",),
            remove=("ready-for-agent",),
        ),
        Comment(number=run.worked_ticket, body=body),
    ]


def plan(
    output: Mapping[str, Any], run: PublishedAfkRun, open_pr: str | None
) -> list[Effect]:
    """Return the writes that publish the agent's work, or hand its ticket on."""
    match output["outcome"]:
        case "needs_car":
            return _needs_car(output, run)
        case "spec_gap":
            return _spec_gap(output, run)
        case "done":
            push = PushBranch(repository=run.repository, branch=run.branch)
            return [push, *pull_request(output, run, open_pr)]
        case outcome:
            msg = f"Unknown outcome: {outcome}"
            raise ValueError(msg)


def open_pull_request(response: list[dict[str, Any]]) -> str | None:
    """Return the URL of the branch's open PR from `gh pr list`."""
    return str(response[0]["url"]) if response else None


def read_open_pull_request(
    gh: Runner, env: Mapping[str, str], branch: str
) -> str | None:
    """Return the URL of `branch`'s open PR, if it has one."""
    args = ["pr", "list", "--head", branch, "--state", "open", "--json", "url"]
    return open_pull_request(json.loads(run_gh(gh, env, Token.APP, args)))
