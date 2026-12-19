# Author: Vito Foderà
# Created: 2026-10-23

"""Reading of the YAML settings into the dataclasses of ``schema.py``.

The file is read by ``read_yaml``, every section is converted by dacite into
its dataclass, and then the ``check`` methods of the schema validate the
result. Every error is a ``SettingsError`` that names the file and the path
of the field, e.g. ``cluster.steps.pes.walltime``.

``load_settings`` also reads the values that the settings take from other
files: the pseudopotentials written ``auto`` and the masses not given, from
the structure files; with ``kpoints: auto`` the grids of the two slabs, from
their files; the bulk moduli, from the results of XBulk.

Notes
-----
As in Xsorb (``xsorb/settings/settings.py:78-109``, CC BY 4.0) each section is
converted by dacite. Differences:

- an unknown key is an error in every section of the schema (in Xsorb only in
  ``Structure``). The pw.x namelists are free: their keys are those of pw.x;
- the form of the file is checked before dacite (``_check_form``), so that an
  error gives the whole path of the value, also in a list, and for an unknown
  key the allowed ones;
- in the sections of the schema integers are accepted for real numbers, and
  booleans are not accepted for numbers;
- after dacite, ``validate`` runs the ``check`` methods of the schema, then
  logs as warnings the ``advice`` of the sections that give it.

A file with ``structure`` and without ``generation`` gets the defaults of
``generation`` (``GenerationParams()``), as documented for its keys; in the
workflow ``generation`` is not read and stays as given.
"""

import copy
import logging
import os
import re
import types
import typing
from dataclasses import MISSING, fields, is_dataclass
from pathlib import Path

from dacite import Config, DaciteError, from_dict

from .schema import (AUTO, KEY_HINTS, TYPE_HINTS, GenerationParams, Settings, SettingsError,
                     Species, join, section_of, walk)
from .yaml_file import YamlFileError, read_yaml

logger = logging.getLogger(__name__)

# Sentences on the values read from other files already logged by this process: the
# settings are loaded again by every step at every pass of the orchestrator.
_LOGGED = set()

KPOINTS_FORMS = ('give auto, a density as {kdens: 3}, or a grid as 6 6 1 0 0 0: three divisions and '
                 'three shifts (0 0 0 if left out)')
# Line of the results of XBulk (<prefix>_results.txt) with the bulk modulus of the fit.
XBULK_B0 = re.compile(r'^B0\s*=\s*([0-9.]+)\s*\+-.*GPa', re.MULTILINE)


def load_settings(path):
    """Read, convert and validate a YAML settings file.

    Parameters
    ----------
    path : str or pathlib.Path
        The settings file.

    Returns
    -------
    Settings
        With ``source`` set to ``path``, ``pseudo_dir`` absolute, the bulk
        moduli given as a file replaced by their values and, unless an MLIP
        engine runs the calculations, the mass and the pseudopotential of every
        species (``xinterface.core.structures.resolve_species``) and, with
        ``kpoints: auto``, the grid of each slab (``resolve_slab_kpoints``).
        ``files_read`` tells where each value was read; each sentence is
        logged once per process.

    Raises
    ------
    SettingsError
        If the file cannot be read, is not valid YAML or does not follow the
        schema, or if a value cannot be read from the file that should give
        it.
    """
    # Imported here: the structures do not depend on the settings, and the settings
    # need them only for this.
    from xinterface.core.structures import (StructureError, resolve_slab_kpoints,
                                            resolve_species)

    path = Path(path)
    if path.suffix == '.toml':
        raise SettingsError('', 'the settings are now a YAML file, config.yaml for a run: '
                                'docs/configuration.md lists the new name of every key', path)
    try:
        data = read_yaml(path)
    except OSError as error:
        raise SettingsError('', f'cannot read the settings: {error}', path) from None
    except YamlFileError as error:
        raise SettingsError('', f'invalid YAML: {error}', path) from None
    try:
        settings = settings_from_dict(data)
        settings.source = path
        if settings.pseudo_dir:
            settings.pseudo_dir = _from_folder(settings.pseudo_dir, path.parent)
        settings.files_read = _read_bulk_moduli(settings)
        # An MLIP takes the species from the structure, and has no k-points.
        if settings.engine == 'qe':
            settings.files_read += resolve_species(settings) + resolve_slab_kpoints(settings)
    except SettingsError as error:
        raise SettingsError(error.path, error.message, path) from None
    except (StructureError, OSError) as error:
        raise SettingsError('', str(error), path) from None
    for sentence in settings.files_read:
        if sentence not in _LOGGED:
            _LOGGED.add(sentence)
            logger.info('%s', sentence)
    return settings


