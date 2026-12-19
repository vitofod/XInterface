# Author: Vito Foderà
# Created: 2026-12-19

"""Tests of the k-points of the interface workflow (``xinterface.workflows.interface.kpoints``).

The rule of ``kpoints: auto``, the grids of the slabs read when the settings
are loaded, the entry that ``match`` writes and the calculations made with it.
The grids given by hand are checked with each step (``GIVEN_KPOINTS`` of
``test_pes``), the whole workflow with ``kpoints: auto`` in
``test_interface_chain``.
"""

import logging
import math
import shutil

import numpy as np
import pytest

from cli_helpers import SYSTEM, write_run
from test_pes import document, edit_config, pes_run
from test_qe_kgrid import pw_output
from test_species_auto import write_pwi
from xinterface.cli.run import build_orchestrator, load_run
from xinterface.core.settings import SettingsError
from xinterface.core.settings.schema import KPoints
from xinterface.core.store import PrerequisiteError, check_prerequisites, is_done, read_system
from xinterface.core.structures import inputs as structure_inputs
from xinterface.execution.layout import system_dir
from xinterface.execution.orchestrator import OrchestratorError
from xinterface.workflows.interface import pes
from xinterface.workflows.interface.kpoints import (COMP_PARAMS, calculation_kpoints, grid_text,
                                                    interface_kpoints)
from xinterface.workflows.interface.match import (MatchStep, cell_parameters, kpoints_expected,
                                                  match_entries, match_provenance)

KDENS = 'kpoints: {kdens: 7.5}'


# --- rule ---------------------------------------------------------------------------------

def plane(a, b, gamma=90.0):
    """``(a, b, gamma, area)`` of a cell, as ``match.cell_parameters``."""
    return a, b, gamma, a * b * math.sin(math.radians(gamma))


def slab(grid, cell, supercell=None, swapped=False, name='slab'):
    return {'id': name, 'kpoints': KPoints('automatic', grid, [0, 0, 0]), 'swapped': swapped,
            'cell': cell, 'supercell': supercell or cell}


def test_grid_of_two_square_slabs_on_a_larger_cell():
    found = interface_kpoints([slab([8, 8, 1], plane(4, 4), plane(12, 12), name='first'),
                               slab([6, 6, 1], plane(3, 3), plane(12, 12), name='second')])
    # 8 divisions on a third of the reciprocal length, 6 on a fourth of it: the larger, rounded up.
    assert [s['needed'] for s in found['slabs']] == [pytest.approx([8 / 3] * 2), pytest.approx([1.5] * 2)]
    assert (found['grid'], found['offset']) == ([3, 3, 1], [0, 0, 0])
    assert found['kdens'] == pytest.approx(8 * 4 / (2 * math.pi))
    assert [s['id'] for s in found['slabs']] == ['first', 'second']


def test_grid_is_enough_for_both_slabs_and_no_larger():
    rng = np.random.default_rng(0)
    for _ in range(300):
        slabs, needed = [], []
        for _ in range(2):
            a, b = rng.uniform(2.5, 9, 2)
            gamma = rng.uniform(55, 125)
            grid = [int(n) for n in rng.integers(1, 13, 2)] + [1]
            cell = plane(a, b, gamma)
            supercell = plane(*rng.uniform(5, 25, 2), rng.uniform(55, 125))
            slabs.append(slab(grid, cell, supercell))
            # The same numbers from the vectors.
            reciprocal = [2 * np.pi * np.linalg.inv(
                [[a, 0], [b * np.cos(np.radians(g)), b * np.sin(np.radians(g))]]).T
                for a, b, g, _ in (cell, supercell)]
            lengths, big = (np.linalg.norm(vectors, axis=1) for vectors in reciprocal)
            needed.append(big * max(grid[:2] / lengths))
        found = np.array(interface_kpoints(slabs)['grid'][:2])
        needed = np.max(needed, axis=0)
        assert (found >= needed - 0.01).all()
        assert ((found == 1) | (found - 1 < needed - 0.01)).all()


@pytest.mark.parametrize('mismatch', [0.998, 1.0, 1.002])
def test_supercell_of_twice_the_cell_takes_half_of_the_divisions(mismatch):
    cell = plane(2.5, 2.5, 120)
    twice = plane(5 * mismatch, 5 * mismatch, 120)
    assert interface_kpoints([slab([8, 8, 1], cell, twice)])['grid'] == [4, 4, 1]


