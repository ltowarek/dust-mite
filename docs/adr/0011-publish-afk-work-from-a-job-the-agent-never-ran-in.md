# AFK work is published from a job the agent never ran in

The AFK agent runs with `Bash` on a GitHub-hosted runner whose user has passwordless `sudo`, so it can change anything that later runs on that runner: `gh` or `git` on `PATH`, the checkout's hooks, or downloaded action code.
When the steps that push and write to GitHub ran in the agent's job, after the agent step, an injected agent could change what ran with the App's write token ([#361](https://github.com/ltowarek/dust-mite/issues/361)).

The agent's job therefore holds no write token, and no secret of the App: with `sudo`, the agent can read the job's secrets from the memory of the runner's `Runner.Worker` process, and the App's private key mints a write token.
`claude-code-action` uses the job's own `GITHUB_TOKEN`, which the job grants read permissions only.
The agent's job hands over one artifact, a `git bundle` of the agent's commits and the agent's structured output, and a `publish` job on a fresh runner downloads only that artifact.
Before it mints the write token, it checks the commits' base and refuses changes under `.github/` and `tools/`.
It runs the afk package from the workflow run's commit, never from the bundle's tree.
The boundary is the runner: nothing the agent does during the run reaches a machine it never ran on.
GitHub's guidance for workflows that handle untrusted code is built the same way: the job that runs untrusted code holds no secrets, and a separate privileged job consumes only its artifact.

## Considered Options

- **Keep one job and run the agent in Claude Code's sandbox.**
  Rejected.
  The sandbox is OS-level and blocks writes outside the working directory, as well as to `.git/hooks` and `.git/config`, but it does not hold here:
  - The agent runs devcontainer checks through Docker.
    Docker does not work inside the sandbox and must be excluded from it, and access to the Docker socket gives access to the host.
  - The sandbox covers only shell commands, not the `Edit` and `Write` tools.
  - By default, a failed command can be retried unsandboxed, and Claude Code runs unsandboxed when the sandbox cannot start.
  - The sandboxing docs do not describe its behaviour in `-p` mode or in `claude-code-action`, which does not turn it on.
- **Move the publish steps into a composite action loaded with `$/`.**
  Rejected: the agent can change the downloaded action code as well.
- **Push the agent's commits to a quarantine ref from the agent's job.**
  Rejected: the push needs a write token in the agent's job.

## Consequences

- Each AFK workflow's run has one more job and one more runner start, and the publish job sees the agent's work only through the artifact.
  A new output from the agent must be added to that artifact.
- The protected-path refusal runs in the publish job, where the agent cannot change it, not in the agent's job.
- `CLAUDE_CODE_OAUTH_TOKEN` is the agent's only secret.
  The agent's only GitHub credential is its job's read-only `GITHUB_TOKEN`, which expires when the job ends.
- The boundary covers the AFK run only.
  The agent's commits run again after it: in the pull request's CI, which gets the repository's secrets because the branch is in this repository, and in a DUT run on the host.
  They are untrusted until the maintainer reviews them.
  The protected-path refusal keeps them out of the code that the jobs holding the App's private key run.
- The sandbox, with Docker excluded, could still be added to the agent's job as an extra layer.
  It would need a network allowlist for every host the agent's checks use.
