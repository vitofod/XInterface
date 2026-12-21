# Author: Vito Foderà
# Created: 2026-10-23

"""Schema of the settings: one dataclass per section of the YAML file.

A settings file describes either one calculation (``structure``) or the
interface workflow (``interface``), together with the template of the pw.x
inputs (``pseudo_dir``, ``pseudos``, ``masses``, ``starting_magnetization``,
``kpoints``, ``qe``), the MLIP model (``mlip``) and, optionally, the execution
on HPC with the text of its jobscripts (``cluster``). ``loader.py`` fills the
dataclasses from the sections with dacite and then runs their ``check``
methods.

One engine runs every calculation of a workflow (``interface.engine``,
``ENGINES``): energies of different engines are never combined. With ``qe``
the sections of pw.x are required and ``mlip`` is not used; with an MLIP
engine ``mlip`` is required and the sections of pw.x (``QE_SECTIONS``) may be
left out: when given (e.g. in a file copied from a pw.x run) they are not
read, nor checked (``Settings.unread_sections``, ``Settings.inactive_sections``).
A single calculation (``structure``) always runs pw.x.

The namelists are passed to pw.x as given: pw.x applies its own defaults to
the keys left out and judges the values. The checks only cover what the code
needs to work: the layout of the file, the keys the input generator writes
itself, the conventions of the project (``ibrav = 0``, angstrom, ``scf`` and
``relax`` only), the keys that the relaunches change (``RELAUNCH_KEYS``),
whose values must make sense and give a warning outside the recommended ones
(``QEParams.advice``), and ``wfcdir``, which must name a directory inside the
one of the calculation, since the worker removes it before a relaunch from
scratch. Values that a step does not use are ignored, as pw.x ignores keys
that do not apply. Hubbard corrections are not implemented (the generator
writes no ``HUBBARD`` card), but their keys are not rejected: they go to pw.x
like the others.

Placeholders, i.e. empty strings and ``ecutwfc``/``ecutrho`` equal to 0, are
accepted when a file is loaded and rejected when an input is generated
(``Settings.missing_values``, ``Settings.require_complete``).

Notes
-----
``pseudo_dir``, ``pseudos``, ``starting_magnetization``, ``kpoints`` and the
namelists of ``qe`` have the names of XBulk and XSurf, which run before this
workflow on the bulk and on the slabs: the same lines serve in the three
files. As there, the text of the jobscript is in the settings (``cluster``),
but here without the line that runs pw.x, which the package adds.

The checks follow Xsorb (``xsorb/settings/input_settings.py`` and
``xsorb/dft_codes/input_settings.py``, CC BY 4.0). Unlike Xsorb, they
do not run in ``__post_init__`` but in a separate pass over the filled
dataclasses, so that every message carries the full path of the field in the
settings, list indices included.
"""

from __future__ import annotations

import dataclasses
import math
import re
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from pathlib import Path, PurePosixPath
from typing import Any

#: Value of a pseudopotential read from the structure files, and of ``kpoints`` computed from
#: the grids of the two slabs.
AUTO = 'auto'

NAMELISTS = ('CONTROL', 'SYSTEM', 'ELECTRONS', 'IONS')
# Scheduler names of Xsorb's SCHEDULER_CONFIG (xsorb/io/scheduler.py:13-71).
SCHEDULERS = ('slurm', 'pbs', 'torque', 'lsf', 'sge', 'htcondor', 'condor')
# First characters of the lines of a jobscript read by a scheduler.
DIRECTIVES = ('#SBATCH', '#PBS', '#BSUB', '#$')
# Engines of the calculations of a workflow: pw.x, or an MLIP evaluated in batches on one GPU
# with TorchSim. Each MLIP engine has its backend (engines/mlip/registry.py) and the resources
# that cluster.engines.<engine> may give it: the most calculations in the GPU at the same
# time and the most atoms of a sub-batch (None: no limit; engines/mlip/torchsim_job.py).
ENGINES = ('qe', 'mlip-torchsim')
MLIP_BACKENDS = {'mlip-torchsim': 'torchsim'}
ENGINE_RESOURCES = {'mlip-torchsim': ('max_active', 'max_atoms')}
# Sections of pw.x: read with the engine qe and with structure, not with an MLIP.
QE_SECTIONS = ('pseudo_dir', 'pseudos', 'masses', 'starting_magnetization', 'kpoints', 'qe')
# Releases of pw.x (major.minor) the workflow is built and tested for: any
# 7.1.x, 7.2.x, 7.3.x. Other versions are accepted with a warning, as their
# outputs are read (engines/qe/status.py).
QE_VERSIONS = ('7.1', '7.2', '7.3')
# A version of pw.x as it prints it: major.minor or major.minor.patch.
QE_VERSION_FORMAT = re.compile(r'[0-9]+\.[0-9]+(\.[0-9]+)?')
# Defaults of mlip: the largest force (eV/angstrom) and the largest number of steps of a
# relaxation with an MLIP. The version of the package of the model has the format of QE's.
MLIP_FMAX, MLIP_MAXSTEPS = 0.01, 500
# Steps of the interface workflow, in the order of the graph of the
# orchestrator (execution/orchestrator.py, INTERFACE_GRAPH). pes and pes_scf
# are the potential energy surface relaxed along z and the static one: two
# steps, each run when requested, neither of them by default. plotpes and
# plotpes_scf interpolate the one and the other, in the same way.
INTERFACE_STEPS = ('match', 'pes', 'pes_scf', 'plotpes', 'plotpes_scf', 'shear', 'adhesion',
                   'ppes', 'charge')
# Interface steps that run calculations; match, plotpes, plotpes_scf and shear
# only analyse.
STEPS_WITH_ENGINE = ('pes', 'pes_scf', 'adhesion', 'ppes', 'charge')
# Interface steps that submit jobs, each with its section cluster.steps.<step> (walltime, and
# groups for the steps with calculations): those that run calculations, then those analysed in
# a job of their own (the matching of two large slabs passes the CPU time that a login node
# gives a process). A walltime is HH:MM:SS (hours may pass 24); a step without one gets
# DEFAULT_WALLTIME.
ANALYSIS_JOB_STEPS = ('match', 'plotpes', 'plotpes_scf', 'shear')
WALLTIME_STEPS = STEPS_WITH_ENGINE + ANALYSIS_JOB_STEPS
WALLTIME_FORMAT = re.compile(r'([0-9]+):([0-5][0-9]):([0-5][0-9])')
DEFAULT_WALLTIME = '24:00:00'
# Seconds between two passes of the orchestrator, when the settings do not give them.
POLLING_INTERVAL = 1800
# Layers kept in a reduced slab of the static PES when the settings do not
# give them: 3 for a (111) surface, 2 for the others.
# To remove: the values of TribChem's command line (calc_interface.py:151).
SHORT_LAYERS_111, SHORT_LAYERS_OTHER = 3, 2
# Defaults of interface.inter_params that the workflow sets before those of
# the matching: the largest area of the interface cell (angstrom^2), the
# distance between the two slabs (angstrom) and the angle tolerance, used
# unchanged at every attempt of the matching.
# To remove: 160.0 and 2.0 are the defaults of TribChem's command line, as
# floats (entrypoints/parsers/utils.py:692, 696; core/cli/calc_interface_cli.py
# :166-167), which the historic runs used; defaults.json has 150 and the
# integer 2 (A76); 0.4 is the value that FT_GenerateInterface forced at every
# attempt.
INTER_PARAMS_DEFAULTS = {'max_area': 160.0, 'interface_distance': 2.0, 'max_angle_tol': 0.4}
# Criteria of best_match: the matching returns the match of smallest area.
BEST_MATCH = ('area',)
# Surface that the step adhesion starts from (the step that computes it) and
# kinds of adhesion, as in interface.adhesion.
ADHESION_PES = ('pes', 'pes_scf')
ADHESION_TYPES = ('regular', 'short')
# Sites of the surface that the step ppes can start from, the fits it can run
# ('none' runs none) and the shifts of the top slab it computes by default
# (angstrom), as in interface.ppes.
# To remove: the shifts are the default of TribChem's command line (-sh,
# entrypoints/parsers/utils.py:741-745), 15 values from -0.75 to 3 that skip
# 2.5 (A90), with the 2.5 added here (DEV-48); defaults.json has another list
# of 10. The command line never passed a fit, so none was run (A88).
PPES_SITES = ('min_site', 'max_site')
PPES_FITS = ('none', 'uber')
PPES_SHIFTS = (-0.75, -0.5, -0.25, 0.0, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5,
               2.75, 3.0)
# Sites of the surface that the step charge can start from and the operations that combine the
# densities of the interface and of its two slabs, as in interface.charge: by default the
# interface minus the bottom slab minus the top slab.
# To remove: TribChem's command line passed the operations as the text '[-, -]' (-op,
# entrypoints/parsers/utils.py:753-757) and the code accepted any text that contains '+' or '-'.
CHARGE_SITES = ('min_site', 'max_site')
CHARGE_OPERATIONS = ('+', '-')
CHARGE_OPERATIONS_DEFAULT = ('-', '-')
# Parameters of the step shear, as in interface.shear and interface.shear.mep. The values
# below are the recommended ones and the defaults: ``SHEAR_DELTA`` is the step of the
# derivative that gives the shear strength along the string, ``SHEAR_SEED`` the seed of the
# random numbers of the starting string, ``SHEAR_MEP`` the parameters of the string method
# (points of the string, extent of the starting string in cell lengths along x and y, time
# step, maximum number of steps, tolerance on the displacement of the string, step of the
# derivative of the surface inside the method). The step tells which of its parameters differ.
# To remove: the string method of TribChem ran with the values of its own file of defaults
# (``physics/tribology/defaults_tribo.json``), because ``FT_CalcShearStrength`` did not pass
# it the options of the command line (``shearstr.py:122``), which announced h 0.001, tol 1e-7
# and delta 0.01 (``entrypoints/parsers/utils.py:771-815``, ``defaults.json:536-568``); only
# ``delta`` of the command line, 0.01, reached the shear strength (A94, DEV-47).
SHEAR_DELTA = 0.01
SHEAR_SEED = 0
SHEAR_MEP = {'npts': 101, 'extent': (1.5, 1.5), 'h': 0.01, 'nstepmax': 99999, 'tol': 1e-8,
             'delta': 1e-4}
