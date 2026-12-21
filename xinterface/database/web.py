# Author: Vito Foderà
# Created: 2026-12-19

"""Pages of the databases of a run, shown in the browser by ``xinterface view``.

The application is the one of ``ase db <file> --open-web-browser``
(``ase.db.app.new_app``): its table of the rows, with the queries of ASE, and
its downloads. This module adds to it, for each interface:

- ``overview``: the results and the interactive figures (``plots``);
- ``row``: a structure in three dimensions, with the steps of its relaxation,
  the attempts of its calculation and its input;
- ``chain``: the steps of the workflow and their calculations, each with the
  row that it starts from;
- ``files``: the configuration of the run and the text files of the analyses.

The databases are only read. The structures are drawn by 3Dmol.js and the
figures by plotly.js, loaded by the browser from the same network that ASE uses
for Bootstrap: nothing has to be installed for them, not even JSmol.
"""

import json
import logging
import os
import threading
from pathlib import Path, PurePosixPath

import numpy as np
from ase.data import atomic_numbers, covalent_radii
from ase.data.colors import jmol_colors
from ase.db.app import new_app
from ase.db.core import KeyDescription, get_key_descriptions
from ase.db.jsondb import JSONDatabase
from ase.db.project import DatabaseProject
from flask import Blueprint, abort, current_app, jsonify, redirect, render_template, url_for
from matplotlib.colors import to_hex

from xinterface.execution.layout import SYSTEMS_DIR

from . import plots
from .build import DATABASE_DIR, KEYS, DatabaseError
from .current import SURFACES

# Columns of the table of the rows, until the user adds others.
DEFAULT_COLUMNS = ('id', 'calc_id', 'status', 'formula', 'energy', 'delta_e', 'adhesion_energy',
                   'distance', 'shift_x', 'shift_y', 'shift_z', 'attempts', 'starts_from')
# Names of templates have slashes on every system.
TEMPLATES = PurePosixPath('xinterface')
HOST = '127.0.0.1'

pages = Blueprint('xinterface', __name__, template_folder='templates', static_folder='static',
                  static_url_path='/xinterface/static')


class _Database(JSONDatabase):
    """A JSON database of ASE kept in memory: ``Interface.refresh`` reads the file."""

    content = None

    def load(self):
        self.content, self._metadata = super()._read_json(), None

    def _read_json(self):
        rows, ids, next_id = self.content
        # ASE takes keys away from the rows that it reads: it gets a copy.
        return ({key: dict(value) if key in ids else value for key, value in rows.items()},
                list(ids), next_id)


