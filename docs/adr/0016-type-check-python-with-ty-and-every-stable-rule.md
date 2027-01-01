# The Python areas type-check with ty, with every stable rule as an error

Amended by [ADR 0017](0017-lock-python-areas-in-one-uv-workspace.md): the areas now lock ty in one shared `uv.lock`, not one lock each.

The controller, observability and `afk` type-checked with mypy in strict mode with `explicit-override`, locked at 1.12.0 in two areas and 2.4.1 in the third ([#445](https://github.com/ltowarek/dust-mite/issues/445)).
An evaluation of Astral's ty 1.3.0 on the three areas ([#466](https://github.com/ltowarek/dust-mite/issues/466)) found that it checks each area in a fraction of a second where mypy takes seconds, covers `explicit-override` through `missing-override-decorator` and `assert_never` exhaustiveness through `type-assertion-failure`, and finds a bug that mypy misses ([#510](https://github.com/ltowarek/dust-mite/issues/510)).

Every Python area therefore type-checks with ty, listed unpinned in each area's `dev` dependency group and locked at the same version in each area's `uv.lock`.
Its configuration sets `all = "error"`, which turns on every rule, including those off by default, and switches every preview rule off by name.
It also turns on the strict analysis options `strict-equality-semantics` and `strict-generic-narrowing`, and uses no preview feature, such as the diagnostic baseline.
Findings are fixed in code, never suppressed; an import that cannot resolve in the devcontainer, such as `picamera2`, is listed in `allowed-unresolved-imports`.

Astral's guide for coming from mypy advises against enabling every rule, because the rules that are off by default are opinionated or report false positives.
The repository enables them anyway, to get every check the tool provides; on the code at the switch they cost a few rewrites that keep behaviour, and the one false positive, on `pytest.fail`, went away with pytest 9.2.0.

## Considered Options

- **Keep mypy.**
  Rejected: it is slower, its versions drifted between areas, and it misses the bug that ty's `possibly-unresolved-reference` finds.
- **Run mypy and ty side by side.**
  Rejected: two type checkers mean two configurations and two sets of findings for one guarantee, once ty covers every check the repository relies on.
- **ty with the strict rule set that Astral's mypy guide recommends.**
  Rejected: it leaves opinionated rules such as `truthiness-test-of-none-union` off, and new rules stay off until someone turns them on.
- **ty with every stable rule as an error.**
  Chosen.

## Consequences

- ty has no rule for mypy's `disallow_untyped_calls`, `no_implicit_reexport` or `disallow_subclassing_any`; ruff's `ANN` rules, enabled through `select = ["ALL"]`, cover `disallow_untyped_defs`.
- A ty minor release may add rules or report new errors, and `all = "error"` enables every new stable rule, so a Dependabot bump of ty can fail CI and need code fixes.
- A preview rule that a ty release adds is switched off by name in the bump that brings it.
- A false positive that no newer ty or library release fixes blocks the work until the maintainer approves a specific workaround.
- The Python and observability devcontainers use ty's VS Code extension, which reads ty from the project environment.
