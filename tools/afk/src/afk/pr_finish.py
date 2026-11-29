"""End an AFK run on a PR, in the shape that every PR run workflow shares."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from afk import finish
from afk.effects import Effect
from afk.finish import AfkRun, Needs
from afk.runner import Runner
from afk.writer import Writer


@dataclass(frozen=True)
class PrWorkflow:
    """What one PR run workflow's finish sets: its agent's job, command and writes."""

    agent_job: str
    command: str
    failure: str
    published: Callable[[AfkRun, Needs], list[Effect]]

    def parse(self, needs: Mapping[str, Any]) -> "PrFinish":
        """Read the finish job's `needs` context."""
        return PrFinish(workflow=self, needs=Needs.parse(needs, self.agent_job))

    def run(self, gh: Runner, env: Mapping[str, str], writer: Writer) -> None:
        """Make the run's last writes; after a failed one, report and release the PR."""
        finish.run(gh, env, writer, self.parse)


@dataclass(frozen=True)
class PrFinish:
    """A PR run workflow's part of the finish phase."""

    workflow: PrWorkflow
    needs: Needs

    @property
    def command(self) -> str:
        """The AFK command that retries the run."""
        return self.workflow.command

    def worked(self, run: AfkRun) -> int:
        """Return the PR."""
        return run.number

    def refused(self, run: AfkRun) -> list[Effect]:
        """Comment the check job's refusal."""
        return finish.refuse(run, self.needs)

    def failure(self, _run: AfkRun) -> str:
        """Return the sentence that opens the run's failure report."""
        return self.workflow.failure

    def published(self, run: AfkRun) -> list[Effect]:
        """Return the workflow's writes after the follow-up tickets."""
        return self.workflow.published(run, self.needs)

    def ended(self, run: AfkRun) -> list[Effect]:
        """Release the PR; its work is done when the publish job succeeds."""
        return finish.end(run, done=self.needs.done)
