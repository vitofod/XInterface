# Configuration files

Put **`config.yaml`** in the run directory. Begin with the [annotated interface template](https://github.com/vitofod/XInterface/blob/97530676d1a51cf08f7618a2bad09555f87aa6f8/examples/interface.yaml) or the [complete Ni example](https://github.com/vitofod/XInterface/blob/97530676d1a51cf08f7618a2bad09555f87aa6f8/examples/ni_ni/config.yaml). Use `xinterface check` after each edit.

## Choose a file layout

| Root key | Purpose | Also supply |
| --- | --- | --- |
| `interface` | A workflow for two slabs | [Slab files](structures.md), one engine and [`cluster`](execution.md) for submission |
| `structure` | A single `pw.x` input with `xinterface gen` | [QE settings](qe.md) and optional `generation` settings |

For a workflow, use `interface.steps` to request the work and `cluster.steps` to assign resources. The following **fragment** selects the two stages needed for a relaxed potential energy surface. Keep the remaining sections of the example.

```yaml
interface:
  steps: [match, pes]
  engine: qe
  set_bm: true
  slabs:
    - file: Ni_111_2x2.pwi
      id: Ni111
      miller: [1, 1, 1]
      bulk_modulus: 173.8
    - file: Ni_111_2x2.pwi
      id: Ni111
      miller: [1, 1, 1]
      bulk_modulus: 173.8
  inter_params:
    interface_distance: 2.2
```

`engine` defaults to `qe`. For `mlip-torchsim`, supply [`mlip` settings](mlip_torchsim.md) and omit `charge`. Pick one engine for the entire run. See [step dependencies](interface.md) before shortening the list.

## Match the cells

Set the following under `interface.inter_params`. Inspect the **used** values in `match/match.output` before committing resources. After an unsuccessful search, the matcher enlarges the area, length and area-ratio tolerances on successive attempts. The angle tolerance stays fixed.

| Key | Default | Meaning |
| --- | --- | --- |
| `max_area` | 160.0 | Starting upper limit on the cell area in Å² |
| `interface_distance` | 2.0 | Initial separation in Å |
| `max_length_tol` | 0.02 | Relative lattice-vector length tolerance |
| `max_area_ratio_tol` | 0.05 | Relative area-ratio tolerance |
| `max_angle_tol` | 0.4 | Relative angle tolerance in the supercell search, then an absolute tolerance in degrees when mapping the slabs |
| `best_match` | `area` | Choose the smallest matching area |
| `strain_weight_1`, `strain_weight_2` | 1, 1 | Slab weights in input order when `interface.set_bm: false` |

With `set_bm: true` (default), the [bulk moduli](structures.md#identify-the-slabs) supply the weights.

## Select the analyses

These are keys inside `interface`. Omitted values take the defaults below. Keep the default reference state unless you have a reason to change it.

| Section | Key and default | Effect |
| --- | --- | --- |
| `pes_scf` | `short: false` | Use full slabs. For reduced slabs set `short: true`. Optional `layers: [bottom, top]` counts layers nearest the interface, normally 3 for (111) and 2 otherwise. |
| `adhesion` | `pes: pes`, `type: regular` | Choose extrema from `pes` or `pes_scf`. Only a reduced `pes_scf` allows `type: short`. |
| `ppes` | `site: min_site`, `fit: none` | Use `min_site` or `max_site`. Select `uber` for a fit to the nonnegative shifts. |
| `ppes` | `shifts` | Sixteen shifts in Å from −0.75 to 3.00 at 0.25 intervals. Keep zero for the [energy reference](qe_results.md#perpendicular-scan). |
| `charge` | `site: min_site`, `operations: ["-", "-"]` | Choose either site. Apply the two signs to the bottom and top slab densities, in that order. [QE only](qe_charge.md). |
| `shear` | `seed: 0`, `delta: 0.01` | Random seed for the initial string and finite-difference step in Å for the final derivative |

The string iteration has its own settings under `interface.shear.mep`. Its `delta` applies inside the iteration.

```yaml
npts: 101              # Points along each string, at least 6
extent: [1.5, 1.5]     # Half-extent in cell lengths along x and y
h: 0.01                # Integration step
nstepmax: 99999
tol: 1.0e-8            # Mean displacement stopping criterion
delta: 1.0e-4          # Internal finite-difference step in Å
```

## YAML conventions

- Relative paths start at the settings file. Keep slab files inside the run folder for a portable dry run.
- Use spaces for indentation, a space after each key's colon, a decimal point and `true` or `false`. Duplicate keys are errors.
- Write the two jobscripts as [literal blocks](execution.md). Leave shell commands out of scheduler directives.
- A successful `check` can still list placeholders. Read the summary, including unused sections and values inferred from files.

## From TOML to YAML

Create a fresh run from the YAML template. Renaming a TOML file cannot convert it. Finish earlier runs as described in [Download](download.md#existing-projects).

| Former setting | YAML equivalent |
| --- | --- |
| `[namelists.CONTROL]`, `SYSTEM`, `ELECTRONS`, `IONS` | `qe.control`, `qe.system`, `qe.electrons`, `qe.ions` |
| `pseudo_dir` inside `CONTROL` | Top-level `pseudo_dir` |
| `[[atomic_species]]` | `pseudos`, optional `masses` and `starting_magnetization` keyed by label |
| `[k_points]` | [`kpoints`](qe.md#k-points) |
| `[[interface.slabs]]` | List under `interface.slabs` |
| `[execution]`, `[execution.<step>]` | `cluster`, `cluster.steps.<step>` |
| Jobscript paths under `execution` and `execution.analysis` | Text under `cluster.calculations` and `cluster.analysis`. Move shared analysis submission options into the analysis script. |
