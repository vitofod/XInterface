# Installation

Start in the [alpha checkout](download.md) on Linux or WSL with Python 3.12. Install the same revision on the cluster and on any workstation where you want to open a database.

## Create an environment

Choose one method. Use a new directory for the environment and keep the checkout in place because the installation is editable.

=== "Locked environment"

    With [uv](https://docs.astral.sh/uv/) on your path, install the versions in `envs/dev/requirements.lock`. The script synchronizes the environment and removes packages outside the lock.

    ```bash
    export VENV="$HOME/.venvs/xinterface-alpha"
    bash envs/dev/create_env.sh
    source "$VENV/bin/activate"
    ```

=== "Python and pip"

    This route resolves dependencies from `pyproject.toml`. Versions can differ from the lock.

    ```bash
    python3.12 -m venv "$HOME/.venvs/xinterface-alpha"
    source "$HOME/.venvs/xinterface-alpha/bin/activate"
    python -m pip install -e .
    python -m pip check
    ```

## Check the installation

Run these commands from the checkout. They require neither a scheduler nor a simulation engine.

```bash
xinterface --version
xinterface --help
xinterface check -r examples/ni_ni
xinterface start --dry-run -r examples/ni_ni
```

At the documented revision the version is `xinterface-0.1.0.dev0`. Look for `Ni111_Ni111`, engine `qe` and a list of placeholders including `pseudo_dir`. The dry run plans **one** analysis job for `match` on a temporary copy. It submits nothing. Fill the placeholders before a real run.

If the command is missing, check `git branch --show-current`, `command -v python` and `python -m pip show xinterface`. A detached checkout has no branch name. Verify its revision with `git rev-parse HEAD`.

## Prepare the cluster

Make the checkout, environment, run directory and input files visible at the same paths on login and compute nodes. Check that site policy allows the background orchestrator on the login node.

| Purpose | Additional requirements |
| --- | --- |
| Submit and monitor jobs | Scheduler commands on the login node and [jobscripts](execution.md) for your allocation |
| Quantum ESPRESSO | A working `pw.x` and pseudopotentials on the compute nodes. Add `pp.x` for charge displacement. See [QE settings](qe.md). |
| MACE | One CUDA GPU per worker, a model file and a [separate Python environment](mlip_torchsim.md) |

For [local visualization](database.md) the base installation is enough. To run your first calculation, follow the [complete tutorial](tutorial.md).
