# Author: Vito Foderà
# Created: 2026-10-30

"""Command ``check``: read and validate the settings of a run.

Notes
-----
As ``settings`` of Xsorb (``xsorb/cli/settings.py``, CC BY 4.0): a summary of
the settings read.
"""

import logging
from pathlib import Path

from xinterface.core.settings.schema import DIRECTIVES
from xinterface.execution.jobs import sbatch_lines

from .command import CLICommandBase

logger = logging.getLogger(__name__)


class CLICommand(CLICommandBase):
    """read and validate config.yaml, and print a summary of it

The settings are read as every command reads them: an error names the path of
the field in the file, e.g. cluster.steps.pes.walltime. The values read from
other files are printed (pseudopotentials, masses, bulk moduli), and the
advice on the values changed by the relaunches is a warning. The engine of
the calculations is printed, with the model of an MLIP and its resources, and
so are the jobscripts, with the directives that the scheduler reads in them,
and the command lines that the workers run (pw.x in each calculation, pp.x
after it with charge; for an MLIP, one line per job for the calculations of
its group); the sections given that the engine does not use (e.g. those of
pw.x with an MLIP) are listed in one warning. The walltime and the jobs per
group of each step are printed; the steps without a walltime in
cluster.steps.<step> (they get 24:00:00) and, with Slurm, the jobscripts with
a --time, which the walltimes replace, are printed as warnings, and so are,
with Slurm, the jobscripts with an #SBATCH --qos, which holds for every step
without a --qos in its submit_options, those with #SBATCH lines after the first
command, which sbatch does not read, and a jobscript with a line that runs the
calculations, which the worker runs too. A pseudo_dir with a variable not
defined on this machine, or one that exists here and lacks a UPF file of
pseudos, is printed as a warning.
The placeholders left in the settings and in the jobscripts (e.g. <venv>) are
listed. Nothing is written.

Example:
 $ xinterface check
 $ xinterface check -r ~/runs/CuAl
    """

    loads_run = False

    def add_arguments(self, parser):
        pass

    def run(self, args, run_dir, settings):
        from xinterface.core.settings import load_settings

        from .run import config_file, print_placeholders, print_step_jobs, system_name

        path = config_file(run_dir)
        settings = load_settings(path)
        print(f'Settings: {path}')
        if settings.interface is not None:
            print(f'Interface workflow, system {system_name(settings)}')
            print(f'Steps: {", ".join(settings.interface.steps)}')
        else:
            print(f'One calculation: {settings.structure.file}')
        print(f'Engine: {engine_summary(settings)}')
        execution = settings.cluster
        if execution is None:
            print('Execution: no section cluster')
        else:
            groups = 'not set (give them in cluster.steps.<step>, --groups, or answer in a ' \
                'terminal)' if execution.groups is None else execution.groups
            print(f'Execution: scheduler {execution.scheduler}, default groups (of the steps '
                  f'without their own): {groups}')
            for line in jobscript_lines(execution):
                print(f'Jobscript: {line}')
            for line in command_lines(settings):
                print(f'Command: {line}')
            if settings.interface is not None:
                print_step_jobs(settings)
        notes = [inactive_note(settings), launch_line_note(settings)]
        if settings.engine == 'qe':
            notes += [pseudo_dir_note(settings), missing_pseudo_note(settings)]
        for note in notes:
            if note is not None:
                logger.warning('%s', note)
        print_placeholders(settings)


def engine_summary(settings):
    """The engine of the calculations, with the model of an MLIP or the version of pw.x."""
    if settings.engine == 'qe':
        return f'qe (pw.x {settings.qe.version or "version not given"})'
    mlip = settings.mlip
    resources = settings.cluster.engine_resources(settings.engine) if settings.cluster else {}
    limits = ', '.join(f'{key} {"no limit" if value is None else value}'
                       for key, value in resources.items())
    dispersion = ('' if mlip.dispersion is None else
                  f', plus D3(BJ) of PBE, two-body, tables {mlip.dispersion.parameters}')
    return (f'{settings.engine}: {mlip.type} {mlip.path}, version {mlip.version}, kwargs '
            f'{mlip.kwargs}{dispersion}' + (f'; {limits}' if limits else ''))


