# Quantum ESPRESSO and k-points

Set `interface.engine: qe` and supply the following **top-level** sections. The values come from the Ni tutorial. Converge your cutoffs, sampling and smearing for the property you need.

```yaml
pseudo_dir: /path/to/pseudo
pseudos: {Ni: Ni.pbe-n-rrkjus_psl.0.1.UPF}
starting_magnetization: {Ni: 0.5}
kpoints: {kdens: 3}
qe:
  version: 7.2
  control: {nstep: 150, disk_io: low, etot_conv_thr: 1.0e-4, forc_conv_thr: 1.0e-3}
  system:
    ecutwfc: 60.0
    ecutrho: 480.0
    occupations: smearing
    smearing: mv
    degauss: 0.01
    nspin: 2
  electrons: {electron_maxstep: 200, conv_thr: 1.0e-6, mixing_beta: 0.5}
```

## Species

List each label in `pseudos` exactly once. Its order sets `ATOMIC_SPECIES` and the indices of species-dependent parameters. Use `auto` for a pseudopotential only if the structure files unambiguously identify it. Make the actual UPF files accessible to the workers.

- `pseudo_dir` accepts a path relative to the YAML file, `~` or environment variables. A missing variable prevents input generation.
- `masses` optionally overrides masses in atomic mass units. Missing values come from the QE structures or standard atomic weights.
- Supply `starting_magnetization` explicitly for each label that needs it. Slab files do not set these values for a workflow.

## K-points

Choose **one** form. Check the actual card in `input.pwi` after preparation.

| Example | Interpretation |
| --- | --- |
| `kpoints: {kdens: 3}` | Round the product of the density and each reciprocal-vector length (including 2π). Slabs and interfaces use one division along z. |
| `kpoints: 6 6 1 0 0 0` | Grid for the matched cell, followed by three shift flags. Three numbers alone give zero shifts. |
| `kpoints: auto` | Infer the sampling density from both slabs during `match`. Only for a workflow. |
| `kpoints: gamma` | Use the Γ-only routines of `pw.x`. |

### Automatic grid

For each slab, supply `interface.slabs[].kpoints` or use the `K_POINTS` card from its `.pwi` or the weighted k-point list in its `.pwo`. Explicit slab grids take precedence. Some outputs omit the list unless `verbosity` was high.

For each in-plane direction of each slab divide the number of grid divisions by the length of its reciprocal vector. Take the largest ratio across both slabs. Multiply it by each in-plane reciprocal-vector length of the **strained interface cell**. Round up, allowing 0.01 of a division for numerical noise. The generated grid has one division along z and zero shifts.

Read the source grids and generated grid in `match/match.output`. Only `auto` produces this report. A shifted slab and an unshifted interface can sample different sets of points at the same nominal density.

!!! warning "Two ways to lose the intended sampling"
    The bundled Ni input has no `K_POINTS` card. Retain `kdens: 3` or supply the grids of both slabs. With an output shifted on only one in-plane axis, more than one grid may reproduce the weighted list. The reader can infer too few divisions. Set the known grid explicitly on that slab.

## Namelists and units

`qe.version` specifies the expected `pw.x` version. `7.2` covers 7.2.x, while a patch number restricts the match. The reader targets 7.1.x through 7.3.x. Verify outputs of other releases independently.

`qe.control`, `qe.system`, `qe.electrons` and `qe.ions` hold the corresponding [pw.x namelist keys](https://www.quantum-espresso.org/Doc/INPUT_PW.html). Omitted engine settings use QE defaults. Energies and cutoffs here use Ry and the force threshold uses Ry/bohr. `qe.ions` applies to relaxations only.

- XInterface sets `ibrav=0`, atom and species counts, positions and cell vectors in Å. `qe.cell` is ignored.
- For workflows, leave `calculation`, `prefix`, `outdir`, `title`, `restart_mode` and `max_seconds` to the workflow. Keep scratch paths specific to a calculation.
- Generic namelist keys can pass through without scientific validation. The writer emits no `HUBBARD` card.
- For `charge`, check [density output requirements](qe_charge.md) before submission.
