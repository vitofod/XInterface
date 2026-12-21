# Author: Vito Foderà
# Created: 2026-12-19

"""Tests of the databases of a run and of their pages (``xinterface.database``).

The run is the finished one of the nine steps (``chain_helpers.py``): its orchestrator wrote the
database, which is compared with the files of the run. The pages are read with the test client of
Flask: no browser, no network.
"""

import contextlib
import html
import io
import json
import re
import shutil

import ase.io
import numpy as np
import pytest
from ase.db import connect
from ase.db.app import new_app
from ase.db.project import DatabaseProject
from scipy.interpolate import RegularGridInterpolator

from chain_helpers import CUCU, SHIFTS, STEPS, posix_only
from cli_helpers import fake_slurm  # noqa: F401 (fixture)
from xinterface.cli.main import main
from xinterface.cli.run import build_orchestrator
from xinterface.core.store import (Record, content_digest, read_record, read_system,
                                   write_record)
from xinterface.database import build, current, plots, web
from xinterface.execution import layout
from xinterface.execution.lock import RunLock
from xinterface.vendored.physics.tribology.pes import PES

pytestmark = posix_only


@pytest.fixture(scope='module')
def path(chain):
    """The database of the finished run, as its orchestrator left it."""
    return build.database_path(chain.run_dir, CUCU)


@pytest.fixture(scope='module')
def rows(path):
    return {row.calc_id: row for row in connect(path).select()}


@pytest.fixture
def run(chain, tmp_path):
    """A copy of the finished run, to change."""
    return shutil.copytree(chain.run_dir, tmp_path / 'copy')


@pytest.fixture(scope='module')
def app(path):
    return web.create_app([path])


@pytest.fixture(scope='module')
def client(app):
    return app.test_client()


@pytest.fixture(scope='module')
def interface(app):
    return app.config['interfaces'][CUCU]


def sdir(run_dir):
    return layout.system_dir(run_dir, CUCU)


def calculations(run_dir):
    return [read_record(sdir(run_dir), p.parent.relative_to(sdir(run_dir)).as_posix())
            for p in sorted(sdir(run_dir).glob('*/*/record.json'))]


def content(path):
    """A database without the time of its writing."""
    content = json.loads(path.read_text())
    del content['metadata']['xinterface']['written']
    return content


# --- the database --------------------------------------------------------------------------

def test_the_rows_are_the_structures_of_match_and_the_calculations(chain, rows):
    records = calculations(chain.run_dir)
    assert len(records) == 4 + 4 + 4 + len(SHIFTS) + 3
    assert list(rows)[:3] == ['match/bot_slab', 'match/top_slab', 'match/interface']
    assert sorted(rows) == sorted(list(rows)[:3] + [r.calc_id for r in records])
    for record in records:
        row, output = rows[record.calc_id], record.results['output']
        final = ase.io.read(sdir(chain.run_dir) / record.calc_id / 'structure_out.extxyz')
        assert row.energy == output['energy'] and row.status == 'completed', record.calc_id
        assert row.attempts == 1 and row.program.startswith('pw.x'), record.calc_id
        assert row.symbols == final.get_chemical_symbols()
        assert np.allclose(row.positions, final.positions, atol=1e-6)
        assert np.allclose(row.cell, final.cell[:], atol=1e-6)
        assert row.data['record']['fingerprint'] == record.fingerprint
        assert 'structure' not in row.data['record']['results']['output']


def test_the_slabs_are_told_by_the_tags_and_the_distance(chain, rows):
    interface = rows['match/interface']
    z, tags = interface.positions[:, 2], interface.toatoms().get_tags()
    assert sorted(set(tags)) == [1, 2]
    assert interface.distance == pytest.approx(z[tags == 2].min() - z[tags == 1].max())
    assert set(rows['adhesion/bot_slab'].toatoms().get_tags()) == {1}
    assert 'distance' not in rows['adhesion/bot_slab']
    # The step charge moves the interface to the middle of the cell: the distance is the same.
    assert rows['charge/min_site_interface'].distance == pytest.approx(
        rows['adhesion/interface_min'].distance, abs=1e-5)


