"""What a car agent session needs to know of the ticket or PR that it works."""

from collections.abc import Mapping
from dataclasses import dataclass
from importlib import resources
from string import Template
from typing import Any, Protocol

from afk.agent import already_covered, follow_up_issues
from afk.car_agent import Checkout
from afk.comment import CommentBody
from afk.effects import CreateIssue, Effect, PushBranch
from afk.github import text
from afk.runner import Runner


@dataclass(frozen=True)
class Received:
    """The agent's last commit, and the commits that it added to its checkout."""

    tip: str
    added: frozenset[str]


@dataclass(frozen=True)
class Plan:
    """The push of the agent's fix, if any, and the writes after it."""

    push: PushBranch | None
    writes: list[Effect]


class SessionTarget(Protocol):
    """The ticket or PR that a session works."""

    @property
    def checkout(self) -> Checkout:
        """The branch and the commit that the agent starts at."""
        ...

    @property
    def labelled(self) -> int:
        """The number that carries the AFK loop's state labels."""
        ...

    @property
    def head_owner(self) -> str:
        """The noun for what the branch's head belongs to."""
        ...

    @property
    def schema(self) -> str:
        """The JSON schema of the agent's structured output."""
        ...

    @property
    def runs_skills(self) -> bool:
        """Whether the agent's prompt names a skill of the skills plugin."""
        ...

    def prompt(self, python: str) -> str:
        """Return the agent's prompt, whose hand-over runs `python`."""
        ...

    def failed(self, summary: str, reason: str, /) -> list[Effect]:
        """Return the writes that block the target; `summary` ends before its kind."""
        ...

    def refused(self, reason: str, /) -> list[Effect]:
        """Return the writes that block the target after a refused hand-over."""
        ...

    def plan(
        self,
        gh: Runner,
        env: Mapping[str, str],
        received: Received,
        output: Mapping[str, Any],
        /,
    ) -> Plan:
        """Return the writes that the agent's structured output leads to."""
        ...


def read_package_file(name: str) -> str:
    """Return the text of this package's file `name`."""
    return resources.files("afk.car_agent_session").joinpath(name).read_text()


def render(template: str, **values: object) -> str:
    """Return this package's file `template` with `values`."""
    return Template(read_package_file(template)).substitute(values).strip()


def hand_over_prompt(schema: str, python: str) -> str:
    """Return the prompt's last section, which ends the agent's work."""
    return render("hand_over_prompt.md", python=python, schema=schema.strip())


def _author(entry: Mapping[str, Any]) -> str:
    # GitHub returns no author for a deleted account.
    login = (entry.get("author") or {}).get("login")
    return text(login) if login else "ghost"


def conversation(view: Mapping[str, Any]) -> str:
    """Return a ticket's or PR's title, body, comments and any reviews."""
    parts = [f"### {view['title']}", view["body"]]
    parts += [
        f"### Comment by {_author(comment)}\n\n{comment['body']}"
        for comment in view["comments"]
    ]
    parts += [
        f"### Review by {_author(review)}: {review['state']}\n\n{review['body']}"
        for review in view.get("reviews", [])
        if review["body"]
    ]
    return "\n\n".join(parts)


def follow_ups(number: int, output: Mapping[str, Any]) -> list[CreateIssue]:
    """Return the follow-up tickets that the agent found while working `number`."""
    worked = f"while working #{number}"
    header = f"> *Follow-up ticket filed by an AFK agent session {worked}.*"
    return follow_up_issues(output, header)


def covered_follow_ups(output: Mapping[str, Any]) -> str:
    """Return the comment that lists the follow-ups already covered, if any."""
    covered = already_covered(output)
    if not covered:
        return ""
    summary = "Follow-ups this car agent session found are already covered."
    return CommentBody(summary=summary, covered=covered).render()
