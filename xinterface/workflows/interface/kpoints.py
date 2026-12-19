# Author: Vito Foderà
# Created: 2026-12-19

"""K-points of the calculations of the interface workflow.

The calculations of an interface and of its two slabs are done in the same cell,
and their energies are combined: they use the same grid. ``kpoints`` of the
settings gives it in one of these ways (``KPoints``):

- ``{kdens: 3}``: the grid of the cell of the interface from a density, made by
  the vendored ``VaspInputSet`` for each calculation: ``round(|b_i| * kdens)``
  divisions along the two reciprocal vectors of the plane, 1 along z;
- ``6 6 1 0 0 0`` or ``gamma``: the grid given;
- ``auto``: the grid that samples the cell of the interface at least as densely
  as the denser of the two slabs was sampled in its own calculations.

With ``auto`` the rule is:

1. the density of a slab is the highest of ``N_i / |b_i|`` along its two
   reciprocal vectors, with ``N_i`` the divisions of the grid used for the slab
   (``resolve_slab_kpoints``) and ``|b_i|`` in 1/angstrom, the factor 2π
   included: the unit of ``kdens``;
2. the supercell that the matching made of the slab, before the strain, needs
   ``|B_j|`` times that density of divisions along each of its reciprocal
   vectors. A supercell twice as long in both directions needs half of the
   divisions of the slab;
3. the grid of the interface has, along each vector, the larger of the numbers
   that its two slabs need, rounded up, so that neither slab is sampled less
   than in its own calculations; one division along z and no shift.

E.g. for square cells, a slab of 4 angstrom with 8 8 1 and one of 3 angstrom
with 6 6 1, matched on a cell of 12 angstrom, need 2.67 and 1.5 divisions: the
grid is 3 3 1.

The step ``match``, which makes the cell, writes the grid in the entry
``comp_params`` of the document, and the steps after it read it there
(``calculation_kpoints``). The entry has a provenance of its own, apart from
those of the interface: an interface matched with a density or a given grid
stays valid.

Notes
-----
The same rule as XSurf for the slabs of different thickness
(``slab.kpoint_grids``): the finest spacing of the starting grid, divisions
rounded up, one along z.

To remove: TribChem gave each slab the ``kdens`` converged for its bulk, the
interface the highest of the two (``generate_interface_comp_params``,
``highput/utils/manipulate_struct.py:769-816``), and the entry ``comp_params``
of its document is the same; a custom slab took the highest of the densities
along x and y (``custom_slab.py:137-149``). Here the density is ``N_i/|b_i|``
and not ``N_i a_i/2π``, which differ in a cell that is not rectangular, and the
divisions are rounded up, where ``MeshFromDensity`` rounds to the nearest
(DEV-67).
"""

import copy
import math

from xinterface.core.settings.schema import KPoints
from xinterface.core.store import PrerequisiteError
from xinterface.vendored.highput.database.dbtools import read_one_entry

# Entry of the document with the grid of ``kpoints: auto``.
COMP_PARAMS = ('comp_params',)
# Part of a division neglected when the divisions are rounded up: the cells of two slabs that
# should be the same differ by the digits of their files and by their relaxations.
NEGLIGIBLE = 0.01


def is_auto(settings):
    """Whether the step ``match`` gives the grid: ``kpoints: auto``, with pw.x."""
    return settings.engine == 'qe' and settings.kpoints.mode == 'auto'


def reciprocal_lengths(a, b, area):
    """Lengths of the two reciprocal vectors of a plane cell, in 1/angstrom, with the factor 2π.

    Parameters
    ----------
    a, b : float
        Lengths of the vectors of the cell, in angstrom.
    area : float
        In angstrom^2.

    Returns
    -------
    tuple of float
    """
    return 2 * math.pi * b / area, 2 * math.pi * a / area