def test_the_energies_compared_are_those_of_the_document(chain, rows):
    document = chain.document
    for surface in ('pes', 'pes_scf'):
        points = {p[0]: p for p in document[surface]['energy']['grid']['hs_unique_jm2']}
        lowest = min(p[3] for p in points.values())
        assert len(points) == 4
        for label, (_, x, y, energy) in points.items():
            row = rows[f'{surface}/{label}']
            assert row.delta_e == pytest.approx(energy - lowest, abs=1e-9)
            assert (row.shift_x, row.shift_y) == pytest.approx((x, y))
    adhesion = document['adhesion']['regular']
    for site in ('min', 'max'):
        assert (rows[f'adhesion/interface_{site}'].adhesion_energy
                == adhesion[f'{site}_site']['adhesion_energy_jm2'])
    shifts = {row.shift_z for row in rows.values() if row.step == 'ppes'}
    assert shifts == set(SHIFTS)


def test_each_row_tells_where_it_starts_from(chain, rows):
    energy = chain.document['pes']['energy']
    found = {calc_id: row.get('starts_from') for calc_id, row in rows.items()}
    assert {found.pop(f'match/{name}') for name in build.PARTS} == {None}
    assert {found.pop(c) for c in list(found) if c.startswith('pes')} == {'match/interface'}
    assert [found.pop(f'adhesion/{name}')
            for name in ('bot_slab', 'top_slab', 'interface_min', 'interface_max')] == [
        'match/bot_slab', 'match/top_slab', f'pes/{energy["min_site"]}', f'pes/{energy["max_site"]}']
    assert set(found.values()) == {'adhesion/interface_min'}


def test_the_whole_calculation_is_in_the_row(chain, rows):
    folder = sdir(chain.run_dir) / 'adhesion' / 'interface_min'
    data = rows['adhesion/interface_min'].data
    frames = ase.io.read(folder / 'trajectory.extxyz', index=':')
    assert data['files'] == {'input.pwi': (folder / 'input.pwi').read_text()}
    assert len(data['ionic_steps']['positions']) == len(frames)
    assert data['ionic_steps']['energy'] == pytest.approx([f.get_potential_energy() for f in frames])
    assert data['ionic_steps']['fmax'][-1] == pytest.approx(
        np.linalg.norm(frames[-1].get_forces(), axis=1).max())
    initial = ase.io.read(folder / 'structure_in.extxyz')
    assert np.allclose(data['initial_positions'], initial.positions)
    assert rows['pes_scf/' + chain.document['pes_scf']['energy']['min_site']].data[
        'ionic_steps'] is None


def test_the_metadata_hold_the_document_the_steps_and_the_texts(chain, path):
    info = connect(path).metadata['xinterface']
    assert info['run'] == 'run' and info['config']['name'] == 'config.yaml'
    assert info['config']['text'] == (chain.run_dir / 'config.yaml').read_text()
    assert [name for name, step in info['steps'].items() if step['status'] == 'completed'
            ] == list(STEPS)
    assert set(info['outputs']) == {p.relative_to(sdir(chain.run_dir)).as_posix()
                                    for p in sdir(chain.run_dir).glob('*/*.output')}
    assert info['document']['pes']['energy']['min_site']
    assert '@class' not in json.dumps(info['document'])


def test_the_web_interface_of_ase_shows_it(path):
    # ase db <file> -w
    client = new_app({'default': DatabaseProject.load_db_as_ase_project(
        'default', connect(path))}).test_client()
    session = re.search(r'update_table\((\d+)', client.get('/default/').text)[1]
    table = client.get(f'/update/{session}/query/0/', query_string={'query': 'step=adhesion'})
    assert table.status_code == 200 and table.text.count('id="rowentry"') == 4
    assert client.get('/default/row/1').status_code == 200


# --- its updates ---------------------------------------------------------------------------

def test_without_changes_it_is_not_written_again(run):
    path = build.database_path(run, CUCU)
    before = content(path), path.stat().st_mtime_ns
    (written,) = build.write_databases(run)
    # The copy of the run has another name: the only change.
    assert written == path and path.stat().st_mtime_ns != before[1]
    before[0]['metadata']['xinterface']['run'] = 'copy'
    assert content(path) == before[0]
    stamp = path.stat().st_mtime_ns
    build.write_databases(run)
    assert path.stat().st_mtime_ns == stamp