# The shortest string that the entries of the shear strength can be written for: they hold the
# values at the first six points of the path (a string of fewer points fails after it is
# computed), and the interpolation of the string by a cubic spline needs only four.
# To remove: ``get_shear_strenght`` writes ``data[0]`` ... ``data[5]`` of a table with a row for
# each point of the path (A98).
SHEAR_MIN_POINTS = 6
# Largest seed of NumPy (``numpy.random.seed`` takes 0 to 2**32 - 1).
SHEAR_MAX_SEED = 2**32 - 1

# &CONTROL keys of a single calculation: in the workflow the code sets them
# for every calculation (own prefix and outdir, calculation from calc_type).
PER_CALCULATION = ('calculation', 'title', 'prefix', 'restart_mode', 'outdir')

# Keys that the relaunches change when a calculation does not converge, the
# only pw.x keys whose values the settings check: nstep must be an integer
# >= 1, mixing_beta a number in (0, 1]. Values allowed but outside the
# recommended ones give a warning.
RELAUNCH_KEYS = ('nstep', 'mixing_beta')
NSTEP_ADVISED, NSTEP_ADVISED_MAX = 150, 250
MIXING_BETA_ADVISED, MIXING_BETA_ADVISED_MIN = 0.4, 0.1

_CELL = 'ibrav = 0 always: the cell is written in CELL_PARAMETERS from the structure'
# &SYSTEM keys written by the generator.
GENERATED_SYSTEM_KEYS = {
    'ibrav': _CELL, 'celldm': _CELL, 'a': _CELL, 'b': _CELL, 'c': _CELL,
    'cosab': _CELL, 'cosac': _CELL, 'cosbc': _CELL,
    'nat': 'set by the generator from the structure',
    'ntyp': 'set by the generator from pseudos',
    'starting_magnetization': 'give it for each species in starting_magnetization, outside qe: '
                              '{Fe: 0.5}',
}

# Hints for keys that are not part of the settings, by their path or by their name.
KEY_HINTS = {
    'engines': 'one engine runs every calculation of the workflow, the one of interface.engine: '
               'energies of different engines are never combined',
    'london_c6': 'write london_c6(i) in qe.system, i = position of the species '
                 'in pseudos, counted from 1',
    'london_rvdw': 'write london_rvdw(i) in qe.system, i = position of the species '
                   'in pseudos, counted from 1',
    'mid': 'a slab is named by id, e.g. id: Fe110; the system is <id1>_<id2>',
    'walltime': 'the walltime of the jobs of each step goes in the section of the step, e.g. '
                'cluster.steps.pes.walltime: "12:00:00"',
    # Names of XBulk and XSurf for what is a key of pw.x here.
    'ecutwfc': 'write it in qe.system',
    'ecutrho': 'write it in qe.system',
    'dual': 'write ecutwfc and ecutrho in qe.system',
    'spin': 'write nspin in qe.system, and starting_magnetization',
    # Names of the settings in TOML, before this format.
    'namelists': 'the namelists are now qe.control, qe.system, qe.electrons and qe.ions',
    'atomic_species': 'now pseudos: {Fe: Fe.upf}, with masses and starting_magnetization if needed',
    'k_points': 'now kpoints',
    'execution': 'now cluster, which also holds the text of the jobscripts',
    'jobscript': 'the text of the jobscript goes in cluster.calculations, and the one of the '
                 'analyses in cluster.analysis',
} | {f'cluster.{step}': f'now cluster.steps.{step}' for step in WALLTIME_STEPS}
# Hints added to the error of a value of the wrong type, by the path of the key.
TYPE_HINTS = {
    'cluster': 'cluster is a section here: the text of the jobscript goes in '
               'cluster.calculations, without the line that runs pw.x, and the command, e.g. '
               'mpirun -np 4 pw.x, in cluster.run_command',
}

#: Name of a slab, ``interface.slabs.id``: no "_", which joins the two ids.
SLAB_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9.-]*')


class SettingsError(ValueError):
    """Invalid settings.

    Parameters
    ----------
    path : str
        Dotted path of the field (e.g. ``structure.cell.vectors``); empty
        for errors about the whole file.
    message : str
        What is wrong.
    source : pathlib.Path or None, optional
        Settings file, prefixed to the message when given.
    """

    def __init__(self, path, message, source=None):
        self.path, self.message, self.source = path, message, source
        text = f'{path}: {message}' if path else message
        super().__init__(f'{source}: {text}' if source else text)


def _choice(path, value, allowed, hint=''):
    if value not in allowed:
        raise SettingsError(path, f'{value!r} is not allowed; allowed values: '
                                  f'{", ".join(map(repr, allowed))}{hint}')


def _three(path, value):
    if len(value) != 3:
        raise SettingsError(path, f'give three values, got {value}')


def _positive(path, value):
    if value <= 0:
        raise SettingsError(path, f'must be > 0, got {value}')


def _finite_positive(path, value):
    if not math.isfinite(value) or value <= 0:
        raise SettingsError(path, f'must be a finite number > 0, got {value}')


def _required(path, value, reason):
    if value is None:
        raise SettingsError(path, f'required {reason}')


def _inside_directory(value):
    """Whether a value names a directory below the one pw.x runs in, as written."""
    if not isinstance(value, str) or '\\' in value:
        return False
    name = PurePosixPath(value)
    return not name.is_absolute() and bool(name.parts) and '..' not in name.parts


def key_name(key):
    """Name of a namelist key without index and case.

    Parameters
    ----------
    key : str
        Key as written in the settings, e.g. ``"London_C6(2)"``.

    Returns
    -------
    str
        The lower-case name without the index, e.g. ``"london_c6"``.
    """
    return key.split('(')[0].strip().lower()


# --- structure: one calculation -------------------------------------------

@dataclass
class CellParams:
    """``structure.cell``: cell from the structure file or from the settings.

    Attributes
    ----------
    source : {'file', 'config'}
        Where the cell comes from.
    units : {'angstrom'}
        Units of ``vectors``.
    vectors : list of list of float
        Three row vectors, read only with ``source: config``.
    """

    source: str = 'file'
    units: str = 'angstrom'
    vectors: list[list[float]] = field(default_factory=list)  # read only with source: config

    def check(self, path):
        """Validate the section; errors name ``path``."""
        _choice(f'{path}.source', self.source, ('file', 'config'))
        _choice(f'{path}.units', self.units, ('angstrom',))
        if self.source == 'config' and (len(self.vectors) != 3 or any(len(v) != 3 for v in self.vectors)):
            raise SettingsError(f'{path}.vectors', 'with source: config give three '
                                                   'row vectors of three numbers')


@dataclass
class Override:
    """One entry of ``structure.constraints.overrides``.

    Attributes
    ----------
    atoms : list of int
        Atoms, counted from 1 in the order of the structure file.
    if_pos : list of int
        The three pw.x ``if_pos`` flags given to those atoms.
    """

    atoms: list[int]
    if_pos: list[int]

    def check(self, path):
        """Validate the entry; errors name ``path``."""
        for atom in self.atoms:
            if atom < 1:
                raise SettingsError(f'{path}.atoms', f'atoms are counted from 1, got {atom}')
        _three(f'{path}.if_pos', self.if_pos)


@dataclass
class ConstraintsParams:
    """``structure.constraints``: precedence override > file > default_if_pos.

    Attributes
    ----------
    read_from_file : bool
        Whether the constraints of the structure file are used.
    default_if_pos : list of int
        Flags of the atoms without override and without constraints in the file.
    overrides : list of Override
        Flags given to selected atoms; an atom may appear in one entry only.
    """

    read_from_file: bool = True
    default_if_pos: list[int] = field(default_factory=lambda: [1, 1, 1])
    overrides: list[Override] = field(default_factory=list)

    def check(self, path):
        """Validate the section; errors name ``path``."""
        _three(f'{path}.default_if_pos', self.default_if_pos)
        seen = {}
        for i, override in enumerate(self.overrides):
            for atom in override.atoms:
                if seen.get(atom, i) != i:
                    raise SettingsError(f'{path}.overrides[{i}].atoms',
                                        f'atom {atom} is already in overrides[{seen[atom]}]')
                seen[atom] = i


@dataclass
class StructureParams:
    """``structure``: the structure of the single calculation.

    Attributes
    ----------
    file : str
        Structure file, relative to the folder of the settings file.
    format : str
        ``auto`` or one of the formats of ``core.structures``.
    frame : int
        Structure to read, counted from 0, in files with several.
    xyz_units : {'angstrom'}
        Units of the coordinates of a plain XYZ file.
    preserve_atom_order, preserve_species_labels : bool
        Only ``True``: atom indices and species labels refer to the file.
    cell : CellParams
    constraints : ConstraintsParams
    """

    file: str
    format: str = 'auto'
    frame: int = 0
    xyz_units: str = 'angstrom'
    preserve_atom_order: bool = True
    preserve_species_labels: bool = True
    cell: CellParams = field(default_factory=CellParams)
    constraints: ConstraintsParams = field(default_factory=ConstraintsParams)

    def check(self, path):
        """Validate the section; errors name ``path``."""
        _choice(f'{path}.format', self.format,
                ('auto', 'cif', 'xyz', 'extxyz', 'pwi', 'pwo', 'poscar', 'json'))
        _choice(f'{path}.xyz_units', self.xyz_units, ('angstrom',))
        if not self.preserve_atom_order:
            raise SettingsError(f'{path}.preserve_atom_order', 'only true is supported: atom '
                                'indices refer to the order of the structure file')
        if not self.preserve_species_labels:
            raise SettingsError(f'{path}.preserve_species_labels', 'only true is supported: '
                                'species labels (e.g. Fe1, Fe2) are kept as in the file')


