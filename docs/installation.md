# Installation

## Requirements

- Linux on x86_64 (on Windows, the Windows Subsystem for Linux)
- Python 3.12
- Quantum ESPRESSO, for calculations with density functional theory
- A CUDA-capable GPU, for calculations with [MACE](#mace)
- A batch scheduler: Slurm, PBS, Torque, LSF, SGE or HTCondor

Quantum ESPRESSO, the GPU and the scheduler are needed only on the machine that runs the calculations. To prepare the input files or to visualise the results, a personal computer is sufficient.

## Install XInterface

[Download](download.md) the source code and run the installation script from its directory, on a machine connected to the internet:

```bash
bash install.sh
```

The script downloads about 3.6 GB and takes several minutes. It creates the Python environment `~/venvs/xinterface` and installs in it everything that XInterface needs, for the calculations with Quantum ESPRESSO and for those with MACE:

- XInterface and its dependencies;
- PyTorch, MACE, [TorchSim](https://torchsim.github.io/torch-sim/) and cuEquivariance, for the calculations on the GPU;
- the coefficients of the optional [DFT-D3 correction](configuration.md#mlipdispersion).

Activate the environment in every new shell:

```bash
source ~/venvs/xinterface/bin/activate
```

The same line must be written in the [jobscripts](configuration.md#calculations) of the configuration file. On a cluster, the environment must be installed on a file system that is visible from the compute nodes.

### Options

| Option | Meaning |
|---|---|
| `--venv DIR` | Creates the environment in `DIR` |
| `--without-mace` | Leaves out PyTorch, MACE and TorchSim. The installation requires less than 1 GB instead of about 7 GB, and is sufficient for the calculations with Quantum ESPRESSO and for a personal computer |

If the command `python3.12` is not available, load the corresponding module of the cluster or give the path of the interpreter:

```bash
PYTHON=/path/to/python3.12 bash install.sh
```

### Check the installation

```bash
xinterface --version
xinterface check -r examples/ni_ni
```

The second command reads the configuration file of the [tutorial](tutorial.md) and prints a summary of the calculations it describes. It runs no calculation.

### Update

XInterface runs from the directory of the source code, which must be kept in place. To update it, download the new version and run the script again:

```bash
git pull
bash install.sh
```

## Quantum ESPRESSO

Quantum ESPRESSO must be available on the cluster. XInterface starts it when it is needed: from the two slabs and the configuration file, it writes the inputs, submits the jobs and runs `pw.x` in them, followed by `pp.x` for the charge displacement.

The [configuration file](configuration.md#cluster) specifies how the programs are started on the cluster, that is, the module that provides them and the command that runs them in parallel:

```yaml
cluster:
  run_command: mpirun -np 4 pw.x
  pp_command: mpirun -np 4 pp.x
  calculations: |
    #!/bin/bash
    #SBATCH --nodes=1
    #SBATCH --ntasks-per-node=4
    module load <quantum-espresso>
    source ~/venvs/xinterface/bin/activate
```

If the cluster does not provide a module, the path of the program can be written in the command, for example `mpirun -np 4 /path/to/bin/pw.x`.

## MACE

The packages required by MACE are installed by `install.sh`. The file of the model must be downloaded separately: the foundation models are available from the [mace-foundations](https://github.com/ACEsuit/mace-foundations) repository, and are compared in [Choice of the model](configuration.md#choice-of-the-model).

Before the first calculation, verify in a job on a GPU node that PyTorch and Warp, the library used by TorchSim, detect the GPU:

```bash
source ~/venvs/xinterface/bin/activate
python -c "import torch; print(torch.cuda.is_available())"
python -c "import warp as wp; wp.init(); print(wp.is_cuda_available())"
```

Both commands must print `True`. If the second prints `False`, the NVIDIA driver of the node is older than the one required by Warp: load a CUDA 13 module in the job, if the cluster provides it, and repeat the test.
