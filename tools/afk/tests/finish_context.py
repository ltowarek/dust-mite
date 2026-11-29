"""The finish job's needs context, and the writes, that the finish tests share."""

from typing import Any

from afk.effects import Comment, EditLabels

__test__ = False

# Joins a job and its step in a failure reason.
SEP = " \N{SINGLE RIGHT-POINTING ANGLE QUOTATION MARK} "
RUN_URL = "https://github.com/owner/repo/actions/runs/99"
BLOCK = EditLabels(number=12, add=("afk:blocked",))
UNBLOCK = EditLabels(number=12, remove=("afk:blocked",))
RELEASE = EditLabels(number=12, remove=("afk:in-progress",))


def needs_context(
    check: dict[str, str] | None = None,
    implement: dict[str, str] | None = None,
    publish: dict[str, str] | None = None,
    check_result: str = "success",
    implement_result: str = "success",
) -> dict[str, Any]:
    """Return a finish job's `needs` context, whose `implement` job runs the agent."""
    # The publish job runs only after the implement job succeeds.
    publish_result = "success" if implement_result == "success" else "skipped"
    return {
        "check": {"result": check_result, "outputs": check or {}},
        "implement": {"result": implement_result, "outputs": implement or {}},
        "publish": {"result": publish_result, "outputs": publish or {}},
    }


def failure_report(text: str, reason: str, command: str = "/afk implement") -> Comment:
    """Return the comment that reports a failure on #12."""
    return Comment(
        number=12,
        body=f"{text}.\n\n**Reason:** {reason}\n\n**Run:** {RUN_URL}\n\n"
        f"Comment `{command}` to retry.\n",
    )
