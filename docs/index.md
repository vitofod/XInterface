---
title: About
hide:
  - toc
---

<div class="intro" markdown>
<div markdown>

<span class="edition">User manual · Alpha</span>

# XInterface

How strongly do two crystals bind? Which way do they slide most easily?

XInterface matches two slabs, samples their relative positions and calculates adhesion, separation and shear strength. Choose Quantum ESPRESSO for density functional theory or MACE for a machine-learned potential.

[Get XInterface](download.md){ .md-button .md-button--primary }
[Follow the tutorial](tutorial.md){ .md-button }

</div>
<figure markdown>
[![Minimum-energy paths across the periodic energy surface of two Ni(111) slabs](figures/ni_ni/shear_mep.png)](tutorial.md#read-the-surface)
<figcaption>Ni(111) on Ni(111) · Three paths across the relaxed energy surface. Blue marks low-energy positions.</figcaption>
</figure>
</div>

## Start with a question

| I want to… | Go to |
| --- | --- |
| Try an example without submitting jobs | [Install and check the Ni example](installation.md#check-the-installation) |
| Use my own slab files and select a k-point grid | [Configuration files](configuration.md) |
| Estimate the cost before submitting | [Workflow steps and calculation counts](interface.md) |
| Inspect structures on my laptop | [Local ASE database](database.md) |
| Understand a stalled run | [Recovery guide](how-to.md#recover-a-run) |

## What a run contains

One run describes one pair of slabs with one energy model. XInterface prepares inputs, submits jobs to the cluster scheduler and records the results. You choose the steps to perform. A charge displacement calculation also requires the electron densities from Quantum ESPRESSO.

Keep the run folder on the cluster. Copy its `database/` folder to explore structures, energies and calculation history locally. You can prepare files and check the first submission on a workstation. Run simulations on compute nodes.

## Software and attribution

This guide covers the [YAML alpha](download.md). The [third-party notices](https://github.com/vitofod/XInterface/blob/97530676d1a51cf08f7618a2bad09555f87aa6f8/NOTICE) describe the scientific routines and the contributions from Xsorb and SCS. Record the code revision, engine version, pseudopotentials or model weights, and numerical settings with your results.

[Build and publish this manual](https://github.com/vitofod/XInterface/blob/main/.github/pages.md)
