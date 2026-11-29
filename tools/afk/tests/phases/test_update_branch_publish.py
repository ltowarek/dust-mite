"""Guards what an AFK update-branch run pushes and comments after merging `main`."""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

from afk.effects import Comment, EditLabels, PushBranch
from afk.github import PullRequest
from afk.phases import update_branch_publish
from afk.phases.update_branch_merge import Merge
from afk.phases.update_branch_publish import Merged, plan
from afk.writer import Writer
from tests.test_doubles import GhSpy, GitSpy, read_outputs

RUN_URL = "https://github.com/owner/repo/actions/runs/77"
PR = PullRequest(number=9, branch="feature", head_sha="head123")
MERGED = Merged(main="main456", merge=Merge.CLEAN, run_url=RUN_URL)
PUSH = PushBranch(repository="owner/repo", branch="feature", lease="head123")


def make_conflict_output(**fields: object) -> dict[str, Any]:
    return {"conflict_summary": "Kept both lines.", "needs_dut_run": False, **fields}


class TestPlan:
    def test_comments_that_an_up_to_date_branch_needs_no_push(self) -> None:
        merged = replace(MERGED, merge=Merge.UP_TO_DATE)

        assert plan({}, PR, merged, repository="owner/repo") == [
            Comment(
                number=9,
                body="The branch already contains `main` (main456); this AFK run "
                f"pushed nothing.\n\n**Run:** {RUN_URL}\n",
            )
        ]

    def test_pushes_a_clean_merge_with_a_lease_on_the_pr_s_head(self) -> None:
        assert plan({}, PR, MERGED, repository="owner/repo") == [
            PUSH,
            Comment(
                number=9,
                body="Merged `main` (main456) into the branch with no conflicts."
                f"\n\n**Run:** {RUN_URL}\n",
            ),
        ]

    def test_comments_the_agent_s_resolution_and_the_follow_ups_already_covered(
        self,
    ) -> None:
        merged = replace(MERGED, merge=Merge.CONFLICT)
        output = make_conflict_output(
            already_covered=[{"problem": "The camera\n breaks.", "covered_by": 30}]
        )

        assert plan(output, PR, merged, repository="owner/repo") == [
            PUSH,
            Comment(
                number=9,
                body="> *Conflicts with `main` (main456) resolved by an AFK agent "
                f"session.* ([run]({RUN_URL}))\n\nKept both lines.\n"
                "\n## Follow-ups already covered\n\n"
                "- The camera breaks. Covered by #30.\n",
            ),
        ]

    def test_labels_the_pr_for_the_car_when_the_resolution_needs_a_dut_run(
        self,
    ) -> None:
        merged = replace(MERGED, merge=Merge.CONFLICT)
        output = make_conflict_output(needs_dut_run=True, car_variant="copper")

        assert plan(output, PR, merged, repository="owner/repo") == [
            PUSH,
            Comment(
                number=9,
                body="> *Conflicts with `main` (main456) resolved by an AFK agent "
                f"session.* ([run]({RUN_URL}))\n\nKept both lines.\n",
            ),
            EditLabels(number=9, add=("needs-car:copper",)),
        ]


ENV = {
    "AFK_PR": "9",
    "AFK_BRANCH": "feature",
    "AFK_HEAD_SHA": "head123",
    "AFK_MAIN_SHA": "main456",
    "AFK_MERGE": "conflict",
    "AFK_AGENT_OUTPUT": json.dumps(make_conflict_output()),
    "AFK_APP_TOKEN": "app-token",
    "AFK_DRY_RUN": "true",
    "GH_REPO": "owner/repo",
    "GITHUB_SERVER_URL": "https://github.com",
    "GITHUB_RUN_ID": "77",
}


def publish(
    git: GitSpy, tmp_path: Path, **env: str
) -> tuple[dict[str, str], list[dict[str, Any]]]:
    output = tmp_path / "output"
    merged_env = {**ENV, **env}
    writer = Writer(GhSpy(), git, merged_env, output)
    update_branch_publish.run(merged_env, writer)
    writer.report()
    outputs = read_outputs(output)
    return outputs, json.loads(outputs.get("effects", "null"))


class TestRun:
    def test_reads_neither_the_agent_nor_its_files_after_a_clean_merge(
        self, tmp_path: Path
    ) -> None:
        git = GitSpy()

        _, effects = publish(git, tmp_path, AFK_MERGE="clean", AFK_AGENT_OUTPUT="")

        assert git.calls == []
        assert [e["type"] for e in effects] == ["PushBranch", "Comment"]

    def test_plans_the_push_and_comment_after_a_resolved_conflict(
        self, tmp_path: Path
    ) -> None:
        git = GitSpy()

        _, effects = publish(git, tmp_path)

        assert git.calls == []
        assert effects == [
            {
                "type": "PushBranch",
                "repository": "owner/repo",
                "branch": "feature",
                "lease": "head123",
            },
            {
                "type": "Comment",
                "number": 9,
                "body": "> *Conflicts with `main` (main456) resolved by an AFK agent "
                f"session.* ([run]({RUN_URL}))\n\nKept both lines.\n",
            },
        ]
