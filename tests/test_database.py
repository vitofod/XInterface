# Author: Vito Foderà
# Created: 2026-12-19

"""Tests of the databases of a run and of their pages (``xinterface.database``).

The run is the finished one of the nine steps (``chain_helpers.py``): its orchestrator wrote the
database, which is compared with the files of the run. The pages are read with the test client of
Flask: no browser, no network.
"""

import contextlib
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
from xinterface.core.store import Record, read_record, write_record
from xinterface.database import build, plots, web
from xinterface.execution import layout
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
    assert main(['database', '-r', str(tmp_path)]) == 1
    assert 'the step match writes it' in capsys.readouterr().err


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
