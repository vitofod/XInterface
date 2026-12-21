# Convergence and failures

A scheduler job can finish with an unusable calculation. Start with `xinterface status --calcs`, locate the calculation's `record.json` and inspect the last attempt. For a concatenated `output.pwo` read only the **last** `Program PWSCF` run.

## Check each stage

| Stage | What to verify |
| --- | --- |
| Scheduler | Match the group, worker, job ID, state and exit code with the scheduler. A saved state may be older than the live job. |
| Process | `JOB DONE.` indicates that QE ended. Look for an error message or a truncated output if it is missing. |
| Electronic convergence | Inspect the outcome of the last self-consistent field (SCF) cycle. An earlier success cannot establish final convergence. |
| Geometry | For `relax` look for the optimizer's convergence declaration. A step limit or small printed force alone is insufficient. For `scf` the geometry state is `n/a`. |
| Final structure | Check the complete final coordinates block for a relaxation, the atom order, labels, constraints and cell. |
| Parsing | Require `parsing: ok` and the expected results. A parse failure has a reason in `parse_error`. |
| Model | Check observed version, species and UPF names against the requested model. |
| Density | For `charge` also check the [post-processing output](qe_charge.md) of this attempt. |

An unknown state means the evidence is incomplete. If a file ends mid-cycle, the job may still be writing or may have been interrupted. Confirm which before attempting recovery.

For MACE, SCF is inapplicable. Check each `result.json`, geometry outcome and recorded model. The batch exit status alone is insufficient.

## Inspect before retrying

Read the job's stderr, the effective input and the last part of the engine output. Distinguish a walltime stop from a memory failure, an electronic convergence failure or invalid settings. The workflow can retry some failures automatically. Check the latest group and whether a further attempt is already scheduled.

For a calculation marked as needing attention, follow [Recover a run](how-to.md#recover-a-run). For a finished chain, [audit the files](run_report.md).
