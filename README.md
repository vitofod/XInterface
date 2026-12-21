# XInterface

XInterface is a Python package for the study of solid interfaces from first principles and with machine-learned interatomic potentials. Starting from two crystalline slabs, it constructs a commensurate interface, performs the calculations with Quantum ESPRESSO or MACE on a cluster, and computes the potential energy surface, the adhesion energy, the shear strength and the charge displacement.

- [Documentation](https://vitofod.github.io/XInterface/)
- [Installation](https://vitofod.github.io/XInterface/installation/)
- [Tutorial](https://vitofod.github.io/XInterface/tutorial/)

## Installation

XInterface requires Linux and Python 3.12. The script `install.sh` installs everything in one environment, MACE included.

```bash
git clone https://github.com/vitofod/XInterface.git
cd XInterface
bash install.sh
source ~/venvs/xinterface/bin/activate
```

## Usage

Create a directory with the structures of the two slabs and a configuration file `config.yaml`, then execute:

```bash
xinterface check
xinterface start
xinterface status
```

Complete examples are provided in [`examples`](examples).

## Support

Questions and problems can be reported in the [issues](https://github.com/vitofod/XInterface/issues).

The licences of the third-party software are listed in [NOTICE](NOTICE).
