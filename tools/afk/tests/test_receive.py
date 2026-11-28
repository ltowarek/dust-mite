"""Guards that a publish job takes only agent commits on the expected base."""

import json
from pathlib import Path

import pytest

from afk import hand_over, receive
from afk.writer import Writer
from tests.git_repository import GIT, Repository, make_origin
from tests.test_doubles import GhSpy, read_outputs

OUTPUT = json.dumps({"outcome": "done", "needs_dut_run": False})
SPEC_BRANCH = "agent/prd-412-auto-merge"


def hand_over_from(agent: Repository, tmp_path: Path) -> Path:
    work = tmp_path / "agent-work"
    env = {
        **agent.env,
        "AFK_AGENT_OUTCOME": "success",
        "AFK_AGENT_OUTPUT": OUTPUT,
        "AFK_AGENT_WORK": str(work),
    }
    hand_over.run(GIT, env, Writer(GhSpy(), GIT, env, tmp_path / "hand-over"))
    return work


def make_diverged(tmp_path: Path) -> tuple[Repository, str]:
    """Return a repository whose `main` changes tools/ beside `feature`, and its tip."""
    origin = make_origin(tmp_path)
    origin.git("switch", "--quiet", "-c", "feature")
    head = origin.commit("docs/b.md")
    origin.git("switch", "--quiet", "main")
    origin.commit("tools/afk/x.py")
    return origin, head


def run_receive(
    publish: Repository, work: Path, tmp_path: Path, **env: str
) -> dict[str, str]:
    merged_env = {**publish.env, "AFK_AGENT_WORK": str(work), **env}
    output = tmp_path / "output"
    receive.run(GIT, merged_env, Writer(GhSpy(), GIT, merged_env, output))
    return read_outputs(output)


