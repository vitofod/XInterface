# Command line

Use `xinterface --help` for the installed command list and `xinterface COMMAND --help` for exact arguments. Put global options before the command and run options after it.

```bash
xinterface -v
xinterface -T check -r /path/to/run
xinterface status -r /path/to/run --calcs
```

`-v` prints the version. `-T` includes a traceback on error. Exit codes are 0 for success, 1 for an error and 2 for invalid usage. A successful command can still report incomplete work.

## Inspection and preparation

| Command after `xinterface` | Effect |
| --- | --- |
| `check` | Validate YAML and summarize inferred values, placeholders and resources |
| `gen SETTINGS.yaml` | Write one QE input and its structure beside the settings file |
| `status [--calcs]` | Read saved state, jobs and lock owner. No scheduler query. |
| `start --dry-run` | Rehearse the first pass on a temporary copy before any jobs exist |
| `prepare STEP [--replace]` | Write calculations. With `--replace` move differing calculations and attempts to `replaced/` first. |
| `analyse STEP` | Analyse available files or perform an analysis-only step in the foreground |
| `database` | Rebuild the derived ASE database with the run lock |
| `view [PATH ...] [--port PORT]` | Serve database pages on the local machine, default port 5000 |

## Cluster operations

| Command | Effect |
| --- | --- |
| `start [--groups M]` | Start the background orchestrator |
| `submit STEP [--groups M]` | Reconcile and submit a step. Repeating this can launch retries. |
| `stop [--wait S]` | On the orchestrator host, ask it to finish its pass. Jobs continue. |
| `relaunch --step STEP [--calc LABEL ...]` | Submit eligible calculations once the previous workers have ended. Without labels, consider the whole step. |

For a manual relaunch, `--level 1` through `--level 3` select a remedy level. `--from-scratch` discards restart state for this attempt. `--redo` permits repeating a usable result. `--from-group G` identifies a prior group and `--groups M` sets the new worker count. Review `xinterface relaunch --help` before use.

## Recovery

Stop the orchestrator first. Use the exact group, job and calculation identifiers from the run. [Check the scheduler](how-to.md#recover-a-run) before resolving an uncertain submission or releasing a claim.

| Command | Use when |
| --- | --- |
| `retry STEP` | Preparation or analysis failed and the cause has been fixed |
| `clear-refusal GROUP` | The scheduler explicitly refused submission and you fixed the request |
| `resolve-submission GROUP --job-id ID` | A submission reply was lost and the scheduler created job ID |
| `resolve-submission GROUP --no-job` | You verified that no job was created |
| `release-claim STEP/LABEL --worker-over [--from-group G]` | A worker left an empty claim and you verified that it has ended |
