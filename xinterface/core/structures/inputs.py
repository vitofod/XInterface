# Author: Vito Foderà
# Created: 2026-10-23

"""Structures named in the settings.

Relative paths of structure files are taken from the folder of the settings
file.

- ``load_structure``: the structure of a single calculation (``structure``),
  with the cell of ``structure.cell`` and the constraints resolved by the
  precedence of ``structure.constraints``;
- ``load_workflow_slabs``: the two slabs of ``interface``, as the workflow
  uses them (``slab.workflow_slab``). Their constraints are only provenance:
  the workflow applies those of each ``calc_type``
  (``constraints.calc_type_if_pos``);
- ``resolve_species``: the pseudopotentials written ``auto`` in the settings and
  the masses not given, read from the structure files;
- ``resolve_slab_kpoints``: with ``kpoints: auto``, the grid of k-points of each
  slab, read from its file.
"""

from dataclasses import dataclass
from pathlib import Path

from pymatgen.core.structure import Structure

from .constraints import AppliedConstraints, resolve_if_pos
from .model import QE_SPECIES, StructureError
from .readers import detect_format, read_structure
from .slab import read_workflow_slab


@dataclass
class StructureInput:
    """The structure of a single calculation and the constraints applied to it.

    Attributes
    ----------
    structure : pymatgen.core.structure.Structure
        As read, with the constraints of the file as provenance.
    constraints : AppliedConstraints
        The ``if_pos`` of every atom and its source.
    file : pathlib.Path
    format : str
    frame : int
    """

    structure: Structure
    constraints: AppliedConstraints
    file: Path
    format: str
    frame: int


def structure_path(settings, file, where):
    """Path of a structure file named in the settings.

    Parameters
    ----------
    settings : xinterface.core.settings.Settings
    file : str
        The path as written in the settings.
    where : str
        Path in the settings of the field, for the error message.

    Returns
    -------
    pathlib.Path
        Relative paths are taken from the folder of ``settings.source``.

    Raises
    ------
    StructureError
        If ``file`` is empty (a placeholder).
    """
    if not file:
        raise StructureError(f'{where}: no structure file given')
    path = Path(file)
    if not path.is_absolute() and settings.source is not None:
        path = Path(settings.source).parent / path
    return path


def load_structure(settings):
    """The structure of a single calculation.

    Parameters
    ----------
    settings : xinterface.core.settings.Settings
        With ``structure``.

    Returns
    -------
    StructureInput

    Raises
    ------
    StructureError
        If the settings have no ``structure``, or the file cannot be read or
        its constraints resolved.
    """
    params = settings.structure
    if params is None:
        raise StructureError('the settings have no structure')
    path = structure_path(settings, params.file, 'structure.file')
    cell = params.cell.vectors if params.cell.source == 'config' else None
    structure = read_structure(path, params.format, params.frame, cell=cell)
    return StructureInput(structure, resolve_if_pos(structure, params.constraints),
                          path, params.format, params.frame)


# What ``_read_once`` read from the structure files in this process: the settings are loaded
# again by every step at every pass of the orchestrator, and an output of pw.x may be large.
_READ = {}


def _read_once(read, path, *args):
    """``read(path, *args)``, done once per process while the file does not change."""
    stat = Path(path).stat()
    key = (read, str(Path(path).resolve()), stat.st_mtime_ns, stat.st_size, *args)
    if key not in _READ:
        _READ[key] = read(path, *args)
    return _READ[key]


def _file_species(path, *how):
    """``properties[QE_SPECIES]`` of a structure file."""
    return read_structure(path, *how).properties.get(QE_SPECIES)


