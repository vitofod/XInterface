# Author: Vito Foderà
# Created: 2026-12-19

"""Tests of the grid of k-points read from the files of pw.x (``xinterface.engines.qe.kgrid``).

pw.x prints the points that the symmetries leave of a grid, not the grid.
``printed_points`` makes that list as pw.x does (``kpoint_grid.f90``, then
``irrek.f90``), with exact fractions and the symmetries of the lattice written
by hand, independently of the module.
"""

import itertools
from collections import Counter
from fractions import Fraction

import numpy as np
import pytest

from xinterface.engines.qe.kgrid import (KGridError, grid_of_points, input_grid, output_grid,
                                         plane_symmetries, read_grid)

# The vectors a and b of a cell and the generators of the symmetries of its lattice, as they act on
# the crystal coordinates of a k-point.
INVERSION = ((-1, 0), (0, -1))
EXCHANGE = ((0, 1), (1, 0))
LATTICES = {
    'square': (((1, 0), (0, 1)), [((0, 1), (-1, 0)), EXCHANGE]),
    'rectangular': (((1, 0), (0, 1.4)), [((-1, 0), (0, 1)), INVERSION]),
    'hexagonal': (((1, 0), (-0.5, 0.75 ** 0.5)), [((1, 1), (-1, 0)), EXCHANGE]),
    'centred': (((1, 0), (0.36, 0.8704 ** 0.5)), [EXCHANGE, INVERSION]),
    'oblique': (((1, 0), (0.23, 1.47)), [INVERSION]),
}
NUMBER_OF_SYMMETRIES = {'square': 8, 'rectangular': 4, 'hexagonal': 12, 'centred': 4, 'oblique': 2}


def group(generators):
    """Every product of the generators."""
    found = {((1, 0), (0, 1))}
    while True:
        products = {tuple(tuple(sum(a[i][k] * b[k][j] for k in range(2)) for j in range(2))
                          for i in range(2)) for a in found for b in generators}
        if products <= found:
            return found
        found |= products


def images(point, symmetries):
    """The points equivalent to ``point``, in the first cell of the reciprocal lattice."""
    return {tuple((m[i][0] * point[0] + m[i][1] * point[1]) % 1 for i in range(2))
            for m in symmetries}


def stars(size, shift, symmetries):
    """``{star: weight}`` of a grid: what pw.x makes of it depends only on this."""
    points = itertools.product(*([Fraction(2 * i + s, 2 * n) for i in range(n)]
                                 for n, s in zip(size, shift)))
    total = Counter(frozenset(images(point, symmetries)) for point in points)
    return {star: Fraction(count, size[0] * size[1]) for star, count in total.items()}


def printed_points(size, shift, lattice, crystal):
    """``[(point, weight)]`` listed by pw.x: each star split in the orbits of the crystal."""
    listed = []
    for star, weight in stars(size, shift, lattice).items():
        left = set(star)
        while left:
            orbit = images(min(left), crystal)
            listed.append((min(orbit), weight * Fraction(len(orbit), len(star))))
            left -= orbit
    return listed


@pytest.mark.parametrize('name', LATTICES)
def test_symmetries_of_a_lattice(name):
    vectors, generators = LATTICES[name]
    found = {tuple(map(tuple, m)) for m in plane_symmetries(3.7 * np.array(vectors)).tolist()}
    assert found == group(generators) and len(found) == NUMBER_OF_SYMMETRIES[name]


@pytest.mark.parametrize('crystal', ['symmetric', 'without symmetries'])
@pytest.mark.parametrize('name', LATTICES)
def test_grid_of_the_points_of_pw_x(name, crystal):
    """The grid, or a smaller one that is the same points to pw.x, for every grid and shift."""
    vectors, generators = LATTICES[name]
    lattice = group(generators)
    # Time reversal makes k and -k equivalent in a crystal without symmetries too.
    kept = lattice if crystal == 'symmetric' else group([INVERSION])
    smaller = []
    for size in ((1, 1), (2, 2), (3, 3), (4, 4), (6, 6), (1, 3), (2, 1), (3, 2), (2, 4), (4, 3)):
        for shift in itertools.product((0, 1), repeat=2):
            listed = printed_points(size, shift, lattice, kept)
            # The digits that pw.x prints.
            points = [[round(float(x), 7) for x in point] for point, _ in listed]
            found = grid_of_points(points, [round(float(w), 7) for _, w in listed], vectors)
            assert found is not None, (size, shift)
            if found != (size, shift):
                assert stars(*found, lattice) == stars(size, shift, lattice), (size, shift, found)
                assert np.prod(found[0]) <= np.prod(size)
                smaller.append((size, shift, found))
    if name in ('rectangular', 'oblique'):
        assert smaller == []
    if name == 'hexagonal':
        # 2 x 4 shifted along one vector is 2 x 2 shifted along both.
        assert ((2, 4), (1, 0), ((2, 2), (1, 1))) in smaller


