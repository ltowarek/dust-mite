"""Guards whether work on a ticket is refused, queued or goes ahead, and where."""

from dataclasses import replace
from typing import Any

import pytest

from afk.ticket_check import (
    CheckResult,
    Ticket,
    TicketReads,
    blocked_child_tickets,
    check,
    open_blocker_urls,
    open_closing_pull_requests,
    ticket,
)
from tests.tickets import (
    PR_URL,
    URL,
    make_closing_response,
    make_issue,
    make_pr_refusal,
    make_ticket,
)

RUN_ID = "4242"


class TestCheck:
    @pytest.mark.parametrize(
        ("reads", "result"),
        [
            pytest.param(
                TicketReads(make_ticket()),
                CheckResult(url=f"{URL}/7", branch="afk/issue-7-4242", last_run=True),
                id="runs a plain ticket on its own branch in one run",
            ),
            pytest.param(
                TicketReads(make_ticket(blocked_by=1)),
                CheckResult(
                    url=f"{URL}/7",
                    refusal="Refused to run: this ticket has an open blocking "
                    "ticket.\n\nComment `/afk implement` to queue it until its last "
                    "blocking ticket closes.",
                ),
                id="refuses a ticket with an open blocking ticket",
            ),
            pytest.param(
                TicketReads(make_ticket(parent=3, blocked_by=1)),
                CheckResult(
                    url=f"{URL}/7",
                    refusal=(
                        "Refused to run: this ticket is a child ticket of #3, and "
                        "child tickets run only through their spec.\n\n"
                        "Comment `/afk implement` on #3 instead."
                    ),
                    block=True,
                    branch="afk/issue-7-4242",
                    last_run=True,
                ),
                id="refuses and blocks a child ticket even when it is blocked",
            ),
            pytest.param(
                TicketReads(
                    make_ticket(),
                    [make_ticket(8, is_open=False), make_ticket(9, is_open=False)],
                ),
                CheckResult(
                    url=f"{URL}/7",
                    refusal="Refused to run: every child ticket of this spec is "
                    "closed, so there is nothing to implement.",
                ),
                id="refuses a spec whose child tickets are all closed",
            ),
            pytest.param(
                TicketReads(
                    make_ticket(title="Fix the thing"),
                    [
                        make_ticket(8, is_open=False),
                        make_ticket(9, blocked_by=1),
                        make_ticket(10),
                        make_ticket(11),
                    ],
                ),
                CheckResult(
                    url=f"{URL}/7",
                    spec=True,
                    child_ticket=10,
                    child_ticket_url=f"{URL}/10",
                    branch="agent/prd-7-fix-the-thing",
                    last_run=False,
                ),
                id="runs a spec's first unblocked open child ticket on its branch",
            ),
            pytest.param(
                TicketReads(
                    make_ticket(title="Fix the thing"),
                    [make_ticket(8, is_open=False), make_ticket(9)],
                ),
                CheckResult(
                    url=f"{URL}/7",
                    spec=True,
                    child_ticket=9,
                    child_ticket_url=f"{URL}/9",
                    branch="agent/prd-7-fix-the-thing",
                    last_run=True,
                ),
                id="runs a spec's last open child ticket as its last run",
            ),
            pytest.param(
                TicketReads(
                    make_ticket(),
                    [make_ticket(8, blocked_by=1), make_ticket(9, blocked_by=1)],
                    open_blocker_urls={8: [f"{URL}/9"], 9: [f"{URL}/8"]},
                ),
                CheckResult(
                    url=f"{URL}/7",
                    refusal="Refused to run: the open child tickets of this spec "
                    "block only each other, so none can start.\n\n"
                    "Remove a blocking link from the loop, then comment "
                    "`/afk implement` again.",
                    block=True,
                ),
                id="refuses and blocks a spec whose open child tickets block only "
                "each other",
            ),
            pytest.param(
                TicketReads(
                    make_ticket(),
                    [make_ticket(8, blocked_by=1), make_ticket(9, blocked_by=1)],
                    open_blocker_urls={8: [f"{URL}/9"], 9: [f"{URL}/50"]},
                ),
                CheckResult(url=f"{URL}/7", queue=True),
                id="queues a spec whose open child tickets wait on another ticket",
            ),
            pytest.param(
                TicketReads(
                    make_ticket(),
                    closing_pull_requests=[f"{PR_URL}/20", f"{PR_URL}/21"],
                ),
                CheckResult(
                    url=f"{URL}/7",
                    refusal=make_pr_refusal(20),
                    branch="afk/issue-7-4242",
                    last_run=True,
                ),
                id="refuses a ticket that an open PR closes, naming the first",
            ),
            pytest.param(
                TicketReads(
                    make_ticket(),
                    [make_ticket(8, blocked_by=1)],
                    open_blocker_urls={8: [f"{URL}/50"]},
                    closing_pull_requests=[f"{PR_URL}/20"],
                ),
                CheckResult(url=f"{URL}/7", refusal=make_pr_refusal(20), queue=True),
                id="queues and refuses a spec that an open PR closes",
            ),
        ],
    )
    def test_decides_whether_the_run_goes_ahead(
        self, reads: TicketReads, result: CheckResult
    ) -> None:
        assert check(RUN_ID, reads) == result

    def test_runs_a_spec_s_child_ticket_despite_the_spec_s_open_pr(self) -> None:
        reads = TicketReads(
            make_ticket(), [make_ticket(8)], closing_pull_requests=[f"{PR_URL}/20"]
        )

        assert check(RUN_ID, reads).refusal is None

    @pytest.mark.parametrize(
        ("title", "branch"),
        [
            pytest.param(
                "  Run `afk`: the check phase!  ",
                "agent/prd-7-run-afk-the-check-phase",
                id="joins words with one hyphen and trims the ends",
            ),
            pytest.param(
                f"{'x' * 49} yz",
                f"agent/prd-7-{'x' * 49}",
                id="cuts the slug at 50 characters and trims the cut end",
            ),
            pytest.param(
                "Zażółć the Motor",
                "agent/prd-7-za-the-motor",
                id="lowercases the title and drops its non-ASCII letters",
            ),
        ],
    )
    def test_names_a_spec_s_branch_after_its_title(
        self, title: str, branch: str
    ) -> None:
        reads = TicketReads(make_ticket(title=title), [make_ticket(8)])

        assert check(RUN_ID, reads).branch == branch