# --- pw.x input ---------------------------------------------------------------

@dataclass
class Species:
    """A species of the pw.x inputs, made from ``pseudos``, ``masses`` and ``starting_magnetization``.

    Attributes
    ----------
    label : str
        Species label as in ``ATOMIC_POSITIONS`` (e.g. ``Fe1``).
    mass : float or None
        Atomic mass in amu; None until ``resolve_species`` finds it, when
        ``masses`` does not give it.
    pseudopotential : str
        UPF file name; ``"auto"`` until ``resolve_species`` reads the one of
        the species ``label`` from the structure files.
    starting_magnetization : float or None
        Written as ``starting_magnetization(i)``, i = position of the species.
        Never read from the structure files.
    """

    label: str
    mass: float | None
    pseudopotential: str
    starting_magnetization: float | None = None


@dataclass
class KPoints:
    """``kpoints``: a grid, the Gamma point, a density, or the density of the two slabs.

    In the file ``kpoints`` is a text (``auto``, ``gamma``, ``6 6 1 0 0 0``), a
    list or a section with ``kdens`` or ``grid``; the loader turns each form
    into these fields.

    Attributes
    ----------
    mode : {'kdens', 'automatic', 'auto', 'gamma'}
        ``kdens``: the grid of each cell from a density; ``automatic``: the grid
        given, for every calculation; ``auto``, in the interface workflow only:
        the highest density of the grids of the two slabs, on the cell of the
        interface; ``gamma``: the Gamma point.
    grid, offset : list of int or None
        Monkhorst-Pack grid and shifts, with ``mode = 'automatic'``.
    kdens : float or None
        k-points per 1/angstrom of each reciprocal vector, with ``mode = 'kdens'``.
    gamma_for_unshifted_1x1x1 : bool
        Whether a final grid 1 1 1 without shifts is written as ``K_POINTS gamma``.
    """

    mode: str
    grid: list[int] | None = None      # mode = 'automatic'
    offset: list[int] | None = None    # mode = 'automatic'
    kdens: float | None = None         # mode = 'kdens'
    gamma_for_unshifted_1x1x1: bool = True


def grid_refused(grid, offset):
    """Why pw.x refuses a grid of ``K_POINTS automatic``, or None (``read_cards.f90`` of 7.2)."""
    shown = ' '.join(str(n) for n in (*(grid or ()), *(offset or ())))
    if any(n < 1 for n in grid or ()):
        return f'pw.x refuses the grid {shown}: each division must be 1 or more'
    if any(shift not in (0, 1) for shift in offset or ()):
        return f'pw.x refuses the grid {shown}: each shift must be 0 or 1'
    return None


@dataclass
class GenerationParams:
    """``generation``: the input file of the single calculation.

    Attributes
    ----------
    file_prefix : str
        Name of the generated input file.
    overwrite : bool
        Whether an existing file may be replaced.
    atomic_positions_units, cell_parameters_units : {'angstrom'}
    """

    file_prefix: str = 'input.pwi'
    overwrite: bool = False
    atomic_positions_units: str = 'angstrom'
    cell_parameters_units: str = 'angstrom'

    def check(self, path):
        """Validate the section; errors name ``path``."""
        _choice(f'{path}.atomic_positions_units', self.atomic_positions_units, ('angstrom',))
        _choice(f'{path}.cell_parameters_units', self.cell_parameters_units, ('angstrom',))


@dataclass
class QEParams:
    """``qe``: the pw.x expected on the machine that runs it, and its namelists, written as given.

    The version enters the energy model of every calculation. Without it the
    identity of the energy model is not known: the inputs are still
    generated, but their results are never reused and their energies never
    combined automatically.

    Attributes
    ----------
    version : str or None
        Version of pw.x, as it prints it: ``major.minor`` (e.g. ``7.2``),
        which stands for every ``7.2.x``, or ``major.minor.patch`` (e.g.
        ``7.3.1``), which stands for that one only. Versions outside
        ``QE_VERSIONS`` are accepted with a warning (``advice``). Required by
        the interface workflow when a step that runs calculations uses
        ``qe``.
    control, system, electrons, ions : dict
        pw.x keys and values of each namelist; ``ions`` is written only for
        ``relax``. Arrays are written one key per element, e.g.
        ``london_c6(1)``.
    cell : dict
        Accepted, since the settings of XBulk may give it, and not used: the
        cell never changes here.
    """

    version: str | None = None
    control: dict[str, Any] = field(default_factory=dict)
    system: dict[str, Any] = field(default_factory=dict)
    electrons: dict[str, Any] = field(default_factory=dict)
    ions: dict[str, Any] = field(default_factory=dict)  # written only for relax
    cell: dict[str, Any] = field(default_factory=dict)  # not used

    def namelist(self, name):
        """Keys and values of a namelist of ``NAMELISTS``, as given."""
        return getattr(self, name.lower())

    def get(self, namelist, name, default=None):
        """Value of a key of a namelist, whatever its case.

        Parameters
        ----------
        namelist : str
            ``CONTROL``, ``SYSTEM``, ``ELECTRONS`` or ``IONS``.
        name : str
            Lower-case key name without index.
        default : optional
            Returned when the key is not given.
        """
        key = self.key(namelist, name)
        return default if key is None else self.namelist(namelist)[key]

    def key(self, namelist, name):
        """Key of a namelist as written in the settings, or None (see ``get``)."""
        for key in self.namelist(namelist):
            if key_name(key) == name and '(' not in key:
                return key
        return None

    def check(self, path):
        """Validate the section; errors name ``path``."""
        if self.version is not None and not QE_VERSION_FORMAT.fullmatch(self.version):
            raise SettingsError(f'{path}.version', f'{self.version!r} is not a version of pw.x: '
                                'give major.minor or major.minor.patch, e.g. 7.2 or 7.3.1')
        for namelist in NAMELISTS:
            for key, value in self.namelist(namelist).items():
                if not isinstance(value, (str, int, float)):
                    raise SettingsError(f'{path}.{namelist.lower()}.{key}', 'a pw.x value is a '
                                        'string, a number or a boolean; for an array write one key '
                                        'per element, e.g. london_c6(1)')
        for key in self.system:
            name = key_name(key)
            if name in GENERATED_SYSTEM_KEYS:
                raise SettingsError(f'{path}.system.{key}', f'not allowed: {GENERATED_SYSTEM_KEYS[name]}')
        key = self.key('CONTROL', 'pseudo_dir')
        if key is not None:
            raise SettingsError(f'{path}.control.{key}', 'give pseudo_dir outside qe, at the start '
                                'of the line, as in XBulk and XSurf')
        calculation = self.get('CONTROL', 'calculation')
        if calculation is not None:
            _choice(f'{path}.control.calculation', calculation, ('scf', 'relax'))
        # The relaunches change nstep and mixing_beta (RELAUNCH_KEYS): their values must make sense.
        nstep = self.get('CONTROL', 'nstep')
        if nstep is not None and (type(nstep) is not int or nstep < 1):
            raise SettingsError(f'{path}.control.{self.key("CONTROL", "nstep")}',
                                f'an integer >= 1 is required, got {nstep!r}')
        beta = self.get('ELECTRONS', 'mixing_beta')
        if beta is not None and (type(beta) not in (int, float) or not 0 < beta <= 1):
            raise SettingsError(f'{path}.electrons.{self.key("ELECTRONS", "mixing_beta")}',
                                f'a number in (0, 1] is required, got {beta!r}')
        # The files that pw.x writes per process belong to the calculation: the
        # worker removes them before a relaunch from scratch, and two
        # calculations never share them.
        wfcdir = self.get('CONTROL', 'wfcdir')
        if wfcdir is not None and not _inside_directory(wfcdir):
            raise SettingsError(f'{path}.control.{self.key("CONTROL", "wfcdir")}',
                                'a relative directory inside the calculation directory is '
                                f'required (not absolute, ".", through ".." or with "\\"), got '
                                f'{wfcdir!r}')

    def advice(self, path):
        """Values allowed but outside the recommended ones.

        Returns
        -------
        list of str
            One message per value: a ``version`` that is not a ``7.1.x``,
            ``7.2.x`` or ``7.3.x`` (``QE_VERSIONS``), ``nstep`` above
            ``NSTEP_ADVISED_MAX``, ``mixing_beta`` below
            ``MIXING_BETA_ADVISED_MIN``.
        """
        notes = []
        if self.version is not None and '.'.join(self.version.split('.')[:2]) not in QE_VERSIONS:
            notes.append(f'{path}.version = {self.version!r}: the workflow is built to work with QE '
                         f'{", ".join(v + ".x" for v in QE_VERSIONS)}; with version {self.version} '
                         'the results are not guaranteed and may hold errors: check them')
        nstep = self.get('CONTROL', 'nstep')
        if type(nstep) is int and nstep > NSTEP_ADVISED_MAX:
            notes.append(f'{path}.control.{self.key("CONTROL", "nstep")} = {nstep} is above '
                         f'{NSTEP_ADVISED_MAX}: the recommended value is {NSTEP_ADVISED}; the '
                         'relaunches never lower it')
        beta = self.get('ELECTRONS', 'mixing_beta')
        if type(beta) in (int, float) and beta < MIXING_BETA_ADVISED_MIN:
            notes.append(f'{path}.electrons.{self.key("ELECTRONS", "mixing_beta")} = {beta} is '
                         f'below {MIXING_BETA_ADVISED_MIN}: the recommended value is '
                         f'{MIXING_BETA_ADVISED}; the relaunches never raise it')
        return notes