def settings_from_dict(data):
    """Convert and validate the entries of a settings file.

    Parameters
    ----------
    data : dict
        The settings as given by ``read_yaml``.

    Returns
    -------
    Settings
        With ``source`` left to None, and the values to read from other files
        as written.

    Raises
    ------
    SettingsError
        If ``data`` does not follow the schema.
    """
    data = copy.deepcopy(data)
    _convert_kpoints(data, '')
    interface = data.get('interface')
    slabs = interface.get('slabs') if isinstance(interface, dict) else None
    for i, slab in enumerate(slabs if isinstance(slabs, list) else ()):
        _convert_kpoints(slab, f'interface.slabs[{i}]')
    _check_form(Settings, data, '')
    try:
        settings = from_dict(Settings, data, Config(strict=True, type_hooks={float: _real}))
    except DaciteError as error:
        raise SettingsError('', str(error)) from None
    if settings.structure is not None and settings.generation is None:
        settings.generation = GenerationParams()
    settings.atomic_species = [
        Species(label, settings.masses.get(label), pseudo, settings.starting_magnetization.get(label))
        for label, pseudo in settings.pseudos.items()]
    validate(settings)
    return settings


def validate(settings):
    """Run every check of the schema, innermost sections first, and log its advice.

    The sections that the engine does not read (``Settings.unread_sections``,
    those of pw.x with an MLIP) are neither checked nor advised.

    Parameters
    ----------
    settings : Settings

    Raises
    ------
    SettingsError
        At the first check that fails.
    """
    unread = settings.unread_sections()
    nodes = [(path, node) for path, node in walk(settings) if section_of(path) not in unread]
    for path, node in nodes:
        if hasattr(node, 'check'):
            node.check(path)
    for path, node in nodes:
        for note in node.advice(path) if hasattr(node, 'advice') else ():
            logger.warning('%s', note)


# --- values in several forms -----------------------------------------------------------

def _convert_kpoints(section, path):
    """Turn ``kpoints`` of a section, in any of its forms, into the fields of ``KPoints``."""
    if not isinstance(section, dict) or 'kpoints' not in section:
        return
    value, path = section['kpoints'], join(path, 'kpoints')
    given = value if isinstance(value, dict) else {}
    if value in (AUTO, 'gamma'):
        section['kpoints'] = {'mode': value}
    elif ('kdens' in given) != ('grid' in given):
        rest = {k: v for k, v in given.items() if k != 'grid'}
        unknown = [k for k in rest if k not in ('kdens', 'gamma_for_unshifted_1x1x1')]
        if unknown:
            raise SettingsError(f'{path}.{unknown[0]}', f'unknown key ({KPOINTS_FORMS})')
        section['kpoints'] = {'mode': 'kdens', **rest} if 'kdens' in given else \
            {**_grid(given['grid'], f'{path}.grid'), **rest}
    else:
        section['kpoints'] = _grid(value, path)


def _grid(value, path):
    """A grid written ``6 6 1`` or ``6 6 1 0 0 0``, as a text or as a list."""
    numbers = value.split() if isinstance(value, str) else value
    if isinstance(numbers, list) and len(numbers) in (3, 6):
        numbers = [int(n) if isinstance(n, str) and n.isdigit() else n for n in numbers]
        if all(type(n) is int for n in numbers):
            return {'mode': 'automatic', 'grid': numbers[:3], 'offset': numbers[3:] or [0, 0, 0]}
    raise SettingsError(path, f'{KPOINTS_FORMS}; got {_shown(value)}')


