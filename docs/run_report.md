# Audit a run

The read-only `interface_check.py report` command examines a run made through the CLI. Use the checkout and environment matching its version. The report can run on a local copy. It does not submit jobs or query the scheduler.

## Collect the evidence

Keep the whole run except for QE scratch directories (`OUT/`). Include the configuration, slab files, records, engine outputs, job logs, analysis tables, figures and density files. The [viewer database](database.md) alone cannot supply this evidence.

For Slurm accounting, collect the job IDs from `job_ids` in `jobs/*/submitted.json` and pass the comma-separated list on the cluster after all jobs end. Write the report outside the run directory.

```bash
sacct -P -j "$JOB_IDS" -o JobID,JobName,State,ExitCode,Elapsed,Timelimit,ReqMem,MaxRSS,NodeList > sacct.txt
```

## Read the report

Run from the root of the alpha checkout. Adjust the paths to the copies on your machine. Omit `--sacct` if accounting is unavailable.

```bash
python tests/hpc/interface_check.py report /path/to/Ni_Ni --sacct /path/to/sacct.txt
```

| Verdict | Meaning |
| --- | --- |
| `ok` | The checks for this topic passed |
| `note` | A difference deserves review |
| `not observed` | The step or supporting file was unavailable |
| `PROBLEM` | The evidence is inconsistent or the behavior differs from the expected one. The report exits with status 1. |

Read each topic, including those without observations. Missing accounting leaves scheduler resource use unverified. A consistent report cannot establish physical convergence with respect to the cell, k-points, cutoffs or model.

For a detailed list of the fields checked, see the [report protocol for this revision](https://github.com/vitofod/XInterface/blob/97530676d1a51cf08f7618a2bad09555f87aa6f8/docs/run_report.md).
