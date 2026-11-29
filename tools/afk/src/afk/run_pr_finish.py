"""End an AFK run on a PR."""

from afk.agent import already_covered
from afk.effects import Comment, Effect
from afk.finish import AfkRun, Needs
from afk.pr_finish import PrWorkflow


def _published(run: AfkRun, needs: Needs) -> list[Effect]:
    """Comment the follow-ups already covered on the PR."""
    body = already_covered(needs.agent_output).lstrip()
    return [Comment(number=run.number, body=body)] if body else []


WORKFLOW = PrWorkflow(
    agent_job="implement",
    command="/afk implement",
    failure="The AFK run on this PR failed",
    published=_published,
)
run = WORKFLOW.run
