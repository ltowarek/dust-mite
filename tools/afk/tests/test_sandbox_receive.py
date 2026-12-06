"""Guards how a car agent session takes in its agent's hand-over from the sandbox."""

import json
from pathlib import Path

import pytest

from afk import sandbox_receive
from afk.runner import Runner
from afk.writer import Writer
from tests.git_repository import GIT, Repository, make_origin
from tests.test_doubles import GhSpy, GitCall, GitSpy, read_outputs

BASE = "base123"
OUTPUT = '{"outcome": "passed"}'
ENV = {
    "GH_REPO": "owner/repo",
    "GITHUB_SERVER_URL": "https://github.com",
    "GITHUB_RUN_ID": "99",
    "AFK_DRY_RUN": "true",
}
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


def make_work(path: Path) -> Path:
    path.mkdir()
    (path / "agent-output.json").write_text(OUTPUT)
    return path


def make_refusal_effects(reason: str) -> list[dict[str, object]]:
    body = (
        "The car agent session refused its agent's hand-over.\n\n"
        f"**Reason:** {reason}\n\n"
        "**Run:** https://github.com/owner/repo/actions/runs/99"
    )
    return [
        {"type": "EditLabels", "number": 7, "add": ["afk:blocked"], "remove": []},
        {"type": "Comment", "number": 7, "body": body},
    ]


def receive(
    git: Runner, env: dict[str, str], work: Path, base: str, tmp_path: Path
) -> tuple[bool, dict[str, str], list[dict[str, object]]]:
    """Receive the hand-over in `work` as a dry run; return its result and outputs."""
    out = tmp_path / "out"
    env = {**env, **ENV, "AFK_AGENT_WORK_PATH": str(work)}
    writer = Writer(GhSpy(), git, env, out)
    received = sandbox_receive.receive_hand_over(git, env, writer, base, 7)
    writer.report()
    outputs = read_outputs(out)
    return received, outputs, json.loads(outputs["effects"])


class TestReceiveHandOver:
    def test_moves_head_to_the_agent_s_commits(self, tmp_path: Path) -> None:
        work = make_work(tmp_path / "work")
        (work / "agent.bundle").write_text("bundle")
        git = GitSpy(GIT_READS)

        received, outputs, effects = receive(git, {}, work, BASE, tmp_path)

        bundle = str(work / "agent.bundle")
        assert (received, outputs["agent-output"], effects, git.calls) == (
            True,
            OUTPUT,
            [],
            [
                GitCall(["rev-parse", "HEAD"], {}),
                GitCall(["fetch", "--quiet", bundle, "HEAD"], {}),
                GitCall(["update-ref", "--no-deref", "HEAD", "FETCH_HEAD"], {}),
                GitCall(["rev-list", "--count", f"HEAD..{BASE}"], {}),
                GitCall(
                    [
                        "--no-replace-objects",
                        "log",
                        "-z",
                        "--format=",
                        "--name-only",
                        "--no-renames",
                        "--diff-merges=first-parent",
                        f"{BASE}..HEAD",
                    ],
                    {},
                ),
            ],
        )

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
    def test_refuses_the_commits_and_moves_head_back(
        self,
        tmp_path: Path,
        reads: dict[tuple[str, ...], str],
        failing: tuple[str, ...] | None,
        reason: str,
    ) -> None:
        work = make_work(tmp_path / "work")
        (work / "agent.bundle").write_text("bundle")
        git = GitSpy({**GIT_READS, **reads}, failing)

        received, _, effects = receive(git, {}, work, BASE, tmp_path)

        assert (received, effects, git.calls[-1]) == (
            False,
            make_refusal_effects(reason),
            GitCall(["update-ref", "--no-deref", "HEAD", "old999"], {}),
        )

    class TestWithRealGit:
        @staticmethod
        def receive_from(
            agent: Repository, desk: Repository, base: str, tmp_path: Path
        ) -> tuple[bool, list[dict[str, object]]]:
            """Bundle the agent's commits after `base`, then take them into `desk`."""
            work = make_work(tmp_path / "work")
            commits = agent.git("rev-list", "--count", f"{base}..HEAD").strip()
            if commits != "0":
                bundle = str(work / "agent.bundle")
                agent.git("bundle", "create", "--quiet", bundle, "HEAD", "--not", base)
            received, _, effects = receive(GIT, desk.env, work, base, tmp_path)
            return received, effects

        def test_takes_the_agent_s_commits(self, tmp_path: Path) -> None:
            origin = make_origin(tmp_path)
            desk, agent = origin.clone("desk"), origin.clone("agent")
            tip = agent.commit("docs/b.md")

            received, _ = self.receive_from(agent, desk, origin.head(), tmp_path)

            assert (received, desk.head()) == (True, tip)

        def test_stays_on_the_base_without_a_bundle(self, tmp_path: Path) -> None:
            origin = make_origin(tmp_path)
            desk, agent = origin.clone("desk"), origin.clone("agent")

            received, effects = self.receive_from(agent, desk, origin.head(), tmp_path)

            assert (received, effects, desk.head()) == (True, [], origin.head())

        def test_refuses_a_protected_path_and_leaves_head(self, tmp_path: Path) -> None:
            origin = make_origin(tmp_path)
            desk, agent = origin.clone("desk"), origin.clone("agent")
            agent.commit("tools/x.py")

            received, effects = self.receive_from(agent, desk, origin.head(), tmp_path)

            assert (received, effects, desk.head()) == (
                False,
                make_refusal_effects(PROTECTED),
                origin.head(),
            )

        def test_refuses_commits_that_rewrite_the_base(self, tmp_path: Path) -> None:
            origin = make_origin(tmp_path)
            base = origin.commit("docs/b.md")
            desk, agent = origin.clone("desk"), origin.clone("agent")
            agent.git("reset", "--quiet", "--hard", "HEAD~1")
            agent.commit("docs/c.md")

            received, effects = self.receive_from(agent, desk, base, tmp_path)

            assert (received, effects, desk.head()) == (
                False,
                make_refusal_effects(
                    f"Refused to publish: the agent's commits do not sit on {base}."
                ),
                base,
            )
