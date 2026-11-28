"""Guards that a publish job takes in agent commits, refusing protected paths."""

import functools
from pathlib import Path

import pytest

from afk import receive
from tests.git_repository import OUTPUT, make_origin, receive_in


class TestReceive:
    def test_moves_head_to_the_agent_s_commits_and_sets_its_output(
        self, tmp_path: Path
    ) -> None:
        origin = make_origin(tmp_path)
        publish, agent = origin.clone("publish"), origin.clone("agent")
        agent.commit("docs/b.md")

        outputs = receive_in(
            functools.partial(receive.receive, base=origin.head()),
            publish,
            agent,
            tmp_path,
        )

        assert (outputs, publish.head()) == ({"agent-output": OUTPUT}, agent.head())

    def test_leaves_head_on_the_base_when_the_agent_made_no_commits(
        self, tmp_path: Path
    ) -> None:
        origin = make_origin(tmp_path)
        publish, agent = origin.clone("publish"), origin.clone("agent")

        receive_in(
            functools.partial(receive.receive, base=origin.head()),
            publish,
            agent,
            tmp_path,
        )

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
            receive_in(
                functools.partial(receive.receive, base=origin.head()),
                publish,
                agent,
                tmp_path,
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
        agent.commit(path)
        agent.commit("docs/b.md")

        with pytest.raises(SystemExit, match=f"Refused to publish: .* {path}\\."):
            receive_in(
                functools.partial(receive.receive, base=origin.head()),
                publish,
                agent,
                tmp_path,
            )