def test_only_the_row_of_a_changed_record_is_made_again(run, monkeypatch):
    path = build.database_path(run, CUCU)
    record = read_record(sdir(run), 'ppes/min_site_0.5')
    before = connect(path).get(calc_id=record.calc_id)
    write_record(sdir(run), Record(**record.__dict__ | {'calc_type': 'changed'}))
    made = []
    original = build._calculation_row
    monkeypatch.setattr(build, '_calculation_row',
                        lambda folder, digest: made.append(folder.name) or original(folder, digest))
    build.write_database(run, CUCU)
    after = connect(path).get(calc_id=record.calc_id)
    assert made == ['min_site_0.5'] and after.calc_type == 'changed' and after.id == before.id


def test_rows_of_another_format_are_made_again(run, monkeypatch):
    monkeypatch.setattr(build, 'FORMAT', build.FORMAT + 1)
    path = build.write_database(run, CUCU)
    assert connect(path).metadata['xinterface']['format'] == build.FORMAT
    ids = [row.id for row in connect(path).select()]
    assert ids == [row.id for row in connect(build.database_path(run, CUCU)).select()]


def test_a_calculation_prepared_and_not_run_has_its_initial_structure(run):
    record = read_record(sdir(run), 'adhesion/interface_min')
    folder = sdir(run) / record.calc_id
    write_record(sdir(run), Record(**{
        name: getattr(record, name) for name in ('system', 'step', 'label', 'calc_type', 'engine',
                                                 'energy_model', 'fingerprint', 'files')}))
    build.write_database(run, CUCU)
    row = connect(build.database_path(run, CUCU)).get(calc_id=record.calc_id)
    initial = ase.io.read(folder / 'structure_in.extxyz')
    assert row.status == 'not_started' and row.attempts == 0 and row.get('energy') is None
    assert np.allclose(row.positions, initial.positions)


def test_a_run_without_interfaces(tmp_path, capsys):
    with pytest.raises(build.DatabaseError, match='no interface made yet'):
        build.write_databases(tmp_path)
    for folder in (tmp_path, tmp_path / 'not_there'):
        assert main(['database', '-r', str(folder)]) == 1
        assert 'the step match writes it' in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_an_error_of_the_database_does_not_stop_a_pass(run, fake_slurm, monkeypatch,  # noqa: F811
                                                       caplog):
    def fail(*args):
        raise OSError('disk full')

    monkeypatch.setattr(build, 'write_database', fail)
    assert build_orchestrator(run, groups=2).run_pass().success
    assert f'{CUCU}: database not updated: OSError: disk full' in caplog.text


@pytest.mark.parametrize('step', ['ppes', 'plotpes'])   # calculations, or an analysis in a job
def test_submit_updates_the_database(run, fake_slurm, step):  # noqa: F811
    path = build.database_path(run, CUCU)
    path.unlink()
    orchestrator = build_orchestrator(run, groups=2)
    orchestrator.entry(CUCU, step)['status'] = 'running'
    orchestrator.submit_step(CUCU, step)
    assert path.is_file()


def test_a_finished_run_does_not_need_the_outputs_of_the_engine(run, fake_slurm):  # noqa: F811
    path = build.write_database(run, CUCU)
    before = content(path)
    deleted = [p for pattern in ('output.*', 'trajectory.extxyz')
               for p in sdir(run).glob(f'*/*/{pattern}')]
    assert len(deleted) > 20
    for file in deleted:
        file.unlink()
    report = build_orchestrator(run, groups=2).run_pass()
    assert report.success and report.submitted == []
    assert content(path) == before


def test_the_rows_outlive_the_folders_of_their_calculations(run):
    path = build.write_database(run, CUCU)
    before = content(path)
    for folder in sdir(run).glob('*/*/'):
        shutil.rmtree(folder)
    build.write_database(run, CUCU)
    assert content(path) == before


# --- results that are no longer those of the run --------------------------------------------

def database(run_dir):
    """The database of a run, written now: its metadata and its rows by ``calc_id``."""
    db = connect(build.write_database(run_dir, CUCU))
    return db.metadata['xinterface'], {row.calc_id: row for row in db.select()}


