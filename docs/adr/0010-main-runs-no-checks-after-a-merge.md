# A push to `main` runs no checks, only publish work

Reversed by [ADR 0013](0013-gate-ci-areas-by-changed-paths-in-the-entry-workflow.md): a push to `main` now runs every check as well, as the backstop for gaps in the filters that gate pull requests.
Reinstated by [ADR 0014](0014-main-runs-no-checks-because-some-cannot-run-on-push.md): a push to `main` runs no checks again, because the AFK workflow tests cannot run on a push.
The rule that a branch must be up to date with `main` before it merges still holds.

Every push to `main` reran all of CI: each area's linters, formatters, type checks and clang-tidy, the AFK workflow tests against the canary ticket and the canary PR, and the tests, all of which had already run on the pull request.
Only part of that run did anything that a pull request cannot do: publishing the GHCR images, writing the devcontainer `buildcache` tags and the Docker build cache, and uploading `main`'s Codecov reference data.
The rest spent runner minutes and the Claude subscription's limits on confirming again what the pull request had proved ([#403](https://github.com/ltowarek/dust-mite/issues/403)).

A pull request therefore runs every check and every test, and a push to `main` runs only publish work: the GHCR image publish, every devcontainer image build with its cache write, and every area's tests workflow, whose Codecov uploads are the reference that pull request comparisons use as their base.
Each trigger has its own entry workflow, `CI` on pull requests and `Publish` on pushes to `main`.
Both call each area's devcontainer image build and tests workflow and the production image builds; `CI` turns off the production image publish and the cache writes and adds the checks, so every pull request runs all of the work that a push to `main` runs.

Running no checks on `main` is safe only because the `main` ruleset requires a branch to be up to date before merging, and `main` accepts only squash merges.
A pull request's checks run on its test merge commit, which joins the branch with the latest `main`, so the squash commit that lands has the same tree as a commit that every check passed on.
Without that rule, two pull requests that each pass against an older `main` could together break the checks on `main`, and no run would report it.

## Considered Options

- **Keep one entry workflow on both triggers.**
  Rejected: every reusable workflow then reads the triggering event, or `if:` conditions choose its jobs, so trigger knowledge spreads into every area.
- **`CI` calls `Publish` with its writes off, and passes the checks the images that `Publish` outputs.**
  Rejected: a job that calls a reusable workflow finishes only when every job in that workflow finishes, so every check would wait for every test and for the production image builds.
- **Run the checks on `main` as well.**
  Rejected: it spends runner minutes, and the AFK workflow tests spend the Claude subscription's limits, on what the pull request has already checked.
- **Allow out-of-date branches to merge.**
  Rejected: the squash commit on `main` would then be a commit that no check ran on.
- **A merge queue.**
  Rejected: the up-to-date rule already tests the commit that lands, without a queue to manage.

## Consequences

- Every merge waits for a rerun of CI after the branch is updated with `main`, whenever `main` has moved since the pull request's last run.
- `publish.yml`'s own job list and its literal write inputs run first on `main`, since no pull request runs that file; the reusable workflows it calls all run on every pull request.
- Removing the up-to-date rule from the `main` ruleset makes `main`'s merged commit untested; this decision must then be revisited.
- A new job belongs in an area's tests workflow when it runs tests, and otherwise in the area's checks workflow; the push run picks it up or skips it without further edits.
