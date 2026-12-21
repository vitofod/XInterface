# Cluster and jobscripts

Place both jobscripts under `cluster` in `config.yaml`. XInterface appends its worker or analysis command. Supply resource directives and environment setup. The calculation launcher belongs in `run_command`.

## Slurm example

Adapt the allocation, module, paths and MPI launcher to your cluster. The example requests four MPI tasks for QE and one task for analysis. Replace every angle-bracket placeholder before submission.

```yaml
cluster:
  scheduler: slurm
  run_command: mpirun -np 4 pw.x
  pp_command: mpirun -np 4 pp.x
  calculations: |
    #!/bin/bash
    #SBATCH --account=<account>
    #SBATCH --partition=<partition>
    #SBATCH --ntasks=4
    module load <quantum-espresso>
    source <environment>/bin/activate
  analysis: |
    #!/bin/bash
    #SBATCH --account=<account>
    #SBATCH --partition=<partition>
    #SBATCH --ntasks=1
    source <environment>/bin/activate
  groups: 1
  steps:
    match: {walltime: "00:30:00"}
    pes: {walltime: "02:00:00", groups: 2}
```

Align every `#SBATCH` with the shebang inside the literal block. Slurm ignores directives after the first executable line. The YAML indentation must leave the directives at the start of the generated lines. Inspect `jobs/<group>/jobscript.sh` after submission.

`match`, `plotpes`, `plotpes_scf` and `shear` each use one analysis job. If `analysis` is omitted they inherit `calculations`. Both need the XInterface environment. For [MACE](mlip_torchsim.md), `run_command` points to the separate model interpreter.

## Budget time and workers

| Key under `cluster` | Default | Effect |
| --- | --- | --- |
| `scheduler` | `slurm` | Also accepts `pbs`, `torque`, `lsf`, `sge`, `htcondor` and `condor`. Adapt directives and check local support. |
| `steps.<step>.walltime` | `24:00:00` | Time per job. On Slurm this overrides a script's `--time`. |
| `steps.<step>.submit_options` | `[]` | Extra scheduler arguments for this step, e.g. `["--qos=debug"]` |
| `groups` | Unset | Worker jobs per calculation group. Override with `steps.<step>.groups` or, with highest priority, `--groups`. Set it for unattended runs. |
| `max_jobs` | Unlimited | Cap on concurrent jobs of this run, including queued jobs |
| `polling_interval` | 1800 s | Interval between scheduler checks |
| `job_report_wait` | 3600 s | Time to allow for a submitted job missing from the scheduler before asking for intervention |
| `max_seconds_margin` | 600 s | Reserve for writing restart files and other overhead. Keep it below each calculation walltime. |
| `max_walltime` | `24:00:00` | Limit on automatic walltime increases after successive time-limit stops |

A worker uses the time left in its allocation after subtracting elapsed time and the margin. It can take several calculations in succession. For four QE sites and `groups: 2`, at most two workers share four calculations. Each worker requests its full jobscript allocation. TorchSim instead claims free calculations in batches.

Run `xinterface check` to review jobscripts and effective times. Use `xinterface start --dry-run` before the first submission. Neither command can check your account, queue permissions, memory or MPI layout.

For the details of worker claims, restart conditions and automatic remedies, see the [execution protocol](https://github.com/vitofod/XInterface/blob/97530676d1a51cf08f7618a2bad09555f87aa6f8/docs/execution.md).