class TestRun:
    class TestAfkRun:
        def test_moves_head_to_the_agent_s_commits_on_a_new_branch(
            self, tmp_path: Path
        ) -> None:
            origin = make_origin(tmp_path)
            publish, agent = origin.clone("publish"), origin.clone("agent")
            agent.git("switch", "--quiet", "-c", "afk/issue-7")
            agent.commit("docs/b.md")

            outputs = run_receive(
                publish,
                hand_over_from(agent, tmp_path),
                tmp_path,
                AFK_WORKFLOW="afk-run",
                AFK_BRANCH="afk/issue-7",
            )

            assert (outputs, publish.head()) == ({"agent-output": OUTPUT}, agent.head())

        def test_refuses_agent_commits_that_leave_out_the_checkout(
            self, tmp_path: Path
        ) -> None:
            origin = make_origin(tmp_path)
            agent = origin.clone("agent")
            base = origin.commit("docs/a.md")
            publish = origin.clone("publish")
            agent.git("switch", "--quiet", "-c", "afk/issue-7")
            agent.commit("docs/b.md")

            with pytest.raises(SystemExit, match=f"do not sit on {base}"):
                run_receive(
                    publish,
                    hand_over_from(agent, tmp_path),
                    tmp_path,
                    AFK_WORKFLOW="afk-run",
                    AFK_BRANCH="afk/issue-7",
                )

        def test_refuses_agent_commits_that_leave_out_the_spec_s_branch(
            self, tmp_path: Path
        ) -> None:
            origin = make_origin(tmp_path)
            origin.git("switch", "--quiet", "-c", SPEC_BRANCH)
            spec_head = origin.commit("docs/b.md")
            origin.git("switch", "--quiet", "main")
            publish, agent = origin.clone("publish"), origin.clone("agent")
            agent.git("switch", "--quiet", "-c", SPEC_BRANCH, "origin/main")
            agent.commit("docs/c.md")

            with pytest.raises(SystemExit, match=f"do not sit on {spec_head}"):
                run_receive(
                    publish,
                    hand_over_from(agent, tmp_path),
                    tmp_path,
                    AFK_WORKFLOW="afk-run",
                    AFK_BRANCH=SPEC_BRANCH,
                )

        def test_moves_head_to_the_agent_s_commits_on_the_spec_s_branch(
            self, tmp_path: Path
        ) -> None:
            origin = make_origin(tmp_path)
            origin.git("switch", "--quiet", "-c", SPEC_BRANCH)
            origin.commit("docs/b.md")
            origin.git("switch", "--quiet", "main")
            publish, agent = origin.clone("publish"), origin.clone("agent")
            agent.git("switch", "--quiet", SPEC_BRANCH)
            agent.commit("docs/c.md")

            run_receive(
                publish,
                hand_over_from(agent, tmp_path),
                tmp_path,
                AFK_WORKFLOW="afk-run",
                AFK_BRANCH=SPEC_BRANCH,
            )

            assert publish.head() == agent.head()

        def test_leaves_head_on_the_checkout_when_the_agent_made_no_commits(
            self, tmp_path: Path
        ) -> None:
            origin = make_origin(tmp_path)
            publish, agent = origin.clone("publish"), origin.clone("agent")

            run_receive(
                publish,
                hand_over_from(agent, tmp_path),
                tmp_path,
                AFK_WORKFLOW="afk-run",
                AFK_BRANCH="afk/issue-7",
            )

            assert publish.head() == origin.head()

        def test_refuses_agent_commits_that_need_a_commit_the_checkout_lacks(
            self, tmp_path: Path
        ) -> None:
            origin = make_origin(tmp_path)
            publish, agent = origin.clone("publish"), origin.clone("agent")
            agent.git("switch", "--quiet", "-c", "afk/issue-7")
            hidden = agent.commit("docs/b.md")
            agent.git("update-ref", "refs/remotes/origin/hidden", hidden)
            agent.commit("docs/c.md")

            with pytest.raises(SystemExit, match="do not sit on"):
                run_receive(
                    publish,
                    hand_over_from(agent, tmp_path),
                    tmp_path,
                    AFK_WORKFLOW="afk-run",
                    AFK_BRANCH="afk/issue-7",
                )

        @pytest.mark.parametrize(
            "path",
            [
                pytest.param("tools/afk/x.py", id="refuses a change under tools/"),
                pytest.param(".github/x.yml", id="refuses a change under .github/"),
            ],
        )
        def test_refuses_an_agent_commit_that_changes_a_protected_path(
            self, tmp_path: Path, path: str
        ) -> None:
            origin = make_origin(tmp_path)
            publish, agent = origin.clone("publish"), origin.clone("agent")
            agent.git("switch", "--quiet", "-c", "afk/issue-7")
            agent.commit(path)
            agent.commit("docs/b.md")

            with pytest.raises(SystemExit, match=f"Refused to publish: .* {path}\\."):
                run_receive(
                    publish,
                    hand_over_from(agent, tmp_path),
                    tmp_path,
                    AFK_WORKFLOW="afk-run",
                    AFK_BRANCH="afk/issue-7",
                )

    class TestAfkRunPr:
        def test_moves_head_to_the_agent_s_commits_on_the_pr_s_head(
            self, tmp_path: Path
        ) -> None:
            origin = make_origin(tmp_path)
            origin.git("switch", "--quiet", "-c", "feature")
            head = origin.commit("docs/b.md")
            publish, agent = origin.clone("publish"), origin.clone("agent")
            agent.commit("docs/c.md")

            run_receive(
                publish,
                hand_over_from(agent, tmp_path),
                tmp_path,
                AFK_WORKFLOW="afk-run-pr",
                AFK_HEAD_SHA=head,
            )

            assert publish.head() == agent.head()

        def test_refuses_agent_commits_that_leave_out_the_pr_s_head(
            self, tmp_path: Path
        ) -> None:
            origin = make_origin(tmp_path)
            origin.git("switch", "--quiet", "-c", "feature")
            head = origin.commit("docs/b.md")
            origin.git("switch", "--quiet", "main")
            publish, agent = origin.clone("publish"), origin.clone("agent")
            agent.commit("docs/c.md")

            with pytest.raises(SystemExit, match=f"do not sit on {head}"):
                run_receive(
                    publish,
                    hand_over_from(agent, tmp_path),
                    tmp_path,
                    AFK_WORKFLOW="afk-run-pr",
                    AFK_HEAD_SHA=head,
                )

    class TestAfkUpdateBranch:
        def test_takes_a_merge_that_brings_protected_changes_from_main(
            self, tmp_path: Path
        ) -> None:
            origin, head = make_diverged(tmp_path)
            publish, agent = origin.clone("publish"), origin.clone("agent")
            agent.git("switch", "--quiet", "feature")
            agent.git("merge", "--quiet", "--no-edit", "origin/main")

            run_receive(
                publish,
                hand_over_from(agent, tmp_path),
                tmp_path,
                AFK_WORKFLOW="afk-update-branch",
                AFK_HEAD_SHA=head,
                AFK_MAIN_SHA=origin.head(),
            )

            assert publish.head() == agent.head()

        def test_refuses_a_merge_in_which_the_agent_changes_a_protected_path(
            self, tmp_path: Path
        ) -> None:
            origin, head = make_diverged(tmp_path)
            publish, agent = origin.clone("publish"), origin.clone("agent")
            agent.git("switch", "--quiet", "feature")
            agent.git("merge", "--quiet", "--no-commit", "origin/main")
            agent.commit("tools/afk/y.py")

            with pytest.raises(SystemExit, match=r"change tools/afk/y\.py\."):
                run_receive(
                    publish,
                    hand_over_from(agent, tmp_path),
                    tmp_path,
                    AFK_WORKFLOW="afk-update-branch",
                    AFK_HEAD_SHA=head,
                    AFK_MAIN_SHA=origin.head(),
                )

        def test_refuses_a_merged_main_commit_that_main_does_not_hold(
            self, tmp_path: Path
        ) -> None:
            origin, head = make_diverged(tmp_path)
            publish, agent = origin.clone("publish"), origin.clone("agent")
            agent.git("switch", "--quiet", "-c", "fake-main", "origin/main")
            fake_main = agent.commit("tools/afk/y.py")
            agent.git("switch", "--quiet", "feature")
            agent.git("merge", "--quiet", "--no-edit", fake_main)

            with pytest.raises(SystemExit, match=f"{fake_main} is not on main"):
                run_receive(
                    publish,
                    hand_over_from(agent, tmp_path),
                    tmp_path,
                    AFK_WORKFLOW="afk-update-branch",
                    AFK_HEAD_SHA=head,
                    AFK_MAIN_SHA=fake_main,
                )

        def test_refuses_commits_that_leave_out_main(self, tmp_path: Path) -> None:
            origin, head = make_diverged(tmp_path)
            publish, agent = origin.clone("publish"), origin.clone("agent")
            agent.git("switch", "--quiet", "feature")
            agent.commit("docs/c.md")

            with pytest.raises(SystemExit, match=f"do not sit on {origin.head()}"):
                run_receive(
                    publish,
                    hand_over_from(agent, tmp_path),
                    tmp_path,
                    AFK_WORKFLOW="afk-update-branch",
                    AFK_HEAD_SHA=head,
                    AFK_MAIN_SHA=origin.head(),
                )

        def test_leaves_head_on_the_pr_s_head_when_it_already_holds_main(
            self, tmp_path: Path
        ) -> None:
            origin = make_origin(tmp_path)
            origin.git("switch", "--quiet", "-c", "feature")
            head = origin.commit("docs/b.md")
            origin.git("switch", "--quiet", "main")
            publish, agent = origin.clone("publish"), origin.clone("agent")
            agent.git("switch", "--quiet", "feature")

            run_receive(
                publish,
                hand_over_from(agent, tmp_path),
                tmp_path,
                AFK_WORKFLOW="afk-update-branch",
                AFK_HEAD_SHA=head,
                AFK_MAIN_SHA=origin.head(),
            )

            assert publish.head() == head
