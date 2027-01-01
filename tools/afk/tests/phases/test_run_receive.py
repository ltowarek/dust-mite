"""Guards that an AFK run's publish job takes only commits on the run's base."""

import json
from pathlib import Path

import pytest

from afk.phases import run_receive
from tests.agent_output import make_output
from tests.git_repository import HandOver, make_origin, receive_in

OUTPUT = json.dumps(make_output())

SPEC_BRANCH = "agent/prd-412-auto-merge"


class TestRun:
    def test_moves_head_to_the_agent_s_commits_on_a_new_branch(
        self, tmp_path: Path
    ) -> None:
        origin = make_origin(tmp_path)
        publish, agent = origin.clone("publish"), origin.clone("agent")
        agent.git("switch", "--quiet", "-c", "afk/issue-7")
        agent.commit("docs/b.md")

        receive_in(
            run_receive.run,
            publish,
            HandOver(agent, OUTPUT),
            tmp_path,
            AFK_BRANCH="afk/issue-7",
        )

        assert publish.head() == agent.head()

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
            receive_in(
                run_receive.run,
                publish,
                HandOver(agent, OUTPUT),
                tmp_path,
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
            receive_in(
                run_receive.run,
                publish,
                HandOver(agent, OUTPUT),
                tmp_path,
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

        receive_in(
            run_receive.run,
            publish,
            HandOver(agent, OUTPUT),
            tmp_path,
            AFK_BRANCH=SPEC_BRANCH,
        )

        assert publish.head() == agent.head()

    def test_refuses_invalid_output(self, tmp_path: Path) -> None:
        origin = make_origin(tmp_path)
        publish, agent = origin.clone("publish"), origin.clone("agent")
        agent.commit("docs/b.md")
        output = make_output()
        del output["outcome"]["done"]["pr_body"]

        with pytest.raises(SystemExit) as refusal:
            receive_in(
                run_receive.run,
                publish,
                HandOver(agent, json.dumps(output)),
                tmp_path,
                AFK_BRANCH="afk/issue-7",
            )

        assert (str(refusal.value), publish.head()) == (
            "Refused to publish: The agent's structured output does not match its "
            "schema at `$.outcome.done`: `pr_body` is missing.",
            origin.head(),
        )
