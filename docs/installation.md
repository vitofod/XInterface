# Installation

## Requirements

- Linux (on Windows, the Windows Subsystem for Linux)
- Python 3.12
- Quantum ESPRESSO 7.1, 7.2 or 7.3, for calculations with density functional theory
- A CUDA-capable GPU and a separate Python environment, for calculations with [MACE](#mace)
- A batch scheduler: Slurm, PBS, Torque, LSF, SGE or HTCondor

Quantum ESPRESSO, MACE and the scheduler are needed only on the machine that runs the calculations. To prepare the input files or to visualise the results on a personal computer, the Python package is sufficient.

## Installation with pip

Create a virtual environment and install XInterface from the [source directory](download.md):

```bash
python3.12 -m venv ~/venvs/xinterface
source ~/venvs/xinterface/bin/activate
pip install -e .
```

The option `-e` installs the package in editable mode: the source directory must be kept in place.

## Installation with fixed dependencies

The file `envs/dev/requirements.lock` lists the exact versions of the dependencies with which XInterface is tested on Linux x86_64. To reproduce this environment, install [uv](https://docs.astral.sh/uv/) and run the script provided with the source code:

```bash
export VENV=~/venvs/xinterface
bash envs/dev/create_env.sh
source ~/venvs/xinterface/bin/activate
```

The script installs XInterface in editable mode and removes from the environment the packages that are not in the list.

## Check the installation

```bash
xinterface --version
xinterface check -r examples/ni_ni
```

The second command reads the configuration file of the [tutorial](tutorial.md) and prints a summary of the calculations it describes. It runs no calculation.

## Quantum ESPRESSO

XInterface runs the program `pw.x`, and `pp.x` for the charge displacement. Both must be available inside the jobs, through a module or a path. The commands that start them are given in the [configuration file](configuration.md#run_command).

The pseudopotentials are not distributed with XInterface. Collect the UPF files of the elements of interest in one directory of the cluster.

## MACE

Calculations with MACE use a separate Python environment, which contains PyTorch, MACE, [TorchSim](https://torchsim.github.io/torch-sim/) and cuEquivariance. The versions supported are the following:

```bash
python3.12 -m venv ~/venvs/mace
source ~/venvs/mace/bin/activate
pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cu126
pip install mace-torch==0.3.17 torch-sim-atomistic==0.7.0 atombatch==0.2.3 \
            ase==3.26.0 nvalchemi-toolkit-ops==0.4.1
pip install -r envs/mlip/cueq-cu12.txt
```

Both PyTorch and Warp, which is installed with TorchSim, must detect the GPU. Verify it in a job on a GPU node:

```bash
python -c "import torch; print(torch.cuda.is_available())"
python -c "import warp as wp; wp.init(); print(wp.is_cuda_available())"
```

Both commands must print `True`. If the second prints `False`, the NVIDIA driver is older than the one required by the installed version of Warp.

The file of the MACE model is not distributed with XInterface. The foundation models are available from the [mace-foundations](https://github.com/ACEsuit/mace-foundations) repository.

## Use on a cluster

- Install the environment on a file system that is visible from the compute nodes.
- Activate the environment in every new shell and in the [jobscripts](configuration.md#calculations) of the configuration file.
- Create the runs on the parallel file system rather than in the home directory.
