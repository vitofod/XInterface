# Using XInterface

This page describes how to organise, execute and monitor a run. The options of every command are listed in [Command line](cli.md), and the quantities computed by each step are described in [Workflow steps](interface.md).

## Organisation of the runs

A run is a directory that contains the input files of one interface. It is convenient to collect the runs in a common directory, on the parallel file system of the cluster:

```text
run/
├── Ni_Ni/
│   ├── config.yaml
│   └── Ni_111_2x2.pwi
└── Fe_Ni/
    ├── config.yaml
    ├── Fe110.pwo
    └── Ni111.pwo
```

```bash
mkdir -p run/Ni_Ni
cd run/Ni_Ni
```

Each run needs the following files.

| File | Quantum ESPRESSO | MACE |
|---|---|---|
| Structures of the two slabs | in the directory of the run | in the directory of the run |
| [`config.yaml`](configuration.md) | in the directory of the run | in the directory of the run |
| Pseudopotentials (UPF) | in the directory given by `pseudo_dir` | not needed |
| Model | not needed | at the path given by `mlip.path` |

The pseudopotentials and the models can be shared by all the runs, and need not be copied into each of them. If the two slabs are identical, one structure file is sufficient.

All the commands act on the current directory. The option `-r` selects another one: `xinterface status -r run/Fe_Ni`.

## Preparation of the input

