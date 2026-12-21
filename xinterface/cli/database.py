# Author: Vito Foderà
# Created: 2026-12-19

"""Command ``database``: write or update the databases of a run."""

from .command import CLICommandBase


class CLICommand(CLICommandBase):
    """write or update the database of each interface of a run

The database <run>/database/<interface>.json holds the structures, the
energies, the data of every calculation and the results of the analyses: the
folder "database" alone, copied to another machine, is all that "xinterface
view" needs. The orchestrator updates it at every pass, so this command is for a
run made before the databases or changed by hand; while the orchestrator, or
another command that changes the run, is at work, it is refused.

It is a JSON database of ASE: "ase db FILE" reads it too. Once it is written,
the outputs of the calculations that are over are no longer needed by it.

Example:
 $ xinterface database
 $ xinterface database -r Ni_Ni
    """

    loads_run = False

    def add_arguments(self, parser):
        pass

    def run(self, args, run_dir, settings):
        from xinterface.database.build import write_databases

        for path in write_databases(run_dir):
            print(f'{path} ({path.stat().st_size / 1e6:.1f} MB)')
        print('To look at it in the browser: xinterface view')