def resolve_species(settings):
    """Fill the pseudopotentials written ``auto`` and the masses not given of the species.

    Both are those of the species of the same label in the
    ``ATOMIC_SPECIES`` of the structure files of the settings (the slabs of
    ``interface``, or ``structure``) that are inputs or outputs of pw.x. A
    mass that no file gives is the standard atomic weight of the element, as
    in XBulk and XSurf. Nothing is read when every value is in the settings. A
    file is read once per process while it does not change (its path, time of
    the last change and size).

    Parameters
    ----------
    settings : xinterface.core.settings.Settings
        ``atomic_species`` is changed in place.

    Returns
    -------
    list of str
        One sentence for each value found, with where it comes from; empty
        when every value is in the settings.

    Raises
    ------
    StructureError
        If no file gives a pseudopotential written ``auto``, or the files give
        different values for the same label.
    """
    from xinterface.core.settings.schema import AUTO

    auto = [s for s in settings.atomic_species if s.pseudopotential == AUTO]
    if not auto and all(s.mass is not None for s in settings.atomic_species):
        return []
    if settings.interface is not None:
        given = [(f'interface.slabs[{i}].file', slab.file)
                 for i, slab in enumerate(settings.interface.slabs)]
    else:
        params = settings.structure
        given = [('structure.file', params.file, params.format, params.frame)]
    found = {}
    for where, file, *how in given:
        if not file and not auto:
            continue  # a placeholder: the masses of the other file, or the standard ones
        path = structure_path(settings, file, where)
        for entry in _read_once(_file_species, path, *how) or ():
            found.setdefault(entry['label'], []).append((file, entry))
    sentences = []
    for species in settings.atomic_species:
        entries = found.get(species.label, [])
        if species.pseudopotential == AUTO:
            if not entries:
                raise StructureError(
                    f'pseudos.{species.label}: {AUTO} reads the pseudopotential from the structure '
                    'files that are inputs or outputs of pw.x, and none of them has the species '
                    f'{species.label!r}: {", ".join(file for _, file, *_ in given)}')
            species.pseudopotential = _only_value(entries, species.label, 'pseudopotential', 'pseudos')
            sentences.append(f'pseudos.{species.label} = {species.pseudopotential}, read from '
                             f'{entries[0][0]}')
        if species.mass is None:
            if entries:
                species.mass = _only_value(entries, species.label, 'mass', 'masses')
                source = f'read from {entries[0][0]}'
            else:
                species.mass = _standard_mass(species.label)
                source = 'the standard atomic weight'
            sentences.append(f'masses.{species.label} = {species.mass}, {source}')
    return sentences


def _only_value(entries, label, name, section):
    """The value ``name`` that the files give for a species, the same in all of them."""
    values = {entry[name] for _, entry in entries}
    if len(values) > 1:
        raise StructureError(f'{section}.{label}: the files give different values, write the one to '
                             'use: ' + ', '.join(f'{entry[name]} in {file}' for file, entry in entries))
    return values.pop()


def _standard_mass(label):
    """Standard atomic weight, in amu, of the element of a species label (``Fe1``: iron)."""
    from ase.data import atomic_masses, atomic_numbers
    from ase.io.espresso import label_to_symbol
    return float(atomic_masses[atomic_numbers[label_to_symbol(label)]])


def resolve_slab_kpoints(settings):
    """Fill the grid of k-points of the slabs that the settings do not give, with ``kpoints: auto``.

    The grid of a slab is the one of its file, an input or an output of pw.x
    (``engines.qe.kgrid``). Nothing is read with the other forms of
    ``kpoints``, or for a slab whose ``kpoints`` is in the settings.

    Parameters
    ----------
    settings : xinterface.core.settings.Settings
        With ``interface``; ``kpoints`` and ``kpoints_file`` of its slabs are
        changed in place.

    Returns
    -------
    list of str
        One sentence for each grid read, with the file it comes from.

    Raises
    ------
    StructureError
        If a file does not give the grid: ``kpoints`` of the slab has to.
    """
    if settings.interface is None or settings.kpoints.mode != 'auto':
        return []
    # Imported here: the reading of the files of pw.x belongs to the engine.
    from xinterface.core.settings.schema import KPoints, grid_refused
    from xinterface.engines.qe.kgrid import KGridError, read_grid

    sentences = []
    for i, slab in enumerate(settings.interface.slabs):
        if slab.kpoints is not None or not slab.file:
            continue
        path = structure_path(settings, slab.file, f'interface.slabs[{i}].file')
        try:
            fmt = detect_format(path)
            if fmt not in ('pwi', 'pwo'):
                raise KGridError('it is not an input or an output of pw.x')
            grid, offset = _read_once(read_grid, path, fmt)
            if grid_refused(grid, offset):
                raise KGridError(grid_refused(grid, offset))
        except KGridError as error:
            raise StructureError(
                f'interface.slabs[{i}].kpoints: kpoints: auto needs the grid used for the slab, and '
                f'{path} does not give it: {error}; write it here, e.g. kpoints: 8 8 1 0 0 0') from None
        slab.kpoints, slab.kpoints_file = KPoints('automatic', list(grid), list(offset)), slab.file
        sentences.append(f'interface.slabs[{i}].kpoints = {" ".join(map(str, [*grid, *offset]))}, '
                         f'read from {slab.file}')
    return sentences


def load_workflow_slabs(settings):
    """The two slabs of the interface workflow.

    Parameters
    ----------
    settings : xinterface.core.settings.Settings
        With ``interface``.

    Returns
    -------
    list of WorkflowSlab
        In the order of ``interface.slabs``; the matching decides which
        one is on top.

    Raises
    ------
    StructureError
        If the settings have no ``interface``, or a slab cannot be read or
        used by the workflow.
    """
    if settings.interface is None:
        raise StructureError('the settings have no interface')
    slabs = []
    for i, params in enumerate(settings.interface.slabs):
        path = structure_path(settings, params.file, f'interface.slabs[{i}].file')
        slabs.append(read_workflow_slab(path, params.miller))
    return slabs
