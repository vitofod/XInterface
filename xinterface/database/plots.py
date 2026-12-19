# Author: Vito Foderà
# Created: 2026-12-19

"""Interactive figures of an interface, from the content of its database.

Each function gives a figure as the ``data`` and the ``layout`` of plotly.js,
made of plain lists and dictionaries: the page draws it in the browser, and no
package is needed here. The figures are those that the steps save as PNG and
PDF (``workflows.interface.figures``), with the same window, colours and
curves. The ``customdata`` of a point tell the page what a click on it does: a
text that starts with a slash is the address to open, a whole number is the
step of a relaxation to show (``static/figures.js``).

``content`` is the interface shown (``web.Interface``), with

- ``document``: the document of the system, without the structures;
- ``outputs``: the text files of the analyses, by name;
- ``rows``: the rows of the database, by ``calc_id``;
- ``link(calc_id)``: the address of the page of a row.

The map of the PES
------------------
The steps ``plotpes`` and ``plotpes_scf`` keep the energies at the positions
of the cell, not the map. Here the map is interpolated again from them, with
the radial basis functions of the step (``thin_plate_spline``, smoothing
``SMOOTHING``) on fewer centres. Equivalent points give several entries of the
list at the same position of the cell, up to the rounding: ``n`` coincident
centres with a smoothing ``s`` are one centre with the mean of their values and
a smoothing ``s/n``, so they are merged; and the points are repeated over
``2 REPLICAS`` cells along each side instead of ten or twelve. On real
interfaces the map differs from that of the step by at most 1.2E-3 J/m^2, on 1 to
2.5 J/m^2, and takes a fraction of a second instead of one minute.
"""

import re

import matplotlib
import numpy as np
from matplotlib.colors import to_hex
from scipy.interpolate import RBFInterpolator

from xinterface.vendored.physics.base.solidstate import pbc_coordinates, rm_duplicates_2d
from xinterface.vendored.physics.tribology.ppes import PPESModel
from xinterface.workflows.interface.figures import (COLOUR_MAP, FIT_COLOUR, LEVELS, PATHS,
                                                    path_bounds, window_bounds)

# Smoothing of the interpolation of the PES.
# To remove: PES.__make_rbf (physics/tribology/pes.py:220).
SMOOTHING = 1e-3
# Cells on each side of the one of the points, and distance below which two positions are one,
# in angstrom.
REPLICAS = 3
SAME_POSITION = 0.01
# Points of the map along one side of the window, and at most when it covers the paths.
MAP_POINTS, MAX_MAP_POINTS = 120, 200
DASHES = {'-': 'solid', '--': 'dash', ':': 'dot'}
# Lines of the attempts of a relaxation, in order.
SERIES = ('#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647')
INK, RULE, SHADE = '#191919', '#b0b0b0', '#ececec'
ENERGY = 'ΔE (J/m²)'
# Names of the steps of an MLIP relaxation in its log: optimizer, step, time, energy, fmax.
LOG_LINE = re.compile(r'^\s*(\w+):\s+(\d+)(?:\[\s*\d+\])?\s+\S+\s+(-?[\d.]+)\*?\s+([\d.]+)\s*$',
                      re.MULTILINE)


# --- the potential energy surface -----------------------------------------------------

def same_positions(positions, cell):
    """Group the points of a PES that are at the same position of the cell.

    Parameters
    ----------
    positions : numpy.ndarray, (n, 2)
        In angstrom.
    cell : numpy.ndarray, (2, 2)
        Vectors a and b, in angstrom.

    Returns
    -------
    list of numpy.ndarray
        Indices of the points at each position, in the order of the first of each.
    """
    left, groups = np.arange(len(positions)), []
    while len(left):
        steps = (positions[left] - positions[left[0]]) @ np.linalg.inv(cell)
        distances = np.linalg.norm((steps - np.round(steps)) @ cell, axis=1)
        groups.append(left[distances < SAME_POSITION])
        left = left[distances >= SAME_POSITION]
    return groups


