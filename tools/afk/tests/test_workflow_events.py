"""Guards that no workflow runs the agent's action under an event it rejects."""

from pathlib import Path

import pytest
import yaml

from afk.workflow_events import Reach, Yaml, triggers, unsupported_reaches

REPOSITORY = Path(__file__).resolve().parents[3]

AGENT_STEP = {
    "name": "Run the AFK agent session",
    "uses": "anthropics/claude-code-action@v1.0.290",
}


def make_entry(on: object, uses: str = "$/.github/workflows/agent.yml") -> Yaml:
    return {True: on, "jobs": {"agent": {"uses": uses}}}


def make_agent(**job: object) -> Yaml:
    return {
        True: {"workflow_call": None},
        "jobs": {"implement": {"steps": [AGENT_STEP], **job}},
    }


class TestTriggers:
    @pytest.mark.parametrize(
        ("workflow", "events"),
        [
            pytest.param(
                {True: {"push": {"branches": ["main"]}, "pull_request": None}},
                ["push", "pull_request"],
                id="reads the boolean key that YAML 1.1 makes of on",
            ),
            pytest.param({"on": "push"}, ["push"], id="reads one event as a string"),
            pytest.param(
                {"on": ["push", "schedule"]},
                ["push", "schedule"],
                id="reads a list of events",
            ),
        ],
    )
    def test_triggers(self, workflow: Yaml, events: list[str]) -> None:
        assert triggers(workflow) == events


class TestUnsupportedReaches:
    @pytest.mark.parametrize(
        ("files", "reaches"),
        [
            pytest.param(
                {
                    ".github/workflows/publish.yml": make_entry({"push": None}),
                    ".github/workflows/agent.yml": make_agent(),
                },
                [
                    Reach(
                        entry=".github/workflows/publish.yml",
                        event="push",
                        path=(
                            ".github/workflows/publish.yml:agent",
                            ".github/workflows/agent.yml:implement",
                            "Run the AFK agent session",
                        ),
                    )
                ],
                id="reports a step that a called workflow runs under its caller's push",
            ),
            pytest.param(
                {
                    ".github/workflows/ci.yml": make_entry({"pull_request": None}),
                    ".github/workflows/agent.yml": make_agent(),
                },
                [],
                id="reports nothing under a supported event",
            ),
            pytest.param(
                {".github/workflows/agent.yml": make_agent()},
                [],
                id="does not treat workflow_call as an event that starts a run",
            ),
            pytest.param(
                {
                    ".github/workflows/publish.yml": make_entry({"push": None}),
                    ".github/workflows/agent.yml": make_agent(
                        **{"if": "github.event_name == 'pull_request'"}
                    ),
                },
                [
                    Reach(
                        entry=".github/workflows/publish.yml",
                        event="push",
                        path=(
                            ".github/workflows/publish.yml:agent",
                            ".github/workflows/agent.yml:implement",
                            "Run the AFK agent session",
                        ),
                    )
                ],
                id="does not exempt a job that an if skips",
            ),
            pytest.param(
                {
                    ".github/workflows/publish.yml": {
                        True: {"push": None},
                        "jobs": {
                            "agent": {
                                "steps": [
                                    {"name": "Run", "uses": "./.github/actions/agent"}
                                ]
                            }
                        },
                    },
                    ".github/actions/agent/action.yml": {
                        "runs": {"using": "composite", "steps": [AGENT_STEP]}
                    },
                },
                [
                    Reach(
                        entry=".github/workflows/publish.yml",
                        event="push",
                        path=(
                            ".github/workflows/publish.yml:agent",
                            "Run",
                            "Run the AFK agent session",
                        ),
                    )
                ],
                id="reports a step inside a local composite action",
            ),
        ],
    )
    def test_unsupported_reaches(
        self, files: dict[str, Yaml], reaches: list[Reach]
    ) -> None:
        assert unsupported_reaches(files) == reaches

    def test_repository(self) -> None:
        paths = [
            *REPOSITORY.glob(".github/workflows/*.yml"),
            *REPOSITORY.glob(".github/actions/*/action.yml"),
        ]
        files = {
            str(path.relative_to(REPOSITORY)): yaml.safe_load(path.read_text())
            for path in paths
        }

        assert unsupported_reaches(files) == []
