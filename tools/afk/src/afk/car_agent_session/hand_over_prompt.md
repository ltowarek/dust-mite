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
