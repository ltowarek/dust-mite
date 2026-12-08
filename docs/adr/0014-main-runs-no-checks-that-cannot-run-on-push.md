# A push to `main` runs no checks, because not every check can run on a push

[ADR 0013](0013-gate-ci-areas-by-changed-paths-in-the-entry-workflow.md) made `Publish` call every area's checks workflow on each push to `main`, as the backstop for gaps in the change detection filters.
Not every check can run on a push.
The `infrastructure` checks call [afk-run.yml](../../.github/workflows/afk-run.yml), [afk-run-pr.yml](../../.github/workflows/afk-run-pr.yml) and [afk-update-branch.yml](../../.github/workflows/afk-update-branch.yml) through `workflow_call` as the AFK workflow tests.
A called workflow runs under its caller's event, and `claude-code-action` rejects the `push` event with `Unsupported event type: push`.
Every `Publish` run after the merge of [#495](https://github.com/ltowarek/dust-mite/pull/495) therefore failed in `afk-run-workflow` and `afk-run-pr-workflow`.
`afk-update-branch-workflow` passed only because its canary PR merges `main` without a conflict and so starts no agent.

`Publish` therefore calls no checks workflow, as [ADR 0010](0010-main-runs-no-checks-after-a-merge.md) decided.
A push to `main` runs every devcontainer image build, every production image publish and every tests workflow, whose Codecov uploads are the reference that pull request comparisons use as their base.
`main` relies on the **Protect main** ruleset, which requires `ci-status` on a branch that is up to date with `main`, so the squash commit that lands has the same tree as the test merge commit that the pull request's CI areas ran on.

A check runs whole or not at all on a trigger: no `if:` skips part of a checks workflow on one event and runs it on another.
A test in the `afk` package walks every workflow and local action from each event that starts it, whatever their `if:` conditions, and fails when a `claude-code-action` step is reachable under an event that the action rejects.

## Considered Options

- **Skip the AFK workflow tests on a push, with an `if:` on the event name.**
  Rejected: `main` would then run a partial set of checks that reads as the full backstop, and the reusable workflow would read the triggering event, which ADR 0010 keeps in the entry workflows.
- **An input that turns the AFK workflow tests off, which `Publish` sets.**
  Rejected: it leaves the same partial backstop, stated in the caller instead of in an `if:`.
- **Dispatch every AFK workflow test from `Publish` as a `workflow_dispatch`.**
  Rejected: a dispatched run's effects outputs are not readable by the run that dispatched it, so the assertion jobs cannot check them, and a dispatched run tests the tip of `main` rather than the pushed commit.

## Consequences

- This reverses the backstop of ADR 0013; its change detection on pull requests still holds.
- A path that an area's checks read but its filter omits lets a pull request that changes the path merge without the area's checks, and no later run reports it until a pull request that the filter matches runs the area.
- A path that an area's tests read but its filter omits still turns `main` red after the merge, because `Publish` runs every tests workflow.
- A merge no longer spends the Claude subscription's limits on the AFK workflow tests.
- Removing the up-to-date rule from the **Protect main** ruleset makes `main`'s merged commit untested; this decision must then be revisited.