def results(run_dir):
    """What the pages show of a run written now: titles of the results, warnings, addresses."""
    app = web.create_app([build.write_database(run_dir, CUCU)])
    shown, client = app.config['interfaces'][CUCU], app.test_client()
    text = page(client, f'/{CUCU}/overview').text
    for name in ('chain', 'files'):
        page(client, f'/{CUCU}/{name}')
    figures = re.findall(r'data-figure="[^"]+/figure/([^"]+)"', text)
    for figure in figures:
        page(client, f'/{CUCU}/figure/{figure}')
    assert all(html.escape(warning) in text for warning in shown.warnings())
    return [title for title, *_ in shown.results()], shown.warnings(), figures


def set_steps(run_dir, **calculations):
    """Change the calculations of some steps in the state of the orchestrator."""
    path = run_dir / 'orchestrator.json'
    state = json.loads(path.read_text())
    for step, planned in calculations.items():
        state['systems'][CUCU][step]['calculations'] = planned
    path.write_text(json.dumps(state))


def change_record(run_dir, calc_id, energy=None, model=None):
    """A calculation as another one of the same label: other energy, or other energy model."""
    record = read_record(sdir(run_dir), calc_id)
    values = dict(record.__dict__)
    if energy is not None:
        output = record.results['output'] | {'energy': record.results['output']['energy'] + energy}
        values['results'] = record.results | {'output': output}
    if model is not None:
        values |= {'energy_model': record.energy_model | model, 'fingerprint': 'sha256:' + 64 * 'a'}
    write_record(sdir(run_dir), Record(**values))


def change_entry(run_dir, change):
    path = sdir(run_dir) / 'system.json'
    content = json.loads(path.read_text())
    change(content['document'])
    path.write_text(json.dumps(content))


def test_every_result_of_a_finished_run_is_current(chain):
    info, rows = database(chain.run_dir)
    assert info['warnings'] == []
    content = json.loads((sdir(chain.run_dir) / 'system.json').read_text())
    assert info['provenance'] == content['provenance']
    # Every entry that an analysis reads is checked, but those that go with its PES.
    for item in content['provenance']:
        read = current._read_by(item, content['document'])
        assert set(item['inputs']) - set(read) <= {'values', 'cell'}, item['step']
        for name, path in read.items():
            assert content_digest(current.value_at(content['document'], path)) == \
                item['inputs'][name], (item['step'], name)
    assert {row.step for row in rows.values() if 'delta_e' in row} == {'pes', 'pes_scf', 'ppes'}


def test_replaced_calculations_take_away_the_results_that_came_from_them(run, fake_slurm):  # noqa: F811
    # As a user does, with other k-points: nothing is run yet.
    config = run / 'config.yaml'
    config.write_text(config.read_text().replace('kpoints: auto', 'kpoints: 6 6 1'))
    assert main(['prepare', 'pes', '--replace', '-r', str(run)]) == 0
    info, rows = database(run)
    assert [warning['step'] for warning in info['warnings']] == [
        'pes', 'plotpes', 'shear', 'adhesion', 'ppes', 'charge']
    assert 'and 3 more: replaced by another calculation' in info['warnings'][0]['text']
    assert 'computed from the results of pes, which are superseded' in info['warnings'][1]['text']
    assert set(info['outputs']) == {'match/match.output'}
    assert not {'pes', 'shearstr', 'adhesion', 'ppes', 'charge'} & set(info['document'])
    # The static PES does not depend on them.
    assert info['document']['pes_scf']['energy']['pes_jm2']
    shown = {calc_id for calc_id, row in rows.items() if 'delta_e' in row or 'adhesion_energy' in row}
    assert shown == {calc_id for calc_id in rows if calc_id.startswith('pes_scf/')}
    titles, warnings, figures = results(run)
    assert titles == [] and len(warnings) == 6 and figures == ['pes_scf']


def test_the_rows_of_an_earlier_version_keep_the_results(run):
    # The folders of the calculations were deleted, and those rows have no digest of the results.
    path = build.write_database(run, CUCU)
    content = json.loads(path.read_text())
    for number in content['ids']:
        for key in ('results_digest', 'problem'):
            content[str(number)]['data'].pop(key, None)
    content['metadata']['xinterface']['format'] = 1
    path.write_text(json.dumps(content))
    for folder in sdir(run).glob('*/*/'):
        shutil.rmtree(folder)
    info, rows = database(run)
    assert info['warnings'] == [] and 'adhesion' in info['document']
    assert 'results_digest' not in rows['adhesion/interface_min'].data


