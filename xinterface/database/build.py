# Author: Vito Foderà
# Created: 2026-12-19

"""Writing of the database of a run, from the files of the run.

The database of an interface, ``<run>/database/<system>.json``, is a JSON
database of ASE: ``ase.db.connect`` and ``ase db`` read it as any other, and
``xinterface view`` shows it in the browser. It holds what is needed to look
at the results and to follow the calculations that gave them without the
outputs of the engine, which can then be deleted:

- one row for each structure made by ``match`` (``match/bot_slab``,
  ``match/top_slab``, ``match/interface``) and one for each calculation, with
  its final structure (the initial one until it has results), its energy once
  it is completed and the key-value pairs of ``KEYS``; the atoms of the bottom
  slab have the tag 1, those of the top slab the tag 2;
- in ``data`` of the row of a calculation: its record without the structures
  (``record``: engine, energy model, fingerprint, attempts), the text of its
  input and of the log of an MLIP relaxation (``files``), its initial
  positions (``initial_positions``) and every ionic step of its attempts
  (``ionic_steps``);
- in ``metadata['xinterface']``: the document of the system without the
  structures, the provenance of its entries, the state of the steps, the text
  files of the analyses and the configuration of the run.

Update
------
The file is written whole and renamed into place, only when something changed.
The row of a calculation is made again only when its record changed, and the
row of a calculation whose folder was deleted is kept as long as the state of
the run lists the calculation: files deleted to free space do not empty the
database. The ids of the rows do not change from one update to the next.

Notes
-----
From Xsorb (``xsorb/io/database.py``, Enrico Pedretti, CC BY 4.0): the results
kept in JSON databases of ASE, the keys as columns and the whole calculation
in ``data``, with its trajectory. Unlike Xsorb, the database is a copy made
from the files of the run, which it never replaces: no step reads it.
"""

import copy
import datetime
import io
import json
import logging
from functools import partial
from pathlib import Path

import ase.io
import numpy as np
from ase.calculators.singlepoint import SinglePointCalculator
from ase.db import connect
from ase.db.core import check
from pymatgen.core.structure import Structure

import xinterface
from xinterface.core.store import Record, content_digest, file_digest, read_json, write_text
from xinterface.core.store.record import RECORD_FILE, split_calc_id
from xinterface.core.store.system import SYSTEM_FILE
from xinterface.core.structures.convert import to_atoms
from xinterface.core.structures.readers import read_structure
from xinterface.engines.mlip.ase_run import LOG_FILE
from xinterface.execution.layout import (STRUCTURE_IN_FILE, SYSTEMS_DIR, TRAJECTORY_FILE,
                                         system_dir)
from xinterface.vendored.physics.base.units import Converter
from xinterface.workflows.interface.outputs import SLAB_PROPERTY

logger = logging.getLogger(__name__)

DATABASE_DIR = 'database'
# Version of the content of the rows and of the metadata: rows of another version are made again.
FORMAT = 1
STATE_FILE = 'orchestrator.json'
# Configuration of a run; the runs made before the YAML file have a TOML one.
CONFIG_FILES = ('config.yaml', 'config.toml')
# Structures of the step match (structure.init of the document) and what their cell holds.
PARTS = {'bot_slab': 'bottom slab', 'top_slab': 'top slab', 'interface': 'interface'}
TAGS = {'bot_slab': 1, 'top_slab': 2}
# Steps whose calculations differ only in the position of the top slab, so that their energies
# compare.
SURFACES = ('pes', 'pes_scf')
COMPARED = SURFACES + ('ppes',)
# Decimals of the positions of the ionic steps, in angstrom.
DECIMALS = 5

# Key-value pairs of the rows: short name, description and unit.
KEYS = {
    'calc_id': ('calculation', 'Calculation: step and label', ''),
    'system': ('interface', 'Name of the interface', ''),
    'step': ('step', 'Step of the workflow', ''),
    'label': ('label', 'Label of the calculation in its step', ''),
    'part': ('part', 'What the cell holds: interface, bottom slab or top slab', ''),
    'calc_type': ('type', 'Type of calculation', ''),
    'program': ('program', 'Program, with its version', ''),
    'model': ('model', 'MLIP model: name of its file', ''),
    'status': ('status', 'State of the calculation', ''),
    'attempts': ('attempts', 'Number of times that the calculation was run', ''),
    'shift_x': ('shift x', 'Shift of the top slab along x', 'Å'),
    'shift_y': ('shift y', 'Shift of the top slab along y', 'Å'),
    'shift_z': ('shift z', 'Shift of the top slab along z', 'Å'),
    'delta_e': ('ΔE', 'Energy above the lowest one of the step, per area of the cell', 'J/m²'),
    'adhesion_energy': ('adhesion', 'Adhesion energy', 'J/m²'),
    'distance': ('distance', 'Distance between the slabs along z', 'Å'),
    'total_magnetization': ('mag. tot.', 'Total magnetization of the cell', 'µB'),
    'absolute_magnetization': ('mag. abs.', 'Absolute magnetization of the cell', 'µB'),
    'starts_from': ('starts from', 'Row that gives the structure or the site of this one', ''),
}