@dataclass
class MlipDispersion:
    """``mlip.dispersion``: a DFT-D3 dispersion correction added to the MLIP.

    Only with the engine ``mlip-torchsim``: D3 with Becke-Johnson damping, two-body terms
    only, the parameters of PBE and a cutoff of 95 bohr, the standard values of
    ``xinterface.engines.mlip.registry.D3_BJ_PBE``, set by the workflow. The section gives
    the file of the reference tables of D3, which is not looked at, like the model file. The
    whole correction enters the energy model.

    Attributes
    ----------
    parameters : str
        Absolute path of the file of the reference tables of D3 on the machine that runs the
        calculations (made once with ``xinterface/engines/mlip/d3_tables.py``).
    """

    parameters: str

    def check(self, path):
        """Validate the section; errors name ``path``."""
        if not isinstance(self.parameters, str) or not self.parameters.startswith('/'):
            raise SettingsError(f'{path}.parameters', 'give the absolute path of the file of the '
                                'tables of D3 on the machine that runs the calculations, starting '
                                f'with "/"; got {self.parameters!r}')


@dataclass
class MlipParams:
    """``mlip``: the MLIP model of the calculations that use one.

    One model for the whole run, required with an MLIP engine (``ENGINES``); with ``qe`` it
    is checked but not used. The types of model are those of
    ``xinterface.engines.mlip.registry``. The file of the model is not looked at: it is
    on the machine that runs the calculations, which is not the one that reads the settings.
    The energy model includes the effective loader options. MACE always uses
    cuEquivariance on ASE and TorchSim.

    Attributes
    ----------
    type : str
        Type of model, written whole (e.g. ``'MACE'``, ``'MACE_MP'``, ``'DP'``).
    path : str
        Absolute path of the model on the machine that runs the calculations.
    kwargs : dict
        Keyword arguments of the function that loads the model, passed as written. Not
        allowed: ``device`` and the path of the model for the types that take them. The
        keys that the backend of the engine requires, e.g. ``default_dtype`` of MACE with
        TorchSim, are checked with the engine (``Settings.check``, ``registry.check_model``).
    version : str or None
        Version of the package that loads the model, as pip prints it: ``major.minor``
        (every ``major.minor.x``) or ``major.minor.patch``. Required with an MLIP engine.
    fmax : float
        Largest force on an atom, in eV/angstrom, below which a relaxation stops.
    maxsteps : int
        Largest number of steps of a relaxation.
    dispersion : MlipDispersion or None
        DFT-D3 added to the model with TorchSim; None for none. It enters the energy model.
    """

    type: str
    path: str
    kwargs: dict[str, Any] = field(default_factory=dict)
    version: str | None = None
    fmax: float = MLIP_FMAX
    maxsteps: int = MLIP_MAXSTEPS
    dispersion: MlipDispersion | None = None

    def check(self, path):
        """Validate the section; errors name ``path``."""
        # Imported here so that the core does not depend on the engines: the types of
        # model belong to the engine that loads them.
        from xinterface.engines.mlip.registry import ModelError, check_model
        try:
            check_model(self.type, self.path, self.kwargs)
        except ModelError as error:
            raise SettingsError(f'{path}.{error.key}', error.message) from None
        if self.version is not None and not QE_VERSION_FORMAT.fullmatch(self.version):
            raise SettingsError(f'{path}.version', f'{self.version!r} is not a version of the '
                                'package of the model: give major.minor or major.minor.patch, '
                                'e.g. 0.3 or 3.1.0')
        _finite_positive(f'{path}.fmax', self.fmax)
        if self.maxsteps < 1:
            raise SettingsError(f'{path}.maxsteps', f'must be >= 1, got {self.maxsteps}')


# --- execution on HPC -----------------------------------------------------------

def _check_jobscript(path, text):
    """The text of a jobscript, with its directives where the scheduler reads them: each at the
    start of a line."""
    first = text.split('\n', 1)[0]
    if text and (not first.startswith('#!') or ' #' in first):
        raise SettingsError(path, 'the text of a jobscript is required: "|" after the colon, then '
                            'its lines, all indented and starting with e.g. #!/bin/bash; the first '
                            f'line read is {first[:60]!r}')
    for line in text.splitlines():
        comment = line.startswith('#') and not line.startswith(DIRECTIVES)
        if not comment and re.search(r'\s#(SBATCH|PBS|BSUB)\b', line):
            raise SettingsError(path, f'{line[:60]!r}: the scheduler reads a directive only at the '
                                'start of a line: indent it exactly like the first line, after "|" '
                                '(">" joins the lines)')


def _check_submit_options(path, options):
    """Options of a submission: strings that are not empty."""
    for i, option in enumerate(options):
        if not option.strip():
            raise SettingsError(f'{path}[{i}]', 'an option must not be empty')


def _sets_slurm_time(option):
    """Whether an option of ``sbatch`` sets the time limit of the job.

    ``--time`` and ``-t`` (``-t T`` or ``-tT``) would replace the walltime that
    the submission gives before the options; ``--time-min`` lets Slurm give the
    job less than it. Long options may be cut short, as ``getopt`` allows
    (``--time-m``), down to ``--time``.
    """
    option = option.strip()
    name = re.split(r'[=\s]', option, maxsplit=1)[0]
    return name == '--time' or option.startswith('-t') or slurm_time_min_option(name)


def slurm_time_min_option(option):
    """Whether a token names ``--time-min``, including its unambiguous abbreviations."""
    name = option.split('=', 1)[0]
    return name.startswith('--time-') and '--time-min'.startswith(name)


def walltime_seconds(value):
    """Seconds of a walltime ``"HH:MM:SS"`` (``WALLTIME_FORMAT``)."""
    hours, minutes, seconds = (int(part) for part in WALLTIME_FORMAT.fullmatch(value).groups())
    return (hours * 60 + minutes) * 60 + seconds


@dataclass
class StepJobsParams:
    """``cluster.steps.<step>``: the jobs of one step that submits jobs (``WALLTIME_STEPS``).

    The walltime goes to the command that submits each job of the step, so
    the jobscript does not give it, and sets the time the calculations may
    run (``max_seconds``). A step run without a walltime gets
    ``DEFAULT_WALLTIME``, with a warning (``ClusterParams.missing_walltimes``);
    the section of a step that is not run has no effect.

    Attributes
    ----------
    walltime : str or None
        ``HH:MM:SS``, as ``--time`` of Slurm; hours may pass 24
        (``48:00:00``).
    groups : int or None
        Jobs (one worker each) over which the calculations of a group of the
        step are spread; None: ``cluster.groups``. Only for the steps that
        run calculations: an analysis runs in one job.
    submit_options : list of str
        Options given as they are to the command that submits each job of the
        step, after those of the walltime and the name, in the syntax of the
        scheduler (e.g. ``["--qos=debug"]`` with Slurm): the queue of the step
        without another jobscript. An option replaces the line of the jobscript
        that sets the same thing; it cannot remove a line that has no option
        to replace it.
    """

    walltime: str | None = None
    groups: int | None = None
    submit_options: list[str] = field(default_factory=list)

    def check(self, path):
        """Validate the section; errors name ``path``, ``cluster.steps.<step>``."""
        _check_submit_options(f'{path}.submit_options', self.submit_options)
        step = path.rsplit('.', 1)[-1]
        value = self.walltime
        if value is not None and (not WALLTIME_FORMAT.fullmatch(value)
                                  or walltime_seconds(value) == 0):
            raise SettingsError(f'{path}.walltime', 'give HH:MM:SS > 0 (hours may pass 24, '
                                f'minutes and seconds are below 60), got {value!r}')
        if self.groups is not None:
            if step not in STEPS_WITH_ENGINE:
                raise SettingsError(f'{path}.groups', f'{step} runs its analysis in one job: '
                                    'groups is only for the steps that run calculations '
                                    f'({", ".join(STEPS_WITH_ENGINE)})')
            _positive(f'{path}.groups', self.groups)


@dataclass
class StepsJobsParams:
    """``cluster.steps``: the jobs of each step, in a section named after it (``WALLTIME_STEPS``)."""

    pes: StepJobsParams = field(default_factory=StepJobsParams)
    pes_scf: StepJobsParams = field(default_factory=StepJobsParams)
    adhesion: StepJobsParams = field(default_factory=StepJobsParams)
    ppes: StepJobsParams = field(default_factory=StepJobsParams)
    charge: StepJobsParams = field(default_factory=StepJobsParams)
    match: StepJobsParams = field(default_factory=StepJobsParams)
    plotpes: StepJobsParams = field(default_factory=StepJobsParams)
    plotpes_scf: StepJobsParams = field(default_factory=StepJobsParams)
    shear: StepJobsParams = field(default_factory=StepJobsParams)


