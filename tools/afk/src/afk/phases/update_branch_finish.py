"""End an AFK update-branch run."""

from collections.abc import Mapping

from afk import finish
from afk.agent_output import UPDATE_BRANCH
from afk.effects import Effect
from afk.finish import AfkRun
from afk.pr_finish import PrFinish
from afk.runner import Runner
from afk.writer import Writer


class UpdateBranchFinish(PrFinish):
    """The afk-update-branch workflow's part of the finish phase."""

    agent_job = "update-branch"
    output_kind = UPDATE_BRANCH
    command = "/afk update-branch"

    def failure(self, _run: AfkRun) -> str:
        """Return the sentence that opens the run's failure report."""
        return "The AFK run that updates this PR's branch failed"

    def published(self, _run: AfkRun) -> list[Effect]:
        """Plan nothing: the merge comment lists the follow-ups already covered."""
        return []


def run(gh: Runner, env: Mapping[str, str], writer: Writer) -> None:
    """Make the run's last writes; after a failed one, report and release the PR."""
    finish.run(gh, env, writer, UpdateBranchFinish.parse)
