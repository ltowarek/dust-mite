# A pull request runs only the CI areas whose paths it changes

Every pull request ran every CI area and built all three production images, whatever it changed.
A pull request that changed only an AFK workflow still built the C++, Python and JavaScript devcontainer images and ran their checks and tests, and a web-only change still built the car's ESP-IDF production image ([#303](https://github.com/ltowarek/dust-mite/issues/303)).

`CI` therefore starts with a `changes` job, which runs `dorny/paths-filter` with one filter per CI area and outputs one boolean per area.
Every job of an area, its devcontainer image build, checks, tests and production image build, needs `changes` and runs only when the area's output is `true`.
The jobs of the other areas show as skipped.
`ci-status` needs every job, `changes` included, fails when one fails or is cancelled, and passes when one is skipped.
A failed `changes` job therefore skips every area and fails `ci-status`, so a filter error never lets an untested pull request merge.

`Publish` is not gated: a push to `main` still runs every devcontainer image build, every production image publish and every tests workflow, so that the GHCR images, the layer caches and `main`'s Codecov reference stay current.

This builds on [ADR 0010](0010-main-runs-no-checks-after-a-merge.md), under which a push to `main` runs no checks.
It supersedes ADR 0010's statement that every pull request runs every check and all of the work that a push to `main` runs: a pull request now runs only the CI areas that it changes.
`main` stays green only while each area's filter lists every path that the area reads.
A file that an area reads but its filter omits can then break the area on `main` without any run reporting it.
`Publish` runs every tests workflow on push, so it reports such a gap in the tests, but nothing reports a gap in the checks.

## Considered Options

- **A `paths` filter on each workflow's trigger.**
  Rejected: a trigger filter applies to a whole workflow, and it cannot gate a reusable workflow call, so every area would need its own top-level workflow.
- **One top-level workflow per CI area, each with its own `paths` filter.**
  Rejected: a workflow that its filter does not trigger reports no check, so a required check per area stays pending and blocks the merge, and one aggregate `ci-status` cannot see the other workflows' jobs.
- **Let an area's jobs skip implicitly when its image job skips.**
  Rejected: the `observability` area has no image job, and an explicit `if:` on every job states the gate where the job is defined.
- **Run every area on `main`, or on a schedule, as a backstop for filter gaps.**
  Rejected: it spends the runner minutes that the gating saves, and it reports a gap only after the change has merged.

## Consequences

- An area's filter must list every path that the area reads; a change that makes an area read a new path adds that path to the filter.
- A change to the CI entry workflow runs every area, so a change to the gating is proven by a full run.
- A change to a shared reusable workflow runs every area that calls it.
- A pull request that changes no area's path, such as a docs-only change, runs no area and gets a green `ci-status`.
- Codecov comparisons stay meaningful when an area is skipped, because each area uploads under its own flag and carries its last coverage forward.