@pytest.mark.parametrize('name, supercell', [
    ('hexagonal', ((1, 0), (0, 1))), ('hexagonal', ((2, 0), (0, 1))), ('centred', ((1, 0), (0, 1))),
    ('hexagonal', ((1, 0), (1, 1))), ('rectangular', ((1, 0), (1, 1))), ('square', ((2, 0), (0, 1))),
])
def test_only_a_shift_along_one_side_can_hide_the_density(name, supercell):
    """Without shifts, or with both, a grid is read with its own density.

    pw.x does the same calculation with 2 x 4 shifted along one vector of a hexagonal cell and
    with 2 x 2 shifted along both: the smaller is read, of half the density.
    """
    vectors = np.array(supercell) @ np.array(LATTICES[name][0], float)
    symmetries = {tuple(map(tuple, m)) for m in plane_symmetries(vectors).tolist()}
    lengths = np.linalg.norm(np.linalg.inv(vectors), axis=0)
    lower = set()
    for size in itertools.product(range(1, 7), repeat=2):
        for shift in itertools.product((0, 1), repeat=2):
            total = stars(size, shift, symmetries)
            points = [[float(x) for x in min(star)] for star in total]
            found, _ = grid_of_points(points, [float(w) for w in total.values()], vectors)
            density, read = (max(n / length for n, length in zip(s, lengths)) for s in (size, found))
            assert read < density + 1e-9
            if read < density - 1e-9:
                lower.add(shift)
    assert lower <= {(1, 0), (0, 1)}
    if (name, supercell) in (('hexagonal', ((1, 0), (0, 1))), ('hexagonal', ((2, 0), (0, 1)))):
        assert lower


def test_points_of_no_grid():
    square = LATTICES['square'][0]
    assert grid_of_points([[0, 0], [0.1234, 0.31]], [0.3, 0.7], square) is None
    # A path: the weights are equal, the stars are not.
    assert grid_of_points([[0, 0], [0.25, 0], [0.5, 0]], [1, 1, 1], square) is None


# --- files --------------------------------------------------------------------------------

OUTPUT = """
     Program PWSCF v.7.2 starts on 19Dec2026 at 10: 0: 0

     bravais-lattice index     =            0
     lattice parameter (alat)  =       9.4100  a.u.

     celldm(1)=   9.410000  celldm(2)=   0.000000  celldm(3)=   0.000000

     crystal axes: (cart. coord. in units of alat)
               a(1) = (   1.000000   0.000000   0.000000 )
               a(2) = (  -0.500000   0.866025   0.000000 )
               a(3) = (   0.000000   0.000000   5.000000 )

     reciprocal axes: (cart. coord. in units 2 pi/alat)
               b(1) = (  1.000000  0.577350  0.000000 )
               b(2) = (  0.000000  1.154701  0.000000 )
               b(3) = (  0.000000  0.000000  0.200000 )

     number of k points= {count:>5}  Marzari-Vanderbilt smearing, width (Ry)=  0.0200
{points}
"""
RECIPROCAL = np.linalg.inv([[1, 0, 0], [-0.5, 0.866025, 0], [0, 0, 5]]).T


