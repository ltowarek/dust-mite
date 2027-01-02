"""Guards what an AFK run's check phase reads, writes and sets for the later jobs."""

import json
from pathlib import Path

import pytest

from afk.phases import run_check
from afk.phases.run_check import outputs
from afk.ticket_check import CheckResult
from afk.writer import Writer
from tests.test_doubles import GhCall, GhSpy, GitSpy, read_outputs
from tests.tickets import URL, make_closing_response, make_issue, make_pr_refusal


class TestOutputs:
    @pytest.mark.parametrize(
        ("result", "expected"),
        [
            pytest.param(
                CheckResult(url=f"{URL}/7"),
                {"url": f"{URL}/7"},
                id="sets only the URL when every other field is false or unset",
            ),
            pytest.param(
                CheckResult(
                    url=f"{URL}/7",
                    refusal="Refused.",
                    block=True,
                    queue=True,
                    spec=True,
                    child_ticket=10,
                    child_ticket_url=f"{URL}/10",
                    branch="agent/prd-7-fix",
                    last_run=True,
                ),
                {
                    "url": f"{URL}/7",
                    "refusal": "Refused.",
                    "block": "true",
                    "queue": "true",
                    "spec": "true",
                    "child-ticket": "10",
                    "child-ticket-url": f"{URL}/10",
                    "branch": "agent/prd-7-fix",
                    "last-run": "true",
                },
                id="sets each field as the output named after it in kebab case",
            ),
        ],
    )
    def test_returns_the_check_job_s_step_outputs(
        self, result: CheckResult, expected: dict[str, str]
    ) -> None:
        assert outputs(result) == expected


ENV = {
    "AFK_APP_TOKEN": "app-token",
    "AFK_WORKFLOW_TOKEN": "workflow-token",
    "AFK_TICKET": "7",
    "GITHUB_SERVER_URL": "https://github.com",
    "GITHUB_RUN_ID": "4242",
    "GH_REPO": "owner/repo",
}
ISSUE_READ = ("api", "repos/owner/repo/issues/7")
CHILD_TICKETS_READ = ("api", "repos/owner/repo/issues/7/sub_issues?per_page=100")
CLOSING_PULL_REQUESTS_READ = ("api", "graphql")
PLAIN_TICKET_READS: dict[tuple[str, ...], str] = {
    ISSUE_READ: json.dumps(make_issue(7)),
    CHILD_TICKETS_READ: "[]",
    CLOSING_PULL_REQUESTS_READ: json.dumps(make_closing_response()),
}


class TestRun:
    def test_marks_the_ticket_in_progress_before_its_reads(
        self, tmp_path: Path
    ) -> None:
        gh = GhSpy(PLAIN_TICKET_READS)

        run_check.run(gh, ENV, Writer(gh, GitSpy(), ENV, tmp_path / "output"))

        assert gh.calls[0] == GhCall(
            ["issue", "edit", "7", "--add-label", "afk:in-progress"],
            "app-token",
            "owner/repo",
        )

    def test_reads_with_the_workflow_token(self, tmp_path: Path) -> None:
        gh = GhSpy(PLAIN_TICKET_READS)

        run_check.run(gh, ENV, Writer(gh, GitSpy(), ENV, tmp_path / "output"))

        assert {call.token for call in gh.calls[1:]} == {"workflow-token"}

    def test_refuses_a_ticket_that_an_open_pr_closes(self, tmp_path: Path) -> None:
        gh = GhSpy(
            {
                **PLAIN_TICKET_READS,
                CLOSING_PULL_REQUESTS_READ: json.dumps(
                    make_closing_response((20, "OPEN"))
                ),
            }
        )
        output = tmp_path / "output"

        run_check.run(gh, ENV, Writer(gh, GitSpy(), ENV, output))

        assert read_outputs(output)["refusal"] == make_pr_refusal(20)

    def test_asks_for_the_prs_that_close_the_ticket(self, tmp_path: Path) -> None:
        gh = GhSpy(
            {
                **PLAIN_TICKET_READS,
                CLOSING_PULL_REQUESTS_READ: json.dumps(
                    make_closing_response((20, "OPEN"))
                ),
            }
        )

        run_check.run(gh, ENV, Writer(gh, GitSpy(), ENV, tmp_path / "output"))

        closing_read = next(c for c in gh.calls if "graphql" in c.args)
        assert closing_read.args[-6:] == [
            "-f",
            "owner=owner",
            "-f",
            "repo=repo",
            "-F",
            "number=7",
        ]

    def test_sets_the_decision_and_the_planned_mark_as_outputs(
        self, tmp_path: Path
    ) -> None:
        gh = GhSpy(PLAIN_TICKET_READS)
        env = {**ENV, "AFK_DRY_RUN": "true"}
        output = tmp_path / "output"
        writer = Writer(gh, GitSpy(), env, output)

        run_check.run(gh, env, writer)
        writer.report()

        assert read_outputs(output) == {
            "url": f"{URL}/7",
            "branch": "afk/issue-7-4242",
            "last-run": "true",
            "effects": json.dumps(
                [
                    {
                        "type": "EditLabels",
                        "number": 7,
                        "add": ["afk:in-progress"],
                        "remove": [],
                    }
                ]
            ),
        }

    def test_reads_the_blockers_of_a_spec_s_blocked_child_tickets(
        self, tmp_path: Path
    ) -> None:
        children = [make_issue(8, blocked_by=1)]
        blockers_read = (
            "api",
            "repos/owner/repo/issues/8/dependencies/blocked_by?per_page=100",
        )
        gh = GhSpy(
            {
                **PLAIN_TICKET_READS,
                CHILD_TICKETS_READ: json.dumps(children),
                blockers_read: json.dumps([{"html_url": f"{URL}/50", "state": "open"}]),
            }
        )
        output = tmp_path / "output"

        run_check.run(gh, ENV, Writer(gh, GitSpy(), ENV, output))

        assert read_outputs(output) == {"url": f"{URL}/7", "queue": "true"}
