# How to

This page collects short procedures for common tasks. The commands are executed in the directory of the run.

## Before the calculations

### Use a slab relaxed with Quantum ESPRESSO

Copy the output of the relaxation into the run and give it as the structure of the slab. The final structure is read, and the names of the pseudopotentials can be taken from the same file with `auto`:

```yaml
interface:
  slabs:
    - {file: Ni111.pwo, id: Ni111, miller: [1, 1, 1], bulk_modulus: 190}
    - {file: Fe110.pwo, id: Fe110, miller: [1, 1, 0], bulk_modulus: 170}

pseudos: {Ni: auto, Fe: auto}
```

### Examine the interface without a cluster

The matching requires neither a scheduler nor Quantum ESPRESSO, and can be executed on a personal computer:

```bash
xinterface analyse match
xinterface database
xinterface view
```

The strain and the number of calculations are reported in `systems/<system>/match/match.output`.

### Obtain a smaller or less strained interface

Modify [`interface.inter_params`](configuration.md#interfaceinter_params) and repeat the matching.

- To reduce the number of atoms, decrease `max_area`.
- To reduce the strain, increase `max_area` and decrease `max_length_tol` and `max_area_ratio_tol`.
- To exclude distorted cells, decrease `max_angle_tol`, for example to `0.02`.

```yaml
interface:
  inter_params: {max_area: 250, max_length_tol: 0.01, max_angle_tol: 0.02}
```

If no match is found within the tolerances requested, they are progressively enlarged. Verify the values used in `match.output`.

### Inspect the inputs before submission

After the matching, prepare a step without submitting it:

```bash
xinterface prepare pes
```

The inputs are written in `systems/<system>/pes/<label>/input.pwi`. For example, to read the grid of k-points:

```bash
grep -A1 K_POINTS systems/*/pes/*/input.pwi
```

### Generate the input of a single calculation

Write a configuration file, for example `slab.yaml`, with the section `structure`:

```yaml
structure:
  file: Ni_111_2x2.pwi
pseudo_dir: /path/to/pseudopotentials
pseudos: {Ni: Ni.pbe-n-rrkjus_psl.0.1.UPF}
starting_magnetization: {Ni: 0.5}
kpoints: 4 4 1
qe:
  version: 7.2
  control: {calculation: relax, prefix: Ni, outdir: OUT}
  system:
    ecutwfc: 60
    ecutrho: 480
    occupations: smearing
    smearing: mv
    degauss: 0.01
    nspin: 2
  electrons: {conv_thr: 1.0e-6}
generation:
  file_prefix: Ni.pwi
```

```bash
xinterface gen slab.yaml
```

The files `Ni.pwi` and `Ni.extxyz` are written in the same directory. The other options are described in [Generation of a single input](configuration.md#generation-of-a-single-input).

## Selection of the calculations

### Compute only the adhesion energy

List only the steps on which the adhesion depends. The static PES is the least demanding choice:

```yaml
interface:
  steps: [match, pes_scf, adhesion]
  adhesion: {pes: pes_scf}
```

### Add a step to a completed run

Add the step to `interface.steps` and start the workflow again. The completed steps are not repeated.

```bash
xinterface start
```

### Compute both sites

The steps `ppes` and `charge` consider one site at a time. When the site of lowest energy is completed, select the other one:

```yaml
interface:
  ppes: {site: max_site, fit: uber}
  charge: {site: max_site}
```

and execute `xinterface start`. The results of the two sites are written in different files.

### Add the UBER fit to existing calculations

Set `fit: uber` in `interface.ppes` and execute

```bash
xinterface analyse ppes
```

The calculations are not repeated.

### Reduce the cost of the static PES

Limit the calculation to the atomic layers closest to the interface:

```yaml
interface:
  pes_scf: {short: true, layers: [3, 3]}
```

### Use a MACE potential

Download the file of the [model](configuration.md#choice-of-the-model), select the engine and describe the model:

```yaml
interface:
  steps: [match, pes, plotpes, shear, adhesion, ppes]
  engine: mlip-torchsim

mlip:
  type: MACE
  path: /path/to/mace-omat-0-medium.model
  version: 0.3.17
  kwargs: {default_dtype: float64}

cluster:
  run_command: python
  groups: 1
```

The jobscript must request one GPU, on which all the calculations of a step run together. The step `charge` is not available. Use a different run for each method: the results obtained with Quantum ESPRESSO and with MACE cannot be combined.

### Include dispersion interactions

With Quantum ESPRESSO, set the correction in `qe.system`:

```yaml
qe:
  system: {vdw_corr: grimme-d3}
```

With MACE, give the path of the coefficients of the [DFT-D3 correction](configuration.md#mlipdispersion), prepared by the installation in the directory of the environment:

```yaml
mlip:
  dispersion: {parameters: /path/to/venvs/xinterface/share/xinterface/dftd3_parameters.pt}
```

## Execution on the cluster

### Select a different queue for one step

```yaml
cluster:
  steps:
    match: {walltime: 00:30:00, submit_options: [--qos=debug]}
```

### Limit the number of jobs in the queue

```yaml
cluster:
  max_jobs: 4
```

### Distribute the calculations over more jobs

The number of jobs of each step is set by `groups`. With 16 calculations and `groups: 4`, four jobs run at the same time and each performs about four calculations. See [Distribution of the calculations](configuration.md#distribution-of-the-calculations).

```yaml
cluster:
  steps:
    ppes: {walltime: 04:00:00, groups: 4}
```

### Reduce the waiting time between the steps

A step starts when the end of the previous one is detected. Decrease the time between the checks, in seconds:

```yaml
cluster:
  polling_interval: 600
```

### Change the resources of a running workflow

```bash
xinterface stop --wait 60
```

Modify the walltimes, the jobscripts or `groups` in `config.yaml`, then execute

```bash
xinterface start
```

The jobs already submitted keep the previous resources.

## Modification of the parameters

### Change a physical parameter

To repeat the calculations of a run with different parameters, for example another cutoff:

1. stop the workflow with `xinterface stop --wait 60` and modify `config.yaml`;
2. prepare the first step again with `xinterface prepare pes --replace`;
3. execute `xinterface start`;
4. when the step is completed, repeat the procedure for the following steps that perform calculations: `adhesion`, then `ppes` and `charge`.

The previous calculations are preserved in `replaced/`.

### Perform a convergence test

Create one run for each value, so that all the results are preserved and can be compared:

```bash
for cutoff in 50 60 70; do
    mkdir -p ecut_$cutoff
    cp Ni_Ni/Ni_111_2x2.pwi ecut_$cutoff/
    sed "s/ecutwfc: .*/ecutwfc: $cutoff/; s/ecutrho: .*/ecutrho: $((8 * cutoff))/" \
        Ni_Ni/config.yaml > ecut_$cutoff/config.yaml
done
```

Start each run with `xinterface start -r ecut_50`, and so on. The results are compared with

```bash
xinterface view ecut_50 ecut_60 ecut_70
```

## Results

### Compare different interfaces

```bash
xinterface view Ni_Ni Fe_Ni Fe_Fe
```

The page **Interfaces** lists the main results of each system.

### Export the energies to a table

The [database](database.md#use-the-database-with-ase) can be converted to CSV with ASE:

```bash
ase db database/<system>.json step=ppes -c label,shift_z,energy,distance --csv > ppes.csv
```

### Extract a structure

The final structure of each calculation is `systems/<system>/<step>/<label>/structure_out.extxyz`. It can be converted to other formats with ASE:

```bash
ase convert systems/Ni111_Ni111/adhesion/interface_min/structure_out.extxyz interface.cif
```

### Visualise the charge displacement

Open the file `systems/<system>/charge/charge_<type>_<site>_<name>.cube` with VESTA or OVITO, and draw two isosurfaces with opposite values, for the accumulation and the depletion of charge. The values are in e/bohr³.