class TestBlockedChildTickets:
    @pytest.mark.parametrize(
        ("children", "blocked"),
        [
            pytest.param(
                [make_ticket(8, blocked_by=1), make_ticket(9)],
                [],
                id="reads no blockers while an open child ticket is unblocked",
            ),
            pytest.param(
                [
                    make_ticket(8, blocked_by=1),
                    make_ticket(9, is_open=False),
                    make_ticket(10, blocked_by=2),
                ],
                [8, 10],
                id="reads the blockers of every open child ticket when none is "
                "unblocked",
            ),
            pytest.param([], [], id="reads no blockers of a ticket without children"),
        ],
    )
    def test_returns_the_child_tickets_whose_blockers_decide_the_run(
        self, children: list[Ticket], blocked: list[int]
    ) -> None:
        assert blocked_child_tickets(children) == blocked


class TestTicket:
    @pytest.mark.parametrize(
        ("issue", "expected"),
        [
            pytest.param(
                make_issue(8, blocked_by=2, labels=["bug"]),
                replace(make_ticket(8, blocked_by=2), labels=frozenset({"bug"})),
                id="reads an open ticket without a parent, and its labels",
            ),
            pytest.param(
                {
                    **make_issue(9, state="closed"),
                    "parent_issue_url": "https://api.github.com/repos/owner/repo/issues/3",
                },
                make_ticket(9, is_open=False, parent=3),
                id="reads a closed ticket's parent from its URL",
            ),
        ],
    )
    def test_reads_the_ticket_from_the_issues_api(
        self, issue: dict[str, Any], expected: Ticket
    ) -> None:
        assert ticket(issue) == expected


class TestOpenBlockerUrls:
    def test_reads_the_urls_of_the_open_blocking_tickets(self) -> None:
        response = [
            {"html_url": f"{URL}/9", "state": "open"},
            {"html_url": f"{URL}/4", "state": "closed"},
        ]

        assert open_blocker_urls(response) == (f"{URL}/9",)


class TestOpenClosingPullRequests:
    def test_reads_the_urls_of_the_open_closing_pull_requests(self) -> None:
        response = make_closing_response((20, "MERGED"), (21, "OPEN"), (22, "CLOSED"))

        assert open_closing_pull_requests(response) == (f"{PR_URL}/21",)
