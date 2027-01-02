"""Decide what publishes an agent's work on a ticket, or hands the ticket on."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, assert_never

from afk.agent import already_covered
from afk.agent_output import (
    Done,
    NeedsCar,
    PrBody,
    PrText,
    ReportedFollowUps,
    SpecGap,
    TicketRunOutput,
)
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
class PublishedWork:
    """The work that is published, and the URL of its AFK run, if one did it."""

    repository: str
    ticket: int
    worked_ticket: int
    branch: str
    last_run: bool
    url: str | None


def _render_pr_body(body: PrBody) -> str:
    """Render the sections' content as the pr skill's template."""
    parts = [
        "## Summary",
        body.summary,
        "## Evidence",
        f"**Before:** {body.before}",
        f"**After:** {body.after}",
        "## Merge Danger",
        f"**Door:** {body.door}",
        body.door_note,
        f"**Blast Radius:** {body.blast_radius}",
        body.blast_radius_note,
    ]
    return "\n\n".join(part for part in parts if part)


def pull_request(
    pr: PrText, dut_run: str | None, run: PublishedWork, open_pr: str | None
) -> list[Effect]:
    """Return the writes, after the push, that open the PR or hand it on."""
    link = f"\n[AFK run]({run.url})\n" if run.url is not None else ""
    body = f"Closes #{run.ticket}\n\n{_render_pr_body(pr.body)}\n{link}"
    effects: list[Effect] = []
    if open_pr is None:
        effects.append(CreatePullRequest(branch=run.branch, title=pr.title, body=body))
    elif run.last_run:
        effects.append(EditPullRequest(branch=run.branch, title=pr.title, body=body))
    # Only the last run hands the PR on, so an incomplete spec stays a draft.
    if not run.last_run:
        return effects
    if dut_run is not None:
        label = needs_car(dut_run)
        effects.append(EditPullRequestLabels(branch=run.branch, add=(label,)))
    else:
        effects.append(MarkPullRequestReady(branch=run.branch))
    return effects


def _needs_car(
    outcome: NeedsCar, reported_follow_ups: ReportedFollowUps, run: PublishedWork
) -> list[Effect]:
    body = CommentBody(
        summary="Finding the fix needs the car, so this AFK run pushed nothing.",
        reason=outcome.reason,
        covered=already_covered(reported_follow_ups),
    ).render()
    return [
        EditLabels(
            number=run.worked_ticket,
            add=(needs_car(outcome.car_variant),),
        ),
        Comment(number=run.worked_ticket, body=body),
    ]


def spec_gap(
    outcome: SpecGap, reported_follow_ups: ReportedFollowUps, run: PublishedWork
) -> list[Effect]:
    """Return the writes that hand the ticket back to triage with its questions."""
    body = CommentBody(
        summary="Spec gap found by an AFK agent session while working this ticket.",
        details=outcome.spec_gaps,
        covered=already_covered(reported_follow_ups),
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
    output: TicketRunOutput, run: PublishedWork, open_pr: str | None
) -> list[Effect]:
    """Return the writes that publish the agent's work, or hand its ticket on."""
    match output.outcome:
        case NeedsCar() as outcome:
            return _needs_car(outcome, output.reported_follow_ups, run)
        case SpecGap() as outcome:
            return spec_gap(outcome, output.reported_follow_ups, run)
        case Done(pr=pr, dut_run=dut_run):
            push = PushBranch(repository=run.repository, branch=run.branch)
            return [push, *pull_request(pr, dut_run, run, open_pr)]
        case outcome:
            assert_never(outcome)


def open_pull_request(response: list[dict[str, Any]]) -> str | None:
    """Return the URL of the branch's open PR from `gh pr list`."""
    return str(response[0]["url"]) if response else None


def read_open_pull_request(
    gh: Runner, env: Mapping[str, str], branch: str
) -> str | None:
    """Return the URL of `branch`'s open PR, if it has one."""
    args = ["pr", "list", "--head", branch, "--state", "open", "--json", "url"]
    return open_pull_request(json.loads(run_gh(gh, env, Token.APP, args)))