class Interface(DatabaseProject):
    """An interface shown in the pages: its database, in the terms of the web interface of ASE.

    Parameters
    ----------
    name : str
        Name in the addresses.
    path : path-like
        Database written by ``build.write_database``.

    Attributes
    ----------
    info : dict
        ``metadata['xinterface']`` of the database.
    document, outputs : dict
        The document of the system and the text files of the analyses, from ``info``.
    rows : dict
        ``calc_id`` -> row of ASE, in the order of the database.
    data : dict
        ``calc_id`` -> ``data`` of the row, as plain lists and dictionaries.
    """

    _ase_templates = PurePosixPath('ase/db/templates')

    def __init__(self, name, path):
        self.path, self.stamp = Path(path), None
        self.database = _Database(str(path), use_lock_file=False)
        self._lock = threading.Lock()
        self.name = name
        self.refresh()
        descriptions = {key: KeyDescription(key, *texts) for key, texts in KEYS.items()}
        super().__init__(name, self.info['system'], database=self.database,
                         key_descriptions=get_key_descriptions() | descriptions,
                         default_columns=DEFAULT_COLUMNS)

    def refresh(self):
        """Read the database again if its file changed, e.g. copied again from the cluster."""
        stamp = self.path.stat().st_mtime_ns
        with self._lock:
            if stamp == self.stamp:
                return
            content = json.loads(self.path.read_text(encoding='utf-8'))
            if 'xinterface' not in content.get('metadata', {}):
                raise DatabaseError(f'{self.path}: not a database written by "xinterface '
                                    'database"; "ase db FILE -w" shows any database of ASE')
            self.info = content['metadata']['xinterface']
            self.document, self.outputs = self.info['document'], self.info['outputs']
            self.database.load()
            self.rows = {row.calc_id: row for row in self.database.select()}
            self.data = {calc_id: content[str(row.id)]['data']
                         for calc_id, row in self.rows.items()}
            self.drawn, self.stamp = {}, stamp

    def get_search_template(self):
        return TEMPLATES / 'search.html'

    def get_row_template(self):
        return TEMPLATES / 'row.html'

    def link(self, calc_id):
        """Address of the page of a row, or None without it."""
        row = self.rows.get(calc_id)
        return None if row is None else url_for('row', project_name=self.name, uid=row.id)

    def row_to_dict(self, row):
        """What the page of a row shows, besides what ASE gives."""
        same_step = [calc_id for calc_id, other in self.rows.items() if other.step == row.step]
        at = same_step.index(row.calc_id)
        record = self.data[row.calc_id].get('record')
        return super().row_to_dict(row) | {
            'record': record, 'files': self.data[row.calc_id].get('files') or {},
            'keys': [(KEYS[key], row[key]) for key in KEYS
                     if key in row and key not in ('system', 'step', 'label', 'starts_from')],
            'starts_from': row.get('starts_from'),
            'used_by': [calc_id for calc_id, other in self.rows.items()
                        if other.get('starts_from') == row.calc_id],
            'previous': same_step[at - 1] if at else None,
            'next': same_step[at + 1] if at + 1 < len(same_step) else None,
            'has_steps': bool(plots.relaxation_figures(row))}

    def surfaces(self):
        """The PES with their energies at the positions of the cell: ``pes``, ``pes_scf``."""
        return [surface for surface in SURFACES
                if 'pes_jm2' in (self.document.get(surface) or {}).get('energy', {})]

    def points(self):
        """Lateral shifts of the top slab with the rows of each PES, from the lowest energy."""
        found = {}
        for row in self.rows.values():
            if row.step in SURFACES:
                point = found.setdefault(row.label, dict.fromkeys(SURFACES) | {
                    'label': row.label, 'x': row.get('shift_x'), 'y': row.get('shift_y')})
                point[row.step] = row
        return sorted(found.values(), key=lambda point: [
            point[surface].get('delta_e', np.inf) if point[surface] else np.inf
            for surface in SURFACES])

    def warnings(self, step=None):
        """Results of the run, or of a step, that are not shown, each with the reason."""
        return [warning['text'] for warning in self.info.get('warnings', ())
                if step in (None, warning['step'])]

    def texts(self, step):
        """Names of the text files of the analysis of a step."""
        return [name for name in self.outputs if name.startswith(f'{step}/')]

    def results(self):
        """The results of the workflow found so far: title, value, unit and note of each."""
        found = []
        for kind, adhesion in (self.document.get('adhesion') or {}).items():
            low, high = (adhesion[site]['adhesion_energy_jm2'] for site in ('min_site', 'max_site'))
            of_kind = '' if kind == 'regular' else f' ({kind})'
            found += [(f'Adhesion energy{of_kind}', low, 'J/m²',
                       f'at the minimum; {high:.3f} at the maximum'),
                      (f'Corrugation{of_kind}', adhesion['corrugation_jm2'], 'J/m²',
                       'adhesion energy at the maximum minus that at the minimum')]
        shear = self.document.get('shearstr') or {}
        strengths = {name: values['shear_strength_GPa'] for name, values in shear.items()}
        if 'along_bs_line' in strengths:
            found.append(('Shear strength', strengths['along_bs_line'], 'GPa',
                          'best straight line; ' + ', '.join(
                              f'{strengths[f"along_{axis}"]:.2f} along {axis}' for axis in 'xy'
                              if f'along_{axis}' in strengths)))
        relaxed = self.rows.get('adhesion/interface_min')
        if relaxed is not None and 'adhesion_energy' in relaxed and 'distance' in relaxed:
            found.append(('Distance', relaxed.distance, 'Å', 'between the relaxed slabs'))
        for kind, charge in (self.document.get('charge') or {}).items():
            for site, axes in (charge.get('displacement') or {}).items():
                found.append(('Charge displacement', axes['z']['interface']['integral'], 'e/Å³',
                              f'mean of its absolute value between the slabs, {site}'))
        return found

    def progress(self):
        """Steps of the run with their state: those of the orchestrator, else those with rows."""
        states = self.info['steps']
        return {step: (states.get(step) or {}) | {
                    'calcs': [row for row in self.rows.values() if row.step == step],
                    'provenance': next((entry for entry in self.info['provenance']
                                        if entry['step'] == step), None)}
                for step in states or dict.fromkeys(row.step for row in self.rows.values())}