def interpolate_pes(points, cell):
    """Interpolation of a PES as in the steps ``plotpes``, on fewer centres (module notes).

    Parameters
    ----------
    points : array_like, (n, 3)
        ``<surface>.energy.pes_jm2``: x, y in angstrom and energy in J/m^2.
    cell : numpy.ndarray, (2, 2)
        Vectors a and b of the interface, in angstrom.

    Returns
    -------
    energy : callable
        Energy at any positions, ``(n, 2)`` in angstrom, referred to the
        lowest point: the minimum is at the origin.
    origin : numpy.ndarray, (2,)
        The lowest point: the lateral shift of the top slab at the origin.

    Notes
    -----
    Several points can have the lowest energy: the origin is the first of
    them once the points are brought into the cell and sorted as the step
    does, so that the paths of the step ``shear`` fall where they belong.
    """
    points = np.array(points, dtype=float)
    spatial = np.block([[cell, np.zeros((2, 1))], [np.zeros((1, 2)), np.ones((1, 1))]])
    points[:, :2] = pbc_coordinates(points[:, :2], spatial, to_array=True)
    points = rm_duplicates_2d(points)
    origin = points[np.argmin(points[:, 2]), :2]
    groups = same_positions(points[:, :2], cell)
    positions = points[[group[0] for group in groups], :2] - origin
    energies = [points[group, 2].mean() for group in groups]
    smoothing = [SMOOTHING / len(group) for group in groups]
    steps = np.arange(-REPLICAS, REPLICAS)
    replicas = np.array([[i, j] for i in steps for j in steps]) @ cell
    centres = (positions + replicas[:, None]).reshape(-1, 2)
    surface = RBFInterpolator(centres, np.tile(energies, len(replicas)),
                              kernel='thin_plate_spline',
                              smoothing=np.tile(smoothing, len(replicas)))

    def energy(where):
        # In the cell around the origin, far from the edges of the centres.
        steps = where @ np.linalg.inv(cell)
        return surface((steps - np.round(steps)) @ cell)
    return energy, origin


