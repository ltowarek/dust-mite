"""Guards that `python -m afk <phase>` runs a phase and sets its step outputs."""

import json
from pathlib import Path
from subprocess import CalledProcessError

import pytest

from afk.__main__ import main
from tests.agent_output import make_outcome_output, make_pr_run_output
from tests.car_key import CarKey
from tests.test_doubles import GhSpy, GitSpy, read_outputs


class TestMain:
    def test_writes_the_phase_outputs_to_the_step_output_file(
        self, tmp_path: Path
    ) -> None:
        output = tmp_path / "output"
        output.write_text("earlier=1\n")
        env = {
            "AFK_APP_TOKEN": "app-token",
            "AFK_WORKFLOW_TOKEN": "workflow-token",
            "AFK_BLOCKING_TICKET": "12",
            "AFK_BOT_ID": "900",
            "AFK_DRY_RUN": "true",
            "GH_REPO": "owner/repo",
            "GITHUB_OUTPUT": str(output),
            "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_RUN_ID": "99",
        }

        main(
            ["promote-queued"],
            GhSpy(
                {
                    ("api", "graphql"): json.dumps(
                        {"data": {"repository": {"issue": {"blocking": {"nodes": []}}}}}
                    )
                }
            ),
            GitSpy(),
            env,
        )

        lines = output.read_text().splitlines()
        delimiter = lines[1].removeprefix("effects<<")
        assert lines == ["earlier=1", f"effects<<{delimiter}", "[]", delimiter]

    def test_runs_the_hand_over_phase(self, tmp_path: Path) -> None:
        output = tmp_path / "output"
        env = {
            "AFK_AGENT_OUTCOME": "failure",
            "GH_REPO": "owner/repo",
            "GITHUB_OUTPUT": str(output),
            "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_RUN_ID": "99",
        }

        main(["hand-over"], GhSpy(), GitSpy(), env)

        lines = output.read_text().splitlines()
        delimiter = lines[0].removeprefix("agent-error<<")
        assert lines == [f"agent-error<<{delimiter}", "", delimiter]

    def test_runs_afk_run_s_publish_phase_as_run_publish(self, tmp_path: Path) -> None:
        output = tmp_path / "output"
        env = {
            "AFK_AGENT_OUTPUT": json.dumps(
                make_outcome_output("spec_gap", spec_gaps="?")
            ),
            "AFK_BRANCH": "afk/issue-7-100",
            "AFK_DRY_RUN": "true",
            "AFK_LAST_RUN": "true",
            "AFK_TICKET": "7",
            "AFK_WORKED_TICKET": "7",
            "GH_REPO": "owner/repo",
            "GITHUB_OUTPUT": str(output),
            "GITHUB_RUN_ID": "100",
            "GITHUB_SERVER_URL": "https://github.com",
        }

        main(["run-publish"], GhSpy(), GitSpy(), env)

        assert read_outputs(output)["outcome"] == "spec_gap"

    def test_rejects_a_mistyped_option_of_a_car_agent_session_before_any_call(
        self, tmp_path: Path
    ) -> None:
        gh, git = GhSpy(), GitSpy()
        env = {"GITHUB_OUTPUT": str(tmp_path / "output")}

        with pytest.raises(SystemExit):
            main(["car-agent-session", "7", "--dryrun"], gh, git, env)

        assert (gh.calls, git.calls) == ([], [])

    @pytest.mark.parametrize(
        ("options", "access"),
        [
            pytest.param(["--dry-run"], "read", id="a dry run with read access"),
            pytest.param([], "write", id="a real run with write access"),
        ],
    )
    def test_starts_a_car_agent_session_on_the_pr_as(
        self, tmp_path: Path, car_key: CarKey, options: list[str], access: str
    ) -> None:
        view = ("pr", "view", "7")
        minted = ("api", "--method", "POST", "app/installations/42/access_tokens")
        gh = GhSpy(
            {
                ("api", "repos/owner/repo/installation"): '{"id": 42}',
                minted: '{"token": "ghs_minted"}',
                ("api", "repos/owner/repo/issues/7"): '{"pull_request": {}}',
            },
            failing=view,
        )
        env = {
            "AFK_APP_CLIENT_ID": "Iv23client",
            "AFK_APP_KEY_FILE": str(car_key.file),
            "GH_REPO": "owner/repo",
            "GITHUB_OUTPUT": str(tmp_path / "output"),
        }

        with pytest.raises(CalledProcessError):
            main(["car-agent-session", "7", *options], gh, GitSpy(), env)

        mint, _, read = gh.calls[1:]
        assert (f"permissions[contents]={access}" in mint.args, read.args[:3]) == (
            True,
            list(view),
        )

    @pytest.mark.parametrize(
        ("github", "annotation"),
        [
            pytest.param(
                {"GITHUB_ACTIONS": "true"},
                "::error::Refused to publish: The agent's structured output does not "
                "match its schema at `$`: `100%25%0A` is unknown.\n",
                id="as an annotation on GitHub Actions",
            ),
            pytest.param({}, "", id="only by its exit elsewhere"),
        ],
    )
    def test_reports_a_refusal(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        github: dict[str, str],
        annotation: str,
    ) -> None:
        text = json.dumps({**make_pr_run_output(), "100%\n": 1})
        (tmp_path / "agent-output.json").write_text(text)
        env = {
            **github,
            "AFK_AGENT_WORK_PATH": str(tmp_path),
            "AFK_HEAD_SHA": "head123",
            "GITHUB_OUTPUT": str(tmp_path / "output"),
        }

        with pytest.raises(SystemExit, match="Refused to publish"):
            main(["run-pr-receive"], GhSpy(), GitSpy(), env)

        assert capsys.readouterr().out == annotation

    def test_rejects_an_unknown_phase(self, tmp_path: Path) -> None:
        with pytest.raises(SystemExit):
            main(
                ["unknown"],
                GhSpy(),
                GitSpy(),
                {"GITHUB_OUTPUT": str(tmp_path / "output")},
            )
