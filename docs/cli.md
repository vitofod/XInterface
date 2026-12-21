# Command line

All the functions of XInterface are available through the command `xinterface`:

```bash
xinterface [-v] [-T] COMMAND [-r DIR] [options]
```

The list of the commands, with a short description of each, is printed by

```bash
xinterface --help
```

Every command has its own help, which describes its arguments and options:

```bash
xinterface prepare --help
```

| Option | Meaning |
|---|---|
| `-v`, `--version` | Prints the version |
| `-T`, `--traceback` | Prints the complete traceback of an error |
| `-r DIR`, `--run DIR` | Directory of the run. The default is the current directory |
| `-h`, `--help` | Prints the help of `xinterface`, or of the command after which it is written |

The exit code is 0 if the command succeeds, 1 in case of error and 2 if the command is not written correctly.

| Purpose | Commands |
|---|---|
| Preparation | [`check`](#check), [`gen`](#gen) |
| Automatic workflow | [`start`](#start), [`stop`](#stop), [`status`](#status) |
| Single steps | [`prepare`](#prepare), [`submit`](#submit), [`analyse`](#analyse) |
| Recovery | [`relaunch`](#relaunch), [`retry`](#retry), [`clear-refusal`](#clear-refusal), [`resolve-submission`](#resolve-submission), [`release-claim`](#release-claim) |
| Results | [`view`](#view), [`database`](#database) |

`start`, `submit` and `relaunch` submit jobs, and must be executed on a machine where the scheduler is available. The commands that modify the run cannot be used while the automatic workflow is active: execute `xinterface stop` first. `check`, `status`, `stop` and `view` are always available.

In the following, `STEP` is one of `match`, `pes`, `pes_scf`, `plotpes`, `plotpes_scf`, `shear`, `adhesion`, `ppes`, `charge`. `LABEL` is the name of a calculation within its step, and `GROUP` is the name of a group of jobs. Both are listed by `xinterface status --calcs`.

## Preparation

### `check`

```bash
xinterface check
```

Validates `config.yaml` and prints a summary: the system, the steps, the engine, the commands, the resources of each step and the placeholders still to be replaced. No files are written.

### `gen`

```bash
xinterface gen SETTINGS.yaml
```

Generates the input of a single `pw.x` calculation, outside the interface workflow. The input and the corresponding structure, in extended XYZ format, are written in the directory of the configuration file. See [Generation of a single input](configuration.md#generation-of-a-single-input).

## Automatic workflow

### `start`

```bash
xinterface start [--groups M] [--dry-run]
```

Starts the workflow in the background and returns immediately. All the steps listed in `interface.steps` are executed, from the preparation of the inputs to the final results. If the workflow was stopped, it is resumed.

| Option | Meaning |
|---|---|
| `--groups M` | Number of [groups](configuration.md#distribution-of-the-calculations) of each step, in place of the value in the configuration file |
| `--dry-run` | Shows the first jobs that would be submitted, without submitting them. It is available only before the first submission |

### `stop`

```bash
xinterface stop [--wait S]
```

Stops the workflow. The submitted jobs are not cancelled, and are recovered by the next `start`. The command must be executed on the machine where the workflow was started.

| Option | Meaning |
|---|---|
| `--wait S` | Waits up to `S` seconds until the workflow is stopped |

### `status`

```bash
xinterface status [--calcs]
```

Shows the state of the workflow, of the steps and of the jobs, and the calculations that require an intervention. The state is the one recorded at the last check of the scheduler.

| Option | Meaning |
|---|---|
| `--calcs` | Also lists every calculation, with its state, group and job |

## Single steps

### `prepare`

```bash
xinterface prepare STEP [--replace]
```

Writes the inputs of the calculations of a step. The steps on which it depends must be completed. No jobs are submitted, and existing calculations are not overwritten.

| Option | Meaning |
|---|---|
| `--replace` | Moves the calculations that differ from the current configuration to `replaced/` and prepares them again |

### `submit`

```bash
xinterface submit STEP [--groups M]
```

Submits the jobs of a prepared step. When it is executed again, it updates the state of the calculations and submits those that must be repeated. A calculation is never submitted twice. For `match`, `plotpes`, `plotpes_scf` and `shear`, it submits the job of the analysis.

| Option | Meaning |
|---|---|
| `--groups M` | Number of jobs, in place of the value in the configuration file |

### `analyse`

```bash
xinterface analyse STEP
```

Processes the completed calculations of a step and writes its results. The steps `match`, `plotpes`, `plotpes_scf` and `shear`, which perform no calculations, are executed entirely by this command on the current machine.

## Recovery

The use of these commands is described in [Convergence and failures](qe_status.md).

### `relaunch`

```bash
xinterface relaunch --step STEP [--calc LABEL ...] [options]
```

Repeats the calculations of a step that failed or did not converge, with the current commands and resources. The calculation continues from the point reached, when possible.

| Option | Meaning |
|---|---|
| `--calc LABEL ...` | Selects one or more calculations. By default, all those that can be repeated |
| `--level L` | [Level](qe_status.md#calculations-that-do-not-converge) of the parameters for convergence, from 1 to 3 |
| `--from-scratch` | Starts from the beginning instead of continuing |
| `--redo` | Also repeats completed calculations |
| `--groups M` | Number of jobs |
| `--from-group G` | Group from which the parameters of the last execution are taken, when they cannot be determined automatically |

### `retry`

```bash
xinterface retry STEP
```

Allows a failed step to start again, after its cause has been corrected. It is used mainly for the analyses, for example when a job exceeded its memory or its walltime.

### `clear-refusal`

```bash
xinterface clear-refusal GROUP
```

Allows a group of jobs refused by the scheduler to be submitted again, after the jobscript or the walltime has been corrected.

### `resolve-submission`

```bash
xinterface resolve-submission GROUP (--job-id ID | --no-job)
```

Resolves a submission that received no answer from the scheduler. Verify with the scheduler whether the job exists, and provide its identifier with `--job-id`, or use `--no-job` if it was not created.

### `release-claim`

```bash
xinterface release-claim STEP/LABEL --worker-over [--from-group G]
```

Releases a calculation that remains assigned to a job that is no longer active. Verify first that the job is finished. The calculation can then be repeated with `relaunch`.

## Results

### `view`

```bash
xinterface view [PATH ...] [--port PORT]
```

Opens the results in the browser, at `http://localhost:5000`. `PATH` is the directory of a run, its directory `database`, or one of the files in it. Several paths can be given in order to compare different runs. See [Local database](database.md).

| Option | Meaning |
|---|---|
| `--port PORT` | Port of the address. The default is `5000` |

### `database`

```bash
xinterface database
```

Updates the database of the run. The command is not required in normal use, since the database is updated automatically by the workflow and by `submit` and `analyse`.
