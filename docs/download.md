# Download

Use the **`with_db_ase` branch** for the `xinterface` command, `config.yaml` and the local structure viewer. The default branch, `main`, still contains the earlier TOML implementation.

## Get the alpha

```bash
git clone --branch with_db_ase https://github.com/vitofod/XInterface.git
cd XInterface
git rev-parse HEAD
```

Save the printed revision with your run. This guide was checked against [`9753067`](https://github.com/vitofod/XInterface/tree/97530676d1a51cf08f7618a2bad09555f87aa6f8). To reproduce that revision, run `git switch --detach 9753067` in the new clone before installing.

**Without Git** · [Download the same revision as a ZIP](https://github.com/vitofod/XInterface/archive/97530676d1a51cf08f7618a2bad09555f87aa6f8.zip), extract it and enter the directory containing `pyproject.toml`.

[Continue to installation](installation.md){ .md-button .md-button--primary }

## Choose a starting file

| Example | What you supply |
| --- | --- |
| [Ni(111) on Ni(111)](https://github.com/vitofod/XInterface/blob/97530676d1a51cf08f7618a2bad09555f87aa6f8/examples/ni_ni/config.yaml) | The [slab](https://github.com/vitofod/XInterface/blob/97530676d1a51cf08f7618a2bad09555f87aa6f8/examples/ni_ni/Ni_111_2x2.pwi) comes with the clone. Supply cluster settings and the Ni pseudopotential for calculations. |
| [Fe₃C on Ni](https://github.com/vitofod/XInterface/blob/97530676d1a51cf08f7618a2bad09555f87aa6f8/examples/fe3c_ni/config.yaml) | Both slab files, material data and settings for your machine |
| [Interface template](https://github.com/vitofod/XInterface/blob/97530676d1a51cf08f7618a2bad09555f87aa6f8/examples/interface.yaml) | Your own pair of slabs, engine inputs and cluster details |
| [Single input template](https://github.com/vitofod/XInterface/blob/97530676d1a51cf08f7618a2bad09555f87aa6f8/examples/single_input.yaml) | One structure and the settings for a `pw.x` input |

## Existing projects

Finish active TOML runs with the installation that created them. Keep that checkout and environment separate. The [TOML manual](https://github.com/vitofod/XInterface/blob/1aec8ce/docs/user_guide.md) describes those runs. For a new calculation, [transfer settings to YAML](configuration.md#from-toml-to-yaml) in a fresh directory.

If your clone predates the repository rename, update its remote with `git remote set-url origin https://github.com/vitofod/XInterface.git`. This leaves its current branch unchanged.
