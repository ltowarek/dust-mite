"""End an AFK run on a PR, in the shape that every PR run workflow shares."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, ClassVar, Self

from afk import finish
from afk.agent_output import AgentOutput, OutputKind
from afk.effects import Effect
from afk.finish import AfkRun, Needs


@dataclass(frozen=True)
class PrFinish:
    """A PR run workflow's part of the finish phase; a subclass adds its own writes."""

    needs: Needs
    agent_job: ClassVar[str]
    output_kind: ClassVar[OutputKind[AgentOutput]]
    command: ClassVar[str]

    @classmethod
    def parse(cls, needs: Mapping[str, Any]) -> Self:
        """Read the finish job's `needs` context."""
        return cls(needs=Needs.parse(needs, cls.agent_job, cls.output_kind))

    def worked(self, run: AfkRun) -> int:
        """Return the PR."""
        return run.number

    def refused(self, run: AfkRun) -> list[Effect]:
        """Comment the check job's refusal."""
        return finish.refuse(run, self.needs)

    def ended(self, run: AfkRun) -> list[Effect]:
        """Release the PR; its work is done when the publish job succeeds."""
        return finish.end(run, done=self.needs.done)
