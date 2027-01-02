"""Find and fix a needs-car ticket: its refusals, its prompt and its writes."""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import assert_never

from afk import ticket_publish
from afk.agent_output import (
    CAR_TICKET,
    Blocked,
    CarTicketOutput,
    DutRun,
    Fixed,
    ReportedFollowUps,
    SpecGap,
)
from afk.car_agent import Checkout
from afk.car_agent_session.dut_run import check_runs, failing_suites, pass_refusal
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
    CommentPullRequest,
    EditLabels,
    EditPullRequestLabels,
    Effect,
    PushBranch,
)
from afk.finish import close_child_ticket, stop, stop_spec
from afk.github import Token, run_gh, text
from afk.labels import CAR_VARIANT, Label, needs_car
from afk.pr_check import Refusal
from afk.runner import Runner
from afk.sandbox_receive import block
from afk.ticket_check import TicketReads, check, read_ticket_reads
from afk.ticket_publish import PublishedWork, read_open_pull_request


@dataclass(frozen=True)
class WorkedTicket:
    """The ticket that a session works, its branch, and its spec for a child ticket."""

    repository: str
    number: int
    branch: str
    spec: int | None = None
    last_run: bool = True

    @property
    def labelled(self) -> int:
        """The spec of a child ticket, or the ticket itself, as in an AFK run."""
        return self.spec or self.number


def _ticket_refusal(reads: TicketReads) -> str | None:
    ticket = reads.ticket
    needed = (needs_car(CAR_VARIANT), "ready-for-agent")
    checks = [
        (not ticket.open, "this ticket is closed."),
        (
            bool(reads.child_tickets),
            "this ticket is a spec. Name its next child ticket instead.",
        ),
        *(
            (n not in ticket.labels, f"this ticket is not labelled `{n}`.")
            for n in needed
        ),
        *((n in ticket.labels, f"this ticket is labelled `{n}`.") for n in Label),
        (
            ticket.open_blocking_tickets > 0,
            "this ticket has an open blocking ticket.",
        ),
        *(
            (True, f"PR {url} already targets this ticket.")
            for url in reads.closing_pull_requests
        ),
    ]
    return next((reason for refused, reason in checks if refused), None)


def _child_ticket(
    repository: str, number: int, spec: TicketReads
) -> WorkedTicket | Refusal:
    """Return the child ticket if `spec`'s next AFK run would take it, or a refusal."""
    name = f"its spec #{spec.ticket.number}"
    for label in (Label.IN_PROGRESS, Label.QUEUED):
        if label in spec.ticket.labels:
            return Refusal(f"{name} is labelled `{label}`.")
    result = check("", spec)
    if result.refusal is not None:
        return Refusal(f"an AFK run on {name} would be refused.\n\n{result.refusal}")
    if result.branch is None or result.child_ticket != number:
        return Refusal(f"#{result.child_ticket} is the next child ticket of {name}.")
    return WorkedTicket(
        repository, number, result.branch, spec.ticket.number, result.last_run
    )


def choose(
    repository: str, reads: TicketReads, spec: TicketReads | None, now: datetime
) -> WorkedTicket | Refusal:
    """Return the ticket with the branch of its fix, or why the session refuses it."""
    number = reads.ticket.number
    refusal = _ticket_refusal(reads)
    if refusal is not None:
        return Refusal(refusal)
    if spec is not None:
        return _child_ticket(repository, number, spec)
    branch = f"car-agent/issue-{number}-{now:%Y%m%d-%H%M%S}"
    return WorkedTicket(repository, number, branch)


def _stop_spec(spec: int, child_ticket: int, reason: str) -> list[Effect]:
    then = f"Start a car agent session on #{child_ticket} to resume it."
    return stop_spec(spec, child_ticket, reason, then)


def _stopped(ticket: WorkedTicket, summary: str, reason: str) -> list[Effect]:
    if ticket.spec is not None:
        return _stop_spec(ticket.spec, ticket.number, reason)
    retry = "Remove `afk:blocked` for a car agent session to take this ticket again."
    return stop(ticket.number, summary, reason, retry)


