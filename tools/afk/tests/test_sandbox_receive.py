"""Guards how a car agent session takes in its agent's hand-over from the sandbox."""

import json
from collections.abc import Mapping, Sequence
from functools import partial
from pathlib import Path

import pytest

from afk import sandbox_receive
from afk.runner import Runner
from afk.sandbox_receive import block
from afk.writer import Writer
from tests.git_repository import GIT, hand_over_from, make_origin
from tests.test_doubles import GhSpy, GitSpy, read_outputs

BASE = "base123"
OUTPUT = '{"outcome": "passed"}'
GIT_READS = {
    ("rev-parse", "HEAD"): "old999\n",
    ("rev-list", "--count", f"HEAD..{BASE}"): "0\n",
    ("--no-replace-objects", "log"): "docs/a.md\0",
}
PROTECTED = (
    "Refused to publish: the agent's commits change tools/x.py. "
    "Code under .github/ and tools/ runs with the AFK App's write token, "
    "so only a human changes it."
)
NOT_ON_BASE = f"Refused to publish: the agent's commits do not sit on {BASE}."


def make_hand_over(tmp_path: Path, bundle: bytes | None = None) -> Path:
    """Return a work folder with the agent's output and, if given, its bundle."""
    work = tmp_path / "work"
    work.mkdir()
    (work / "agent-output.json").write_text(OUTPUT)
    if bundle is not None:
        (work / "agent.bundle").write_bytes(bundle)
    return work


def make_refusal_effects(reason: str) -> list[dict[str, object]]:
    body = (
        f"The car agent session refused its agent's hand-over.\n\n**Reason:** {reason}"
    )
    return [
        {"type": "EditLabels", "number": 7, "add": ["afk:blocked"], "remove": []},
        {"type": "Comment", "number": 7, "body": body},
    ]


def receive(
    git: Runner, env: dict[str, str], work: Path, base: str, tmp_path: Path
) -> tuple[bool, dict[str, str], object]:
    """Receive the hand-over in `work` as a dry run; return its result and outputs."""
    out = tmp_path / "out"
    # A car agent session runs outside GitHub Actions, so it has no run to link.
    env = {
        **{k: v for k, v in env.items() if k != "GITHUB_RUN_ID"},
        "AFK_DRY_RUN": "true",
        "AFK_AGENT_WORK_PATH": str(work),
    }
    writer = Writer(GhSpy(), git, env, out)
    received = sandbox_receive.receive_hand_over(
        git, env, writer, base, partial(block, 7)
    )
    writer.report()
    outputs = read_outputs(out)
    return received, outputs, json.loads(outputs["effects"])


class TestReceiveHandOver:
    def test_takes_in_the_agent_s_output(self, tmp_path: Path) -> None:
        work = make_hand_over(tmp_path, b"bundle")

        received, outputs, effects = receive(
            GitSpy(GIT_READS), {}, work, BASE, tmp_path
        )

        assert (received, outputs["agent-output"], effects) == (True, OUTPUT, [])

    @pytest.mark.parametrize(
        ("reads", "failing", "reason"),
        [
            pytest.param(
                {},
                ("fetch",),
                NOT_ON_BASE,
                id="refuses a bundle that cannot be fetched",
            ),
            pytest.param(
                {("rev-list", "--count", f"HEAD..{BASE}"): "1\n"},
                None,
                NOT_ON_BASE,
                id="refuses commits that do not build on the base",
            ),
            pytest.param(
                {("--no-replace-objects", "log"): "docs/a.md\0tools/x.py\0"},
                None,
                PROTECTED,
                id="refuses commits that change a protected path",
            ),
        ],
    )
    def test_refuses_the_commits(
        self,
        tmp_path: Path,
        reads: dict[tuple[str, ...], str],
        failing: tuple[str, ...] | None,
        reason: str,
    ) -> None:
        work = make_hand_over(tmp_path, b"bundle")
        git = GitSpy({**GIT_READS, **reads}, failing)

        received, _, effects = receive(git, {}, work, BASE, tmp_path)

        assert (received, effects) == (False, make_refusal_effects(reason))

    def test_runs_git_only_in_the_clone_it_is_run_from(self, tmp_path: Path) -> None:
        origin = make_origin(tmp_path)
        desk, agent = origin.clone("desk"), origin.clone("agent")
        tip = agent.commit("docs/b.md")
        work = hand_over_from(agent, tmp_path)
        # As a car agent session runs it: from its clone, with no git variable set.
        env = {
            k: v for k, v in desk.env.items() if k not in ("GIT_DIR", "GIT_WORK_TREE")
        }

        def git_in_desk(args: Sequence[str], env: Mapping[str, str]) -> str:
            return GIT(["-C", str(desk.path), *args], env)

        received, _, _ = receive(git_in_desk, env, work, origin.head(), tmp_path)

        fetched_in_agent = (agent.path / ".git" / "FETCH_HEAD").exists()
        assert (received, desk.head(), fetched_in_agent) == (True, tip, False)

    def test_stays_on_the_base_without_a_bundle(self, tmp_path: Path) -> None:
        origin = make_origin(tmp_path)
        desk, agent = origin.clone("desk"), origin.clone("agent")
        work = hand_over_from(agent, tmp_path)

        received, _, effects = receive(GIT, desk.env, work, origin.head(), tmp_path)

        assert (received, effects, desk.head()) == (True, [], origin.head())

    def test_refuses_a_protected_path_and_leaves_head(self, tmp_path: Path) -> None:
        origin = make_origin(tmp_path)
        desk, agent = origin.clone("desk"), origin.clone("agent")
        agent.commit("tools/x.py")
        work = hand_over_from(agent, tmp_path)

        received, _, effects = receive(GIT, desk.env, work, origin.head(), tmp_path)

        assert (received, effects, desk.head()) == (
            False,
            make_refusal_effects(PROTECTED),
            origin.head(),
        )

    def test_refuses_an_unreadable_bundle_and_leaves_head(self, tmp_path: Path) -> None:
        origin = make_origin(tmp_path)
        desk = origin.clone("desk")
        work = make_hand_over(tmp_path, b"not a bundle")
        base = origin.head()

        received, _, effects = receive(GIT, desk.env, work, base, tmp_path)

        assert (received, effects, desk.head()) == (
            False,
            make_refusal_effects(
                f"Refused to publish: the agent's commits do not sit on {base}."
            ),
            base,
        )

    def test_refuses_commits_that_rewrite_the_base(self, tmp_path: Path) -> None:
        origin = make_origin(tmp_path)
        base = origin.commit("docs/b.md")
        desk, agent = origin.clone("desk"), origin.clone("agent")
        agent.git("reset", "--quiet", "--hard", "HEAD~1")
        agent.commit("docs/c.md")
        work = hand_over_from(agent, tmp_path)

        received, _, effects = receive(GIT, desk.env, work, base, tmp_path)

        assert (received, effects, desk.head()) == (
            False,
            make_refusal_effects(
                f"Refused to publish: the agent's commits do not sit on {base}."
            ),
            base,
        )
