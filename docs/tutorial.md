# Tutorial

This tutorial describes a complete calculation with XInterface, from the structure of a slab to the final results. The system is the interface between two Ni(111) surfaces, studied with Quantum ESPRESSO on a cluster with the Slurm scheduler. It is small enough to be completed in a few hours: the interface contains 32 atoms, and the workflow consists of 31 calculations.

At the end of the tutorial the following quantities are available: the potential energy surface, the shear strength, the adhesion energy, the perpendicular PES with its UBER fit and the charge displacement.

## Requirements

- XInterface [installed](installation.md) on the cluster
- Quantum ESPRESSO 7.1, 7.2 or 7.3, with `pw.x` and `pp.x`
- The pseudopotential `Ni.pbe-n-rrkjus_psl.0.1.UPF`, from the PSlibrary

The input files are provided in the directory [`examples/ni_ni`](https://github.com/vitofod/XInterface/tree/main/examples/ni_ni) of the source code.

## Step 1: create the run

Activate the environment of XInterface and create a directory for the run on the parallel file system. Replace `<XInterface>` with the path of the source code.

```bash
source ~/venvs/xinterface/bin/activate
mkdir -p run/Ni_Ni
cd run/Ni_Ni
cp <XInterface>/examples/ni_ni/* .
```

The directory contains two files:

- `Ni_111_2x2.pwi`, the structure of a relaxed Ni(111) slab with four layers and 16 atoms;
- `config.yaml`, the configuration file.

## Step 2: edit the configuration file

Open `config.yaml`. The interface is defined by two slabs. Since both surfaces are Ni(111), the same file is used twice:

```yaml
interface:
  slabs:
    - file: Ni_111_2x2.pwi
      id: Ni111
      miller: [1, 1, 1]
      bulk_modulus: 173.8
    - file: Ni_111_2x2.pwi
      id: Ni111
      miller: [1, 1, 1]
      bulk_modulus: 173.8
```

The parameters of the calculations are already set. The following values depend on the cluster and must be modified.

| Key | Value |
|---|---|
| `pseudo_dir` | Directory that contains the pseudopotential |
| `qe.version` | Version of Quantum ESPRESSO |
| `cluster.run_command` | Command that runs `pw.x` |
| `cluster.pp_command` | Command that runs `pp.x` |
| `cluster.calculations` | Jobscript of the calculations: account, partition, resources, modules and environment of XInterface |
| `cluster.analysis` | Jobscript of the analyses: account, partition, resources and environment of XInterface |
| `cluster.steps` | Walltime of each step |

The jobscript of the example requests one node with four GPUs and four MPI processes, in agreement with `mpirun -np 4`. For a version of Quantum ESPRESSO without GPU support, remove the line `--gres`, adapt the resources and increase the walltimes. The meaning of every key is given in [Configuration file](configuration.md).

!!! note
    The cutoffs, the density of k-points and the smearing of the example are chosen to limit the computational cost. For research purposes their convergence must be verified.

## Step 3: check the configuration

```bash
xinterface check
```

The command prints a summary of the run and lists the values still to be replaced:

```text
Settings: config.yaml
Interface workflow, system Ni111_Ni111
...
Placeholders: pseudo_dir, cluster.calculations line 8: <account>, ...
```

Repeat the command until the last line is `Placeholders: none`.

## Step 4: match the slabs

It is advisable to examine the geometry of the interface before starting the calculations. In `config.yaml`, select only the first step:

```yaml
interface:
  steps: [match]
```

and start the workflow:

```bash
xinterface start
```

One short job is submitted. Its state is shown by

```bash
xinterface status
```

When `match` is `completed`, read the summary of the interface:

```bash
cat systems/Ni111_Ni111/match/match.output
```

The main part of the file is reported below.

```text
# cell                        a           b       gamma         area  cells  atoms
  top_supercell        4.989620    4.989609   60.000059    21.560799      1     16
  bottom_supercell     4.989620    4.989609   60.000059    21.560799      1     16
  interface            4.989620    4.989609   60.000059    21.560799            32
#
# slab                      a_%         b_%   gamma_deg       area_%
  top                   +0.0000     +0.0000     +0.0000      +0.0000
  bottom                +0.0000     +0.0000     +0.0000      +0.0000
#
# Calculations of pw.x: 4 in pes and as many in pes_scf, one per lateral shift.
```

The two slabs are identical, so that no strain is applied. The 48 high-symmetry positions of the cell are reduced to four inequivalent lateral shifts:

| Shift | Arrangement of the two surfaces |
|---|---|
| `ontop_1-ontop_1` | Atoms on top of atoms |
| `ontop_1-bridge_1` | Atoms on top of bridge sites |
| `ontop_1-hollow_1` | Atoms on top of hollow sites |
| `bridge_1-hollow_1` | Bridge sites on top of hollow sites |

For two different materials, verify in this file that the strain and the number of atoms are acceptable.

## Step 5: run the complete workflow

Restore all the steps in `config.yaml`:

```yaml
interface:
  steps: [match, pes, pes_scf, plotpes, plotpes_scf, shear, adhesion, ppes, charge]
```

and start the workflow again:

```bash
xinterface start
```

No other command is necessary. XInterface executes all the steps, from the preparation of the inputs to the final figures, and stops when every result is available. The matching is already completed and is not repeated. The connection to the cluster can be closed during the execution.

The calculations performed by each step are the following.

| Step | Calculations | Description |
|---|---|---|
| `pes` | 4 | Relaxation along z, for each lateral shift |
| `pes_scf` | 4 | Static calculation, for each lateral shift |
| `plotpes`, `plotpes_scf` | – | Interpolation of the two PES |
| `shear` | – | Minimum energy paths and shear strength |
| `adhesion` | 4 | Relaxation of the two slabs and of the interface at the sites of lowest and highest energy |
| `ppes` | 16 | Static calculation, for each distance between the slabs |
| `charge` | 3 | Charge density of the interface and of the two slabs |

With one node and four GPUs for each job, the longest job requires about 20 minutes, and the whole workflow is completed in about two and a half hours, excluding the waiting times in the queue.

## Step 6: monitor the run

```bash
xinterface status
```

When the run is finished, all the steps are completed:

```text
Steps (state saved <time>)
  match       completed  <time>
  pes         completed  <time>  calculations: 4 completed
  pes_scf     completed  <time>  calculations: 4 completed
  plotpes     completed  <time>
  plotpes_scf completed  <time>
  shear       completed  <time>
  adhesion    completed  <time>  calculations: 4 completed
  ppes        completed  <time>  calculations: 16 completed
  charge      completed  <time>  calculations: 3 completed
```

Calculations that are interrupted by the time limit or do not converge are repeated automatically. If an intervention is required, `status` reports the calculation and the reason: see [Convergence and failures](qe_status.md).

## Step 7: analyse the results

The results are contained in `systems/Ni111_Ni111/`, in one directory for each step. The values given below were obtained with Quantum ESPRESSO 7.2. Small differences are expected with other versions or computers.

### Potential energy surface

The file `plotpes/pes_Ni111-Ni111.png` shows the PES relaxed along z. The energy is given with respect to the minimum.

![Potential energy surface of the Ni(111)/Ni(111) interface, relaxed along z](figures/ni_ni/plotpes.png){ width="520" }

The maxima correspond to the shift `ontop_1-ontop_1`, in which the atoms of the two surfaces face each other. The minima correspond to `ontop_1-hollow_1`, in which the atoms of one surface occupy the hollow sites of the other, as in the bulk crystal. The corrugation is 1.16 J/m².

The static PES is shown in `plotpes_scf/pes_Ni111-Ni111.png`. Its corrugation is larger, since the distance between the slabs cannot adapt to the lateral shift.

![Static potential energy surface of the Ni(111)/Ni(111) interface](figures/ni_ni/plotpes_scf.png){ width="520" }

### Shear strength

The minimum energy paths are drawn on the PES in `shear/mep_Ni111-Ni111.png`.

![Minimum energy paths on the potential energy surface](figures/ni_ni/shear_mep.png){ width="520" }

The energy and the shear stress along the paths are shown in `shear/mep_profile_Ni111-Ni111.png`.

![Energy and shear stress along the minimum energy paths](figures/ni_ni/shear_profile.png){ width="520" }

The paths connect adjacent minima through the bridge positions and avoid the maxima. The energy barrier is 0.23 J/m². The shear strength is the maximum of the stress, and is reported in `shear/shear.output`:

```text
# string     shear_strength_GPa    nstep          tol
  bs_line          5.4251440045      285   9.6959e-09
  x                5.4251436189      298   9.4874e-09
  y                5.4275195922      395   9.9032e-09
```

The three initial paths give the same value, 5.4 GPa. They are converged, since the number of steps is lower than `nstepmax`. A warning reports that the cell is not square, as explained in [Shear strength](interface.md#shear).

### Adhesion energy

The file `adhesion/adhesion_regular.output` contains the adhesion energy at the two sites:

```text
# site      high_symmetry     adhesion_eV   adhesion_Jm2 separation_Jm2  distance_A
  min_site  ontop_1-hollow_1    -5.04299242    -3.74743271     3.74743271    2.048657
  max_site  ontop_1-ontop_1    -3.48270011    -2.58798413     2.58798413    2.344958
#
# Corrugation (highest site minus lowest site): 1.56029231 eV, 1.15944859 J/m^2
```

The work of separation of the most stable configuration is 3.75 J/m², at a distance of 2.05 Å between the slabs, close to the interlayer distance of bulk nickel along [111].

### Perpendicular PES

The file `ppes/ppes_regular_min_site_Ni111-Ni111.png` shows the energy of the interface as a function of the distance between the slabs, with respect to the isolated slabs.

![Perpendicular potential energy surface and UBER fit](figures/ni_ni/ppes.png){ width="520" }

The depth of the curve is comparable with the work of separation. The interaction becomes negligible at a distance of about 5 Å. The parameters of the UBER fit are reported in `ppes/ppes_regular_min_site.output`:

```text
#   g = 4.97725112 eV per cell (3.69858055 J/m^2), l = 0.45600097 angstrom, s0 = 0.04032494 angstrom
```

!!! note
    The figure and the parameters shown here were obtained with a list of displacements different from that of the example. The parameters computed with the example may therefore differ slightly.

### Charge displacement

The file `charge/charge_regular_min_site_Ni111-Ni111.png` shows the planar average of the charge displacement along z. The origin is the contact plane, and the region between the slabs is shaded.

![Planar average of the charge displacement along z](figures/ni_ni/charge.png){ width="520" }

The electronic charge accumulates at the centre of the interface and is depleted close to the surface atoms, as expected for a metallic bond. The integrated value, reported in `charge/charge_regular_min_site.output`, is 0.0154 e/Å³. The three-dimensional distribution is contained in the file `.cube`, which can be opened with VESTA or OVITO.

## Step 8: explore the results in the browser

The results can be visualised on a personal computer on which XInterface is installed. Copy the database and open it:

```bash
mkdir -p Ni_Ni
rsync -a <user>@<cluster>:<path>/run/Ni_Ni/database Ni_Ni/
xinterface view Ni_Ni
```

Then visit <http://localhost:5000>. The pages are described in [Local database](database.md).

## Next steps

- To study another interface, create a new run with different slabs and repeat the procedure. The directory [`examples/fe3c_ni`](https://github.com/vitofod/XInterface/tree/main/examples/fe3c_ni) contains the configuration of an interface between two different materials.
- To compute the perpendicular PES and the charge displacement at the site of highest energy, see [How to](how-to.md#compute-both-sites).
- To execute the steps manually, see [Running one step at a time](user_guide.md#running-one-step-at-a-time).
- To use a machine-learned potential, see [How to](how-to.md#use-a-mace-potential).