def slab_density(grid, a, b, area):
    """Density of the grid of a slab: the highest of ``N_i / |b_i|``, in the unit of ``kdens``.

    Parameters
    ----------
    grid : sequence of int
        Divisions along the reciprocal vectors of a and b.
    a, b, area : float
        As ``reciprocal_lengths``.
    """
    return max(n / length for n, length in zip(grid, reciprocal_lengths(a, b, area)))


def interface_kpoints(slabs):
    """Grid of an interface from those of its two slabs (the rule of the module notes).

    Parameters
    ----------
    slabs : list of dict
        Of each slab: ``id``; ``kpoints``, the ``KPoints`` of its calculations,
        on the vectors of its file; ``swapped``, whether the workflow exchanged
        the vectors a and b of the file (``WorkflowSlab``); ``cell`` and
        ``supercell``, each as ``(a, b, gamma, area)``
        (``match.cell_parameters``), of the slab of the workflow and of its
        supercell before the strain.

    Returns
    -------
    dict
        ``kdens``, the higher density; ``grid`` and ``offset`` of the interface;
        ``slabs``: of each slab its ``id``, ``grid``, ``offset``, ``kdens`` and
        ``needed``, the divisions that its supercell needs along a and b, not
        rounded.
    """
    found = []
    for slab in slabs:
        grid, offset = grid_of(slab['kpoints'])
        along_ab = grid[1::-1] if slab['swapped'] else grid[:2]
        a, b, _, area = slab['cell']
        density = slab_density(along_ab, a, b, area)
        a, b, _, area = slab['supercell']
        found.append({'id': slab['id'], 'grid': grid, 'offset': offset, 'kdens': density,
                      'needed': [density * length for length in reciprocal_lengths(a, b, area)]})
    grid = [max(1, math.ceil(max(needed) - NEGLIGIBLE))
            for needed in zip(*(slab['needed'] for slab in found))]
    return {'kdens': max(slab['kdens'] for slab in found), 'grid': grid + [1],
            'offset': [0, 0, 0], 'slabs': found}


def grid_of(kpoints):
    """Divisions and shifts of a ``KPoints`` that is a grid or the Gamma point."""
    if kpoints.mode == 'gamma':
        return [1, 1, 1], [0, 0, 0]
    return list(kpoints.grid), list(kpoints.offset)


def grid_text(grid, offset):
    """A grid as in the settings: ``6 6 1 0 0 0``."""
    return ' '.join(str(n) for n in (*grid, *offset))


def calculation_kpoints(settings, document, system):
    """K-points of the calculations of a step that runs pw.x or an MLIP.

    Parameters
    ----------
    settings : xinterface.core.settings.Settings
    document : dict
        The document of the system.
    system : str
        Named by the errors.

    Returns
    -------
    settings : xinterface.core.settings.Settings
        Those to write the calculations with: ``settings`` itself or, with
        ``kpoints: auto``, a copy whose ``kpoints`` is the grid found by
        ``match``, so that the input and the energy model hold that grid, as if
        it had been given.
    comp_params : dict
        The parameters of the vendored ``VaspInputSet``, recorded in the
        provenance of the step: the density, which gives the grid; or the grid,
        which takes the place of the one made there; empty with an MLIP, which
        has no k-points.

    Raises
    ------
    PrerequisiteError
        With ``kpoints: auto``, if ``match`` did not write the grid.
    """
    if settings.engine != 'qe':
        return settings, {}
    if settings.kpoints.mode == 'kdens':
        return settings, {'kdens': settings.kpoints.kdens}
    if is_auto(settings):
        found = read_one_entry(document, list(COMP_PARAMS))
        if not found:
            raise PrerequisiteError(f'{system}: entries missing: {".".join(COMP_PARAMS)}, the grid '
                                    'of kpoints: auto; run match first')
        settings = copy.copy(settings)
        settings.kpoints = KPoints('automatic', list(found['grid']), list(found['offset']))
    grid, offset = grid_of(settings.kpoints)
    return settings, {'grid': grid, 'offset': offset}
