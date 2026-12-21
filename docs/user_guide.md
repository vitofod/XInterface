# User guide (provisional)

This guide takes you from a fresh clone to a complete run of the interface
workflow on a cluster: install, prepare a run folder, fill in the settings with
the jobscripts, start the steps, follow them, look at the results in the
browser. It is short on purpose: the reference documents in this folder
(`cli.md`, `configuration.md`, `execution.md`, `interface.md`, `structures.md`,
`database.md`) hold the details and are linked where they matter. Their paragraphs that start with `To remove:` are
notes for the developers: skip them.

The software is pre-alpha. It is written for people who already run Quantum
ESPRESSO (QE) and a batch scheduler. The examples assume Slurm. For a first
run, [tutorial.md](tutorial.md) follows one system, Ni(111) on Ni(111), from
the slabs to the figures, in the order of this guide.

Conventions: `<name>` is something you fill in; `$RUN` is the folder of a run.
Words such as *label*, *entry*, *group* and *worker* are explained in the
glossary (Appendix B).

## Contents

1. [What the workflow does](#1-what-the-workflow-does)
2. [Requirements and installation](#2-requirements-and-installation)
3. [Quick tour](#3-quick-tour)
4. [The run folder](#4-the-run-folder)
5. [The settings file `config.yaml`](#5-the-settings-file-configyaml)
6. [The two jobscripts](#6-the-two-jobscripts)
7. [Commands](#7-commands)
8. [Running the complete cycle](#8-running-the-complete-cycle)
9. [Results](#9-results)
10. [When something goes wrong](#10-when-something-goes-wrong)
11. [What to send back](#11-what-to-send-back)
12. [Appendices](#12-appendices)

## 1. What the workflow does

You give two slabs. The workflow strains them to a common cell, stacks them
into an interface, and computes with pw.x how the energy of the interface
depends on the lateral position of one slab on the other and on the distance
between them. Nine steps, each run only if listed in `steps` of `config.yaml`:

```mermaid
flowchart LR
    match --> pes --> plotpes --> shear
    match --> pes_scf --> plotpes_scf
    pes --> adhesion
    pes_scf -.-> adhesion
    adhesion --> ppes
    adhesion --> charge
```

`adhesion` waits for the PES chosen in `interface.adhesion` (`pes` or
`pes_scf`, dotted line). A step starts when the steps it needs are done; among
steps that are ready at the same time they run together.

| Step | What it gives | Runs as | Calculations |
|---|---|---|---|
| `match` | the interface cell of the two slabs and the lateral positions to compute | analysis job | none |
| `pes` | potential energy surface (PES) of the interface, atoms relaxed along z | pw.x jobs | one `relax` per lateral position |
| `pes_scf` | the same surface, static | pw.x jobs | one `scf` per lateral position |
| `plotpes`, `plotpes_scf` | interpolation of `pes` or `pes_scf` over the whole cell, with its figure | analysis job | none |
| `shear` | shear strength, from minimum energy paths on the interpolated `pes` | analysis job | none |
| `adhesion` | adhesion energy at the site of lowest and of highest energy | pw.x jobs | 4 `relax` |
| `ppes` | energy against the distance of the slabs at one site, optional UBER fit | pw.x jobs | one `scf` per shift (16 by default) |
| `charge` | charge displacement at one site, with a cube file | pw.x and pp.x jobs | 3 `scf` |

Three kinds of process take part:

- the **orchestrator**, started by `xinterface start`: a light process on the
  login node that decides what is ready, writes inputs, submits jobs, follows
  them, relaunches the ones that crashed, and analyses the results. It runs no
  calculation;
- **calculation jobs**: pw.x (and pp.x for `charge`) in jobs of the scheduler,
  with a few workers that take the calculations of a step one at a time;
- **analysis jobs**: `match`, `plotpes`, `plotpes_scf` and `shear` run no pw.x but
  need CPU time and memory that a login node does not give, so each one runs
  in a single job of its own on a compute node.

The number of calculations of `pes` and `pes_scf` is the number of lateral
positions that `match` finds; it is known only after `match`. Details of
every step: [interface.md](interface.md).

## 2. Requirements and installation

You need:

- Linux, **Python 3.12**, and `git`;
- on the machine that runs the calculations: QE with `pw.x` (and `pp.x` for
  `charge`), reachable from a jobscript (a module, or a path);
- the pseudopotentials (UPF files) of your species, in one folder;
- a batch scheduler (the examples are for Slurm) with an account and a
  partition, and a parallel filesystem for the runs;
- the two slab files (section 4).

The repository is public:

```bash
git clone https://github.com/vitofod/TriboWorkFlow.git xinterface
cd xinterface
```

If the cluster cannot reach GitHub, clone on your computer and copy the folder
with `rsync -a`.

### Route A: the locked environment (preferred)

`envs/dev/requirements.lock` fixes the version of every package; the script
builds a virtual environment from it and installs the package in editable
mode (the `xinterface` command appears in the environment). It needs
[uv](https://docs.astral.sh/uv/) and a Python 3.12 interpreter:

```bash
python3 -m venv ~/uv-env && ~/uv-env/bin/pip install uv    # any Python 3 will do; uv 0.12.23 was used
export UV=~/uv-env/bin/uv
PYTHON=$(python3.12 -c 'import sys; print(sys.executable)') VENV=$HOME/venvs/xinterface \
    bash envs/dev/create_env.sh
source $HOME/venvs/xinterface/bin/activate
xinterface -v          # xinterface-0.1.0.dev0
```

If there is no Python 3.12 on the machine, `$UV python install 3.12` downloads
one (it needs internet access) and `PYTHON=$($UV python find 3.12)` points the
script to it. The lock was
built and tried on Linux x86_64 only: on another architecture some packages
may have no wheel for it, and the script stops. Use route B then, and tell
us (section 11).

### Route B: plain pip

```bash
python3.12 -m venv $HOME/venvs/xinterface
source $HOME/venvs/xinterface/bin/activate
pip install -e .
xinterface -v
```

`pyproject.toml` pins only what must be pinned (`numpy<2`, `scipy<1.14`,
`pymatgen==2024.6.10`, `ase==3.26.0`); everything else comes in the latest
compatible version, which can differ from the locked one.

### Afterwards

- **Activate the environment inside the jobscripts** (section 6): the jobs run
  `xinterface` code. The environment must be on a filesystem that the
  compute nodes see; if its Python comes from a module, load the same module
  in the jobscripts before the `source …/activate` line.
- In every new shell where you run `xinterface`, activate the environment
  first (`source $HOME/venvs/xinterface/bin/activate`).
- Keep the runs on the parallel filesystem of the jobs, not in your home.
- The test suite is not needed to use the software (about 40 minutes in full:
  `pip install -e ".[dev]"` and `python -m pytest`).

### QE versions

The workflow is written for QE 7.1, 7.2 and 7.3, and its reading of `pw.x`
output was checked on real outputs of 7.1 and 7.2. Another version is
accepted with a warning («results are not guaranteed and may hold errors:
check them»); it may work, but nobody has verified that the lines of its
output are read correctly. Section 5.10 says what to write in `qe.version`, and
section 8 suggests a small first run to find out.

## 3. Quick tour

The whole cycle in a dozen commands. Each step is explained in the sections
that follow.

```bash
# 1. a run folder on the parallel filesystem, with the example settings and your slabs
mkdir -p <parallel-fs>/runs/Fe3C-Ni && cd <parallel-fs>/runs/Fe3C-Ni
cp <clone>/examples/fe3c_ni/config.yaml .
cp <slab-1-file> <slab-2-file> .

# 2. edit config.yaml: slabs, species, paths, resources, the two jobscripts
#    (sections 5 and 6); the example holds the values of another system and machine

# 3. validate: reads everything, lists what is still to fill in
xinterface check

# 4. a limited rehearsal of the first pass: nothing is submitted
xinterface start --dry-run

# 5. start the orchestrator in the background on the login node
#    (for a first run, limit `steps` first: section 8)
xinterface start

# 6. follow it, from any terminal (in the run folder, or with -r <run folder>)
xinterface status
tail -f orchestrator.log

# 7. look at the results in the browser, also while the run goes on: on your computer
rsync -a <cluster>:<run folder>/database/ Fe3C-Ni/database/
xinterface view Fe3C-Ni          # then open http://localhost:5000
```

Everything the program writes stays inside the run folder; results are in
`systems/<system>/` and, in one file for the browser, in `database/` (section 9).

## 4. The run folder

A run is one folder with `config.yaml` in it: every command works on the
current folder, or on the one given with `-r DIR`. One run is one interface.
It holds:

```
$RUN/
├── config.yaml        your settings, with the two jobscripts
├── <slab 1 file>      the two slabs, wherever config.yaml says
├── <slab 2 file>
└── ...                everything else is written by the program: systems/ (calculations
                       and results), database/ (the results for the browser), jobs/, logs
```

Relative paths in `config.yaml` (slabs, `pseudo_dir`) hold from this folder.

### The two slabs

`interface.slabs` names the two slab files. The workflow uses them as
they are: it does not relax them. What it requires of them:

- **Format.** One of: `pwo` (a pw.x output), `pwi` (a pw.x input),
  `extxyz`, `cif`, `poscar`, `json` (pymatgen). The format comes from the
  file name (`.pwo`, `.pwi`, `.extxyz`, `.cif`, `.vasp`, `.poscar`, names
  starting with `POSCAR` or `CONTCAR`, `.json`). A plain `xyz` file has no
  cell and cannot be used. Details: [structures.md](structures.md).
- **A `pwo` file** gives the structure of the last run in it, only if that run
  finished with converged SCF and, for a relaxation, converged geometry; a
  relaxed slab from an earlier calculation is the typical case.
- **Cell.** `c` perpendicular to `a` and `b`; otherwise the file is refused. A
  left-handed cell is accepted, with `a` and `b` exchanged (and a warning from
  `analyse match`). `match` sets 15 Å of vacuum around the interface.
- **Labels** must be the chemical symbols: labels such as `Fe1` and `Fe2` are
  refused in this workflow.
- **Constraints.** The constraints of the slab files are kept only as
  provenance; the workflow sets those of each calculation
  ([structures.md](structures.md), *Constraints applied*). In the `pes`
  calculations and in the interface at the highest site of `adhesion` the
  atoms move only along z (hydrogen in every direction); in the three other
  `adhesion` calculations they all move; `pes_scf`, `ppes` and `charge` are
  `scf`.
- **Magnetization.** The slab files give no `starting_magnetization`: you give it
  per species in `starting_magnetization`.

With `pwi` or `pwo` slabs the masses are those of the file, a species can take
the name of its UPF file from it (`auto`, 5.8), and `kpoints: auto` the k points
of the slabs (5.9).

The slabs of `examples/fe3c_ni/config.yaml` (`Fe3C_2x2_010_2lyr.pwo` and
`Ni_111_2x2.pwo`) are **not in the repository**: ask the author for them, or
change `file`, `id` and `miller` of the two entries to point to your own. The
system of the example is `Fe3C010_Ni111`.

### Pseudopotentials

Put the UPF files in one folder of the machine that runs pw.x, and write it in
`pseudo_dir` (5.8).

## 5. The settings file `config.yaml`

One YAML file holds the whole run: the workflow, the pw.x inputs, the jobs and
their jobscripts. The example with all the sections is
[`examples/fe3c_ni/config.yaml`](../examples/fe3c_ni/config.yaml); the comments
of [`examples/interface.yaml`](../examples/interface.yaml) explain every key,
and [configuration.md](configuration.md) is the reference. This section tells
what each part is for and which values you can choose. Rules that hold
everywhere:

- YAML reads the structure from the indentation: the keys of a section are
  indented, by the same number of spaces (never tabs). `{a: 1, b: 2}` on one
  line and two indented lines are the same thing. A blank goes after every
  colon: `{Fe:0.5}` is an error. A text that holds `: ` or ` #` goes in quotes.
- The namelists are written to pw.x as given; keys left out take the pw.x
  defaults, and pw.x judges the values.
- In every other section a misspelt or unknown key is an error that lists the
  keys allowed. Errors name the file and the path of the field, such as
  `cluster.steps.pes.walltime`.
- `pseudo_dir`, `pseudos`, `starting_magnetization`, `kpoints` and `qe` are
  written as in XBulk and XSurf, which prepare the bulk and the slabs: the
  same lines serve in the three files.
- `xinterface check` reads and validates the file without writing anything.

### 5.1 `interface`

```yaml
interface:
  steps: [match, pes, pes_scf, plotpes, plotpes_scf, shear, adhesion, ppes, charge]
  engine: qe
  set_bm: true
  slabs:
    - {file: Fe3C_2x2_010_2lyr.pwo, id: Fe3C010, miller: [0, 1, 0], bulk_modulus: 220}
    - {file: Ni_111_2x2.pwo, id: Ni111, miller: [1, 1, 1], bulk_modulus: 173.8}
```

- `steps`: the steps to run, each at most once; the order decides only between
  steps that are ready together. Any subset is allowed. A step whose inputs
  are not valid yet is blocked with a message that says what is missing;
  nothing is computed in its place. Entries already valid from an earlier
  pass are reused even if their step is no longer listed, so a run can be
  extended later (`steps: [ppes]` after `adhesion` is done).
  Reasonable first run: `[match, pes_scf]`.
- `engine`: `qe` (pw.x) or `mlip-torchsim` (an MLIP in batches on one
  GPU, see 5.13), one engine for every step of the run. This guide follows
  `qe`.
- `set_bm`: with `true` the strain of each slab to the common cell is weighted
  by the bulk moduli of the two materials (then `bulk_modulus` is
  required for both); with `false` the weights come from `inter_params`
  (`strain_weight_1` and `strain_weight_2`, default 1 and 1).

`slabs` has two entries, one for each slab:

| Key | Notes |
|---|---|
| `file` | slab file, relative to the run folder |
| `id` | your name for the slab: letters, digits, `-` and `.`, no `_`. The system is `<id1>_<id2>` and its folder `systems/<id1>_<id2>` |
| `miller` | Miller indices of the surface, three integers |
| `bulk_modulus` | needed with `set_bm: true`: a number in GPa, or the results file of XBulk (`<prefix>_results.txt`), whose `B0` is read. That file must stay in its place until the run is over |
| `formula`, `name` | optional; both slabs together or neither. `name` tells homonyms apart (graphene and diamond carbon) |
| `kpoints` | with `kpoints: auto` only, for a slab file that does not give its k points (5.9) |

The slab that ends up on top is decided by `match`, not by the order of the
list: the one whose formula and Miller indices come first alphabetically
(with equal ones, slab 1).

### 5.2 `interface.inter_params`: the match

| Key | Default | Meaning |
|---|---|---|
| `max_area` | 160.0 | largest area of the interface cell, Å² |
| `interface_distance` | 2.0 | distance between the slabs in the PES calculations, Å |
| `max_angle_tol` | 0.4 | tolerance on the angles of the lattice match (0.4 is 40 %) |
| `max_length_tol` | 0.02 | tolerance on the lengths |
| `max_area_ratio_tol` | 0.05 | tolerance on the ratio of the two areas |
| `strain_weight_1`, `strain_weight_2` | 1, 1 | used only with `set_bm: false` |
| `best_match` | `area` | the only value |

If no match is found, `max_area`, `max_length_tol` and `max_area_ratio_tol` are
enlarged (×1.01, then ×1.02, and so on; `max_angle_tol` is not) up to a factor
of 1.5, after which the step stops with `Matching not converged`. The values
actually used are written in the entries, in the message of the step and in
`match/match.output`. A smaller `max_area` gives a smaller interface, with
fewer atoms in every calculation.

The workflow sets no limit on the strain of the slabs. `match/match.output`
gives, for each slab, its cell, the supercell matched to the other slab and
the strain of a, b, the angle between them and the area: read it before any
calculation (section 8, stage 1). With `max_angle_tol: 0.4` a match can
change the angle of a slab by several degrees (Fe3C(010) on Ni(111): −8.4°
and +10.7°, area of the Ni slab +8.2 %); a smaller `max_angle_tol`, another
`max_area` or other slabs give another match.

### 5.3 `interface.pes_scf`

```yaml
interface:
  pes_scf:
    short: false           # true: slabs reduced to the layers next to the interface
    # layers: [3, 4]       # with short: true, layers kept in the bottom and in the top slab
```

`pes` always uses the complete slabs. With `short: true` the static PES keeps
only `layers` layers of each slab (default: 3 for a (111) slab, 2 for the
others); bottom and top are those found by `match`. `layers` with
`short: false` is an error.

### 5.4 `interface.adhesion`

```yaml
interface:
  adhesion:
    pes: pes               # pes or pes_scf
    type: regular          # regular or short
```

One choice for the whole run; it decides at which sites the adhesion is
computed. Valid combinations:

| `pes` | `type` | Interface of the two sites |
|---|---|---|
| `pes` | `regular` | the relaxed structures at the minimum and at the maximum of `pes` |
| `pes_scf` | `regular` | the complete slabs stacked at the lowest and highest site of `pes_scf` |
| `pes_scf` | `short` | the reduced slabs of `pes_scf` at those sites; needs `short: true` in `interface.pes_scf` |

`pes: pes` with `type: short` is an error. To compute another variant,
make another run, or change the settings and `prepare adhesion --replace`
(section 10).

### 5.5 `interface.ppes`

```yaml
interface:
  ppes:
    site: min_site         # min_site or max_site
    shifts: [-0.75, -0.5, -0.25, 0.0, 0.25, 0.5, 1.0, 2.0, 3.0]    # Å; default: 16 values from -0.75 to 3
    fit: none              # none or uber
```

`min_site` and `max_site` are the sites of lowest and of highest energy of the
PES chosen in `interface.adhesion`. `ppes` moves the top slab rigidly along z
from the interface that `adhesion` relaxed (of the `type` chosen there), one
`scf` per shift; a negative shift brings the slabs closer. One site per run: to
compute the other, change `site` and run again, and the two results stay side
by side. `fit: uber` adds the universal binding energy fit (`g` in eV per cell,
`l` in Å, with their deviations); it uses the shifts that are zero or positive,
needs at least three, and four or more for finite deviations. Changing only
`fit` computes nothing again.

### 5.6 `interface.charge`

```yaml
interface:
  charge:
    site: min_site              # min_site or max_site
    # operations: ["-", "-"]    # interface minus bottom slab minus top slab
```

Three `scf` calculations in the same cell (the interface and its two slabs
with the atoms where they are in the interface), each followed by pp.x. It
needs `pp_command` in `cluster`. `operations` (`"+"` or `"-"`, exactly two, in
quotes) and, as for `ppes`, `site` are the only choices; changing `operations`
computes nothing again.

### 5.7 `interface.shear` and `interface.shear.mep`

The shear strength is found along three minimum energy paths of the
interpolated `pes`, one from each starting string: the best straight line,
the axis x, the axis y. The defaults are the recommended values and the step
tells which of yours differ. Any change computes the step again. The step
takes long even on a small interface: it needs time more than memory. If it
runs out of time it fails and is not resubmitted by itself (section 10), so
give it the time it needs in `cluster.steps.shear`.

| Section | Key | Default |
|---|---|---|
| `interface.shear` | `delta` (Å, step of the derivative along the paths) | 0.01 |
| | `seed` (0 to 4294967295; seed of the noise of the best straight line) | 0 |
| `interface.shear.mep` | `npts` (points of the string, ≥ 6) | 101 |
| | `extent` (of the starting string, in cell lengths, x and y) | `[1.5, 1.5]` |
| | `h` (time step), `nstepmax` (most steps), `tol` (mean displacement of the string that stops it) | 0.01, 99999, 1e-8 |
| | `delta` (Å, step of the derivative of the surface inside the method; not the `delta` above) | 1e-4 |

The step is written for an interface whose cell is a square with sides along x
and y; it warns when it is not.

### 5.8 The species: `pseudo_dir`, `pseudos`, `masses`, `starting_magnetization`

```yaml
pseudo_dir: /path/to/PSEUDO
pseudos:                              # label: UPF file
  Fe: Fe.pbe-sp-van_ak.UPF
  C: C.pbe-n-rrkjus_psl.1.0.0.UPF
  Ni: auto                            # the file that the slab file names
# masses: {Fe: 55.845}                # amu, optional
starting_magnetization: {Fe: 0.4, C: 0.001, Ni: 0.5}    # optional
```

- `pseudo_dir`: the folder of the UPF files on the machine that runs pw.x. A
  relative path starts at the run folder; `~` and variables such as `$WORK` are
  expanded.
- `pseudos`: one line per species, with the label of the slab files. Their
  order is the order of `ATOMIC_SPECIES`: it is never sorted, and gives the
  index of the per-species keys of pw.x. `auto` takes the name of the file from
  the slabs, when they are pw.x inputs or outputs. A pseudopotential is
  identified by its file name only: replacing the file under the same name goes
  unnoticed.
- `masses`: those not given are the ones of the slab files that are pw.x inputs
  or outputs, else the standard atomic weights.
- `starting_magnetization`: with `nspin: 2`. It is never read from the slab
  files.

`check` lists every value read from a file, with the file, and the UPF files
missing from `pseudo_dir` when the folder is on the machine where you run it.
An `auto` that no slab file answers, and two files that disagree, are errors.

### 5.9 `kpoints`

One choice for every calculation of the run:

| Form | Grid |
|---|---|
| `kpoints: {kdens: 3}` | from a density, in k points per 1/Å of each reciprocal vector |
| `kpoints: 6 6 1 0 0 0` | the one you write, on the cell of the interface: `nk1 nk2 nk3 sk1 sk2 sk3` |
| `kpoints: auto` | from the grids of the two slabs: the denser sampling of the two, on the cell of the interface |
| `kpoints: gamma` | the Γ point only |

- **`kdens`.** The grid is `round(|b_i| · kdens)` along each reciprocal vector
  `b_i`, where `|b_i|` includes the factor 2π (for an orthogonal cell,
  `2π/a_i`), centred on Γ, with **1 along z** for slabs and interfaces. For
  example, a cell of 5 Å × 5 Å with `kdens: 3` gives `4 4 1`
  (`2π/5 · 3 = 3.8`).
- **A grid** holds for the cell of the interface, which you know only after
  `match`: run that step alone first (section 8), read the cell in
  `match/match.output`, then write the grid.
- **`auto`** keeps for the interface the sampling that you chose for the slabs.
  A cell that becomes longer needs fewer divisions, in proportion: a slab of
  4 Å with `8 8 1` and one of 3 Å with `6 6 1`, matched on a cell of 12 Å, need
  8/3 = 2.67 and 6/4 = 1.5 divisions. The grid is the larger of the two,
  rounded up: `3 3 1`, so its density is not below that of either slab. The
  cell is the one of the interface, strained by the match. The grid never has a
  shift, even when those of the slabs have one. The grids of the slabs are read
  from their files when these are pw.x inputs or outputs; for the others write
  it in the slab, e.g. `kpoints: 8 8 1` in its entry of `interface.slabs`. `check`
  shows them, and `match` writes them in `match/match.output`, each with its
  file, with the grid that it computes for the interface.

  **Read those of an output.** It lists the points, not the grid: if the slab was
  computed with a shift along one side only (`2 4 1 1 0 0`), a grid with half of
  the density can be read. Write the grid in the slab in that case.

  The density of a slab is the higher of those along its two sides. If the sides
  are different and the divisions are the same, the short side gets more
  divisions than in the calculation of the slab: a slab of 9.0 Å × 13.5 Å with
  `3 3 1` gives `5 3 1` on that same cell. More k points cost more time: read
  the grid before you submit the calculations (below), and write one by hand if
  you want another.

None of them checks that the sampling is converged: that is your choice.
`kdens: 3` in the example is a value for a quick test, not a converged one.

To see the grid before submitting, finish `match` and run `xinterface prepare
pes_scf`: it works also when `pes_scf` is not in `steps`, writes the inputs and
submits nothing. Read the `K_POINTS` card of
`systems/<system>/pes_scf/<label>/input.pwi`, where `<label>` is the name of
the folder of a calculation (in the PES steps it is the lateral position, such
as `hollow_1-bridge_1`; `status --calcs` lists them). If you do not like the
grid, change `kpoints` and prepare again with `--replace`.

### 5.10 `qe`: the version and the namelists

```yaml
qe:
  version: 7.2
  control: {nstep: 150, tprnfor: false, disk_io: low, etot_conv_thr: 1.0e-4, forc_conv_thr: 1.0e-3}
  system:
    ecutwfc: 60.0
    ecutrho: 480.0
    occupations: smearing
    degauss: 0.01
    smearing: mv
    nspin: 2
  electrons: {electron_maxstep: 200, conv_thr: 1.0e-6, mixing_mode: local-TF, mixing_beta: 0.5}
```

**`version`** is required. Write it as `pw.x` prints it: `major.minor` (`7.2`
stands for every `7.2.x`) or `major.minor.patch` (that release only). Each
output is compared with it: if the version printed by pw.x or the label and
UPF file of a species differ, the results are kept but never reused or
combined, and an analysis that needs them stops.

Versions other than 7.1, 7.2, 7.3 are accepted with the warning of section 2:
write the version that your `pw.x` prints (the first line of every output,
`Program PWSCF v.<version> starts on …`), and check the first results by eye.
The `module load` of the jobscript must give that same `pw.x`.

**`control`, `system`, `electrons`, `ions`** hold pw.x keys, written as given in
the namelist of the same name. `&IONS` is written only for `relax`. Any pw.x key
can be used, including array elements such as `london_c6(1): 159.927`; keys are
not case sensitive.

What the program sets itself, so you must not:

| Key | Why |
|---|---|
| `calculation`, `prefix`, `outdir`, `title`, `restart_mode` (`control`) | set for every calculation: its own folder, `prefix` and `outdir` |
| `max_seconds` (`control`) | computed from the walltime of the step minus `max_seconds_margin`, so that pw.x stops in time to write its restart files |
| `pseudo_dir` (`control`), `starting_magnetization(i)` (`system`) | given outside `qe` (5.8) |
| `ibrav`, `celldm(i)`, `A`, `B`, `C`, `cosAB`, `cosAC`, `cosBC`, `nat`, `ntyp` (`system`) | `ibrav = 0`; the cell and the atoms come from the structure |

Notes:

- `nstep` (`control`, relaxations only) and `mixing_beta` (`electrons`) are the
  starting values of the automatic relaunches: a calculation that ends
  without convergence runs again at the next level of the remedies, up to
  level 3; then you decide. Level 1 is your input; level 2 lowers
  `mixing_beta` to at most 0.2 and raises `nstep` to at least 200; level 3 to
  at most 0.1 and at least 250. They are never changed the other way. `nstep`
  above 250 or `mixing_beta` below 0.1 gives a warning.
- Only `scf` and `relax` exist. Hubbard corrections are not implemented: no
  `HUBBARD` card is written, and the keys you add go to pw.x unchecked.
- **Dispersion correction.** None by default. For Grimme-D2:

  ```yaml
  qe:
    system:
      vdw_corr: grimme-d2
      # london_s6: 0.75
      # london_rcut: 200.0             # bohr
      # london_c6(1): 159.927          # Ry*bohr^6, first species of pseudos
      # london_rvdw(1): 3.014          # bohr
  ```

  `vdw_corr: grimme-d2` alone is enough: pw.x then uses its own coefficients.
  The values you give are written unchanged, in the units of pw.x; the numbers
  above are those of Ar, shown only for the syntax. Other `vdw_corr` values go
  to pw.x as written.
- **Spin.** `nspin: 2` with `starting_magnetization` per species, as in the
  example; for a non-magnetic system `nspin: 1` and no
  `starting_magnetization`.

### 5.11 `cluster`

```yaml
cluster:
  scheduler: slurm
  run_command: mpirun -np 4 --map-by socket:PE=8 --rank-by core pw.x -nk 2
  pp_command: mpirun -np 4 pp.x
  calculations: |                 # jobscript of the calculations: section 6
    #!/bin/bash
    ...
  analysis: |                     # jobscript of the analyses: section 6
    #!/bin/bash
    ...
  groups: 1
  polling_interval: 600
  max_seconds_margin: 300
  job_report_wait: 1200
  # max_jobs: 4
```

| Key | Meaning |
|---|---|
| `scheduler` | `slurm` (default), `pbs`, `torque`, `lsf`, `sge`, `htcondor` or `condor` |
| `run_command` | pw.x command **up to the input file**, run inside the job, with the launcher your site wants (`mpirun`, `srun`, …). This is the only place that launches pw.x. The program does not compare it with the resources of the jobscript |
| `pp_command` | pp.x command up to the input file; required by `charge` |
| `calculations`, `analysis` | the two jobscripts (section 6) |
| `groups` | jobs (workers) per group of every step that has none in its own section: the calculations of a group are spread over them; never more jobs than calculations. Despite its name it is a number of jobs: `groups: 8` submits 8 jobs, and never more than 8 jobs of the step are in the scheduler at once (the jobs of the relaunches wait for places). `check` prints it as `default groups`. `--groups M` on the command line overrides it for every step; when a step that runs calculations has no value anywhere, a command in a terminal asks, and elsewhere stops with an error |
| `polling_interval` | seconds between two checks of the jobs (default 1800); a finished job is noticed up to this much later |
| `max_seconds_margin` | seconds kept free at the end of the walltime (default 600); below the walltime of every step that runs calculations |
| `job_report_wait` | seconds a submitted job may stay unknown to the scheduler (default 3600) |
| `max_jobs` | most jobs of this run in the scheduler at once, for queues that limit the jobs of a user; the others are submitted later. Default: no limit |
| `max_walltime` | the longest walltime your scheduler allows, `HH:MM:SS` (default `24:00:00`). A calculation that stopped at its time limit runs again with the walltime of its step doubled (4 h, 8 h, 16 h), never above this; set it to the limit of your machine |

In the example, `--map-by socket:PE=8 --rank-by core` (Open MPI) gives each of
the four MPI tasks eight cores, as `--cpus-per-task=8`, and `-nk 2` splits the
tasks into two pools.

### 5.12 `cluster.steps.<step>`

One line for each step that submits jobs: `pes`, `pes_scf`, `adhesion`,
`ppes`, `charge` (calculations) and `match`, `plotpes`, `plotpes_scf`,
`shear` (analysis).

```yaml
cluster:
  steps:
    match: {walltime: 00:30:00}
    pes: {walltime: 24:00:00, groups: 8}
    plotpes: {walltime: 04:00:00}
    charge: {walltime: 00:30:00, groups: 1, submit_options: [--qos=<qos>]}
```

| Key | Meaning |
|---|---|
| `walltime` | `HH:MM:SS` of each job of the step (hours may pass 24), given to the submission (`sbatch --time`). Default `24:00:00`, with a warning. It also fixes `max_seconds` of pw.x |
| `groups` | jobs per group; only for the steps that run calculations (an error in `match`, `plotpes`, `plotpes_scf`, `shear`, which run in one job) |
| `submit_options` | options given as they are to the submission command, after the program's own, e.g. a QoS. They win over the `#SBATCH` lines that set the same thing, but cannot remove a line. `--time`, `-t` and `--time-min` are not allowed: the time limit is `walltime` |

Jobs are named `<step>_<job-name>`, where `<job-name>` is the `--job-name` of
the jobscript. Steps that are ready together run together, so their jobs add
up (in the example, `pes` and `pes_scf` ask for 8 and 4 whole nodes at once):
`max_jobs` in `cluster` limits the jobs in the scheduler. A queue with a
shorter limit than the walltime refuses the job:
write a walltime that fits and run `clear-refusal` (section 10).

The memory and the time of `plotpes` and `plotpes_scf` grow with the square of
the number of points of the PES, from a few MiB to tens of GiB for a large
interface ([interface.md](interface.md#cost)). The positions of the PES are in
`match/match.output` once the match is done: a Fe(110)/Ni(111) of 272 positions
took 7 minutes and 11 GiB; a Fe3C/Ni of 480 positions did not end in 30
minutes. Give such analyses hours, and memory in `cluster.analysis`.

### 5.13 `mlip`

Only with `engine: mlip-torchsim`: the model of every calculation of the
run, with `version` required. Then the sections of pw.x (`pseudo_dir`,
`pseudos`, `kpoints`, `qe`, …) and `pp_command` are not read (leave them out),
`run_command` is the Python of the environment of the MLIP, and `charge`
cannot run. Keys and rules: [configuration.md](configuration.md#mlip)
and *The engine* there; how the calculations run:
[mlip_torchsim.md](mlip_torchsim.md). With `qe` leave it out.

### Which sections each step needs

| Step | Its own sections | Also needs |
|---|---|---|
| `match` | `interface.slabs`, `interface.inter_params`, `cluster.steps.match` | the slab files; `kpoints` with `auto` |
| `pes` | `cluster.steps.pes` | `pseudos`, `kpoints`, `qe`, `cluster` |
| `pes_scf` | `interface.pes_scf`, `cluster.steps.pes_scf` | the same |
| `plotpes`, `plotpes_scf` | `cluster.steps.plotpes`, `cluster.steps.plotpes_scf` | `pes` or `pes_scf` done |
| `shear` | `interface.shear`, `cluster.steps.shear` | `pes` and `plotpes` done |
| `adhesion` | `interface.adhesion`, `cluster.steps.adhesion` | the PES it chooses; as `pes` |
| `ppes` | `interface.ppes`, `cluster.steps.ppes` | `adhesion` done; as `pes` |
| `charge` | `interface.charge`, `cluster.steps.charge`, `cluster.pp_command` | `adhesion` done; as `pes` |

## 6. The two jobscripts

`cluster.calculations` and `cluster.analysis` are the texts of two jobscripts,
written after the `|` with every line indented:

| Text | Jobs of | What runs |
|---|---|---|
| `calculations` | `pes`, `pes_scf`, `adhesion`, `ppes`, `charge` | pw.x, and pp.x for `charge` |
| `analysis` | `match`, `plotpes`, `plotpes_scf`, `shear` | Python only: one task, some cores, memory. Without this text the analyses use `calculations` |

For each group of jobs the program **writes** the text in
`jobs/<group>/jobscript.sh`, **adds a last line** that starts the worker (or
the analysis), and submits that file with
`sbatch --time=<walltime> --job-name=<step>_<name> …`. So a text has:

- the resources (`#SBATCH` lines: nodes, tasks, CPUs, GPUs, account, partition),
- the environment (`module load …`, `export …`),
- the activation of the virtual environment of the package,

and must **not** have:

- a line that runs pw.x, pp.x or the worker. The worker launches pw.x inside the
  job, with the `run_command` of `cluster` (5.11). This is the difference from
  the `cluster` of XBulk and XSurf, where that line is yours;
- a time limit: the walltime of the step replaces `--time`, and `check` warns of
  one left there.

Line by line, for `calculations` of the example:

| Line | Meaning |
|---|---|
| `#!/bin/bash` | required, on the first line |
| `--job-name=Fe3C-Ni` | base name of the jobs: the step is put before it, `pes_Fe3C-Ni` |
| `--nodes=1`, `--ntasks-per-node=4`, `--cpus-per-task=8` | one node, four MPI tasks of eight cores. Must agree with `run_command` (`-np 4`), with `OMP_NUM_THREADS=8`, and with the pools of pw.x (`-nk 2`) |
| `--exclusive`, `--gres=gpu:4` | the whole node, four GPUs, for a GPU build of QE. Without GPUs, remove the `--gres` lines of the two texts and load your own QE |
| `--account=<account>`, `--partition=<partition>` | yours |
| `--output`, `--error` with `%j` | one log per job, in the folder of the group |
| `export OMP_NUM_THREADS=8`, `OMP_PLACES`, `OMP_PROC_BIND` | OpenMP threads of the MPI tasks |
| `module purge`, `module load <quantum-espresso>` | the environment that gives `pw.x` and `pp.x` |
| `source <path-to-the-environment>/bin/activate` | the environment of `xinterface`, with its absolute path: required in both texts. If its Python comes from a module, load that module before it (after `module purge`) |

`analysis` asks for less where it matters: one task, one GPU instead of four
(only where the partition asks for a GPU on every job: remove the line
elsewhere) and no module of QE. The memory for `plotpes` goes here (e.g.
`#SBATCH --mem=200G`).

- **Placeholders.** `check` lists the `<…>` left in the two texts, with the line
  of each. It cannot tell the values of another machine from yours: the number
  of tasks, the GPUs, the modules and the walltimes are not placeholders, so go
  through them by hand. Nothing compares `run_command` with the resources: if
  `-np` and `--ntasks-per-node` disagree, the job runs badly and you find out
  from the output.
- **A QoS** in a text holds for every step that uses it, the long analyses of a
  large cell included, and `check` and `start` warn of it. Give a debug QoS in
  the `submit_options` of the steps that fit in it (5.12). In the same way
  `submit_options` replace any other line for one step, e.g. `--gres=gpu:1` over
  `--gres=gpu:4`.
- **The indentation.** A `#SBATCH` line less indented than the text would be a
  comment of YAML, and lost; one more indented would not be read by the
  scheduler. Both are errors that name the line.
- **The order.** The `#SBATCH` lines go before the first command: `sbatch` does
  not read those below a `module load`, for instance. `check` and `start` warn
  of them.
- **Changes.** A text can change during the run: the new one holds for the
  groups of jobs written from then on.

## 7. Commands

```
xinterface [-v] [-T] <command> [-r DIR] ...
```

`-v` prints the version, `-T` the traceback of an error. `<command> --help`
gives the options of a command, which are never abbreviated. Exit codes: 0
done, 1 error (`Error: …`), 2 error of use.

| Command | Where | What it does |
|---|---|---|
| `check` | anywhere | validates `config.yaml`; prints the values read from other files, the command lines and the jobs of the steps, the placeholders left; writes nothing |
| `gen SETTINGS.yaml` | anywhere | one calculation, not a run: writes a pw.x input and the extxyz of its structure from a file with `structure` (`examples/single_input.yaml`) |
| `status [--calcs]` | anywhere | the orchestrator, each step with its state, the calculations that need you, the jobs. **Reads files only**, not the scheduler; `--calcs` lists every calculation with its state |
| `prepare <step> [--replace]` | anywhere | writes the calculations of a step (directories, inputs, records); never overwrites one; `--replace` moves those that differ from the settings to `replaced/` and prepares them again |
| `analyse <step>` | anywhere | analyses a step whose calculations are done; for `match`, `plotpes`, `plotpes_scf`, `shear` it is the whole step, to run where there is memory and CPU time |
| `submit <step> [--groups M]` | login node | writes a group of jobs and submits it; run again, it follows the step and may relaunch what crashed. For the four analysis steps it submits the job of the analysis |
| `start [--groups M] [--dry-run]` | login node | starts the orchestrator in the background and returns; `--dry-run` works anywhere and submits nothing |
| `stop [--wait S]` | where it runs | stops the orchestrator at the end of its pass; **the jobs go on**, and a later `start` finds them |
| `relaunch --step STEP [--calc LABEL …] [--level N] [--from-scratch] [--redo]` | login node | relaunches by hand the calculations that need it, or with `--redo` a completed one; `--level N` (1 to 3) chooses the level of the remedies (section 10); `--from-scratch` starts again without `OUT/` |
| `retry <step>` | anywhere | starts a failed step again |
| `clear-refusal <group>` | anywhere | lets a refused submission be submitted again |
| `resolve-submission <group> --job-id ID` or `--no-job` | anywhere | settles a submission whose answer was lost |
| `release-claim <step>/<label> --worker-over` | anywhere | frees a calculation taken by a worker that no longer runs |
| `view [PATH ...] [--port PORT]` | anywhere | shows one or more runs in the browser, at `http://localhost:5000` (section 9); calculates and writes nothing |
| `database` | anywhere | writes or updates `database/<system>.json`, which `view` reads; the orchestrator, `submit` and `analyse` do it by themselves |

**Automatic or by hand.** `start` does the whole chain. By hand, one step at a
time, with the orchestrator not running:

```bash
xinterface submit match        # the analysis jobs are submitted ...
xinterface submit match        # ... and, run again, followed until their entries are written
xinterface prepare pes
xinterface submit pes          # run again after the jobs end: it relaunches what crashed
xinterface analyse pes
```

Only one command that changes the run can run at a time (`run.lock`), and the
orchestrator in the background holds it for its whole life: while it runs,
`prepare`, `submit`, `analyse`, `relaunch`, `retry`, `clear-refusal`,
`resolve-submission`, `release-claim` and `database` stop at once and name the
holder. `stop` it first (the jobs go on), do what you need, then `start`.
`check`, `status`, `stop` and `view` are always allowed. Reference:
[cli.md](cli.md).

## 8. Running the complete cycle

1. **Fill in the files** (sections 4 to 6). Run `xinterface check` until it
   prints no placeholder, and go through by hand what it cannot judge (section
   6).
2. **A first run in two stages.** Before the whole chain, set
   `steps: [match]` and start: it tests the installation, `cluster.analysis` and
   the queue on one short job, and gives the number of lateral positions, hence
   of calculations, of the real run. Read
   `systems/<system>/match/match.output` before going on: the strain of each
   slab, the atoms of the interface (they set the time and the memory of
   every calculation) and the number of calculations of `pes` and `pes_scf`.
   If the match is not the one wanted, change `interface.inter_params` or
   the slabs now: the match runs again, nothing else has been computed. Then
   add `pes_scf` (static, the cheapest
   calculations): it tests `cluster.calculations`, `run_command`, the
   pseudopotentials and the QE version. Read one
   `systems/<system>/pes_scf/<label>/output.pwo`
   and check that `status --calcs` calls it `completed`. Keep every other
   setting (cutoffs, `kpoints`, …) as in the real run, and only extend `steps`
   afterwards: what is already done and current is reused, not repeated.
   Walltimes and `groups` can differ, since they do not change the
   calculations. There is no setting to run only some of the lateral
   positions: `pes_scf` computes every one that `match` finds, and
   `xinterface prepare pes_scf` after the first stage prints how many
   (`N calculations prepared`) without submitting anything. To end a trial
   early, `stop` and `scancel` the jobs (`squeue -u $USER`); their
   calculations then show as needing you (section 10).
3. **Rehearsal.** `xinterface start --dry-run` copies the run to a
   temporary folder, runs the first pass there without a scheduler, and prints
   what would be submitted; it is allowed only while the run has no `jobs/`
   folder yet. In a new run the first step is `match`, which runs in a job of
   its own, so only its job is printed.
4. **Start.** `xinterface start` prints the walltime and the jobs of
   each step, then the pid of the orchestrator, and returns: you can close the
   terminal. The orchestrator then, every `polling_interval`: asks the
   scheduler for the jobs; checks that the steps already done are still current;
   for each step that is ready, prepares its calculations, submits them in a
   group, follows them, relaunches what crashed or did not converge, and
   analyses the results; starts the steps that do not depend on each other
   together. A failure blocks only what depends on it.
5. **What you see.** The first pass takes minutes before any job is in the
   queue. Jobs are named `<step>_<job-name>`. A job that ends is registered at
   the next check, so up to `polling_interval` later.
6. **Follow it.**

   ```bash
   xinterface status              # steps, states, calculations that need you
   xinterface status --calcs      # every calculation with its state, group and job
   tail -f orchestrator.log       # one line per pass
   squeue -u $USER                # the scheduler's own view
   ```

   `status` reads the files only: it shows the state saved at the end of the
   last pass (with its time), not a query to the scheduler. What you changed
   by hand since, or a job ended since, shows after the next pass. The
   `jobs/<group>/` folder that `status --calcs` names holds the logs of the
   job of each calculation.

7. **Stop and resume.** `xinterface stop` ends the automation; `start`
   goes on, recovers the jobs and the attempts, and never duplicates a
   submission. Closing the terminal or losing the SSH connection stops neither
   the orchestrator nor the jobs (but see point 8): log in again, go to `$RUN`,
   activate the environment and read `status`. `stop` must run where the
   orchestrator runs: a command refused for the lock names its host, so use
   that login node. If the orchestrator disappears (`status` says `pid … no
   longer runs`), nothing is lost: look at the end of `orchestrator.log`, then
   `start`.
8. **Login node limits.** Each pass of the orchestrator runs in a process of
   its own, so a CPU-time limit per process applies to one pass, not to the
   days the run lasts. A pass killed by the limit, or ended by an error, is
   logged and completed by the next one; two failed passes in a row stop the
   orchestrator. If `start` says it `did
   not confirm its start`, the login node is overloaded: start from another
   login node. If your site does not allow processes in the background, follow
   the run by hand with `submit` (section 7).
9. **The end.** The orchestrator exits when no step waits or runs. `status`
   then shows every step `completed`.

A step that needs you is named by `status` with the reason and the command to
use: section 10.

## 9. Results

Everything is under `$RUN/systems/<system>/`, where `<system>` is `<id1>_<id2>`.
`system.json` holds the entries of every step (energies, structures, fits)
with the provenance of each; the files below are written next to the calculations.
`<name>` is the name of the interface: made of the formulas and Miller indices
of the slabs (`Cu111-Al111`), or of the `name` of the two slabs if you gave them.
`<label>` is the folder of one calculation, as `status --calcs` lists it.

| Step | Files |
|---|---|
| `match` | `match/interface.extxyz`, `match/interface.json`: the interface with vacuum; `match/match.output`: slabs, parameters requested and used, cells, supercells and strain of each slab, atoms of the interface, with `kpoints: auto` the k-points read for the slabs and those of the interface, high-symmetry points and calculations of the PES |
| `pes`, `pes_scf` | `pes/<label>/`, `pes_scf/<label>/`: one folder per calculation with `input.pwi`, `output.pwo`, `structure_out.extxyz`, `trajectory.extxyz`, `record.json` |
| `plotpes`, `plotpes_scf` | in `plotpes/` and `plotpes_scf/`: `pes_<name>.png` and `.pdf`, the PES in J/m² for one column of an article; `pes_<name>_points.png`: the same with a dot on every position given to the interpolation |
| `shear` | `shear/shear.output`: parameters, shear strength, `nstep` and `tol` of each path, and the profile along each path; `mep_<name>.png/.pdf`: the map with the three paths; `mep_profile_<name>.png/.pdf`: energy and shear stress along the paths |
| `adhesion` | `adhesion/adhesion_<type>.output`: energies of the four calculations and, for each site, adhesion energy, work of separation and distance between the slabs |
| `ppes` | `ppes/ppes_<type>_<site>.output` and `ppes_<type>_<site>_<name>.png/.pdf` |
| `charge` | `charge/charge_<type>_<site>.output`, `…_<name>.png/.pdf` (planar average of the charge displacement along z) and `…_<name>.cube` (three dimensions, for VESTA or OVITO) |

`<type>` is `regular` or `short`, `<site>` `min_site` or `max_site`. Each file carries the stamp of the
analysis that wrote it (`xinterface analysis sha256:…`); a step is done only
when its files have the stamp of the saved results. Per-step detail:
[interface.md](interface.md).

### In the browser

The folder `database/` of the run holds one file per interface, with all its
results, its structures and the record of its calculations. It is updated at
every pass of the orchestrator. Copy that folder to your computer, where the
package is installed as in section 2, and open it:

```bash
rsync -a <cluster>:<path-of-the-run>/database/ Fe3C-Ni/database/
xinterface view Fe3C-Ni          # then open http://localhost:5000; Ctrl+C to end
```

The pages show the maps of the PES with the calculated points and the minimum
energy paths, the curves and the numbers of the other steps, the table of the
structures with their energies, every structure in three dimensions with the
steps of its relaxation, and the chain of the calculations with their inputs and
attempts. `xinterface view Ni_Ni Fe_Ni` compares several runs. After a `prepare
--replace`, the results of the calculations replaced are not shown until the
steps are done again: a warning names them. For a run made
before this version, `xinterface database` in its folder writes the file. How to
look at it without copying anything, how to read it from Python, and which files
of a finished run can then be deleted: [database.md](database.md).

### The files of the run

To keep everything, **copy the whole run folder**, without the pw.x scratch
directories (`OUT/`, the `outdir` of each calculation):

```bash
rsync -a --exclude OUT/ <cluster>:<path-of-the-run>/ ./Fe3C-Ni/
```

`charge` also leaves large files: a `density.filplot` in each of its
calculations, and the cube. Add `--exclude density.filplot` if you only want
the results.

A read-only report on a copied run says, topic by topic, whether the files
agree with what the program promises. It reads the accounting of the scheduler,
so write that into the run before the copy:

```bash
# on the cluster, after the jobs are over (ids are in jobs/*/submitted.json, "job_ids"):
sacct -P -j <id1>,<id2>,… -o JobID,JobName,State,ExitCode,Elapsed,Timelimit,ReqMem,MaxRSS,NodeList > <path-of-the-run>/sacct.txt
# after the rsync, from the clone, with the environment of section 2 active:
python tests/hpc/interface_check.py report ./Fe3C-Ni --sacct ./Fe3C-Ni/sacct.txt
```

See [run_report.md](run_report.md).

## 10. When something goes wrong

`status` says what is wrong and which command to use. The commands that change
the run (`prepare`, `submit`, `relaunch`, `retry`, `clear-refusal`, …) are
refused while the orchestrator runs: `stop` it first and `start` it again
afterwards (section 7). Walltimes, `groups`, `submit_options`, `run_command`,
`pp_command` and the jobscripts do not change the calculations; the settings
of the physics do (end of this section). The usual cases:

| What you see | Cause and action |
|---|---|
| `check` lists `<…>` placeholders | values of `config.yaml` not filled in: edit it and run `check` again |
| `'#SBATCH …' is outside the text of a jobscript` | the line is less indented than the text after `calculations: \|` or `analysis: \|`: indent it like the others |
| `Command 'sbatch' not found` | `submit`, `start` and `relaunch` run on the login node of the scheduler; elsewhere they refuse and write nothing |
| `the run is in use by …` | another command, or the orchestrator, holds `run.lock`: wait, or `stop` |
| a submission is `refused` (wrong partition or QoS, walltime above the limit of the queue) | fix `jobs/<group>/jobscript.sh` (keep its last line) and the text in `config.yaml`, or the `walltime` of the step; `status` names the group; then `clear-refusal <group>` and `start` |
| `sbatch` timed out, outcome unknown | look for the job (`squeue -u $USER`), then `resolve-submission <group> --job-id ID` or `--no-job` |
| a calculation `needs the user` (pw.x error, `OUT_OF_MEMORY`, `CANCELLED`, too many relaunches) | read `systems/<system>/<step>/<label>/output.pwo` and `attempts/<n>/`; fix; `stop --wait 60`, `relaunch --step <step> --calc <label>`, `start` |
| the jobs of a large interface run out of memory (`OUT_OF_MEMORY`, or calculations that crash at their start, all alike) | the memory pw.x needs grows with the atoms of the interface, listed in `match/match.output`; pw.x prints its estimate near the beginning of the output (`Estimated max dynamical RAM per process`, `Estimated total dynamical RAM`). Give the jobs more memory or nodes (jobscript and `run_command`, read again by `relaunch`), or match a smaller interface (`interface.inter_params`, then the steps prepared again); an interface of hundreds of atoms may not fit in a node |
| a calculation `needs the user` with `error in routine c_bands (1): too many bands are not converged` | the diagonalization of the bands failed: it happens with slabs whose SCF converges with difficulty, often in a relaunch that continues a non-converged SCF, and it is never relaunched automatically. A larger smearing (`degauss`) and more bands (`nbnd`) in `qe.system` often help; the values are your choice. Change `config.yaml`, `stop --wait 60`, `prepare <step> --replace` (every calculation of the step whose settings changed is computed again), `start` |
| warning `the magnetizations of the calculations combined disagree` | the calculations of an analysis converged to different magnetic states, and their energy differences may be wrong; the results are written anyway. Read the total and absolute magnetization of the outputs named; the remedy (`starting_magnetization`, the moments of the atoms, the mixing) is a choice of physics, then `prepare <step> --replace`. Details: [interface.md](interface.md), *Magnetization* |
| a calculation stopped at its time limit (`max_seconds`, or the job `TIMEOUT`) | automatic: it runs again, continuing where pw.x can, with the walltime of its step doubled for each such stop in a row (at most `max_walltime`) and, if your `mixing_beta` is 0.3 or less, with 0.5; after two such relaunches it needs you. A queue that does not allow the longer walltime refuses the job: `status` names the group |
| a calculation did not converge | automatic: it runs again at the next level of the remedies (more `nstep`, lower `mixing_beta`), up to level 3; after that it needs you: read its output, `stop --wait 60`, then either `relaunch --step <step> --calc <label> --level N` (N from 1 to 3) or change the settings and `prepare <step> --replace`, and `start` |
| `charge`: «charge density failed: pp.x stopped…» | fix `pp_command`, then `relaunch --step charge` |
| `match`, `plotpes`, `plotpes_scf` or `shear` failed (job out of memory or out of time) | never resubmitted automatically: give the jobscript more memory, or the step more time, then `xinterface retry <step>` |
| `settings changed since the preparation: …` | you changed `config.yaml` after `prepare`: restore it and `retry <step>`, or `prepare <step> --replace` |
| a calculation `manual: no progress` | its job was cancelled before it started: `relaunch --step <step> --calc <label>`. Never delete the folder of a calculation |
| an empty claim (a worker stopped right after taking a calculation) | once its job is over: `release-claim <step>/<label> --worker-over`, then `relaunch --step <step> --calc <label>` |
| the orchestrator is gone | `start` again; look at the end of `orchestrator.log` |
| `run.lock` of another host | a job killed on a compute node left it: check with `sacct -j <id>` that it is over, then remove `run.lock` by hand |
| `check` warns of `pseudo_dir`: UPF files `not found there`, or `a variable not defined on this machine` | correct `pseudo_dir` or the names in `pseudos`. The variable can be defined only on the cluster: then run `check` there |
| QE version warning | section 2; check the first outputs by eye |

A completed calculation whose results can be used runs again only with
`relaunch --redo`. After a change that alters the energy model (`ecutwfc`, the
species, `kpoints`, …) the old results are not reused: replace the calculations
with `prepare <step> --replace`. Full cases: [cli.md](cli.md) and
[execution.md](execution.md).

## 11. What to send back

When something does not work, or when the run is over:

- the commit you cloned (`git rev-parse HEAD`), the route of section 2 you used
  and anything you had to change to install;
- the QE module and version, and the `module list` of the jobscript;
- the output of `xinterface check`;
- `cli.log` and `orchestrator.log` of the run, and the logs of the jobs (the
  files named by `--output` and `--error` in the jobscript, in `jobs/<group>/`);
- for each calculation that failed: `record.json` and `output.pwo` of its folder
  (`systems/<system>/<step>/<label>/`);
- the report of section 9, or at least `xinterface status --calcs`;
- the folder `database/` of the run: one small file with your settings, the
  results and the record of every calculation;
- your `config.yaml`, and what you changed from the example.

## 12. Appendices

### A. Map of the repository

| Path | Content |
|---|---|
| `xinterface/` | the package (`cli/`, `engines/qe/`, `execution/`, `workflows/interface/`, `database/`) |
| `examples/fe3c_ni/` | `config.yaml` of a complete run (this guide) |
| `examples/ni_ni/` | `config.yaml` and the slab of the [tutorial](tutorial.md) |
| `examples/interface.yaml` | settings of a run, with every key explained |
| `examples/single_input.yaml` | settings of one calculation, for `xinterface gen` |
| `docs/` | reference: [cli.md](cli.md), [configuration.md](configuration.md), [execution.md](execution.md), [interface.md](interface.md), [structures.md](structures.md), [qe_status.md](qe_status.md), [qe_results.md](qe_results.md), [qe_charge.md](qe_charge.md), [store.md](store.md), [database.md](database.md) |
| `envs/` | the locked environments and how they are built |
| `tests/`, `tests/hpc/` | unit tests; checks to run on a new machine ([hpc_check.md](hpc_check.md)) |

### B. Glossary

- **Slab**: a few atomic layers of a material with vacuum above and below, the
  surface of which is described by its Miller indices.
- **Interface**: the two slabs, strained to a common cell and stacked.
- **PES**: potential energy surface, the energy of the interface against the
  lateral position of one slab on the other. `pes` relaxes the atoms along z;
  `pes_scf` is static.
- **High-symmetry position**: a lateral position of the two surfaces (on top,
  bridge, hollow, …) at which the PES is computed.
- **Adhesion energy**: energy of the interface minus the energies of its two
  slabs; computed at the sites of lowest and highest energy.
- **PPES**: perpendicular PES, the energy against the distance between the
  slabs; **UBER** is the universal binding energy relation fitted to it.
- **Charge displacement**: the charge density of the interface minus those of
  the two slabs in the same cell.
- **`kdens`**: k points per 1/Å of each reciprocal vector, which gives the grid
  once the cell is known: one of the forms of `kpoints` (5.9).
- **Group, worker**: a group is the set of jobs submitted at once for a step;
  each job runs a worker that takes the calculations of the group one at a time.
  `groups` in the settings is the number of jobs of a group.
- **Attempt, level**: each run of a calculation is an attempt; the remedies
  after a failure to converge are applied by levels (1 to 3).
- **Claim**: the mark a worker leaves on the calculation it is running.
- **Label**: the name of the folder of a calculation in its step
  (`systems/<system>/<step>/<label>/`), as `status --calcs` lists it; the id of
  a calculation is `<step>/<label>`.
- **Entry**: the results of one step, as saved in `system.json`.
- **Database**: the copy of the results of a run in one file,
  `database/<system>.json`, that `xinterface view` shows in the browser.
- **Pass**: one round of the orchestrator, every `polling_interval`.
- **Files of a run**: `record.json`, in the folder of each calculation, is its
  record (what was prepared, its state, its attempts); `OUT/` is the `outdir`
  of pw.x, the scratch; `cli.log` logs the commands that changed the run;
  `orchestrator.log` has a line per pass; `run.lock` exists while a command or
  the orchestrator changes the run.