def test_highest_density_of_the_two_directions():
    # 8 divisions on 4 angstrom, 2 on 12 angstrom: too few along the second, which the interface
    # does not inherit.
    assert interface_kpoints([slab([8, 2, 1], plane(4, 12))])['grid'] == [8, 3, 1]


def test_grid_refers_to_the_vectors_of_the_file():
    # The file has a = 10 and b = 3 angstrom; its left-handed cell was turned into a = 3, b = 10.
    found = interface_kpoints([slab([2, 7, 1], plane(3, 10), swapped=True)])
    assert found['grid'] == [7, 3, 1] and found['slabs'][0]['grid'] == [2, 7, 1]
    assert interface_kpoints([slab([7, 2, 1], plane(3, 10))])['grid'] == [7, 3, 1]


def test_slab_at_the_gamma_point():
    large = {**slab([1, 1, 1], plane(20, 20)), 'kpoints': KPoints('gamma')}
    found = interface_kpoints([large])
    assert found['grid'] == [1, 1, 1]
    assert grid_text(found['slabs'][0]['grid'], found['slabs'][0]['offset']) == '1 1 1 0 0 0'


# --- grids of the slabs -------------------------------------------------------------------

@pytest.fixture
def two_files(tmp_path):
    """A run with ``kpoints: auto``, a slab that is a pw.x input and one that is an output."""
    run_dir = write_run(tmp_path, steps=('match',))
    edit_config(run_dir, KDENS, 'kpoints: auto')
    edit_config(run_dir, 'slabs/Cu111.extxyz', 'slabs/Cu111.pwi')
    edit_config(run_dir, 'slabs/Al111.extxyz', 'slabs/Al111.pwo')
    slabs = run_dir / 'slabs'
    slabs.mkdir()
    write_pwi(slabs / 'Cu111.pwi', [('Cu', 63.546, 'Cu.UPF')])
    text = (slabs / 'Cu111.pwi').read_text()
    (slabs / 'Cu111.pwi').write_text(text.replace('K_POINTS gamma', 'K_POINTS automatic\n8 8 1 1 1 0'))
    (slabs / 'Al111.pwo').write_text(pw_output((6, 6), (0, 0)))
    return run_dir


def test_grids_read_from_the_files_of_pw_x(two_files):
    settings = load_run(two_files)
    assert [s.kpoints for s in settings.interface.slabs] == [
        KPoints('automatic', [8, 8, 1], [1, 1, 0]), KPoints('automatic', [6, 6, 1], [0, 0, 0])]
    assert settings.files_read[-2:] == [
        f'interface.slabs[0].kpoints = 8 8 1 1 1 0, read from {two_files / "slabs" / "Cu111.pwi"}',
        f'interface.slabs[1].kpoints = 6 6 1 0 0 0, read from {two_files / "slabs" / "Al111.pwo"}']


def test_grid_of_the_settings_wins_over_the_file(two_files):
    edit_config(two_files, 'id: Cu111\n', 'id: Cu111\n      kpoints: 9 9 1\n')
    (two_files / 'slabs' / 'Cu111.pwi').unlink()
    settings = load_run(two_files)
    assert settings.interface.slabs[0].kpoints == KPoints('automatic', [9, 9, 1], [0, 0, 0])
    assert not any('slabs[0]' in sentence for sentence in settings.files_read)


def test_files_are_read_once_while_they_do_not_change(two_files, monkeypatch):
    monkeypatch.setattr(structure_inputs, '_READ', {})
    load_run(two_files)
    known = dict(structure_inputs._READ)
    load_run(two_files)
    assert structure_inputs._READ == known and len(known) == 2
    path = two_files / 'slabs' / 'Al111.pwo'
    path.write_text(pw_output((5, 5), (0, 0)) + '\n')
    assert load_run(two_files).interface.slabs[1].kpoints.grid == [5, 5, 1]


@pytest.mark.parametrize('file, text, reason', [
    ('Cu111.extxyz', '', 'it is not an input or an output of pw.x'),
    ('Cu111.pwi', '&CONTROL\n/\nK_POINTS tpiba\n1\n0 0 0 1\n', 'its K_POINTS tpiba is a list of points'),
    ('Cu111.pwo', pw_output((15, 15), (0, 0), listed=False), 'it lists 0 of its 113 k-points'),
])
def test_file_that_does_not_give_the_grid(two_files, file, text, reason):
    edit_config(two_files, 'slabs/Cu111.pwi', f'slabs/{file}')
    (two_files / 'slabs' / file).write_text(text)
    with pytest.raises(SettingsError) as error:
        load_run(two_files)
    message = str(error.value)
    assert 'interface.slabs[0].kpoints: kpoints: auto needs the grid used for the slab' in message
    assert str(two_files / 'slabs' / file) in message and reason in message
    assert message.endswith('write it here, e.g. kpoints: 8 8 1 0 0 0')