class DatabaseError(ValueError):
    """A run without interfaces, or a database that cannot be updated."""


def database_path(run_dir, system):
    """Path of the database of a system: ``<run>/database/<system>.json``."""
    return Path(run_dir) / DATABASE_DIR / f'{system}.json'


def write_databases(run_dir):
    """Write or update the database of every interface of a run.

    Parameters
    ----------
    run_dir : path-like
        Directory of the run. Its configuration is copied, not read: a run
        of an earlier version of the package is accepted.

    Returns
    -------
    list of pathlib.Path
        The databases, one per interface with a document.

    Raises
    ------
    DatabaseError
        If the run has no interface with a document.
    """
    found = sorted((Path(run_dir) / SYSTEMS_DIR).glob(f'*/{SYSTEM_FILE}'))
    if not found:
        raise DatabaseError(f'{run_dir}: no interface made yet (no {SYSTEMS_DIR}/<interface>/'
                            f'{SYSTEM_FILE}): the step match writes it')
    return [write_database(run_dir, path.parent.name) for path in found]


def write_database(run_dir, system):
    """Write or update the database of one interface of a run.

    Parameters
    ----------
    run_dir : path-like
    system : str
        Name of the interface, with its document in the run.

    Returns
    -------
    pathlib.Path
        ``<run>/database/<system>.json``.

    Raises
    ------
    StoreError, OSError
        If a file of the run, or the database to update, cannot be read.
    """
    sdir, path = system_dir(run_dir, system), database_path(run_dir, system)
    content = read_json(sdir / SYSTEM_FILE)
    document, provenance = content['document'], content['provenance']
    steps = _steps(run_dir, system)
    old_rows, old_info, next_id = _read(path)

    found = {f'match/{name}': (content_digest(structure), partial(_match_row, system, name,
                                                                  structure))
             for name, structure in ((document.get('structure') or {}).get('init') or {}).items()
             if name in PARTS}
    found |= {f'{file.parent.parent.name}/{file.parent.name}':
              (file_digest(file), partial(_calculation_row, file.parent))
              for file in sorted(sdir.glob(f'*/*/{RECORD_FILE}'))}
    rows = {}
    for calc_id, (digest, make) in found.items():
        old = old_rows.get(calc_id, (None, None))[1]
        kept = old and old_info['format'] == FORMAT and old['data']['digest'] == digest
        rows[calc_id] = old if kept else make(digest)
    listed = [c for step in steps.values() for c in step['calculations'] or ()]
    rows |= {c: old_rows[c][1] for c in listed if c in old_rows and c not in rows}
    _compare(rows, document, provenance)

    order = {calc_id: n for n, calc_id in enumerate([f'match/{name}' for name in PARTS] + listed)}
    numbered = {}
    for calc_id in sorted(rows, key=lambda c: (order.get(c, len(order)), c)):
        if calc_id in old_rows:
            number = old_rows[calc_id][0]
        else:
            number, next_id = next_id, next_id + 1
        check(rows[calc_id]['key_value_pairs'])
        numbered[number] = rows[calc_id]
    info = {'format': FORMAT, 'version': xinterface.__version__, 'system': system,
            'run': Path(run_dir).resolve().name, 'document': _without_structures(document),
            'provenance': provenance, 'steps': steps, 'outputs': _outputs(sdir),
            'config': _configuration(run_dir)}
    if (numbered, info) != ({n: row for n, row in old_rows.values()},
                            {k: v for k, v in old_info.items() if k != 'written'}):
        now = datetime.datetime.now().astimezone().isoformat(timespec='seconds')
        path.parent.mkdir(exist_ok=True)
        write_text(path, _text(numbered, info | {'written': now}, next_id))
    return path


def _read(path):
    """Rows of a database by ``calc_id``, each with its id; the metadata; the next id.

    The rows are the dictionaries of the file, with the arrays as ASE encodes them.
    """
    if not path.is_file():
        return {}, {'format': None}, 1
    content = json.loads(path.read_text(encoding='utf-8'))
    rows = {content[str(n)]['key_value_pairs']['calc_id']: (n, content[str(n)])
            for n in content['ids']}
    return rows, content['metadata']['xinterface'], content['nextid']


