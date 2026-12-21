# Charge displacement

The `charge` step compares the bonded interface with its two fragments **at the same positions and in the same cell**. It follows `adhesion` and requires Quantum ESPRESSO. An isolated slab relaxed independently has a different reference geometry.

## Set the reference

```yaml
interface:
  charge:
    site: min_site
    operations: ["-", "-"]
```

Merge this block into the existing `interface` mapping. Choose `min_site` or `max_site`. The default operations give **Δρ = ρinterface − ρbottom − ρtop**. Each sign applies to the next fragment in that order. Positive Δρ is electron accumulation.

## Keep the density files

For each of three static calculations the worker runs `pp.x` after `pw.x` in the same job. Set `cluster.pp_command` to the launcher for `pp.x`. Allow time for both commands. The generated `input.ppi` requests the total electron density with `plot_num = 0` and `spin_component = 0`.

Use a `qe.control.disk_io` mode that saves the density, for example `low`. Preparation rejects these combinations.

| Expected QE | Rejected values |
| --- | --- |
| 7.1.x or 7.2.x | `nowf`, `none` |
| 7.3.x | `minimal`, `none` |
| Other or unknown | `nowf`, `minimal`, `none` |

Check `output.ppo` and `density.filplot` for each latest attempt. A valid SCF energy alone cannot establish that the charge step succeeded. The three grids, cells and energy models must be compatible. Preserve the density files for analysis and verification.

## Read the profile

Open `charge/charge_regular_min_site.output` for the default site and slab type. The contact plane is at **z = 0**. At each z, compare the plane-averaged densities with their difference. The cube file contains the spatial data.

The reported scalar for each region is the integral of the **absolute value of the planar average** of Δρ over z, divided by that region's width. It has units of e/Å³. It measures redistribution and cannot give a signed number of transferred electrons.
