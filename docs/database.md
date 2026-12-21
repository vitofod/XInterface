# Database of a run

Every run keeps a copy of its results in one file per interface,
`database/<interface>.json`: the structures, the energies, the data of every
calculation, the results of the analyses. The folder is apart from the rest of
the run. Copy it to your computer and open it in the browser:

```bash
rsync -a <cluster>:<path-of-the-run>/database/ Ni_Ni/database/
xinterface view Ni_Ni        # then open http://localhost:5000
```

The file is a JSON database of [ASE](https://ase-lib.org/ase/db/db.html):
`ase db` and `ase.db.connect` read it too. It is enough by itself: the outputs
of `pw.x` can be deleted once the calculations are over, and the results, the
structures and the chain of the calculations that gave them are still there.

## When it is written

```
<run>/
├── database/<interface>.json    the database
├── systems/, jobs/, ...         the calculations (execution.md)
```

- **By the workflow.** The orchestrator updates the database at the end of
  every pass, and so do `xinterface submit` and `xinterface analyse`. It holds
  what the run has done so far: copy it again to see the progress. An error
  in the update is a warning in `orchestrator.log` (`… database not updated`)
  and stops nothing.
- **By hand**, with `xinterface database` in the folder of the run: for a run
  made before the databases, also one with a `config.toml`. The command is
  refused while the orchestrator, or another command that changes the run, is
  at work: they write the database themselves.

The database is a copy. No step reads it: the calculations are reused, and
the analyses made, from the files in `systems/`. It can be deleted and
written again as long as those files exist.

## Results that are not shown

`system.json` keeps the results of a step until the step is analysed again.
After a `prepare pes --replace`, for instance, it still has the PES of the
calculations replaced, and the adhesion and the shear strength that came from
it. The workflow does not use them, and the database leaves them out. The
pages say which ones, and why:

```text
pes: results not shown: pes/bridge_1-hollow_1 and 3 more: replaced by another calculation
adhesion (regular): results not shown: computed from the results of pes, which are superseded
```

The results of an analysis are left out when:

- one of its calculations was replaced, was run again with other results, or
  can no longer be used;
- the step has other calculations now, e.g. after a change of
  `interface.ppes.shifts` and a new `prepare ppes`;
- an entry that it read is another now: the structures of `match`, the PES, the
  relaxed interfaces, the grid of `kpoints: auto`;
- it was computed from results that are left out.

A text file `.output` written by another analysis than the one saved is left out
too. The results come back when the steps are done again. Nothing is deleted
in `systems/`, and a change of `config.yaml` alone hides nothing: the results
are still those of the calculations that the run has.

**ΔE** (`delta_e`) compares only the calculations that the step has now, with
the same energy model; in `ppes`, those of the same site. If the energy models
are different, no ΔE is given, with a warning.

A database written by an earlier version has no such warnings: write it again
with `xinterface database`.

## The pages

`xinterface view [PATH …] [--port 5000]` shows the databases at
`http://localhost:<port>` until Ctrl+C. `PATH` is a folder `database`, one of its
files or the folder of a run; without it, the current run is shown. Several
paths are shown together, to compare interfaces:

```bash
xinterface view Ni_Ni Fe_Ni Fe_Fe
```

| Page | What it shows |
|---|---|
| **Interfaces** | with more than one database: the interfaces side by side, with their main results |
| **Results** | the main results; the maps of the potential energy surfaces, with the calculated points and the minimum energy paths; the table of the lateral shifts; the shear strength; the adhesion; the perpendicular PES; the charge displacement |
| **Structures** | the table of all the structures, with their energies. It takes the queries of ASE (`step=pes,delta_e<0.5`, `status!=completed`, `Fe`) and adds or removes columns |
| **Calculations** | the steps of the workflow, each with its state, its parameters and its calculations; each calculation names the one it starts from |
| **Files** | `config.yaml` and the text files of the analyses |
| one structure | the structure in three dimensions, the steps of its relaxation, its data, its attempts, its input; `xyz`, `cif` and `json` to download |

- **The figures are interactive.** Point at a curve or at the map to read the
  values; drag to enlarge, double click to go back. A click on a point of the
  PES opens its calculation, a click on a point of a relaxation shows that
  step in the structure. The camera saves the figure as PNG.
- **The structure** turns with the mouse. *Cells* repeats it along a and b,
  *Colour by: slab* tells the two slabs apart. Point at an atom for its
  position, the axes along which it is fixed and its magnetic moment; click
  two atoms for their distance.
- **A network connection is needed** by the figures and the structures: the
  browser loads plotly.js and 3Dmol.js from `cdn.jsdelivr.net`, as the pages of
  ASE do with Bootstrap. Nothing has to be installed, and no data leaves your
  computer. Without a connection the tables work.
- **Only your computer** can open the address.
- The pages follow the file: copy the database again and reload the page.

**Without copying anything**, run `xinterface view` on the login node and
forward the port to your computer:

```bash
ssh -L 5000:localhost:5000 <user>@<login-node>
cd <path-of-the-run> && xinterface view      # then open http://localhost:5000 on your computer
```

If the port is taken, by another user for instance, choose another one
(`--port 5017`, and the same number in `ssh -L`).

**The map of the PES** is interpolated again by the page from the energies of
`plotpes`, on fewer centres than in the step, to be drawn in about a second. On
the interfaces tried it differs from the map of the step by at most
1.2·10⁻³ J/m², on surfaces 1 to 2.5 J/m² high. The figures and the results of
the steps are not affected: they are those in `systems/`.

## With ASE

```console
$ ase db database/Ni111_Ni111.json step=pes -c calc_id,shift_x,shift_y,energy,delta_e,distance
calc_id              |shift_x|shift_y|    energy|delta_e|distance
pes/ontop_1-ontop_1  |  0.000|  0.000|-43782.926|  1.159|   2.345
pes/ontop_1-bridge_1 |  5.613|  3.241|-43784.179|  0.228|   2.093
pes/ontop_1-hollow_1 |  6.237|  3.601|-43784.486|  0.000|   2.049
pes/bridge_1-hollow_1|  3.119|  0.360|-43783.535|  0.706|   2.223
```

- `ase db FILE` lists the rows, `ase db FILE calc_id=adhesion/interface_min -l`
  shows one in full, `--csv` writes the columns chosen with `-c` as a table
  for a spreadsheet. Quote a query that holds `<` or `>`.
- `ase db FILE -w` opens the pages of ASE, without those of Xinterface. Its
  structures in three dimensions need JSmol, installed by hand as its warning
  says, and its server can be reached from the network: use it on your own
  computer, not on a login node.

In Python:

```python
from ase.db import connect

db = connect('database/Ni111_Ni111.json')
row = db.get(calc_id='adhesion/interface_min')
row.energy, row.adhesion_energy, row.distance    # eV, J/m^2, angstrom
atoms = row.toatoms()                            # tag 1: bottom slab; tag 2: top slab
steps = row.data['ionic_steps']                  # attempt, energy, fmax, positions of each step
record = row.data['record']                      # engine, energy model, attempts
for row in db.select(step='pes', sort='delta_e'):
    print(row.label, row.shift_x, row.shift_y, row.delta_e)
entries = db.metadata['xinterface']['document']  # the entries of system.json
```

## What it holds

**One row for each structure**: `match/bot_slab`, `match/top_slab` and
`match/interface`, made by the matching, and one for each calculation, named
after it (`pes/ontop_1-hollow_1`, `adhesion/interface_min`). The structure is
the final one; until the calculation has results, the one prepared. The energy
is there only for a completed calculation.

| Key | Unit | Meaning |
|---|---|---|
| `calc_id`, `system`, `step`, `label` | | calculation (`<step>/<label>`), interface, step, label |
| `part` | | what the cell holds: `interface`, `bottom slab` or `top slab` |
| `calc_type` | | type of calculation, e.g. `interface_z_relax` ([interface.md](interface.md)) |
| `program` | | program with its version, e.g. `pw.x 7.2`; for an MLIP its type and the version of its package, e.g. `MACE 0.3.17` |
| `model` | | for an MLIP, name of the file of the model |
| `status` | | `completed`, `crashed`, `not_converged`, …; `not_started` before the first run |
| `attempts` | | number of times that the calculation was run |
| `energy` | eV | total energy |
| `shift_x`, `shift_y`, `shift_z` | Å | shift of the top slab: lateral in `pes` and `pes_scf`, along z in `ppes` |
| `delta_e` | J/m² | in `pes`, `pes_scf` and `ppes`, energy above the lowest one of the step; in `ppes`, of the site (*Results that are not shown*) |
| `adhesion_energy` | J/m² | of the two interfaces of `adhesion` |
| `distance` | Å | distance between the slabs along z |
| `total_magnetization`, `absolute_magnetization` | µB | of the cell |
| `starts_from` | | row that gives the structure, or the site, of this one |

**The data of a row** (`row.data`) are what is needed to follow, and to repeat,
its calculation:

| `data` | Content |
|---|---|
| `results_digest`, `problem` | digest of all its results, and why they cannot be used, if so |
| `record` | the record of the calculation ([store.md](store.md)), without structures and forces: engine, energy model, fingerprint, each attempt with its job, host, times, states and parameters changed |
| `files` | the text of its inputs (`input.pwi`, `input.ppi`) and, for an MLIP, of the log of its relaxation |
| `initial_positions` | positions before the calculation, in Å |
| `ionic_steps` | every ionic step of every attempt: energy, largest force, positions. With an MLIP only the first and the last structure are kept, and the energies come from the log |

**The results of the analyses** are in `db.metadata['xinterface']`: `document`
(the entries of `system.json`), `provenance` (parameters and calculations
behind each entry), `steps` (state of each step), `outputs` (the text files of
the analyses), `config` (the text of `config.yaml`) and `warnings` (the results
left out, with the reasons).

Not there: the forces on each atom, the k-points and the bands, the charge
densities and the cube files.

## Saving disk space

| File of a calculation | Can it be deleted? |
|---|---|
| `output.pwo`, `output.ppo`, `trajectory.extxyz`, `attempts/` | yes, once the calculation is completed and the database written: the run stays valid, and the next passes compute nothing again |
| `OUT/` | yes, once the calculation is completed |
| `density.filplot` (step `charge`, large) | only once the run is over for good: without it the next pass stops `charge` with an error |
| `record.json`, `input.pwi`, `structure_in.extxyz`, `system.json` | no, if the run is to be continued or analysed again |
| the whole folder `systems/` | only to archive: the database shows everything above, but the run cannot be continued |

The database keeps the rows of the calculations whose folder was deleted, as
long as `orchestrator.json` lists them. Before you delete anything, look at the
database: once the files are gone it cannot be made again.

The size is about 0.5 MB for an interface of 30 atoms with 30 calculations, and
4 MB for one of 200 atoms with some hundreds of ionic steps.

## Before sharing it

The file holds the text of `config.yaml`, the two jobscripts included, and the
record of the jobs: paths, account, names of the nodes, job ids, and the login
name of who wrote it (a field of every row of ASE). Look at it before you
publish it.