def test_a_calculation_with_other_results(run):
    change_record(run, 'adhesion/bot_slab', energy=0.5)
    info, rows = database(run)
    assert [warning['text'] for warning in info['warnings']] == [
        'adhesion (regular): results not shown: adhesion/bot_slab: run again, with other results',
        'ppes (regular, min_site): results not shown: computed from the results of adhesion, which '
        'are superseded',
        'charge (regular, min_site): results not shown: computed from the results of adhesion, which '
        'are superseded']
    assert 'adhesion_energy' not in rows['adhesion/interface_min']
    # The energies of the interface that the adhesion no longer gives are not compared.
    assert {row.step for row in rows.values() if 'delta_e' in row} == {'pes', 'pes_scf'}
    titles, _, figures = results(run)
    assert titles == ['Shear strength'] and figures == ['pes', 'pes_scf', 'shear']


@pytest.mark.parametrize('entry, first', [
    (('structure', 'opt', 'pes', 'min'), 'adhesion'),           # the PES analysed again
    (('structure', 'opt', 'regular', 'interface_min'), 'ppes'),   # the adhesion analysed again
    (('structure', 'init', 'interface'), 'pes'),                # another match
    (('pes', 'energy', 'pes_jm2'), 'shear'),
])
def test_an_entry_read_that_changed(run, entry, first):
    def change(document):
        *above, last = entry
        for key in above:
            document = document[key]
        document[last] = document[last][:-1] if last == 'pes_jm2' else \
            document[last] | {'charge': 1.0}

    change_entry(run, change)
    info, _ = database(run)
    warning = info['warnings'][0]
    assert warning['step'] == first
    assert warning['text'].endswith(f'computed from another {".".join(entry)}')


def test_a_grid_that_match_changed(run):
    change_entry(run, lambda document: document['comp_params'].update(grid=[9, 9, 1]))
    info, rows = database(run)
    assert [w['step'] for w in info['warnings']] == [step for step in STEPS if step != 'match']
    assert 'k-points, and match gives 9 x 9 x 1 now' in info['warnings'][0]['text']
    assert not any('delta_e' in row for row in rows.values())
    # With a grid of the user, that of an earlier match does not count.
    config = run / 'config.yaml'
    config.write_text(config.read_text().replace('kpoints: auto', 'kpoints: 6 6 1'))
    assert database(run)[0]['warnings'] == []


def test_the_energies_compared_are_those_of_the_plan(run):
    shifts = {f'ppes/min_site_{shift!r}': n for n, shift in enumerate(SHIFTS)}
    planned = list(shifts)[1:]
    set_steps(run, ppes=planned)
    # The calculation left out of the plan has the lowest energy.
    change_record(run, list(shifts)[0], energy=-50.0)
    info, rows = database(run)
    assert {c for c in shifts if 'delta_e' in rows[c]} == set(planned)
    assert min(rows[c].delta_e for c in planned) == 0
    assert max(rows[c].delta_e for c in planned) < 20
    assert [warning['step'] for warning in info['warnings']] == ['ppes']


def test_other_calculations_of_a_step_take_away_its_results(run):
    set_steps(run, ppes=[f'ppes/min_site_{shift!r}' for shift in SHIFTS[1:]])
    info, _ = database(run)
    assert [warning['text'] for warning in info['warnings']] == [
        'ppes (regular, min_site): results not shown: the step has other calculations now: 3, and '
        'the results come from 4']
    assert 'ppes' not in info['document']


def test_the_other_site_keeps_its_results_and_its_own_lowest_energy(run):
    # The step was taken to the other site: one calculation there, much lower.
    source = sdir(run) / 'ppes' / 'min_site_0.0'
    other = shutil.copytree(source, source.with_name('max_site_0.0'))
    record = json.loads((other / 'record.json').read_text())
    record |= {'calc_id': 'ppes/max_site_0.0', 'label': 'max_site_0.0'}
    record['results']['output']['energy'] -= 50
    (other / 'record.json').write_text(json.dumps(record))
    before = {c: row.delta_e for c, row in database(run)[1].items() if c.startswith('ppes/min')}
    set_steps(run, ppes=['ppes/max_site_0.0'])
    info, rows = database(run)
    assert info['warnings'] == [] and 'ppes' in info['document']
    assert rows['ppes/max_site_0.0'].delta_e == 0
    assert {c: rows[c].delta_e for c in before} == before and len(before) == len(SHIFTS)


