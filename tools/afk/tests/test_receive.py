"""Guards that a publish job takes in agent commits, refusing protected paths."""

import json
from pathlib import Path

import pytest

from afk import receive
from afk.agent_output import TICKET_RUN
from afk.writer import Writer
from tests.agent_output import make_output
from tests.git_repository import GIT, Repository, hand_over_from, make_origin
from tests.test_doubles import GhSpy, GitSpy, read_outputs


def receive_from(
    agent: Repository, publish: Repository, base: str, tmp_path: Path
) -> None:
    work = hand_over_from(agent, tmp_path)
    receive.receive(GIT, {**publish.env, "AFK_AGENT_WORK_PATH": str(work)}, base)


class TestReceive:
    def test_moves_head_to_the_agent_s_commits(self, tmp_path: Path) -> None:
        origin = make_origin(tmp_path)
        publish, agent = origin.clone("publish"), origin.clone("agent")
        agent.commit("docs/b.md")

        receive_from(agent, publish, origin.head(), tmp_path)

        assert publish.head() == agent.head()

    def test_leaves_head_on_the_base_when_the_agent_made_no_commits(
        self, tmp_path: Path
    ) -> None:
        origin = make_origin(tmp_path)
        publish, agent = origin.clone("publish"), origin.clone("agent")

        receive_from(agent, publish, origin.head(), tmp_path)

        assert publish.head() == origin.head()

    def test_refuses_agent_commits_that_need_a_commit_the_checkout_lacks(
        self, tmp_path: Path
    ) -> None:
        origin = make_origin(tmp_path)
        publish, agent = origin.clone("publish"), origin.clone("agent")
        hidden = agent.commit("docs/b.md")
        agent.git("update-ref", "refs/remotes/origin/hidden", hidden)
        agent.commit("docs/c.md")

        with pytest.raises(SystemExit, match="do not sit on"):
            receive_from(agent, publish, origin.head(), tmp_path)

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
        agent.commit(path)
        agent.commit("docs/b.md")

        with pytest.raises(SystemExit, match=f"Refused to publish: .* {path}\\."):
            receive_from(agent, publish, origin.head(), tmp_path)


class TestTakeInOutput:
    def test_sets_the_agent_s_output(self, tmp_path: Path) -> None:
        text = json.dumps(make_output())
        (tmp_path / "agent-output.json").write_text(text)
        env = {"AFK_AGENT_WORK_PATH": str(tmp_path)}
        output = tmp_path / "output"

        receive.take_in_output(env, Writer(GhSpy(), GitSpy(), env, output), TICKET_RUN)

        assert read_outputs(output) == {"agent-output": text}