def _text(rows, info, next_id):
    """Text of a JSON database of ASE: one line per row, then metadata and ids."""
    metadata = {'title': info['system'], 'xinterface': info}
    lines = [f'"{n}": {json.dumps(row)}' for n, row in rows.items()]
    lines += [f'"metadata": {json.dumps(metadata)}', f'"ids": {json.dumps(list(rows))}',
              f'"nextid": {next_id}']
    return '{' + ',\n'.join(lines) + '}\n'


def _row(atoms, pairs, data):
    """The row of some atoms as ASE writes it in a JSON database."""
    text = io.StringIO()
    connect(text, type='json', use_lock_file=False).write(atoms, data=data)
    return json.loads(text.getvalue())['1'] | {'key_value_pairs': pairs}


def _atoms(structure):
    """ASE Atoms of a structure, each slab with its tag."""
    atoms = to_atoms(structure)
    slabs = structure.site_properties.get(SLAB_PROPERTY) or [None] * len(structure)
    atoms.set_tags([TAGS.get(slab, 0) for slab in slabs])
    return atoms


def _match_row(system, name, structure, digest):
    """Row of a slab or of the interface made by ``match``, stored in the document."""
    atoms = _atoms(Structure.from_dict(structure))
    pairs = {'calc_id': f'match/{name}', 'system': system, 'step': 'match', 'label': name,
             'part': PARTS[name], 'distance': _distance(atoms)}
    return _row(atoms, _known(pairs), {'digest': digest})


def _calculation_row(folder, digest):
    """Row of a calculation, from its folder; ``digest`` is the one of its record."""
    content = read_json(folder / RECORD_FILE)
    record = Record.from_dict(copy.deepcopy(content), source=folder / RECORD_FILE)
    initial = read_structure(folder / STRUCTURE_IN_FILE)
    results = record.results or {}
    output = results.get('output') or {}
    final = output.get('structure')
    atoms = _atoms(Structure.from_dict(final) if final else initial)
    steps, magmoms = _ionic_steps(folder, record)
    if record.is_complete:
        moments = {} if magmoms is None else {'magmoms': magmoms}
        atoms.calc = SinglePointCalculator(atoms, energy=output['energy'], **moments)
        atoms.calc.name = record.engine.name
    slabs = set(atoms.get_tags())
    part = {frozenset({1}): 'bot_slab', frozenset({2}): 'top_slab'}.get(frozenset(slabs),
                                                                       'interface')
    # The version of an MLIP is that of the package of its type, not of the script that runs it.
    program = record.energy_model.get('type') or record.engine.program
    program = ' '.join(filter(None, (program, record.engine.version)))
    model = record.energy_model.get('path')
    pairs = {'calc_id': record.calc_id, 'system': record.system, 'step': record.step,
             'label': record.label, 'part': PARTS[part], 'calc_type': record.calc_type,
             'program': program, 'model': Path(model).name if model else None,
             'attempts': len(record.attempts),
             'status': record.status.summary if record.attempts else 'not_started',
             'distance': _distance(atoms),
             'total_magnetization': output.get('total_magnetization'),
             'absolute_magnetization': output.get('absolute_magnetization')}
    kept = {key: value for key, value in output.items() if key not in ('structure', 'forces')}
    if content['results']:
        content['results'] = content['results'] | {'input': None, 'output': kept}
    files = dict.fromkeys((*record.files.values(), LOG_FILE))
    data = {'digest': digest, 'record': content,
            'files': {name: (folder / name).read_text(encoding='utf-8') for name in files
                      if name != STRUCTURE_IN_FILE and (folder / name).is_file()},
            'initial_positions': np.array(initial.cart_coords), 'ionic_steps': steps}
    return _row(atoms, _known(pairs), data)


def _ionic_steps(folder, record):
    """Every ionic step of the attempts of a relaxation, and the moments of the last one.

    Returns
    -------
    steps : dict or None
        Lists with one item per step, in order: ``attempt`` (its number),
        ``energy`` (eV, None if not given), ``fmax`` (largest force on an atom
        along its free directions, eV/angstrom) and ``positions`` (angstrom).
        None without a trajectory, as for an SCF calculation.
    magmoms : numpy.ndarray or None
        Magnetic moment of each atom at the last step.
    """
    steps, frame = {'attempt': [], 'energy': [], 'fmax': [], 'positions': []}, None
    for attempt in record.attempts:
        path = (folder / attempt.output.path).parent / TRAJECTORY_FILE if attempt.output else None
        if path is None or not path.is_file():
            continue
        for frame in ase.io.iread(path, index=':', format='extxyz'):
            found = frame.calc.results if frame.calc else {}
            steps['attempt'].append(attempt.n)
            steps['energy'].append(found.get('energy'))
            steps['fmax'].append(float(np.linalg.norm(frame.get_forces(), axis=1).max())
                                 if 'forces' in found else None)
            steps['positions'].append(frame.positions)
    if frame is None:
        return None, None
    steps['positions'] = np.round(steps['positions'], DECIMALS)
    return steps, frame.calc.results.get('magmoms') if frame.calc else None