def test_energies_of_different_models_are_not_compared(run):
    calc_id = f'pes_scf/{read_system(sdir(run)).document["pes_scf"]["energy"]["min_site"]}'
    change_record(run, calc_id, energy=-0.5, model={'another': 'model'})
    info, rows = database(run)
    assert not any('delta_e' in row for row in rows.values() if row.step == 'pes_scf')
    assert any(row.delta_e > 0 for row in rows.values() if row.step == 'pes')
    assert {'step': 'pes_scf', 'text': 'pes_scf: ΔE not shown: its calculations have 2 different '
            'energy models: their energies are not compared'} in info['warnings']


def test_a_text_of_another_analysis_is_not_shown(run):
    path = sdir(run) / 'ppes' / 'ppes_regular_min_site.output'
    path.write_text(re.sub(r'sha256:\w{64}', 'sha256:' + 64 * 'b', path.read_text()))
    info, _ = database(run)
    assert [warning['text'] for warning in info['warnings']] == [
        'ppes/ppes_regular_min_site.output: not shown: it is not the file of the results saved; '
        '"xinterface analyse ppes" writes it again']
    assert 'ppes/ppes_regular_min_site.output' not in info['outputs'] and 'ppes' in info['document']


# --- the figures ---------------------------------------------------------------------------

def test_the_map_is_the_one_of_the_step(chain, interface):
    points = np.array(chain.document['pes']['energy']['pes_jm2'])
    cell = np.array(interface.rows['match/interface'].cell)[:2, :2]
    energy, _ = plots.interpolate_pes(points, cell)
    with contextlib.redirect_stdout(io.StringIO()):
        solver = PES(points.copy(), cell)
        solver.make_pes(replicate_of=(4, 4), density=None, tol=1e-4)
    side = np.linspace(-4, 4, 41)
    where = np.stack(np.meshgrid(side, side), axis=-1).reshape(-1, 2)
    expected = solver._rbf(where)
    assert np.ptp(expected) > 0.1
    assert energy(where) == pytest.approx(expected, abs=1e-3 * np.ptp(expected))
    # Periodic, wherever it is evaluated.
    assert energy(where + 7 * cell[0] - 3 * cell[1]) == pytest.approx(energy(where), abs=1e-9)


def test_the_map_has_the_calculated_points_and_the_paths(chain, app, interface):
    with app.test_request_context():
        figure = plots.pes_figure(interface, 'pes')
    traces = {trace.get('name'): trace for trace in figure['data']}
    assert list(traces) == [None, 'cell', 'best straight line', 'along x', 'along y',
                            'calculated points']
    grid, points = chain.document['pes']['energy']['grid'], traces['calculated points']
    energies = {label: energy for label, _, _, energy in grid['hs_unique_jm2']}
    lowest = min(energies.values())
    assert {tuple(data) for data in points['customdata']} == {
        (label, round(energy - lowest, 4), f'/{CUCU}/row/{interface.rows[f"pes/{label}"].id}')
        for label, energy in energies.items()}
    # The map at each calculated point is its energy.
    contour = figure['data'][0]
    drawn = RegularGridInterpolator((contour['y'], contour['x']), np.array(contour['z']))
    places = np.column_stack([points['y'], points['x']])
    inside = ((places > [contour['y'][0], contour['x'][0]])
              & (places < [contour['y'][-1], contour['x'][-1]])).all(axis=1)
    assert inside.sum() > 12
    assert drawn(places[inside]) == pytest.approx(
        [data[1] for data, is_in in zip(points['customdata'], inside) if is_in], abs=0.01)


