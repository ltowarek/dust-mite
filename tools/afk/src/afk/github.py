"""Run `gh` with a token, the GitHub types and reads phases share, and `gh` writes."""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, assert_never

from afk.effects import (
    CloseIssue,
    Comment,
    CommentPullRequest,
    CreateCheckRun,
    CreateIssue,
    CreatePullRequest,
    CreateReviewComment,
    EditLabels,
    EditPullRequest,
    EditPullRequestLabels,
    IssueWrite,
    MarkPullRequestReady,
    PullRequestWrite,
    React,
    ReplyToReviewComment,
    ReviewWrite,
    Unreact,
)
from afk.runner import Runner


class Token(StrEnum):
    """The environment variable that holds a command's token."""

    APP = "AFK_APP_TOKEN"
    WORKFLOW = "AFK_WORKFLOW_TOKEN"


def run_gh(
    gh: Runner, env: Mapping[str, str], token: Token, args: Sequence[str]
) -> str:
    """Run a gh command with `token` as its GH_TOKEN."""
    return gh(args, {**env, "GH_TOKEN": env[token]})


def run_url(env: Mapping[str, str]) -> str:
    """Return the link to the workflow run that runs this phase."""
    server, repository = env["GITHUB_SERVER_URL"], env["GH_REPO"]
    return f"{server}/{repository}/actions/runs/{env['GITHUB_RUN_ID']}"


@dataclass(frozen=True)
class PullRequest:
    """A pull request's number and branch, and the head that a run on it starts from."""

    number: int
    branch: str
    head_sha: str


def read_graphql(
    gh: Runner, env: Mapping[str, str], query: str, number: int | str
) -> dict[str, Any]:
    """Run `query` on the repository and `number`, with the workflow token."""
    owner, repo = env["GH_REPO"].split("/")
    args = [
        "api",
        "graphql",
        "-f",
        f"query={query}",
        "-f",
        f"owner={owner}",
        "-f",
        f"repo={repo}",
        "-F",
        f"number={number}",
    ]
    response: dict[str, Any] = json.loads(run_gh(gh, env, Token.WORKFLOW, args))
    return response


def text(value: object) -> str:
    """Return a field of a GitHub response, failing when it is not a string."""
    if not isinstance(value, str):
        msg = f"Expected a string from GitHub, got {type(value).__name__}"
        raise TypeError(msg)
    return value


def own_reaction(reactions: list[dict[str, Any]], bot_id: int) -> int | None:
    """Return the id of the App's reaction among a comment's reactions, if any."""
    return next((r["id"] for r in reactions if r["user"]["id"] == bot_id), None)


def read_own_reaction(
    gh: Runner, env: Mapping[str, str], comment_id: int, content: str
) -> int | None:
    """Return the id of the App's `content` reaction to a comment, read as the App."""
    endpoint = (
        f"repos/{env['GH_REPO']}/issues/comments/{comment_id}/reactions"
        f"?content={content}&per_page=100"
    )
    reactions = json.loads(run_gh(gh, env, Token.APP, ["api", endpoint]))
    return own_reaction(reactions, int(env["AFK_BOT_ID"]))


def dispatch_args(workflow: str, inputs: Mapping[str, str]) -> list[str]:
    """Return the `gh` arguments that dispatch `workflow` with `inputs`."""
    fields = [arg for key, value in inputs.items() for arg in ("-f", f"{key}={value}")]
    return ["workflow", "run", workflow, *fields]


def issue_args(effect: IssueWrite) -> list[str]:
    """Return the `gh` arguments of an issue write."""
    args: list[str]
    match effect:
        case EditLabels(number=number, add=add, remove=remove):
            args = ["issue", "edit", str(number), *_label_flags(add, remove)]
        case Comment(number=number, body=body):
            args = ["issue", "comment", str(number), "--body", body]
        case React(comment_id=comment_id, content=content):
            # gh has no reaction subcommand; gh api takes {owner}/{repo} from GH_REPO.
            endpoint = (
                f"repos/{{owner}}/{{repo}}/issues/comments/{comment_id}/reactions"
            )
            args = ["api", "--method", "POST", endpoint, "-f", f"content={content}"]
        case Unreact(comment_id=comment_id, reaction_id=reaction_id):
            endpoint = (
                f"repos/{{owner}}/{{repo}}/issues/comments/{comment_id}"
                f"/reactions/{reaction_id}"
            )
            args = ["api", "--method", "DELETE", endpoint]
        case CreateIssue(title=title, body=body, labels=labels):
            flags = [arg for label in labels for arg in ("--label", label)]
            args = ["issue", "create", "--title", title, "--body", body, *flags]
        case CloseIssue(number=number, comment=comment):
            args = ["issue", "close", str(number), "--comment", comment]
        case _:
            assert_never(effect)
    return args


def pull_request_args(effect: PullRequestWrite) -> list[str]:
    """Return the `gh` arguments of a pull request write."""
    args: list[str]
    match effect:
        case CreatePullRequest(branch=branch, title=title, body=body):
            pr = ["--base", "main", "--head", branch, "--title", title, "--body", body]
            args = ["pr", "create", "--draft", *pr]
        case EditPullRequest(branch=branch, title=title, body=body):
            args = ["pr", "edit", branch, "--title", title, "--body", body]
        case EditPullRequestLabels(branch=branch, add=add, remove=remove):
            args = ["pr", "edit", branch, *_label_flags(add, remove)]
        case MarkPullRequestReady(branch=branch):
            args = ["pr", "ready", branch]
        case CommentPullRequest(branch=branch, body=body):
            args = ["pr", "comment", branch, "--body", body]
        case _:
            assert_never(effect)
    return args


def review_args(effect: ReviewWrite) -> list[str]:
    """Return the `gh api` arguments of a review comment write."""
    # gh has no review comment subcommand; gh api takes {owner}/{repo} from GH_REPO.
    comments = f"repos/{{owner}}/{{repo}}/pulls/{effect.number}/comments"
    fields: list[str]
    match effect:
        case ReplyToReviewComment(comment_id=comment_id, body=body):
            endpoint = f"{comments}/{comment_id}/replies"
            fields = ["-f", f"body={body}"]
        case CreateReviewComment(commit=commit, path=path, line=line, body=body):
            endpoint = comments
            # -F sends the line as a number.
            fields = [
                "-f",
                f"body={body}",
                "-f",
                f"commit_id={commit}",
                "-f",
                f"path={path}",
                "-F",
                f"line={line}",
                "-f",
                "side=RIGHT",
            ]
        case _:
            assert_never(effect)
    return ["api", "--method", "POST", endpoint, *fields]


def check_run_args(effect: CreateCheckRun) -> list[str]:
    """Return the `gh api` arguments that report a completed check run."""
    # gh has no check run subcommand; gh api takes {owner}/{repo} from GH_REPO.
    fields = {
        "name": effect.name,
        "head_sha": effect.commit,
        "status": "completed",
        "conclusion": effect.conclusion,
        "output[title]": effect.title,
        "output[summary]": effect.summary,
        "output[text]": effect.text,
    }
    flags = [arg for key, value in fields.items() for arg in ("-f", f"{key}={value}")]
    return ["api", "--method", "POST", "repos/{owner}/{repo}/check-runs", *flags]


def _label_flags(add: Sequence[str], remove: Sequence[str]) -> list[str]:
    return [
        *(arg for label in add for arg in ("--add-label", label)),
        *(arg for label in remove for arg in ("--remove-label", label)),
    ]
