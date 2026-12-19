# Author: Vito Foderà
# Created: 2026-12-19

"""Tests of the reading of a YAML file of settings (``xinterface.core.settings.yaml_file``).

The values that YAML 1.1 reads as something else (``1e-8``, ``12:00:00``, a
version), and the mistakes that PyYAML does not report: a key given twice, an
entry without a blank after its colon, and a directive of the scheduler left
outside the text of its jobscript.
"""

import pytest
import yaml

from xinterface.core.settings.yaml_file import YamlFileError, read_yaml

JOBSCRIPT = """\
cluster:
  run_command: mpirun pw.x
  calculations: |
    #!/bin/bash
    #SBATCH --nodes=1

    # a comment of the jobscript
    module load qe   # the version of the cluster
  groups: 2
"""


def read(tmp_path, text):
    path = tmp_path / 'settings.yaml'
    path.write_text(text, encoding='utf-8')
    return read_yaml(path)


@pytest.mark.parametrize('text, value', [
    ('1e-8', 1e-8), ('1.0e-8', 1e-8), ('1E5', 1e5), ('1.0e8', 1e8), ('1.0d-10', 1e-10),
    ('1D-3', 1e-3), ('.5', 0.5), ('-2.', -2.0), ('50', 50), ('-1', -1), ('007', 7),
    ('true', True), ('no', False), ('.true.', True), ('.FALSE.', False),
    ('12:00:00', '12:00:00'), ('00:30:00', '00:30:00'), ('2026-12-19', '2026-12-19'),
    ('6 6 1 0 0 0', '6 6 1 0 0 0'), ('mv', 'mv'), ('"1e-8"', '1e-8'), ("'true'", 'true'),
    ('[1.5, 1.5]', [1.5, 1.5]), ('{Fe: 0.5}', {'Fe': 0.5}), ('3.1.0', '3.1.0'),
])
def test_values(tmp_path, text, value):
    given = read(tmp_path, f'key: {text}\n')['key']
    assert given == value and type(given) is type(value)


@pytest.mark.parametrize('text, version', [('7.2', '7.2'), ('7.10', '7.10'), ('7', '7'), ('"7.3.1"', '7.3.1')])
def test_a_version_is_text_wherever_it_is(tmp_path, text, version):
    data = read(tmp_path, f'qe:\n  version: {text}\nmlip: {{version: {text}}}\n')
    assert data == {'qe': {'version': version}, 'mlip': {'version': version}}


def test_empty_entries_are_not_given(tmp_path):
    data = read(tmp_path, 'masses:\nqe:\n  version:\n  ions:\n  system: {ecutwfc: 60, ecutrho: null}\n'
                          'slabs:\n  - {file: a.pwi, name: }\n')
    assert data == {'qe': {'system': {'ecutwfc': 60}}, 'slabs': [{'file': 'a.pwi'}]}
    assert read(tmp_path, '# only a comment\n') == {}


def test_text_of_a_jobscript(tmp_path):
    cluster = read(tmp_path, JOBSCRIPT)['cluster']
    assert cluster['calculations'] == ('#!/bin/bash\n#SBATCH --nodes=1\n\n# a comment of the '
                                       'jobscript\nmodule load qe   # the version of the cluster\n')
    assert cluster['groups'] == 2


@pytest.mark.parametrize('old, new, number', [
    # Less indented than the text: for YAML, a comment.
    ('    #SBATCH --nodes=1', '#SBATCH --nodes=1', 5),
    ('    #SBATCH --nodes=1', '  #SBATCH --nodes=1', 5),
    # After the text, or before it.
    ('  groups: 2', '  groups: 2\n  #SBATCH --mem=8G', 10),
    ('cluster:\n', '#SBATCH --mem=8G\ncluster:\n', 1),
    ('    #SBATCH --nodes=1', '#PBS -l select=1', 5),
])
def test_directive_outside_the_text_of_a_jobscript(tmp_path, old, new, number):
    text = JOBSCRIPT.replace(old, new)
    assert text != JOBSCRIPT
    with pytest.raises(YamlFileError, match=rf"^line {number}: '#(SBATCH|PBS) .* is outside the text "
                                            'of a jobscript, where YAML takes it as a comment'):
        read(tmp_path, text)


def test_jobscript_written_by_a_program(tmp_path):
    text = '#!/bin/bash\n#SBATCH --nodes=1\n\nmodule load qe  # comment\n'
    data = {'cluster': {'calculations': text, 'groups': 2}}
    assert '|' not in yaml.safe_dump(data)  # in quotes, over several lines
    assert read(tmp_path, yaml.safe_dump(data)) == data


def test_directive_in_a_comment_of_the_file(tmp_path):
    # "# #SBATCH" is a comment for the scheduler too.
    assert read(tmp_path, f'# #SBATCH --mem=8G is for the analyses\n{JOBSCRIPT}')['cluster']['groups'] == 2


def test_key_given_twice(tmp_path):
    with pytest.raises(YamlFileError, match=r"^line 3, column 3: 'pes' is given twice in the same section"):
        read(tmp_path, 'steps:\n  pes: {groups: 1}\n  pes: {groups: 2}\n')
    # The same key in two sections.
    assert read(tmp_path, 'a: {x: 1}\nb: {x: 2}\n') == {'a': {'x': 1}, 'b': {'x': 2}}


@pytest.mark.parametrize('entries, key, column', [
    ('{Fe:0.5}', 'Fe:0.5', 7), ('{Fe 0.5}', 'Fe 0.5', 7), ('{Ni: 0.3, Fe:0.5}', 'Fe:0.5', 16),
    ('{Fe: 0,5}', '5', 13), ('{Fe}', 'Fe', 7),
])
def test_entry_without_its_colon(tmp_path, entries, key, column):
    with pytest.raises(YamlFileError, match=rf"^line 2, column {column}: '{key}' has no value: write "
                                            '"key: value", with a blank after the colon'):
        read(tmp_path, f'a: 1\nkey: {entries}\n')


def test_entry_empty_after_its_colon(tmp_path):
    assert read(tmp_path, 'a: {Fe: , Ni: null, "Cu":0.5, Al: }\nb:   # later\n') == {'a': {'Cu': 0.5}}


def test_sections_merged(tmp_path):
    data = read(tmp_path, 'steps:\n  pes: &long {walltime: 12:00:00}\n  ppes: {<<: *long, groups: 2}\n')
    assert data['steps']['ppes'] == {'walltime': '12:00:00', 'groups': 2}


@pytest.mark.parametrize('text, message', [
    ('a: [1, 2\nb: 3\n', r'^line \d+, column \d+: '),
    ('a: 1\n\tb: 2\n', r'^line 2, column 1: '),
    ('- a\n- b\n', '^"key: value" entries are required$'),
    ('a text\n', '^"key: value" entries are required$'),
])
def test_files_that_are_not_settings(tmp_path, text, message):
    with pytest.raises(YamlFileError, match=message):
        read(tmp_path, text)


def test_missing_file(tmp_path):
    with pytest.raises(OSError):
        read_yaml(tmp_path / 'missing.yaml')