def test_the_curves_are_those_of_the_texts(chain, app, interface):
    with app.test_request_context():
        energies, stresses = plots.shear_figures(interface)
        ppes = plots.ppes_figure(interface, 'ppes/ppes_regular_min_site.output')
        charge = plots.charge_figure(interface, 'charge/charge_regular_min_site.output')
    assert [t['name'] for t in energies['data']] == ['best straight line', 'along x', 'along y']
    strengths = chain.document['shearstr']
    for trace, name in zip(stresses['data'], ('along_bs_line', 'along_x', 'along_y')):
        assert max(map(abs, trace['y'])) == pytest.approx(strengths[name]['shear_strength_GPa'],
                                                          rel=1e-3)
    table = chain.document['ppes']['regular']['energy']['min_site']['ppes_jm2']
    points = ppes['data'][0]
    assert np.diff(points['y']) == pytest.approx(np.diff([e for _, e in table]), abs=2e-4)
    assert [link for (link,) in points['customdata']] == [
        f'/{CUCU}/row/{interface.rows[f"ppes/min_site_{shift!r}"].id}' for shift in SHIFTS]
    assert charge['data'][0]['y'] == pytest.approx(np.zeros(len(charge['data'][0]['y'])), abs=1e-6)


def test_the_steps_of_a_relaxation(interface):
    row = interface.rows['adhesion/interface_min']
    energies, forces = plots.relaxation_figures(row)
    steps = row.data['ionic_steps']
    (line,) = energies['data']
    assert line['name'] == 'attempt 1' and line['x'] == list(range(1, len(steps['energy']) + 1))
    assert line['y'][-1] == 0 and line['customdata'][0] == 0
    assert forces['data'][0]['y'] == steps['fmax']
    assert plots.relaxation_figures(interface.rows['match/interface']) == []


def test_the_steps_of_an_mlip_relaxation_come_from_its_log():
    class Row:
        data = {'files': {'optimizer.log': (
            '                Step[ FC]     Time          Energy          fmax\n'
            'BFGSLineSearch:    0[  0] 00:19:15     -292.048110       1.2353\n'
            'BFGSLineSearch:    1[  2] 00:19:16     -292.288061       0.3366\n'
            '      Step     Time          Energy          fmax\n'
            'FIRE:    0 00:19:17     -292.341230        0.1876\n')}}

    energies, forces = plots.relaxation_figures(Row)
    assert [(t['name'], t['x'], t['y']) for t in forces['data']] == [
        ('BFGSLineSearch', [1, 2], [1.2353, 0.3366]), ('FIRE', [3], [0.1876])]
    assert energies['data'][0]['y'] == pytest.approx([0.29312, 0.053169])
    # The log has no structures: a click on a step has none to show.
    assert all(trace['customdata'] is None for trace in energies['data'] + forces['data'])


# --- the pages -----------------------------------------------------------------------------

def page(client, address):
    answer = client.get(address)
    assert answer.status_code == 200, f'{address}: {answer.status_code}'
    return answer


def test_every_page_and_every_figure(client, interface):
    assert client.get('/').location == f'/{CUCU}/overview'
    figures = []
    addresses = [f'/{CUCU}/{name}' for name in ('overview', 'chain', 'files', '')]
    addresses += [f'/{CUCU}/row/{row.id}' for row in interface.rows.values()]
    for address in addresses:
        figures += re.findall(r'data-figure="([^"]+)"', page(client, address).text)
    assert len(set(figures)) > 6
    for address in set(figures):
        for figure in json.loads(page(client, address).text, parse_constant=pytest.fail):
            assert figure['data'] and figure['layout']
    for kind in ('xyz', 'cif', 'json'):
        page(client, f'/atoms/{CUCU}/5/{kind}')
    for name in ('xinterface.css', 'figures.js', 'structure.js'):
        page(client, f'/xinterface/static/{name}')


def test_the_overview_has_the_results(chain, client, interface):
    text = page(client, f'/{CUCU}/overview').text
    adhesion = chain.document['adhesion']['regular']
    strength = chain.document['shearstr']['along_bs_line']['shear_strength_GPa']
    for number in (adhesion['min_site']['adhesion_energy_jm2'], adhesion['corrugation_jm2'],
                   strength, interface.rows['adhesion/interface_min'].distance):
        assert f'{number:.3f}' in text
    for label in (p[0] for p in chain.document['pes']['energy']['grid']['hs_unique_jm2']):
        assert label in text


