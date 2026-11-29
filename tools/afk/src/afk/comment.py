"""Build the text of an AFK App comment in its fixed format."""

from dataclasses import dataclass
from itertools import dropwhile


@dataclass(frozen=True)
class CommentBody:
    """A comment's optional sections; it needs a summary or details."""

    summary: str = ""
    reason: str = ""
    details: str = ""
    covered: tuple[str, ...] = ()
    next_step: str = ""
    marker: str = ""

    def __post_init__(self) -> None:
        """Refuse a comment with neither a summary nor details."""
        if not (_trim(self.summary) or _trim(self.details)):
            msg = "A comment needs a summary or details."
            raise ValueError(msg)

    def render(self) -> str:
        """Return the sections in their fixed order, separated by blank lines."""
        reason = _trim(self.reason)
        parts = [
            _trim(self.summary),
            f"**Reason:** {reason}" if reason else "",
            _trim(self.details),
            "## Follow-ups already covered\n\n" + "\n".join(self.covered)
            if self.covered
            else "",
            _trim(self.next_step),
            _trim(self.marker),
        ]
        return "\n\n".join(part for part in parts if part)


def _trim(section: str) -> str:
    lines = section.rstrip().splitlines()
    return "\n".join(dropwhile(lambda line: not line.strip(), lines))


def end_with_run_line(text: str, url: str) -> str:
    """Return `text` with `**Run:** <url>` as its last line."""
    return f"{text.rstrip()}\n\n**Run:** {url}"
