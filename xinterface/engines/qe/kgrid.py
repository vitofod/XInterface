# Author: Vito Foderà
# Created: 2026-12-19

"""Grid of k-points of a pw.x calculation, read from its input or from its output.

With ``kpoints: auto`` the workflow takes the k-points of the interface from
those used for its two slabs (``workflows/interface/kpoints.py``). When the
file of a slab is an input or an output of pw.x, the grid is in it:

- the input gives it in ``K_POINTS``;
- the output lists only the k-points that pw.x made of it. pw.x keeps one point
  for all those that a symmetry of the lattice makes equivalent, with the weight
  of all of them, and lists some of them again where the atoms break the
  symmetry (``kpoint_grid.f90`` and ``irrek.f90`` of pw.x). What the list and
  the grid have in common is the weight of each star, the set of the points
  equivalent by the symmetries of the lattice: ``grid_of_points`` looks for the
  grid that gives every star its weight.

More than one grid may do so: they are the same calculation to pw.x, with the
same points and weights, but their densities may differ. In a hexagonal cell
3 3 1 1 1 0 and 3 6 1 1 0 0 give the same list. The one with the fewest points
is read. It has the density of the grid of the input whenever that grid has no
shift, or a shift along both vectors; with a shift along one vector only it may
have half of it, and ``kpoints`` of the slab in the settings gives the grid.

Only the divisions along a and b are looked for in an output: the calculation
of a slab needs no more than one along c.
"""

import itertools
import re
from pathlib import Path

import numpy as np
from ase.io.espresso import read_fortran_namelist

from .results import _axes
from .status import PwOutputError, _last_run

# Largest number of divisions looked for along a vector of the cell.
MAX_DIVISIONS = 48
# Distance, in crystal coordinates, below which two k-points are the same: pw.x prints seven
# decimals of their coordinates and six of the cell.
SAME_POINT = 1e-4
# Distance of a k-point from the points of a grid, in divisions, below which it is one of them.
ON_GRID = 1e-3
# Relative tolerance on the metric of the cell for its symmetries.
SAME_METRIC = 1e-3

_COUNT = re.compile(r'number of k points=\s*(\d+)')
_POINT = re.compile(r'k\(\s*\d+\)\s*=\s*\((.{36})\),\s*wk\s*=\s*(\S+)')


class KGridError(ValueError):
    """A file of pw.x that does not give the grid of its k-points."""


def read_grid(path, fmt):
    """Grid of the k-points of an input or output of pw.x.

    Parameters
    ----------
    path : path-like
    fmt : {'pwi', 'pwo'}
        Input or output; of an output with several runs, the last one.

    Returns
    -------
    grid, offset : list of int
        Three divisions and three shifts, as in ``K_POINTS automatic``.

    Raises
    ------
    KGridError
        If the file does not give a grid.
    """
    if fmt == 'pwi':
        with open(path) as f:
            _, card_lines = read_fortran_namelist(f)
        return input_grid(card_lines)
    return output_grid(Path(path).read_text(encoding='utf-8', errors='replace'))


def input_grid(card_lines):
    """Grid of the card ``K_POINTS`` of an input.

    Parameters
    ----------
    card_lines : list of str
        Lines of the cards, without comments and empty lines
        (``ase.io.espresso.read_fortran_namelist``).
    """
    for i, line in enumerate(card_lines):
        words = re.sub(r'[(){}]', ' ', line).lower().split()
        if words[:1] != ['k_points']:
            continue
        kind = words[1] if len(words) > 1 else 'tpiba'
        if kind == 'gamma':
            return [1, 1, 1], [0, 0, 0]
        if kind != 'automatic':
            raise KGridError(f'its K_POINTS {kind} is a list of points, not a grid')
        line = ''.join(card_lines[i + 1:i + 2])
        numbers = [int(n) for n in line.replace(',', ' ').split()[:6] if n.lstrip('+-').isdigit()]
        if len(numbers) < 6:
            raise KGridError(f'its K_POINTS automatic needs six integers, got {line.strip()!r}')
        return numbers[:3], numbers[3:]
    raise KGridError('it has no K_POINTS')


