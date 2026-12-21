# Files and reuse

## Find a result

```text
Ni_Ni/
├── config.yaml
├── Ni_111_2x2.pwi
├── orchestrator.json
├── orchestrator.log
├── cli.log
├── jobs.json
├── jobs/<group>/jobscript.sh
├── database/Ni111_Ni111.json
└── systems/Ni111_Ni111/
    ├── system.json
    ├── match/match.output
    ├── pes/<label>/record.json
    ├── pes/<label>/input.pwi
    └── pes/<label>/output.pwo
```

| File | Question it answers |
| --- | --- |
| `jobs.json` and `jobs/<group>/` | Which jobs were requested, with which resources and logs? |
| `orchestrator.json` and `orchestrator.log` | What did the last pass decide for each step? |
| `record.json` | Which inputs, engine, attempts, states and results belong to this calculation? |
| `system.json` | Which structures, energies and analyses make up the system, and where did they come from? |
| `database/<system>.json` | Which structures and current results can I inspect on another machine? |

For QE, compare `input.pwi` with the effective `run.pwi` of the attempt. Inspect archived attempts under `attempts/`. For TorchSim, look for `input.json`, `job.json` and `result.json`. A group's jobs can cover several calculation directories.

## Decide whether to reuse work

The workflow checks for complete results, the expected input fingerprint and consistency between the expected model and the available observations. An analysis also depends on the calculations and earlier entries that supplied its inputs. Check that they are current before using a number left in `system.json`.

**Computational settings** such as the functional, cutoffs, k-points, smearing, spin and dispersion affect comparisons. Model identity includes the MLIP loader, path, version and options. Never subtract energies from incompatible models.

**Resource settings** such as worker count or walltime can change without changing the physical model. Some attempt controls such as `mixing_beta` may retain their prepared values. Inspect the effective input and latest attempt after changes.

!!! warning "Preserve the actual model files"
    UPF names and MLIP paths cannot detect a file silently replaced under the same name. QE's reported UPF MD5 values are stored as observations. Archive the exact files or record their checksums independently.

## Retain a restartable run

Keep original configurations, structures, records, job metadata, analysis files and any needed scratch directories. In particular, keep `OUT/` for possible restarts and `density.filplot` for charge analysis. Do not remove scratch or claims while jobs may still be active. A [viewer snapshot](database.md) is sufficient for browsing only.

For code that consumes the JSON directly, consult the [record schema](https://github.com/vitofod/XInterface/blob/97530676d1a51cf08f7618a2bad09555f87aa6f8/docs/store.md) and [ASE row fields](https://github.com/vitofod/XInterface/blob/97530676d1a51cf08f7618a2bad09555f87aa6f8/docs/database.md#what-it-holds).
