# Author: Vito Foderà
# Created: 2026-11-18

"""Tests of the pseudopotentials written ``auto`` in ``pseudos`` and of the masses not given.

They are read from the ``ATOMIC_SPECIES`` of the structure files of the settings
when the settings are loaded; a mass that no file gives is the standard atomic
weight of the element. The order and the labels of the species, and
``starting_magnetization``, stay as written.
"""

import logging
from pathlib import Path

import pytest
from pymatgen.core.lattice import Lattice
from pymatgen.core.structure import Structure

from xinterface.core.settings import SettingsError, load_settings
from xinterface.core.settings.schema import AUTO, Species
from xinterface.core.structures import StructureError, resolve_species, write_structure

DATA = Path(__file__).resolve().parent / 'data' / 'qe'
EXAMPLES = Path(__file__).resolve().parent.parent / 'examples'

PWI = """&CONTROL
  calculation = 'scf'
/
&SYSTEM
  ibrav = 0, nat = 1, ntyp = {ntyp}
/
&ELECTRONS
/
CELL_PARAMETERS angstrom
  3.0 0.0 0.0
  0.0 3.0 0.0
  0.0 0.0 20.0
ATOMIC_SPECIES
{species}
ATOMIC_POSITIONS angstrom
{first} 0.0 0.0 2.0
K_POINTS gamma
"""


def write_pwi(path, species):
    """A pw.x input with the ATOMIC_SPECIES ``[(label, mass, UPF file), ...]``."""
    lines = '\n'.join(f'{label} {mass} {upf}' for label, mass, upf in species)
    path.write_text(PWI.format(ntyp=len(species), species=lines, first=species[0][0]))
    return path


@pytest.fixture
def settings(tmp_path):
    """The settings of the interface example, with the slab files in ``tmp_path``."""
    loaded = load_settings(EXAMPLES / 'interface.yaml')
    loaded.source = tmp_path / 'config.yaml'
    loaded.interface.slabs[0].file, loaded.interface.slabs[1].file = 'a.pwi', 'b.pwi'
    return loaded


def values(settings):
    return [(s.label, s.mass, s.pseudopotential, s.starting_magnetization)
            for s in settings.atomic_species]


def test_species_read_from_the_slab_files_keep_their_order_and_the_magnetization(tmp_path, settings):
    write_pwi(tmp_path / 'a.pwi', [('Fe', 55.845, 'Fe.upf'), ('Cu', 63.546, 'Cu.upf')])
    write_pwi(tmp_path / 'b.pwi', [('Cu', 63.546, 'Cu.upf')])
    settings.atomic_species = [Species('Cu', None, AUTO), Species('Fe', None, 'Fe_given.upf', 0.4)]
    sentences = resolve_species(settings)
    # The order is that of the settings, not that of the files; what was written stays.
    assert values(settings) == [('Cu', 63.546, 'Cu.upf', None), ('Fe', 55.845, 'Fe_given.upf', 0.4)]
    assert sentences == ['pseudos.Cu = Cu.upf, read from a.pwi',  # the file as in the settings
                         'masses.Cu = 63.546, read from a.pwi',
                         'masses.Fe = 55.845, read from a.pwi']
    assert not settings.missing_values()


def test_nothing_is_read_when_every_value_is_given(settings):
    before = values(settings)
    assert resolve_species(settings) == []     # a.pwi and b.pwi do not exist
    assert values(settings) == before


def test_species_in_no_file(tmp_path, settings):
    write_pwi(tmp_path / 'a.pwi', [('Fe', 55.845, 'Fe.upf')])
    write_pwi(tmp_path / 'b.pwi', [('Fe', 55.845, 'Fe.upf')])
    settings.atomic_species = [Species('Zn', None, AUTO)]
    with pytest.raises(StructureError, match="pseudos.Zn: .* none of them has the species 'Zn': "
                                             'a.pwi, b.pwi$'):
        resolve_species(settings)


def test_mass_of_a_species_in_no_file_is_the_standard_one(tmp_path, settings):
    write_pwi(tmp_path / 'a.pwi', [('Fe', 55.0, 'Fe.upf')])
    write_pwi(tmp_path / 'b.pwi', [('Fe', 55.0, 'Fe.upf')])
    settings.atomic_species = [Species('Fe', None, 'Fe.upf'), Species('Fe1', None, 'Fe.upf'),
                               Species('H_top', None, 'H.upf')]
    assert resolve_species(settings)[1:] == ['masses.Fe1 = 55.845, the standard atomic weight',
                                             'masses.H_top = 1.008, the standard atomic weight']
    assert [s.mass for s in settings.atomic_species] == [55.0, 55.845, 1.008]


