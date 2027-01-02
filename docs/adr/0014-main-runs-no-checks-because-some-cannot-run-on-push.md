# A push to `main` runs no checks, because not every check can run on a push

[ADR 0013](0013-gate-ci-areas-by-changed-paths-in-the-entry-workflow.md) made `Publish` call every area's checks workflow on each push to `main`, as the backstop for gaps in the change detection filters.
Not every check can run on a push.
The `infrastructure` checks call [afk-run.yml](../../.github/workflows/afk-run.yml), [afk-run-pr.yml](../../.github/workflows/afk-run-pr.yml) and [afk-update-branch.yml](../../.github/workflows/afk-update-branch.yml) through `workflow_call` as the AFK workflow tests.
A called workflow runs under its caller's event, and `claude-code-action` rejects the `push` event with `Unsupported event type: push`.
Every `Publish` run after the merge of [#495](https://github.com/ltowarek/dust-mite/pull/495) therefore failed in `afk-run-workflow` and `afk-run-pr-workflow`.
`afk-update-branch-workflow` passed only because its canary PR merges `main` without a conflict and so starts no agent.

`Publish` therefore calls no checks workflow, as [ADR 0010](0010-main-runs-no-checks-after-a-merge.md) decided.
A push to `main` runs the build of every devcontainer image that CI jobs run in, every production image publish and every tests workflow, whose Codecov uploads are the reference that pull request comparisons use as their base.
`main` relies on the **Protect main** ruleset, which requires `ci-status` on a branch that is up to date with `main`, so the squash commit that lands has the same tree as the test merge commit that the pull request's CI areas ran on.

A check runs whole or not at all on a trigger: no `if:` skips part of a checks workflow on one event and runs it on another.

Each production image publish needs its own area's tests job, so a push to `main` whose area's tests fail publishes no image of that area ([#501](https://github.com/ltowarek/dust-mite/issues/501)).
A production image publish waits for no other area, so a failure in another area does not hold back an unrelated image.
`CI` keeps its production image builds in parallel with the checks and tests, because a pull request publishes no image.

## Considered Options

- **Skip the AFK workflow tests on a push, with an `if:` on the event name.**
  Rejected: a check runs whole or not at all on a trigger, and only an entry workflow reads the triggering event.
- **An input that turns the AFK workflow tests off, which `Publish` sets.**
  Rejected: `main` would still run part of the checks, with the skip stated in the caller instead of in an `if:`.
- **Publish the production images in parallel with the tests.**
  Rejected: a push whose tests fail would still publish an image of the commit that broke `main`.
- **Publish each production image only after every area's tests pass.**
  Rejected: a failure in another area would hold back an image that the failure does not affect.

## Consequences

- This reverses the backstop of ADR 0013; its change detection on pull requests still holds.
- A path that an area's checks read but its filter omits lets a pull request that changes the path merge without the area's checks, and no later run reports it until a pull request that the filter matches runs the area.
- A path that an area's tests read but its filter omits still turns `main` red after the merge, because `Publish` runs every tests workflow.
- A merge no longer spends the Claude subscription's limits on the AFK workflow tests.
- A production image publish starts only after its area's tests finish, so the car's image waits for the QEMU, UBSan and coverage tests before its ESP-IDF build starts.
- On `main`, a production image's layer cache is written only after its area's tests pass, and a failed area leaves its newest image in GHCR on the last commit whose tests passed.
- A path that an area's checks read but its filter omits can still let an image of a commit whose checks would fail reach GHCR, because `main` runs no checks.
- Removing the up-to-date rule from the **Protect main** ruleset makes `main`'s merged commit untested; this decision must then be revisited.