@pytest.mark.parametrize('kpoints', [KDENS, 'kpoints: 6 6 1 0 0 0', 'kpoints: gamma'])
def test_other_forms_read_no_grid(two_files, kpoints):
    edit_config(two_files, 'kpoints: auto', kpoints)
    shutil.rmtree(two_files / 'slabs')
    settings = load_run(two_files)
    assert [s.kpoints for s in settings.interface.slabs] == [None, None]


# --- match --------------------------------------------------------------------------------

@pytest.fixture(scope='module')
def auto_run(tmp_path_factory):
    """The example with ``kpoints: auto``, its slabs with their grids, after the analysis of match."""
    run_dir = pes_run(tmp_path_factory.mktemp('auto'))
    edit_config(run_dir, KDENS, 'kpoints: auto')
    edit_config(run_dir, 'id: Cu111\n', 'id: Cu111\n      kpoints: 12 12 1\n')
    edit_config(run_dir, 'id: Al111\n', 'id: Al111\n      kpoints: 14 14 1 1 1 0\n')
    MatchStep().analyse(run_dir, SYSTEM, [])
    return run_dir


@pytest.fixture
def auto_copy(auto_run, tmp_path):
    shutil.copytree(auto_run, tmp_path / 'copy')
    return tmp_path / 'copy'


def grid_of(run_dir):
    found = document(run_dir)['comp_params']
    return found['grid'], found['offset']


def test_match_writes_the_grid_of_the_interface(auto_run):
    doc = document(auto_run)
    found = doc['comp_params']
    assert list(found) == ['kdens', 'grid', 'offset', 'slabs']
    # Al is on top: first, as in match.output.
    assert [(s['id'], s['grid'], s['offset']) for s in found['slabs']] == [
        ('Al111', [14, 14, 1], [1, 1, 0]), ('Cu111', [12, 12, 1], [0, 0, 0])]
    interface = pes._structure(doc['structure']['init']['interface'])
    lengths = interface.lattice.reciprocal_lattice.abc[:2]
    densities = [s['kdens'] for s in found['slabs']]
    assert found['kdens'] == max(densities)
    # Against the strained cell: the strain of a slab moves the divisions it needs by as much.
    needed = np.array(lengths) * max(densities)
    assert (np.abs(np.array(found['grid'][:2]) - needed) < 1.03).all()
    assert found['grid'][2] == 1 and found['offset'] == [0, 0, 0]
    assert 1 < found['grid'][0] < 12


def test_match_tells_the_grid(auto_run, caplog):
    grid = grid_text(*grid_of(auto_run))
    output = (system_dir(auto_run, SYSTEM) / 'match' / 'match.output').read_text(encoding='utf-8')
    assert f'# Grid of the interface and of its slabs, in every calculation: {grid}\n' in output
    assert '14 14 1 1 1 0' in output and '12 12 1 0 0 0' in output
    with caplog.at_level(logging.INFO, logger='xinterface'):
        MatchStep().analyse(auto_run, SYSTEM, [])
    assert f'k-points of the interface: {grid}, from the grids of the slabs (Al111 14 14 1 1 1 0, ' \
        'Cu111 12 12 1 0 0 0)' in caplog.text


def test_the_grid_has_its_own_provenance(auto_run):
    stored = read_system(system_dir(auto_run, SYSTEM))
    settings = load_run(auto_run)
    (expected,) = kpoints_expected(settings).values()
    assert stored.provenance(COMP_PARAMS) == expected
    assert expected.parameters['slab_kpoints'] == ['12 12 1 0 0 0', '14 14 1 1 1 0']
    assert stored.provenance(match_entries()[0]) == match_provenance(settings) != expected
    assert MatchStep().done(auto_run, SYSTEM)