def test_files_that_disagree_on_a_species(tmp_path, settings):
    write_pwi(tmp_path / 'a.pwi', [('Cu', 63.546, 'Cu.upf')])
    write_pwi(tmp_path / 'b.pwi', [('Cu', 63.546, 'Cu_other.upf')])
    settings.atomic_species = [Species('Cu', None, AUTO)]
    with pytest.raises(StructureError) as error:
        resolve_species(settings)
    message = str(error.value)
    assert 'pseudos.Cu: the files give different values, write the one to use' in message
    assert message.endswith(': Cu.upf in a.pwi, Cu_other.upf in b.pwi')
    # The mass is the same in both files: asking only for it works.
    settings.atomic_species = [Species('Cu', None, 'Cu.upf')]
    resolve_species(settings)
    assert values(settings) == [('Cu', 63.546, 'Cu.upf', None)]


def test_file_that_is_not_an_input_or_an_output_of_pw_x(tmp_path, settings):
    write_pwi(tmp_path / 'a.pwi', [('Cu', 63.546, 'Cu.upf')])
    write_structure(Structure(Lattice.cubic(3.0), ['Cu'], [[0, 0, 0]]), tmp_path / 'b.extxyz')
    settings.interface.slabs[1].file = 'b.extxyz'
    settings.atomic_species = [Species('Cu', None, AUTO)]
    resolve_species(settings)  # the other file gives it
    assert values(settings) == [('Cu', 63.546, 'Cu.upf', None)]
    settings.interface.slabs[0].file = 'b.extxyz'
    settings.atomic_species = [Species('Cu', None, AUTO)]
    with pytest.raises(StructureError, match='pseudos.Cu: .* inputs or outputs of pw.x, and none'):
        resolve_species(settings)


def test_unresolved_species_are_placeholders(settings):
    settings.atomic_species = [Species('Cu', 63.546, 'Cu.upf'), Species('Fe', 55.845, AUTO)]
    assert settings.missing_values() == ['pseudos.Fe']
    with pytest.raises(SettingsError, match='fill in before generating an input'):
        settings.require_complete()


def write_example(tmp_path, *changes):
    """A copy of the relax example, with its structure and ``changes`` ``(old, new)`` of its text."""
    (tmp_path / 'example_relax.pwi').write_text((DATA / 'example_relax.pwi').read_text())
    text = (DATA / 'example_relax.yaml').read_text()
    for old, new in changes:
        assert old in text
        text = text.replace(old, new)
    path = tmp_path / 'example_relax.yaml'
    path.write_text(text)
    return path


def test_loaded_settings_have_the_species_of_the_structure_file(tmp_path, caplog):
    path = write_example(tmp_path, ('masses: {C: 12.011}\n', ''),
                         ('C: C.pbe-n-kjpaw_psl.1.0.0.UPF', 'C: auto'))
    with caplog.at_level(logging.INFO, logger='xinterface'):
        loaded = load_settings(path)
    reference = load_settings(DATA / 'example_relax.yaml')
    assert loaded.atomic_species == reference.atomic_species
    assert [sentence.split(',')[0] for sentence in loaded.files_read] == [
        'pseudos.C = C.pbe-n-kjpaw_psl.1.0.0.UPF', 'masses.C = 12.011']
    assert 'masses.C = 12.011, read from ' in caplog.text


def test_a_file_is_read_once_while_it_does_not_change(tmp_path, settings, monkeypatch):
    """The orchestrator loads the settings again for every step at every pass."""
    from xinterface.core.structures import inputs

    write_pwi(tmp_path / 'a.pwi', [('Cu', 63.546, 'Cu.upf')])
    write_pwi(tmp_path / 'b.pwi', [('Cu', 63.546, 'Cu.upf')])
    reads, real = [], inputs.read_structure

    def counted(path, *args):
        reads.append(path)
        return real(path, *args)

    monkeypatch.setattr(inputs, 'read_structure', counted)
    for _ in range(3):
        settings.atomic_species = [Species('Cu', None, AUTO)]
        resolve_species(settings)
    assert reads == [tmp_path / 'a.pwi', tmp_path / 'b.pwi']
    write_pwi(tmp_path / 'b.pwi', [('Cu', 63.546, 'Cu.upf'), ('Fe', 55.845, 'Fe.upf')])
    settings.atomic_species = [Species('Fe', None, AUTO)]
    resolve_species(settings)
    assert reads[2:] == [tmp_path / 'b.pwi']  # changed: read again
    assert values(settings) == [('Fe', 55.845, 'Fe.upf', None)]


def test_the_species_read_are_logged_once(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr('xinterface.core.settings.loader._LOGGED', set())
    path = write_example(tmp_path, ('masses: {C: 12.011}\n', ''))
    with caplog.at_level(logging.INFO, logger='xinterface'):
        for _ in range(3):
            assert load_settings(path).files_read
    assert caplog.text.count('masses.C = 12.011, read from ') == 1


def test_loaded_settings_with_a_species_in_no_file(tmp_path):
    path = write_example(tmp_path, ('pseudos: {C: C.pbe-n-kjpaw_psl.1.0.0.UPF}', 'pseudos: {O: auto}'),
                         ('masses: {C: 12.011}\n', ''), ('starting_magnetization: {C: 0.5}\n', ''))
    with pytest.raises(SettingsError, match="example_relax.yaml: pseudos.O: .* the species 'O'"):
        load_settings(path)
