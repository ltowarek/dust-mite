"""Guards the refusals and the head that every AFK run on a PR shares."""

from typing import Any

import pytest

from afk.github import PullRequest
from afk.pr_check import Refusal, Target, check, outputs

TARGET = Target(
    url="https://github.com/owner/repo/pull/9",
    pull_request=PullRequest(number=9, branch="feature", head_sha="head123"),
)


def make_view(**fields: object) -> dict[str, Any]:
    return {
        "number": 9,
        "state": "OPEN",
        "url": "https://github.com/owner/repo/pull/9",
        "isCrossRepository": False,
        "autoMergeRequest": None,
        "headRefName": "feature",
        "headRefOid": "head123",
        **fields,
    }


AUTO_MERGE = {"enabledAt": "2026-11-28T00:00:00Z"}


class TestCheck:
    @pytest.mark.parametrize(
        ("view", "refusal"),
        [
            pytest.param(
                make_view(
                    state="MERGED", autoMergeRequest=AUTO_MERGE, isCrossRepository=True
                ),
                "Refused to run: this PR is merged.",
                id="refuses a merged PR, before its other checks",
            ),
            pytest.param(
                make_view(state="CLOSED"),
                "Refused to run: this PR is closed.",
                id="refuses a closed PR",
            ),
            pytest.param(
                make_view(autoMergeRequest=AUTO_MERGE, isCrossRepository=True),
                "Refused to run: this PR has auto-merge on, so an AFK push would "
                "merge without review.\n\n"
                "Turn auto-merge off and send the command again.",
                id="refuses a PR that has auto-merge on, before the fork check",
            ),
            pytest.param(
                make_view(isCrossRepository=True),
                "Refused to run: this PR's branch is in a fork, and an AFK run never "
                "runs a fork's code with the repository's secrets.",
                id="refuses a PR whose branch is in a fork",
            ),
        ],
    )
    def test_refuses_the_run(self, view: dict[str, Any], refusal: str) -> None:
        assert check(view, head_sha="") == Refusal(refusal)

    @pytest.mark.parametrize(
        ("head_sha", "expected"),
        [
            pytest.param("", "head123", id="works on the PR's current head"),
            pytest.param(
                "accepted456",
                "accepted456",
                id="works on the head that the AFK command was accepted at",
            ),
        ],
    )
    def test_goes_ahead_on_the_pr_s_branch(self, head_sha: str, expected: str) -> None:
        assert check(make_view(), head_sha) == Target(
            url="https://github.com/owner/repo/pull/9",
            pull_request=PullRequest(number=9, branch="feature", head_sha=expected),
        )


class TestOutputs:
    @pytest.mark.parametrize(
        ("decision", "expected"),
        [
            pytest.param(
                Refusal("Refused."),
                {"refusal": "Refused."},
                id="sets only the refusal of a refused run",
            ),
            pytest.param(
                TARGET,
                {
                    "url": "https://github.com/owner/repo/pull/9",
                    "branch": "feature",
                    "head-sha": "head123",
                },
                id="sets the PR of a run that goes ahead",
            ),
        ],
    )
    def test_returns_the_check_job_s_step_outputs(
        self, decision: Target | Refusal, expected: dict[str, str]
    ) -> None:
        assert outputs(decision) == expected
