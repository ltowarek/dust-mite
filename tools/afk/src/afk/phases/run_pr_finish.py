"""End an AFK run on a PR."""

from collections.abc import Mapping

from afk import finish
from afk.agent_output import PR_RUN
from afk.effects import Comment, Effect
from afk.finish import AfkRun
from afk.pr_finish import PrFinish
from afk.runner import Runner
from afk.writer import Writer


class RunPrFinish(PrFinish):
    """The afk-run-pr workflow's part of the finish phase."""

    agent_job = "implement"
    output_kind = PR_RUN
    command = "/afk implement"

    def failure(self, _run: AfkRun) -> str:
        """Return the sentence that opens the run's failure report."""
        return "The AFK run on this PR failed"

    def published(self, run: AfkRun) -> list[Effect]:
        """Comment the follow-ups already covered on the PR."""
        body = finish.covered_follow_ups(self.needs)
        return [Comment(number=run.number, body=body)] if body else []


def run(gh: Runner, env: Mapping[str, str], writer: Writer) -> None:
    """Make the run's last writes; after a failed one, report and release the PR."""
    finish.run(gh, env, writer, RunPrFinish.parse)
