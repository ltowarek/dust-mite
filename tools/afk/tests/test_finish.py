"""Guards what every AFK run's finish phase reads of its jobs and its failed step."""

from typing import Any

import pytest

from afk.finish import FailedStep, Needs, failed_step, job_errors
from tests.finish_context import SEP


class TestNeeds:
    class TestParse:
        def test_reads_the_agent_s_job_that_it_names(self) -> None:
            context = {
                "check": {"result": "success", "outputs": {}},
                "update-branch": {
                    "result": "failure",
                    "outputs": {"agent-error": "Out of turns."},
                },
                "publish": {"result": "skipped", "outputs": {}},
            }

            parsed = Needs.parse(context, "update-branch")

            assert (parsed.failed, parsed.implemented, parsed.agent_error) == (
                True,
                False,
                "Out of turns.",
            )

        def test_fails_a_run_whose_publish_job_failed(self) -> None:
            context = {
                "check": {"result": "success", "outputs": {}},
                "implement": {"result": "success", "outputs": {}},
                "publish": {"result": "failure", "outputs": {}},
            }

            parsed = Needs.parse(context, "implement")

            assert (parsed.failed, parsed.implemented) == (True, False)


def job(
    name: str, conclusion: str | None, *steps: tuple[str, str | None]
) -> dict[str, Any]:
    return {
        "id": 7,
        "name": name,
        "conclusion": conclusion,
        "steps": [{"name": n, "conclusion": c} for n, c in steps],
    }


class TestFailedStep:
    @pytest.mark.parametrize(
        ("jobs", "step"),
        [
            pytest.param(
                [
                    job("check", "success", ("Read", "success")),
                    job(
                        "implement",
                        "failure",
                        ("Checkout", "success"),
                        ("Agent", "failure"),
                    ),
                ],
                FailedStep(f"implement{SEP}Agent", job_id=7),
                id="names the failed job's failed step",
            ),
            pytest.param(
                [
                    job(
                        "implement",
                        "cancelled",
                        ("Checkout", "success"),
                        ("Agent", "cancelled"),
                    )
                ],
                FailedStep(f"implement{SEP}Agent", job_id=7),
                id="names a cancelled job's cancelled step",
            ),
            pytest.param(
                [
                    job("check", "failure", ("Read", "failure")),
                    job("implement", "failure", ("Agent", "failure")),
                ],
                FailedStep(f"check{SEP}Read", job_id=7),
                id="names the first failed job",
            ),
            pytest.param(
                [job("finish", None, ("Mint", "failure"), ("Finish", None))],
                FailedStep(f"finish{SEP}Mint", job_id=7),
                id="names a failed step of a job that is still running",
            ),
            pytest.param(
                [job("implement", "cancelled")],
                FailedStep("implement", job_id=7),
                id="names a cancelled job that ran no step",
            ),
            pytest.param(
                [job("finish", None, ("Mint", "cancelled"), ("Finish", None))],
                None,
                id="skips a running job whose only stopped step was cancelled",
            ),
            pytest.param(
                [{"id": 7, "name": "check", "conclusion": "success", "steps": None}],
                None,
                id="skips a job without steps",
            ),
            pytest.param(
                [job("check", "success", ("Read", "success"))],
                None,
                id="finds none when nothing failed",
            ),
        ],
    )
    def test_finds_the_first_failed_step(
        self, jobs: list[dict[str, Any]], step: FailedStep | None
    ) -> None:
        assert failed_step({"total_count": len(jobs), "jobs": jobs}) == step


def annotation(level: str, message: str) -> dict[str, Any]:
    return {"annotation_level": level, "message": message}


class TestJobErrors:
    @pytest.mark.parametrize(
        ("annotations", "errors"),
        [
            pytest.param(
                [annotation("failure", "Action failed with error: Add the bot.")],
                ("Action failed with error: Add the bot.",),
                id="keeps a failure annotation's message",
            ),
            pytest.param(
                [annotation("failure", "Process completed with exit code 1.")],
                (),
                id="drops the runner's exit code, which names no cause",
            ),
            pytest.param(
                [annotation("warning", "Node 20 is deprecated.")],
                (),
                id="drops a warning",
            ),
        ],
    )
    def test_keeps_the_errors_that_name_a_cause(
        self, annotations: list[dict[str, Any]], errors: tuple[str, ...]
    ) -> None:
        assert job_errors(annotations) == errors
