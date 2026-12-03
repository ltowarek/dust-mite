# Coding standards

## General code

- Write the **idiomatic** form: the one the library's own docs and examples use, or the standard library's. When the surrounding code is built around another pattern, redesign it to the idiomatic one, however much that touches, and land the redesign as its own refactor commit before the change. Focused means one concern per commit, not the smallest diff.
- Define a module-level constant only for a value that more than one place uses. Write a value that only one place uses where it is used. Two kinds of value stay at module level even when only one place uses them: a multi-line query string, such as a GraphQL document, and a compiled regular expression.
- Outside tests, use `isinstance` only on a value whose type the code does not own, such as parsed input, a third-party object or a caught exception. For the repository's own types, give the type a field or method that answers the question, or, over a closed union, use an exhaustive `match` that ends in `assert_never`, which mypy checks.

## Comments

- Keep comments and docstrings **terse**: one line by default, saying only what the code can't, such as an invariant, a constraint or an ordering rule. A module or test docstring states in one sentence what it guards. Each reason lives in one place: when CONTRIBUTING.md, a docstring or a nearby comment already gives it, add nothing. Write the fact itself, not how it was found ("measured", "confirmed this session"), and leave imports and includes unannotated.

## Tests

- Follow classical TDD: prefer real collaborators in tests. Where a real collaborator is impractical, use a hand-written stub, spy, or fake as described in [Test doubles](#test-doubles). Never use mocks or monkeypatching.
- Take a test's expected values from outside the code under test: a literal, or a named constant from a library or a standard. Never import an expected value from the code under test.
- In pytest, group a module's tests into one `Test<Unit>` class per function or class under test, for example `TestSelect` for `select()`. A class under test gets one nested class per method, for example `TestWriter.TestOutputs` for `Writer.outputs()`. Shared constants, builders, and doubles stay at module level. Name a builder, a function that returns test data, `make_<what it returns>`, for example `make_ticket()`.
- In pytest, write tests that share their steps and differ only in their data as one test with `@pytest.mark.parametrize`. Give each case a `pytest.param(…, id="…")` whose id reads like a test name, such as `id="skips a closed ticket"`. A case that sets up or checks something different keeps its own test.

## Test doubles

Test doubles follow the taxonomy from Gerard Meszaros, *xUnit Test Patterns*, summarized in Martin Fowler's [Mocks Aren't Stubs](https://martinfowler.com/articles/mocksArentStubs.html):

| Double | What it does |
|---|---|
| Dummy | Is passed around but never used. |
| Stub | Returns canned answers to the calls the test makes. |
| Spy | A stub that also records how it was used, for the test to check afterwards. |
| Mock | Is pre-programmed with expectations and verifies them itself. Not used in this repository. |
| Fake | A working, simplified implementation, such as an in-memory database. |

Rules:

- Name a double after its role, with the role as a suffix: `…Stub`, `…Spy`, `…Fake`, or `…Dummy`. Functions and C++ identifiers use `_stub`, `_spy`, `_fake`, or `_dummy`. A double that both returns canned answers and records calls is a spy.
- A double may subclass the real type when the interface is untyped or C-backed. Name it by the role it plays.
- Doubles that only tests use live under `tests/`, not `src/`. Put a double in `src/` only if it is a product feature, such as a car simulator.
- Doubles shared by several test modules live in a `test_doubles.py` next to those tests, with `__test__ = False` at module level so that pytest does not collect it.
- Use hand-written doubles only: no `unittest.mock`, `pytest` `monkeypatch`, `vi.mock`, `vi.spyOn`, `vi.stubGlobal`, `vi.stubEnv`, gmock, or CMock. Inject the collaborator, setting, or environment mapping instead.
- Names from third-party APIs, such as Vitest `vi.useFakeTimers` and OpenTelemetry `InMemoryMetricReader`, are exempt from the naming rule.

These rules are documented only; no linter enforces them.

## Findings and suppressions

- Never skip or silence linters, formatters, or type checkers: fix the finding. The only exception, and how to mark it, is in [Findings and suppressions](#findings-and-suppressions).
- Fix every linter, formatter, and type-checker finding in the code instead of silencing it. Do not add inline suppressions (`# noqa`, `# type: ignore`, `// oxlint-disable…`, `// NOLINT`, `# shellcheck …`, `# zizmor: ignore[…]`, `# hadolint ignore=…`), new per-file or global ignores in tool configuration, or skip checks (`git commit --no-verify`, disabling or skipping a CI step). The only rule ignored for the whole repository in tool configuration is hadolint's DL3008, which asks for pinned apt package versions; [ADR 0006](docs/adr/0006-leave-apt-package-versions-unpinned.md) explains why.
- A suppression is acceptable only when the finding cannot be fixed because the code must match an interface outside the repository, such as a C extension's signature or a server that must bind to all interfaces. In that case, suppress the single rule on the single line and state the reason after it, for example `# noqa: S104 - the streamer must accept connections from all interfaces`, and list the suppression in the pull request description. actionlint has no inline form, so its suppression is a per-file `ignore:` pattern in [.github/actionlint.yaml](.github/actionlint.yaml) that matches only the one error, with the reason in a comment above it.

## Scripts and tooling

- Keep workflow steps and scripts thin: they run tools in sequence. Once one decides something, by branching or looping on data it reads, or passes about 100 lines, move its logic into tested Python in the area that owns it, or in `tools/<name>/` for repository tooling, and keep a thin entry point in `scripts/`. Scripts in `scripts/wizards/`, which the `/wizard` skill generates, are exempt. [ADR 0008](docs/adr/0008-complex-automation-logic-in-tested-python.md) explains why.

## Firmware

Off-by-default behavior is controlled by Kconfig options (`default n`) in the
relevant component's `Kconfig.projbuild`, with help text explaining what the
flag does and why it defaults off.

Every feature flag must be built and tested in CI, regardless of its default.
Each off-by-default flag is set in a `car/sdkconfig.defaults.<overlay>` that
CI builds on top of `sdkconfig.defaults`, so every
flag-guarded code path compiles even though the default config never builds
it.
