"""Name the AFK run workflows, with each one's agent job and retry command."""

from enum import StrEnum


class Workflow(StrEnum):
    """An AFK run workflow."""

    AFK_RUN = "afk-run"
    AFK_RUN_PR = "afk-run-pr"
    AFK_UPDATE_BRANCH = "afk-update-branch"

    @property
    def agent_job(self) -> str:
        """The id of the job that runs the agent; the `publish` job publishes."""
        return "update-branch" if self == Workflow.AFK_UPDATE_BRANCH else "implement"

    @property
    def command(self) -> str:
        """The AFK command that retries the run."""
        if self == Workflow.AFK_UPDATE_BRANCH:
            return "/afk update-branch"
        return "/afk implement"
