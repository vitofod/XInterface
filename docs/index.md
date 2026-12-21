---
title: About
---

# XInterface

## Overview

XInterface is a Python package for the first-principles study of solid–solid interfaces. Starting from two slabs and a single configuration file, it builds a commensurate interface, identifies the inequivalent lateral arrangements of the two surfaces and computes the adhesive and tribological properties of the contact.

Energies and structures are obtained from density functional theory with [Quantum ESPRESSO](https://www.quantum-espresso.org/) or from machine-learned interatomic potentials of the [MACE](https://mace-docs.readthedocs.io/) family. XInterface prepares the calculations, submits them to the batch scheduler of an HPC cluster, follows them to completion and analyses the results. The complete workflow is started with one command, and each of its steps can also be run separately.

XInterface is a conservative port of [TribChem](https://gitlab.com/triboteam/tribchem). It retains the physical models and the algorithms of TribChem, removes the need for an external database server and workflow manager, and simplifies the preparation, execution and inspection of the calculations.

## Features

- Matching of two arbitrary slabs into a commensurate interface, with control of the interface area and of the lattice mismatch
- Potential energy surface (PES) for the relative lateral displacement of the slabs, static or relaxed along the surface normal
- Minimum energy paths and shear strength of the interface
- Adhesion energy, work of separation and corrugation
- Perpendicular potential energy surface (PPES), with a fit to the universal binding energy relation (UBER)
- Charge displacement at the interface
- Density functional theory with Quantum ESPRESSO, or MACE potentials evaluated in batches on a GPU, with an optional DFT-D3 dispersion correction
- Automatic submission, monitoring and restart of the calculations on HPC clusters
- Figures ready for publication and a local database of structures and results that can be explored in the browser

## Getting Started

1. [Download](download.md) and [install](installation.md) XInterface.
2. Create a run directory with the two slabs and a [configuration file](configuration.md).
3. Validate the configuration, start the workflow and inspect the results:

```bash
xinterface check
xinterface start
xinterface view
```

New users are advised to follow the [tutorial](tutorial.md), which describes a complete calculation of the Ni(111)/Ni(111) interface.

## Documentation

- [Configuration file](configuration.md): every section and every key of `config.yaml`
- [Local database](database.md): inspection of structures and results on a personal computer
- [Using XInterface](user_guide.md): organisation, execution and monitoring of a run
- [Workflow steps](interface.md): quantities computed, calculations performed and output of each step
- [Command line](cli.md): reference of the `xinterface` commands
- [How to](how-to.md): short solutions to common tasks

## Support

Questions and problems can be reported through the [issue tracker](https://github.com/vitofod/XInterface/issues) of the repository.
