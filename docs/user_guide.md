# Using XInterface

Run commands inside the directory containing `config.yaml` or pass `-r DIR` to a run command. One directory holds one system. Start a fresh directory for a different pair of slabs or engine.

## Inspect the plan

From the [alpha checkout](download.md), copy the example to a new working directory on a shared filesystem. Choose an unused path.

```bash
mkdir "$HOME/ni-example"
cp examples/ni_ni/{config.yaml,Ni_111_2x2.pwi} "$HOME/ni-example/"
cd "$HOME/ni-example"
xinterface check
xinterface start --dry-run
```

Check the selected steps, engine, slab data and scheduler resources. Replace the sample paths and placeholders in [`config.yaml`](configuration.md). Check again. The dry run copies only the run folder and simulates its first pass. It requires a run without `jobs/`. A planned `running` result on this copy means no work has actually started.

## Run automatically

On the cluster login node, with the environment active and a validated configuration, submit the selected [workflow steps](interface.md).

```bash
xinterface start
xinterface status --calcs
```

`start` returns after launching a background process. It submits ready jobs, polls the scheduler and analyses completed calculations. The order of `interface.steps` breaks ties between ready steps. Prerequisites must be selected or already current.

`status` displays the most recently saved state. Check your scheduler separately for live job information. Follow `orchestrator.log` for the latest decisions. Use [the complete tutorial](tutorial.md) for a staged run with a geometry checkpoint.

## Run a step manually

When the orchestrator is stopped and `match` is complete, the following commands separate input preparation, submission and analysis.

```bash
xinterface prepare pes
xinterface submit pes
```

Inspect the files before submission. Run `xinterface submit pes` again on the cluster to reconcile job status. This **can submit retries**. Once all required results are complete, run `xinterface analyse pes`. For analysis-only steps use `submit` directly or `analyse` in an appropriate compute allocation.

## Pause or inspect

`xinterface stop --wait 60` requests a stop at the end of the current pass. **Submitted jobs continue.** Confirm the orchestrator has stopped and the lock is free before changing settings. Use `xinterface start` to resume. Never run two writers against the same directory.

You can [view the ASE database](database.md) while work continues. If the run stalls, use the [recovery guide](how-to.md#recover-a-run) and the [command reference](cli.md).
