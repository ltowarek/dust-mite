"""End an AFK update-branch run."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from afk import finish
from afk.effects import Effect
from afk.finish import Needs, Run
from afk.runner import Runner
from afk.writer import Writer


@dataclass(frozen=True)
class Ending:
    """How an AFK update-branch run ended."""

    needs: Needs
    command = "/afk update-branch"

    @classmethod
    def parse(cls, needs: Mapping[str, Any]) -> "Ending":
        """Read the finish job's `needs` context, whose `update-branch` job merges."""
        return cls(needs=Needs.parse(needs, "update-branch"))

    def worked(self, run: Run) -> int:
        """Return the PR."""
        return run.number

    def refused(self, run: Run) -> list[Effect]:
        """Comment the check job's refusal."""
        return finish.refuse(run, self.needs)

    def failure(self, _run: Run) -> str:
        """Return the sentence that opens the run's failure report."""
        return "The AFK run that updates this PR's branch failed"

    def published(self, _run: Run) -> list[Effect]:
        """Plan nothing: the merge comment lists the follow-ups already covered."""
        return []

    def ended(self, run: Run) -> list[Effect]:
        """Release the PR; its work is done when the publish job succeeds."""
        return finish.end(run, done=self.needs.done)


def run(gh: Runner, env: Mapping[str, str], writer: Writer) -> None:
    """Make the run's last writes; after a failed one, report and release the PR."""
    finish.run(gh, env, writer, Ending.parse)