def _not_fixed(
    ticket: WorkedTicket,
    runs: Sequence[DutRun],
    reported_follow_ups: ReportedFollowUps,
    reason: str,
) -> list[Effect]:
    failing = failing_suites(runs)
    if failing:
        reason = f"{reason} Suites that failed in the last DUT run: "
        reason += f"{', '.join(failing)}."
    covered = covered_follow_ups(reported_follow_ups)
    comments = [Comment(number=ticket.number, body=covered)] if covered else []
    summary = "The car agent session could not fix this ticket"
    return [*comments, *_stopped(ticket, summary, reason)]


def _spec_gap(
    ticket: WorkedTicket,
    run: PublishedWork,
    outcome: SpecGap,
    reported_follow_ups: ReportedFollowUps,
) -> list[Effect]:
    effects = ticket_publish.spec_gap(outcome, reported_follow_ups, run)
    if ticket.spec is None:
        return effects
    reason = "It has a spec gap, whose questions are on it."
    # Until it is triaged, the child ticket lacks the ready-for-agent that it needs.
    then = (
        f"Triage #{ticket.number}, then start a car agent session on it to resume it."
    )
    return [*effects, *stop_spec(ticket.spec, ticket.number, reason, then)]


def _implemented(ticket: WorkedTicket, sha: str) -> list[Effect]:
    """Return the writes that end a child ticket, and continue or finish its spec."""
    if ticket.spec is None:
        return []
    effects: list[Effect] = [
        close_child_ticket(ticket.number, sha),
        EditLabels(number=ticket.spec, remove=(Label.BLOCKED,)),
    ]
    if not ticket.last_run:
        body = CommentBody(
            summary=f"A car agent session implemented child ticket #{ticket.number}.",
            next_step="Comment `/afk implement` to continue with the next child "
            "ticket.",
        ).render()
        effects.append(Comment(number=ticket.spec, body=body))
    return effects


def plan(
    ticket: WorkedTicket,
    received: Received,
    output: CarTicketOutput,
    open_pr: str | None,
) -> Plan:
    """Return the writes that end the ticket's work, from the agent's output."""
    run = PublishedWork(
        repository=ticket.repository,
        ticket=ticket.labelled,
        worked_ticket=ticket.number,
        branch=ticket.branch,
        last_run=ticket.last_run,
        url=None,
    )
    reported_follow_ups = output.reported_follow_ups
    issues = follow_ups(ticket.number, reported_follow_ups)
    match output.outcome:
        case SpecGap() as outcome:
            gap = _spec_gap(ticket, run, outcome, reported_follow_ups)
            return Plan(None, [*issues, *gap])
        case Blocked(reason=reason, dut_runs=runs):
            blocked = _not_fixed(ticket, runs, reported_follow_ups, reason)
            return Plan(None, [*issues, *blocked])
        case Fixed() as fixed:
            pass
        case outcome:
            assert_never(outcome)
    if received.added:
        refusal = pass_refusal(received.tip, fixed.dut_runs)
    else:
        refusal = "The agent reported a fix, but it committed nothing."
    if refusal is not None:
        blocked = _not_fixed(ticket, fixed.dut_runs, reported_follow_ups, refusal)
        return Plan(None, [*issues, *blocked])
    covered = covered_follow_ups(reported_follow_ups)
    # An earlier last run may have left the spec's PR waiting for a DUT run.
    label = needs_car(CAR_VARIANT)
    waiting = ticket.last_run and open_pr is not None
    return Plan(
        PushBranch(repository=ticket.repository, branch=ticket.branch),
        [
            *check_runs(fixed.dut_runs, received.added),
            *(
                [EditPullRequestLabels(branch=ticket.branch, remove=(label,))]
                if waiting
                else []
            ),
            *ticket_publish.pull_request(fixed.pr, None, run, open_pr),
            *issues,
            *(
                [CommentPullRequest(branch=ticket.branch, body=covered)]
                if covered
                else []
            ),
            *_implemented(ticket, received.tip),
        ],
    )


