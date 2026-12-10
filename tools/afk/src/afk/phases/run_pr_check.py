"""Decide whether an AFK run on a PR refuses or proceeds, and read its conversation."""

import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any, assert_never

from afk import pr_check
from afk.comment import CommentBody
from afk.effects import EditLabels
from afk.github import Token, read_graphql, run_gh
from afk.labels import Label
from afk.pr_check import Refusal, Target
from afk.runner import Runner
from afk.writer import Writer

_REVIEW_THREADS_QUERY = """
query($owner: String!, $repo: String!, $number: Int!) {
  repository(owner: $owner, name: $repo) {
    pullRequest(number: $number) {
      reviewThreads(first: 100) {
        nodes {
          isResolved
          comments(first: 100) {
            nodes { databaseId path line originalLine body author { login } }
          }
        }
      }
    }
  }
}
"""


@dataclass(frozen=True)
class Conversation:
    """The PR's unresolved conversation that the agent acts on."""

    issue_comments: tuple[dict[str, Any], ...] = ()
    review_summaries: tuple[dict[str, Any], ...] = ()
    review_threads: tuple[dict[str, Any], ...] = ()


def _login(author: Mapping[str, str] | None) -> str | None:
    # GitHub returns no author for a deleted account.
    return None if author is None else author["login"]


def _message(comment: Mapping[str, Any]) -> dict[str, Any]:
    return {"author": _login(comment["author"]), "body": comment["body"]}


def _thread(comments: list[dict[str, Any]]) -> dict[str, Any]:
    # A reply goes to a thread's first comment; the REST API rejects replies to replies.
    first = comments[0]
    return {
        "comment_id": first["databaseId"],
        "path": first["path"],
        "line": first["line"] or first["originalLine"],
        "comments": [_message(c) for c in comments],
    }


def conversation(view: Mapping[str, Any], threads: Mapping[str, Any]) -> Conversation:
    """Return the unresolved conversation from `gh pr view` and the threads query."""
    nodes = threads["data"]["repository"]["pullRequest"]["reviewThreads"]["nodes"]
    return Conversation(
        # AFK commands are requests for this run, not feedback to act on.
        issue_comments=tuple(
            _message(c) for c in view["comments"] if not c["body"].startswith("/afk")
        ),
        review_summaries=tuple(
            {"author": _login(r["author"]), "state": r["state"], "body": r["body"]}
            for r in view["reviews"]
            if r["body"]
        ),
        review_threads=tuple(
            _thread(n["comments"]["nodes"]) for n in nodes if not n["isResolved"]
        ),
    )


def check(decision: Target | Refusal, conversation: Conversation) -> Target | Refusal:
    """Pass on the PR's refusal, or refuse a PR with nothing to act on."""
    match decision:
        case Target() if not any(asdict(conversation).values()):
            return Refusal(
                CommentBody(
                    summary="Refused to run: this PR has no unresolved review "
                    "threads, review summaries or top-level comments to act on."
                ).render()
            )
        case Target() | Refusal():
            return decision
        case _:
            assert_never(decision)


def outputs(decision: Target | Refusal, conversation: Conversation) -> dict[str, str]:
    """Return the check job's step outputs, with a go-ahead's conversation as JSON."""
    match decision:
        case Refusal():
            return pr_check.outputs(decision)
        case Target():
            return {
                **pr_check.outputs(decision),
                "conversation": json.dumps(asdict(conversation)),
            }
        case _:
            assert_never(decision)


def run(gh: Runner, env: Mapping[str, str], writer: Writer) -> None:
    """Mark the PR in progress, then decide whether its AFK run goes ahead."""
    number = env["AFK_PR"]
    writer.write(EditLabels(number=int(number), add=(Label.IN_PROGRESS,)))
    view_fields = ",".join((*pr_check.VIEW_FIELDS, "comments", "reviews"))
    view = json.loads(
        run_gh(gh, env, Token.WORKFLOW, ["pr", "view", number, "--json", view_fields])
    )
    threads = read_graphql(gh, env, _REVIEW_THREADS_QUERY, number)
    pr_conversation = conversation(view, threads)
    decision = check(pr_check.check(view, env.get("AFK_HEAD_SHA", "")), pr_conversation)
    for name, value in outputs(decision, pr_conversation).items():
        writer.set_output(name, value)
