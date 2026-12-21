# Workflow steps

Choose the observable first. A **potential energy surface** (PES) records how the energy varies as one slab shifts laterally over the other. The **perpendicular PES** (PPES) varies the separation at a selected lateral site.

## Dependencies and cost

Let **N** be the number of symmetry-inequivalent shifts reported by `match` and **S** the number of perpendicular shifts. The counts below exclude retries. Four steps are pure analyses, each scheduled as one job by the orchestrator.

| Step | Needs | Engine calculations | Result |
| --- | --- | --- | --- |
| `match` | Two slabs | 0 | Common cell, strain, site equivalences and lateral shifts |
| `pes` | `match` | N relaxations | Energy at each shift after relaxing along z |
| `pes_scf` | `match` | N static | Surface at fixed geometry, optionally with reduced slabs |
| `plotpes` | `pes` | 0 | Interpolated relaxed surface and sampled points |
| `plotpes_scf` | `pes_scf` | 0 | Interpolated static surface and sampled points |
| `shear` | `plotpes` | 0 | Three minimum-energy paths, profiles and shear strengths |
| `adhesion` | Selected `pes` or `pes_scf` | 4 relaxations | Two free slabs and the interface at both extrema |
| `ppes` | `adhesion` | S static | Rigid separation scan, optional binding fit |
| `charge` | `adhesion` | 3 static plus 3 `pp.x` calls | Electron density difference, plane averages and cube file |

For all nine steps, budget **2N + 4 + S + 3** calls to `pw.x` plus the three density post-processings. The [worker count](execution.md#budget-time-and-workers) controls how many jobs share these calculations.

## Choose a path

Use one of these lists under `interface.steps` in a fresh run.

| Goal | Steps |
| --- | --- |
| Inspect the proposed geometry | `[match]` |
| Screen a static surface | `[match, pes_scf, plotpes_scf]` |
| Estimate ideal shear strength | `[match, pes, plotpes, shear]` |
| Separate a relaxed interface | `[match, pes, adhesion, ppes]` |
| Study charge redistribution | `[match, pes, adhesion, charge]` with QE |

For adhesion from the static surface, set `interface.adhesion.pes: pes_scf`. The regular calculation rebuilds complete slabs at the selected sites. A short adhesion calculation uses the reduced slabs and requires a short static PES.

## Interpret the geometry

Check `match/match.output` for the actual cell, strain, top slab and sampling count. Verify the [constraints](structures.md#which-atoms-move) at the minimum and maximum. After adhesion, `ppes` moves every atom belonging to the top slab rigidly along z. `charge` evaluates the interface and its two parts at the same frozen geometry.

Use [energies and units](qe_results.md) to relate the tables to the physical quantities. View the [worked Ni example](tutorial.md#read-the-surface) for an interpretation of the plots.

The [implementation reference](https://github.com/vitofod/XInterface/blob/97530676d1a51cf08f7618a2bad09555f87aa6f8/docs/interface.md) lists the output keys, provenance and recomputation rules for each step.
