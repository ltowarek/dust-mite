"""Take a car agent session agent's hand-over from the agent sandbox into a clone."""

from collections.abc import Mapping

from afk.comment import CommentBody
from afk.effects import Comment, EditLabels, Effect
from afk.git import read_head, run_git
from afk.labels import Label
from afk.receive import receive
from afk.runner import Runner
from afk.writer import Writer


def block(number: int, reason: str) -> list[Effect]:
    """Return the writes that block `number` and say why its hand-over was refused."""
    body = CommentBody(
        summary="The car agent session refused its agent's hand-over.", reason=reason
    ).render()
    return [
        EditLabels(number=number, add=(Label.BLOCKED,)),
        Comment(number=number, body=body),
    ]


def receive_hand_over(
    git: Runner, env: Mapping[str, str], writer: Writer, base: str, number: int
) -> bool:
    """Take in the agent's commits as receive does in CI; return whether it did.

    `env` points `git` at the desk script's clone and `AFK_AGENT_WORK_PATH` at the
    agent's work folder. A refusal moves HEAD back, blocks the ticket or PR
    `number` with one comment, and returns False.
    """
    head = read_head(git, env)
    try:
        receive(git, env, writer, base)
    except SystemExit as refusal:
        # In CI the refusal fails the publish job and finish reports it.
        run_git(git, env, ["update-ref", "--no-deref", "HEAD", head])
        for effect in block(number, str(refusal)):
            writer.write(effect)
        return False
    return True