def output_grid(text):
    """Grid of the k-points listed in the last run of an output."""
    try:
        run, _, _ = _last_run(text)
        axes = np.array(_axes(run))
    except PwOutputError as error:
        raise KGridError(str(error)) from None
    start = next((i for i, line in enumerate(run) if _COUNT.search(line)), None)
    if start is None:
        raise KGridError('its last run does not give the number of k-points')
    count = int(_COUNT.search(run[start])[1])
    listed = list(itertools.islice(filter(None, map(_POINT.search, run[start:])), count))
    if len(listed) < count:
        raise KGridError(f'it lists {len(listed)} of its {count} k-points (from 100 k-points on, '
                         "pw.x lists them only with verbosity = 'high')")
    # Cartesian coordinates in units of 2π/alat times the vectors of the cell in units of alat:
    # crystal coordinates.
    points = np.array([[float(point[1][n:n + 12]) for n in (0, 12, 24)] for point in listed]) @ axes.T
    found = grid_of_points(points[:, :2], [float(point[2]) for point in listed], axes[:2])
    if found is None:
        raise KGridError(f'its {count} k-points are not those of a uniform grid')
    (n1, n2), (s1, s2) = found
    return [n1, n2, 1], [s1, s2, 0]


def grid_of_points(points, weights, vectors):
    """Uniform grid of the plane that pw.x turned into a list of k-points.

    Parameters
    ----------
    points : array_like, shape (n, 2)
        Crystal coordinates of the k-points along the first two reciprocal vectors.
    weights : array_like, shape (n,)
    vectors : array_like, shape (2, 3)
        The vectors a and b of the cell, in any unit.

    Returns
    -------
    tuple or None
        ``((n1, n2), (s1, s2))``, divisions and shifts as in ``K_POINTS
        automatic``: the grid with the fewest points that gives every star its
        weight (see the module notes); of 6 x 4 and 4 x 6 in a cell whose
        symmetries exchange a and b, the second. None when no grid does.
    """
    symmetries = plane_symmetries(vectors)
    stars, total = [], []       # points of each star, and the weight listed for them
    for point, weight in zip(np.asarray(points, float), weights):
        known = next((i for i, star in enumerate(stars) if _same(star, point).any()), None)
        if known is not None:
            total[known] += weight
            continue
        star = []
        for image in symmetries @ point:
            if not star or not _same(np.array(star), image).any():
                star.append(image)
        stars.append(np.array(star))
        total.append(weight)
    total = np.array(total) / sum(total)
    star_of = np.repeat(np.arange(len(stars)), [len(star) for star in stars])
    members = np.concatenate(stars)

    sizes = itertools.product(range(1, MAX_DIVISIONS + 1), repeat=2)
    for size in sorted(sizes, key=lambda n: (n[0] * n[1], abs(n[0] - n[1]))):
        expected = total * size[0] * size[1]
        if np.abs(expected - np.rint(expected)).max() > 0.01:
            continue
        for shift in ((0, 0), (1, 1), (1, 0), (0, 1)):
            divisions = members * size - np.array(shift) / 2
            on_grid = (np.abs(divisions - np.rint(divisions)) < ON_GRID).all(axis=1)
            if np.array_equal(np.bincount(star_of, on_grid, len(stars)), np.rint(expected)):
                return size, shift
    return None


def plane_symmetries(vectors):
    """Symmetries of the lattice of two vectors, as they act on crystal coordinates.

    Parameters
    ----------
    vectors : array_like, shape (2, 3)

    Returns
    -------
    numpy.ndarray, shape (n, 2, 2)
        The integer matrices that keep the lengths and the angle of the two
        vectors, the inversion among them: each turns the crystal coordinates
        of a k-point into those of an equivalent one.
    """
    vectors = np.asarray(vectors, float)
    metric = vectors @ vectors.T
    matrices = np.array(list(itertools.product(range(-2, 3), repeat=4))).reshape(-1, 2, 2)
    moved = matrices @ metric @ matrices.swapaxes(1, 2)
    return matrices[np.abs(moved - metric).max(axis=(1, 2)) < SAME_METRIC * metric.max()]


def _same(points, point):
    """Which of ``points`` are ``point``, up to a reciprocal lattice vector."""
    difference = points - point
    return (np.abs(difference - np.rint(difference)) < SAME_POINT).all(axis=1)
