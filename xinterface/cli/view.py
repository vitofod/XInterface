# Author: Vito Foderà
# Created: 2026-12-19

"""Command ``view``: show the databases of a run in the browser."""

from .command import CLICommandBase, positive_int


class CLICommand(CLICommandBase):
    """show the interfaces of a run in the browser, from their databases

The results and their figures, the structures in three dimensions with the
steps of their relaxations, the chain of the calculations and the files of
the analyses, at http://localhost:PORT until Ctrl+C. Only this machine can
open the address. Nothing is calculated and nothing is written.

PATH is the folder "database" of a run, e.g. copied from the HPC machine, one
of its files, or the folder of a run; several paths are shown together.

Example:
 $ xinterface view
 $ xinterface view Ni_Ni/database Fe_Ni/database
    """

    loads_run = False

    def add_arguments(self, parser):
        parser.add_argument('paths', nargs='*', metavar='PATH',
                            help='databases, or folders that hold them, in place of those of the '
                                 'run')
        parser.add_argument('--port', type=positive_int, default=5000,
                            help='port of the address')

    def run(self, args, run_dir, settings):
        from xinterface.database.web import database_files, serve

        serve(database_files(args.paths or [run_dir]), args.port)
