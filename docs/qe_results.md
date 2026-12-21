# Energies and units

Read the [convergence checks](qe_status.md) first. Use a single compatible model for all energies in a difference. QE writes energies in Ry. XInterface reports total energies in eV per cell and normalizes interface quantities by the in-plane area.

| Quantity | Unit | Interpretation |
| --- | --- | --- |
| `energy`, `energy_per_atom` | eV | Total cell energy or that value divided by atom count |
| `density` in structure results | g/cm³ | Mass density of the cell, including vacuum |
| QE `stress` | kbar | Tensor with the sign printed by `pw.x`, when available |
| Total and absolute magnetization | μB per cell | Compare magnetic states as well as energies |
| PES differences and adhesion | J/m² | Energy difference per interface area |
| Shear strength | GPa | Maximum shear stress along a path |
| [Charge displacement](qe_charge.md) | e/Å³ | Difference in electron number density |

## Lateral surface and shear

For a sampled point *i*, the relative surface energy is **(Eᵢ − Eₘᵢₙ) / A**. The map uses this reference. The raw grid in `system.json` also contains total energies. Do the subtraction before comparing cells. One eV/Å² is approximately 16.02 J/m².

`plotpes` interpolates the sampled points and their symmetry equivalents. The shear analysis follows three strings on the relaxed surface. Read the converged paths, energy profiles and maximum stresses together. The slope along a path matters as well as the height of the barrier.

## Adhesion and separation

Subtract the two relaxed free-slab energies from the relaxed interface energy and divide by the common in-plane area.

**E<sub>adh</sub> / A = (E<sub>interface</sub> − E<sub>bottom</sub> − E<sub>top</sub>) / A**

Negative adhesion indicates binding for these references. The reported work of separation has the opposite sign. Corrugation in the adhesion table is the difference between the high-site and low-site interface energies, normalized by area. Check [which atoms relaxed](structures.md#which-atoms-move) before comparing it with the PES range.

## Perpendicular scan

In `ppes`, negative shifts compress the contact. Positive shifts open it. Distinguish the references used in the output.

- `energy_eV` gives the total energy of a rigidly shifted cell.
- `adhesion_Jm2` starts from the adhesion energy at the selected site and adds the change relative to shift zero per area. Without zero this column is `nan`.
- `separated_Jm2` references the two isolated adhesion slabs. Incompatible reference models leave this column unavailable.
- The optional UBER fit uses shifts ≥ 0. Read `g` as a depth in eV per cell, `l` as a length and `s0` as a shift in Å. Compare the area-normalized fit with separation work only after checking the fit range and reference.

A different total or absolute magnetization at two sites can indicate different electronic states. Investigate such warnings before interpreting the energy difference as a mechanical effect.
