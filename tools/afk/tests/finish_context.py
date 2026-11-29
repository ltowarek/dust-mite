"""The finish job's needs context, and the writes, that the finish tests share."""

from typing import Any

from afk.effects import Comment, EditLabels

__test__ = False

# Joins a job and its step in a failure reason.
SEP = " \N{SINGLE RIGHT-POINTING ANGLE QUOTATION MARK} "
RUN_URL = "https://github.com/owner/repo/actions/runs/99"
RUN_LINE = f"\n\n**Run:** {RUN_URL}"
BLOCK = EditLabels(number=12, add=("afk:blocked",))
UNBLOCK = EditLabels(number=12, remove=("afk:blocked",))
RELEASE = EditLabels(number=12, remove=("afk:in-progress",))


def make_needs_context(
    agent_job: str,
    check: dict[str, str] | None = None,
    agent: dict[str, str] | None = None,
    publish: dict[str, str] | None = None,
    agent_result: str = "success",
) -> dict[str, Any]:
    """Return a finish job's `needs` context, whose `agent_job` runs the agent."""
    # The publish job runs only after the agent's job succeeds.
    publish_result = "success" if agent_result == "success" else "skipped"
    return {
        "check": {"result": "success", "outputs": check or {}},
        agent_job: {"result": agent_result, "outputs": agent or {}},
        "publish": {"result": publish_result, "outputs": publish or {}},
    }


def make_failure_report(
    text: str, reason: str, command: str = "/afk implement"
) -> Comment:
    """Return the comment that reports a failure on #12."""
    return Comment(
        number=12,
        body=f"{text}.\n\n**Reason:** {reason}\n\nComment `{command}` to retry.\n",
    )


def make_posted_body(comment: Comment) -> str:
    """Return the body that the writer posts for `comment`, with its run line."""
    return comment.body.removesuffix("\n") + RUN_LINE
