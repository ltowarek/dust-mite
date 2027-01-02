# A pull request runs only the CI areas whose paths it changes

Partly reversed by [ADR 0014](0014-main-runs-no-checks-because-some-cannot-run-on-push.md): a push to `main` no longer runs the checks, because the AFK workflow tests cannot run on a push; the change detection on pull requests still holds.

Every pull request ran every CI area and built all three production images, whatever it changed.
A pull request that changed only an AFK workflow still built the C++, Python and JavaScript devcontainer images and ran their checks and tests, and a web-only change still built the car's ESP-IDF production image ([#303](https://github.com/ltowarek/dust-mite/issues/303)).

`CI` therefore starts with a `changes` job, which runs `dorny/paths-filter` with one filter per CI area and outputs one boolean per area.
Every job of an area, its devcontainer image build, checks, tests and production image build, needs `changes` and runs only when the area's output is `true`.
The jobs of the other areas show as skipped.
`ci-status` needs every job, `changes` included, fails when one fails or is cancelled, and passes when one is skipped.
A failed `changes` job therefore skips every area and fails `ci-status`, so a filter error never lets an untested pull request merge.

`Publish` is not gated: a push to `main` runs every devcontainer image build, every production image publish, every checks workflow and every tests workflow.
The image builds, the publish and the tests keep the GHCR images, the layer caches and `main`'s Codecov reference current.
The checks are the backstop for gaps in the filters.

A filter that omits a path that its area reads lets a pull request that changes the path merge without running the area.
Running every check and every test on `main` reports such a gap on the first push after the merge, as a failed `Publish` run.
A failed run notifies the user who triggered it, through GitHub's notifications for failed workflow runs.
The backstop does not yet cover Dependabot's pull requests: they are merged with `GITHUB_TOKEN`, whose events start no workflow, so their merges run no `Publish` ([#497](https://github.com/ltowarek/dust-mite/issues/497)).
This accepts that a filter gap turns `main` red after the merge instead of blocking it.

This reverses [ADR 0010](0010-main-runs-no-checks-after-a-merge.md), under which a push to `main` runs no checks, and its statement that every pull request runs all of the work that a push to `main` runs.
ADR 0010's rule that a branch must be up to date with `main` before it merges still holds, so the squash commit that lands has the same tree as the test merge commit that the pull request's CI areas ran on.

## Considered Options

- **A `paths` filter on each workflow's trigger.**
  Rejected: a trigger filter applies to a whole workflow, and it cannot gate a reusable workflow call, so every area would need its own top-level workflow.
- **One top-level workflow per CI area, each with its own `paths` filter.**
  Rejected: a workflow that its filter does not trigger reports no check, so a required check per area stays pending and blocks the merge, and one aggregate `ci-status` cannot see the other workflows' jobs.
- **Let an area's jobs skip implicitly when its image job skips.**
  Rejected: the `observability` area's checks and tests need no image job, and an explicit `if:` on every job states the gate where the job is defined.
- **Keep `main` free of checks, as ADR 0010 decided.**
  Rejected: with gated pull requests, nothing would then report a filter gap in an area's checks.
- **A check that every tracked file matches an area's filter or an explicit list of paths that run no area.**
  Rejected: it catches only files that no area claims, not an area that starts to read a path that only another area's filter lists, and it adds tested code to maintain.
- **A scheduled full run instead of a run on every push.**
  Rejected: it reports a gap up to a day late, and the failed run does not point to the merge that caused it.
- **Leave the infrastructure checks off `main`, because the AFK workflow tests spend the Claude subscription's limits.**
  Rejected: the backstop then would not cover the `infrastructure` area, and the AFK workflow tests already run on `haiku` at `low` effort.

## Consequences

- An area's filter must list every path that the area reads; a change that makes an area read a new path adds that path to the filter.
- Every merge spends the runner minutes and the Claude subscription's limits of a full CI run, which ADR 0010 had saved.
- A filter gap turns `main` red after the merge; the fix adds the path to the filter and repairs whatever the gap let through.
- A change to the CI entry workflow runs every area, so a change to the gating is proven by a full run.
- A change to a shared reusable workflow runs every area that calls it.
- A pull request that changes no area's path, such as a docs-only change, runs no area and gets a green `ci-status`.
- Codecov comparisons stay meaningful when an area is skipped, because each area uploads under its own flag and carries its last coverage forward.
