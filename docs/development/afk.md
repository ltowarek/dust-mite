# AFK ([tools/afk/](../../tools/afk/))

## AFK commands

The maintainer starts an AFK run with an AFK command: a new conversation comment on an issue or pull request whose first line is exactly one of the following commands.
The rest of the comment is ignored, so a ticket's agent brief remains the only instruction to the AFK run.

| Command | On | Starts |
|---|---|---|
| `/afk implement` | A ticket or a spec | An AFK run that implements the ticket, or an AFK spec implementation that works through the spec's child tickets one AFK run at a time on one branch |
| `/afk implement` | A pull request | An AFK run that addresses the pull request's unresolved conversation |
| `/afk update-branch` | A pull request | An AFK run that merges `main` into the pull request's branch and resolves the conflicts |

Only the repository owner's commands are accepted.
An edited comment, a review comment and a review summary are not commands.
[afk-dispatch.yml](../../.github/workflows/afk-dispatch.yml) reacts 👀 to an accepted command, and the AFK run reacts 🚀 when it succeeds or 😕 when it fails or is refused.
The end reaction replaces the 👀: the App adds it, then removes its own 👀, which it finds by the `AFK_APP_BOT_ID` Actions variable, so that a finished command does not read as still running.
To start an AFK run without a comment, run the workflow from the Actions tab with only the target's number.
[ADR 0007](../adr/0007-start-afk-runs-by-comment-command.md) explains why commands are comments.

Labels record the state of the AFK loop only, and the AFK GitHub App sets them:

| Label | Meaning |
|---|---|
| `afk:queued` | The ticket waits for its open blocking tickets, or the spec for one of its child tickets to be unblocked; its AFK run starts then and reacts to the command that queued it. A command on it is refused. |
| `afk:in-progress` | An AFK run is queued or running, or an AFK spec implementation is in progress. A command on it is refused. |
| `afk:blocked` | The last AFK run failed or was refused; its comment says why. A new command clears it. |

## AFK GitHub App

AFK agent sessions act as one GitHub App, installed only on dust-mite.
The App has Contents, Pull requests, Issues and Checks write, Actions and Metadata read, and no Workflows permission.
Because it has no Actions write permission, a leaked App token cannot start a workflow, and the AFK workflows dispatch AFK runs with their own `GITHUB_TOKEN`.
To create the App, run [scripts/wizards/setup_afk_github_app.sh](../../scripts/wizards/setup_afk_github_app.sh) on the host, where `gh` is authenticated.
The wizard stores the App's slug, Client ID and bot id in the `AFK_APP_SLUG`, `AFK_APP_CLIENT_ID` and `AFK_APP_BOT_ID` Actions variables, and its private key in the `AFK_APP_PRIVATE_KEY` Actions secret.

Car agent sessions use a second private key of the same App, which is stored on the host outside the repository.
To add the Checks permission and the second key, run [scripts/wizards/setup_afk_car_key.sh](../../scripts/wizards/setup_afk_car_key.sh) on the host.
The wizard moves the key to a path that you choose, writes that path to `AFK_APP_KEY_FILE` and the App's Client ID to `AFK_APP_CLIENT_ID` in `.env`, and checks the installation's permissions with the new key.
A car agent session needs both variables.

## Car agent session

A car agent session's agent runs on the host, as the maintainer, until Docker Sandboxes can give it the car's serial port.
[ADR 0015](../adr/0015-car-agent-session-agent-runs-on-the-host.md) explains why, lists the alternatives, and states when the agent moves into an agent sandbox.

The agent can reach everything that the maintainer's user can reach on the host, including:

- the maintainer's `gh` login, which acts as the Repository admin and is therefore exempt from **Require review** ([Rulesets and auto-merge](../../CONTRIBUTING.md#rulesets-and-auto-merge))
- the maintainer's SSH keys
- the AFK App's second private key at `AFK_APP_KEY_FILE`, which mints a write token ([AFK GitHub App](#afk-github-app))
- the host's Docker socket, which is equivalent to root on the host
- the maintainer's Claude login
- `.env`, including `WIFI_SSID` and `WIFI_PASSWORD`, which the firmware it builds and flashes needs
- the car's serial port, `CAR_SERIAL_PORT`, and every address that the host can reach on the LAN

