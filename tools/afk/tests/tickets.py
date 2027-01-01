"""Tickets, and GitHub's answers about them, that several test modules build."""

from collections.abc import Sequence
from typing import Any

from afk.ticket_check import Ticket

__test__ = False

URL = "https://github.com/owner/repo/issues"
PR_URL = "https://github.com/owner/repo/pull"


def make_ticket(
    number: int = 7,
    *,
    title: str = "Fix the thing",
    is_open: bool = True,
    parent: int | None = None,
    blocked_by: int = 0,
) -> Ticket:
    return Ticket(
        number=number,
        url=f"{URL}/{number}",
        title=title,
        open=is_open,
        parent=parent,
        open_blocking_tickets=blocked_by,
        labels=frozenset(),
    )


def make_issue(
    number: int, *, state: str = "open", blocked_by: int = 0, labels: Sequence[str] = ()
) -> dict[str, Any]:
    return {
        "number": number,
        "html_url": f"{URL}/{number}",
        "title": "Fix the thing",
        "labels": [{"name": label} for label in labels],
        "state": state,
        "issue_dependencies_summary": {"blocked_by": blocked_by},
    }


def make_closing_response(*nodes: tuple[int, str]) -> dict[str, Any]:
    references = {"nodes": [{"url": f"{PR_URL}/{n}", "state": s} for n, s in nodes]}
    return {
        "data": {
            "repository": {"issue": {"closedByPullRequestsReferences": references}}
        }
    }


def make_pr_refusal(number: int) -> str:
    return (
        f"Refused to run: PR {PR_URL}/{number} already targets this ticket.\n\n"
        "Close it first, then comment `/afk implement` again."
    )
