# Xinterface

Workflows for the properties of solid interfaces with Quantum ESPRESSO and MLIPs.

**Status: pre-alpha.** Only the interface workflow is implemented: with
Quantum ESPRESSO (`pw.x`, `pp.x`) or with a MACE potential in batches on one
GPU. The examples assume Slurm. QE 7.1, 7.2 and 7.3 are the versions the code
is written for. The licence is still to be decided; the licences of
third-party code are in [NOTICE](NOTICE).

The bulk and the slabs come from two companion programs,
[XBulk](https://github.com/Luca-con-la-elle/XBulk) and
[XSurf](https://github.com/Luca-con-la-elle/XSurf): the settings have the same
form, and the bulk modulus and the k-points of the slabs are read from their
files.

## Install

Python 3.12 and [uv](https://docs.astral.sh/uv/) are needed. The full
instructions, with a plain `pip` alternative, are in section 2 of the
[user guide](docs/user_guide.md#2-requirements-and-installation).

```bash
git clone https://github.com/vitofod/TriboWorkFlow.git xinterface
cd xinterface
PYTHON=$(python3.12 -c 'import sys; print(sys.executable)') VENV=$HOME/venvs/xinterface \
    UV=<path-to-uv> bash envs/dev/create_env.sh
source $HOME/venvs/xinterface/bin/activate
xinterface --help
```

## Use

1. Read the [user guide](docs/user_guide.md): from the installation to the
   results of a complete run, with every setting explained. For a first run
   follow the [tutorial](docs/tutorial.md): one system, from the two slabs to
   the figures, with the files of [`examples/ni_ni/`](examples/ni_ni/).
2. Start from [`examples/fe3c_ni/config.yaml`](examples/fe3c_ni/config.yaml):
   one file with the settings of the run and the two jobscripts, of the
   calculations and of the analyses. Replace its placeholders and the values
   of the machine where it was written with yours.
3. Check the settings with `xinterface check`, rehearse with
   `xinterface start --dry-run`, and run with `xinterface start`.
4. Copy the folder `database/` of the run to your computer and look at the
   results in the browser with `xinterface view`.

## Documentation

| Document | Content |
|---|---|
| [docs/user_guide.md](docs/user_guide.md) | installation, settings, jobscripts, commands, a complete run, troubleshooting |
| [docs/tutorial.md](docs/tutorial.md) | a complete run of one system, step by step, with the results read |
| [docs/cli.md](docs/cli.md) | every command, with examples |
| [docs/configuration.md](docs/configuration.md) | every key of `config.yaml` |
| [docs/interface.md](docs/interface.md) | the nine steps of the interface workflow |
| [docs/execution.md](docs/execution.md) | jobs, workers, relaunches, the orchestrator |
| [docs/database.md](docs/database.md) | the results of a run in one file, in the browser and from Python |

The other documents in `docs/` describe parts of the code for developers.
