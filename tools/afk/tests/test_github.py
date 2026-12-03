"""Guards the workflow run URL the phases link."""

from afk.github import run_url


def test_run_url_links_the_workflow_run_from_the_environment() -> None:
    env = {
        "GITHUB_SERVER_URL": "https://github.com",
        "GH_REPO": "owner/repo",
        "GITHUB_RUN_ID": "99",
    }

    assert run_url(env) == "https://github.com/owner/repo/actions/runs/99"