def pw_output(size, shift, count=None, listed=True):
    """Output of pw.x for a hexagonal slab without symmetries, with the points of a grid."""
    lattice = group(LATTICES['hexagonal'][1])
    points = printed_points(size, shift, lattice, group([INVERSION]))
    lines = ['                       cart. coord. in units 2pi/alat']
    for i, (point, weight) in enumerate(points, 1):
        # One side of the cell as pw.x prints them: in (-1/2, 1/2], and negative too.
        x, y, z = np.array([float(x) - round(float(x)) for x in point] + [0]) @ RECIPROCAL
        lines.append(f'        k({i:5d}) = ({x:12.7f}{y:12.7f}{z:12.7f}), wk ={float(2 * weight):12.7f}')
    if not listed:
        lines = ['     Number of k-points >= 100: set verbosity=\'high\' to print them.']
    return OUTPUT.format(count=len(points) if count is None else count, points='\n'.join(lines))


@pytest.mark.parametrize('size, shift, expected', [
    ((3, 3), (1, 1), ([3, 3, 1], [1, 1, 0])),
    ((8, 8), (0, 0), ([8, 8, 1], [0, 0, 0])),
    # The symmetries of a hexagonal cell exchange a and b: the same points, and the same density.
    ((6, 4), (0, 1), ([4, 6, 1], [1, 0, 0])),
    ((1, 1), (0, 0), ([1, 1, 1], [0, 0, 0])),
])
def test_grid_of_an_output(tmp_path, size, shift, expected):
    (tmp_path / 'slab.pwo').write_text(pw_output(size, shift))
    assert read_grid(tmp_path / 'slab.pwo', 'pwo') == expected


def test_the_last_run_of_an_output_counts():
    text = pw_output((3, 3), (0, 0)) + pw_output((4, 4), (0, 0))
    assert output_grid(text) == ([4, 4, 1], [0, 0, 0])


@pytest.mark.parametrize('text, message', [
    (pw_output((15, 15), (0, 0), listed=False), "lists 0 of its 113 k-points .*verbosity = 'high'"),
    (pw_output((4, 4), (0, 0)).replace('number of k points=', 'k points:'),
     'does not give the number of k-points'),
    (pw_output((4, 4), (0, 0)).replace('wk =   0.1250000', 'wk =   0.2000000', 1),
     'its 10 k-points are not those of a uniform grid'),
    ('not an output\n', 'not a pw.x output'),
], ids=['not-listed', 'no-count', 'weights', 'other-file'])
def test_output_that_does_not_give_the_grid(text, message):
    with pytest.raises(KGridError, match=message):
        output_grid(text)


@pytest.mark.parametrize('card, expected', [
    (['K_POINTS automatic', '4 4 1 1 1 0'], ([4, 4, 1], [1, 1, 0])),
    (['K_POINTS {automatic}', '6 6 1 0 0 0'], ([6, 6, 1], [0, 0, 0])),
    (['k_points (AUTOMATIC)', '2 8 1 0 1 0'], ([2, 8, 1], [0, 1, 0])),
    (['K_POINTS gamma'], ([1, 1, 1], [0, 0, 0])),
])
def test_grid_of_an_input(card, expected):
    lines = ['ATOMIC_SPECIES', 'Cu 63.546 Cu.upf', *card, 'CELL_PARAMETERS angstrom']
    assert input_grid(lines) == expected


def test_grid_of_an_input_file(tmp_path):
    path = tmp_path / 'slab.pwi'
    path.write_text("&CONTROL\n/\n&SYSTEM\n  ibrav = 0\n/\n&ELECTRONS\n/\n"
                    '! K_POINTS gamma\nK_POINTS automatic  ! of the slab\n\n  5 5 1  0 0 0\n')
    assert read_grid(path, 'pwi') == ([5, 5, 1], [0, 0, 0])


@pytest.mark.parametrize('card, message', [
    (['K_POINTS tpiba', '1', '0 0 0 1'], 'K_POINTS tpiba is a list of points, not a grid'),
    (['K_POINTS', '1', '0 0 0 1'], 'K_POINTS tpiba is a list'),
    (['K_POINTS crystal_b', '2', '0 0 0 9', '0.5 0 0 9'], 'K_POINTS crystal_b is a list'),
    ([], 'has no K_POINTS'),
])
def test_input_that_does_not_give_the_grid(card, message):
    with pytest.raises(KGridError, match=message):
        input_grid(['ATOMIC_SPECIES', 'Cu 63.546 Cu.upf', *card])