def test_the_table_takes_the_queries_of_ase(client):
    session = re.search(r'update_table\((\d+)', page(client, f'/{CUCU}/').text)[1]
    for query, number in (('step=pes', 4), ('step!=match,status!=completed', 0), ('shift_z>0', 2),
                          ('Cu', 22), ('nonsense===', 0)):
        table = client.get(f'/update/{session}/query/0/', query_string={'query': query})
        assert table.status_code == 200 and table.text.count('id="rowentry"') == number, query


def test_the_scene_of_a_row(client, interface):
    row = interface.rows['adhesion/interface_min']
    scene = page(client, f'/{CUCU}/scene/{row.id}').json
    assert scene['symbols'] == row.symbols and set(scene['slabs']) == {1, 2}
    assert len(scene['frames']) == len(scene['names']) == len(row.data['ionic_steps']['energy'])
    # Each atom is in the cell, moved by whole vectors a and b only.
    cell, last = np.array(row.cell), np.array(scene['frames'][-1])
    steps = (last - row.positions) @ np.linalg.inv(cell)
    assert np.allclose(steps, np.round(steps), atol=1e-3) and not steps[:, 2].round(3).any()
    inside = (last @ np.linalg.inv(cell))[:, :2]
    assert inside.min() > -2e-3 and inside.max() < 1
    assert set(scene['colours']) == set(scene['radii']) == {'Cu'}


def test_the_chain_links_each_calculation_to_the_one_it_starts_from(client, interface):
    text = page(client, f'/{CUCU}/chain').text
    for step in STEPS:
        assert f'<h2>{step} ' in text
    assert text.count(f'>{"pes/" + interface.document["pes"]["energy"]["min_site"]}</a>') == 1
    assert text.count('>adhesion/interface_min</a>') == len(SHIFTS) + 3


def test_a_page_that_does_not_exist_lists_the_interfaces(client):
    for address in ('/nothing/overview', f'/{CUCU}/nothing', f'/{CUCU}/figure/nothing'):
        answer = client.get(address)
        assert answer.status_code == 404 and CUCU in answer.text, address


def test_a_database_copied_again_is_read_again(run):
    path = build.write_database(run, CUCU)
    client = web.create_app([path]).test_client()
    assert 'Run copy' in page(client, f'/{CUCU}/overview').text
    path.write_text(path.read_text().replace('"run": "copy"', '"run": "another"'))
    assert 'Run another' in page(client, f'/{CUCU}/overview').text


def test_interfaces_of_the_same_name(run, path):
    other = build.write_database(run, CUCU)
    app = web.create_app([path, other, other])
    assert list(app.config['interfaces']) == [CUCU, f'{CUCU}-copy', f'{CUCU}-copy-2']
    text = page(app.test_client(), '/').text
    assert f'/{CUCU}-copy/overview' in text and f'{CUCU} (copy)' in text


# --- the commands --------------------------------------------------------------------------

def test_the_command_database(run, capsys):
    path = build.database_path(run, CUCU)
    path.unlink()
    (run / 'config.yaml').unlink()  # the runs made before the YAML file have no such file
    assert main(['database', '-r', str(run)]) == 0
    out = capsys.readouterr().out
    assert path.is_file() and str(path) in out and 'xinterface view' in out


def test_the_command_database_waits_for_the_other_commands(run, capsys):
    # It would write what it read before the other one changed the run.
    path = build.database_path(run, CUCU)
    path.unlink()
    with RunLock(run, 'the orchestrator'):
        assert main(['database', '-r', str(run)]) == 1
    assert 'in use by the orchestrator' in capsys.readouterr().err and not path.exists()


def test_the_command_view_finds_the_databases(run, path, monkeypatch, capsys):
    served = []
    monkeypatch.setattr(web, 'serve', lambda paths, port: served.append((paths, port)))
    copy = build.database_path(run, CUCU)
    assert main(['view', '-r', str(run)]) == 0
    assert main(['view', str(run), str(copy.parent), str(path), '--port', '8000']) == 0
    assert served == [([copy], 5000), ([copy, copy, path], 8000)]
    copy.unlink()
    for folder in (run, copy.parent):
        assert main(['view', str(folder)]) == 1
        assert '"xinterface database" writes the one of a run' in capsys.readouterr().err


def test_another_database_is_refused(tmp_path):
    other = tmp_path / 'other.json'
    connect(other).write(ase.Atoms('Cu'))
    with pytest.raises(build.DatabaseError, match='not a database written by'):
        web.create_app([other])
