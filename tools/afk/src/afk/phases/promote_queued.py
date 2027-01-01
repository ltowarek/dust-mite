"""Promote the queued tickets and specs that a closed blocking ticket unblocks."""

import json
import logging
import re
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from afk.comment import CommentBody
from afk.effects import (
    Comment,
    DispatchWorkflow,
    EditLabels,
    Effect,
    React,
    Reaction,
    Unreact,
)
from afk.github import Token, read_own_reaction, run_gh
from afk.labels import Label
from afk.runner import Runner
from afk.writer import Writer

logger = logging.getLogger(__name__)
_COMMAND_MARKER = re.compile(r"<!-- afk-command: ([0-9]*) -->")
_BLOCKING_QUERY = """
query($owner: String!, $repo: String!, $number: Int!) {
  repository(owner: $owner, name: $repo) {
    issue(number: $number) {
      blocking(first: 100) {
        nodes {
          number
          state
          repository { nameWithOwner }
          parent { number labels(first: 100) { nodes { name } } }
          labels(first: 100) { nodes { name } }
          blockedBy(first: 100) { nodes { state } }
        }
      }
    }
  }
}
"""


@dataclass(frozen=True)
class Promotion:
    """A ticket or spec to start an AFK run on."""

    number: int


@dataclass(frozen=True)
class ChildTicketRefusal:
    """A queued child ticket, which runs only through its spec."""

    number: int
    parent: int


def _labels(node: dict[str, Any]) -> set[str]:
    return {label["name"] for label in node["labels"]["nodes"]}


def _waiting(labels: set[str]) -> bool:
    return Label.QUEUED in labels and Label.IN_PROGRESS not in labels


def _decide(node: dict[str, Any]) -> Promotion | ChildTicketRefusal | None:
    unblocked = all(b["state"] != "OPEN" for b in node["blockedBy"]["nodes"])
    parent = node["parent"]
    if _waiting(_labels(node)):
        if parent is not None:
            return ChildTicketRefusal(number=node["number"], parent=parent["number"])
        return Promotion(number=node["number"]) if unblocked else None
    if parent is not None and _waiting(_labels(parent)) and unblocked:
        return Promotion(number=parent["number"])
    return None


def select(
    response: dict[str, Any], repository: str
) -> list[Promotion | ChildTicketRefusal]:
    """Return each queued ticket or spec that the blocking ticket unblocks, once."""
    nodes = response["data"]["repository"]["issue"]["blocking"]["nodes"]
    selected: dict[int, Promotion | ChildTicketRefusal] = {}
    for node in nodes:
        if node["state"] != "OPEN" or node["repository"]["nameWithOwner"] != repository:
            continue
        decision = _decide(node)
        if decision is not None:
            selected.setdefault(decision.number, decision)
    return [selected[number] for number in sorted(selected)]


def command_id(pages: list[list[dict[str, Any]]], bot_id: int) -> str | None:
    """Return the AFK command id from the App's latest queued comment."""
    found = None
    for posted in (posted for page in pages for posted in page):
        match = _COMMAND_MARKER.search(posted["body"])
        if posted["user"]["id"] == bot_id and match is not None:
            command = match.group(1)
            found = command if isinstance(command, str) and command else None
    return found


def _refuse(
    refusal: ChildTicketRefusal, command_id: str | None, eyes_reaction_id: int | None
) -> list[Effect]:
    """Block a child ticket, then replace the App's 👀 on its command with 😕."""
    parent = refusal.parent
    effects: list[Effect] = [
        EditLabels(number=refusal.number, add=(Label.BLOCKED,), remove=(Label.QUEUED,)),
        Comment(
            number=refusal.number,
            body=CommentBody(
                summary="Refused to promote: this ticket is a child ticket of "
                f"#{parent}, and child tickets run only through their spec.",
                next_step=f"Comment `/afk implement` on #{parent} instead.",
            ).render(),
        ),
    ]
    if command_id is not None and eyes_reaction_id is not None:
        effects += [
            React(comment_id=int(command_id), content=Reaction.CONFUSED),
            Unreact(comment_id=int(command_id), reaction_id=eyes_reaction_id),
        ]
    return effects


