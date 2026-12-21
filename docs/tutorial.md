# Complete tutorial

**Ni(111) on Ni(111) · Quantum ESPRESSO**

Find the most stable registry of two nickel surfaces, estimate the work to separate them, then examine how they slide and redistribute electrons. This example uses a preliminary geometry check followed by the full nine-step workflow.

For a workstation-only exercise, [preview the structures](how-to.md#preview-a-structure-without-submitting-jobs). The following run uses a Slurm cluster.

## 1. Create a run directory

Install the [YAML alpha](installation.md) on the shared filesystem. You need a working `pw.x` and `pp.x`, a Slurm allocation and `Ni.pbe-n-rrkjus_psl.0.1.UPF`. The reference calculation used QE 7.2. Start in the checkout. Set `RUN` to a new directory on your cluster's shared work filesystem.

```bash
export RUN="$HOME/Ni_Ni"
mkdir "$RUN"
cp examples/ni_ni/config.yaml examples/ni_ni/Ni_111_2x2.pwi "$RUN/"
cd "$RUN"
xinterface check
```

Both slab entries use the same four-layer, 16-atom structure. Its `.pwi` file supplies geometry and species. It is not a standalone simulation input.

## 2. Adapt the example

Open `config.yaml`. In the existing `interface` block, temporarily set **`steps: [match]`**. Leave the two slab entries in place. Keep `cluster.steps` intact for the second stage.

| Setting | What to check |
| --- | --- |
| `interface.slabs` | Both IDs are `Ni111` with Miller indices `[1, 1, 1]` and bulk modulus 173.8 GPa. |
| `interface.inter_params` | The initial separation is 2.2 Å and the starting area limit is 160 Å². |
| `pseudo_dir` and `pseudos` | Enter the actual directory of the Ni UPF and verify the filename. |
| `kpoints` | Keep `{kdens: 3}`. This slab file has no k-point card for `auto`. |
| `qe` | Set the installed version. The example uses spin polarization, 60 and 480 Ry cutoffs and 0.01 Ry smearing. |
| `cluster.calculations` and `cluster.analysis` | Replace all placeholders. Check the account, partition, environment and module setup in both scripts. |
| `cluster.run_command` and `cluster.pp_command` | Match the MPI tasks and GPU or CPU build to your allocation. Review every walltime. |

The supplied calculation script requests four GPUs. Its 30-minute walltimes and numerical parameters describe one setup. Adjust them for your hardware and convergence targets.

## 3. Check and submit the match

```bash
xinterface check
xinterface start --dry-run
```

Resolve every placeholder. Confirm that the dry run proposes **one** `match` analysis job. It stops before computing the geometry. On the login node, submit the first stage.

```bash
xinterface start
xinterface status
```

Repeat `xinterface status` until `match` is complete and the orchestrator has exited. Inspect the proposed geometry.

```bash
export SYS=systems/Ni111_Ni111
cat "$SYS/match/match.output"
```

| Checkpoint | Expected for these slabs |
| --- | --- |
| Cell | 32 atoms, area 21.560799 Å², no in-plane strain |
| Initial gap and vacuum | 2.2 Å and 15 Å |
| Lateral sites | 4 distinct shifts representing 48 symmetry-related positions |

If you see a different system, cell or number of sites, check the slab files and the matching parameters before proceeding.

## 4. Prepare and inspect the inputs

Restore the following line under `interface`. Keep the geometry and sampling settings unchanged.

```yaml
steps: [match, pes, pes_scf, plotpes, plotpes_scf, shear, adhesion, ppes, charge]
```

```bash
xinterface check
xinterface prepare pes_scf
xinterface prepare pes
grep -A1 K_POINTS "$SYS"/pes*/*/input.pwi
```

Expect four static and four relaxed inputs. Each should have `K_POINTS automatic` followed by `4 4 1 0 0 0`. Compare atom counts, spin, constraints and pseudopotential names before submitting.

The example has 16 perpendicular shifts including zero. Budget **31 initial `pw.x` calculations** (4 relaxed sites, 4 static sites, 4 adhesion relaxations, 16 separation points and 3 density calculations), plus 3 `pp.x` calls. The four analysis jobs include the match you just completed. Retries can increase cost.

## 5. Run and monitor

```bash
xinterface start
xinterface status --calcs
tail -n 30 orchestrator.log
```

The unchanged match is reused. The two surfaces can advance independently. Adhesion waits for the relaxed surface. Shear waits for its interpolation. Inspect the last saved state and the live scheduler before intervening. See [recovery](how-to.md#recover-a-run) if a calculation needs attention.

Once the run has finished, [copy the database to your workstation](database.md#open-a-copy). In **Structures**, filter on `step=pes` and open the lowest-energy row. Use **Calculations** to trace the interface back to its starting geometry.

## 6. Read the surface { #read-the-surface }

The figures and approximate values below come from an earlier QE 7.2 reference run with these Ni slabs. Use them to understand the output. They are illustrative, with no numerical acceptance threshold for another installation.

=== "Relaxed energy"

    ![Periodic energy above the minimum, blue at hollows and red at atop positions](figures/ni_ni/plotpes.png)

    Open `plotpes/pes_Ni111-Ni111.png`. Hollow sites are low in energy. Facing atoms directly above one another give maxima. Compare with `plotpes_scf/` to see the effect of normal relaxation.

=== "Sampled positions"

    ![Symmetry-related points used in the relaxed surface interpolation](figures/ni_ni/plotpes_points.png)

    The repeated points in the map come from four distinct calculations. The energy at symmetry-equivalent positions should agree.

=== "Sliding paths"

    ![Three minimum-energy paths over the relaxed surface](figures/ni_ni/shear_mep.png)

    Trace each path from minimum to minimum. The x and best-straight-line paths nearly coincide here.

=== "Shear profiles"

    ![Energy and shear stress as a function of distance along the three paths](figures/ni_ni/shear_profile.png)

    Read `shear/shear.output` for the converged strings. The peak stress was about 5.43 GPa along each path in this example.

## 7. Compare adhesion and separation

Read `adhesion/adhesion_regular.output`. Find the two isolated slab energies, then check the [sign and area normalization](qe_results.md#adhesion-and-separation) at each site.

| Site | Registry | Adhesion (J/m²) | Gap (Å) |
| --- | --- | ---: | ---: |
| Lowest | `ontop_1-hollow_1` | −3.7474 | 2.0487 |
| Highest | `ontop_1-ontop_1` | −2.5880 | 2.3450 |

The low site binds more strongly. The positive separation work there is about **3.75 J/m²**. The difference between sites is about **1.16 J/m²**.

Open `ppes/ppes_regular_min_site.output`. Check the zero-shift row before reading the fit. The supplied scan includes zero, unlike the earlier reference scan. Use the [PPES column definitions](qe_results.md#perpendicular-scan) to compare references. At zero, `adhesion_Jm2` should recover the selected site's adhesion energy.

## 8. Examine the charge

Open `charge/charge_regular_min_site.output` and its figure. Locate the contact at z = 0 and compare the interface density with the sum of its fragments.

<figure markdown>
![Planar electron density and its displacement across the nickel interface](figures/ni_ni/charge.png)
<figcaption>The density difference is evaluated with the fragments frozen in the geometry of the joined interface.</figcaption>
</figure>

Inspect the [definition of each integral](qe_charge.md#read-the-profile). Check the final electronic and ionic states, magnetic moments, model identity and the three density outputs. [Audit the run](run_report.md) and archive your exact settings before changing the system.