def _compare(rows, document, provenance):
    """Key-value pairs that depend on the document or on the other rows, written in ``rows``."""
    lowest = {}
    for row in rows.values():
        step, energy = row['key_value_pairs']['step'], row.get('energy')
        if step in COMPARED and energy is not None:
            lowest[step] = min(energy, lowest.get(step, energy))
    shifts = (document.get('highsym') or {}).get('inter_unique') or {}
    for calc_id, row in rows.items():
        step, label = split_calc_id(calc_id)
        found = dict.fromkeys(('shift_x', 'shift_y', 'shift_z', 'delta_e', 'adhesion_energy',
                               'starts_from'))
        if step in lowest and row.get('energy') is not None:
            a, b, _ = np.array(row['cell']['array']['__ndarray__'][2]).reshape(3, 3)
            area = np.linalg.norm(np.cross(a, b))
            found['delta_e'] = Converter.eV_to_Jm2(row['energy'] - lowest[step], area * 1e-20)
        if step in SURFACES:
            found['starts_from'] = 'match/interface'
            if label in shifts:
                found['shift_x'], found['shift_y'] = shifts[label][0]
        elif step == 'adhesion':
            found |= _adhesion(row, label, document, provenance)
        elif step in ('ppes', 'charge'):
            # Labels <min_site or max_site>_<shift or part>, from the interface of that site.
            site, rest = label[:len('min_site')], label[len('min_site_'):]
            found['starts_from'] = f'adhesion/interface_{site[:3]}'
            if step == 'ppes':
                found['shift_z'] = float(rest)
        row['key_value_pairs'] = _known(row['key_value_pairs'] | found)


def _adhesion(row, label, document, provenance):
    """Adhesion energy and origin of a calculation of the step ``adhesion``, once analysed.

    The entry ``adhesion.<kind>`` that counts is the one whose provenance names
    this very calculation.
    """
    calc_id, fingerprint = f'adhesion/{label}', row['data']['record']['fingerprint']
    entry = next((p for p in provenance if p['path'][0] == 'adhesion'
                  and p['calculations'].get(calc_id) == fingerprint), None)
    if entry is None:
        return {}
    surface, kind = entry['parameters']['pes'], entry['parameters']['type']
    if label in TAGS:
        if kind == 'regular':
            return {'starts_from': f'match/{label}'}
        return {'starts_from': f'{surface}/{document[surface]["energy"]["min_site"]}'}
    site = f'{label.removeprefix("interface_")}_site'
    return {'starts_from': f'{surface}/{document[surface]["energy"][site]}',
            'adhesion_energy': document['adhesion'][kind][site]['adhesion_energy_jm2']}


def _known(pairs):
    """The pairs whose value is known: ASE keeps no empty value."""
    return {key: value for key, value in pairs.items() if value is not None}


def _distance(atoms):
    """Distance along z between the two slabs of an interface, or None.

    The lowest atom of the top slab minus the highest of the bottom one, wherever the
    interface is along z in the periodic cell. None for a slab alone, or for slabs that
    overlap along z.
    """
    z, c, tags = atoms.positions[:, 2], atoms.cell[2, 2], atoms.get_tags()
    if set(tags) != set(TAGS.values()):
        return None
    distance = (z[tags == TAGS['top_slab']].min() - z[tags == TAGS['bot_slab']].max()) % c
    return float(distance) if 0 < distance < c / 2 else None


def _without_structures(value):
    """A document without the structures that it holds: they are in the rows."""
    if not isinstance(value, dict):
        return value
    return {key: _without_structures(item) for key, item in value.items()
            if not (isinstance(item, dict) and '@class' in item)}


def _steps(run_dir, system):
    """State of the steps of a system as the orchestrator saved it, by name; empty without one."""
    path = Path(run_dir) / STATE_FILE
    return read_json(path)['systems'].get(system, {}) if path.is_file() else {}


def _outputs(sdir):
    """Text files written by the analyses of the steps: ``<step>/<name>.output`` -> text."""
    return {file.relative_to(sdir).as_posix(): file.read_text(encoding='utf-8')
            for file in sorted(sdir.glob('*/*.output'))}


def _configuration(run_dir):
    """Name and text of the configuration of the run, or None."""
    for name in CONFIG_FILES:
        if (Path(run_dir) / name).is_file():
            return {'name': name, 'text': (Path(run_dir) / name).read_text(encoding='utf-8')}
    return None