def scene(row):
    """The structure of a row, with the steps of its relaxation, for the page that draws it.

    Parameters
    ----------
    row : ase.db.row.AtomsRow

    Returns
    -------
    dict
        ``symbols``, ``slabs`` (1 bottom, 2 top, 0 not told), ``fixed`` (the
        axes along which each atom is fixed) and ``moments`` (or None), one
        per atom; ``cell``, its three vectors; ``frames``, the positions of
        each step, with their ``names``; ``colours`` and ``radii`` of each
        element. Each atom is brought into the cell along a and b, by the same
        vectors in every step: the top slab is calculated at its lateral
        shift, which can be out of the cell.
    """
    atoms, steps = row.toatoms(), row.data.get('ionic_steps')
    initial = row.data.get('initial_positions')
    if steps:
        frames = steps['positions']
        names = [f'step {n} of {len(frames)} (attempt {attempt})'
                 for n, attempt in enumerate(steps['attempt'], 1)]
    elif initial is not None and not np.allclose(initial, atoms.positions, atol=1e-4):
        frames, names = [initial, atoms.positions], ['initial structure', 'final structure']
    else:
        frames, names = [atoms.positions], ['']
    cells = np.floor(atoms.get_scaled_positions(wrap=False) + 1e-3)
    cells[:, 2] = 0
    frames = np.array(frames) - cells @ atoms.cell[:]
    fixed = np.zeros((len(atoms), 3), dtype=bool)
    for constraint in atoms.constraints:
        fixed[constraint.get_indices()] |= constraint.mask
    elements = sorted(set(atoms.symbols), key=atoms.get_chemical_symbols().index)
    moments = row.get('magmoms')
    return {'symbols': atoms.get_chemical_symbols(), 'slabs': atoms.get_tags().tolist(),
            'fixed': [''.join(axis for axis, held in zip('xyz', flags) if held)
                      for flags in fixed],
            'moments': None if moments is None else np.round(moments, 3).tolist(),
            'cell': np.round(atoms.cell[:], 5).tolist(),
            'frames': np.round(frames, 4).tolist(), 'names': names,
            'colours': {e: to_hex(jmol_colors[atomic_numbers[e]]) for e in elements},
            'radii': {e: float(covalent_radii[atomic_numbers[e]]) for e in elements}}


# --- the application ------------------------------------------------------------------

def _interface(name):
    """The interface of that name, or the page "not found"."""
    return current_app.config['interfaces'].get(name) or abort(404)


@pages.before_app_request
def _refresh():
    for interface in current_app.config['interfaces'].values():
        interface.refresh()


@pages.app_errorhandler(404)
def _not_found(error):
    return render_template('xinterface/index.html', missing=True,
                           interfaces=current_app.config['interfaces']), 404