def pes_figure(content, surface):
    """Map of a PES, with the calculated points, the cell and the minimum energy paths.

    Parameters
    ----------
    content : Interface
    surface : str
        ``pes`` or ``pes_scf``, with its energies in the document.

    Returns
    -------
    dict
        The axes are the lateral shift of the top slab, as in the
        calculations, with the window of the figure of the step centred on
        the minimum, as the cell drawn; the paths of the step ``shear``,
        hidden until chosen in the legend, extend the map beyond it.
    """
    energies = content.document[surface]['energy']
    cell = np.array(content.rows['match/interface'].cell)[:2, :2]
    energy, origin = interpolate_pes(energies['pes_jm2'], cell)
    window = window_bounds(cell)
    paths = profiles(content) if surface == 'pes' else {}
    paths = {name: np.column_stack([path['x'], path['y']]) for name, path in paths.items()}
    bounds = window
    if paths:
        around = path_bounds(paths)
        bounds = [pick(pair) for pick, pair in zip((min, max, min, max), zip(window, around))]
    x, y = (np.linspace(low, high, min(round(MAP_POINTS * (high - low) / (window[1] - window[0])),
                                       MAX_MAP_POINTS)) for low, high in (bounds[:2], bounds[2:]))
    grid = np.stack(np.meshgrid(x, y), axis=-1)
    z = energy(grid.reshape(-1, 2)).reshape(grid.shape[:2])
    z -= z.min()
    colours = matplotlib.colormaps[COLOUR_MAP](np.linspace(0, 1, LEVELS))
    traces = [{
        'type': 'contour', 'x': _numbers(x + origin[0]), 'y': _numbers(y + origin[1]),
        'z': [_numbers(row) for row in z], 'showlegend': False, 'autocontour': False,
        'contours': {'start': 0, 'end': float(z.max()), 'size': float(z.max()) / LEVELS,
                     'showlines': False},
        'colorscale': [[n / (LEVELS - 1), to_hex(colour)] for n, colour in enumerate(colours)],
        'colorbar': {'title': {'text': ENERGY, 'side': 'right'}, 'thickness': 14,
                     'outlinewidth': 0},
        'hovertemplate': 'shift %{x:.2f}, %{y:.2f} Å<br>ΔE = %{z:.3f} J/m²<extra></extra>'}]
    corners = (np.array([[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]) - 0.5) @ cell + origin
    traces.append(_line(*corners.T, 'cell', INK, width=1, dash='dot') | {'hoverinfo': 'skip'})
    traces += [_line(*(path + origin).T, PATHS[name][2], PATHS[name][1],
                     dash=DASHES[PATHS[name][0]])
               | {'visible': 'legendonly', 'hoverinfo': 'skip'} for name, path in paths.items()]
    traces.append(_pes_points(content, surface, cell, np.array(bounds) + np.repeat(origin, 2)))
    layout = {'xaxis': {'title': {'text': 'shift along x (Å)'}, 'constrain': 'domain',
                        'range': _numbers(np.array(window[:2]) + origin[0])},
              'yaxis': {'title': {'text': 'shift along y (Å)'}, 'scaleanchor': 'x',
                        'constrain': 'domain', 'range': _numbers(np.array(window[2:]) + origin[1])},
              'height': 520}
    return {'data': traces, 'layout': layout}


def _pes_points(content, surface, cell, bounds):
    """Positions given to the interpolation inside ``bounds``, with the calculation of each."""
    points = content.document[surface]['energy']['grid']['hs_all_jm2']
    positions = np.array([point[1:3] for point in points])
    lowest = min(point[3] for point in points)
    steps = np.arange(-REPLICAS, REPLICAS + 1)
    replicas = np.array([[i, j] for i in steps for j in steps]) @ cell
    x0, x1, y0, y1 = bounds
    x, y, data = [], [], []
    for first, *_ in same_positions(positions, cell):
        label, energy = points[first][0], points[first][3]
        places = positions[first] + replicas
        places = places[(places >= [x0, y0]).all(axis=1) & (places <= [x1, y1]).all(axis=1)]
        x += _numbers(places[:, 0])
        y += _numbers(places[:, 1])
        data += [[label, round(energy - lowest, 4), content.link(f'{surface}/{label}')]
                 ] * len(places)
    return {'type': 'scatter', 'mode': 'markers', 'name': 'calculated points',
            'x': x, 'y': y, 'customdata': data,
            'marker': {'size': 9, 'color': '#ffffff', 'line': {'color': INK, 'width': 1.5}},
            'hovertemplate': '<b>%{customdata[0]}</b><br>shift %{x:.3f}, %{y:.3f} Å<br>'
                             'ΔE = %{customdata[1]:.3f} J/m²<extra></extra>'}


# --- the curves -----------------------------------------------------------------------

def profiles(content):
    """Profiles of the minimum energy paths of the step ``shear``: name -> columns, by name."""
    lines = content.outputs.get('shear/shear.output', '').splitlines()
    starts = [(n, re.match(r'# Profile along (\w+): ', line)) for n, line in enumerate(lines)]
    return {found[1]: _table(lines[n:]) for n, found in starts if found}


def shear_figures(content):
    """Delta E and the shear stress along each minimum energy path, in two figures."""
    figures = []
    for column, factor, title in (('ve', 1, ENERGY), ('force', 10, 'shear stress (GPa)')):
        traces = [_line(path['lxy'], factor * path[column], PATHS[name][2], PATHS[name][1],
                        dash=DASHES[PATHS[name][0]])
                  | {'hovertemplate': '%{y:.3f}'} for name, path in profiles(content).items()]
        figures.append({'data': traces, 'layout': {
            'xaxis': {'title': {'text': 'length along the path (Å)'}, 'hoverformat': '.2f'},
            'yaxis': {'title': {'text': title}, 'zeroline': True, 'zerolinecolor': RULE},
            'hovermode': 'x unified', 'height': 300}})
    return figures


def ppes_figure(content, name):
    """The perpendicular PES: the energy of each shift and the UBER curve fitted.

    Parameters
    ----------
    content : Interface
    name : str
        Text file of the step, ``ppes/ppes_<kind>_<site>.output``.

    Notes
    -----
    The energy is the one of the figure of the step (``ppes.draw_ppes``): the adhesion energy
    when the file has it, else the energy referred to the two slabs alone, else the energy
    above the lowest one.
    """
    text = content.outputs[name]
    site = re.search(r'ppes_[a-z]+_(\w+)\.output$', name)[1]
    table = _table(text.splitlines())
    shift, total = table['shift'], table['energy_Jm2']
    energy, title = total - total.min(), ENERGY
    for column, label in (('adhesion_Jm2', 'adhesion energy (J/m²)'),
                          ('separated_Jm2', 'E − E(bottom) − E(top) (J/m²)')):
        if column in table and not np.isnan(table[column]).any():
            energy, title = table[column], label
            break
    told = not np.isnan(table['distance']).any()
    x = table['distance'] if told else shift
    links = [[content.link(f'ppes/{site}_{value!r}')] for value in shift.tolist()]
    traces = [{'type': 'scatter', 'mode': 'markers', 'name': 'calculations', 'x': _numbers(x),
               'y': _numbers(energy), 'customdata': links, 'marker': {'size': 8, 'color': INK},
               'hovertemplate': '%{x:.3f} Å<br>%{y:.4f} J/m²<extra></extra>'}]
    fit = re.search(r'g = \S+ eV per cell \((\S+) J/m\^2\), l = (\S+) angstrom, s0 = (\S+) ang',
                    text)
    if fit:
        g, l, s0 = map(float, fit.groups())
        s = np.linspace(0, shift.max(), 200)
        traces.append(_line(x[0] - shift[0] + s,
                            energy[shift >= 0].min() + PPESModel.uber(s, g, l, s0), 'UBER fit',
                            to_hex(FIT_COLOUR)) | {'hoverinfo': 'skip'})
    return {'data': traces, 'layout': {
        'xaxis': {'title': {'text': 'distance between the slabs (Å)' if told
                            else 'shift of the top slab along z (Å)'}},
        'yaxis': {'title': {'text': title}}, 'height': 380}}


def charge_figure(content, name):
    """The charge displacement along z, the region between the slabs shaded.

    ``name`` is the text file of the step, ``charge/charge_<kind>_<site>.output``.
    """
    text = content.outputs[name]
    table = _table(text.splitlines())
    region = re.search(r'region between the slabs, .*: from (\S+) to (\S+) angstrom', text)
    low, high = map(float, region.groups())
    shade = {'type': 'rect', 'xref': 'x', 'yref': 'paper', 'x0': low, 'x1': high, 'y0': 0, 'y1': 1,
             'fillcolor': SHADE, 'line': {'width': 0}, 'layer': 'below'}
    trace = _line(table['z'], table['drho'], 'charge displacement', INK, digits=8)
    return {'data': [trace | {'hovertemplate': 'z = %{x:.2f} Å<br>Δρ = %{y:.5f} e/Å³'
                                               '<extra></extra>'}],
            'layout': {'xaxis': {'title': {'text': 'z (Å), contact plane at 0'}},
                       'yaxis': {'title': {'text': 'Δρ (e/Å³)'}, 'zeroline': True,
                                 'zerolinecolor': RULE},
                       'shapes': [shade], 'showlegend': False, 'height': 340}}


def relaxation_figures(row):
    """Energy and largest force at each step of a relaxation, one line per run; empty without steps.

    Parameters
    ----------
    row : ase.db.row.AtomsRow
        Row of a calculation. Its steps are the ionic steps of pw.x, one line
        per attempt, or those in the log of an MLIP relaxation, one line per
        optimizer. Only the former have a structure each, which a click shows.
    """
    steps, log = row.data.get('ionic_steps'), (row.data.get('files') or {}).get('optimizer.log')
    if steps:
        series = [(f'attempt {attempt}', energy, fmax) for attempt, energy, fmax
                  in zip(steps['attempt'], steps['energy'], steps['fmax'])]
    else:
        series = [(name, float(energy), float(fmax))
                  for name, _, energy, fmax in LOG_LINE.findall(log or '')]
    if len(series) < 2:
        return []
    names = list(dict.fromkeys(name for name, _, _ in series))
    last = next((energy for _, energy, _ in reversed(series) if energy is not None), 0)
    values = {'energy above the last (eV)': [None if e is None else e - last
                                             for _, e, _ in series],
              'largest force (eV/Å)': [fmax for _, _, fmax in series]}
    figures = []
    for title, value in values.items():
        traces = []
        for n, name in enumerate(names):
            at = [i for i, step in enumerate(series) if step[0] == name]
            traces.append({'type': 'scatter', 'mode': 'lines+markers', 'name': name,
                           'x': [i + 1 for i in at], 'y': [value[i] for i in at],
                           'line': {'color': SERIES[n % len(SERIES)], 'width': 2},
                           'marker': {'size': 6}, 'customdata': at if steps else None,
                           'hovertemplate': 'step %{x}<br>%{y:.4f}<extra>' + name + '</extra>'})
        figures.append({'data': traces, 'layout': {
            'xaxis': {'title': {'text': 'step'}}, 'showlegend': len(names) > 1,
            'yaxis': {'title': {'text': title}}, 'height': 260}})
    return figures


def _table(lines):
    """Columns of the first table of numbers of a text file of an analysis, by name.

    The names are those of the last comment before the numbers.
    """
    names, rows = [], []
    for line in lines:
        if not line.startswith('#'):
            rows.append([float(value) for value in line.split()])
        elif rows:
            break
        else:
            names = line[1:].split()
    return dict(zip(names, np.array(rows).T))


def _line(x, y, name, colour, width=2, dash='solid', digits=4):
    return {'type': 'scatter', 'mode': 'lines', 'name': name, 'x': _numbers(x, digits),
            'y': _numbers(y, digits), 'line': {'color': colour, 'width': width, 'dash': dash}}


def _numbers(values, digits=4):
    """A list of numbers for the page, rounded; None where not a number."""
    return [None if np.isnan(value) else round(float(value), digits) for value in values]
