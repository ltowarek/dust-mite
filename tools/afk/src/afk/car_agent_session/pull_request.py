"""Give a needs-car PR its DUT run: its refusals, its prompt and its writes."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, assert_never

from afk import pr_check
from afk.car_agent import Checkout
from afk.car_agent_session.dut_run import check_runs, pass_refusal
from afk.car_agent_session.target import (
    Plan,
    Received,
    conversation,
    covered_follow_ups,
    follow_ups,
    hand_over_prompt,
    read_package_file,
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


def _reported(pr: PullRequest, output: Mapping[str, Any]) -> list[Effect]:
    """Return the follow-up tickets, and the comment that lists those covered."""
    covered = covered_follow_ups(output)
    comments = [Comment(number=pr.number, body=covered)] if covered else []
    return [*follow_ups(pr.number, output), *comments]


def _blocked(pr: PullRequest, summary: str, reason: str) -> list[Effect]:
    retry = "Remove `afk:blocked` for a car agent session to take this PR again."
    return stop(pr.number, summary, reason, retry)


def _passed(
    worked: WorkedPullRequest, runs: list[Mapping[str, Any]], reported: list[Effect]
) -> Plan:
    pr = worked.pr
    push = PushBranch(repository=worked.repository, branch=pr.branch, lease=pr.head_sha)
    return Plan(
        push if worked.tip != pr.head_sha else None,
        [
            *check_runs(runs, {pr.head_sha, *worked.added}),
            *reported,
            EditLabels(number=pr.number, remove=(needs_car(CAR_VARIANT),)),
            MarkPullRequestReady(branch=pr.branch),
        ],
    )


def _not_passed(
    pr: PullRequest, runs: list[Mapping[str, Any]], reported: list[Effect], reason: str
) -> Plan:
    summary = "The car agent session could not make this PR pass its DUT run"
    return Plan(
        None,
        [
            *check_runs(runs, {pr.head_sha}),
            *reported,
            *_blocked(pr, summary, reason),
        ],
    )


def _spec_gap(pr: PullRequest, reported: list[Effect], spec_gaps: str) -> Plan:
    summary = "Spec gap found by an AFK agent session while working this PR."
    body = CommentBody(summary=summary, details=spec_gaps).render()
    return Plan(
        None,
        [
            *reported,
            EditLabels(number=pr.number, add=(Label.BLOCKED,)),
            Comment(number=pr.number, body=body),
        ],
    )


def plan(worked: WorkedPullRequest, output: Mapping[str, Any]) -> Plan:
    """Return the writes that end the PR's work, from the agent's structured output."""
    reported = _reported(worked.pr, output)
    if output["outcome"] == "spec_gap":
        return _spec_gap(worked.pr, reported, output["spec_gaps"])
    runs = output["dut_runs"]
    if output["outcome"] == "blocked":
        return _not_passed(worked.pr, runs, reported, output["reason"])
    refusal = pass_refusal(worked.tip, runs)
    if refusal is not None:
        return _not_passed(worked.pr, runs, reported, refusal)
    return _passed(worked, runs, reported)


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

    @property
    def checkout(self) -> Checkout:
        """The PR's branch at the head that the session read."""
        return Checkout(self.pr.branch, self.pr.head_sha, self.pr.branch)

    @property
    def labelled(self) -> int:
        """The PR itself."""
        return self.pr.number

    @property
    def schema(self) -> str:
        """The JSON schema of the agent's structured output."""
        return read_package_file("pull_request_output.schema.json")

    def prompt(self, python: str) -> str:
        """Return the agent's prompt, whose hand-over runs `python`."""
        return render(
            "pull_request_prompt.md",
            number=self.pr.number,
            repository=self.repository,
            branch=self.pr.branch,
            head=self.pr.head_sha,
            pull_request=self.conversation,
            hand_over=hand_over_prompt(self.schema, python),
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
        output: Mapping[str, Any],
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
