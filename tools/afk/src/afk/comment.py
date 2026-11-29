"""Build the text of an AFK App comment in its fixed format."""

from collections.abc import Sequence
from typing import TypedDict, Unpack


class Sections(TypedDict, total=False):
    """A comment's optional sections; it needs a summary or details."""

    summary: str
    reason: str
    details: str
    covered: Sequence[str]
    next_step: str
    marker: str


def comment(**sections: Unpack[Sections]) -> str:
    """Return the given sections in their fixed order, separated by blank lines."""
    summary = sections.get("summary", "")
    details = sections.get("details", "")
    if not (summary or details):
        msg = "A comment needs a summary or details."
        raise ValueError(msg)
    reason = sections.get("reason", "")
    covered = sections.get("covered", ())
    parts = [
        summary,
        f"**Reason:** {reason}" if reason else "",
        details,
        "## Follow-ups already covered\n\n" + "\n".join(covered) if covered else "",
        sections.get("next_step", ""),
        sections.get("marker", ""),
    ]
    return "\n\n".join(part.strip() for part in parts if part)


def end_with_run_line(text: str, url: str) -> str:
    """Return `text` with `**Run:** <url>` as its last line."""
    return f"{text.rstrip()}\n\n**Run:** {url}"
