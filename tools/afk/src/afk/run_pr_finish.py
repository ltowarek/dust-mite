"""End an AFK run on a PR."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from afk import finish
from afk.agent import already_covered
from afk.effects import Comment, Effect
from afk.finish import Needs, Run
from afk.runner import Runner
from afk.writer import Writer


@dataclass(frozen=True)
class Ending:
    """How an AFK run on a PR ended."""

    needs: Needs
    command = "/afk implement"

    @classmethod
    def parse(cls, needs: Mapping[str, Any]) -> "Ending":
        """Read the finish job's `needs` context; its `implement` job runs the agent."""
        return cls(needs=Needs.parse(needs, "implement"))

    def worked(self, run: Run) -> int:
        """Return the PR."""
        return run.number

    def refused(self, run: Run) -> list[Effect]:
        """Comment the check job's refusal."""
        return finish.refuse(run, self.needs)

    def failure(self, _run: Run) -> str:
        """Return the sentence that opens the run's failure report."""
        return "The AFK run on this PR failed"

    def published(self, run: Run) -> list[Effect]:
        """Comment the follow-ups already covered on the PR."""
        body = already_covered(self.needs.agent_output).lstrip()
        return [Comment(number=run.number, body=body)] if body else []

    def ended(self, run: Run) -> list[Effect]:
        """Release the PR; its work is done when the publish job succeeds."""
        return finish.end(run, done=self.needs.done)


def run(gh: Runner, env: Mapping[str, str], writer: Writer) -> None:
    """Make the run's last writes; after a failed one, report and release the PR."""
    finish.run(gh, env, writer, Ending.parse)
