"""Build the text of an AFK App comment in its fixed format."""

from collections.abc import Sequence
from itertools import dropwhile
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
    summary = _trim(sections.get("summary", ""))
    details = _trim(sections.get("details", ""))
    if not (summary or details):
        msg = "A comment needs a summary or details."
        raise ValueError(msg)
    reason = _trim(sections.get("reason", ""))
    covered = sections.get("covered", ())
    parts = [
        summary,
        f"**Reason:** {reason}" if reason else "",
        details,
        "## Follow-ups already covered\n\n" + "\n".join(covered) if covered else "",
        _trim(sections.get("next_step", "")),
        _trim(sections.get("marker", "")),
    ]
    return "\n\n".join(part for part in parts if part)


def _trim(section: str) -> str:
    """Return `section` without its surrounding blank lines, keeping its indent."""
    lines = section.rstrip().splitlines()
    return "\n".join(dropwhile(lambda line: not line.strip(), lines))


def end_with_run_line(text: str, url: str) -> str:
    """Return `text` with `**Run:** <url>` as its last line."""
    return f"{text.rstrip()}\n\n**Run:** {url}"