1. **Slabs.** Prepare the two slabs and relax them with the same parameters as the run: XInterface uses the structures as they are. The programs [XBulk](https://github.com/Luca-con-la-elle/XBulk) and [XSurf](https://github.com/Luca-con-la-elle/XSurf) can be used for the bulk and for the surfaces. The accepted formats are listed in [`file`](configuration.md#file).
2. **Configuration.** Copy a configuration file from the [`examples`](https://github.com/vitofod/XInterface/tree/main/examples) directory of the source code and adapt it. The keys are described in [Configuration file](configuration.md).
3. **Validation.** Check the file until no errors or placeholders are reported:

```bash
xinterface check
```

`check` does not verify the values that depend on the cluster. In particular, the number of processes in `run_command` must agree with the resources requested in the jobscript.

## Matching the slabs

The matching determines the size of the interface and the number of calculations, and therefore the cost of the run. It should be examined before any calculation is started. Set

```yaml
interface:
  steps: [match]
```

and start the workflow, which submits one short job:

```bash
xinterface start
```

The matching can also be executed directly on the current machine, for example a personal computer or an interactive session:

```bash
xinterface analyse match
```

The result is summarised in `systems/<system>/match/match.output`. Verify the strain of the two slabs, the number of atoms and the number of calculations, as explained in [Interface matching](interface.md#match). If the interface is not satisfactory, modify [`interface.inter_params`](configuration.md#interfaceinter_params) and repeat the matching.

## Running the complete workflow

List the required steps in the configuration file:

```yaml
interface:
  steps: [match, pes, pes_scf, plotpes, plotpes_scf, shear, adhesion, ppes, charge]
```

and start the workflow from the login node of the cluster:

```bash
xinterface start
```

The command starts a process in the background and returns immediately. From this point the workflow is automatic: XInterface prepares the calculations, submits the jobs, waits for their completion, repeats the calculations that were interrupted or did not converge, analyses the results and proceeds to the following steps, until all the results are available. The connection to the cluster can be closed. The steps that are already completed, such as the matching, are not repeated.

Crashes, calculations that do not converge and calculations that exceed the walltime are handled without any action of the user. If the attempts of XInterface have no effect, or if the cause can be removed only by the user, for example an error in the input or insufficient memory, the calculation is reported by `xinterface status` and the user is asked to intervene. The rules are described in [Convergence and failures](qe_status.md).

The first jobs appear in the queue after a few minutes. The option `--dry-run` shows the jobs that would be submitted first, without submitting them. It is available before the first job of the run.

### Stop and resume

```bash
xinterface stop
xinterface start
```

`stop` ends the background process, while the jobs already submitted continue. `start` recovers them and proceeds from the point reached. The configuration file can be modified between the two commands.

## Parallel execution of the calculations

A step such as the PES consists of several independent calculations. XInterface distributes them in a different way with the two engines.

### Quantum ESPRESSO

The calculations of a step are divided into groups, according to the configuration file. Each group is one job, and the groups run in parallel, so that several calculations are performed at the same time and the duration of the step is reduced. The calculations of the same group run one after the other. The number of groups is given by `groups`, for all the steps or for each of them:

```yaml
cluster:
  groups: 2
  steps:
    pes: {walltime: 12:00:00, groups: 4}
    ppes: {walltime: 04:00:00, groups: 8}
```

With these values the step `pes` runs four calculations at the same time, and `ppes` eight. Choose the number of groups according to the number of calculations and to the nodes available. The number of calculations of the PES is reported in `match.output`. The choice is discussed in [Distribution of the calculations](configuration.md#distribution-of-the-calculations).

### MACE

The calculations with MACE are performed through [TorchSim](https://torchsim.github.io/torch-sim/), which evaluates many structures at the same time on a single GPU. All the calculations of a step run together in one job:

```yaml
cluster:
  groups: 1
```

It is not advisable to perform the calculations with MACE one at a time, for example by setting `max_active: 1` in [`cluster.engines`](configuration.md#clusterengines). A single structure uses only a small part of the capacity of the GPU, and the step would take considerably longer. If the memory of the GPU is not sufficient for all the structures, the batch is divided automatically.

## Running one step at a time

The steps can also be executed manually. The steps `pes`, `pes_scf`, `adhesion`, `ppes` and `charge` perform calculations and consist of three phases:

```bash
xinterface prepare pes
xinterface submit pes
xinterface analyse pes
```

1. `prepare` writes the inputs of the calculations in `systems/<system>/pes/`. No job is submitted, and the inputs can be inspected.
2. `submit` submits the jobs. Execute it again when the jobs are finished: it updates the state of the calculations and submits those that must be repeated.
3. `analyse` processes the results when all the calculations are completed.

The steps `match`, `plotpes`, `plotpes_scf` and `shear` only process data. They are executed in a job with `submit`, or directly with `analyse`:

```bash
xinterface submit plotpes
```

or

```bash
xinterface analyse plotpes
```

`analyse` runs on the current machine: for large interfaces use a compute node, since the interpolation of the PES and the shear strength require a considerable amount of memory and time. After `submit`, execute the same command again when the job is finished, in order to register its result.

The steps must be executed in the order of their dependencies:

```mermaid
flowchart LR
    match --> pes --> plotpes --> shear
    match --> pes_scf --> plotpes_scf
    pes --> adhesion
    pes_scf -.-> adhesion
    adhesion --> ppes
    adhesion --> charge
```

`adhesion` depends on the PES selected in [`interface.adhesion`](configuration.md#interfaceadhesion), which by default is `pes`.

The manual commands and the background process cannot be used at the same time. If the workflow was started with `start`, stop it first.

## Monitoring a run

```bash
xinterface status
```

lists the steps with their state, the calculations that require an intervention and the jobs. With the option `--calcs` it also lists every calculation.

```text
Steps (state saved <time>)
  match       completed  <time>
  pes         running    <time>  calculations: 3 completed, 1 running
  plotpes     waiting    <time>  waits for pes
  shear       waiting    <time>  waits for plotpes, pes
```

| State of a step | Meaning |
|---|---|
| `waiting` | The steps on which it depends are not completed |
| `running` | Its jobs are in the queue or running |
| `completed` | Its results are available |
| `blocked` | A previous step must be completed or repeated |
| `failed` | An intervention is required. The reason is reported |

The information refers to the last check of the scheduler, which is performed every [`polling_interval`](configuration.md#polling_interval) seconds. The log of the workflow is written in `orchestrator.log`:

```bash
tail -f orchestrator.log
```

If a calculation requires an intervention, see [Convergence and failures](qe_status.md).

## Results

The results of each step are written in `systems/<system>/<step>/`, as text files and figures. They are described in [Workflow steps](interface.md). The same results can be explored in the browser, on the cluster or on a personal computer, with the [local database](database.md):

```bash
xinterface view
```
