# HPC verification protocols

For a normal run, use the [complete tutorial](https://vitofod.github.io/XInterface/tutorial/) and [read-only report](run_report.md). The scripts in `tests/hpc/` are separate verification tools. Their execution modes can submit jobs and consume an allocation.

Choose the protocol matching the checkout before preparing machine files or interpreting a report.

| Checkout | Protocol |
| --- | --- |
| YAML alpha | [HPC checks and machine configuration](https://github.com/vitofod/XInterface/blob/97530676d1a51cf08f7618a2bad09555f87aa6f8/docs/hpc_check.md) |
| TOML implementation on main | [HPC checks and machine configuration](https://github.com/vitofod/XInterface/blob/1aec8ce/docs/hpc_check.md) |

Use `hpc_check.py` for scheduler behavior, `qe_check.py` for QE execution and restarts, `mlip_check.py` for the GPU environment and `interface_check.py report` for a workflow made with the CLI.
