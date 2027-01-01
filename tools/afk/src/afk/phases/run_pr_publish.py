"""Push an AFK PR run's commits and post its comments from the agent's output."""

from collections.abc import Mapping

from afk.agent_output import PR_RUN, PrRunOutput
from afk.comment import CommentBody
from afk.effects import (
    Comment,
    CreateReviewComment,
    EditLabels,
    Effect,
    PushBranch,
    ReplyToReviewComment,
)
from afk.git import read_commit_count, read_head
from afk.github import PullRequest
from afk.labels import needs_car
from afk.receive import read_output
from afk.runner import Runner
from afk.writer import Writer


def acted(output: PrRunOutput, commits: int) -> bool:
    """Whether the agent committed, or left a reply or comment to post."""
    comments = (
        output.thread_replies,
        output.inline_comments,
        output.top_level_comments,
    )
    return bool(commits) or any(comments)


def plan(
    output: PrRunOutput,
    pr: PullRequest,
    *,
    repository: str,
    commits: int,
    head: str,
) -> list[Effect]:
    """Return the writes that push the agent's commits and post its comments."""
    push = PushBranch(repository=repository, branch=pr.branch, lease=pr.head_sha)
    effects: list[Effect] = [
        *([push] if commits else []),
        *(
            ReplyToReviewComment(
                number=pr.number,
                comment_id=reply.comment_id,
                body=CommentBody(details=reply.body).render(),
            )
            for reply in output.thread_replies
        ),
        *(
            CreateReviewComment(
                number=pr.number,
                commit=head,
                path=c.path,
                line=c.line,
                body=CommentBody(details=c.body).render(),
            )
            for c in output.inline_comments
        ),
        *(
            Comment(number=pr.number, body=CommentBody(details=body).render())
            for body in output.top_level_comments
        ),
    ]
    if commits and output.dut_run is not None:
        label = needs_car(output.dut_run)
        effects.append(EditLabels(number=pr.number, add=(label,)))
    return effects


def run(git: Runner, env: Mapping[str, str], writer: Writer) -> None:
    """Push the commits that the receive phase took in, and post the comments."""
    pr = PullRequest(
        number=int(env["AFK_PR"]),
        branch=env["AFK_BRANCH"],
        head_sha=env["AFK_HEAD_SHA"],
    )
    output = read_output(PR_RUN, env["AFK_AGENT_OUTPUT"])
    commits = read_commit_count(git, env, pr.head_sha)
    if not acted(output, commits):
        msg = "Refused to publish: the agent neither committed nor commented."
        raise SystemExit(msg)
    head = read_head(git, env)
    for effect in plan(
        output, pr, repository=env["GH_REPO"], commits=commits, head=head
    ):
        writer.write(effect)
