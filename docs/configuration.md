# Configuration file

## Introduction

XInterface needs two kinds of input: the structure files of the two slabs, and one configuration file, `config.yaml`, placed in the directory of the run. The configuration file defines the interface, the steps of the workflow, the parameters of the calculations and the resources requested on the cluster. No other file has to be written: the inputs of Quantum ESPRESSO or MACE and the scripts submitted to the scheduler are generated from it.

The file is written in [YAML](https://yaml.org/). Before starting a run, validate it with

```bash
xinterface check
```

which reports invalid keys and values, lists the values still to be filled in and prints a summary of the calculations.

## Overview

The configuration file is divided into the following sections.

| Section | Content | Required |
|---|---|---|
| [`interface`](#interface) | Slabs, steps of the workflow and parameters of each step | always |
| [`pseudo_dir`, `pseudos`, `masses`, `starting_magnetization`](#species-and-pseudopotentials) | Atomic species and pseudopotentials | with Quantum ESPRESSO |
| [`kpoints`](#kpoints) | Sampling of the Brillouin zone | with Quantum ESPRESSO |
| [`qe`](#qe) | Version and input parameters of `pw.x` | with Quantum ESPRESSO |
| [`mlip`](#mlip) | Machine-learned potential | with MACE |
| [`cluster`](#cluster) | Scheduler, commands, jobscripts and resources | to run the calculations |

Two further sections, `structure` and `generation`, are used only to [generate a single `pw.x` input](#generation-of-a-single-input), without the interface workflow.

### Example with Quantum ESPRESSO

```yaml
interface:
  steps: [match, pes, plotpes, shear, adhesion, ppes, charge]
  engine: qe
  slabs:
    - {file: Fe110.pwo, id: Fe110, miller: [1, 1, 0], bulk_modulus: 170}
    - {file: Ni111.pwo, id: Ni111, miller: [1, 1, 1], bulk_modulus: 190}
  inter_params:
    max_area: 120
  ppes:
    fit: uber

pseudo_dir: /path/to/pseudopotentials
pseudos:
  Fe: Fe.pbe-spn-kjpaw_psl.1.0.0.UPF
  Ni: Ni.pbe-spn-kjpaw_psl.1.0.0.UPF
starting_magnetization: {Fe: 0.5, Ni: 0.3}
kpoints: {kdens: 3}

qe:
  version: 7.2
  control: {nstep: 150, forc_conv_thr: 1.0e-3}
  system:
    ecutwfc: 60
    ecutrho: 480
    occupations: smearing
    smearing: mv
    degauss: 0.01
    nspin: 2
  electrons: {conv_thr: 1.0e-6, mixing_beta: 0.4}

cluster:
  scheduler: slurm
  run_command: mpirun -np 4 pw.x -nk 2
  pp_command: mpirun -np 4 pp.x
  calculations: |
    #!/bin/bash
    #SBATCH --job-name=FeNi
    #SBATCH --nodes=1
    #SBATCH --ntasks-per-node=4
    #SBATCH --cpus-per-task=8
    #SBATCH --gres=gpu:4
    #SBATCH --account=<account>
    #SBATCH --partition=<partition>
    module load <quantum-espresso>
    source <path-to-the-environment>/bin/activate
    export OMP_NUM_THREADS=8
  analysis: |
    #!/bin/bash
    #SBATCH --job-name=FeNi
    #SBATCH --nodes=1
    #SBATCH --cpus-per-task=8
    #SBATCH --mem=64G
    #SBATCH --account=<account>
    #SBATCH --partition=<partition>
    source <path-to-the-environment>/bin/activate
    export OMP_NUM_THREADS=8
  groups: 2
  steps:
    match: {walltime: 00:30:00}
    pes: {walltime: 12:00:00, groups: 4}
    adhesion: {walltime: 12:00:00}
```

### Example with MACE

The sections of the species, `kpoints` and `qe` are replaced by `mlip`, and `run_command` is the Python interpreter of the [MACE environment](installation.md#mace).

```yaml
interface:
  steps: [match, pes, plotpes, shear, adhesion, ppes]
  engine: mlip-torchsim
  slabs:
    - {file: Fe110.extxyz, id: Fe110, miller: [1, 1, 0], bulk_modulus: 170}
    - {file: Ni111.extxyz, id: Ni111, miller: [1, 1, 1], bulk_modulus: 190}

mlip:
  type: MACE
  path: /path/to/mace-omat-0-medium.model
  version: 0.3.17
  kwargs: {default_dtype: float64}

cluster:
  scheduler: slurm
  run_command: /path/to/venvs/mace/bin/python
  calculations: |
    #!/bin/bash
    #SBATCH --job-name=FeNi
    #SBATCH --nodes=1
    #SBATCH --cpus-per-task=8
    #SBATCH --gres=gpu:1
    #SBATCH --account=<account>
    #SBATCH --partition=<partition>
    source <path-to-the-environment>/bin/activate
  groups: 1
```

### Syntax

- Indent the keys of a section with spaces. Tabs are not allowed.
- Leave a blank after the colon: `{Fe: 0.5}`, not `{Fe:0.5}`.
- Numbers can be written as `1e-8` or `1.0d-8`. Walltimes and versions need no quotes.
- Relative paths start from the directory of the configuration file.
- Placeholders are empty texts (`""`), cutoffs equal to 0 and texts of the form `<account>` in the jobscripts. They are listed by `xinterface check`, and the calculations cannot start until they are replaced.
- Unknown or repeated keys are errors. The message gives the path of the key, for example `interface.slabs[1].miller`, where the entries of a list are counted from 0.

## `interface`

This section defines the interface and the workflow.

#### `slabs`

*Type:* list of two slabs. *Required.*

The two slabs that form the interface. Each one is described by the [keys below](#keys-of-each-slab). The order of the list determines the name of the system, `<id1>_<id2>`. It does not determine which slab is on top: the top slab is the one whose formula and Miller indices come first in alphabetical order, or the first of the list when they coincide.

#### `steps`

*Type:* list of strings. *Required.*

Steps of the workflow to be run. Each step starts when the steps it depends on are completed. The steps are described in [Workflow steps](interface.md).

| Value | Action | Depends on |
|---|---|---|
| `match` | Builds the commensurate interface and finds its lateral shifts | – |
| `pes` | Computes the PES with the atoms relaxed along z | `match` |
| `pes_scf` | Computes the static PES | `match` |
| `plotpes` | Interpolates and plots the PES computed by `pes` | `pes` |
| `plotpes_scf` | Interpolates and plots the PES computed by `pes_scf` | `pes_scf` |
| `shear` | Computes the minimum energy paths and the shear strength | `plotpes` |
| `adhesion` | Computes the adhesion energy, the work of separation and the corrugation | `pes` or `pes_scf`, see [`adhesion`](#interfaceadhesion) |
| `ppes` | Computes the energy as a function of the separation between the slabs | `adhesion` |
| `charge` | Computes the charge displacement | `adhesion` |

#### `engine`

*Type:* string. *Default:* `qe`.

Method used for the energies and the forces of all the calculations of the run.

- `qe`: density functional theory with `pw.x` of Quantum ESPRESSO.
- `mlip-torchsim`: the MACE potential described in [`mlip`](#mlip). The calculations of a step run together, in batches, on one GPU. The step `charge` is not available, since it requires an electronic density.

#### `set_bm`

*Type:* boolean. *Default:* `true`.

Determines how the mismatch strain is shared between the two slabs.

- `true`: in proportion to the bulk moduli given in the slabs. The stiffer slab is strained less.
- `false`: according to `strain_weight_1` and `strain_weight_2` of [`inter_params`](#interfaceinter_params).

### Keys of each slab

```yaml
interface:
  slabs:
    - file: Fe110.pwo
      id: Fe110
      miller: [1, 1, 0]
      bulk_modulus: 170
    - file: Ni111.pwo
      id: Ni111
      miller: [1, 1, 1]
      bulk_modulus: ../XBulk/Ni/Ni_results.txt
```

#### `file`

*Type:* path. *Required.*

Structure of the slab. The slab is used as given and is not relaxed: it should be relaxed beforehand with the same parameters as the run. The format is recognised from the name of the file.

| Format | File name | Notes |
|---|---|---|
| Output of `pw.x` | `*.pwo` | The final structure is read. The calculation must have converged |
| Input of `pw.x` | `*.pwi` | With `ibrav = 0` and `CELL_PARAMETERS` |
| Extended XYZ | `*.extxyz` | |
| CIF | `*.cif` | |
| VASP | `POSCAR*`, `CONTCAR*`, `*.vasp`, `*.poscar` | |
| pymatgen | `*.json` | `Structure` or `Slab` dictionary |

The structure must satisfy the following conditions:

- the `c` vector is perpendicular to `a` and `b`, and the vacuum lies along `c`;
- each species is labelled with its chemical symbol. Labels such as `Fe1` and `Fe2` are not supported in the interface workflow.

Constraints on the atoms contained in the file are ignored, since each step sets its own.

#### `id`

*Type:* string. *Required.*

Name of the slab, chosen by the user. It can contain letters, digits, `-` and `.`, but not `_`. The two names form the name of the system: `Fe110` and `Ni111` give `Fe110_Ni111`.

#### `miller`

*Type:* list of three integers. *Required.*

Miller indices of the surface.

#### `bulk_modulus`

*Type:* number, in GPa, or path. *Required* with `set_bm: true`.

Bulk modulus of the material. It can be replaced by the path of the results file written by [XBulk](https://github.com/Luca-con-la-elle/XBulk), `<prefix>_results.txt`, from which the value is read.

#### `kpoints` { #slab-kpoints }

*Type:* grid, for example `8 8 1`. *Default:* the grid read from the file of the slab.

Grid used in the relaxation of the slab. It is needed only with [`kpoints: auto`](#kpoints), when `file` is not an input or an output of `pw.x` or does not list the k-points.

#### `formula`, `name`

*Type:* string. *Default:* derived from the structure and the Miller indices.

Chemical formula and name of the slab, used in the labels of the figures. They must be given together, and for both slabs.

### `interface.inter_params`

Parameters of the lattice matching, used by the step [`match`](interface.md#match). The supercells of the two slabs are compared, and the pair with the smallest area that satisfies all the tolerances is selected.

If no pair is found, `max_area`, `max_length_tol` and `max_area_ratio_tol` are multiplied by 1.01 and the search is repeated, then by 1.02, and so on. The step stops with an error when the factor reaches 1.5. The output of the step reports both the values requested and those used.

#### `max_area`

*Type:* number, in Å². *Default:* `160.0`.

Largest area of the interface cell. A larger value allows a smaller strain, at the cost of a larger number of atoms.

#### `max_length_tol`

*Type:* number. *Default:* `0.02`.

Largest relative difference between the lengths of the in-plane vectors of the two supercells.

#### `max_area_ratio_tol`

*Type:* number. *Default:* `0.05`.

Largest relative difference between the areas of the two supercells.

#### `max_angle_tol`

*Type:* number. *Default:* `0.4`.

Largest relative difference between the in-plane angles of the two supercells. The default is permissive and allows a considerable distortion of the cells: the change of the angle reported by `match` should always be examined. This tolerance is never enlarged. The same number, in degrees, is the tolerance used to map each slab onto its supercell.

#### `interface_distance`

*Type:* number, in Å. *Default:* `2.0`.

Initial distance between the two slabs. In `pes` it is the starting point of the relaxation. In `pes_scf`, which does not move the atoms, it is the distance at which the PES is computed.

#### `strain_weight_1`, `strain_weight_2`

*Type:* number. *Default:* `1`, `1`.

Weights of the first and of the second slab in the average that defines the common cell. The slab with the larger weight is strained less. They are used only with `set_bm: false`.

#### `best_match`

*Type:* string. *Default:* `area`.

Criterion for the selection of the match. The only value is `area`, which selects the match with the smallest area.

### `interface.pes_scf`

Parameters of the static PES.

#### `short`

*Type:* boolean. *Default:* `false`.

- `false`: the complete slabs are used.
- `true`: each slab is reduced to the atomic layers closest to the interface, which lowers the cost of the calculations.

#### `layers`

*Type:* list of two integers. *Default:* 3 layers for a (111) surface, 2 for the others.

Number of layers kept in the bottom slab and in the top slab, in this order. It can be given only with `short: true`.

### `interface.adhesion`

Parameters of the adhesion energy.

#### `pes`

*Type:* string. *Default:* `pes`.

Potential energy surface that provides the sites of lowest and of highest energy, at which the adhesion is computed.

- `pes`: the PES relaxed along z.
- `pes_scf`: the static PES.

#### `type`

*Type:* string. *Default:* `regular`.

Slabs used in the calculations.

- `regular`: the complete slabs.
- `short`: the reduced slabs of the static PES. It requires `pes: pes_scf` and `short: true` in [`interface.pes_scf`](#interfacepes_scf).

The choice also applies to `ppes` and `charge`, which start from the interface relaxed by `adhesion`.

### `interface.ppes`

Parameters of the perpendicular PES.

#### `site`

*Type:* string. *Default:* `min_site`.

Lateral arrangement for which the curve is computed.

- `min_site`: the site of lowest energy.
- `max_site`: the site of highest energy.

One site is computed at a time. To obtain both, change the value once the first is completed and start the workflow again: the results of the two sites are kept.

#### `shifts`

*Type:* list of numbers, in Å. *Default:* from `-0.75` to `3.0` in steps of `0.25`.

Displacements of the top slab along z with respect to the relaxed interface. Negative values bring the slabs closer. Each value is one calculation. The list should contain `0`, which is the reference of the adhesion energy and of the fit.

#### `fit`

*Type:* string. *Default:* `none`.

- `none`: only the energies are written.
- `uber`: the energies are fitted with the [universal binding energy relation](interface.md#ppes). The fit uses the displacements that are zero or positive, and at least three are required; four are needed to estimate the uncertainties.

### `interface.charge`

Parameters of the charge displacement.

#### `site` { #charge-site }

*Type:* string. *Default:* `min_site`.

Lateral arrangement for which the charge displacement is computed: `min_site` for the site of lowest energy, `max_site` for the site of highest energy.

#### `operations`

*Type:* list of two strings. *Default:* `["-", "-"]`.

Signs with which the density of the bottom slab and that of the top slab are combined with the density of the interface. The values are `"+"` and `"-"`, in quotes. The default gives the charge displacement, that is, the interface minus the two slabs.

### `interface.shear`

Parameters of the shear strength. The default values are recommended.

#### `delta` { #shear-delta }

*Type:* number, in Å. *Default:* `0.01`.

Step of the numerical derivative of the PES along the path, from which the shear stress is obtained.

#### `seed`

*Type:* integer, from 0 to 4294967295. *Default:* `0`.

Seed of the random noise added to one of the three initial paths. The same seed gives the same result.

### `interface.shear.mep`

Parameters of the string method used to find the minimum energy paths.

#### `npts`

*Type:* integer, at least 6. *Default:* `101`.

Number of points of each path.

#### `extent`

*Type:* list of two numbers. *Default:* `[1.5, 1.5]`.

Extent of the initial paths along x and y, in units of the lengths of the cell. Each path runs from `-extent` to `+extent`.

#### `h`

*Type:* number. *Default:* `0.01`.

Step of the evolution of the path.

#### `nstepmax`

*Type:* integer. *Default:* `99999`.

Maximum number of steps. If a path reaches it without converging, a warning is written in the output.

#### `tol`

*Type:* number. *Default:* `1e-8`.

Convergence threshold on the mean displacement of the points of the path in one step.

#### `delta` { #mep-delta }

*Type:* number, in Å. *Default:* `1e-4`.

Step of the numerical derivative of the PES during the search of the path.

## Species and pseudopotentials

These keys are written at the first level of the file. They are used only with `engine: qe`.

#### `pseudo_dir`

*Type:* path. *Default:* the default of `pw.x`.

Directory of the pseudopotentials on the machine that runs the calculations. Shell variables, such as `$WORK`, and `~` are expanded.

#### `pseudos`

*Type:* one entry `species: file` for each species. *Required.*

UPF file of each species. The value `auto` takes the name of the file from the structure of the slab, when this is an input or an output of `pw.x`.

```yaml
pseudos:
  Fe: Fe.pbe-spn-kjpaw_psl.1.0.0.UPF
  Ni: auto
```

The order of the entries is the order of the species in the inputs of `pw.x`, and therefore the index of keys such as `london_c6(1)`.

#### `masses`

*Type:* one entry `species: mass`, in atomic mass units. *Default:* the mass in the file of the slab or, if absent, the standard atomic weight.

#### `starting_magnetization`

*Type:* one entry `species: value`. *Default:* not set.

Initial magnetization of each species, as defined by `pw.x`. It is needed for magnetic systems, together with `nspin: 2` in [`qe.system`](#qesystem).

## `kpoints`

Sampling of the Brillouin zone, *required* with `engine: qe`. The same grid is used for the interface and for its slabs, which share the same cell. It is written in one of the following forms.

| Form | Meaning |
|---|---|
| `kpoints: {kdens: 3}` | Density of k-points. The grid is generated for the cell of the interface |
| `kpoints: 6 6 1` | Explicit grid for the cell of the interface |
| `kpoints: 6 6 1 1 1 0` | Explicit grid with shifts |
| `kpoints: auto` | Grid derived from those of the two slabs |
| `kpoints: gamma` | Γ point only |

#### `kdens`

*Type:* number, in Å.

Number of divisions per unit length of each in-plane reciprocal vector, `N = round(|b| · kdens)`, where `|b|` includes the factor 2π. One division is used along z, and the grid is centred on Γ.

#### `auto`

The interface is sampled at least as densely as the more densely sampled slab. The grid of each slab is read from its file, or from [`kpoints`](#slab-kpoints) of the slab. For example, a slab with a square cell of 4 Å and a grid `8 8 1` and a slab of 3 Å with a grid `6 6 1`, matched in a cell of 12 Å, give the grid `3 3 1`. The grid is centred on Γ and is reported in the output of `match`.

#### Explicit grid

The cell of the interface is known only after the matching. Run the step `match` first, read the cell in `match.output` and then choose the grid.

#### `gamma_for_unshifted_1x1x1`

*Type:* boolean. *Default:* `true`.

- `true`: a `1 1 1` grid without shifts is written as `K_POINTS gamma`, for which `pw.x` uses faster algorithms.
- `false`: it is written as `K_POINTS automatic`.

It is added to the form with braces, for example `{kdens: 3, gamma_for_unshifted_1x1x1: false}` or `{grid: 1 1 1, gamma_for_unshifted_1x1x1: false}`.

## `qe`

Version and input parameters of `pw.x`, used with `engine: qe`.

#### `version`

*Type:* version number, for example `7.2` or `7.3.1`. *Required.*

Version of Quantum ESPRESSO used for the calculations. It is compared with the version printed in the outputs: a calculation performed with another version is not used. The supported versions are 7.1, 7.2 and 7.3.

#### `control`, `system`, `electrons`, `ions`

*Type:* section. *Default:* empty.

Namelists of `pw.x`. Any key described in the [documentation of `pw.x`](https://www.quantum-espresso.org/Doc/INPUT_PW.html) can be given, with the same name and units. The values are written in the inputs without changes, and the keys that are not given take the defaults of `pw.x`.

The convergence of the results with respect to the cutoffs, the smearing and the k-points must be verified by the user. The keys most often needed are listed below.

### `qe.control`

| Key | Meaning |
|---|---|
| `nstep` | Maximum number of ionic steps of a relaxation. The recommended value is `150` |
| `etot_conv_thr` | Convergence threshold on the total energy in a relaxation, in Ry |
| `forc_conv_thr` | Convergence threshold on the forces in a relaxation, in Ry/bohr |
| `disk_io` | Amount of data written to disk. The step `charge` needs the charge density: do not use `none`, nor `nowf` with versions 7.1 and 7.2, nor `minimal` with version 7.3 |
| `tprnfor`, `tstress` | Calculation of the forces and of the stress |

### `qe.system`

| Key | Meaning |
|---|---|
| `ecutwfc` | Kinetic energy cutoff of the wavefunctions, in Ry |
| `ecutrho` | Kinetic energy cutoff of the charge density, in Ry |
| `occupations` | Occupation of the electronic states, `smearing` for metals |
| `smearing` | Smearing function: `gaussian`, `mp` (Methfessel-Paxton), `mv` (Marzari-Vanderbilt), `fd` (Fermi-Dirac) |
| `degauss` | Width of the smearing, in Ry |
| `nspin` | `1` for calculations without spin polarization, `2` for collinear spin polarization |
| `vdw_corr` | Dispersion correction, for example `grimme-d2` or `grimme-d3` |

The parameters of the Grimme-D2 correction can be modified for each species. The index is the position of the species in `pseudos`.

```yaml
qe:
  system:
    vdw_corr: grimme-d2
    london_c6(1): 159.927      # Ry bohr^6
    london_rvdw(1): 3.014      # bohr
```

### `qe.electrons`

| Key | Meaning |
|---|---|
| `conv_thr` | Convergence threshold of the self-consistent cycle, in Ry |
| `electron_maxstep` | Maximum number of iterations of the self-consistent cycle |
| `mixing_beta` | Mixing factor. The recommended value is `0.4` |
| `mixing_mode` | Mixing scheme: `plain`, `TF`, or `local-TF`, suited to inhomogeneous systems such as slabs |
| `diagonalization` | Diagonalization algorithm, for example `david` or `cg` |

If a calculation does not converge, XInterface repeats it with a larger `nstep` and a smaller `mixing_beta`, as described in [Convergence and failures](qe_status.md#calculations-that-do-not-converge).

### `qe.ions`

| Key | Meaning |
|---|---|
| `ion_dynamics` | Algorithm of the relaxation, for example `bfgs` |

### Keys set by XInterface

The following keys are written by XInterface and are not accepted in the `qe` section.

| Namelist | Keys |
|---|---|
| `control` | `calculation`, `prefix`, `outdir`, `title`, `restart_mode`, `max_seconds`, `pseudo_dir` |
| `system` | `ibrav`, `celldm(i)`, `A`, `B`, `C`, `cosAB`, `cosAC`, `cosBC`, `nat`, `ntyp`, `starting_magnetization(i)` |

`pseudo_dir` and `starting_magnetization` are given at the first level of the file. Hubbard corrections are not supported.

## `mlip`

Machine-learned interatomic potential, *required* with `engine: mlip-torchsim`. The sections of the species, `kpoints` and `qe` are ignored.

#### `type`  { #mlip-type }

*Type:* string. *Required.*

Family of the potential. The only value available with `mlip-torchsim` is `MACE`.

#### `path`

*Type:* absolute path. *Required.*

File of the model on the machine that runs the calculations.

#### `version` { #mlip-version }

*Type:* version number. *Required.*

Version of the package `mace-torch` installed in the MACE environment, for example `0.3.17`.

#### `kwargs`

*Type:* section. *Required*, with at least `default_dtype`.

Options of the model.

- `default_dtype`: numerical precision, `float64` or `float32`. `float64` is recommended for relaxations; `float32` is faster and needs less memory.
- `head`: head of the model, required for the models trained on several levels of theory. For MACE-MH-1, for example, `head: omat_pbe`.

The options `device`, `compute_forces`, `compute_stress` and `enable_cueq` are set by XInterface: the calculations run on the GPU, with cuEquivariance.

#### `fmax`

*Type:* number, in eV/Å. *Default:* `0.01`.

Convergence threshold of a relaxation: largest force allowed on any atom.

#### `maxsteps`

*Type:* integer. *Default:* `500`.

Maximum number of steps of a relaxation.

### Choice of the model

The table lists the foundation models available from [mace-foundations](https://github.com/ACEsuit/mace-foundations), and whether the dispersion correction described below can be added.

| Model | Reference data | Licence | Dispersion correction |
|---|---|---|---|
| MACE-MP-0a, MACE-MP-0b3 | MPtrj, PBE+U | MIT | yes |
| MACE-MPA-0 | MPtrj and sAlex, PBE+U | MIT | yes |
| MACE-OMAT-0 | OMat24, PBE+U | ASL | yes |
| MACE-MATPES-PBE-0 | MatPES, PBE | ASL | yes |
| MACE-MATPES-r2SCAN-0 | MatPES, r²SCAN | ASL | no |
| MACE-MH-1 | several data sets, one head for each | ASL | with the heads `omat_pbe` and `oc20_usemppbe` |
| MACE-OFF23, MACE-OMOL-0 | molecules, ωB97M with dispersion | ASL | no |

The accuracy of a model for the interface of interest must be assessed by the user, for example by comparison with density functional theory.

### `mlip.dispersion`

Optional DFT-D3 correction, with Becke-Johnson damping, two-body terms and the parameters of the PBE functional. It must be used only with models trained on PBE or PBE+U data that do not already include dispersion.

#### `parameters`

*Type:* absolute path. *Required* in this section.

File of the reference coefficients of DFT-D3. It is generated once, on a machine connected to the internet, with the Python interpreter of the MACE environment. From the directory of the XInterface source code:

```bash
python -I xinterface/engines/mlip/d3_tables.py /path/to/dftd3_parameters.pt
```

```yaml
mlip:
  dispersion:
    parameters: /path/to/dftd3_parameters.pt
```

## `cluster`

Commands, jobscripts and resources of the jobs submitted to the scheduler.

#### `scheduler`

*Type:* string. *Default:* `slurm`.

Batch scheduler of the cluster: `slurm`, `pbs`, `torque`, `lsf`, `sge`, `htcondor` or `condor`.

#### `run_command`

*Type:* string. *Required.*

Command that runs the calculations inside a job.

- With `engine: qe`, the command that starts `pw.x`, without the input file: `mpirun -np 4 pw.x -nk 2`. The number of processes must agree with the resources requested in `calculations`.
- With `engine: mlip-torchsim`, the path of the Python interpreter of the MACE environment: `/path/to/venvs/mace/bin/python`.

#### `pp_command`

*Type:* string. *Required* for the step `charge`.

Command that starts `pp.x`, without the input file: `mpirun -np 4 pp.x`.

#### `calculations`

*Type:* text. *Required.*

Jobscript of the calculations, used by the steps `pes`, `pes_scf`, `adhesion`, `ppes` and `charge`. The text follows the character `|` and is indented with respect to the key. It contains:

- the resources of the job, that is, the directives of the scheduler (`#SBATCH` with Slurm);
- the modules and the variables required by Quantum ESPRESSO;
- the activation of the XInterface environment.

It must not contain the command that runs `pw.x`, which is added automatically, nor the walltime, which is set in [`cluster.steps`](#clustersteps). With Slurm, the `#SBATCH` directives must precede the first command.

#### `analysis`

*Type:* text. *Default:* the text of `calculations`.

Jobscript of the steps that only process data: `match`, `plotpes`, `plotpes_scf` and `shear`. They run in Python on one node, and need memory rather than GPUs. The text must activate the XInterface environment.

#### `groups`

*Type:* integer. *Default:* none.

Number of jobs among which the calculations of a step are distributed. With `1`, the calculations run one after the other in a single job. The value applies to the steps without their own `groups` in [`cluster.steps`](#clustersteps). With MACE, `1` is recommended, since one job computes all the structures of a step in the same batch.

#### `max_jobs`

*Type:* integer. *Default:* no limit.

Maximum number of jobs of the run in the queue at the same time. It is useful when the queue limits the number of jobs of each user.

#### `max_walltime`

*Type:* `HH:MM:SS`. *Default:* `24:00:00`.

Longest walltime allowed by the cluster. A calculation interrupted by the time limit is repeated with a longer walltime, which never exceeds this value.

#### `polling_interval`

*Type:* integer, in seconds. *Default:* `1800`.

Time between two consecutive checks of the jobs. A shorter interval reduces the delay between the steps and increases the number of requests to the scheduler.

#### `max_seconds_margin`

*Type:* integer, in seconds. *Default:* `600`.

Time reserved at the end of each job, so that `pw.x` can stop and write the files needed to restart. It must be shorter than the walltime of the steps.

#### `job_report_wait`

*Type:* integer, in seconds. *Default:* `3600`.

Time during which a submitted job that is not yet reported by the scheduler is still waited for. After it, the job is listed by `xinterface status` among those that need attention.

### `cluster.steps`

Resources of each step. Each entry has the name of a step and contains the following keys.

```yaml
cluster:
  steps:
    match: {walltime: 00:30:00, submit_options: [--qos=debug]}
    pes: {walltime: 12:00:00, groups: 6}
    shear: {walltime: 02:00:00}
```

#### `walltime`

*Type:* `HH:MM:SS`. *Default:* `24:00:00`.

Walltime of each job of the step.

#### `groups` { #step-groups }

*Type:* integer. *Default:* the value of [`cluster.groups`](#groups).

Number of jobs of the step. It is accepted only for the steps that perform calculations: `pes`, `pes_scf`, `adhesion`, `ppes` and `charge`.

#### `submit_options`

*Type:* list of strings. *Default:* none.

Options passed to the submission command of the scheduler, for example the queue. They take precedence over the directives of the jobscript.

### `cluster.engines`

Use of the GPU by MACE. The keys are written under `mlip-torchsim`. They do not affect the results.

```yaml
cluster:
  engines:
    mlip-torchsim: {max_active: 16, max_atoms: 4000}
```

#### `max_active`

*Type:* integer. *Default:* all the calculations of the job.

Maximum number of structures computed at the same time.

#### `max_atoms`

*Type:* integer. *Default:* no limit.

Maximum number of atoms evaluated in one call of the model. If the memory of the GPU is exhausted, the batch is automatically divided.

## Generation of a single input

The command [`xinterface gen`](cli.md#gen) generates the input of one `pw.x` calculation from a structure file. Its configuration file contains the section `structure` in place of `interface`, together with the [species](#species-and-pseudopotentials), [`kpoints`](#kpoints) and [`qe`](#qe). In this case `calculation` (`scf` or `relax`), `prefix`, `outdir`, `title`, `restart_mode` and `max_seconds` are given by the user in `qe.control`, and `version` is optional. A complete template is available in [`examples/single_input.yaml`](https://github.com/vitofod/XInterface/blob/main/examples/single_input.yaml).

```yaml
structure:
  file: slab.cif
  constraints:
    overrides:
      - {atoms: [1, 2, 3, 4], if_pos: [0, 0, 0]}

generation:
  file_prefix: slab.pwi
```

### `structure`

#### `file` { #structure-file }

*Type:* path. *Required.*

Structure file, in one of the [formats of the slabs](#file) or in plain XYZ.

#### `format`

*Type:* string. *Default:* `auto`.

Format of the file: `auto`, which recognises it from the name, `cif`, `xyz`, `extxyz`, `pwi`, `pwo`, `poscar` or `json`.

#### `frame`

*Type:* integer. *Default:* `0`.

Structure to be read from a file that contains several, counted from 0.

#### `cell.source`

*Type:* string. *Default:* `file`.

- `file`: the cell is read from the structure file.
- `config`: the cell is given in `cell.vectors`. It is needed for plain XYZ files.

#### `cell.vectors`

*Type:* three vectors, in Å. *Default:* none.

Cell vectors, for example `[[4.0, 0, 0], [0, 4.0, 0], [0, 0, 20.0]]`.

#### `constraints.read_from_file`

*Type:* boolean. *Default:* `true`.

- `true`: the constraints on the atoms contained in the structure file are used.
- `false`: they are ignored.

#### `constraints.default_if_pos`

*Type:* list of three integers. *Default:* `[1, 1, 1]`.

Constraint of the atoms for which none is given. Each component is `1` if the atom can move along x, y or z, and `0` if it is fixed.

#### `constraints.overrides`

*Type:* list. *Default:* empty.

Constraints of individual atoms, counted from 1. They take precedence over those of the file.

#### Other keys

The keys `xyz_units` and `cell.units` accept only `angstrom`, and `preserve_atom_order` and `preserve_species_labels` accept only `true`. They can be omitted.

### `generation`

#### `file_prefix`

*Type:* string. *Default:* `input.pwi`.

Name of the generated input. The structure is also written in a file with the same name and the extension `.extxyz`.

#### `overwrite`

*Type:* boolean. *Default:* `false`.

- `true`: existing files are replaced.
- `false`: existing files are kept and an error is reported.

#### Other keys { #generation-other-keys }

The keys `atomic_positions_units` and `cell_parameters_units` accept only `angstrom`. They can be omitted.
