"""Guards how an AFK update-branch run merges `main` into the PR's head."""

import subprocess
from pathlib import Path

import pytest

from afk.phases import update_branch_merge
from afk.writer import Writer
from tests.git_repository import GIT, Repository, make_origin
from tests.test_doubles import GhSpy, GitSpy, read_outputs

ENV = {
    "AFK_BOT_NAME": "afk[bot]",
    "AFK_BOT_ID": "900",
    "GH_REPO": "owner/repo",
    "GITHUB_SERVER_URL": "https://github.com",
    "GITHUB_RUN_ID": "99",
}
MAIN = ("rev-parse", "origin/main")
BEHIND = ("rev-list", "--count", "HEAD..origin/main")
MERGE = ("merge", "--no-edit", "origin/main")


def merge(head: Repository, tmp_path: Path) -> dict[str, str]:
    env = {**head.env, **ENV}
    output = tmp_path / "output"
    update_branch_merge.run(GIT, env, Writer(GhSpy(), GIT, env, output))
    return read_outputs(output)


def make_head(origin: Repository) -> Repository:
    """Return a checkout of a PR's head that holds one commit beyond `main`."""
    head = origin.clone("head")
    head.commit("docs/b.md")
    return head


def advance_main(origin: Repository, head: Repository, path: str) -> str:
    """Commit to `path` on `main`, fetch it into `head`, and return the commit."""
    commit = origin.commit(path, text="main\n")
    head.git("fetch", "--quiet")
    return commit


class TestRun:
    def test_commits_as_the_app_s_bot(self, tmp_path: Path) -> None:
        head = make_head(make_origin(tmp_path))

        merge(head, tmp_path)

        assert (head.git("config", "user.name"), head.git("config", "user.email")) == (
            "afk[bot]\n",
            "900+afk[bot]@users.noreply.github.com\n",
        )

    def test_merges_nothing_when_the_branch_already_contains_main(
        self, tmp_path: Path
    ) -> None:
        origin = make_origin(tmp_path)
        head = make_head(origin)
        before = head.head()

        outputs = merge(head, tmp_path)

        assert (outputs, head.head()) == (
            {"main-sha": origin.head(), "merge": "up-to-date"},
            before,
        )

    def test_merges_main_without_conflicts(self, tmp_path: Path) -> None:
        origin = make_origin(tmp_path)
        head = make_head(origin)
        before = head.head()
        main = advance_main(origin, head, "docs/c.md")

        outputs = merge(head, tmp_path)

        assert (outputs, head.git("rev-parse", "HEAD^1", "HEAD^2")) == (
            {"main-sha": main, "merge": "clean"},
            f"{before}\n{main}\n",
        )

    def test_leaves_the_conflicts_for_the_agent(self, tmp_path: Path) -> None:
        origin = make_origin(tmp_path)
        head = make_head(origin)
        main = advance_main(origin, head, "docs/b.md")

        outputs = merge(head, tmp_path)

        assert (outputs, head.git("diff", "--name-only", "--diff-filter=U")) == (
            {"main-sha": main, "merge": "conflict"},
            "docs/b.md\n",
        )

    def test_fails_when_the_merge_fails_without_conflicts(self, tmp_path: Path) -> None:
        git = GitSpy({MAIN: "main123\n", BEHIND: "2\n"}, failing=MERGE)
        output = tmp_path / "output"

        with pytest.raises(subprocess.CalledProcessError):
            update_branch_merge.run(git, ENV, Writer(GhSpy(), git, ENV, output))