@pages.route('/')
def index():
    """The interfaces, with their main results side by side."""
    interfaces = current_app.config['interfaces']
    if len(interfaces) == 1:
        return redirect(url_for('xinterface.overview', name=next(iter(interfaces))))
    return render_template('xinterface/index.html', interfaces=interfaces)


@pages.route('/<name>/overview')
def overview(name):
    """Results and figures of an interface."""
    return render_template('xinterface/overview.html', project=_interface(name))


@pages.route('/<name>/chain')
def chain(name):
    """Steps of the workflow and their calculations."""
    return render_template('xinterface/chain.html', project=_interface(name))


@pages.route('/<name>/files')
def files(name):
    """Configuration of the run and text files of the analyses."""
    return render_template('xinterface/files.html', project=_interface(name))


@pages.route('/<name>/figure/<path:figure>')
def figure(name, figure):
    """Figures for plotly.js: ``<surface>``, ``shear``, ``row/<id>`` or the name of a text file."""
    interface = _interface(name)
    if figure not in interface.drawn:
        kind, _, rest = figure.partition('/')
        if figure in interface.surfaces():
            made = [plots.pes_figure(interface, figure)]
        elif figure == 'shear':
            made = plots.shear_figures(interface)
        elif kind == 'row':
            made = plots.relaxation_figures(interface.database.get(id=int(rest)))
        elif figure in interface.texts('ppes'):
            made = [plots.ppes_figure(interface, figure)]
        elif figure in interface.texts('charge'):
            made = [plots.charge_figure(interface, figure)]
        else:
            abort(404)
        interface.drawn[figure] = made
    return jsonify(interface.drawn[figure])


@pages.route('/<name>/scene/<int:number>')
def structure(name, number):
    """Structure of a row for the viewer."""
    return jsonify(scene(_interface(name).database.get(id=number)))


def database_files(paths):
    """The databases at some paths.

    Parameters
    ----------
    paths : iterable of path-like
        Databases, folders that hold them, or folders of a run.

    Returns
    -------
    list of pathlib.Path

    Raises
    ------
    DatabaseError
        If a path does not exist or has no database.
    """
    found = []
    for path in map(Path, paths):
        is_run = (path / DATABASE_DIR).is_dir() or (path / SYSTEMS_DIR).is_dir()
        folder = path / DATABASE_DIR if is_run else path
        files = [path] if path.is_file() else sorted(folder.glob('*.json'))
        if not files:
            raise DatabaseError(f'{path}: no database found; "xinterface database" writes the '
                                f'one of a run, in its folder {DATABASE_DIR}/')
        found += files
    return found


def create_app(paths):
    """The web application on some databases.

    Parameters
    ----------
    paths : list of path-like
        Databases written by ``build.write_database``; two interfaces with the same name, e.g. of
        two runs, take the name of the run too.

    Returns
    -------
    flask.Flask
    """
    interfaces = {}
    for path in paths:
        interface = Interface(Path(path).stem, path)
        if interface.name in interfaces:
            interface.name = f'{interface.name}-{interface.info["run"]}'
            interface.title += f' ({interface.info["run"]})'
        while interface.name in interfaces:
            interface.name += '-2'
        interfaces[interface.name] = interface
    app = new_app(interfaces)
    app.secret_key = os.urandom(16)  # for the messages of a wrong query
    app.config['interfaces'] = interfaces
    app.jinja_env.filters['json'] = lambda value: json.dumps(value, indent=2, ensure_ascii=False)
    app.register_blueprint(pages)
    return app


def serve(paths, port):
    """Show some databases at ``http://localhost:<port>``, on this machine only, until Ctrl+C."""
    from werkzeug.serving import make_server

    app = create_app(paths)
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    server = make_server(HOST, port, app, threaded=True)
    print(f'{", ".join(app.config["interfaces"])}: open http://localhost:{port} in the browser '
          '(Ctrl+C to stop)', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
