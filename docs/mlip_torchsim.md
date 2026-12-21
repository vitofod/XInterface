# MACE with TorchSim

Use `mlip-torchsim` to evaluate several structures on one CUDA GPU. Each structure keeps its own ASE optimizer and constraints. TorchSim batches model evaluations through atombatch. Choose a new run directory and omit `charge` because the model provides no electron density.

## Prepare a GPU environment

Keep the [XInterface environment](installation.md) for the worker and the analyses. Install the model stack in a **second** environment on the cluster. Select a CUDA-enabled PyTorch build compatible with the compute nodes first.

The following package set targets Linux x86-64, Python 3.12 and PyTorch 2.8.0+cu126. Use the [pinned CUDA 12 packages](https://github.com/vitofod/XInterface/blob/97530676d1a51cf08f7618a2bad09555f87aa6f8/envs/mlip/cueq-cu12.txt) with this build. From the checkout, set `MLIP_PYTHON` to the absolute path of the second interpreter.

```bash
export MLIP_PYTHON=/path/to/mlip-env/bin/python
"$MLIP_PYTHON" -m pip install --dry-run "torch==2.8.0+cu126" "mace-torch==0.3.17" \
  "torch-sim-atomistic==0.7.0" "atombatch==0.2.3" "ase==3.26.0" \
  "nvalchemi-toolkit-ops==0.4.1" "warp-lang==1.20.1" -r envs/mlip/cueq-cu12.txt
```

Review the proposed changes, then repeat without `--dry-run` and run `"$MLIP_PYTHON" -m pip check`. The GPU driver must also support Warp. XInterface enables cuEquivariance automatically and requires a successful conversion. Confirm the runtime with a small scheduled job before scaling up. Package resolution alone cannot validate a GPU installation.

## Adapt a run

Start with the Ni configuration in a separate directory. **Edit the existing mappings** as shown below. Retain `interface.slabs`, your matching settings, the two jobscripts and per-step walltimes. Request one GPU per worker. Replace the model and interpreter paths.

```yaml
interface:
  engine: mlip-torchsim
  steps: [match, pes, plotpes, shear, adhesion, ppes]
mlip:
  type: MACE
  path: /path/to/mace-omat-0-medium.model
  version: 0.3.17
  kwargs: {default_dtype: float64}
  fmax: 0.01
  maxsteps: 500
cluster:
  run_command: /path/to/mlip-env/bin/python
  groups: 1
  engines:
    mlip-torchsim:
      max_active: 4
      max_atoms: 256
```

Remove QE-only sections, k-points and `cluster.pp_command`. Run `xinterface check` to confirm the engine. The model must be a local MACE file. `version` identifies the loader package. Select the precision and, for multi-head models, the head appropriate to the weights. Leave device and acceleration settings to XInterface.

- `fmax` is the force threshold in eV/Å. `maxsteps` limits the optimizer steps.
- `max_active` limits simultaneous calculations and `max_atoms` bounds the initial model call. Both are optional. If memory runs out, the executor can split a batch. A single structure must still fit.
- Inspect `result.json` for each calculation and `torchsim_run.log` under the job group. Numerical rounding can depend on batch composition. Record the model file identity separately.

## Optional dispersion

`mlip.dispersion.parameters` takes the absolute path to the D3 reference tables. Generate them once using the [table preparation script](https://github.com/vitofod/XInterface/blob/97530676d1a51cf08f7618a2bad09555f87aa6f8/xinterface/engines/mlip/d3_tables.py) in the model environment on a networked machine.

```bash
"$MLIP_PYTHON" -I xinterface/engines/mlip/d3_tables.py /path/to/dftd3_parameters.pt
```

This adds two-body D3(BJ) with PBE parameters. The kernel uses single precision even with a double-precision model. Check the model's training target first. Adding this correction to a model trained with dispersion can count it twice. Keep corrected and uncorrected runs separate.
