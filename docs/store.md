# Files and reuse

This page describes the files produced by a run and the conditions under which the existing results are used again.

## Example of a run

Consider the study of a nickel/nickel interface, starting from the structure of a relaxed Ni(111) slab, `Ni_111_2x2.pwi`. The run is created in a new directory, here called `Ni_Ni`, which initially contains two files:

```text
Ni_Ni/
├── config.yaml
└── Ni_111_2x2.pwi
```

In the configuration file the slab is used for both sides of the interface, with the name `Ni111`:

```yaml
interface:
  slabs:
    - {file: Ni_111_2x2.pwi, id: Ni111, miller: [1, 1, 1], bulk_modulus: 173.8}
    - {file: Ni_111_2x2.pwi, id: Ni111, miller: [1, 1, 1], bulk_modulus: 173.8}
```

The name of the system is therefore `Ni111_Ni111`. When the workflow is completed, the directory contains:

```text
Ni_Ni/
├── config.yaml
├── Ni_111_2x2.pwi
├── systems/Ni111_Ni111/
│   ├── match/
│   ├── pes/
│   │   ├── ontop_1-hollow_1/
│   │   └── ...
│   ├── plotpes/
│   ├── shear/
│   ├── adhesion/
│   ├── ppes/
│   ├── charge/
│   └── system.json
├── database/Ni111_Ni111.json
├── jobs/
└── orchestrator.log
```

| Path | Content |
|---|---|
| `systems/<system>/<step>/` | Results of each step: text files, figures and one directory for each calculation. See [Workflow steps](interface.md) |
| `systems/<system>/system.json` | Data of all the steps, read by the following steps |
| `database/<system>.json` | Copy of the results for the [visualization](database.md) and for further analysis with Python |
| `jobs/<group>/` | Jobscripts submitted to the scheduler and logs of the jobs |
| `orchestrator.log` | Log of the automatic workflow |
| `cli.log` | Log of the commands executed by the user |

The other files in the main directory, such as `jobs.json` and `orchestrator.json`, describe the state of the run. They are used by XInterface and must not be modified.

## Reuse of the results

A calculation is performed only once. When the workflow is started again, the completed calculations are used if their structure and parameters are those of the current configuration file. A run can therefore be extended by adding steps to `interface.steps` and executing `xinterface start`.

The effect of a modification of the configuration file depends on the quantity modified.

| Modification | Effect |
|---|---|
| Steps added to `interface.steps` | Only the new steps are executed |
| Resources: walltime, `groups`, jobscripts, `run_command` | None on the existing results |
| Parameters of an analysis: `fit`, `operations`, `interface.shear` | The analysis is repeated on the existing calculations |
| `site` or `shifts` | Only the calculations that are missing are performed |
| Convergence controls: `mixing_beta`, `nstep`, `electron_maxstep` | None on the existing results. They are used in the calculations prepared afterwards |
| Cutoffs, k-points, smearing, magnetization, pseudopotentials, model | The calculations must be [prepared again](#replacing-the-calculations) |
| Slabs or `inter_params` | The matching is repeated and the subsequent calculations must be prepared again |

The energies of calculations performed with different physical parameters are never combined.

!!! note
    Pseudopotentials and models are identified by their name or path. If the content of a file is modified, change its name.

## Replacing the calculations

When the modification affects calculations that already exist, XInterface does not overwrite them. The step stops and lists the differences. To perform the calculations with the new parameters, use the option `--replace`:

```bash
xinterface stop --wait 60
xinterface prepare pes --replace
xinterface start
```

The previous calculations are moved to the directory `replaced/`. If several steps are affected, replace them in the order of the workflow, each one after the steps on which it depends are completed.

To compare different parameters, for example in a convergence test, it is preferable to create a separate run for each set.

## Copying a run

For the visualization of the results, it is sufficient to copy the directory [`database/`](database.md). To copy all the files except the temporary files of `pw.x`:

```bash
rsync -a --exclude OUT/ --exclude density.filplot <user>@<cluster>:<path>/run/Ni_Ni/ Ni_Ni/
```

## Reducing the disk usage

Most of the space is occupied by the temporary files of the calculations. The following files can be deleted, always after the calculations concerned are completed.

| File | Can be deleted |
|---|---|
| `OUT/` | when the calculation is completed |
| `output.pwo`, `output.ppo`, `trajectory.extxyz`, `attempts/` | when the calculation is completed and the database is updated |
| `density.filplot` | when the whole run is finished |
| `record.json`, `structure_in.extxyz`, `input.pwi`, `system.json` | never, if the run is to be continued |
