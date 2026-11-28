"""Guards what an AFK agent's job hands to its publish job."""

import json
import subprocess
from pathlib import Path

import pytest

from afk import hand_over
from afk.hand_over import unfinished
from afk.writer import Writer
from tests.git_repository import GIT, Repository, make_origin
from tests.test_doubles import GhSpy, read_outputs

OUTPUT = json.dumps({"outcome": "done", "needs_dut_run": False})


def run_hand_over(
    agent: Repository, tmp_path: Path, **env: str
) -> tuple[Path, dict[str, str]]:
    work = tmp_path / "agent-work"
    merged_env = {
        **agent.env,
        "AFK_AGENT_OUTCOME": "success",
        "AFK_AGENT_OUTPUT": OUTPUT,
        "AFK_AGENT_WORK": str(work),
        **env,
    }
    output = tmp_path / "output"
    hand_over.run(GIT, merged_env, Writer(GhSpy(), GIT, merged_env, output))
    return work, read_outputs(output)


class TestRun:
    def test_bundles_the_agent_s_commits_beside_its_output(
        self, tmp_path: Path
    ) -> None:
        agent = make_origin(tmp_path).clone("agent")
        agent.git("switch", "--quiet", "-c", "afk/issue-7")
        head = agent.commit("docs/b.md")

        work, _ = run_hand_over(agent, tmp_path)

        bundle = str(work / "agent.bundle")
        assert (work / "agent-output.json").read_text() == OUTPUT
        assert agent.git("bundle", "list-heads", bundle) == f"{head} HEAD\n"

    def test_hands_over_only_the_output_when_the_agent_made_no_commits(
        self, tmp_path: Path
    ) -> None:
        agent = make_origin(tmp_path).clone("agent")

        work, _ = run_hand_over(agent, tmp_path)

        assert sorted(path.name for path in work.iterdir()) == ["agent-output.json"]

    def test_after_a_failed_agent_sets_only_its_error(self, tmp_path: Path) -> None:
        agent = make_origin(tmp_path).clone("agent")
        agent.commit("docs/b.md")
        execution = tmp_path / "execution.json"
        execution.write_text(
            json.dumps([{"type": "result", "is_error": True, "result": "Stuck."}])
        )

        work, outputs = run_hand_over(
            agent,
            tmp_path,
            AFK_AGENT_OUTCOME="failure",
            AFK_AGENT_OUTPUT="",
            AFK_EXECUTION_FILE=str(execution),
        )

        assert (outputs, work.exists()) == ({"agent-error": "Stuck."}, False)

    def test_fails_a_conflicted_merge_that_the_agent_left_unfinished(
        self, tmp_path: Path
    ) -> None:
        origin = make_origin(tmp_path)
        origin.git("switch", "--quiet", "-c", "feature")
        origin.commit("docs/a.md", text="branch\n")
        origin.git("switch", "--quiet", "main")
        origin.commit("docs/a.md", text="main\n")
        agent = origin.clone("agent")
        agent.git("switch", "--quiet", "feature")
        with pytest.raises(subprocess.CalledProcessError):
            agent.git("merge", "--quiet", "--no-edit", "origin/main")

        with pytest.raises(SystemExit, match="uncommitted changes"):
            run_hand_over(agent, tmp_path, AFK_MERGE="conflict")

    def test_leaves_uncommitted_changes_out_of_a_run_on_a_ticket(
        self, tmp_path: Path
    ) -> None:
        agent = make_origin(tmp_path).clone("agent")
        (agent.path / "docs" / "a.md").write_text("uncommitted\n")

        work, _ = run_hand_over(agent, tmp_path)

        assert sorted(path.name for path in work.iterdir()) == ["agent-output.json"]


class TestUnfinished:
    @pytest.mark.parametrize(
        ("dirty", "merging", "error"),
        [
            pytest.param(
                True,
                False,
                "The working tree has uncommitted changes.",
                id="fails on uncommitted changes",
            ),
            pytest.param(
                False, True, "The merge is not committed.", id="fails mid-merge"
            ),
            pytest.param(False, False, None, id="passes a committed merge"),
        ],
    )
    def test_says_why_the_merge_is_unfinished(
        self, *, dirty: bool, merging: bool, error: str | None
    ) -> None:
        assert unfinished(dirty=dirty, merging=merging) == error