@dataclass
class ClusterParams:
    """``cluster``: scheduler, jobscripts, commands and the jobs of each step.

    The two jobscripts give the resources and the environment of the jobs. The
    package copies them in the directory of each group of jobs and adds the
    line that starts the worker, or the analysis: they hold no line that runs
    pw.x. The walltime and the name of each job are options of the submission
    (``cluster.steps.<step>``, ``jobs.job_name``).

    Attributes
    ----------
    run_command : str
        Command of the engine of ``interface.engine``. With ``qe``, pw.x up
        to the input file, e.g. ``mpirun -np 32 pw.x -nk 4``. With
        ``mlip-torchsim``, the Python of the environment of the MLIP, e.g.
        ``/path/to/mlip-env/bin/python``: the worker adds the executor of the
        batches and the file of the batch. ``xinterface check`` shows the
        command as it runs.
    calculations : str
        Text of the jobscript of the calculations (pw.x and pp.x, or the MLIP).
    analysis : str or None
        Text of the jobscript of the analyses in a job of their own
        (``ANALYSIS_JOB_STEPS``): some take more memory and time than a login
        node, where the orchestrator runs, can give. They run Python only, so
        fewer resources than those of the calculations are enough. None: they
        use ``calculations``.
    scheduler : str
        One of ``SCHEDULERS``; ``slurm`` by default.
    pp_command : str or None
        Command of pp.x up to the input file, e.g. ``mpirun -np 32 pp.x``:
        the worker runs it after pw.x in the calculations that also give the
        charge density. Required only when such calculations are prepared or
        submitted; not used with an MLIP engine.
    groups : int or None
        Jobs (one worker each) over which the calculations of a group are
        spread, for the steps without ``groups`` in their section; never more
        jobs than calculations are submitted. None: given in the sections of
        the steps, on the command line (``--groups``) or asked in a terminal.
    polling_interval : int
        Seconds between two passes of the orchestrator (``POLLING_INTERVAL`` by
        default).
    max_seconds_margin : int
        Seconds kept free at the end of the walltime. Before each run the
        worker sets ``max_seconds`` to the walltime left minus this margin,
        and takes no more calculations once nothing is left. Below the
        walltime of every step of ``interface.steps`` that runs
        calculations (``check_margin``).
    job_report_wait : int
        Seconds after its submission during which a job that the scheduler
        does not report is still waited for; after that it needs attention,
        and it is never submitted again automatically.
    max_jobs : int or None
        Most jobs of the run in the scheduler at the same time, waiting or
        running (the jobs of the run only, not those of other runs of the
        user): the orchestrator submits the others at the next passes, as
        those in the scheduler end. For the queues that limit the jobs of a
        user (e.g. a debug queue). None: no limit.
    max_walltime : str
        ``HH:MM:SS``, the longest walltime the scheduler gives a job: an
        attempt relaunched after stopping at its time limit gets twice the
        walltime of its step for each such stop in a row, never more than
        this, and never less than the walltime of its step. 24 hours by
        default.
    steps : StepsJobsParams
        Walltime of the jobs of each step, their submission options and, for
        the steps that run calculations, their ``groups``.
    engines : dict
        ``cluster.engines.<engine>``: resources of an engine, outside the
        fingerprint of the calculations. Only ``mlip-torchsim``, with
        ``max_active`` (most calculations in the GPU at the same time) and
        ``max_atoms`` (most atoms of a sub-batch), integers >= 1, each
        optional (no limit: ``engine_resources``).
    """

    run_command: str
    calculations: str
    analysis: str | None = None
    scheduler: str = 'slurm'
    pp_command: str | None = None
    groups: int | None = None
    polling_interval: int = POLLING_INTERVAL
    max_seconds_margin: int = 600
    job_report_wait: int = 3600
    max_jobs: int | None = None
    max_walltime: str = DEFAULT_WALLTIME
    steps: StepsJobsParams = field(default_factory=StepsJobsParams)
    engines: dict[str, dict[str, Any]] = field(default_factory=dict)

    def check(self, path):
        """Validate the section; errors name ``path``."""
        _choice(f'{path}.scheduler', self.scheduler, SCHEDULERS)
        _check_jobscript(f'{path}.calculations', self.calculations)
        if self.analysis is not None:
            _check_jobscript(f'{path}.analysis', self.analysis)
        if self.pp_command is not None and not self.pp_command.strip():
            raise SettingsError(f'{path}.pp_command', 'must not be empty; leave it out when no '
                                'calculation gives the charge density')
        if self.groups is not None:
            _positive(f'{path}.groups', self.groups)
        _positive(f'{path}.polling_interval', self.polling_interval)
        _positive(f'{path}.max_seconds_margin', self.max_seconds_margin)
        _positive(f'{path}.job_report_wait', self.job_report_wait)
        if self.max_jobs is not None:
            _positive(f'{path}.max_jobs', self.max_jobs)
        for engine, resources in self.engines.items():
            _choice(f'{path}.engines', engine, tuple(ENGINE_RESOURCES),
                    ': only these engines take resources here')
            for key, value in resources.items():
                where = f'{path}.engines.{engine}.{key}'
                if key not in ENGINE_RESOURCES[engine]:
                    raise SettingsError(where, 'unknown key (allowed keys: '
                                        f'{", ".join(ENGINE_RESOURCES[engine])})')
                if type(value) is not int or value < 1:
                    raise SettingsError(where, f'an integer >= 1 is required, got {value!r}')
        value = self.max_walltime
        if not WALLTIME_FORMAT.fullmatch(value) or walltime_seconds(value) == 0:
            raise SettingsError(f'{path}.max_walltime', 'give HH:MM:SS > 0 (hours may pass 24, '
                                f'minutes and seconds are below 60), got {value!r}')
        if self.scheduler == 'slurm':
            # The time limit of a job is the walltime of its step: workers and scheduler must
            # agree on it.
            for step in WALLTIME_STEPS:
                for i, option in enumerate(self.options_of(step)):
                    if _sets_slurm_time(option):
                        raise SettingsError(f'{path}.steps.{step}.submit_options[{i}]',
                                            f'{option!r}: the time limit of the jobs of a step is '
                                            'its walltime, cluster.steps.<step>.walltime; the '
                                            'options --time, -t and --time-min are not allowed')

    def check_margin(self, steps, path):
        """Check ``max_seconds_margin`` against the walltime of each step of ``steps`` that runs
        calculations; the walltime of a step not run has no effect.

        Raises
        ------
        SettingsError
            Naming ``<path>.max_seconds_margin`` and the step.
        """
        for step in STEPS_WITH_ENGINE:
            seconds = self.walltime_of(step)
            if step in steps and self.max_seconds_margin >= seconds:
                raise SettingsError(f'{path}.max_seconds_margin',
                                    f'must be < the walltime of {step} ({seconds} s), '
                                    f'got {self.max_seconds_margin}')

    def jobscripts(self):
        """The jobscripts given, ``{path in the settings: text}``."""
        given = {'cluster.calculations': self.calculations, 'cluster.analysis': self.analysis}
        return {name: text for name, text in given.items() if text is not None}

    def jobscript_of(self, step):
        """Path in the settings of the jobscript of the jobs of ``step`` (a key of ``jobscripts``)."""
        own = step in ANALYSIS_JOB_STEPS and self.analysis is not None
        return 'cluster.analysis' if own else 'cluster.calculations'

    def walltime_given(self, step):
        """Walltime of ``cluster.steps.<step>`` as written, ``HH:MM:SS``; None when not given."""
        return getattr(self.steps, step).walltime

    def walltime_of(self, step):
        """Walltime of the jobs of ``step``, in seconds; ``DEFAULT_WALLTIME`` when not given."""
        value = self.walltime_given(step)
        return walltime_seconds(DEFAULT_WALLTIME if value is None else value)

    def relaunch_walltime(self, step, doublings):
        """Walltime, in seconds, of an attempt of ``step`` after ``doublings`` stops at the time
        limit in a row: ``walltime_of(step) * 2 ** doublings``, at most ``max_walltime`` and at
        least the walltime of the step."""
        base = self.walltime_of(step)
        return min(base * 2 ** doublings, max(walltime_seconds(self.max_walltime), base))

    def options_of(self, step):
        """Options of the submission of the jobs of ``step``, in the order they are given."""
        return list(getattr(self.steps, step).submit_options) if step in WALLTIME_STEPS else []

    def groups_of(self, step):
        """Jobs per group of ``step``: its own ``groups``, else ``cluster.groups``; or None."""
        own = getattr(self.steps, step).groups if step in STEPS_WITH_ENGINE else None
        return own if own is not None else self.groups

    def engine_resources(self, engine):
        """Resources of ``cluster.engines.<engine>``, each key of ``ENGINE_RESOURCES``;
        None for a key not given (no limit). Empty for an engine without resources (``qe``)."""
        given = self.engines.get(engine, {})
        return {key: given.get(key) for key in ENGINE_RESOURCES.get(engine, ())}

    def with_groups(self, groups, override):
        """A copy with ``groups`` jobs per group.

        Parameters
        ----------
        groups : int
        override : bool
            True for a value of the command line (``--groups``): it holds for
            every step, over the ``groups`` of their sections. False for a
            value that only replaces ``cluster.groups`` (an answer in a
            terminal): the sections keep theirs.
        """
        steps = self.steps
        if override:
            steps = dataclasses.replace(steps, **{
                step: dataclasses.replace(getattr(steps, step), groups=None)
                for step in STEPS_WITH_ENGINE})
        return dataclasses.replace(self, groups=groups, steps=steps)

    def job_steps(self, steps):
        """Steps of ``steps`` that submit jobs, in the order of ``WALLTIME_STEPS``.

        Those that run calculations, and those analysed in a job of their own.
        """
        return [step for step in WALLTIME_STEPS if step in steps]

    def missing_walltimes(self, steps):
        """Steps of ``steps`` that submit jobs and get ``DEFAULT_WALLTIME``, not given here."""
        return [step for step in self.job_steps(steps) if self.walltime_given(step) is None]


# --- interface workflow -----------------------------------------------------------

@dataclass
class SlabParams:
    """One ``interface.slabs`` entry: a slab and its identifiers.

    Attributes
    ----------
    file : str
        Slab structure, relative to the folder of the settings file.
    id : str
        Name of the slab chosen by the user (e.g. ``Fe110``): letters, digits,
        ``-`` and ``.``, starting with a letter or a digit. The system is
        ``<id1>_<id2>``, also the ``mid`` of its document.
    miller : list of int
        Miller indices of the surface.
    formula, name : str or None
        Further identifiers (``name`` tells apart homonyms), given for both
        slabs or for neither; when not given, the interface takes the reduced
        formula of each slab and a name made of formula and Miller indices
        (e.g. ``Cu_Al`` and ``Cu111-Al111``).
    bulk_modulus : float, str or None
        Bulk modulus of the material, used with ``set_bm: true``: a number in
        GPa or the results file of XBulk (``<prefix>_results.txt``), whose
        value takes its place when the settings are loaded.
    kpoints : KPoints or None
        Grid of k-points used for the slab, read with ``kpoints: auto`` only;
        without it, the one of its file, an input or output of pw.x.
    kpoints_file : str or None
        The file that gave ``kpoints``, set by the loader; None for one of the
        settings.

    Notes
    -----
    To remove: TribChem named a slab by the Materials Project id of its
    material (``mid``), with which it found the bulk in its database; here
    the bulk is not read, and the ``mid`` of the documents is ``<id1>_<id2>``
    (DEV-61).
    """

    file: str
    id: str
    miller: list[int]
    formula: str | None = None
    name: str | None = None
    bulk_modulus: float | str | None = None  # used with set_bm: true
    kpoints: KPoints | None = None           # used with kpoints: auto
    kpoints_file: str | None = field(default=None, init=False, repr=False, compare=False)

    def check(self, path):
        """Validate the entry; errors name ``path``."""
        if not SLAB_ID.fullmatch(self.id):
            raise SettingsError(f'{path}.id', 'letters, digits, "-" and "." only, starting with '
                                'a letter or a digit ("_" joins the two ids in the name of '
                                f'the system), got {self.id!r}')
        _three(f'{path}.miller', self.miller)
        if self.kpoints is not None and self.kpoints.mode not in ('automatic', 'gamma'):
            raise SettingsError(f'{path}.kpoints', 'give the grid used for the slab, e.g. 8 8 1')
        # This grid never reaches pw.x, which would refuse it.
        refused = self.kpoints is not None and grid_refused(self.kpoints.grid, self.kpoints.offset)
        if refused:
            raise SettingsError(f'{path}.kpoints', refused)


