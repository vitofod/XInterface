# Author: Vito Foderà
# Created: 2026-12-18

"""Reading of a YAML file with the values that a settings file means.

PyYAML follows YAML 1.1, where some values of a calculation are not read as
they look: ``1e-8`` is a text, ``12:00:00`` is the number 43200 and ``7.10``
the number 7.1. ``read_yaml`` reads instead:

- as numbers, reals without a point or without the sign of the exponent, and
  the double precision constants of Fortran: ``1e-8``, ``1.0e8``, ``1.0d-10``;
- as booleans, ``.true.`` and ``.false.`` too;
- as text, times (``12:00:00``) and dates;
- as text, the value of every key ``version``: ``7.10`` is not ``7.1``.

Three mistakes that PyYAML does not report are errors:

- a key written twice in a section, of which it keeps the last;
- an entry without a blank after its colon, ``{Fe:0.5}``, or with a comma in
  its number, ``{Fe: 0,5}``: it reads the key ``Fe:0.5``, or ``5``, without a
  value;
- a directive of a scheduler (``#SBATCH ...``) outside the text of a jobscript.
  In YAML a line that starts with ``#`` and is less indented than the text it
  should belong to is a comment: the directive would be lost without a word.

An entry left empty (``masses:`` with nothing after it) counts as not given.

Notes
-----
XBulk and XSurf read their settings with ``yaml.safe_load`` and turn ``1e-10``
and ``1d-10`` into numbers afterwards; an empty entry is not given there
either. A section copied from their files means the same here.
"""

import re
from pathlib import Path

import yaml

from .schema import DIRECTIVES

_TAG = 'tag:yaml.org,2002:'
_NUMBERS = '-+0123456789.'


class YamlFileError(ValueError):
    """A file that is not valid YAML, or not a list of ``key: value``."""


class _SettingsLoader(yaml.SafeLoader):
    """Safe loader of PyYAML with the values described in this module.

    ``text_lines`` holds the numbers, counted from 0, of the lines of the
    texts after ``|`` or ``>``, or in quotes, as programs write them.
    """

    # The resolvers of YAML 1.1 are replaced by those added below.
    yaml_implicit_resolvers = {}

    def __init__(self, stream):
        super().__init__(stream)
        self.text_lines = set()

    def compose_scalar_node(self, anchor):
        """A value; the lines of a text of several lines are noted."""
        node = super().compose_scalar_node(anchor)
        if node.style:
            end = node.end_mark
            self.text_lines.update(range(node.start_mark.line + 1, end.line + (end.column > 0)))
        return node

    def compose_mapping_node(self, anchor):
        """A section: no key twice or without its colon, and the text of ``version`` as written."""
        node = super().compose_mapping_node(anchor)
        seen = set()
        for key, value in node.value:
            if key.value == '<<':  # several sections may be merged
                continue
            if isinstance(key, yaml.ScalarNode) and key.value in seen:
                raise yaml.MarkedYAMLError(problem=f'{key.value!r} is given twice in the same '
                                           'section', problem_mark=key.start_mark)
            seen.add(key.value if isinstance(key, yaml.ScalarNode) else id(key))
            if value.value == '' and ':' not in key.end_mark.buffer[key.end_mark.pointer:
                                                                    value.start_mark.pointer]:
                raise yaml.MarkedYAMLError(problem=f'{key.value!r} has no value: write "key: '
                                           'value", with a blank after the colon and a point in '
                                           'the decimals', problem_mark=key.start_mark)
            if (key.value == 'version' and isinstance(value, yaml.ScalarNode)
                    and value.tag != f'{_TAG}null'):
                value.tag = f'{_TAG}str'
        return node


for _name, _pattern, _first in (
        ('null', r'~|null|Null|NULL|', ['~', 'n', 'N', '']),
        ('bool', r'true|True|TRUE|false|False|FALSE|yes|Yes|YES|no|No|NO|on|On|ON|off|Off|OFF'
                 r'|\.(?:true|TRUE|false|FALSE)\.', 'tTfFyYnNoO.'),
        ('int', r'[-+]?[0-9]+', _NUMBERS),
        ('float', r'[-+]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eEdD][-+]?[0-9]+)?', _NUMBERS),
        ('merge', r'<<', '<')):
    _SettingsLoader.add_implicit_resolver(_TAG + _name, re.compile(f'^(?:{_pattern})$'),
                                          list(_first))
_SettingsLoader.add_constructor(
    _TAG + 'bool', lambda loader, node: loader.bool_values[node.value.strip('.').lower()])
_SettingsLoader.add_constructor(_TAG + 'int', lambda loader, node: int(node.value))
_SettingsLoader.add_constructor(
    _TAG + 'float', lambda loader, node: float(re.sub('[dD]', 'e', node.value)))


def _given(value):
    """The sections without the entries left empty, at every level."""
    if isinstance(value, dict):
        return {k: _given(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_given(v) for v in value]
    return value


def _check_directives(lines, text_lines):
    """Raise YamlFileError for a directive of a scheduler that is not in ``text_lines``."""
    for number, line in enumerate(lines):
        if line.lstrip().startswith(DIRECTIVES) and number not in text_lines:
            raise YamlFileError(f'line {number + 1}: {line.strip()!r} is outside the text of a '
                                'jobscript, where YAML takes it as a comment: indent it like the '
                                'other lines of the text')


def read_yaml(path):
    """Read a YAML file made of ``key: value`` entries.

    Parameters
    ----------
    path : str or pathlib.Path

    Returns
    -------
    dict
        The entries, without those left empty; ``{}`` for an empty file.

    Raises
    ------
    OSError
        If the file cannot be read.
    YamlFileError
        If it is not valid YAML (with the line and the column), gives a key
        twice, does not hold ``key: value`` entries, or has a directive of a
        scheduler outside the text of a jobscript.
    """
    content = Path(path).read_bytes()
    lines = content.decode('utf-8', 'replace').split('\n')
    try:
        loader = _SettingsLoader(content)
        data = loader.get_single_data()
    except yaml.MarkedYAMLError as error:
        mark = error.problem_mark or error.context_mark
        if mark:  # a directive outside the text ends it: the error is on the lines after it
            _check_directives(lines[:mark.line], loader.text_lines)
        where = f'line {mark.line + 1}, column {mark.column + 1}: ' if mark else ''
        context = f' ({error.context})' if error.context else ''
        raise YamlFileError(f'{where}{error.problem}{context}') from None
    except yaml.YAMLError as error:
        raise YamlFileError(str(error)) from None
    _check_directives(lines, loader.text_lines)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise YamlFileError('"key: value" entries are required')
    return _given(data)
