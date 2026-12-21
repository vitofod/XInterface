# How to

## Preview a structure without submitting jobs

From the checkout, copy the Ni example into a **new** working directory. This exercise runs only geometry analysis, prepares input files and writes a database. It needs no scheduler, QE executable or GPU.

```bash
mkdir "$HOME/ni-preview"
cp examples/ni_ni/{config.yaml,Ni_111_2x2.pwi} "$HOME/ni-preview/"
cd "$HOME/ni-preview"
```

For this preview, set `pseudo_dir: ./pseudo` in `config.yaml`. The writer needs a path to put in the input. No UPF is read by an engine here. Leave the two jobscripts unused.

```bash
xinterface analyse match
xinterface prepare pes_scf
xinterface prepare pes
xinterface database
xinterface view database
```

Open [the viewer](database.md). Expect three matched structures and eight prepared calculations. Energy columns remain empty. A prepared step can already read `running` while its individual calculations are `not_started`. Check the actual card with `grep -A1 K_POINTS systems/Ni111_Ni111/pes/*/input.pwi`.

Use a separate [cluster run](tutorial.md) for simulations so that the local preview paths stay out of production inputs.

## Generate one QE input

Copy `Ni_111_2x2.pwi` from `examples/ni_ni/` into an empty directory. Save the following as `single.yaml` there. It illustrates how to generate input for the isolated slab. Use the actual directory and converged parameters for your own calculation.

```yaml
structure:
  file: Ni_111_2x2.pwi
pseudo_dir: ./pseudo
pseudos: {Ni: Ni.pbe-n-rrkjus_psl.0.1.UPF}
starting_magnetization: {Ni: 0.5}
kpoints: 4 4 1 0 0 0
qe:
  version: 7.2
  control: {calculation: scf, prefix: Ni, outdir: OUT}
  system:
    ecutwfc: 60
    ecutrho: 480
    nspin: 2
    occupations: smearing
    smearing: mv
    degauss: 0.01
  electrons: {conv_thr: 1.0e-6}
```

```bash
xinterface gen single.yaml
```

Inspect `input.pwi` and `input.extxyz`. No calculation runs. To change the output name, add `generation: {file_prefix: Ni.pwi}`. Existing outputs are protected unless `generation.overwrite` is enabled. See [single-structure constraints](structures.md#single-structures).

## Change a calculation setting

1. Stop the orchestrator and check the remaining jobs. Avoid editing a run while a worker may still be using its files.
2. Update `config.yaml` and run `xinterface check`. Review [which changes affect reuse](store.md#decide-whether-to-reuse-work).
3. For a changed PES, run `xinterface prepare pes` to see which calculations differ. Only after reviewing those differences, use `xinterface prepare pes --replace` to move the affected calculations and their attempts into `replaced/`.
4. Recheck dependent steps. Regenerate any changed inputs and resume with `xinterface start` on the cluster. Earlier analyses may no longer be current.

Use a separate run for a convergence study to retain each setting and its outputs.

## Recover a run

Start with `xinterface status --calcs`. Check the affected job and your scheduler's accounting. If the orchestrator is active, run `xinterface stop --wait 60` on its host and wait for a free lock before corrective commands. Jobs already submitted can still run.

| Symptom | Action |
| --- | --- |
| The run is in use | Identify the owner and host. Wait for the writer to finish. Never remove a lock on the assumption that a job has ended. |
| Submission refused | Fix the group's `jobscript.sh` while keeping its final worker line. Update the YAML for future groups. Correct any walltime issue, then use `clear-refusal GROUP`. |
| Scheduler reply lost | Check queued, running **and finished** jobs. If found, use `resolve-submission GROUP --job-id ID`. Use `--no-job` only with evidence no job was created. |
| Calculation needs attention | Read the attempt and [failure states](qe_status.md). Once the worker has ended, fix the cause. For example, after correcting `pp_command`, use `xinterface relaunch --step charge --calc min_site_interface` for that failed calculation. |
| Analysis job failed | Check memory, walltime, stderr and prerequisites. Fix the issue, then use `xinterface retry STEP`. |
| Empty claim | Confirm the owner and worker have ended before using `release-claim`. Keep the claim if its status is uncertain. |

See [command arguments](cli.md#recovery). After the correction, resume on the cluster and monitor the next pass. For a completed or copied workflow, [audit the run](run_report.md).