@dataclass
class InterParams:
    """``interface.inter_params``: parameters of the interface matching.

    ``given`` returns only the keys set here. The keys left out take the
    defaults of the workflow (``INTER_PARAMS_DEFAULTS``: ``max_area``,
    ``interface_distance`` and ``max_angle_tol``), then those of the
    matching. The matching itself checks
    the values, except ``best_match``, which is checked here.

    Attributes
    ----------
    max_area : float or None
        Largest area of the interface cell, in angstrom^2.
    interface_distance : float or None
        Distance between the two slabs, in angstrom.
    max_angle_tol : float or None
        Tolerance on the angles of the lattice match. The same value is used
        at every attempt of the matching, also when the other tolerances are
        enlarged.
    max_length_tol, max_area_ratio_tol : float or None
        Tolerances of the lattice match, enlarged at every attempt.
    strain_weight_1, strain_weight_2 : float or None
        Weights of the strain of the two slabs.
    best_match : str or None
        Criterion to choose among the matches: only ``'area'``, the match of
        smallest area, which the matching always returns.

    Notes
    -----
    To remove: these are the keys of TribChem's ``inter_params``; the defaults
    of the keys not in ``INTER_PARAMS_DEFAULTS`` are those of
    ``highput/firetasks/defaults.json``, filled by the vendored
    ``read_default_params`` as ``FT_StartInterfaceMatch`` does, and the values
    are checked by the vendored ``InterfaceMatcher``. ``best_match =
    'mismatch'`` had no effect there (``ZSLGenerator`` called with
    ``lowest=True`` returns the smallest area first).
    """

    max_area: float | None = None
    interface_distance: float | None = None
    max_angle_tol: float | None = None
    max_length_tol: float | None = None
    max_area_ratio_tol: float | None = None
    strain_weight_1: float | None = None
    strain_weight_2: float | None = None
    best_match: str | None = None

    def given(self):
        """The keys set in the settings.

        Returns
        -------
        dict
            ``{key: value}`` of the parameters that are not None.
        """
        return {k: v for k, v in asdict(self).items() if v is not None}

    def requested(self):
        """The keys set in the settings, with the defaults of the workflow.

        Returns
        -------
        dict
            ``INTER_PARAMS_DEFAULTS`` updated with ``given``; the matching
            fills the keys still missing with its own defaults.
        """
        return INTER_PARAMS_DEFAULTS | self.given()

    def check(self, path):
        """Validate the section; errors name ``path``."""
        if self.best_match is not None:
            _choice(f'{path}.best_match', self.best_match, BEST_MATCH,
                    '; the matching always returns the match of smallest area')


@dataclass
class PesScfParams:
    """``interface.pes_scf``: slabs of the static potential energy surface.

    The static PES (step ``pes_scf``) is computed on the complete slabs of
    the interface or, with ``short``, on slabs reduced to their layers next
    to the interface. The PES relaxed along z (step ``pes``) has no section of
    its own and always uses the complete slabs.

    Attributes
    ----------
    short : bool
        Whether the slabs are reduced; ``False`` (complete slabs) by default.
    layers : list of int or None
        Layers kept in the bottom and in the top slab of the interface, as
        stacked by the matching (the slab on top is the one whose formula and
        Miller indices come first in alphabetical order). Only with ``short:
        true``; when left out, ``SHORT_LAYERS_111`` for a (111) slab and
        ``SHORT_LAYERS_OTHER`` for the others.

    Notes
    -----
    To remove: TribChem's command line always passed the layers to
    ``FT_StartPES``, in the order of the slabs given and computed from their
    Miller indices (``calc_interface.py:151``), and the reduction applied them
    to the bottom and the top slab (``run.py:1230-1240``). Here the complete
    slabs are the default (D07) and the rule applies to the slab below and to
    the one above (DEV-38).
    """

    short: bool = False
    layers: list[int] | None = None

    def check(self, path):
        """Validate the section; errors name ``path``."""
        if self.layers is None:
            return
        if not self.short:
            raise SettingsError(f'{path}.layers', 'only with short: true, the complete slabs '
                                'keep all their layers')
        if len(self.layers) != 2:
            raise SettingsError(f'{path}.layers', 'give two values, for the bottom and the top '
                                f'slab; got {self.layers}')
        for i, layers in enumerate(self.layers):
            if layers < 1:
                raise SettingsError(f'{path}.layers[{i}]', f'must be >= 1, got {layers}')


@dataclass
class AdhesionParams:
    """``interface.adhesion``: the surface and the slabs of the adhesion.

    The step ``adhesion`` computes the energy of the interface at the minimum
    and at the maximum of a potential energy surface, and of its two slabs.
    One choice holds for the whole run: to compare another one, make another
    run.

    Attributes
    ----------
    pes : str
        Step whose surface gives the minimum and the maximum: ``pes``
        (relaxed along z) or ``pes_scf`` (static); ``pes`` by default. The
        step ``adhesion`` needs it.
    type : str
        ``regular`` (default) or ``short``. With ``pes``, ``regular`` starts
        from the interfaces that the surface relaxed. With ``pes_scf``,
        ``regular`` puts the complete slabs at the sites of the minimum and of
        the maximum, and ``short`` starts from the reduced slabs of those
        points, so it needs ``short: true`` in ``interface.pes_scf``.

    Notes
    -----
    To remove: TribChem's ``FT_StartAdhesion`` read the surface (``pes_type``,
    default ``pes``) and the kind (``adhesion_type``, default ``regular``)
    separately (``entrypoints/parsers/utils.py:727-738``); its command line
    gave (``pes``, ``regular``) and (``pes_scf``, ``short``), and the code
    refused (``pes``, ``short``) (``run.py:1440-1442``). (``pes_scf``,
    ``regular``) was in the code and out of the command line (D56).
    """

    pes: str = 'pes'
    type: str = 'regular'

    def check(self, path):
        """Validate the section; errors name ``path``."""
        _choice(f'{path}.pes', self.pes, ADHESION_PES)
        _choice(f'{path}.type', self.type, ADHESION_TYPES)
        if self.type == 'short' and self.pes == 'pes':
            raise SettingsError(f'{path}.type', 'short needs pes: pes_scf, the relaxed '
                                'surface always uses the complete slabs')


@dataclass
class PpesParams:
    """``interface.ppes``: the site, the shifts and the fit of the PPES.

    The step ``ppes`` computes the energy of the interface relaxed by the step
    ``adhesion`` while the top slab moves along z, rigidly, away from or
    towards the bottom one: one calculation without relaxation for each shift.
    The kind of interface (``regular`` or ``short``) is the one of
    ``interface.adhesion``. One site holds for the whole run: to compute the
    other, change ``site`` and run again; the results of the two sites live
    side by side.

    Attributes
    ----------
    site : str
        ``min_site`` (default) or ``max_site``: the interface relaxed at the
        minimum or at the maximum of the surface.
    shifts : list of float
        Shifts of the top slab from the relaxed interface, in angstrom,
        without repetitions; negative values bring the slabs closer. By
        default 16 values from -0.75 to 3 in steps of 0.25 (``PPES_SHIFTS``).
    fit : str
        ``none`` (default) writes the energies only; ``uber`` also fits the
        universal binding energy relation (UBER) to the energies of the
        shifts that are zero or positive and writes ``g``, the depth of the
        curve in eV per cell, ``l``, its length in angstrom, and their
        standard deviations in the same units. The fit uses only the shifts
        that are zero or positive and needs three of them: with fewer it fails,
        and the analysis with it (nothing is saved); with exactly three the
        deviations are infinite, because the covariance cannot be estimated.

    Notes
    -----
    To remove: TribChem's command line never passed ``fit`` to
    ``FT_StartPPES``, whose default is null, so no fit was run (A88); a
    shift of the command line is a float (``cli_common.py:61-79``). ``uber0``
    fails in ``fit_ppes`` (A06) and any other name too (A89): they are
    refused here, before the calculations, and not after them.
    """

    site: str = 'min_site'
    shifts: list[float] = field(default_factory=lambda: list(PPES_SHIFTS))
    fit: str = 'none'

    def check(self, path):
        """Validate the section; errors name ``path``."""
        _choice(f'{path}.site', self.site, PPES_SITES)
        hint = ''
        if self.fit == 'uber0':
            hint = "; 'uber0' is not available because the fit function fails with it"
        _choice(f'{path}.fit', self.fit, PPES_FITS, hint)
        if not self.shifts:
            raise SettingsError(f'{path}.shifts', 'give at least one shift')
        for i, shift in enumerate(self.shifts):
            if not math.isfinite(shift):
                raise SettingsError(f'{path}.shifts[{i}]', f'must be a finite number, got {shift}')
            if shift in self.shifts[:i]:
                raise SettingsError(f'{path}.shifts[{i}]', f'repeated shift {shift}: the results '
                                    'of each shift are kept under its own key')


