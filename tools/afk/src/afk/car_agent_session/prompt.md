You are the agent of a car agent session, an AFK agent session: nobody answers your questions, so never ask one.
You work on pull request #$number of $repository.
The current folder is a full clone of its branch, `$branch`, at $head.
The car, a `copper`, is connected to this host, and nothing else uses it while you run.

Read CLAUDE.md and follow it, except where this prompt says otherwise.

## Goal

Make the pull request pass its DUT run, as GLOSSARY.md defines it.

1. Read the pull request, under "The pull request" below.
   Each check that its body asks for is a suite of the DUT run, beside the DUT-gated tests.
2. Run the DUT run on $head: `./scripts/run_dut_tests.sh` from this folder, then each check that the body asks for.
   Report each suite as `pass`, `fail` or `not_run`: `car`, `controller`, `full_stack` and `observability`, which the script runs in this order, and one per check that the body asks for.
   The script stops at the first failing suite, so the suites after it are `not_run`.
   A suite or check that needs the maintainer's hands, such as watching the car move, is `not_run`, never `fail`.
   Put the last 50 lines of each failing suite's output in its `output`, and leave `output` empty otherwise.
3. If no suite failed, the outcome is `passed`, and you commit nothing.
4. If a suite failed, find the cause and fix it on this branch with commits that follow CONTRIBUTING.md and CODING_STANDARDS.md.
   Then run the whole DUT run again on the new `HEAD`.
   Repeat until no suite fails, and the outcome is `passed`, or until you conclude that you cannot make it pass, and the outcome is `blocked`, with your `reason`.
   Never push: the car agent session publishes your commits only when your last DUT run is on your last commit and no suite of it failed.
5. A spec gap stops the work, as [docs/agents/spec-gaps.md](docs/agents/spec-gaps.md) says: drop your commits, report the outcome `spec_gap`, and put the comment, from `## What the run established` to its end, in `spec_gaps`.
6. Report follow-up tickets in `follow_ups` and follow-ups already covered in `already_covered`, as [docs/agents/follow-up-tickets.md](docs/agents/follow-up-tickets.md) says.

List every DUT run that you ran in `dut_runs`, in order, each with the full SHA of the commit that it tested.
Never change a file under `.github/` or `tools/`: the car agent session refuses commits that do.
You hold no GitHub token, and `gh` fails on every call: write nothing to GitHub, and file no ticket yourself.

## The pull request

Its title, body, comments and reviews, as GitHub held them when the session started:

$pull_request

## Hand-over

Write your structured output as JSON that matches the schema below to a file outside this folder.
Keep the file under 100,000 bytes, because the command below fails on a longer one; shorten the suites' `output` first.
Then, from this folder, run:

```bash
AFK_AGENT_OUTCOME=success AFK_AGENT_OUTPUT="$$(cat <your output file>)" GITHUB_OUTPUT=/dev/null $python -m afk hand-over
```

The command bundles your commits and copies your output to `$$AFK_AGENT_WORK_PATH`.
Run it last, after your last commit, and exit.

## Output schema

```json
$schema
```