The agent's `gh` can only read GitHub, so that the agent can search for duplicates before it reports a follow-up ticket.
It is a wrapper that the session puts first on the agent's `PATH`: for each call, it mints an AFK App token through `afk.read_token`, with the permissions of an AFK run's `GITHUB_TOKEN`, which only read contents, issues and pull requests, and runs the host's `gh` with it.
A token per call never expires during the agent's 180 minutes.
The wrapper can go once `gh` itself signs in as a GitHub App and renews its tokens ([cli/cli#8747](https://github.com/cli/cli/issues/8747)).
Without the wrapper, `gh` fails: it reads an empty config folder through `GH_CONFIG_DIR`, and its `GH_TOKEN` is the placeholder `none`, without which `gh` takes the maintainer's token from the keyring.
The session still puts the text of the ticket or pull request in the prompt, so that the agent works on what the session checked.
The read-only tokens, the empty config, the bundle hand-over and the protected-path check stop only an agent that follows its instructions.
A prompt-injected agent can still read the credentials above and merge a pull request without review.
The `DUT run` check run reports the agent's structured output, so its result is the agent's word.
The car shares the maintainer's Wi-Fi network, so the Wi-Fi password that the agent can read opens that whole network.

### Running a car agent session

With the car connected, the maintainer starts a car agent session on one ticket or pull request from the main checkout, on the host:

```bash
./scripts/run_car_agent_session.sh <number>
```

The session reads from GitHub whether the number, its target, is a ticket or a pull request.
It works that one target, as an AFK run does; to work several, start one session after another.
The script needs uv on the host, and runs the session as an AFK action runs its phase.
It syncs the `afk` package and its locked runtime dependencies into a venv outside the repository, as the [setup-afk](../../.github/actions/setup-afk/action.yml) action does, rebuilding `afk` each time so that the session runs the checkout's own code, loads `.env`, sets `GH_REPO`, points `GITHUB_OUTPUT` at the terminal, and runs `python -m afk car-agent-session` with its own arguments.
The session's decisions live in the `car_agent_session` package of the `afk` package: `pull_request` and `ticket` hold each kind of target's refusals and writes, and the package itself runs the steps that they share.
A ticket's branch, pull request and comments come from the same `ticket_check` and `ticket_publish` modules as an AFK run's.
The session takes no variant: `copper` is the only variant whose firmware is in the repository, so the package holds it as `CAR_VARIANT`.
With `--dry-run`, every token that the session mints has read permissions only, and the session prints its planned writes as an `effects` output instead of making them; the agent and the car still run.

The session refuses its target by printing the reason and exiting with an error, and writes nothing.
It refuses:

- a pull request that is not open, has auto-merge on, comes from a fork, lacks `needs-car:copper`, or carries `afk:blocked` or `afk:in-progress`
- a ticket that is closed, is a spec, lacks `needs-car:copper` or `ready-for-agent`, carries `afk:blocked`, `afk:in-progress` or `afk:queued`, has an open blocking ticket, or already has an open pull request that closes it
- a child ticket whose spec carries `afk:in-progress` or `afk:queued`, or that is not the one that the spec's next AFK run would take; the refusal names that one
- any ticket, when the `mattpocock-skills` plugin is not installed

A spec's `afk:blocked` refuses nothing, because an AFK run that stops for the car sets it.

Otherwise the session adds `afk:in-progress` first, so that no AFK run takes the target meanwhile, and removes it as its last write, whatever the outcome.
As in an AFK run, a child ticket's spec carries `afk:in-progress` and `afk:blocked`, not the child ticket.

The session mints a token with Contents, Pull requests, Issues and Checks write right before each batch of writes, as each AFK job mints its own at its start: one at the start, for its reads of the target and `afk:in-progress`, and one after the agent ends.
An App installation token lasts an hour, and the agent may run 180 minutes, so no write token is minted before the agent and used after it.
The session starts one fresh agent in a full clone, with the target's prompt from the `car_agent_session` package and its [output schema](#agent-output); the prompt holds the target's title, body, comments and reviews, and those of a child ticket's spec.
The agent runs on the same model and effort as an AFK run.
Claude Code passes no `OTEL_*` variable on to the commands that it runs, so the session writes those variables, and no others, to the clone's `.env`, where Docker Compose reads them for the headless stack.
The `mattpocock-skills` plugin is installed per project, so it does not load in a clone by itself; the session passes its installed folder to a ticket's agent with `--plugin-dir`.

| | Pull request | Ticket |
|---|---|---|
| Branch | The pull request's | `car-agent/issue-<number>-<timestamp>` from `main`, or for a child ticket its spec's `agent/prd-<spec>-<slug>`, which starts from `main` when it does not exist yet |
| Agent's work | Runs the DUT run on the head; when a suite fails, fixes the failure and runs the whole DUT run again, until no suite fails or it gives up | Follows the `implement` skill, as an AFK run's agent does, finds the cause on the car, fixes it, and ends with a passing DUT run on its last commit, or gives up |
| Skills | None, as in an AFK run on a pull request | `implement` and every skill that it names, and `pr`, as in an AFK run on a ticket |

The agent stops after 200 turns or 180 minutes; at the time cap, the session sends SIGTERM to the agent and waits for it to exit.
The agent's own commands run in process groups of their own, so after the time cap or Ctrl-C a DUT run may keep running and leave the headless stack up; the maintainer stops it with `./scripts/stop_headless.sh`.
After the agent succeeds, the launcher hands over its commits and its structured output, as the [afk-hand-over](../../.github/actions/afk-hand-over/action.yml) action does in an AFK run; after a failed or stopped agent it hands over nothing.
The session takes in the hand-over with `receive_hand_over`, with the commit that the agent's clone started at as the base.

The agent's structured output lists every DUT run that it made, each with the commit that it tested and each suite as `pass`, `fail` or `not_run`.
The session counts its target as passing only when its last DUT run is on the commit that the agent handed over and no suite of it failed; a ticket also needs at least one commit.
For a pull request, the session writes, by outcome:

| Outcome | Writes |
|---|---|
| Passing | Pushes the agent's commits, if any, with a lease on the head; reports a `DUT run` check run for each DUT run whose commit is on GitHub; files follow-up tickets; removes `needs-car:copper`; marks the pull request ready |
| Not passing | Pushes nothing; reports a `DUT run` check run for each DUT run on the head, and none when there was none; files follow-up tickets; adds `afk:blocked` with a comment that gives the reason |
| Spec gap | Pushes nothing; files follow-up tickets; adds `afk:blocked` and posts the spec-gap comment, as [docs/agents/spec-gaps.md](../agents/spec-gaps.md) says |
| Agent failure | Adds `afk:blocked` with a comment that names the exit status with the error that the agent reports, the time cap, or why the [output](#agent-output) is refused, such as a pass without a DUT run |
| Push failed | Adds `afk:blocked` with a comment that names the head that moved during the DUT run, or says that the head did not move |

For a ticket, it writes:

| Outcome | Writes |
|---|---|
| Passing, standalone ticket | Pushes the new branch; reports a `DUT run` check run for each DUT run on one of the agent's commits; opens a pull request that closes the ticket and marks it ready; files follow-up tickets |
| Passing, child ticket | Pushes the spec's branch and reports the check runs; opens the spec's draft pull request if it has none; files follow-up tickets; closes the child ticket with the commit; removes the spec's `afk:blocked`; comments on the spec that `/afk implement` continues it |
| Passing, last open child ticket | As for a child ticket, but gives the spec's pull request its final title and body, removes any `needs-car:copper` from it and marks it ready, and posts no comment to continue |
| Not passing | Pushes nothing and reports no check run, because the only commit on GitHub that the agent tested is the base; files follow-up tickets; adds `afk:blocked` with a comment that gives the reason and the suites that failed in the last DUT run |
| Spec gap | Pushes nothing; files follow-up tickets; posts the spec-gap comment on the ticket and swaps `ready-for-agent` for `needs-triage`, as [docs/agents/spec-gaps.md](../agents/spec-gaps.md) says; stops the spec of a child ticket with `afk:blocked` and a comment |
| Agent failure, push failed | As for a pull request |

An AFK run starts a spec's next run itself; the AFK App has no Actions permission, so after a car agent session the maintainer comments `/afk implement`.

A pull request keeps `needs-car:copper` unless it passes, so after `afk:blocked` is removed a car agent session can take it again.
A standalone ticket works the same way; a child ticket needs no label removed, because its spec carries `afk:blocked`.
The `DUT run` check run succeeds when no suite failed, even when a suite that needs the maintainer's hands was not run.
Its summary lists each suite's result, and its text holds the last 50 lines of each failing suite's output.
The check run is not required by either ruleset ([Rulesets and auto-merge](../../CONTRIBUTING.md#rulesets-and-auto-merge)).

Ctrl-C stops the agent, drops its unpublished commits with the session's temporary folder, removes `afk:in-progress`, makes no other write, and ends the session; writes already made stay.
A session that is killed, for example when the host shuts down, removes nothing: the maintainer removes `afk:in-progress` from the target, or from a child ticket's spec, before starting the next session.
An error in the session itself, such as a failed clone or GitHub call, ends it the same way and is printed.
If removing the label fails too, for example without a network, the maintainer removes it by hand.

## AFK actions and dry runs

The AFK loop's decisions live in the `afk` package in [tools/afk/](../../tools/afk/), not in workflow bash ([ADR 0008](../adr/0008-complex-automation-logic-in-tested-python.md)).
Its pure core decides a phase's writes, called effects; its shell reads GitHub with `gh` and the repository with `git`, each through its own runner, and passes each effect to a writer, which carries it out with a `gh` subcommand or with `git push`, and sets the phase's step outputs.
`git` runs without the phase's token variables.
`git push` runs no hooks or credential helpers and takes the App's token as an `http.extraheader` for `https://github.com/` only, set in its environment, not its arguments.
Each phase runs in a composite action in [.github/actions/](../../.github/actions/), which a workflow calls with the `$/` self-repository syntax, so the action installs the package from the workflow's own commit without a checkout.
Each action first calls the [setup-afk](../../.github/actions/setup-afk/action.yml) action with `$/`, which loads it from the same commit.
setup-afk sets up uv with `astral-sh/setup-uv`, installs the package and its locked runtime dependencies into a venv in `$RUNNER_TEMP` with `uv sync --frozen --no-dev`, on the Python 3.12 that the package's `.python-version` pins and that its checks and tests run on, and returns the venv's Python in its `python` output.
setup-uv puts uv on the calling job's `PATH` and sets uv's directory variables, such as `UV_CACHE_DIR`, for the job's later steps; it activates no venv.
uv's cache stays off, because workflows that issue events trigger call setup-afk, and a cache that they saved would be read by other runs.
The action then runs `python -m afk <phase>` with that Python.
Each run workflow reads its agent's [output schema](#agent-output) from the `afk` package with the [afk-agent-schema](../../.github/actions/afk-agent-schema/action.yml) action, loaded with `$/`, so that the schema comes from the workflow's own commit, not from the commit that the job checked out.
[AFK tooling](../../CODING_STANDARDS.md#afk-tooling) holds the rules for the package's layout and its actions' inputs, and [Scripts and tooling](../../CODING_STANDARDS.md#scripts-and-tooling) says how an action passes untrusted values.

Every action that writes takes a `dry-run` input.
In a dry run, the action reports each write as JSON in its `effects` output, for example `[{"type": "Comment", "number": 7, "body": "…"}]`, and calls neither `gh` nor `git` for it.
Every read, token mint and output stays real.
Every AFK App token that a dry run mints has read permissions only.
Every AFK action takes the App's token in its `app-token` input, never the App's private key, so that an action can use only the permissions that its caller requested.
The caller mints the token with `actions/create-github-app-token`, in the step before the action's.
Each run workflow requests write permissions only when its `dry-run` input is `false`, with `${{ inputs.dry-run && 'read' || 'write' }}`, and the action tests request read permissions.
[AFK tooling](../../CODING_STANDARDS.md#afk-tooling) says how each mint sets its permissions.
A dry run that tries to write therefore fails with a 403 instead of writing; the fix belongs in the action, not in a wider token.

### AFK comment format

Every AFK App comment follows one format: a fixed order of sections, separated by blank lines, in which every section is optional, and the run line is present whenever a workflow run posts the comment.
The `CommentBody` dataclass in [tools/afk/src/afk/comment.py](../../tools/afk/src/afk/comment.py) takes the sections as optional fields, and its `render()` returns them as text in this order:

1. **Summary**: what happened, in the AFK App's words.
2. **Reason**: `**Reason:** …`.
3. **Details**: text that the agent wrote, such as spec gaps, a conflict summary or a reply on a pull request.
4. **Follow-ups already covered**: the `## Follow-ups already covered` heading and its list.
5. **Next step**: what the maintainer does now.
6. **Marker**: the hidden AFK command marker, which the maintainer never sees.
7. **Run**: `**Run:** <url>`, always last, and present whenever a workflow run posts the comment.

A comment has at least a Summary or Details.
The check phases build a refusal's full text, its Summary and any Next step, in their `refusal` output, and finish posts it unchanged.

Every AFK App comment, from any workflow, ends with `**Run:** <url>`, a link to the workflow run that posted it: the AFK run for an AFK run's comments, and their own workflow run for the comments of [afk-dispatch.yml](../../.github/workflows/afk-dispatch.yml) and [afk-promote-queued.yml](../../.github/workflows/afk-promote-queued.yml).
A [car agent session](../../GLOSSARY.md) writes from the maintainer's desk, outside any workflow run, so its comments have no run line: the writer leaves the line out when `GITHUB_RUN_ID` is unset.
The writer appends the line to each write that posts a comment before it records or carries out the write, so a dry run's `effects` hold the final text, and no phase writes a run link into a comment itself.
Follow-up ticket bodies and pull request bodies are not comments and keep their own run links.

### AFK unit tests

The tests in [tools/afk/tests/](../../tools/afk/tests/) check a phase's writes as effects.
[Tests](../../CODING_STANDARDS.md#tests) and [AFK tooling](../../CODING_STANDARDS.md#afk-tooling) hold the rules for writing them.

### AFK action tests

The `infrastructure` area runs each AFK action on GitHub under its production job's read permissions and with a read-only token of the AFK App, as a dry run, so CI never writes to the tracker.
Each case runs the action against a real closed ticket; [AFK tooling](../../CODING_STANDARDS.md#afk-tooling) says how a case is named and what it checks.
A case relies on its tickets staying in the state that its comment in [infrastructure-checks.yml](../../.github/workflows/infrastructure-checks.yml) describes; when one changes, pick another ticket.
The `afk-hand-over-run-receive`, `afk-hand-over-run-pr-receive` and `afk-hand-over-update-branch-receive` tests read no ticket: each case runs the [afk-hand-over](../../.github/actions/afk-hand-over/action.yml) action on commits made in the checkout, resets the checkout to the agent's base, as the `publish` job's fresh checkout starts, and runs the test's receive action on the hand-over's folder.

### AFK workflow tests

The `infrastructure` area's `afk-run-workflow` job calls the pull request's own [afk-run.yml](../../.github/workflows/afk-run.yml) through `workflow_call`, as a dry run, on the canary ticket, a closed ticket that asks the agent to create `docs/afk-canary.md` holding the line `canary`.
Its number is in the `AFK_CANARY_TICKET` repository variable, and the maintainer is unsubscribed from it, so CI never notifies anyone.
The run's agent is real but runs on `haiku` at `low` effort, so each CI run spends little of the Claude subscription's limits; nothing it commits is pushed, so the file never reaches `main`.
The test thereby covers the job wiring, the outputs passed between jobs and the agent's structured output before the workflow merges.
The `afk-run-workflow-assertions` job then checks the planned effects with one `jq -e` step per behaviour: publish pushes and opens a draft pull request whose body starts with `Closes #<canary>`, finish clears `afk:in-progress`, finish replaces the App's 👀 on the command with the end reaction, and finish plans no failure comment.
A spec gap or needs-car stop from the agent on the canary ticket also fails the test.
Each of the three workflow tests passes the id of #375's second AFK command, a comment from a finished run that still holds the App's 👀, so that finish reads the App's reaction as a comment-started run does.

The `afk-run-pr-workflow` job likewise calls the pull request's own [afk-run-pr.yml](../../.github/workflows/afk-run-pr.yml) as a dry run, with the same model and effort, on the canary PR: an open draft pull request that never merges, whose branch creates `docs/afk-canary.md` holding the line `canary`, and which has one unresolved review comment that asks for a second line.
Its number is in the `AFK_CANARY_PR` repository variable, and the maintainer is unsubscribed from it.
Nothing starts a real AFK run on it, nothing resolves its review thread, and nothing enables auto-merge on it; the run's check goes ahead only with an unresolved thread and auto-merge off.
The `afk-run-pr-workflow-assertions` job checks that publish pushes the agent's commits with a lease on the pull request's head, that publish replies in the pull request's review thread, that finish clears `afk:in-progress`, that finish replaces the App's 👀 on the command with the end reaction, and that finish plans no failure comment.
The `afk-run-pr-check` action test also reads the canary PR.

The `afk-update-branch-workflow` job likewise calls the pull request's own [afk-update-branch.yml](../../.github/workflows/afk-update-branch.yml) as a dry run, with the same model and effort, on the canary PR.
The canary PR's branch sits on an older commit of `main` and does not conflict with it, so the run merges `main` cleanly and runs no agent; nothing is pushed, so the branch stays behind `main` for the next run.
Never update the canary PR's branch with `main`: the run would then find nothing to merge, and the test fails.
The `afk-update-branch-workflow-assertions` job checks that publish pushes the merge with a lease on the pull request's head and comments the merge on the canary PR, that finish clears `afk:in-progress`, that finish replaces the App's 👀 on the command with the end reaction, and that finish plans no failure comment.
The `afk-update-branch-check` action test also reads the canary PR.

A run started through `workflow_call` runs as the pull request's author, not as the AFK dispatcher's `github-actions`, so the `afk-dispatched-run-workflow` job also starts [afk-run.yml](../../.github/workflows/afk-run.yml) on the canary ticket and [afk-run-pr.yml](../../.github/workflows/afk-run-pr.yml) on the canary PR as the dispatcher does: it sends a `workflow_dispatch` with its `GITHUB_TOKEN`, for the pull request's branch, as a dry run with the same model and effort.
It then waits for that run and fails, printing the run's jobs and annotations, unless the run succeeds.
The dispatched run is separate from the CI run, so it has its own entry in the Actions tab, named with ` (dry run)`, and it keeps running if CI is cancelled.
[afk-update-branch.yml](../../.github/workflows/afk-update-branch.yml) is not dispatched, because its canary run starts no agent.

The AFK workflow tests run only in `CI`: a workflow that `workflow_call` starts runs under its caller's event, and `claude-code-action` rejects the `push` event that starts `Publish` ([ADR 0014](../adr/0014-main-runs-no-checks-because-some-cannot-run-on-push.md)).

Every workflow test, whether called or dispatched, is a dry run, so each of its `check`, `publish` and `finish` jobs mints a read-only token of the AFK App, as [AFK actions and dry runs](#afk-actions-and-dry-runs) describes.
The agent's job holds only its own read-only `GITHUB_TOKEN` in every run.

`ci.yml` grants the infrastructure checks `actions: write` for two reasons.
The `afk-dispatched-run-workflow` job dispatches with it, and the called workflow's `finish` job requests it to dispatch a spec's next run, which a dry run never does; GitHub refuses to start a nested job that requests more than its caller grants.
It grants `checks: read` for the same reason: each `finish` job reads the failed job's annotations.

`claude-code-action` refuses a run that a bot outside its `allowed_bots` list started.
Each run workflow therefore allows `github-actions`, because [afk-dispatch.yml](../../.github/workflows/afk-dispatch.yml), [afk-promote-queued.yml](../../.github/workflows/afk-promote-queued.yml) and a spec's `finish` job dispatch runs with `GITHUB_TOKEN`, whose runs GitHub starts as `github-actions`.
The AFK App, which has no Actions permission, cannot start a run, so a real AFK run never allows it.

A dry run in a pull request's CI starts as whoever last pushed to its branch.
Dependabot pull requests run the same tests, so the AFK App's private key and `CLAUDE_CODE_OAUTH_TOKEN` are also Dependabot secrets, and in a dry run each run workflow also allows `dependabot`.
The AFK App pushes every AFK pull request's branch, so in a dry run each run workflow also allows the App's slug, `vars.AFK_APP_SLUG`.
A real AFK run allows neither.

## Agent output

Each kind of AFK agent session has a JSON schema for its agent's structured output, in the [agent_output](../../tools/afk/src/afk/agent_output/) package, which is the only code that knows the output's field names:

| Schema | Agent of |
|---|---|
| [run.schema.json](../../tools/afk/src/afk/agent_output/run.schema.json) | An AFK run on a ticket |
| [run_pr.schema.json](../../tools/afk/src/afk/agent_output/run_pr.schema.json) | An AFK run on a pull request |
| [update_branch.schema.json](../../tools/afk/src/afk/agent_output/update_branch.schema.json) | An update-branch run with a conflict |
| [car_pull_request.schema.json](../../tools/afk/src/afk/agent_output/car_pull_request.schema.json) | A car agent session on a pull request |
| [car_ticket.schema.json](../../tools/afk/src/afk/agent_output/car_ticket.schema.json) | A car agent session on a ticket |

The schemas share these conventions:

- `outcome` holds exactly one property, named after the [outcome](../../GLOSSARY.md), with that outcome's own required fields.
  An AFK run on a pull request and an update-branch run have no outcome, so their fields are at the top level.
- `dut_run` is the variant whose DUT run must confirm the change, or `none`.
- `follow_ups` and `already_covered` are optional, and a list that is left out means that there is nothing to report.
  When they were required, Haiku at times wrote invalid JSON in place of the empty lists.
  Their definitions are copied into each schema, and a test checks that the copies are equal.
- Required text that a person reads is never blank, except a suite's `output`, and unknown fields are refused.
- The schema declares draft-07, the draft that Claude Code validates with.
  Its top level holds no `allOf`, `anyOf` or `oneOf`, which the API rejects there.

Claude Code checks the output against the schema, through `--json-schema`, while the agent still runs, and gives the agent five attempts to return a valid one.
The same schema is checked again wherever the output is received, because the output is untrusted there.
Invalid output is refused with the path and the missing field or failed rule:

- The receive phases refuse it before the `publish` job mints its write token.
  An update-branch run without a conflict runs no agent, so its empty output is valid.
- The finish phases take no follow-ups from it, and still report the failure and release the ticket or pull request.
- A car agent session blocks its target.

On GitHub Actions, a phase that refuses also reports its refusal as an error annotation, which the finish phase quotes in the failure comment.

## AFK publish job

[afk-run.yml](../../.github/workflows/afk-run.yml), [afk-run-pr.yml](../../.github/workflows/afk-run-pr.yml) and [afk-update-branch.yml](../../.github/workflows/afk-update-branch.yml) each run the agent in one job and publish its work from a second job, `publish`.
The agent runs with `Bash` on a runner whose user has passwordless `sudo`, so it can change anything that later runs on that runner, such as `gh` or `git` on `PATH`, the checkout's hooks, or downloaded action code, and read the job's secrets from the runner's memory.
The agent's job therefore holds no write token and no secret of the App: `claude-code-action` takes the job's own `GITHUB_TOKEN`, with `contents`, `issues` and `pull-requests` read, and `CLAUDE_CODE_OAUTH_TOKEN` is the job's only secret.
The agent runs on the `opus` model alias at `medium` effort.
The Claude Code version that `claude-code-action` installs decides which model an alias means ([version history](https://code.claude.com/docs/en/model-config#version-history)), so a pull request that updates the action can also change the model.
The agent stops after 200 turns, which `--max-turns` sets in `claude_args`, so that a looping agent ends long before the job's 180-minute timeout.
The cap is about two and a half times the longest real AFK run so far, which took 79 turns; a car agent session's agent has the same cap.
GitHub's guidance for workflows that handle untrusted code works the same way: the job that runs untrusted code holds no secrets, and a separate privileged job consumes only its artifact.
The boundary does not rely on any sandbox of `claude-code-action`; [ADR 0011](../adr/0011-publish-afk-work-from-a-job-the-agent-never-ran-in.md) explains why.

The agent's job ends with the [afk-hand-over](../../.github/actions/afk-hand-over/action.yml) action, which runs `python -m afk hand-over` and reports in its `work-path` output the folder that holds the agent's work.
The job's next step uploads that folder as one artifact, named after the workflow, for example `afk-run-agent-work`, which holds:

- `agent.bundle`, a `git bundle` of the agent's commits: the commits in `HEAD` that no branch of the checkout holds; the file is absent when the agent made no commits
- `agent-output.json`, the agent's structured output

After a failed agent step, the action sets the agent's error for the `finish` job, and the job uploads nothing.
The artifact holds only the agent's commits, so changes that the agent left uncommitted are dropped.

The `publish` job runs on a fresh runner after the agent's job succeeds.
It checks out the workflow's commit, which is `main` in a real run, with every branch, and restores no Actions cache.
It downloads only the named artifact.
Its receive action, [afk-run-receive](../../.github/actions/afk-run-receive/action.yml), [afk-run-pr-receive](../../.github/actions/afk-run-pr-receive/action.yml) or [afk-update-branch-receive](../../.github/actions/afk-update-branch-receive/action.yml), takes the agent's work in from the download's folder and runs `python -m afk run-receive`, `run-pr-receive` or `update-branch-receive`, before the job mints its write token.
Each of these phases applies its workflow's base rule, and shares the rest with the others in the `receive` module. receive fetches the bundle and moves `HEAD` to the bundle's tip with `git update-ref`, so that none of the agent's files are written to the checkout.
It refuses commits that do not sit on their expected base:

| Workflow | Expected base |
|---|---|
| [afk-run.yml](../../.github/workflows/afk-run.yml) | The run's branch when it exists, and the checked-out commit otherwise, as the agent's job chose |
| [afk-run-pr.yml](../../.github/workflows/afk-run-pr.yml) | The pull request's `head-sha`, which the `check` job read |
| [afk-update-branch.yml](../../.github/workflows/afk-update-branch.yml) | Both `head-sha` and the merged `main` commit, which must be on `main`; commits that leave out the merged commit hold no committed merge |

receive then re-runs the `.github/` and `tools/` refusal on the agent's commits, with `--diff-merges=remerge` for an update-branch run.
Every output of the agent's job is untrusted.
receive therefore refuses [invalid output](#agent-output) before it takes in any commit.
The expected base therefore comes from the `check` job or from the `publish` job's own checkout, except the merged `main` commit, which only the agent's job knows and which receive therefore requires to be on `main`.
The merge result, `up-to-date`, `clean` or `conflict`, also comes from the agent's job; it decides only the merge comment, whether the job pushes, and whether the output must be valid.
The job's publish action then runs `python -m afk` from the package that setup-afk installs from the workflow's own commit, never from the bundle's tree.

The work of a car agent session's agent is handed over the same way, from the [agent sandbox](../../GLOSSARY.md) instead of a job: its launcher writes `agent.bundle` and `agent-output.json` to a work folder that the session reads.
The session calls `receive_hand_over` in the `sandbox_receive` module with the base and the ticket or PR number.
Its environment sets `AFK_AGENT_WORK_PATH` to the work folder and points `git` at the session's own clone, never at the agent sandbox's workspace.
The function runs receive, so it fetches the bundle and applies the same base and `.github/` and `tools/` refusals as the `publish` job.
A refusal labels the ticket or PR `afk:blocked`, posts one comment that names the reason, and moves `HEAD` back to where it was, because no later job reports the refusal as `finish` does in CI.
The function pushes nothing.
