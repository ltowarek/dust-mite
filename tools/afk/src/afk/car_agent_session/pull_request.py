"""Give a needs-car PR its DUT run: its refusals, its prompt and its writes."""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, assert_never

from afk import pr_check
from afk.agent_output import (
    CAR_PULL_REQUEST,
    Blocked,
    CarPullRequestOutput,
    DutRun,
    Passed,
    ReportedFollowUps,
    SpecGap,
)
from afk.car_agent import Checkout
from afk.car_agent_session.dut_run import check_runs, pass_refusal
from afk.car_agent_session.target import (
    Plan,
    Received,
    conversation,
    covered_follow_ups,
    follow_ups,
    render,
)
from afk.comment import CommentBody
from afk.effects import (
    Comment,
    EditLabels,
    Effect,
    MarkPullRequestReady,
    PushBranch,
)
from afk.finish import stop
from afk.github import PullRequest, Token, run_gh
from afk.labels import CAR_VARIANT, Label, needs_car
from afk.pr_check import Refusal, Target
from afk.runner import Runner
from afk.sandbox_receive import block


@dataclass(frozen=True)
class WorkedPullRequest:
    """The PR that the agent worked, its last commit, and the commits that it added."""

    pr: PullRequest
    repository: str
    tip: str
    added: frozenset[str]


def _follow_up_effects(
    pr: PullRequest, reported_follow_ups: ReportedFollowUps
) -> list[Effect]:
    """Return the follow-up tickets, and the comment that lists those covered."""
    covered = covered_follow_ups(reported_follow_ups)
    comments = [Comment(number=pr.number, body=covered)] if covered else []
    return [*follow_ups(pr.number, reported_follow_ups), *comments]


def _blocked(pr: PullRequest, summary: str, reason: str) -> list[Effect]:
    retry = "Remove `afk:blocked` for a car agent session to take this PR again."
    return stop(pr.number, summary, reason, retry)


def _passed(
    worked: WorkedPullRequest, runs: Sequence[DutRun], follow_up_effects: list[Effect]
) -> Plan:
    pr = worked.pr
    push = PushBranch(repository=worked.repository, branch=pr.branch, lease=pr.head_sha)
    return Plan(
        push if worked.tip != pr.head_sha else None,
        [
            *check_runs(runs, {pr.head_sha, *worked.added}),
            *follow_up_effects,
            EditLabels(number=pr.number, remove=(needs_car(CAR_VARIANT),)),
            MarkPullRequestReady(branch=pr.branch),
        ],
    )


def _not_passed(
    pr: PullRequest,
    runs: Sequence[DutRun],
    follow_up_effects: list[Effect],
    reason: str,
) -> Plan:
    summary = "The car agent session could not make this PR pass its DUT run"
    return Plan(
        None,
        [
            *check_runs(runs, {pr.head_sha}),
            *follow_up_effects,
            *_blocked(pr, summary, reason),
        ],
    )


def _spec_gap(pr: PullRequest, follow_up_effects: list[Effect], spec_gaps: str) -> Plan:
    summary = "Spec gap found by an AFK agent session while working this PR."
    body = CommentBody(summary=summary, details=spec_gaps).render()
    return Plan(
        None,
        [
            *follow_up_effects,
            EditLabels(number=pr.number, add=(Label.BLOCKED,)),
            Comment(number=pr.number, body=body),
        ],
    )


def plan(worked: WorkedPullRequest, output: CarPullRequestOutput) -> Plan:
    """Return the writes that end the PR's work, from the agent's structured output."""
    follow_up_effects = _follow_up_effects(worked.pr, output.reported_follow_ups)
    match output.outcome:
        case SpecGap(spec_gaps=spec_gaps):
            return _spec_gap(worked.pr, follow_up_effects, spec_gaps)
        case Blocked(reason=reason, dut_runs=runs):
            return _not_passed(worked.pr, runs, follow_up_effects, reason)
        case Passed(dut_runs=runs):
            refusal = pass_refusal(worked.tip, runs)
            if refusal is not None:
                return _not_passed(worked.pr, runs, follow_up_effects, refusal)
            return _passed(worked, runs, follow_up_effects)
        case outcome:
            assert_never(outcome)


def _target(view: Mapping[str, Any]) -> PullRequest:
    """Return the PR that `gh pr view` read, or exit with why the session refuses it."""
    labels = {label["name"] for label in view["labels"]}
    stops = [label for label in (Label.BLOCKED, Label.IN_PROGRESS) if label in labels]
    decision = pr_check.check(view, "")
    match decision:
        case Refusal(body=refusal):
            pass
        case Target() if needs_car(CAR_VARIANT) not in labels:
            label = needs_car(CAR_VARIANT)
            refusal = f"Refused to run: this PR is not labelled `{label}`."
        case Target() if stops:
            refusal = f"Refused to run: this PR is labelled `{stops[0]}`."
        case Target(pull_request=pr):
            return pr
        case _:
            assert_never(decision)
    raise SystemExit(refusal)


@dataclass(frozen=True)
class PullRequestTarget:
    """A needs-car PR, as a session works it."""

    pr: PullRequest
    repository: str
    conversation: str
    head_owner = "PR"
    runs_skills = False
    output_kind = CAR_PULL_REQUEST

    @property
    def checkout(self) -> Checkout:
        """The PR's branch at the head that the session read."""
        return Checkout(self.pr.branch, self.pr.head_sha, self.pr.branch)

    @property
    def labelled(self) -> int:
        """The PR itself."""
        return self.pr.number

    @property
    def prompt(self) -> str:
        """The agent's prompt."""
        return render(
            "pull_request_prompt.md",
            number=self.pr.number,
            repository=self.repository,
            branch=self.pr.branch,
            head=self.pr.head_sha,
            pull_request=self.conversation,
        )

    def failed(self, summary: str, reason: str, /) -> list[Effect]:
        """Return the writes that block the PR."""
        return _blocked(self.pr, f"{summary} this PR", reason)

    def refused(self, reason: str, /) -> list[Effect]:
        """Return the writes that block the PR after a refused hand-over."""
        return block(self.pr.number, reason)

    def plan(
        self,
        _gh: Runner,
        _env: Mapping[str, str],
        received: Received,
        output: CarPullRequestOutput,
        /,
    ) -> Plan:
        """Return the writes that the agent's structured output leads to."""
        tip, added = received.tip, received.added
        return plan(WorkedPullRequest(self.pr, self.repository, tip, added), output)


def read_pull_request(
    gh: Runner, env: Mapping[str, str], number: int
) -> PullRequestTarget:
    """Return the PR, or exit with why the session refuses it."""
    prompted = ("labels", "title", "body", "comments", "reviews")
    fields = ",".join((*pr_check.VIEW_FIELDS, *prompted))
    args = ["pr", "view", str(number), "--json", fields]
    view = json.loads(run_gh(gh, env, Token.APP, args))
    return PullRequestTarget(_target(view), env["GH_REPO"], conversation(view))