@dataclass
class ChargeParams:
    """``interface.charge``: the site and the operations of the charge displacement.

    The step ``charge`` computes the charge density of the interface relaxed by the
    step ``adhesion`` and of its two slabs, in the same cell and with the atoms where
    they are in the interface, and integrates the difference between them in the
    region of the interface. The kind of interface (``regular`` or ``short``) is the
    one of ``interface.adhesion``. One site holds for the whole run: to compute the
    other, change ``site`` and run again; the results of the two sites live side by
    side. The range of integration, the axis (z) and the number of points of the
    integration are not settings.

    Attributes
    ----------
    site : str
        ``min_site`` (default) or ``max_site``: the interface relaxed at the minimum
        or at the maximum of the surface.
    operations : list of str
        Two operations, ``+`` or ``-``, that combine the density of the interface
        with those of the bottom slab and of the top slab, in this order: ``['-',
        '-']`` (default) is interface minus bottom slab minus top slab. Changing them
        computes nothing again: the calculations are the same.

    Notes
    -----
    To remove: TribChem's command line passed ``operations`` as the text ``'[-, -]'``
    (``-op``) and the site as ``-s``; it passed neither the integration range
    (``integrate_in``, which the workflow estimates from the interface and which
    fails if it is given, A32) nor the axis nor ``rescale``.
    """

    site: str = 'min_site'
    operations: list[str] = field(default_factory=lambda: list(CHARGE_OPERATIONS_DEFAULT))

    def check(self, path):
        """Validate the section; errors name ``path``."""
        _choice(f'{path}.site', self.site, CHARGE_SITES)
        if len(self.operations) != 2:
            raise SettingsError(f'{path}.operations', 'give two operations, one between the '
                                'interface and the bottom slab and one with the top slab; got '
                                f'{self.operations}')
        for i, operation in enumerate(self.operations):
            _choice(f'{path}.operations[{i}]', operation, CHARGE_OPERATIONS)


@dataclass
class ShearMepParams:
    """``interface.shear.mep``: the parameters of the string method of the step ``shear``.

    The step ``shear`` finds the minimum energy path (MEP) of the interpolated surface with
    the string method at zero temperature, and gives the shear strength along it. The
    defaults are the recommended values; the step tells which of its parameters are not
    the recommended ones. They apply to the three strings of the step (the best straight
    line, the cell axes x and y), which differ in the starting string only.

    Attributes
    ----------
    npts : int
        Points of the string (101 by default); at least 6, because the entries of the shear
        strength hold the values at the first six points of the path and a shorter string
        would fail when they are written, after it is computed.
    extent : list of float
        Extent of the starting string along x and along y, in lengths of the cell along
        those axes: the string goes from ``-extent`` to ``+extent`` (``[1.5, 1.5]`` by
        default).
    h : float
        Time step of the evolution of the string (0.01 by default).
    nstepmax : int
        Maximum number of steps (99999 by default); the string method stops earlier when it
        converges.
    tol : float
        Convergence tolerance: the mean displacement of the points of the string in a step
        (1e-8 by default).
    delta : float
        Step of the finite-difference derivative of the surface inside the string method,
        in angstrom (1e-4 by default). Not the ``delta`` of ``interface.shear``, which is
        the step of the derivative along the path that gives the shear strength.

    Notes
    -----
    To remove: the options ``-npts``, ``-fac``, ``-hs``, ``-nstepmax``, ``-tol`` of
    TribChem's command line never reached the string method (A94); its defaults were those of
    ``defaults_tribo.json`` (``SHEAR_MEP``), which are the defaults here (DEV-47).
    """

    npts: int = SHEAR_MEP['npts']
    extent: list[float] = field(default_factory=lambda: list(SHEAR_MEP['extent']))
    h: float = SHEAR_MEP['h']
    nstepmax: int = SHEAR_MEP['nstepmax']
    tol: float = SHEAR_MEP['tol']
    delta: float = SHEAR_MEP['delta']

    def check(self, path):
        """Validate the section; errors name ``path``."""
        if self.npts < SHEAR_MIN_POINTS:
            raise SettingsError(f'{path}.npts', f'must be >= {SHEAR_MIN_POINTS} (the entries of '
                                'the shear strength hold the first six points of the string), '
                                f'got {self.npts}')
        if len(self.extent) != 2:
            raise SettingsError(f'{path}.extent', 'give two numbers, one for x and one for y; '
                                f'got {self.extent}')
        for i, side in enumerate(self.extent):
            _finite_positive(f'{path}.extent[{i}]', side)
        _finite_positive(f'{path}.h', self.h)
        if self.nstepmax < 1:
            raise SettingsError(f'{path}.nstepmax', f'must be >= 1, got {self.nstepmax}')
        _finite_positive(f'{path}.tol', self.tol)
        _finite_positive(f'{path}.delta', self.delta)


@dataclass
class ShearParams:
    """``interface.shear``: the shear strength of the step ``shear``.

    The step ``shear`` reads the surface relaxed along z that ``plotpes`` interpolated and
    computes the shear strength along three paths of minimum energy, one from each starting
    string (the best straight line, the axis x and the axis y of the cell). The surface is not
    a setting. The parameters of the string method are in ``interface.shear.mep``.

    Attributes
    ----------
    delta : float
        Step of the finite-difference derivative of the surface along each path, in
        angstrom, that gives the force and so the shear strength (0.01 by default). Not the
        ``delta`` of ``interface.shear.mep``.
    seed : int
        Seed of the random numbers (0 by default; from 0 to 4294967295, the range of the seed
        of NumPy). The best straight line starts from a
        string perturbed by a random noise of about 1e-4 of the cell: the seed is set before
        each string, so a run can be repeated, and another seed is another sample of the
        same noise. Changing it computes the shear strength again.
    mep : ShearMepParams
        Parameters of the string method.

    Notes
    -----
    To remove: the noise of TribChem was not seeded, so two runs differed slightly (Q02,
    DEV-46); ``delta`` is ``-delta`` of its command line (0.01).
    """

    delta: float = SHEAR_DELTA
    seed: int = SHEAR_SEED
    mep: ShearMepParams = field(default_factory=ShearMepParams)

    def check(self, path):
        """Validate the section; errors name ``path``."""
        _finite_positive(f'{path}.delta', self.delta)
        if not 0 <= self.seed <= SHEAR_MAX_SEED:
            raise SettingsError(f'{path}.seed', f'must be between 0 and {SHEAR_MAX_SEED} (the '
                                f'seed of NumPy), got {self.seed}')


@dataclass
class InterfaceParams:
    """``interface``: inputs of the interface workflow.

    Attributes
    ----------
    slabs : list of SlabParams
        The two slabs. Their order gives the system (``<id1>_<id2>``) and
        the strain weights (``strain_weight_1`` goes with the first slab); the
        slab on top is the one whose formula and Miller indices come first in
        alphabetical order, whatever the order here.
    steps : list of str
        Steps to run, from ``INTERFACE_STEPS``, each at most once. A step runs
        once the steps it needs are done; among the steps that are ready, the
        order of the list decides.
    set_bm : bool
        Whether the strain weights are the bulk moduli of the two materials.
    engine : str
        Engine of every calculation of the workflow, one of ``ENGINES``: the
        energies of different engines are never combined. ``charge`` needs
        the charge density of pw.x, so it runs with ``qe`` only.
    inter_params : InterParams
    pes_scf : PesScfParams
        Slabs of the static PES, used by the step ``pes_scf``.
    adhesion : AdhesionParams
        Surface and slabs of the step ``adhesion``.
    ppes : PpesParams
        Site, shifts and fit of the step ``ppes``.
    charge : ChargeParams
        Site and operations of the step ``charge``.
    shear : ShearParams
        Seed and parameters of the step ``shear``.
    """

    slabs: list[SlabParams]
    steps: list[str]
    set_bm: bool = True
    engine: str = 'qe'
    inter_params: InterParams = field(default_factory=InterParams)
    pes_scf: PesScfParams = field(default_factory=PesScfParams)
    adhesion: AdhesionParams = field(default_factory=AdhesionParams)
    ppes: PpesParams = field(default_factory=PpesParams)
    charge: ChargeParams = field(default_factory=ChargeParams)
    shear: ShearParams = field(default_factory=ShearParams)

    def check(self, path):
        """Validate the section; errors name ``path``."""
        if len(self.slabs) != 2:
            raise SettingsError(f'{path}.slabs', f'give two slabs; got {len(self.slabs)}')
        # The matching takes formula and name of both slabs, or none of them.
        # To remove: the vendored InterfaceMatchError.check_inputs refuses the
        # other cases, although generate_interface_ids could make the name
        # from the formula (A75); here the error names the field.
        ids = [(i, key) for i in range(2) for key in ('formula', 'name')]
        missing = [(i, key) for i, key in ids if getattr(self.slabs[i], key) is None]
        if missing and len(missing) < len(ids):
            i, key = missing[0]
            raise SettingsError(f'{path}.slabs[{i}].{key}',
                                'give formula and name of both slabs, or none of them (the '
                                'ids of the interface are then made from the slabs)')
        if not self.steps:
            raise SettingsError(f'{path}.steps', f'give at least one step of: {", ".join(INTERFACE_STEPS)}')
        for i, step in enumerate(self.steps):
            if step not in INTERFACE_STEPS:
                raise SettingsError(f'{path}.steps[{i}]', f'unknown step {step!r}; '
                                                          f'allowed: {", ".join(INTERFACE_STEPS)}')
            if step in self.steps[:i]:
                raise SettingsError(f'{path}.steps[{i}]', f'repeated step {step!r}')
        _choice(f'{path}.engine', self.engine, ENGINES)
        if self.engine != 'qe' and 'charge' in self.steps:
            raise SettingsError(f'{path}.steps[{self.steps.index("charge")}]',
                                'charge needs the electron density that pw.x computes: it runs '
                                f'with engine: qe only, not with {self.engine}')
        if self.adhesion.type == 'short' and not self.pes_scf.short:
            raise SettingsError(f'{path}.adhesion.type', 'short starts from the reduced slabs of '
                                'the static surface: set short: true in interface.pes_scf')
        # With set_bm the strain weights are the bulk moduli of the two
        # materials, which replace those of inter_params.
        if self.set_bm:
            for i, slab in enumerate(self.slabs):
                _required(f'{path}.slabs[{i}].bulk_modulus', slab.bulk_modulus,
                          'with set_bm: true (the strain weights are the bulk moduli)')


