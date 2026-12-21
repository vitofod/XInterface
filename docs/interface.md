# Workflow steps

The workflow of XInterface characterises an interface between two solid surfaces in a sequence of steps. The two slabs are first matched into a common cell. The energy is then sampled as a function of their relative position, both parallel and perpendicular to the interface, and the adhesive, tribological and electronic properties are derived from the calculated energies, structures and charge densities.

The steps to be executed are selected with [`interface.steps`](configuration.md#steps). Their dependencies are shown below.

```mermaid
flowchart LR
    match --> pes --> plotpes --> shear
    match --> pes_scf --> plotpes_scf
    pes --> adhesion
    pes_scf -.-> adhesion
    adhesion --> ppes
    adhesion --> charge
```

| Step | Quantity | Calculations | Atoms that move |
|---|---|---|---|
| [`match`](#match) | Commensurate cell, strain, lateral shifts | none | |
| [`pes`](#pes) | Interface energy at the lateral shifts, at the equilibrium distance | one relaxation for each shift | along z |
| [`pes_scf`](#pes) | Interface energy at the lateral shifts, at a fixed distance | one single-point calculation for each shift | none |
| [`plotpes`](#plotpes), [`plotpes_scf`](#plotpes) | Continuous potential energy surface | none | |
| [`shear`](#shear) | Minimum energy paths, shear strength | none | |
| [`adhesion`](#adhesion) | Adhesion energy, work of separation, corrugation | 4 relaxations | [see below](#adhesion) |
| [`ppes`](#ppes) | Energy as a function of the separation, UBER fit | one single-point calculation for each displacement (16 by default) | none |
| [`charge`](#charge) | Charge displacement | 3 single-point calculations | none |

The calculations of a step are independent of each other and can run at the same time, as described in [Parallel execution of the calculations](user_guide.md#parallel-execution-of-the-calculations). All the calculations of a run use the same parameters and, with Quantum ESPRESSO, the same grid of k-points, so that their energies can be compared.

The results of each step are written in `systems/<system>/<step>/`. In the names of the files, `<name>` is the name of the interface, for example `Ni111-Ni111`. The figures are provided in PNG format, at 600 dpi, and in PDF format, with the width of one column of a journal article. Examples of all the results are discussed in the [tutorial](tutorial.md).

## Interface matching { #match }

The step `match` constructs a cell common to the two slabs. The supercells of the two surfaces are compared with the algorithm of Zur and McGill [1], and the pair with the smallest area within the tolerances is selected. Both slabs are then strained to an average cell, weighted by their bulk moduli, so that the stiffer material is strained less. The slab whose formula and Miller indices come first in alphabetical order is placed on top.

The high-symmetry points of the two facing surfaces (on-top, bridge and hollow) are subsequently identified. Each combination of a point of the bottom surface with a point of the top surface defines a lateral shift, for example `ontop_1-hollow_1`. The combinations equivalent by symmetry are grouped, so that only the inequivalent shifts are calculated.

**Calculations.** None.

**Output.** The file `match.output` contains the parameters requested and used, the cells of the slabs, the strain, the number of atoms, the lateral shifts and, with `kpoints: auto`, the grid of k-points. The structure of the interface is written in `interface.extxyz` and `interface.json`.

**Configuration.** [`interface.inter_params`](configuration.md#interfaceinter_params), [`set_bm`](configuration.md#set_bm).

The following values should be examined before proceeding, since XInterface sets no limit on the strain:

- the strain of the in-plane vectors, of the angle between them and of the area, for each slab;
- the number of atoms of the interface, which determines the cost of each calculation;
- the number of lateral shifts, which is the number of calculations of `pes` and of `pes_scf`.

An excessive strain can be reduced by increasing `max_area` or by lowering the tolerances. If the interface is too large, reduce `max_area`.

## Potential energy surface { #pes }

The potential energy surface (PES) describes the energy of the interface as a function of the lateral position of the top slab. It is sampled at the inequivalent shifts found by `match`. Two steps are available, which can be executed independently of each other:

- `pes` relaxes the atoms along z at each shift, with the lateral positions fixed. Hydrogen atoms are free to move in all directions. The equilibrium distance is therefore determined for each shift.
- `pes_scf` computes the energy of the unrelaxed structures, at the distance given by [`interface_distance`](configuration.md#interface_distance). It is less demanding, and can use slabs reduced to the layers closest to the interface.

**Calculations.** One relaxation (`pes`) or one single-point calculation (`pes_scf`) for each lateral shift.

**Output.** Energy and structure of each shift, in the directories of the calculations `pes/<shift>/` and `pes_scf/<shift>/`. The shifts of lowest and highest energy are used by `adhesion`.

**Configuration.** [`interface.pes_scf`](configuration.md#interfacepes_scf), [`interface_distance`](configuration.md#interface_distance).

## Interpolation of the PES { #plotpes }

The steps `plotpes` and `plotpes_scf` interpolate the energies obtained by `pes` and `pes_scf`, respectively, over the whole cell. Each energy is assigned to all the equivalent positions, which are replicated periodically and interpolated with radial basis functions (thin-plate spline). The energies are expressed in J/m², with respect to the minimum.

**Calculations.** None.

**Output.**

| File | Content |
|---|---|
| `pes_<name>.png`, `.pdf` | Map of the PES |
| `pes_<name>_points.png` | The same map, with the positions used for the interpolation |

**Configuration.** No specific parameters.

The memory required increases with the square of the number of positions in the cell, and therefore with the area of the interface. As an indication, a Ni(111)/Ni(111) interface with 76 distinct positions requires 1.3 GiB and 2 minutes, and a Fe(110)/Ni(111) interface with 258 positions requires 11 GiB and 7 minutes. The resources are set in [`analysis`](configuration.md#analysis) and in the walltime of the step.

## Shear strength { #shear }

The step `shear` determines the minimum energy paths for the sliding of the top slab on the PES relaxed along z, and the resistance to sliding along them. The paths are obtained with the zero-temperature string method [2, 3], starting from three initial paths: the straight line along which the maximum slope of the PES is lowest (`bs_line`) and the directions x and y. The shear strength is the maximum absolute value of the derivative of the energy per unit area, \(E\), with respect to the length \(s\) along the path:

\[
\tau = \max_s \left| \frac{\mathrm{d}E}{\mathrm{d}s} \right|
\]

**Calculations.** None.

**Output.**

| File | Content |
|---|---|
| `shear.output` | Shear strength of each path, in GPa, convergence of the string method and profile along the path |
| `mep_<name>.png`, `.pdf` | Paths drawn on the PES |
| `mep_profile_<name>.png`, `.pdf` | Energy and shear stress along the paths |

**Configuration.** [`interface.shear`](configuration.md#interfaceshear), [`interface.shear.mep`](configuration.md#interfaceshearmep).

Two aspects should be considered in the analysis of the results:

- A path that does not converge within `nstepmax` steps is reported with a warning in `shear.output`, and its shear strength is not reliable. The cause is usually an irregular PES, for example because the calculations converged to different magnetic states.
- The initial paths are defined for a square cell with its sides along x and y. For other cells a warning is reported, and the three shear strengths should be compared.

The step can require from a few minutes to several hours, depending on the number of positions and on the PES.

## Adhesion energy { #adhesion }

The step `adhesion` computes the energy gained when the two surfaces are brought into contact. It is evaluated at the lateral shifts of lowest and of highest energy of the PES selected in the configuration:

\[
E_\mathrm{adh} = \frac{E_\mathrm{interface} - E_\mathrm{bottom} - E_\mathrm{top}}{A}
\]

where \(A\) is the area of the cell. The adhesion energy is negative if the interface is stable. The work of separation is its opposite, \(W_\mathrm{sep} = -E_\mathrm{adh}\), and the corrugation is the difference between the energies of the interface at the two shifts.

**Calculations.** Four relaxations in the same cell.

| Calculation | Structure | Relaxed coordinates |
|---|---|---|
| `bot_slab` | Isolated bottom slab | all |
| `top_slab` | Isolated top slab | all |
| `interface_min` | Interface at the shift of lowest energy | all |
| `interface_max` | Interface at the shift of highest energy | z only |

**Output.** The file `adhesion_<type>.output` contains the total energies and, for each of the two shifts, the adhesion energy in eV and in J/m², the work of separation and the distance between the slabs, followed by the corrugation.

**Configuration.** [`interface.adhesion`](configuration.md#interfaceadhesion).

With `pes: pes` the relaxations start from the structures relaxed along z. With `pes: pes_scf` and `type: regular` the complete slabs are placed at the selected shifts, at a distance of 2 Å.

## Perpendicular PES { #ppes }

The step `ppes` computes the energy of the interface as a function of the distance between the slabs. The top slab is displaced rigidly along z from the interface relaxed by `adhesion`, at the site of lowest or of highest energy.

The curve can be fitted with the universal binding energy relation (UBER) [4]:

\[
E(x) = g \left[ 1 - \left( 1 + \frac{x - s_0}{l} \right) \mathrm{e}^{-(x - s_0)/l} \right]
\]

where \(x\) is the displacement, \(g\) is the depth of the curve, \(l\) its characteristic length and \(s_0\) the position of the minimum. The energies are referred to the lowest value among the fitted points, and only the displacements that are zero or positive are fitted.

**Calculations.** One single-point calculation for each displacement.

**Output.**

| File | Content |
|---|---|
| `ppes_<type>_<site>.output` | Energy of each displacement and parameters of the fit |
| `ppes_<type>_<site>_<name>.png`, `.pdf` | Energy as a function of the distance |

The table contains the following columns.

| Column | Content |
|---|---|
| `shift` | Displacement from the relaxed interface, in Å |
| `distance` | Distance between the slabs, in Å |
| `energy_eV`, `energy_Jm2` | Total energy |
| `adhesion_Jm2` | Energy referred to the relaxed interface, whose value is the adhesion energy |
| `separated_Jm2` | Energy with respect to the two isolated slabs |

**Configuration.** [`interface.ppes`](configuration.md#interfaceppes).

The displacement `0` should be included in the list. Without it `adhesion_Jm2` is not defined, and \(g\) is underestimated if none of the fitted points is close to the minimum.

## Charge displacement { #charge }

The step `charge` computes the redistribution of the electronic charge caused by the formation of the interface:

\[
\Delta\rho = \rho_\mathrm{interface} - \rho_\mathrm{bottom} - \rho_\mathrm{top}
\]

The three densities are calculated in the same cell, with the atoms of the slabs in the positions that they occupy in the interface relaxed by `adhesion`. The difference is averaged over the planes parallel to the interface, and its absolute value is integrated along z over the region between the two slabs and divided by the width of the region.

**Calculations.** Three single-point calculations with `pw.x`, each followed by `pp.x`. The step is not available with MACE.

**Output.**

| File | Content |
|---|---|
| `charge_<type>_<site>.output` | Integrated charge displacement, in e/Å³, and planar averages along z |
| `charge_<type>_<site>_<name>.png`, `.pdf` | Planar average of the charge displacement |
| `charge_<type>_<site>_<name>.cube` | Charge displacement in three dimensions, in e/bohr³, for programs such as VESTA and OVITO |

**Configuration.** [`interface.charge`](configuration.md#interfacecharge), [`pp_command`](configuration.md#pp_command).

## Files of a calculation

Each calculation has its own directory, `systems/<system>/<step>/<label>/`.

| File | Content |
|---|---|
| `structure_in.extxyz` | Initial structure |
| `structure_out.extxyz` | Final structure |
| `record.json` | State of the calculation and history of its executions |
| `input.pwi`, `output.pwo` | Input and output of `pw.x` |
| `trajectory.extxyz` | Structures of the relaxation, with `pw.x` |
| `input.json`, `result.json` | Input and output of MACE |
| `optimizer.log` | Energies and forces of the relaxation, with MACE |

## Magnetic systems

In spin-polarised calculations, the self-consistent cycle can converge to different magnetic states, whose energies are not comparable. XInterface compares the total and absolute magnetization of the calculations used in the PES, in the adhesion energy and in the charge displacement, and reports a warning when they differ by more than 10% and 0.5 μ~B~. In this case, examine the magnetizations and repeat the calculations with a different [`starting_magnetization`](configuration.md#starting_magnetization).

## References

1. A. Zur and T. C. McGill, *Lattice match: An application to heteroepitaxy*, [J. Appl. Phys. **55**, 378 (1984)](https://doi.org/10.1063/1.333084).
2. W. E, W. Ren and E. Vanden-Eijnden, *String method for the study of rare events*, [Phys. Rev. B **66**, 052301 (2002)](https://doi.org/10.1103/PhysRevB.66.052301).
3. W. E, W. Ren and E. Vanden-Eijnden, *Simplified and improved string method for computing the minimum energy paths in barrier-crossing events*, [J. Chem. Phys. **126**, 164103 (2007)](https://doi.org/10.1063/1.2720838).
4. J. H. Rose, J. Ferrante and J. R. Smith, *Universal binding energy curves for metals and bimetallic interfaces*, [Phys. Rev. Lett. **47**, 675 (1981)](https://doi.org/10.1103/PhysRevLett.47.675).
