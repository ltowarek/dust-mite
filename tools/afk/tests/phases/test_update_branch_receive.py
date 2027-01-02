"""Guards that an update-branch publish job takes only the agent's merge of main."""

import json
from pathlib import Path

import pytest

from afk.phases import update_branch_receive
from tests.agent_output import make_update_branch_output
from tests.git_repository import HandOver, Repository, make_origin, receive_in

OUTPUT = json.dumps(make_update_branch_output())


def make_diverged(tmp_path: Path) -> tuple[Repository, str]:
    """Return a repository whose `main` changes tools/ beside `feature`, and its tip."""
    origin = make_origin(tmp_path)
    origin.git("switch", "--quiet", "-c", "feature")
    head = origin.commit("docs/b.md")
    origin.git("switch", "--quiet", "main")
    origin.commit("tools/afk/x.py")
    return origin, head


def make_uncommitted_refusal(main: str) -> str:
    return (
        "Refused to publish: the agent's commits do not contain the merged commit "
        f"`{main}` of main, so the merge is not committed."
    )


class TestRun:
    def test_takes_a_merge_that_brings_protected_changes_from_main(
        self, tmp_path: Path
    ) -> None:
        origin, head = make_diverged(tmp_path)
        publish, agent = origin.clone("publish"), origin.clone("agent")
        agent.git("switch", "--quiet", "feature")
        agent.git("merge", "--quiet", "--no-edit", "origin/main")

        receive_in(
            update_branch_receive.run,
            publish,
            HandOver(agent, OUTPUT),
            tmp_path,
            AFK_HEAD_SHA=head,
            AFK_MERGE="conflict",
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
            receive_in(
                update_branch_receive.run,
                publish,
                HandOver(agent, OUTPUT),
                tmp_path,
                AFK_HEAD_SHA=head,
                AFK_MERGE="conflict",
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
            receive_in(
                update_branch_receive.run,
                publish,
                HandOver(agent, OUTPUT),
                tmp_path,
                AFK_HEAD_SHA=head,
                AFK_MERGE="conflict",
                AFK_MAIN_SHA=fake_main,
            )

    def test_refuses_commits_that_leave_out_main(self, tmp_path: Path) -> None:
        origin, head = make_diverged(tmp_path)
        publish, agent = origin.clone("publish"), origin.clone("agent")
        agent.git("switch", "--quiet", "feature")
        agent.commit("docs/c.md")

        with pytest.raises(SystemExit) as refusal:
            receive_in(
                update_branch_receive.run,
                publish,
                HandOver(agent, OUTPUT),
                tmp_path,
                AFK_HEAD_SHA=head,
                AFK_MERGE="conflict",
                AFK_MAIN_SHA=origin.head(),
            )

        assert str(refusal.value) == make_uncommitted_refusal(origin.head())

    def test_refuses_a_merge_that_the_agent_left_uncommitted(
        self, tmp_path: Path
    ) -> None:
        origin, head = make_diverged(tmp_path)
        publish, agent = origin.clone("publish"), origin.clone("agent")
        agent.git("switch", "--quiet", "feature")
        agent.git("merge", "--quiet", "--no-commit", "origin/main")

        with pytest.raises(SystemExit) as refusal:
            receive_in(
                update_branch_receive.run,
                publish,
                HandOver(agent, OUTPUT),
                tmp_path,
                AFK_HEAD_SHA=head,
                AFK_MERGE="conflict",
                AFK_MAIN_SHA=origin.head(),
            )

        assert str(refusal.value) == make_uncommitted_refusal(origin.head())

    def test_leaves_head_on_the_pr_s_head_when_it_already_holds_main(
        self, tmp_path: Path
    ) -> None:
        origin = make_origin(tmp_path)
        origin.git("switch", "--quiet", "-c", "feature")
        head = origin.commit("docs/b.md")
        origin.git("switch", "--quiet", "main")
        publish, agent = origin.clone("publish"), origin.clone("agent")
        agent.git("switch", "--quiet", "feature")

        receive_in(
            update_branch_receive.run,
            publish,
            HandOver(agent, ""),
            tmp_path,
            AFK_HEAD_SHA=head,
            AFK_MERGE="up-to-date",
            AFK_MAIN_SHA=origin.head(),
        )

        assert publish.head() == head

    def test_refuses_a_conflict_without_output(self, tmp_path: Path) -> None:
        origin, head = make_diverged(tmp_path)
        publish, agent = origin.clone("publish"), origin.clone("agent")
        agent.git("switch", "--quiet", "feature")
        agent.git("merge", "--quiet", "--no-edit", "origin/main")

        with pytest.raises(SystemExit) as refusal:
            receive_in(
                update_branch_receive.run,
                publish,
                HandOver(agent, ""),
                tmp_path,
                AFK_HEAD_SHA=head,
                AFK_MERGE="conflict",
                AFK_MAIN_SHA=origin.head(),
            )

        assert (str(refusal.value), publish.head()) == (
            "Refused to publish: The agent handed over no structured output.",
            origin.head(),
        )