# --- whole file ---------------------------------------------------------------------

@dataclass
class Settings:
    """The whole settings file.

    Attributes
    ----------
    interface : InterfaceParams or None
        Given for the interface workflow.
    structure : StructureParams or None
        Given for a single calculation.
    generation : GenerationParams or None
        Used with ``structure``; with ``structure`` and no ``generation``
        the loader gives the defaults.
    pseudo_dir : str or None
        Folder of the UPF files, written in ``&CONTROL`` of every input;
        without it pw.x looks in its own default. ``load_settings`` expands
        ``~`` and the variables of the shell and takes a relative path from the
        folder of the settings file.
    pseudos : dict
        ``{label: UPF file}`` of the species, in the order of
        ``ATOMIC_SPECIES``; required, with at least one species, with ``qe``
        and ``structure``. ``"auto"``: the file that the structure files name
        for the species.
    masses : dict
        ``{label: mass in amu}``; a mass not given is the one of the structure
        files that are inputs or outputs of pw.x, else the standard atomic
        weight.
    starting_magnetization : dict
        ``{label: value}``, written as ``starting_magnetization(i)``.
    kpoints : KPoints or None
        Required with ``qe`` and ``structure``.
    qe : QEParams
        Expected version of pw.x and its namelists.
    cluster : ClusterParams or None
    mlip : MlipParams or None
        The MLIP model, required with an MLIP engine.
    atomic_species : list of Species
        The species of the pw.x inputs, made by the loader from ``pseudos``,
        ``masses`` and ``starting_magnetization``; not a key of the file.
    source : pathlib.Path or None
        File the settings were read from, set by the loader.
    files_read : list of str
        The values that the loader read from other files (pseudopotentials,
        masses, bulk moduli, k-points of the slabs), one sentence each.
    """

    interface: InterfaceParams | None = None
    structure: StructureParams | None = None
    generation: GenerationParams | None = None  # used with structure
    pseudo_dir: str | None = None
    pseudos: dict[str, str] = field(default_factory=dict)
    masses: dict[str, float] = field(default_factory=dict)
    starting_magnetization: dict[str, float] = field(default_factory=dict)
    kpoints: KPoints | None = None
    qe: QEParams = field(default_factory=QEParams)
    cluster: ClusterParams | None = None
    mlip: MlipParams | None = None
    # Set by the loader.
    atomic_species: list[Species] = field(default_factory=list, init=False)
    source: Path | None = field(default=None, init=False, repr=False, compare=False)
    files_read: list[str] = field(default_factory=list, init=False, repr=False, compare=False)

    @property
    def engine(self):
        """Engine of the calculations: ``interface.engine``, ``'qe'`` for ``structure``."""
        return self.interface.engine if self.interface is not None else 'qe'

    def unread_sections(self):
        """Sections not read with the engine of the settings: ``QE_SECTIONS`` with an MLIP.

        Their ``check`` and ``advice`` do not run (``loader.validate``) and their
        placeholders are not missing values.
        """
        return QE_SECTIONS if self.engine != 'qe' else ()

    def inactive_sections(self):
        """Sections given in the settings that the run does not use.

        Returns
        -------
        list of str
            Paths in the settings, e.g. ``['pseudos', 'kpoints', 'qe',
            'cluster.pp_command']`` with an MLIP, ``['mlip']`` with ``qe``; for
            a note of ``xinterface check``. Of a single calculation, which
            runs pw.x, only ``qe.cell``.
        """
        if self.interface is None:
            return ['qe.cell'] if self.qe.cell else []
        engines = self.cluster.engines if self.cluster is not None else {}
        inactive = [f'cluster.engines.{name}' for name in engines if name != self.engine]
        if self.engine != 'qe' or self.kpoints.mode != 'auto':
            inactive += [f'interface.slabs[{i}].kpoints'
                         for i, slab in enumerate(self.interface.slabs) if slab.kpoints is not None]
        if self.engine == 'qe':
            given = {'mlip': self.mlip is not None, 'qe.cell': bool(self.qe.cell)}
        else:
            given = {name: bool(getattr(self, name)) for name in QE_SECTIONS}
            given['qe'] = self.qe != QEParams()
            given['cluster.pp_command'] = (self.cluster is not None
                                           and self.cluster.pp_command is not None)
        return [name for name, present in given.items() if present] + inactive

    def check(self, path=''):
        """Validate the checks that involve several sections."""
        if (self.structure is None) == (self.interface is None):
            raise SettingsError('', 'give either structure (one calculation) '
                                    'or interface (interface workflow)')
        if self.interface is not None and self.engine == 'qe':
            for key in self.qe.control:
                if key_name(key) in PER_CALCULATION:
                    raise SettingsError(f'qe.control.{key}', 'not allowed in a workflow: '
                                        'it is set for every calculation')
                if key_name(key) == 'max_seconds':
                    raise SettingsError(f'qe.control.{key}', 'not allowed in a workflow: '
                                        'the worker sets it before each run, from the walltime '
                                        'of the step (cluster.steps.<step>.walltime) minus '
                                        'cluster.max_seconds_margin')
            if any(step in STEPS_WITH_ENGINE for step in self.interface.steps):
                _required('qe.version', self.qe.version, 'by the steps that run pw.x: the '
                          'version expected on the HPC, e.g. 7.2 or 7.3.1')
        if self.interface is not None and self.cluster is not None:
            self.cluster.check_margin(self.interface.steps, 'cluster')
        if self.engine != 'qe':
            self._check_mlip()
            return
        _required('kpoints', self.kpoints, 'by pw.x: the k-points of the calculations')
        if self.kpoints.mode == 'auto' and self.interface is None:
            raise SettingsError('kpoints', 'auto takes the density of the k-points of the two slabs '
                                'of interface; for one calculation give a grid or {kdens: ...}')
        if not self.pseudos:
            raise SettingsError('pseudos', 'give at least one species, e.g. {Fe: Fe.upf}')
        for section in ('masses', 'starting_magnetization'):
            for label in getattr(self, section):
                if label not in self.pseudos:
                    raise SettingsError(f'{section}.{label}', 'no such species in pseudos: '
                                        f'{", ".join(self.pseudos)}')

    def advice(self, path=''):
        """A grid with more than one division along z in the interface workflow.

        Returns
        -------
        list of str
        """
        grid = self.kpoints.grid if self.kpoints is not None and self.engine == 'qe' else None
        if self.interface is None or grid is None or grid[2] == 1:
            return []
        return [f'kpoints = {" ".join(map(str, grid))}: {grid[2]} divisions along z, where the cell '
                'of an interface has vacuum; 1 is enough (the kpoints of XBulk and XSurf are those '
                'of the bulk)']

    def _check_mlip(self):
        """With an MLIP engine: ``mlip`` with ``version`` and the keys its backend requires."""
        # Imported here so that the core does not depend on the engines.
        from xinterface.engines.mlip.registry import ModelError, check_model
        reason = f'with engine = {self.engine!r}'
        _required('mlip', self.mlip, f'{reason}: the model of the calculations')
        _required('mlip.version', self.mlip.version, f'{reason}: the version of the package of '
                  'the model expected on the HPC, e.g. "0.3.14"; it enters the energy model')
        try:
            check_model(self.mlip.type, self.mlip.path, self.mlip.kwargs,
                        backend=MLIP_BACKENDS[self.engine])
        except ModelError as error:
            raise SettingsError(f'mlip.{error.key}', error.message) from None

    def missing_values(self):
        """Paths in the settings of the placeholders.

        Returns
        -------
        list of str
            Paths of the empty strings, of ``ecutwfc``/``ecutrho`` equal to 0
            and of the pseudopotentials still ``"auto"`` (they are read from
            the structure files by ``load_settings``). The sections not read
            with the engine (``unread_sections``) have none.
        """
        unread = self.unread_sections()
        missing = [where for path, node in walk(self, children_first=False) for f in fields(node)
                   if f.init and getattr(node, f.name) == ''
                   and section_of(where := join(path, f.name)) not in unread]
        if unread:
            return missing
        missing += [f'pseudos.{s.label}' for s in self.atomic_species
                    if s.pseudopotential in ('', AUTO)]
        for namelist in NAMELISTS:
            for key, value in self.qe.namelist(namelist).items():
                cutoff = key_name(key) in ('ecutwfc', 'ecutrho') and not isinstance(value, (str, bool))
                if value == '' or (cutoff and value == 0):
                    missing.append(f'qe.{namelist.lower()}.{key}')
        return missing

    def require_complete(self):
        """Check, before generating an input, that no placeholder is left.

        Raises
        ------
        SettingsError
            Listing every placeholder.
        """
        missing = self.missing_values()
        if missing:
            raise SettingsError('', 'fill in before generating an input: ' + ', '.join(missing),
                                self.source)


def join(path, name):
    """Dotted path of ``name`` inside ``path``."""
    return f'{path}.{name}' if path else name


def section_of(path):
    """Top-level section of a path in the settings, e.g. ``'cluster'`` for ``'cluster.steps.pes'``."""
    return re.split(r'[.\[]', path, maxsplit=1)[0]


def walk(obj, path='', children_first=True):
    """Every dataclass inside a dataclass, with its path in the settings.

    Parameters
    ----------
    obj : dataclass instance
    path : str, optional
        Path in the settings of ``obj``.
    children_first : bool, optional
        Whether inner sections come before the section that holds them.

    Yields
    ------
    tuple of (str, dataclass instance)
        ``(path, node)`` for ``obj`` and every dataclass inside it, list items
        included.
    """
    if not children_first:
        yield path, obj
    for f in fields(obj):
        if not f.init:
            continue
        value, child = getattr(obj, f.name), join(path, f.name)
        if is_dataclass(value):
            yield from walk(value, child, children_first)
        elif isinstance(value, list):
            for i, item in enumerate(value):
                if is_dataclass(item):
                    yield from walk(item, f'{child}[{i}]', children_first)
    if children_first:
        yield path, obj