def test_another_grid_of_a_slab_asks_for_match_again(auto_copy):
    edit_config(auto_copy, 'kpoints: 12 12 1', 'kpoints: 24 24 1')
    assert not MatchStep().done(auto_copy, SYSTEM)
    # Only for the grid: the interface is still the one that match would give.
    sdir = system_dir(auto_copy, SYSTEM)
    provenance = match_provenance(load_run(auto_copy))
    assert all(is_done(read_system(sdir), entry, provenance, sdir) for entry in match_entries())
    before, interface = grid_of(auto_copy), document(auto_copy)['structure']
    MatchStep().analyse(auto_copy, SYSTEM, [])
    assert MatchStep().done(auto_copy, SYSTEM)
    assert grid_of(auto_copy)[0][0] > before[0][0]
    assert document(auto_copy)['structure'] == interface


@pytest.mark.parametrize('kpoints', [KDENS, 'kpoints: 4 4 1'])
def test_the_interface_stays_valid_with_another_form(auto_copy, kpoints):
    edit_config(auto_copy, 'kpoints: auto', kpoints)
    assert MatchStep().done(auto_copy, SYSTEM)
    # Made again without auto, nothing is left of the grid.
    MatchStep().analyse(auto_copy, SYSTEM, [])
    assert document(auto_copy)['comp_params'] == {}
    edit_config(auto_copy, kpoints, 'kpoints: auto')
    assert not MatchStep().done(auto_copy, SYSTEM)


# --- calculations -------------------------------------------------------------------------

def test_calculations_take_the_grid_of_match(auto_copy):
    settings = load_run(auto_copy)
    inputs = pes.pes_inputs(auto_copy, SYSTEM, settings, 'pes')
    grid, offset = grid_of(auto_copy)
    assert inputs.parameters['comp_params'] == {'grid': grid, 'offset': offset}
    assert inputs.settings.kpoints == KPoints('automatic', grid, offset)
    assert inputs.settings.atomic_species == settings.atomic_species
    assert settings.kpoints.mode == 'auto'      # the settings of the run are left as they were
    calculations = pes.pes_calculations(SYSTEM, inputs)
    assert all(f'K_POINTS automatic\n{grid[0]} {grid[1]} 1  0 0 0\n' in c.input_text
               for c in calculations)
    # The same calculations as with that grid given: nothing is computed twice.
    edit_config(auto_copy, 'kpoints: auto', f'kpoints: {grid_text(grid, offset)}')
    given = pes.pes_inputs(auto_copy, SYSTEM, load_run(auto_copy), 'pes')
    assert [c.record.fingerprint for c in pes.pes_calculations(SYSTEM, given)] == \
        [c.record.fingerprint for c in calculations]


def test_the_steps_expect_the_grid_of_match(auto_copy):
    step, sdir = pes.RelaxedPesStep(), system_dir(auto_copy, SYSTEM)
    assert COMP_PARAMS in step.expected(auto_copy, SYSTEM)
    check_prerequisites(read_system(sdir), step.expected(auto_copy, SYSTEM), sdir)
    # With another grid of a slab, that of the interface is no longer the one to use.
    edit_config(auto_copy, 'kpoints: 12 12 1', 'kpoints: 24 24 1')
    with pytest.raises(PrerequisiteError, match='missing or not current: comp_params'):
        check_prerequisites(read_system(sdir), step.expected(auto_copy, SYSTEM), sdir)
    edit_config(auto_copy, 'kpoints: auto', KDENS)
    assert COMP_PARAMS not in step.expected(auto_copy, SYSTEM)


def test_without_the_grid_the_steps_wait_for_match(tmp_path):
    run_dir = pes_run(tmp_path)
    MatchStep().analyse(run_dir, SYSTEM, [])
    edit_config(run_dir, KDENS, 'kpoints: auto')
    for name in ('Cu111', 'Al111'):
        edit_config(run_dir, f'id: {name}\n', f'id: {name}\n      kpoints: 12 12 1\n')
    with pytest.raises(PrerequisiteError, match=r'entries missing: comp_params, .* run match first'):
        pes.pes_inputs(run_dir, SYSTEM, load_run(run_dir), 'pes')
    with pytest.raises(OrchestratorError, match='entries missing: comp_params'):
        build_orchestrator(run_dir, steps=['pes']).analyse_step(SYSTEM, 'pes')


def test_k_points_of_an_mlip():
    class Mlip:
        engine, kpoints = 'mlip-torchsim', None

    settings = Mlip()
    assert calculation_kpoints(settings, {}, SYSTEM) == (settings, {})


def test_cell_parameters_are_those_of_the_rule(auto_run):
    lattice = pes._structure(document(auto_run)['structure']['init']['interface']).lattice
    assert plane(lattice.a, lattice.b, lattice.gamma) == pytest.approx(cell_parameters(lattice))