@dataclass(frozen=True)
class TicketTarget:
    """A needs-car ticket, as a session works it."""

    ticket: WorkedTicket
    checkout: Checkout
    url: str
    conversation: str
    spec_conversation: str | None
    head_owner = "branch"
    runs_skills = True
    output_kind = CAR_TICKET

    @property
    def labelled(self) -> int:
        """The spec of a child ticket, or the ticket itself."""
        return self.ticket.labelled

    @property
    def prompt(self) -> str:
        """The agent's prompt."""
        spec = ""
        if self.spec_conversation is not None:
            spec = render(
                "spec_prompt.md",
                spec=self.ticket.spec,
                conversation=self.spec_conversation,
            )
        return render(
            "ticket_prompt.md",
            url=self.url,
            number=self.ticket.number,
            repository=self.ticket.repository,
            branch=self.checkout.branch,
            commit=self.checkout.commit,
            ticket=self.conversation,
            spec=spec,
        )

    def failed(self, summary: str, reason: str, /) -> list[Effect]:
        """Return the writes that block the ticket, or its spec."""
        return _stopped(self.ticket, f"{summary} this ticket", reason)

    def refused(self, reason: str, /) -> list[Effect]:
        """Return the writes that block the ticket, or its spec, after a refusal."""
        if self.ticket.spec is None:
            return block(self.ticket.number, reason)
        return _stop_spec(self.ticket.spec, self.ticket.number, reason)

    def plan(
        self,
        gh: Runner,
        env: Mapping[str, str],
        received: Received,
        output: CarTicketOutput,
        /,
    ) -> Plan:
        """Return the writes that the agent's structured output leads to."""
        open_pr = read_open_pull_request(gh, env, self.ticket.branch)
        return plan(self.ticket, received, output, open_pr)


def _read_commit(gh: Runner, env: Mapping[str, str], branch: str) -> str | None:
    """Return the commit at the head of `branch`, if GitHub holds it."""
    # Matches by prefix and answers an empty list, where a single ref answers 404.
    endpoint = f"repos/{env['GH_REPO']}/git/matching-refs/heads/{branch}"
    refs = json.loads(run_gh(gh, env, Token.APP, ["api", endpoint]))
    commits = [r["object"]["sha"] for r in refs if r["ref"] == f"refs/heads/{branch}"]
    return text(commits[0]) if commits else None


def _read_checkout(gh: Runner, env: Mapping[str, str], branch: str) -> Checkout:
    for source in (branch, "main"):
        commit = _read_commit(gh, env, source)
        if commit is not None:
            return Checkout(source, commit, branch)
    msg = f"GitHub holds neither {branch} nor main."
    raise SystemExit(msg)


def _read_conversation(gh: Runner, env: Mapping[str, str], number: int) -> str:
    args = ["issue", "view", str(number), "--json", "title,body,comments"]
    return conversation(json.loads(run_gh(gh, env, Token.APP, args)))


def read_ticket(
    gh: Runner, env: Mapping[str, str], number: int, now: datetime
) -> TicketTarget:
    """Return the ticket, or exit with why the session refuses it."""
    # An AFK run's check reads with the workflow's token, which a session lacks.
    check_env = {**env, Token.WORKFLOW: env[Token.APP]}
    reads = read_ticket_reads(gh, check_env, number)
    parent = reads.ticket.parent
    spec = None if parent is None else read_ticket_reads(gh, check_env, parent)
    match choose(env["GH_REPO"], reads, spec, now):
        case Refusal(body=body):
            msg = f"Refused to run: {body}"
            raise SystemExit(msg)
        case WorkedTicket() as ticket:
            pass
        case decision:
            assert_never(decision)
    return TicketTarget(
        ticket,
        _read_checkout(gh, env, ticket.branch),
        reads.ticket.url,
        _read_conversation(gh, env, number),
        None if parent is None else _read_conversation(gh, env, parent),
    )
