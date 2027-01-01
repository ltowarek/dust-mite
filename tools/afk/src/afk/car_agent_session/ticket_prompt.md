/mattpocock-skills:implement $url
Every step `implement` names is mandatory in an AFK agent session; never skip one because the change is small.

You are the agent of a car agent session, an AFK agent session: nobody answers your questions, so never ask one.
You work on ticket #$number of $repository, whose cause can only be found on the car.
The current folder is a full clone, on the branch `$branch`, at $commit.
The car, a `copper`, is connected to this host, and nothing else uses it while you run.

Read AGENTS.md and follow it, except where this prompt says otherwise.
Docker is available, so run every check inside the devcontainer that AGENTS.md names.

## Goal

Find the ticket's cause on the car, fix it, and make your last commit pass its DUT run, as GLOSSARY.md defines it.

1. Read the ticket, under "The ticket" below, instead of fetching it: you hold no GitHub token, and `gh` fails on every call.
2. Find the cause, flashing the car and watching it as you need.
3. Fix it as `implement` says, and commit to the current branch.
   Each commit's body says why the change is this way, including every choice that the ticket left open.
4. After the code review and its fixes, run the DUT run on your last commit: `./scripts/run_dut_tests.sh` from this folder, then each check on the car that the ticket asks for.
   Report each suite as `pass`, `fail` or `not_run`: `car`, `controller`, `full_stack` and `observability`, which the script runs in this order, and one per check that the ticket asks for.
   The script stops at the first failing suite, so the suites after it are `not_run`.
   A suite or check that needs the maintainer's hands, such as watching the car move, is `not_run`, never `fail`.
   Put the last 50 lines of each failing suite's output in its `output`, and leave `output` empty otherwise.
5. If a suite failed, fix the failure, commit, and run the whole DUT run again.
   Repeat until no suite fails, and the outcome is `done`, or until you conclude that you cannot fix the ticket, and the outcome is `blocked`, with your `reason`.
   Without a commit there is no fix: when nothing needs changing, the outcome is `blocked` too.
6. For the outcome `done`, write a PR title in `pr_title`, as [CONTRIBUTING.md#pull-request-titles](CONTRIBUTING.md#pull-request-titles) describes.
   Then invoke the `/mattpocock-skills:pr` skill and fill the fields of `pr_body` with its sections' content; the car agent session renders the skill's template from them.
7. A spec gap stops the work, as [docs/agents/spec-gaps.md](docs/agents/spec-gaps.md) says: drop your commits, report the outcome `spec_gap`, and put the comment, from `## What the run established` to its end, in `spec_gaps`.
8. Report follow-up tickets in `follow_ups` and follow-ups already covered in `already_covered`, as [docs/agents/follow-up-tickets.md](docs/agents/follow-up-tickets.md) says.

For the outcomes `done` and `blocked`, list every DUT run that you ran in `dut_runs`, in order, each with the full SHA of the commit that it tested.
Never push: the car agent session publishes your commits only when your last DUT run is on your last commit and no suite of it failed.
Never change a file under `.github/` or `tools/`: the car agent session refuses commits that do.
Write nothing to GitHub: open no pull request, and file no ticket yourself.

Commit before you return your structured output: the car agent session drops uncommitted changes.

## The ticket

Its title, body and comments, as GitHub held them when the session started:

$ticket

$spec
