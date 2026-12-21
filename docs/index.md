---
title: About
---

# XInterface

## Overview

XInterface is a Python package for the first-principles study of solid–solid interfaces. Starting from two slabs and a single configuration file, it builds a commensurate interface, identifies the inequivalent lateral arrangements of the two surfaces and computes the adhesive and tribological properties of the contact.

Energies and structures are obtained from density functional theory with [Quantum ESPRESSO](https://www.quantum-espresso.org/) or from machine-learned interatomic potentials of the [MACE](https://mace-docs.readthedocs.io/) family. XInterface prepares the calculations, submits them to the batch scheduler of an HPC cluster, follows them to completion and analyses the results. The complete workflow is started with one command, and each of its steps can also be run separately.

The most common problems of the calculations are handled automatically. If a calculation is interrupted by a crash, does not converge or exceeds the walltime, XInterface submits it again, continuing from the point reached when possible and modifying the parameters that control the convergence when necessary. The intervention of the user is requested only if these attempts have no effect, or if the problem can be solved only by the user, as described in [Convergence and failures](qe_status.md).

XInterface is a conservative port of [TribChem](https://gitlab.com/triboteam/tribchem). It retains the physical models and the algorithms of TribChem, removes the need for an external database server and workflow manager, and simplifies the preparation, execution and inspection of the calculations.

## Features

- Matching of two arbitrary slabs into a commensurate interface, with control of the interface area and of the lattice mismatch
- Potential energy surface (PES) for the relative lateral displacement of the slabs, static or relaxed along the surface normal
- Minimum energy paths and shear strength of the interface
- Adhesion energy, work of separation and corrugation
- Perpendicular potential energy surface (PPES), with a fit to the universal binding energy relation (UBER)
- Charge displacement at the interface
- Automatic submission, monitoring and restart of the calculations on HPC clusters
- Figures ready for publication and a local database of structures and results that can be explored in the browser

## Getting Started

1. [Download](download.md) and [install](installation.md) XInterface.
2. [Create a run directory with the two slabs and a configuration file](user_guide.md).
3. [Choose the workflow steps](interface.md): quantities computed, calculations performed and output of each step.
4. [Set the configuration file](configuration.md): every section and every key of `config.yaml`.
5. [Use the local database for structure visualization](database.md): inspection of structures and results on a personal computer.
6. [Use the command line](cli.md): reference of the `xinterface` commands.
7. [Follow the tutorial](tutorial.md): a complete calculation of the Ni(111)/Ni(111) interface, recommended to new users.

Short solutions to common tasks are collected in [How to](how-to.md).

## Support

Questions and problems can be reported through the [issue tracker](https://github.com/vitofod/XInterface/issues) of the repository.