def jobscript_lines(execution):
    """Each jobscript, with the jobs that use it and the lines that the scheduler reads in it.

    With Slurm the ``#SBATCH`` lines after the first command are not counted
    (``jobs.sbatch_lines``); with another scheduler every directive is.
    """
    use = {'cluster.calculations': 'the calculations', 'cluster.analysis': 'the analyses'}
    if execution.analysis is None:
        use['cluster.calculations'] += ' and the analyses'
    lines = []
    for name, text in execution.jobscripts().items():
        directives = (len(sbatch_lines(text)[0]) if execution.scheduler == 'slurm' else
                      sum(line.startswith(DIRECTIVES) for line in text.splitlines()))
        lines.append(f'{name}, for {use[name]}: {len(text.splitlines())} lines, {directives} of '
                     f'{execution.scheduler}')
    return lines


def launch_line_note(settings):
    """Warning on a jobscript that already runs the calculations, or None.

    The worker that the package starts at the end of the jobscript runs every
    calculation of the group: a line of the user that runs the engine, as in
    the jobscripts of XBulk and XSurf, would run it once more, without an input.
    """
    if settings.cluster is None:
        return None
    programs = ('pw.x', 'pp.x') if settings.engine == 'qe' else ()
    for name, text in settings.cluster.jobscripts().items():
        for number, line in enumerate(text.splitlines(), 1):
            words = line.split('#', 1)[0].split()
            if any(word.rsplit('/', 1)[-1] in programs for word in words):
                return (f'{name} line {number} runs {settings.engine}: {line.strip()}; the package '
                        'adds the line that runs the calculations, with the command of '
                        'cluster.run_command: remove this one')
    return None


def command_lines(settings):
    """The lines the workers run with bash, and where, as the engine of the settings makes them."""
    from xinterface.engines.base import adapter
    from xinterface.execution.layout import PP_INPUT_FILE, PP_OUTPUT_FILE

    engine = adapter(settings.engine)
    execution = settings.cluster
    if engine.batch:
        return [f'{engine.command(execution.run_command)}  (once per job, for all the '
                'calculations of its group, in jobs/<group>/)']
    lines = [f'{engine.command(execution.run_command)}  (in the directory of each calculation)']
    steps = settings.interface.steps if settings.interface is not None else ()
    if 'charge' in steps and execution.pp_command is not None:
        lines.append(f'{execution.pp_command} -in {PP_INPUT_FILE} >> {PP_OUTPUT_FILE}  (after '
                     'pw.x, in the calculations that give the charge density)')
    return lines


def inactive_note(settings):
    """Warning listing the sections given that the engine does not use, or None."""
    inactive = settings.inactive_sections()
    if not inactive:
        return None
    return f'given but not used with engine: {settings.engine}: {", ".join(inactive)}'


def missing_pseudo_note(settings):
    """Warning on the UPF files of ``pseudos`` missing from ``pseudo_dir``, or None.

    Only for a ``pseudo_dir`` that exists on this machine: a run prepared on
    another computer has its pseudopotentials where it runs, and nothing is
    said of them here.
    """
    folder = settings.pseudo_dir
    if not folder or not Path(folder).is_dir():
        return None
    missing = [species.pseudopotential for species in settings.atomic_species
               if not (Path(folder) / species.pseudopotential).is_file()]
    if not missing:
        return None
    return (f'pseudo_dir = {folder}: {", ".join(missing)} not found there; pw.x stops at the '
            'start of every calculation without them')


def pseudo_dir_note(settings):
    """Warning on a ``pseudo_dir`` with a variable that this machine does not define, or None."""
    if '$' not in (settings.pseudo_dir or ''):
        return None
    return (f'pseudo_dir = {settings.pseudo_dir}: a variable not defined on this machine; the '
            'inputs are written only where it is defined')
