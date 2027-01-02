"""Guards that the publish job of an AFK run on a PR takes only commits on its head."""

import json
from pathlib import Path

import pytest

from afk.phases import run_pr_receive
from tests.agent_output import make_pr_run_output
from tests.git_repository import HandOver, make_origin, receive_in

OUTPUT = json.dumps(make_pr_run_output())


class TestRun:
    def test_moves_head_to_the_agent_s_commits_on_the_pr_s_head(
        self, tmp_path: Path
    ) -> None:
        origin = make_origin(tmp_path)
        origin.git("switch", "--quiet", "-c", "feature")
        head = origin.commit("docs/b.md")
        publish, agent = origin.clone("publish"), origin.clone("agent")
        agent.commit("docs/c.md")

        receive_in(
            run_pr_receive.run,
            publish,
            HandOver(agent, OUTPUT),
            tmp_path,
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
            receive_in(
                run_pr_receive.run,
                publish,
                HandOver(agent, OUTPUT),
                tmp_path,
                AFK_HEAD_SHA=head,
            )

    def test_refuses_invalid_output(self, tmp_path: Path) -> None:
        origin = make_origin(tmp_path)
        publish, agent = origin.clone("publish"), origin.clone("agent")
        agent.commit("docs/b.md")
        output = make_pr_run_output()
        del output["thread_replies"]

        with pytest.raises(SystemExit) as refusal:
            receive_in(
                run_pr_receive.run,
                publish,
                HandOver(agent, json.dumps(output)),
                tmp_path,
                AFK_HEAD_SHA=origin.head(),
            )

        assert (str(refusal.value), publish.head()) == (
            "Refused to publish: The agent's structured output does not match its "
            "schema at `$`: `thread_replies` is missing.",
            origin.head(),
        )
