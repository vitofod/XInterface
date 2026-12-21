# Author: Vito Foderà
# Created: 2026-12-21

"""Which results of a run are still those of its calculations.

``system.json`` keeps the results of a step until the step is analysed again:
after ``prepare pes --replace`` it still holds the PES of the calculations
replaced, and the adhesion and the shear strength that came from it. The
workflow does not take them for current; the database does not show them
either, and says why.

An analysis is told apart by its step, the type of the adhesion and the site
(``analysis_of``). Its results are superseded when

- a calculation behind them was replaced, was run again with other results, or
  can no longer be used (``core.store.reuse_problem``), as in
  ``core.store.entry_is_current``;
- the step has other calculations now, e.g. other shifts of ``ppes``;
- an entry of the document that they were computed from is another now, or the
  grid of ``kpoints: auto``;
- they were computed from superseded results.

The settings of the run are not needed: after a change of ``config.yaml`` the
results are shown as long as the calculations of the run are those behind them.

``lowest_energies`` applies the rule of ``core.store.check_energy_model`` to the
energies that the database compares: only calculations of the run as it is now,
all with the same energy model.
"""

from xinterface.core.store import canonical_json, content_digest
from xinterface.core.store.record import split_calc_id
from xinterface.execution.orchestrator import INTERFACE_GRAPH, interface_graph
from xinterface.workflows.interface.adhesion import (BOT_SLAB, SHIFTS, TOP_SLAB, entries_read,
                                                     site_inputs)
from xinterface.workflows.interface.ppes import interface_entry
from xinterface.workflows.interface.shear import CELL, INTERFACE, PES_JM2

# Steps whose calculations differ only in the position of the top slab, so that their energies
# compare: those of ppes at each site.
SURFACES = ('pes', 'pes_scf')
COMPARED = SURFACES + ('ppes',)
SITES = ('min_site', 'max_site')


def analysis_of(item):
    """Step, type of the adhesion and site of an entry of the provenance, None where it has none."""
    parameters = item['parameters']
    return item['step'], parameters.get('type'), parameters.get('site')


def group_of(calc_id):
    """Step and site of a calculation: those of a group belong to one analysis.

    The labels of ``ppes`` and ``charge`` start with the site; the other steps have none.
    """
    step, label = split_calc_id(calc_id)
    return step, next((site for site in SITES
                       if step in ('ppes', 'charge') and label.startswith(site)), None)


def _read_by(item, document):
    """Entries of the document that an analysis reads, by the name of its input.

    ``plotpes`` and ``plotpes_scf`` also read the energies and the cell of the PES: a new
    analysis of the PES empties their entries.
    """
    step, kind, site = analysis_of(item)
    if step in SURFACES:
        return {'interface': INTERFACE, 'bot_slab': BOT_SLAB, 'top_slab': TOP_SLAB,
                'shifts': SHIFTS}
    if step in ('plotpes', 'plotpes_scf'):
        return {'inter_all': ('highsym', 'inter_all')}
    if step == 'shear':
        return {'pes_jm2': PES_JM2, 'cell': CELL}
    if step == 'adhesion':
        match, surface = entries_read(item['parameters']['pes'], kind)
        sites = [value_at(document, ('pes_scf', 'energy', name)) for name in SITES]
        return match | surface | (site_inputs(sites) if kind == 'short' else {})
    if step in ('ppes', 'charge'):
        return {'interface': interface_entry(kind, site)}
    return {}


def value_at(document, path):
    """Value of an entry of a document, None without it."""
    for key in path:
        document = document.get(key) if isinstance(document, dict) else None
    return document


def superseded(document, provenance, rows, steps, automatic):
    """The analyses whose results are no longer those of the run, each with the reason.

    Parameters
    ----------
    document : dict
        Document of the system, with its structures.
    provenance : list of dict
        Its provenance, as in ``system.json``.
    rows : dict
        Rows of the database by ``calc_id`` (``build.write_database``).
    steps : dict
        State of the steps, as the orchestrator saved it; empty without one.
    automatic : bool
        Whether the run has ``kpoints: auto``: the grid of ``match`` is then
        that of every step.

    Returns
    -------
    reasons : dict
        Analysis (``analysis_of``) -> why its results are superseded.
    outdated : set of str
        Calculations made from superseded results or entries: their energies
        are not those of the interface of the run as it is now.
    """
    reasons, outdated = {}, set()
    present = {analysis_of(item) for item in provenance}
    grid = (document.get('comp_params') or {}).get('grid') if automatic else None
    for step in INTERFACE_GRAPH:
        for item in (item for item in provenance if item['step'] == step):
            before = (_inputs_problem(item, document, grid)
                      or _upstream_problem(item, present, reasons))
            if before:
                outdated |= {calc_id for calc_id, fingerprint in item['calculations'].items()
                             if calc_id in rows
                             and rows[calc_id]['data']['record']['fingerprint'] == fingerprint}
            reason = _calculations_problem(item, rows, steps) or before
            if reason:
                reasons.setdefault(analysis_of(item), reason)
    return reasons, outdated


