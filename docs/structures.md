# Slabs and constraints

Supply two slab structures ready for matching. XInterface uses their cells and positions directly. Prepare and converge each free surface before building the interface.

## Identify the slabs

Each entry of `interface.slabs` describes one slab. The same file can appear twice.

| Key | Meaning |
| --- | --- |
| `file` | Path to the structure, relative to `config.yaml` or absolute |
| `id` | Start with a letter or digit. Letters, digits, hyphens and dots are allowed. The two IDs in file order form `mid`, the system name `<id1>_<id2>`. |
| `miller` | Three integers such as `[1, 1, 1]`. For a stored pymatgen slab, these must agree with `miller_index`. |
| `bulk_modulus` | With `set_bm: true`, a number in GPa or the path to an XBulk results file containing `B0 = … GPa`. The file is read at every load. Keep it unchanged and available. |
| `name` and `formula` | Optional. Provide both for both slabs to override inferred names and distinguish structures with the same composition. |
| `kpoints` | Optional explicit slab grid for [automatic interface sampling](qe.md#automatic-grid). |

**Top and bottom** follow alphabetical order of formula and Miller indices. The first in that ordering goes on top. Ties put slab 1 on top. Read `match.output` before assigning different layer counts or interpreting shifts.

## Check the files

- Use `.pwi`, `.pwo`, `.extxyz`, CIF, POSCAR/CONTCAR or pymatgen JSON with a cell. Plain XYZ lacks a cell.
- For a `.pwo` file, the last run must be complete with converged SCF and, for a relaxation, converged geometry. A previous successful run cannot rescue a truncated last one.
- Use chemical symbols for species in an interface. Separate labels such as `Fe1` and `Fe2` are supported for single inputs only.
- The cell vector **c** must be perpendicular to **a** and **b**. A left-handed cell triggers an exchange of **a** and **b**. Check the resulting orientation. The matched interface has 15 Å of vacuum.

## Which atoms move?

In a workflow each calculation type sets its own constraints. Flags in the slab file describe the source structure.

| Calculation | Motion |
| --- | --- |
| `pes` and `adhesion/interface_max` | Along z, with H free in all directions |
| `adhesion/interface_min` and the two isolated adhesion slabs | All Cartesian directions |
| `pes_scf`, `ppes`, `charge` | Fixed positions in each calculation |

## Single structures

For [one generated input](how-to.md#generate-one-qe-input), `structure.format` defaults to `auto` and `frame` starts at 0. Plain XYZ needs cell vectors in Å under `structure.cell` with `source: config`. Use three row vectors. Atom order and labels are preserved.

Under `structure.constraints` an explicit override takes precedence over file flags and then `default_if_pos`. Atom numbers start at **1**. A 1 permits motion along that Cartesian direction. Use overrides for POSCAR flags that cannot be represented in Cartesian axes.

```yaml
constraints:
  read_from_file: true
  default_if_pos: [1, 1, 1]
  overrides:
    - atoms: [1, 2]
      if_pos: [0, 0, 0]
```
