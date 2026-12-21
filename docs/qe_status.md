# Convergence and failures

XInterface follows each calculation to its end. The most frequent problems, such as crashes, missed convergence and jobs that exceed the walltime, are handled automatically. The intervention of the user is required when the automatic attempts have no effect, or when the cause can be removed only by the user. These cases are reported by `xinterface status`, together with their cause. A calculation that is not completed is never used in the analyses.

## Automatic recovery

### Calculations that reach the time limit

A calculation interrupted by the walltime is submitted again and continues from the point reached. The walltime of the new job is doubled at each consecutive interruption, up to [`max_walltime`](configuration.md#max_walltime). If `mixing_beta` is 0.3 or lower, it is raised to 0.5 in order to accelerate the self-consistent cycle. After two further interruptions the calculation is left to the user.

The interruptions are reduced by an adequate `walltime` for each step in [`cluster.steps`](configuration.md#clustersteps).

### Calculations that do not converge

If the self-consistent cycle or the relaxation of `pw.x` does not converge, the calculation is repeated with modified parameters:

| Level | `mixing_beta` | `nstep` (relaxations) |
|---|---|---|
| 1 | value of the configuration file | value of the configuration file |
| 2 | at most 0.2 | at least 200 |
| 3 | at most 0.1 | at least 250 |

The other parameters are not modified. A relaxation continues from the last structure when possible. If the third level does not converge either, the calculation is left to the user.

With MACE, a relaxation that reaches `maxsteps` continues from its last structure, at most twice.

### Jobs that are interrupted

A calculation whose job ends unexpectedly, for example because of the failure of a node, is repeated without changes, at most twice in a row.

## Intervention of the user

Errors of `pw.x`, jobs that exceed the available memory and jobs cancelled by the user are not repeated automatically. Proceed as follows.

1. Identify the calculation and the cause:

    ```bash
    xinterface status
    ```

2. Read the output of the calculation, `systems/<system>/<step>/<label>/output.pwo`, and the logs of the job in `jobs/<group>/`. The name of the group is listed by `xinterface status --calcs`.

3. Stop the workflow and correct the cause:

    ```bash
    xinterface stop --wait 60
    ```

4. Repeat the calculation. If only the resources, the commands or the jobscript were modified, use

    ```bash
    xinterface relaunch --step <step> --calc <label>
    ```

    If a parameter of the calculations was modified, for example a cutoff, the smearing or `electron_maxstep`, prepare the step again:

    ```bash
    xinterface prepare <step> --replace
    ```

    In this case all the calculations of the step whose input has changed are repeated, including those already completed.

5. Resume the workflow:

    ```bash
    xinterface start
    ```

The directory of a calculation must not be deleted in order to repeat it.

## Common problems

### The self-consistent cycle does not converge

Examine the estimated accuracy in the output of `pw.x`.

- If it decreases slowly, repeat the calculation with a larger number of iterations, by increasing `electron_maxstep`.
- If it oscillates, reduce `mixing_beta` or select `mixing_mode: local-TF`, which is suited to slabs.
- In metallic systems, a larger `degauss` improves the convergence. Its effect on the energies must be verified.
- In magnetic systems, verify the values of `starting_magnetization`.

The error `too many bands are not converged` indicates that the diagonalization failed. It is often solved by a larger `degauss` or by a larger number of bands (`nbnd`).

### The relaxation does not converge

Compare the forces and the energy of the last steps. If they decrease regularly, the relaxation needs more steps: continue it with `xinterface relaunch`. If they oscillate, the self-consistent threshold `conv_thr` may be too large with respect to `forc_conv_thr`. If the structure changes considerably, verify the initial slabs and the strain of the interface.

### The memory is insufficient

The state of the job is `OUT_OF_MEMORY`, or all the calculations of a step stop at the beginning. The memory required by `pw.x` is estimated in the first part of its output. Request more memory or more nodes in the jobscript and adapt `run_command`, or reduce the size of the interface with [`max_area`](configuration.md#max_area).

### The scheduler refuses the job

The account, the partition or the walltime is not valid. Correct the value in `config.yaml` and, except for the walltime, also in `jobs/<group>/jobscript.sh`, without modifying the last line of this file. Then allow a new submission and resume the workflow:

```bash
xinterface clear-refusal <group>
xinterface start
```

### `pw.x` does not start

The output is empty or contains no version. Verify `run_command`, the modules loaded in the jobscript and `pseudo_dir`, then use `xinterface relaunch`.

### The charge density is not available

The program `pp.x` failed in the step `charge`. Verify [`pp_command`](configuration.md#pp_command), then use

```bash
xinterface relaunch --step charge
```

### An analysis fails

The steps `match`, `plotpes`, `plotpes_scf` and `shear` are not repeated automatically if their job ends before completion. Increase the memory in [`analysis`](configuration.md#analysis) or the walltime of the step, then use

```bash
xinterface retry <step>
xinterface start
```

### The magnetizations disagree

The calculations combined in an analysis converged to different magnetic states. See [Magnetic systems](interface.md#magnetic-systems).

### The workflow is no longer active

If the background process was terminated, for example because the login node was restarted, `xinterface status` reports that it no longer runs. The results and the jobs are preserved. Read the last lines of `orchestrator.log` and execute `xinterface start` again.

### The run is in use

Only one command at a time can modify a run. Wait for the command indicated in the message, or stop the workflow with `xinterface stop`. If the message refers to a process on another node, verify that it is no longer active before removing the file `run.lock`.

## States of the calculations

`xinterface status --calcs` reports the following states.

| State | Meaning |
|---|---|
| `ready for the first run` | The input is prepared, and no job was submitted |
| `pending` | The job is in the queue |
| `running` | The calculation is running |
| `completed` | The calculation is converged |
| `not_converged` | The calculation ended without convergence |
| `crashed` | The calculation was interrupted or ended with an error |