def _from_folder(file, folder):
    """Path of a file of the settings: ``~`` and variables expanded, relative to ``folder``.

    A variable that this machine does not define stays as written.
    """
    file = os.path.expanduser(os.path.expandvars(file))
    return file if file.startswith(('/', '$')) else os.path.abspath(os.path.join(folder, file))


def _read_bulk_moduli(settings):
    """Replace the bulk moduli given as a results file of XBulk by the value in it.

    Returns
    -------
    list of str
        One sentence for each value read, with the file it comes from.
    """
    interface, sentences = settings.interface, []
    for i, slab in enumerate(interface.slabs if interface is not None and interface.set_bm else ()):
        if not isinstance(slab.bulk_modulus, str) or not slab.bulk_modulus:
            continue
        where = f'interface.slabs[{i}].bulk_modulus'
        file = _from_folder(slab.bulk_modulus, settings.source.parent)
        try:
            found = XBULK_B0.search(Path(file).read_text(encoding='utf-8'))
        except (OSError, UnicodeDecodeError) as error:
            raise SettingsError(where, f'{slab.bulk_modulus!r} is neither a number in GPa nor the '
                                       f'results file of XBulk: {error}') from None
        if found is None:
            raise SettingsError(where, f'{file} has no line "B0 = ... GPa": give the '
                                       '<prefix>_results.txt of XBulk')
        given, slab.bulk_modulus = slab.bulk_modulus, float(found[1])
        sentences.append(f'{where} = {slab.bulk_modulus} GPa, read from {given}')
    return sentences


# --- conversion ---------------------------------------------------------------------------

def _real(value):
    return float(value) if type(value) is int else value


def _shown(value):
    """A value in an error message, cut when long (e.g. the text of a jobscript)."""
    text = repr(value)
    return text if len(text) <= 80 else f'{text[:77]}...'


def _without_none(type_):
    if isinstance(type_, types.UnionType):
        args = [arg for arg in typing.get_args(type_) if arg is not type(None)]
        if len(args) == 1:
            return args[0]
    return type_


def _type_name(type_):
    type_ = _without_none(type_)
    if typing.get_origin(type_) is list:
        item = _type_name(typing.get_args(type_)[0])
        return 'a list of sections' if item == 'a section' else f'a list of {item}'
    if is_dataclass(type_) or typing.get_origin(type_) is dict:
        return 'a section'
    return getattr(type_, '__name__', str(type_))


def _is(value, type_):
    """Whether a value has a type of the schema; the entries of a section or list are not read."""
    if isinstance(type_, types.UnionType):
        return any(_is(value, one) for one in typing.get_args(type_))
    if type_ is typing.Any:
        return True
    kind = dict if is_dataclass(type_) else typing.get_origin(type_) or type_
    if isinstance(value, bool):
        return kind is bool
    return isinstance(value, (int, float) if kind is float else kind)


def _check_form(type_, value, path):
    """Check a value of the file, and all that it holds, against a type of the schema.

    Raises
    ------
    SettingsError
        For an unknown key, a required one that is missing or a value of the
        wrong type.
    """
    if not _is(value, type_):
        hint = TYPE_HINTS.get(path)
        raise SettingsError(path, f'expected {_type_name(type_)}, got {_shown(value)}'
                                  + (f' ({hint})' if hint else ''))
    if value is None:
        return
    type_ = _without_none(type_)
    if is_dataclass(type_):
        hints = typing.get_type_hints(type_)
        known = {f.name: f for f in fields(type_) if f.init}
        for key in value:
            if key not in known:
                child = join(path, key)
                reason = KEY_HINTS.get(child) or KEY_HINTS.get(key) or \
                    f'allowed keys: {", ".join(known)}'
                raise SettingsError(child, f'unknown key ({reason})')
        for key, field in known.items():
            if key in value:
                _check_form(hints[key], value[key], join(path, key))
            elif field.default is MISSING and field.default_factory is MISSING:
                raise SettingsError(join(path, key), 'required key missing')
    elif typing.get_origin(type_) is dict:
        for key, entry in value.items():
            _check_form(typing.get_args(type_)[1], entry, join(path, key))
    elif typing.get_origin(type_) is list:
        for i, entry in enumerate(value):
            _check_form(typing.get_args(type_)[0], entry, f'{path}[{i}]')