def _calculations_problem(item, rows, steps):
    """What changed in the calculations behind an analysis since it was made, or None."""
    changed = {}
    for calc_id, fingerprint in item['calculations'].items():
        data = rows[calc_id]['data'] if calc_id in rows else None
        if data is None:
            why = 'no longer in the run'
        elif data['record']['fingerprint'] != fingerprint:
            why = 'replaced by another calculation'
        elif data.get('problem'):
            why = data['problem']
        # The rows that an earlier version of the package wrote have no digest.
        elif 'results_digest' in data and data['results_digest'] != item['results'].get(calc_id):
            why = 'run again, with other results'
        else:
            continue
        changed.setdefault(why, []).append(calc_id)
    if changed:
        return '; '.join(ids[0] + (f' and {len(ids) - 1} more' if ids[1:] else '') + f': {why}'
                         for why, ids in changed.items())
    group = {group_of(calc_id) for calc_id in item['calculations']}
    planned = {calc_id for calc_id in (steps.get(item['step']) or {}).get('calculations') or ()
               if group_of(calc_id) in group}
    if planned and planned != set(item['calculations']):
        return (f'the step has other calculations now: {len(planned)}, and the results come from '
                f'{len(item["calculations"])}')
    return None


def _inputs_problem(item, document, grid):
    """Which entry read by an analysis is another now, or None."""
    for name, path in _read_by(item, document).items():
        if name not in item['inputs']:
            continue
        value = value_at(document, path)
        if value is None or content_digest(value) != item['inputs'][name]:
            return f'computed from another {".".join(path)}'
    used = (item['parameters'].get('comp_params') or {}).get('grid')
    if grid and used and used != grid:
        return (f'computed with {" x ".join(map(str, used))} k-points, and match gives '
                f'{" x ".join(map(str, grid))} now')
    return None


def _upstream_problem(item, present, reasons):
    """Which analysis read by this one is superseded or missing, or None."""
    step, kind, _ = analysis_of(item)
    for name in interface_graph(item['parameters'].get('pes', 'pes'))[step]:
        read = (name, kind if name == 'adhesion' else None, None)
        if read in reasons:
            return f'computed from the results of {name}, which are superseded'
        if read not in present:
            return f'computed from the results of {name}, which are no longer there'
    return None


def lowest_energies(rows, steps, provenance, outdated):
    """Lowest energy of each group of calculations whose energies compare.

    Parameters
    ----------
    rows, steps : dict
        As in ``superseded``.
    provenance : list of dict
        The entries whose results are current.
    outdated : set of str
        Calculations made from superseded results (``superseded``).

    Returns
    -------
    lowest : dict
        ``calc_id`` -> lowest energy of its group, in eV, for the calculations
        whose energy compares with it: those that the step has now or, of
        another site or without the state of the steps, those behind the
        results that are current.
    refused : dict
        Step -> why the energies of its calculations are not compared.
    """
    groups = {}
    for calc_id in rows:
        if split_calc_id(calc_id)[0] in COMPARED:
            groups.setdefault(group_of(calc_id), []).append(calc_id)
    behind = {calc_id for item in provenance for calc_id in item['calculations']}
    lowest, refused = {}, {}
    for (step, _), calc_ids in groups.items():
        planned = (steps.get(step) or {}).get('calculations')
        chosen = ([c for c in calc_ids if c in (planned or ())]
                  or [c for c in calc_ids if c in behind] or (calc_ids if planned is None else []))
        energies, models = {}, set()
        for calc_id in chosen:
            row = rows[calc_id]
            if row.get('energy') is None or calc_id in outdated or row['data'].get('problem'):
                continue
            record = row['data']['record']
            energies[calc_id] = row['energy']
            models.add((record['engine']['name'], record['engine']['program'],
                        canonical_json(record['energy_model'])))
        if len(models) > 1:
            refused[step] = (f'its calculations have {len(models)} different energy models: their '
                             'energies are not compared')
        elif energies:
            lowest |= dict.fromkeys(energies, min(energies.values()))
    return lowest, refused