def _promote(
    promotion: Promotion, command_id: str | None, blocking_ticket: int
) -> list[Effect]:
    inputs = {"number": str(promotion.number)}
    if command_id is not None:
        inputs["comment-id"] = command_id
    # Dispatch first: a failed dispatch leaves the ticket queued, not stale in progress.
    return [
        DispatchWorkflow(workflow="afk-run.yml", inputs=inputs),
        EditLabels(
            number=promotion.number, add=(Label.IN_PROGRESS,), remove=(Label.QUEUED,)
        ),
        Comment(
            number=promotion.number,
            body=CommentBody(
                summary=f"Unblocked by #{blocking_ticket} closing; promoted from "
                f"`{Label.QUEUED}` to `{Label.IN_PROGRESS}`."
            ).render(),
        ),
    ]


def _effects(
    selected: Promotion | ChildTicketRefusal,
    command_id: str | None,
    eyes_reaction_id: int | None,
    blocking_ticket: int,
) -> list[Effect]:
    match selected:
        case ChildTicketRefusal():
            return _refuse(selected, command_id, eyes_reaction_id)
        case Promotion():
            return _promote(selected, command_id, blocking_ticket)


def plan(
    selection: list[Promotion | ChildTicketRefusal],
    command_ids: Mapping[int, str | None],
    eyes_reaction_ids: Mapping[int, int | None],
    blocking_ticket: int,
) -> list[Effect]:
    """Return the writes for each selected ticket or spec, in order.

    `command_ids` maps a ticket to its AFK command, and `eyes_reaction_ids` maps a
    refused ticket to the id of the App's eyes reaction on that command.
    """
    effects: list[Effect] = []
    for selected in selection:
        number = selected.number
        effects += _effects(
            selected,
            command_ids.get(number),
            eyes_reaction_ids.get(number),
            blocking_ticket,
        )
    return effects


def _read_eyes_reaction_id(
    gh: Runner, env: Mapping[str, str], comment_id: int
) -> int | None:
    """Return the id of the App's 👀 on a command, or None when the read fails.

    A failed read, such as on a deleted command, must not stop the other
    tickets' promotions, which no later event would start.
    """
    try:
        return read_own_reaction(gh, env, comment_id, Reaction.EYES)
    except subprocess.CalledProcessError:
        logger.warning("Could not read the App's eyes on comment %s", comment_id)
        return None


def run(gh: Runner, env: Mapping[str, str], writer: Writer) -> None:
    """Read the blocking ticket's blocked tickets, then promote or refuse them."""
    repository = env["GH_REPO"]
    blocking_ticket = int(env["AFK_BLOCKING_TICKET"])
    owner, name = repository.split("/")
    blocking = run_gh(
        gh,
        env,
        Token.WORKFLOW,
        [
            "api",
            "graphql",
            "-f",
            f"query={_BLOCKING_QUERY}",
            "-f",
            f"owner={owner}",
            "-f",
            f"repo={name}",
            "-F",
            f"number={blocking_ticket}",
        ],
    )
    selection = select(json.loads(blocking), repository)
    logger.info("Selected: %s", selection)
    command_ids: dict[int, str | None] = {}
    eyes_reaction_ids: dict[int, int | None] = {}
    for selected in selection:
        number = selected.number
        endpoint = f"repos/{repository}/issues/{number}/comments?per_page=100"
        pages = json.loads(
            run_gh(gh, env, Token.WORKFLOW, ["api", "--paginate", "--slurp", endpoint])
        )
        found = command_id(pages, int(env["AFK_BOT_ID"]))
        command_ids[number] = found
        match selected:
            case ChildTicketRefusal() if found is not None:
                eyes_reaction_ids[number] = _read_eyes_reaction_id(gh, env, int(found))
            case _:
                pass
    for effect in plan(selection, command_ids, eyes_reaction_ids, blocking_ticket):
        writer.write(effect)
