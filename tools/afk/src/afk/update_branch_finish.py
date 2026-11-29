"""End an AFK update-branch run."""

from afk.effects import Effect
from afk.finish import AfkRun, Needs
from afk.pr_finish import PrWorkflow


def _published(_run: AfkRun, _needs: Needs) -> list[Effect]:
    """Plan nothing: the merge comment lists the follow-ups already covered."""
    return []


WORKFLOW = PrWorkflow(
    agent_job="update-branch",
    command="/afk update-branch",
    failure="The AFK run that updates this PR's branch failed",
    published=_published,
)
run = WORKFLOW.run
