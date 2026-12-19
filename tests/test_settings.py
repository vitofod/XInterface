# Author: Vito Foderà
# Created: 2026-10-23

"""Tests of the settings (``xinterface.core.settings``).

The examples load, the pw.x keys pass as given, the values taken from other
files are read, and every validation error is reported with the path of the
field. The reading of YAML itself is in ``test_yaml_file.py``.
"""

import copy
import dataclasses
import re
from pathlib import Path

import pytest

from xinterface.core.settings import (Settings, SettingsError, load_settings,
                                      settings_from_dict, validate)
from xinterface.core.settings.schema import (CHARGE_OPERATIONS, CHARGE_SITES, ENGINES,
                                             INTER_PARAMS_DEFAULTS, INTERFACE_STEPS,
                                             PPES_SHIFTS, SHEAR_DELTA, SHEAR_MEP, SHEAR_SEED,
                                             WALLTIME_STEPS, AdhesionParams, ChargeParams,
                                             GenerationParams, InterParams, KPoints, MlipParams,
                                             PesScfParams, PpesParams, ShearMepParams,
                                             ShearParams, Species, key_name)
from xinterface.core.settings.yaml_file import read_yaml
from xinterface.engines.mlip.registry import ModelType, register_model_type
from xinterface.execution.orchestrator import INTERFACE_GRAPH
from xinterface.vendored.highput.utils.tasktools import read_default_params
from xinterface.vendored.physics.tribology.mep import MEP

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / 'examples'
# Defaults of the interface matching, read by the vendored read_default_params.
MATCHING_DEFAULTS = ROOT / 'xinterface' / 'vendored' / 'highput' / 'firetasks' / 'defaults.json'

DELETE = object()

# A valid section mlip: the file of the model does not exist here, and the settings do not look for it.
MLIP_PATH = '/models/mace-omat-0-medium.model'
MLIP = {'type': 'MACE', 'path': MLIP_PATH}


WORKFLOW = read_yaml(EXAMPLES / 'interface.yaml')
SINGLE = read_yaml(EXAMPLES / 'single_input.yaml')


def edited(base, edits):
    """Copy of ``base`` with ``{'a.b[0].c': value}`` applied (DELETE removes the key).

    Path parts in double quotes are taken whole, e.g. 'qe.system."london_c6(1)"'.
    """
    data = copy.deepcopy(base)
    for path, value in edits.items():
        keys = [part.strip('"') for part in re.findall(r'"[^"]*"|[^.\[\]]+', path)]
        keys = [int(k) if k.isdigit() else k for k in keys]
        node = data
        for key in keys[:-1]:
            node = node.setdefault(key, {}) if isinstance(node, dict) else node[key]
        if value is DELETE:
            del node[keys[-1]]
        else:
            node[keys[-1]] = value
    return data


# --- examples -------------------------------------------------------------------

def test_interface_example_complete():
    settings = load_settings(EXAMPLES / 'interface.yaml')
    settings.require_complete()
    assert settings.source == EXAMPLES / 'interface.yaml' and settings.files_read == []
    assert [slab.id for slab in settings.interface.slabs] == ['Cu111', 'Al111']
    assert settings.qe.system['ecutwfc'] == 50.0
    assert settings.qe.control['tprnfor'] is True
    assert settings.atomic_species == [Species('Cu', 63.546, 'Cu.UPF', 0.5),
                                       Species('Al', 26.982, 'Al.UPF', 0.5)]
    assert settings.kpoints == KPoints('kdens', kdens=7.5)
    assert settings.engine == 'qe'


def test_single_input_template_placeholders():
    settings = load_settings(EXAMPLES / 'single_input.yaml')
    assert settings.missing_values() == ['structure.file', 'pseudos.Fe', 'qe.system.ecutwfc',
                                         'qe.system.ecutrho']
    with pytest.raises(SettingsError, match='fill in before generating an input: structure.file, '):
        settings.require_complete()


@pytest.mark.parametrize('name', ['ni_ni', 'fe3c_ni'])
def test_run_examples_follow_the_schema(name):
    """The two example runs, without reading their slabs: those of fe3c_ni are not distributed."""
    settings = settings_from_dict(read_yaml(EXAMPLES / name / 'config.yaml'))
    assert settings.interface.steps and settings.cluster.analysis is not None
    assert settings.cluster.missing_walltimes(settings.interface.steps) == []
    assert settings.inactive_sections() == []


def test_placeholders_in_namelists():
    data = edited(WORKFLOW, {'pseudo_dir': '', 'qe.system.ECUTRHO': 0, 'cluster.analysis': ''})
    assert settings_from_dict(data).missing_values() == ['pseudo_dir', 'cluster.analysis',
                                                         'qe.system.ECUTRHO']


def write_settings(tmp_path, *changes, name='config.yaml'):
    """The example of the workflow in a file, with ``changes`` ``(old, new)`` of its text."""
    text = (EXAMPLES / 'interface.yaml').read_text(encoding='utf-8')
    for old, new in changes:
        assert old in text
        text = text.replace(old, new, 1)
    path = tmp_path / name
    path.write_text(text, encoding='utf-8')
    return path


def test_file_that_is_not_yaml(tmp_path):
    path = write_settings(tmp_path, ('  engine: qe', '  engine: [qe'))
    with pytest.raises(SettingsError, match=r'config.yaml: invalid YAML: line \d+, column \d+: '):
        load_settings(path)


def test_missing_file(tmp_path):
    with pytest.raises(SettingsError, match='cannot read the settings'):
        load_settings(tmp_path / 'missing.yaml')


def test_settings_in_toml_are_named(tmp_path):
    with pytest.raises(SettingsError, match='config.toml: the settings are now a YAML file, '
                                            'config.yaml for a run: docs/configuration.md'):
        load_settings(tmp_path / 'config.toml')


def test_error_names_the_file(tmp_path):
    path = write_settings(tmp_path, ('scheduler: slurm', 'scheduler: slurmx'), name='bad.yaml')
    with pytest.raises(SettingsError, match=r"bad.yaml: cluster.scheduler: 'slurmx' is not allowed"):
        load_settings(path)


def test_integers_accepted_for_reals_of_the_schema():
    settings = settings_from_dict(edited(WORKFLOW, {'masses.Cu': 63}))
    assert isinstance(settings.atomic_species[0].mass, float)


# --- pseudo_dir, the species and the bulk moduli ------------------------------------------

@pytest.mark.parametrize('given, expected', [
    ('/abs/pseudo', '/abs/pseudo'), ('pseudo', '{folder}/pseudo'), ('../pseudo', '{parent}/pseudo'),
    ('~/pseudo', '/home/user/pseudo'), ('$WORK/pseudo', '/work/pseudo'),
    ('${WORK}/pseudo', '/work/pseudo'), ('$OTHER/pseudo', '$OTHER/pseudo'),
])
def test_pseudo_dir(tmp_path, monkeypatch, given, expected):
    monkeypatch.setenv('HOME', '/home/user')
    monkeypatch.setenv('WORK', '/work')
    monkeypatch.delenv('OTHER', raising=False)
    path = write_settings(tmp_path, ('pseudo_dir: /path/to/pseudo', f'pseudo_dir: {given}'))
    assert load_settings(path).pseudo_dir == expected.format(folder=tmp_path, parent=tmp_path.parent)


def test_species_in_the_order_of_pseudos():
    data = edited(WORKFLOW, {'pseudos': {'Al': 'Al.UPF', 'Cu': 'Cu.UPF'}, 'masses': {'Cu': 63.5},
                             'starting_magnetization': {'Cu': 0.1}})
    assert settings_from_dict(data).atomic_species == [Species('Al', None, 'Al.UPF', None),
                                                       Species('Cu', 63.5, 'Cu.UPF', 0.1)]


XBULK_RESULTS = """\
== Equilibrium (Birch-Murnaghan fit) ==
V0  = 10.9012 A^3
B0  = {b0} +- 0.42 GPa
B0' = 4.91 +- 0.03
"""


def test_bulk_modulus_from_the_results_of_xbulk(tmp_path):
    (tmp_path / 'bulk').mkdir()
    (tmp_path / 'bulk' / 'Cu_results.txt').write_text(XBULK_RESULTS.format(b0='138.75'))
    path = write_settings(tmp_path, ('bulk_modulus: 140.0', 'bulk_modulus: bulk/Cu_results.txt'))
    settings = load_settings(path)
    assert [slab.bulk_modulus for slab in settings.interface.slabs] == [138.75, 76.0]
    assert settings.files_read == ['interface.slabs[0].bulk_modulus = 138.75 GPa, read from '
                                   'bulk/Cu_results.txt']


def test_bulk_modulus_that_cannot_be_read(tmp_path):
    path = write_settings(tmp_path, ('bulk_modulus: 76.0', 'bulk_modulus: Al_results.txt'))
    with pytest.raises(SettingsError, match=r"interface.slabs\[1\].bulk_modulus: 'Al_results.txt' "
                                            'is neither a number in GPa nor the results file'):
        load_settings(path)
    (tmp_path / 'Al_results.txt').write_text('the fit did not converge\n')
    with pytest.raises(SettingsError, match=r'slabs\[1\].bulk_modulus: .*Al_results.txt has no line '
                                            '"B0 = ... GPa"'):
        load_settings(path)
    # Without set_bm the bulk moduli are not used, nor read.
    (tmp_path / 'Al_results.txt').unlink()
    path = write_settings(tmp_path, ('bulk_modulus: 76.0', 'bulk_modulus: Al_results.txt'),
                          ('set_bm: true', 'set_bm: false'))
    assert load_settings(path).files_read == []


def test_settings_from_dict_returns_settings():
    assert isinstance(settings_from_dict(copy.deepcopy(SINGLE)), Settings)


def test_generation_defaults_with_structure_only():
    single = settings_from_dict(edited(SINGLE, {'generation': DELETE}))
    assert single.generation == GenerationParams()
    assert single.generation.file_prefix == 'input.pwi' and single.generation.overwrite is False
    assert settings_from_dict(copy.deepcopy(WORKFLOW)).generation is None


def test_validate_after_changes():
    settings = settings_from_dict(copy.deepcopy(WORKFLOW))
    settings.interface.slabs.pop()
    with pytest.raises(SettingsError, match='give two slabs'):
        validate(settings)


# --- pw.x keys pass as given -----------------------------------------------------

def test_namelists_written_as_given():
    # Grimme-D2 with only vdw_corr works as in pw.x, which uses its defaults;
    # the per-species parameters are written as in a pwi, indexed by species.
    data = edited(WORKFLOW, {'qe.system.vdw_corr': 'grimme-d2',
                             'qe.system."london_c6(1)"': 159.927,
                             'qe.system."london_rvdw(1)"': 3.014,
                             'qe.electrons.mixing_ndim': 12})
    qe = settings_from_dict(data).qe
    assert qe.system['vdw_corr'] == 'grimme-d2'
    assert (qe.system['london_c6(1)'], qe.system['london_rvdw(1)']) == (159.927, 3.014)
    assert 'london_s6' not in qe.system and 'london_rcut' not in qe.system
    assert qe.electrons['mixing_ndim'] == 12


def test_namelist_values_keep_their_type():
    settings = settings_from_dict(edited(WORKFLOW, {'qe.system.ecutwfc': 50}))
    assert settings.qe.system['ecutwfc'] == 50 and isinstance(settings.qe.system['ecutwfc'], int)


def test_namelist_get_ignores_case():
    settings = settings_from_dict(edited(SINGLE, {'qe.control.calculation': DELETE,
                                                  'qe.control.Calculation': 'scf'}))
    assert settings.qe.get('CONTROL', 'calculation') == 'scf'
    assert key_name(' London_C6(2) ') == 'london_c6'


# Values that pw.x, the interface matching or the user judge: the settings take them as given.
ACCEPTED = [
    ('d2-only', W := WORKFLOW, {'qe.system.vdw_corr': 'grimme-d2'}),
    ('d2-keys-ignored', W, {'qe.system.london_s6': 0.75, 'qe.system.dftd3_version': 4}),
    ('d3-threebody-v2', W, {'qe.system.vdw_corr': 'grimme-d3', 'qe.system.dftd3_version': 2,
                            'qe.system.dftd3_threebody': True}),
    ('vdw-alias', W, {'qe.system.vdw_corr': 'DFT-D'}),
    ('c6-negative', W, {'qe.system."london_c6(2)"': -1.0}),
    # Changed by the relaunches: checked, but only what makes no sense is refused.
    ('nstep-large', W, {'qe.control.nstep': 500}),
    ('nstep-1', W, {'qe.control.nstep': 1}),
    ('mixing-beta-1', W, {'qe.electrons.mixing_beta': 1}),
    ('mixing-beta-small', W, {'qe.electrons.mixing_beta': 0.01}),
    ('smearing', W, {'qe.system.smearing': 'cold'}),
    ('occupations', W, {'qe.system.occupations': 'fixed'}),
    ('no-ecut', W, {'qe.system': {}}),
    ('no-namelists', W, {'qe': {'version': '7.2'}}),
    # The settings of XBulk may give it: accepted, and not used.
    ('namelist-cell', W, {'qe.cell': {'cell_dynamics': 'bfgs'}}),
    ('typo-in-pw-key', W, {'qe.system.ecutwf': 50.0}),
    # Hubbard is not implemented, but its keys go to pw.x like the others.
    ('hubbard-keys', W, {'qe.system.lda_plus_u': True, 'qe.system."Hubbard_U(1)"': 4.2,
                         'qe.system."Hubbard_alpha(1)"': 0.1}),
    ('alternatives-to-ibrav', W, {'qe.system.space_group': 225,
                                  'qe.system."starting_ns_eigenvalue(1,1,1)"': 0.0}),
    ('nspin1-magnetization', W, {'qe.system.nspin': 1}),
    ('no-magnetization', W, {'starting_magnetization': DELETE}),
    ('magnetization-range', W, {'starting_magnetization.Cu': 3.0}),
    ('no-masses', W, {'masses': DELETE}),
    ('mass-0', W, {'masses.Cu': 0.0}),
    ('label', W, {'pseudos.Xx12': 'Xx.UPF'}),
    ('no-pseudo-dir', W, {'pseudo_dir': DELETE}),
    ('grid-values', W, {'kpoints': '0 8 1 2 0 0'}),
    ('kdens-0', W, {'kpoints.kdens': 0.0}),
    ('kpoints-of-the-slabs', W, {'interface.slabs[0].kpoints': '8 8 1',
                                 'interface.slabs[1].kpoints': 'gamma'}),
    ('vectors-with-file', S := SINGLE, {'structure.cell.vectors': [[1, 0, 0], [0, 1, 0], [1, 1, 0]]}),
    ('frame', S, {'structure.frame': -1}),
    ('if-pos-values', S, {'structure.constraints.default_if_pos': [2, 1, 1]}),
    ('override-repeated', S, {'structure.constraints.overrides': [{'atoms': [2, 2], 'if_pos': [0, 0, 0]}]}),
    ('generation-in-workflow', W, {'generation': {}}),
    ('wfcdir-inside', W, {'qe.control.wfcdir': 'WFC/node'}),
    ('bulk-modulus-unused', W, {'interface.set_bm': False}),
    ('weights-with-set-bm', W, {'interface.inter_params.strain_weight_1': 1.0}),
    ('inter-params-values', W, {'interface.inter_params.max_area': 0.0,
                                'interface.inter_params.max_angle_tol': -1.0}),
    ('bulk-modulus-0', W, {'interface.slabs[0].bulk_modulus': 0.0}),
    ('slab-ids', W, {'interface.slabs[0].id': 'Fe-bcc.110', 'interface.slabs[1].id': 'mp-13'}),
    ('miller-zero', W, {'interface.slabs[1].miller': [0, 0, 0]}),
    ('formula-and-name', W, {'interface.slabs[0].formula': 'Cu', 'interface.slabs[0].name': 'a',
                             'interface.slabs[1].formula': 'Al', 'interface.slabs[1].name': 'b'}),
    ('match-only-without-qe', W, {'qe': DELETE, 'interface.steps': ['match', 'shear']}),
    ('single-without-qe', S, {'qe': DELETE}),
    ('single-without-version', S, {'qe.version': DELETE}),
    # mlip: the model file is not looked at, and the keys that depend on the backend
    # (default_dtype with ASE) are checked when a step chooses it.
    ('mlip', W, {'mlip': MLIP}),
    ('mlip-dp', W, {'mlip': {'type': 'DP', 'path': '/models/dp.pb'}}),
    ('mlip-mace-mp', W, {'mlip': {'type': 'MACE_MP', 'path': MLIP_PATH}}),
    ('mlip-without-default-dtype', W, {'mlip': {**MLIP, 'kwargs': {'head': 'Omat24'}}}),
    ('mlip-with-structure', S, {'mlip': MLIP}),
    ('mlip-version-minor', W, {'mlip': {**MLIP, 'version': '0.3'}}),
    ('mlip-version-patch', W, {'mlip': {**MLIP, 'version': '3.1.0'}}),
    ('mlip-fmax-integer', W, {'mlip': {**MLIP, 'fmax': 1}}),
    ('mlip-fmax-large', W, {'mlip': {**MLIP, 'fmax': 50.0}}),
    ('mlip-maxsteps-large', W, {'mlip': {**MLIP, 'maxsteps': 100000}}),
    ('mlip-path-with-spaces', W, {'mlip': {**MLIP, 'path': '/my models/mace model.pt'}}),
]


@pytest.mark.parametrize('base, edits', [case[1:] for case in ACCEPTED], ids=[case[0] for case in ACCEPTED])
def test_accepted_as_given(base, edits):
    assert isinstance(settings_from_dict(edited(base, edits)), Settings)


@pytest.mark.parametrize('edits, notes', [
    ({}, []),
    ({'qe.control.nstep': 250, 'qe.electrons.mixing_beta': 0.1}, []),
    ({'kpoints': '4 4 1'}, []),
    ({'kpoints': '4 4 2 1 1 0'}, [
        'kpoints = 4 4 2: 2 divisions along z, where the cell of an interface has vacuum; 1 is '
        'enough (the kpoints of XBulk and XSurf are those of the bulk)']),
    ({'qe.control.nstep': 251}, [
        'qe.control.nstep = 251 is above 250: the recommended value is 150; the '
        'relaunches never lower it']),
    ({'qe.electrons.mixing_beta': 0.05}, [
        'qe.electrons.mixing_beta = 0.05 is below 0.1: the recommended value is 0.4; the '
        'relaunches never raise it']),
])
def test_advice_on_the_values(edits, notes, caplog):
    caplog.set_level('WARNING')
    settings_from_dict(edited(WORKFLOW, edits))
    assert [record.getMessage() for record in caplog.records] == notes


@pytest.mark.parametrize('version, warned', [
    ('7.1', False), ('7.2', False), ('7.3', False), ('7.1.2', False), ('7.3.1', False),
    ('7.0', True), ('7.4', True), ('8.0', True), ('8.1.2', True), ('6.8', True),
])
def test_qe_versions_accepted_with_a_warning_outside_those_supported(version, warned, caplog):
    caplog.set_level('WARNING')
    settings = settings_from_dict(edited(WORKFLOW, {'qe.version': version}))
    assert settings.qe.version == version
    notes = [record.getMessage() for record in caplog.records]
    assert notes == ([f"qe.version = '{version}': the workflow is built to work with QE 7.1.x, "
                      f'7.2.x, 7.3.x; with version {version} the results are not guaranteed and '
                      'may hold errors: check them'] if warned else [])


def test_mlip_is_optional():
    assert settings_from_dict(WORKFLOW).mlip is None
    assert settings_from_dict(SINGLE).mlip is None


def test_mlip_defaults():
    settings = settings_from_dict(edited(WORKFLOW, {'mlip': MLIP}))
    assert settings.mlip == MlipParams(type='MACE', path=MLIP_PATH)
    assert settings.mlip.kwargs == {}
    assert settings.mlip.version is None
    assert (settings.mlip.fmax, settings.mlip.maxsteps) == (0.01, 500)


def test_mlip_integer_fmax_is_a_float():
    settings = settings_from_dict(edited(WORKFLOW, {'mlip': {**MLIP, 'fmax': 1}}))
    assert settings.mlip.fmax == 1.0 and isinstance(settings.mlip.fmax, float)


def test_mlip_kwargs_are_kept_as_written():
    kwargs = {'default_dtype': 'float64', 'enable_cueq': True, 'cutoff': 5, 'scale': 0.5,
              'head': 'Omat24'}
    settings = settings_from_dict(edited(WORKFLOW, {'mlip': {**MLIP, 'kwargs': kwargs}}))
    assert settings.mlip.kwargs == kwargs
    assert list(settings.mlip.kwargs) == list(kwargs)
    assert [type(value) for value in settings.mlip.kwargs.values()] == [str, bool, int, float, str]


def test_mlip_from_a_file(tmp_path):
    path = write_settings(tmp_path, ('\ncluster:\n', '''
mlip:
  type: MACE_MP
  path: /models/mace-omat-0-medium.model
  version: 0.3.14
  fmax: 2e-2
  maxsteps: 300
  kwargs: {default_dtype: float64, head: Omat24, enable_cueq: true}
cluster:
'''))
    assert load_settings(path).mlip == MlipParams(
        type='MACE_MP', path='/models/mace-omat-0-medium.model', version='0.3.14', fmax=0.02,
        maxsteps=300, kwargs={'default_dtype': 'float64', 'head': 'Omat24', 'enable_cueq': True})


def test_mlip_type_registered_later_is_valid(mlip_types_restored):
    data = edited(WORKFLOW, {'mlip': {**MLIP, 'type': 'GRACE'}})
    with pytest.raises(SettingsError, match='mlip.type'):
        settings_from_dict(data)
    register_model_type(ModelType('GRACE', 'grace-tensorpotential', 'tensorpotential.calculator:TPCalculator',
                                  path_argument='model'))
    assert settings_from_dict(data).mlip.type == 'GRACE'


def test_mlip_section_with_qe_engine():
    # With qe the section is checked but not used: the calculations run pw.x.
    assert ENGINES == ('qe', 'mlip-torchsim')
    settings = settings_from_dict(edited(WORKFLOW, {'mlip': MLIP}))
    assert settings.engine == 'qe'
    assert settings.inactive_sections() == ['mlip']


GRID = KPoints('automatic', [6, 6, 1], [0, 0, 0])


@pytest.mark.parametrize('given, expected', [
    ({'kdens': 3}, KPoints('kdens', kdens=3.0)),
    ({'kdens': 4.0, 'gamma_for_unshifted_1x1x1': False},
     KPoints('kdens', kdens=4.0, gamma_for_unshifted_1x1x1=False)),
    ('6 6 1 0 0 0', GRID), ('6 6 1', GRID), ([6, 6, 1], GRID), ([6, 6, 1, 0, 0, 0], GRID),
    ({'grid': '6 6 1'}, GRID),
    ('4 4 1 1 1 0', KPoints('automatic', [4, 4, 1], [1, 1, 0])),
    ({'grid': [1, 1, 1], 'gamma_for_unshifted_1x1x1': False},
     KPoints('automatic', [1, 1, 1], [0, 0, 0], gamma_for_unshifted_1x1x1=False)),
    ('gamma', KPoints('gamma')), ('auto', KPoints('auto')),
])
def test_forms_of_kpoints(given, expected):
    data = edited(WORKFLOW, {'kpoints': given})
    assert settings_from_dict(data).kpoints == expected
    assert data['kpoints'] == given  # the data are not changed


def test_strain_weights_without_bulk_moduli():
    data = edited(WORKFLOW, {
        'interface.set_bm': False,
        'interface.slabs[0].bulk_modulus': DELETE, 'interface.slabs[1].bulk_modulus': DELETE,
        'interface.inter_params.strain_weight_1': 1, 'interface.inter_params.strain_weight_2': 2})
    params = settings_from_dict(data).interface.inter_params.given()
    assert (params['strain_weight_1'], params['strain_weight_2']) == (1.0, 2.0)


def test_max_seconds_margin_default():
    settings = settings_from_dict(edited(WORKFLOW, {'cluster.max_seconds_margin': DELETE}))
    assert settings.cluster.max_seconds_margin == 600


def test_walltime_of_each_step():
    cluster = settings_from_dict(edited(WORKFLOW, {
        'cluster.steps.pes.walltime': '48:00:00', 'cluster.steps.shear': DELETE})).cluster
    assert cluster.walltime_of('pes') == 48 * 3600
    assert cluster.walltime_of('plotpes') == 1800
    assert cluster.walltime_given('shear') is None
    assert cluster.walltime_of('shear') == 24 * 3600  # DEFAULT_WALLTIME


@pytest.mark.parametrize('walltime, cap, hours', [
    ('04:00:00', None, [4, 8, 16, 24]),
    ('04:00:00', '10:00:00', [4, 8, 10, 10]),
    ('30:00:00', '24:00:00', [30, 30, 30, 30]),
])
def test_walltimes_of_consecutive_time_limit_relaunches(walltime, cap, hours):
    edits = {'cluster.steps.pes.walltime': walltime}
    if cap is not None:
        edits['cluster.max_walltime'] = cap
    cluster = settings_from_dict(edited(WORKFLOW, edits)).cluster
    assert [cluster.relaunch_walltime('pes', n) for n in range(4)] == [h * 3600 for h in hours]


def test_walltime_missing_only_for_the_steps_that_submit_jobs():
    walltimes = {f'cluster.steps.{step}': DELETE for step in WALLTIME_STEPS}
    cluster = settings_from_dict(edited(WORKFLOW, walltimes)).cluster
    assert cluster.missing_walltimes(['match', 'pes', 'charge', 'plotpes']) == \
        ['pes', 'charge', 'match', 'plotpes']
    assert settings_from_dict(WORKFLOW).cluster.missing_walltimes(INTERFACE_STEPS) == []
    # The walltime of a step not run has no effect.
    assert settings_from_dict(edited(WORKFLOW, walltimes | {
        'cluster.steps.charge': {'walltime': '01:00:00'}})).cluster.missing_walltimes(['pes']) == \
        ['pes']


def test_the_margin_is_checked_against_the_steps_run_only():
    # A walltime below the margin for a step that the run does not ask for has no effect.
    steps = {'interface.steps': ['match', 'pes']}
    settings = settings_from_dict(edited(WORKFLOW, steps | {'cluster.steps.ppes.walltime': '00:05:00'}))
    assert settings.cluster.walltime_of('ppes') == 300
    # For a step that the run asks for, it is an error, as before.
    with pytest.raises(SettingsError) as error:
        settings_from_dict(edited(WORKFLOW, steps | {'cluster.steps.pes.walltime': '00:05:00'}))
    assert error.value.path == 'cluster.max_seconds_margin'
    assert 'must be < the walltime of pes (300 s), got 600' in error.value.message


def test_groups_of_each_step():
    cluster = settings_from_dict(edited(WORKFLOW, {
        'cluster.groups': 10, 'cluster.steps.pes.groups': 6,
        'cluster.steps.charge.groups': 1})).cluster
    assert [cluster.groups_of(step) for step in ('pes', 'ppes', 'charge', 'shear')] == \
        [6, 10, 1, 10]
    # --groups holds for every step; an answer in a terminal only replaces cluster.groups.
    given = cluster.with_groups(3, override=True)
    assert [given.groups_of(step) for step in ('pes', 'ppes', 'charge')] == [3, 3, 3]
    answer = cluster.with_groups(3, override=False)
    assert [answer.groups_of(step) for step in ('pes', 'ppes', 'charge')] == [6, 3, 1]
    assert cluster.groups_of('pes') == 6  # the settings are not changed
    unset = settings_from_dict(edited(WORKFLOW, {'cluster.groups': DELETE})).cluster
    assert unset.groups_of('ppes') is None


def test_job_report_wait_default():
    settings = settings_from_dict(edited(WORKFLOW, {'cluster.job_report_wait': DELETE}))
    assert settings.cluster.job_report_wait == 3600


def test_pp_command_is_optional():
    assert settings_from_dict(WORKFLOW).cluster.pp_command is None
    settings = settings_from_dict(edited(WORKFLOW, {'cluster.pp_command': 'srun pp.x'}))
    assert settings.cluster.pp_command == 'srun pp.x'


def test_jobscript_of_the_analyses_is_optional():
    cluster = settings_from_dict(WORKFLOW).cluster
    assert set(cluster.jobscripts()) == {'cluster.calculations', 'cluster.analysis'}
    cluster = settings_from_dict(edited(WORKFLOW, {'cluster.analysis': DELETE})).cluster
    assert cluster.analysis is None and list(cluster.jobscripts()) == ['cluster.calculations']


# --- steps and groups ---------------------------------------------------------------

def test_interface_steps_required():
    with pytest.raises(SettingsError, match=r'interface\.steps'):
        settings_from_dict(edited(WORKFLOW, {'interface.steps': DELETE}))


def test_interface_steps_kept_in_the_given_order():
    settings = settings_from_dict(edited(WORKFLOW, {'interface.steps': ['adhesion', 'match']}))
    assert settings.interface.steps == ['adhesion', 'match']


@pytest.mark.parametrize('steps, message', [
    (['match', 'shearstr'],
     "interface.steps.*'shearstr'.*"
     "match, pes, pes_scf, plotpes, plotpes_scf, shear, adhesion, ppes, charge"),
    (['pes', 'pes'], r'interface\.steps.*repeated.*pes'),
    ([], r'interface\.steps.*at least one'),
])
def test_interface_steps_errors(steps, message):
    with pytest.raises(SettingsError, match=message):
        settings_from_dict(edited(WORKFLOW, {'interface.steps': steps}))


def test_interface_steps_match_the_graph():
    assert INTERFACE_STEPS == tuple(INTERFACE_GRAPH)


@pytest.mark.parametrize('steps', [['match', 'pes'], ['match', 'pes_scf'],
                                   ['match', 'pes', 'pes_scf']])
def test_relaxed_and_static_pes_are_two_steps(steps):
    # Requested one, the other or both; no key chooses between them.
    assert settings_from_dict(edited(WORKFLOW, {'interface.steps': steps})).interface.steps == steps


def test_static_pes_on_complete_slabs_by_default():
    assert settings_from_dict(WORKFLOW).interface.pes_scf == PesScfParams(short=False, layers=None)
    settings = settings_from_dict(edited(WORKFLOW, {'interface.pes_scf': DELETE}))
    assert settings.interface.pes_scf == PesScfParams(short=False, layers=None)


def test_static_pes_on_reduced_slabs():
    settings = settings_from_dict(edited(WORKFLOW, {'interface.pes_scf.short': True}))
    assert settings.interface.pes_scf == PesScfParams(short=True, layers=None)
    settings = settings_from_dict(edited(WORKFLOW, {'interface.pes_scf.short': True,
                                                    'interface.pes_scf.layers': [4, 2]}))
    assert settings.interface.pes_scf == PesScfParams(short=True, layers=[4, 2])


def test_adhesion_from_the_relaxed_pes_by_default():
    # The defaults of the original workflow: the relaxed surface, complete slabs.
    default = AdhesionParams(pes='pes', type='regular')
    assert settings_from_dict(WORKFLOW).interface.adhesion == default
    settings = settings_from_dict(edited(WORKFLOW, {'interface.adhesion': DELETE}))
    assert settings.interface.adhesion == default


@pytest.mark.parametrize('edits, expected', [
    ({'interface.adhesion.pes': 'pes_scf'}, AdhesionParams(pes='pes_scf', type='regular')),
    ({'interface.adhesion.pes': 'pes_scf', 'interface.adhesion.type': 'short',
      'interface.pes_scf.short': True}, AdhesionParams(pes='pes_scf', type='short')),
    ({'interface.adhesion.pes': 'pes', 'interface.adhesion.type': 'regular'},
     AdhesionParams(pes='pes', type='regular')),
])
def test_adhesion_combinations_allowed(edits, expected):
    assert settings_from_dict(edited(WORKFLOW, edits)).interface.adhesion == expected


def test_options_of_the_submission_and_most_jobs():
    cluster = settings_from_dict(edited(WORKFLOW, {
        'cluster.max_jobs': 4,
        'cluster.steps.pes': {'walltime': '12:00:00', 'submit_options': ['--qos=dbg', '--mem=0']},
        'cluster.steps.shear': {'submit_options': ['--qos=dbg']}})).cluster
    assert cluster.max_jobs == 4
    assert cluster.options_of('pes') == ['--qos=dbg', '--mem=0']
    assert cluster.options_of('shear') == ['--qos=dbg'] and cluster.options_of('match') == []
    # Not given: no option, no limit.
    default = settings_from_dict(WORKFLOW).cluster
    assert default.max_jobs is None and default.options_of('pes') == []


def test_ppes_defaults_are_the_command_line_of_the_original_workflow():
    # The minimum site, the 15 shifts of the command line with the 2.5 they skip (DEV-48)
    # and no fit.
    default = PpesParams(site='min_site', shifts=list(PPES_SHIFTS), fit='none')
    assert PPES_SHIFTS == (-0.75, -0.5, -0.25, 0.0, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0,
                           2.25, 2.5, 2.75, 3.0)
    assert len(PPES_SHIFTS) == 16
    assert settings_from_dict(WORKFLOW).interface.ppes == default
    settings = settings_from_dict(edited(WORKFLOW, {'interface.ppes': DELETE}))
    assert settings.interface.ppes == default
    # The defaults of a section are not shared between the runs.
    assert PpesParams().shifts == default.shifts
    assert PpesParams().shifts is not PpesParams().shifts


@pytest.mark.parametrize('edits, expected', [
    ({'interface.ppes.site': 'max_site'},
     PpesParams(site='max_site', shifts=list(PPES_SHIFTS), fit='none')),
    ({'interface.ppes.fit': 'uber'}, PpesParams(site='min_site', shifts=list(PPES_SHIFTS), fit='uber')),
    # Integers are read as floats, in the order given.
    ({'interface.ppes.shifts': [3, 0, -1, 0.5]}, PpesParams(shifts=[3.0, 0.0, -1.0, 0.5])),
    ({'interface.ppes.shifts': [1.0]}, PpesParams(shifts=[1.0])),
])
def test_ppes_choices_allowed(edits, expected):
    ppes = settings_from_dict(edited(WORKFLOW, edits)).interface.ppes
    assert ppes == expected
    assert all(type(shift) is float for shift in ppes.shifts)


def test_ppes_does_not_change_the_other_sections():
    settings = settings_from_dict(edited(WORKFLOW, {'interface.ppes.fit': 'uber'}))
    reference = settings_from_dict(WORKFLOW)
    assert settings.interface.adhesion == reference.interface.adhesion
    assert settings.interface.pes_scf == reference.interface.pes_scf
    assert settings.engine == 'qe'


def test_charge_defaults_are_the_command_line_of_the_original_workflow():
    # The minimum site and the operations '[-, -]' of the command line: interface minus the
    # bottom slab minus the top slab.
    default = ChargeParams(site='min_site', operations=['-', '-'])
    assert (CHARGE_SITES, CHARGE_OPERATIONS) == (('min_site', 'max_site'), ('+', '-'))
    assert settings_from_dict(WORKFLOW).interface.charge == default
    settings = settings_from_dict(edited(WORKFLOW, {'interface.charge': DELETE}))
    assert settings.interface.charge == default
    # The defaults of a section are not shared between the runs.
    assert ChargeParams().operations == ['-', '-']
    assert ChargeParams().operations is not ChargeParams().operations


@pytest.mark.parametrize('edits, expected', [
    ({'interface.charge.site': 'max_site'}, ChargeParams(site='max_site', operations=['-', '-'])),
    ({'interface.charge.operations': ['+', '-']},
     ChargeParams(site='min_site', operations=['+', '-'])),
    ({'interface.charge.site': 'max_site', 'interface.charge.operations': ['-', '+']},
     ChargeParams(site='max_site', operations=['-', '+'])),
])
def test_charge_choices_allowed(edits, expected):
    assert settings_from_dict(edited(WORKFLOW, edits)).interface.charge == expected


def test_charge_does_not_change_the_other_sections():
    settings = settings_from_dict(edited(WORKFLOW, {'interface.charge.site': 'max_site'}))
    reference = settings_from_dict(WORKFLOW)
    assert settings.interface.adhesion == reference.interface.adhesion
    assert settings.interface.ppes == reference.interface.ppes
    assert settings.engine == 'qe'


def test_shear_defaults_are_the_values_that_the_original_workflow_used():
    # The MEP of the original ran with the values of its own file of defaults, not with those
    # that the command line announced (h 0.001, tol 1e-7): they are the recommended ones. The
    # delta of the shear strength is the one of the command line.
    effective = read_default_params(MEP.defaults, 'zerotemp', {})
    assert effective == {'npts': 101, 'extent': [1.5, 1.5], 'h': 0.01, 'nstepmax': 99999,
                         'tol': 1e-8, 'delta': 1e-4}
    assert dataclasses.asdict(ShearMepParams()) == effective
    assert SHEAR_MEP == {**effective, 'extent': (1.5, 1.5)}
    assert (SHEAR_DELTA, SHEAR_SEED) == (0.01, 0)
    default = ShearParams(delta=0.01, seed=0, mep=ShearMepParams(**effective))
    assert ShearParams() == default
    assert settings_from_dict(WORKFLOW).interface.shear == default
    settings = settings_from_dict(edited(WORKFLOW, {'interface.shear': DELETE}))
    assert settings.interface.shear == default
    # The defaults of a section are not shared between the runs.
    assert ShearParams().mep.extent == [1.5, 1.5]
    assert ShearParams().mep.extent is not ShearParams().mep.extent
    assert ShearParams().mep is not ShearParams().mep


@pytest.mark.parametrize('edits, expected', [
    ({'interface.shear.delta': 0.02}, ShearParams(delta=0.02)),
    # An integer is read as a float.
    ({'interface.shear.delta': 1}, ShearParams(delta=1.0)),
    ({'interface.shear.seed': 7}, ShearParams(seed=7)),
    # The seed of NumPy goes from 0 to 2**32 - 1.
    ({'interface.shear.seed': 0}, ShearParams(seed=0)),
    ({'interface.shear.seed': 4294967295}, ShearParams(seed=4294967295)),
    ({'interface.shear.mep.npts': 51}, ShearParams(mep=ShearMepParams(npts=51))),
    # The least that the entries of the shear strength can be written with (A98).
    ({'interface.shear.mep.npts': 6}, ShearParams(mep=ShearMepParams(npts=6))),
    ({'interface.shear.mep.extent': [1, 2.5]}, ShearParams(mep=ShearMepParams(extent=[1.0, 2.5]))),
    ({'interface.shear.mep.h': 0.001, 'interface.shear.mep.tol': 1e-7,
      'interface.shear.mep.delta': 0.01},
     ShearParams(mep=ShearMepParams(h=0.001, tol=1e-7, delta=0.01))),
    ({'interface.shear.mep.nstepmax': 1}, ShearParams(mep=ShearMepParams(nstepmax=1))),
    ({'interface.shear.delta': 0.5, 'interface.shear.seed': 3, 'interface.shear.mep.npts': 11,
      'interface.shear.mep.extent': [2.0, 2.0], 'interface.shear.mep.h': 0.1,
      'interface.shear.mep.nstepmax': 5, 'interface.shear.mep.tol': 1e-3,
      'interface.shear.mep.delta': 1e-3},
     ShearParams(delta=0.5, seed=3, mep=ShearMepParams(npts=11, extent=[2.0, 2.0], h=0.1,
                                                       nstepmax=5, tol=1e-3, delta=1e-3))),
])
def test_shear_choices_allowed(edits, expected):
    shear = settings_from_dict(edited(WORKFLOW, edits)).interface.shear
    assert shear == expected
    assert type(shear.delta) is float and type(shear.mep.delta) is float
    assert all(type(side) is float for side in shear.mep.extent)
    assert type(shear.seed) is int and type(shear.mep.npts) is int
    assert type(shear.mep.nstepmax) is int


def test_the_two_deltas_of_the_shear_are_told_apart():
    # interface.shear.delta is the step of the derivative of the shear strength; the delta of
    # the MEP, in interface.shear.mep, the step of the derivative inside the string method.
    settings = settings_from_dict(edited(WORKFLOW, {'interface.shear.delta': 0.5}))
    assert (settings.interface.shear.delta, settings.interface.shear.mep.delta) == (0.5, 1e-4)
    settings = settings_from_dict(edited(WORKFLOW, {'interface.shear.mep.delta': 0.5}))
    assert (settings.interface.shear.delta, settings.interface.shear.mep.delta) == (0.01, 0.5)


def test_shear_does_not_change_the_other_sections():
    settings = settings_from_dict(edited(WORKFLOW, {'interface.shear.seed': 3}))
    reference = settings_from_dict(WORKFLOW)
    assert settings.interface.adhesion == reference.interface.adhesion
    assert settings.interface.ppes == reference.interface.ppes
    assert settings.interface.charge == reference.interface.charge
    assert settings.interface.pes_scf == reference.interface.pes_scf


def test_groups_optional():
    assert settings_from_dict(edited(WORKFLOW, {'cluster.groups': DELETE})).cluster.groups is None


def test_groups_positive_when_given():
    with pytest.raises(SettingsError, match=r'cluster\.groups'):
        settings_from_dict(edited(WORKFLOW, {'cluster.groups': 0}))


# --- inter_params of the interface matching -----------------------------------------

def test_inter_params_keys_are_the_matching_keys():
    defaults = read_default_params(str(MATCHING_DEFAULTS), 'inter_params', {})
    assert InterParams().given() == {}
    assert set(InterParams.__dataclass_fields__) == set(defaults)


def test_inter_params_defaults_filled_by_read_default_params():
    # The workflow sets its own defaults, then read_default_params the others.
    requested = InterParams().requested()
    assert requested == INTER_PARAMS_DEFAULTS == {'max_area': 160.0, 'interface_distance': 2.0,
                                                  'max_angle_tol': 0.4}
    params = read_default_params(str(MATCHING_DEFAULTS), 'inter_params', requested)
    assert params == {'max_area': 160.0, 'interface_distance': 2.0, 'max_angle_tol': 0.4,
                      'max_length_tol': 0.02, 'max_area_ratio_tol': 0.05,
                      'strain_weight_1': 1, 'strain_weight_2': 1, 'best_match': 'area'}
    # Floats, as the historic command line passes them (the defaults file has the integer 2).
    assert type(params['max_area']) is type(params['interface_distance']) is float


def test_inter_params_given_replace_the_defaults_of_the_workflow():
    data = edited(WORKFLOW, {'interface.inter_params': {'max_area': 150, 'max_angle_tol': 0.2}})
    inter_params = settings_from_dict(data).interface.inter_params
    assert inter_params.given() == {'max_area': 150.0, 'max_angle_tol': 0.2}
    assert inter_params.requested() == {'max_area': 150.0, 'interface_distance': 2.0,
                                        'max_angle_tol': 0.2}


def test_inter_params_of_the_example():
    inter_params = settings_from_dict(copy.deepcopy(WORKFLOW)).interface.inter_params
    assert inter_params.requested() == {'max_area': 160.0, 'max_angle_tol': 0.4,
                                        'interface_distance': 2.0, 'max_length_tol': 0.02,
                                        'max_area_ratio_tol': 0.05, 'best_match': 'area'}


# --- errors -------------------------------------------------------------------------

CONTROL, SYSTEM = 'qe.control', 'qe.system'

ERRORS = [
    # loader: unknown keys, the keys of XBulk, XSurf and of the settings in TOML, types
    ('unknown-top', W, {'colour': 'red'}, 'colour', 'unknown key (allowed keys: interface, '),
    ('unknown-in-list', W, {'interface.slabs[1].colour': 'red'}, 'interface.slabs[1].colour',
     'allowed keys: file, id, miller, '),
    ('unknown-nested', S, {'structure.cell.size': 3}, 'structure.cell.size', 'allowed keys: source, '),
    ('unknown-namelist', W, {'qe.phonon': {'tr2_ph': 1e-12}}, 'qe.phonon',
     'allowed keys: version, control, system, electrons, ions, cell'),
    ('c6-outside-the-namelists', W, {'london_c6': {'Cu': 1.0}}, 'london_c6',
     'write london_c6(i) in qe.system, i = position of the species in pseudos'),
    ('rvdw-outside-the-namelists', W, {'london_rvdw': {'Cu': 1.0}}, 'london_rvdw',
     'write london_rvdw(i) in qe.system'),
    *[(f'{key}-of-xbulk', W, {key: value}, key, hint) for key, value, hint in (
        ('ecutwfc', 60, 'write it in qe.system'), ('ecutrho', 480, 'write it in qe.system'),
        ('dual', 8, 'write ecutwfc and ecutrho in qe.system'),
        ('spin', True, 'write nspin in qe.system, and starting_magnetization'))],
    ('cluster-as-in-xbulk', W, {'cluster': '#!/bin/bash\nmpirun pw.x -in scf.in\n'}, 'cluster',
     'cluster is a section here: the text of the jobscript goes in cluster.calculations, without '
     'the line that runs pw.x'),
    *[(f'{key}-of-toml', W, {key: {}}, key, hint) for key, hint in (
        ('namelists', 'the namelists are now qe.control, qe.system, qe.electrons and qe.ions'),
        ('atomic_species', 'now pseudos: {Fe: Fe.upf}'), ('k_points', 'now kpoints'),
        ('execution', 'now cluster, which also holds the text of the jobscripts'))],
    ('str-for-float', W, {'masses.Cu': '63.5'}, 'masses.Cu', "expected float, got '63.5'"),
    ('bool-for-int', W, {'cluster.groups': True}, 'cluster.groups', 'expected int, got True'),
    ('bool-for-float', W, {'kpoints.kdens': True}, 'kpoints.kdens', 'expected float, got True'),
    ('bool-in-list', S, {'structure.constraints.default_if_pos': [True, True, False]},
     'structure.constraints.default_if_pos[0]', 'expected int, got True'),
    ('str-for-bool', W, {'interface.set_bm': 'yes'}, 'interface.set_bm', "expected bool, got 'yes'"),
    ('scalar-for-section', W, {'qe': 5}, 'qe', 'expected a section, got 5'),
    ('scalar-for-namelist', W, {f'{CONTROL}': 5}, CONTROL, 'expected a section, got 5'),
    ('scalar-for-list', W, {'interface.steps': 'match'}, 'interface.steps',
     "expected a list of str, got 'match'"),
    ('section-for-list', W, {'interface.steps': {'match': True}}, 'interface.steps',
     "expected a list of str, got {'match': True}"),
    ('one-slab-for-list', W, {'interface.slabs': {'file': 'a.pwi'}}, 'interface.slabs',
     "expected a list of sections, got {'file': 'a.pwi'}"),
    ('one-of-two-types', W, {'interface.slabs[0].bulk_modulus': [130]},
     'interface.slabs[0].bulk_modulus', 'expected float | str | None, got [130]'),
    ('list-in-list', S, {'structure.cell.vectors': [[1, 0, 'a']]}, 'structure.cell.vectors[0][2]',
     "expected float, got 'a'"),
    ('missing-key', W, {'interface.slabs': DELETE}, 'interface.slabs', 'required key missing'),
    ('missing-section', W, {'kpoints': DELETE}, 'kpoints', 'required by pw.x'),
    # namelists
    ('array-value', W, {f'{SYSTEM}.london_c6': [1.0, 2.0]}, f'{SYSTEM}.london_c6', 'one key per element'),
    ('table-value', W, {f'{SYSTEM}.hubbard': {'u': 1.0}}, f'{SYSTEM}.hubbard', 'one key per element'),
    ('ibrav', W, {f'{SYSTEM}.ibrav': 0}, f'{SYSTEM}.ibrav', 'ibrav = 0 always'),
    ('ibrav-case', W, {f'{SYSTEM}.IBRAV': 4}, f'{SYSTEM}.IBRAV', 'ibrav = 0 always'),
    ('celldm', W, {f'{SYSTEM}."celldm(1)"': 6.8}, f'{SYSTEM}.celldm(1)', 'ibrav = 0 always'),
    ('cell-a', W, {f'{SYSTEM}.A': 3.6}, f'{SYSTEM}.A', 'ibrav = 0 always'),
    ('cell-cosab', W, {f'{SYSTEM}.cosAB': 0.5}, f'{SYSTEM}.cosAB', 'ibrav = 0 always'),
    ('nat', W, {f'{SYSTEM}.nat': 4}, f'{SYSTEM}.nat', 'set by the generator from the structure'),
    ('ntyp', W, {f'{SYSTEM}.ntyp': 2}, f'{SYSTEM}.ntyp', 'set by the generator from pseudos'),
    ('magnetization-in-system', W, {f'{SYSTEM}."starting_magnetization(1)"': 0.5},
     f'{SYSTEM}.starting_magnetization(1)', 'for each species in starting_magnetization, outside qe'),
    ('pseudo-dir-in-control', W, {f'{CONTROL}.pseudo_dir': '/pseudo'}, f'{CONTROL}.pseudo_dir',
     'give pseudo_dir outside qe, at the start of the line, as in XBulk and XSurf'),
    ('calculation', S, {f'{CONTROL}.calculation': 'vc-relax'}, f'{CONTROL}.calculation',
     "'vc-relax' is not allowed; allowed values: 'scf', 'relax'"),
    *[(f'nstep-{value!r}', W, {f'{CONTROL}.nstep': value}, f'{CONTROL}.nstep',
       f'an integer >= 1 is required, got {value!r}') for value in (0, -50, 150.0, '150', True)],
    ('nstep-case', W, {f'{CONTROL}.nstep': DELETE, f'{CONTROL}.NSTEP': 0}, f'{CONTROL}.NSTEP',
     'an integer >= 1 is required'),
    *[(f'mixing-beta-{value!r}', W, {'qe.electrons.mixing_beta': value},
       'qe.electrons.mixing_beta', f'a number in (0, 1] is required, got {value!r}')
      for value in (0, 0.0, -0.3, 1.5, 2.0, '0.4', False)],
    *[(f'wfcdir-{value!r}', W, {f'{CONTROL}.wfcdir': value}, f'{CONTROL}.wfcdir',
       'a relative directory inside the calculation directory is required')
      for value in ('/scratch/local', '.', './', '../shared', 'WFC/../..', 'C:\\tmp', 1)],
    # whole file
    ('both-modes', W, {'structure': {'file': 'a.xyz'}}, '', 'give either structure'),
    ('no-mode', W, {'interface': DELETE}, '', 'give either structure'),
    *[(f'workflow-{name}', W, {f'{CONTROL}.{name}': value}, f'{CONTROL}.{name}', 'not allowed in a workflow')
      for name, value in (('calculation', 'scf'), ('title', 'x'), ('prefix', 'x'),
                          ('restart_mode', 'from_scratch'), ('outdir', 'OUT'), ('PREFIX', 'x'))],
    ('no-species', W, {'pseudos': DELETE}, 'pseudos', 'at least one species'),
    ('mass-of-no-species', W, {'masses.Ni': 58.693}, 'masses.Ni', 'no such species in pseudos: Cu, Al'),
    ('magnetization-of-no-species', W, {'starting_magnetization.Ni': 0.5}, 'starting_magnetization.Ni',
     'no such species in pseudos: Cu, Al'),
    # structure
    ('cell-source', S, {'structure.cell.source': 'auto'}, 'structure.cell.source', "'auto' is not allowed"),
    ('cell-units', S, {'structure.cell.units': 'bohr'}, 'structure.cell.units', "'bohr' is not allowed"),
    ('cell-vectors-shape', S, {'structure.cell.source': 'config', 'structure.cell.vectors': [[1, 0, 0]]},
     'structure.cell.vectors', 'three row vectors'),
    ('override-from-1', S, {'structure.constraints.overrides': [{'atoms': [0, 1], 'if_pos': [0, 0, 0]}]},
     'structure.constraints.overrides[0].atoms', 'counted from 1, got 0'),
    ('override-if-pos', S, {'structure.constraints.overrides': [{'atoms': [1], 'if_pos': [0, 0]}]},
     'structure.constraints.overrides[0].if_pos', 'three values'),
    ('override-twice', S, {'structure.constraints.overrides': [{'atoms': [1, 3], 'if_pos': [0, 0, 0]},
                                                                {'atoms': [3], 'if_pos': [0, 0, 1]}]},
     'structure.constraints.overrides[1].atoms', 'atom 3 is already in overrides[0]'),
    ('override-key', S, {'structure.constraints.overrides': [{'atom': 6, 'if_pos': [0, 0, 0]}]},
     'structure.constraints.overrides[0].atom', 'allowed keys: atoms, if_pos'),
    ('default-if-pos', S, {'structure.constraints.default_if_pos': [1, 1]},
     'structure.constraints.default_if_pos', 'three values'),
    ('format', S, {'structure.format': 'vasp'}, 'structure.format', "'vasp' is not allowed"),
    ('xyz-units', S, {'structure.xyz_units': 'bohr'}, 'structure.xyz_units', "'bohr' is not allowed"),
    ('atom-order', S, {'structure.preserve_atom_order': False}, 'structure.preserve_atom_order',
     'only true'),
    ('species-labels', S, {'structure.preserve_species_labels': False},
     'structure.preserve_species_labels', 'only true'),
    # kpoints
    *[(f'kpoints-{value!r}', W, {'kpoints': value}, 'kpoints',
       'give auto, a density as {kdens: 3}, or a grid as 6 6 1 0 0 0: three divisions and three '
       f'shifts (0 0 0 if left out); got {value!r}')
      for value in ('6 6', '6 6 1 0', 'tpiba', 3, [6, 6, 1.5], {'mode': 'kdens'}, {})],
    ('kpoints-both', W, {'kpoints': {'kdens': 3, 'grid': '6 6 1'}}, 'kpoints', 'give auto, a density'),
    ('kpoints-key', W, {'kpoints': {'kdens': 3, 'shift': 1}}, 'kpoints.shift', 'unknown key (give auto, '),
    ('kpoints-kdens-text', W, {'kpoints': {'kdens': '3'}}, 'kpoints.kdens', "expected float, got '3'"),
    ('kpoints-auto-of-one-calculation', S, {'kpoints': 'auto'}, 'kpoints',
     'auto takes the density of the k-points of the two slabs of interface'),
    ('kpoints-of-a-slab', W, {'interface.slabs[1].kpoints': {'kdens': 3}}, 'interface.slabs[1].kpoints',
     'give the grid used for the slab, e.g. 8 8 1'),
    ('kpoints-of-a-slab-form', W, {'interface.slabs[0].kpoints': '8'}, 'interface.slabs[0].kpoints',
     "got '8'"),
    # generation
    ('positions-units', S, {'generation.atomic_positions_units': 'bohr'},
     'generation.atomic_positions_units', "'bohr' is not allowed"),
    ('cell-parameters-units', S, {'generation.cell_parameters_units': 'alat'},
     'generation.cell_parameters_units', "'alat' is not allowed"),
    # cluster
    ('scheduler', W, {'cluster.scheduler': 'Slurm'}, 'cluster.scheduler', "'Slurm' is not allowed"),
    ('groups', W, {'cluster.groups': 0}, 'cluster.groups', 'must be > 0'),
    ('walltime-outside-the-steps', W, {'cluster.walltime': '12:00:00'}, 'cluster.walltime',
     'unknown key (the walltime of the jobs of each step goes in the section of the step, e.g. '
     'cluster.steps.pes.walltime: "12:00:00")'),
    ('step-outside-the-steps', W, {'cluster.pes': {'walltime': '01:00:00'}}, 'cluster.pes',
     'unknown key (now cluster.steps.pes)'),
    ('step-unknown', W, {'cluster.steps.relax': {'walltime': '01:00:00'}}, 'cluster.steps.relax',
     'unknown key (allowed keys: pes, pes_scf, adhesion'),
    ('step-key', W, {'cluster.steps.pes.time': '01:00:00'}, 'cluster.steps.pes.time',
     'unknown key (allowed keys: walltime, groups, submit_options)'),
    ('max-walltime-number', W, {'cluster.max_walltime': 3600}, 'cluster.max_walltime',
     'expected str, got 3600'),
    ('max-walltime-format', W, {'cluster.max_walltime': '24:60:00'}, 'cluster.max_walltime',
     'give HH:MM:SS > 0'),
    ('max-walltime-zero', W, {'cluster.max_walltime': '00:00:00'}, 'cluster.max_walltime',
     'give HH:MM:SS > 0'),
    ('walltime-number', W, {'cluster.steps.pes.walltime': 3600}, 'cluster.steps.pes.walltime',
     'expected str, got 3600'),
    ('walltime-format', W, {'cluster.steps.pes.walltime': '1-00:00:00'}, 'cluster.steps.pes.walltime',
     'give HH:MM:SS > 0 (hours may pass 24, minutes and seconds are below 60), got '
     "'1-00:00:00'"),
    ('walltime-minutes', W, {'cluster.steps.shear.walltime': '00:60:00'}, 'cluster.steps.shear.walltime',
     'give HH:MM:SS'),
    ('walltime-zero', W, {'cluster.steps.ppes.walltime': '00:00:00'}, 'cluster.steps.ppes.walltime',
     'give HH:MM:SS > 0'),
    ('groups-of-an-analysis', W, {'cluster.steps.shear.groups': 2}, 'cluster.steps.shear.groups',
     'shear runs its analysis in one job: groups is only for the steps that run calculations'),
    ('groups-of-a-step-0', W, {'cluster.steps.ppes.groups': 0}, 'cluster.steps.ppes.groups',
     'must be > 0'),
    ('max-seconds', W, {'qe.control.max_seconds': 90000}, 'qe.control.max_seconds',
     'not allowed in a workflow: the worker sets it before each run, from the walltime of the '
     'step'),
    ('polling', W, {'cluster.polling_interval': -5}, 'cluster.polling_interval', 'must be > 0'),
    ('margin-0', W, {'cluster.max_seconds_margin': 0}, 'cluster.max_seconds_margin', 'must be > 0'),
    ('report-wait-0', W, {'cluster.job_report_wait': 0}, 'cluster.job_report_wait',
     'must be > 0'),
    ('margin-walltime', W, {'cluster.steps.ppes.walltime': '00:10:00', 'cluster.max_seconds_margin': 600},
     'cluster.max_seconds_margin', 'must be < the walltime of ppes (600 s), got 600'),
    ('margin-default-walltime', W, {**{f'cluster.steps.{step}.walltime': '48:00:00'
                                       for step in ('pes', 'pes_scf', 'adhesion', 'ppes')},
                                    'cluster.steps.charge.walltime': DELETE,
                                    'cluster.max_seconds_margin': 86400},
     'cluster.max_seconds_margin', 'must be < the walltime of charge (86400 s), got 86400'),
    ('margin-float', W, {'cluster.max_seconds_margin': 600.0}, 'cluster.max_seconds_margin',
     'expected int, got 600.0'),
    ('pp-command-empty', W, {'cluster.pp_command': '  '}, 'cluster.pp_command',
     'must not be empty'),
    ('pp-command-type', W, {'cluster.pp_command': 1}, 'cluster.pp_command',
     'expected str, got 1'),
    # The two jobscripts: their text, not the name of a file.
    ('jobscript-missing', W, {'cluster.calculations': DELETE}, 'cluster.calculations',
     'required key missing'),
    ('jobscript-file', W, {'cluster.calculations': 'jobscript.sh'}, 'cluster.calculations',
     'the text of a jobscript is required: "|" after the colon, then its lines, all indented and '
     "starting with e.g. #!/bin/bash; the first line read is 'jobscript.sh'"),
    ('jobscript-on-one-line', W, {'cluster.analysis': '#!/bin/bash #SBATCH --nodes=1'},  # ">" for "|"
     'cluster.analysis', 'the text of a jobscript is required'),
    *[(f'jobscript-{name}', W, {'cluster.calculations': f'#!/bin/bash\n{line}\nmodule load qe\n'},
       'cluster.calculations', f'{line!r}: the scheduler reads a directive only at the start of a line')
      for name, line in (('directives-joined', '#SBATCH --nodes=1 #SBATCH --account=x'),  # ">" for "|"
                         ('directive-indented', '  #SBATCH --nodes=1'), ('pbs-indented', ' #PBS -l select=1'))],
    ('jobscript-type', W, {'cluster.analysis': 1}, 'cluster.analysis', 'expected str, got 1'),
    ('jobscript-of-toml', W, {'cluster.jobscript': 'jobscript.sh'}, 'cluster.jobscript',
     'the text of the jobscript goes in cluster.calculations, and the one of the analyses in '
     'cluster.analysis'),
    ('engines', W, {'cluster.engines': {'qe': {'max_active': 1}}}, 'cluster.engines',
     "'qe' is not allowed; allowed values: 'mlip-torchsim': only these engines take resources here"),
    ('engine-resource', W, {'cluster.engines': {'mlip-torchsim': {'memory': 1}}},
     'cluster.engines.mlip-torchsim.memory', 'unknown key (allowed keys: max_active, max_atoms)'),
    ('engine-resource-value', W, {'cluster.engines': {'mlip-torchsim': {'max_active': 0}}},
     'cluster.engines.mlip-torchsim.max_active', 'an integer >= 1 is required, got 0'),
    # interface
    ('one-slab', W, {'interface.slabs': WORKFLOW['interface']['slabs'][:1]}, 'interface.slabs',
     'give two slabs; got 1'),
    ('slab-key', W, {'interface.slabs[0].thickness': 3}, 'interface.slabs[0].thickness', 'unknown key'),
    ('slab-mid', W, {'interface.slabs[0].mid': 'mp-30'}, 'interface.slabs[0].mid',
     'unknown key (a slab is named by id, e.g. id: Fe110; the system is <id1>_<id2>)'),
    ('slab-id-missing', W, {'interface.slabs[1].id': DELETE}, 'interface.slabs[1].id',
     'required key missing'),
    ('slab-id-underscore', W, {'interface.slabs[1].id': 'Al_111'}, 'interface.slabs[1].id',
     'letters, digits, "-" and "." only'),
    ('slab-id-hidden', W, {'interface.slabs[0].id': '.Cu'}, 'interface.slabs[0].id',
     'starting with a letter or a digit'),
    ('slab-id-empty', W, {'interface.slabs[0].id': ''}, 'interface.slabs[0].id', 'got \'\''),
    # formula and name of both slabs, or none of them.
    ('formula-without-name', W, {'interface.slabs[0].formula': 'Cu', 'interface.slabs[1].formula': 'Al'},
     'interface.slabs[0].name', 'give formula and name of both slabs, or none of them (the ids of '
     'the interface are then made from the slabs)'),
    ('name-without-formula', W, {'interface.slabs[0].name': 'a', 'interface.slabs[1].name': 'b'},
     'interface.slabs[0].formula', 'give formula and name of both slabs, or none of them'),
    ('ids-of-one-slab', W, {'interface.slabs[1].formula': 'Al', 'interface.slabs[1].name': 'b'},
     'interface.slabs[0].formula', 'give formula and name of both slabs'),
    ('miller-length', W, {'interface.slabs[0].miller': [1, 1]}, 'interface.slabs[0].miller', 'three values'),
    ('engine', W, {'interface.engine': 'mace'}, 'interface.engine', "'mace' is not allowed"),
    ('engines-per-step', W, {'interface.engines': {'pes': 'qe'}}, 'interface.engines',
     'one engine runs every calculation of the workflow'),
    ('set-bm-missing', W, {'interface.slabs[1].bulk_modulus': DELETE}, 'interface.slabs[1].bulk_modulus',
     'required with set_bm: true'),
    ('inter-params-key', W, {'interface.inter_params.vacuum': 15.0}, 'interface.inter_params.vacuum',
     'allowed keys: max_area, '),
    # Only the match of smallest area is available.
    ('best-match-mismatch', W, {'interface.inter_params.best_match': 'mismatch'},
     'interface.inter_params.best_match',
     "'mismatch' is not allowed; allowed values: 'area'; the matching always returns the match "
     'of smallest area'),
    ('best-match-other', W, {'interface.inter_params.best_match': 'strain'},
     'interface.inter_params.best_match', "'strain' is not allowed"),
    # interface.pes_scf: reduced slabs of the static PES; the relaxed PES has no section.
    ('pes-scf-layers-without-short', W, {'interface.pes_scf.layers': [3, 2]},
     'interface.pes_scf.layers', 'only with short: true, the complete slabs keep all their layers'),
    ('pes-scf-layers-one', W, {'interface.pes_scf.short': True, 'interface.pes_scf.layers': [3]},
     'interface.pes_scf.layers', 'give two values, for the bottom and the top slab; got [3]'),
    ('pes-scf-layers-zero', W, {'interface.pes_scf.short': True, 'interface.pes_scf.layers': [3, 0]},
     'interface.pes_scf.layers[1]', 'must be >= 1, got 0'),
    ('pes-scf-layers-bool', W, {'interface.pes_scf.short': True,
                                'interface.pes_scf.layers': [3, True]},
     'interface.pes_scf.layers[1]', 'expected int, got True'),
    ('pes-scf-short-int', W, {'interface.pes_scf.short': 1}, 'interface.pes_scf.short',
     'expected bool, got 1'),
    ('pes-scf-key', W, {'interface.pes_scf.top_layers': 3}, 'interface.pes_scf.top_layers',
     'allowed keys: short, layers'),
    ('pes-section', W, {'interface.pes': {'short': True}}, 'interface.pes',
     'unknown key (allowed keys: slabs, steps, '),
    # interface.adhesion: one surface and one kind of adhesion for the run.
    ('adhesion-pes', W, {'interface.adhesion.pes': 'plotpes'}, 'interface.adhesion.pes',
     "'plotpes' is not allowed; allowed values: 'pes', 'pes_scf'"),
    ('adhesion-type', W, {'interface.adhesion.type': 'long'}, 'interface.adhesion.type',
     "'long' is not allowed; allowed values: 'regular', 'short'"),
    ('adhesion-pes-number', W, {'interface.adhesion.pes': 1}, 'interface.adhesion.pes',
     'expected str, got 1'),
    ('adhesion-key', W, {'interface.adhesion.layers': 3}, 'interface.adhesion.layers',
     'allowed keys: pes, type'),
    # The relaxed surface has only complete slabs.
    ('adhesion-short-on-relaxed-pes', W, {'interface.adhesion.type': 'short',
                                          'interface.pes_scf.short': True},
     'interface.adhesion.type', 'short needs pes: pes_scf'),
    ('adhesion-short-on-complete-slabs', W, {'interface.adhesion.pes': 'pes_scf',
                                             'interface.adhesion.type': 'short'},
     'interface.adhesion.type', 'set short: true in interface.pes_scf'),
    # interface.ppes: one site, the shifts without repetitions, the fits that work.
    ('ppes-site', W, {'interface.ppes.site': 'both'}, 'interface.ppes.site',
     "'both' is not allowed; allowed values: 'min_site', 'max_site'"),
    ('ppes-fit-name', W, {'interface.ppes.fit': 'UBER'}, 'interface.ppes.fit',
     "'UBER' is not allowed; allowed values: 'none', 'uber'"),
    ('ppes-fit-uber0', W, {'interface.ppes.fit': 'uber0'}, 'interface.ppes.fit',
     "'uber0' is not available because the fit function fails with it"),
    ('ppes-fit-false', W, {'interface.ppes.fit': False}, 'interface.ppes.fit',
     'expected str, got False'),
    ('ppes-fit-number', W, {'interface.ppes.fit': 1}, 'interface.ppes.fit', 'expected str, got 1'),
    ('ppes-shifts-empty', W, {'interface.ppes.shifts': []}, 'interface.ppes.shifts',
     'give at least one shift'),
    ('ppes-shifts-repeated', W, {'interface.ppes.shifts': [0.0, 0.5, 0.0]},
     'interface.ppes.shifts[2]', 'repeated shift 0.0'),
    ('ppes-shifts-repeated-as-integer', W, {'interface.ppes.shifts': [1, 1.0]},
     'interface.ppes.shifts[1]', 'repeated shift 1.0'),
    ('ppes-shifts-negative-zero', W, {'interface.ppes.shifts': [0.0, -0.0]},
     'interface.ppes.shifts[1]', 'repeated shift -0.0'),
    ('ppes-shifts-nan', W, {'interface.ppes.shifts': [0.0, float('nan')]},
     'interface.ppes.shifts[1]', 'must be a finite number, got nan'),
    ('ppes-shifts-inf', W, {'interface.ppes.shifts': [float('inf')]},
     'interface.ppes.shifts[0]', 'must be a finite number, got inf'),
    ('ppes-shifts-text', W, {'interface.ppes.shifts': ['0.5']}, 'interface.ppes.shifts[0]',
     "expected float, got '0.5'"),
    ('ppes-shifts-not-a-list', W, {'interface.ppes.shifts': 0.5}, 'interface.ppes.shifts',
     'expected a list of float, got 0.5'),
    ('ppes-key', W, {'interface.ppes.type': 'short'}, 'interface.ppes.type',
     'allowed keys: site, shifts, fit'),
    # interface.charge: one site, the two operations of the algebra of the three densities.
    ('charge-site', W, {'interface.charge.site': 'both'}, 'interface.charge.site',
     "'both' is not allowed; allowed values: 'min_site', 'max_site'"),
    ('charge-site-number', W, {'interface.charge.site': 1}, 'interface.charge.site',
     'expected str, got 1'),
    ('charge-operations-one', W, {'interface.charge.operations': ['-']},
     'interface.charge.operations', "give two operations, one between the interface and the "
     "bottom slab and one with the top slab; got ['-']"),
    ('charge-operations-three', W, {'interface.charge.operations': ['-', '-', '-']},
     'interface.charge.operations', 'give two operations'),
    ('charge-operations-empty', W, {'interface.charge.operations': []},
     'interface.charge.operations', 'give two operations'),
    ('charge-operation-other', W, {'interface.charge.operations': ['-', '*']},
     'interface.charge.operations[1]', "'*' is not allowed; allowed values: '+', '-'"),
    ('charge-operation-both', W, {'interface.charge.operations': ['+-', '-']},
     'interface.charge.operations[0]', "'+-' is not allowed; allowed values: '+', '-'"),
    ('charge-operations-text', W, {'interface.charge.operations': '[-, -]'},
     'interface.charge.operations', 'expected a list of str'),
    ('charge-operations-number', W, {'interface.charge.operations': ['-', 1]},
     'interface.charge.operations[1]', 'expected str, got 1'),
    # The integration range, the axis and the number of points are the ones of the original
    # command line: they are not settings.
    ('charge-integrate-in', W, {'interface.charge.integrate_in': [8.0, 10.0]},
     'interface.charge.integrate_in', 'allowed keys: site, operations'),
    ('charge-rescale', W, {'interface.charge.rescale': 10000}, 'interface.charge.rescale',
     'allowed keys: site, operations'),
    ('charge-type', W, {'interface.charge.type': 'short'}, 'interface.charge.type',
     'allowed keys: site, operations'),
    # interface.shear and interface.shear.mep: numbers that the algorithm can use. The
    # method, the optimizations, the surface and the entry are not settings.
    ('shear-delta-zero', W, {'interface.shear.delta': 0.0}, 'interface.shear.delta',
     'must be a finite number > 0, got 0.0'),
    ('shear-delta-negative', W, {'interface.shear.delta': -0.01}, 'interface.shear.delta',
     'must be a finite number > 0, got -0.01'),
    ('shear-delta-nan', W, {'interface.shear.delta': float('nan')}, 'interface.shear.delta',
     'must be a finite number > 0, got nan'),
    ('shear-delta-inf', W, {'interface.shear.delta': float('inf')}, 'interface.shear.delta',
     'must be a finite number > 0, got inf'),
    ('shear-delta-text', W, {'interface.shear.delta': '0.01'}, 'interface.shear.delta',
     "expected float, got '0.01'"),
    ('shear-delta-bool', W, {'interface.shear.delta': True}, 'interface.shear.delta',
     'expected float, got True'),
    ('shear-seed-negative', W, {'interface.shear.seed': -1}, 'interface.shear.seed',
     'must be between 0 and 4294967295 (the seed of NumPy), got -1'),
    ('shear-seed-too-large', W, {'interface.shear.seed': 4294967296}, 'interface.shear.seed',
     'must be between 0 and 4294967295 (the seed of NumPy), got 4294967296'),
    ('shear-seed-float', W, {'interface.shear.seed': 1.5}, 'interface.shear.seed',
     'expected int, got 1.5'),
    ('shear-seed-bool', W, {'interface.shear.seed': True}, 'interface.shear.seed',
     'expected int, got True'),
    # Fewer than six points make the writing of the entries fail after the string is computed.
    ('shear-npts-small', W, {'interface.shear.mep.npts': 3}, 'interface.shear.mep.npts',
     'must be >= 6 (the entries of the shear strength hold the first six points of the '
     'string), got 3'),
    ('shear-npts-four', W, {'interface.shear.mep.npts': 4}, 'interface.shear.mep.npts',
     'must be >= 6 (the entries of the shear strength hold the first six points of the '
     'string), got 4'),
    ('shear-npts-five', W, {'interface.shear.mep.npts': 5}, 'interface.shear.mep.npts',
     'must be >= 6 (the entries of the shear strength hold the first six points of the '
     'string), got 5'),
    ('shear-npts-float', W, {'interface.shear.mep.npts': 101.0}, 'interface.shear.mep.npts',
     'expected int, got 101.0'),
    ('shear-npts-bool', W, {'interface.shear.mep.npts': True}, 'interface.shear.mep.npts',
     'expected int, got True'),
    ('shear-extent-one', W, {'interface.shear.mep.extent': [1.5]}, 'interface.shear.mep.extent',
     'give two numbers, one for x and one for y; got [1.5]'),
    ('shear-extent-three', W, {'interface.shear.mep.extent': [1.5, 1.5, 1.5]},
     'interface.shear.mep.extent', 'give two numbers, one for x and one for y'),
    ('shear-extent-zero', W, {'interface.shear.mep.extent': [1.5, 0.0]},
     'interface.shear.mep.extent[1]', 'must be a finite number > 0, got 0.0'),
    ('shear-extent-negative', W, {'interface.shear.mep.extent': [-1.5, 1.5]},
     'interface.shear.mep.extent[0]', 'must be a finite number > 0, got -1.5'),
    ('shear-extent-inf', W, {'interface.shear.mep.extent': [1.5, float('inf')]},
     'interface.shear.mep.extent[1]', 'must be a finite number > 0, got inf'),
    ('shear-extent-text', W, {'interface.shear.mep.extent': '1.5'}, 'interface.shear.mep.extent',
     'expected a list of float'),
    ('shear-extent-text-item', W, {'interface.shear.mep.extent': [1.5, 'a']},
     'interface.shear.mep.extent[1]', "expected float, got 'a'"),
    ('shear-h-zero', W, {'interface.shear.mep.h': 0.0}, 'interface.shear.mep.h',
     'must be a finite number > 0, got 0.0'),
    ('shear-tol-negative', W, {'interface.shear.mep.tol': -1e-8}, 'interface.shear.mep.tol',
     'must be a finite number > 0, got -1e-08'),
    ('shear-mep-delta-nan', W, {'interface.shear.mep.delta': float('nan')},
     'interface.shear.mep.delta', 'must be a finite number > 0, got nan'),
    ('shear-nstepmax-zero', W, {'interface.shear.mep.nstepmax': 0}, 'interface.shear.mep.nstepmax',
     'must be >= 1, got 0'),
    ('shear-nstepmax-float', W, {'interface.shear.mep.nstepmax': 1000.0},
     'interface.shear.mep.nstepmax', 'expected int, got 1000.0'),
    ('shear-key', W, {'interface.shear.method': 'zerotemp'}, 'interface.shear.method',
     'allowed keys: delta, seed, mep'),
    ('shear-key-pes', W, {'interface.shear.pes': 'pes_scf'}, 'interface.shear.pes',
     'allowed keys: delta, seed, mep'),
    ('shear-mep-key', W, {'interface.shear.mep.optimization': 'x'},
     'interface.shear.mep.optimization', 'allowed keys: npts, extent, h, nstepmax, tol, delta'),
    ('shear-mep-scalar', W, {'interface.shear.mep': 101}, 'interface.shear.mep',
     'expected a section'),
    # qe.version
    ('qe-version', W, {'qe.version': '7.2MaX'}, 'qe.version',
     "'7.2MaX' is not a version of pw.x: give major.minor or major.minor.patch"),
    ('qe-version-one-part', W, {'qe.version': '7'}, 'qe.version', 'not a version of pw.x'),
    ('qe-version-v', W, {'qe.version': 'v.7.2'}, 'qe.version', 'not a version of pw.x'),
    ('qe-version-number', W, {'qe.version': 7.2}, 'qe.version', 'expected str, got 7.2'),
    ('qe-version-missing', W, {'qe.version': DELETE}, 'qe.version',
     'required by the steps that run pw.x'),
    ('qe-missing', W, {'qe': DELETE}, 'qe.version', 'required by the steps that run pw.x'),
    ('qe-key', W, {'qe.md5': 'pseudo.md5'}, 'qe.md5', 'allowed keys: version'),
    # cluster: options of the submission and most jobs
    ('submit-options-empty', W, {'cluster.steps.pes': {'submit_options': ['--qos=dbg', ' ']}},
     'cluster.steps.pes.submit_options[1]', 'an option must not be empty'),
    ('submit-options-string', W, {'cluster.steps.pes': {'submit_options': '--qos=dbg'}},
     'cluster.steps.pes.submit_options', 'expected a list of str'),
    ('submit-options-time', W, {'cluster.steps.ppes': {'submit_options': ['--time=01:00:00']}},
     'cluster.steps.ppes.submit_options[0]', 'the time limit of the jobs of a step is its walltime'),
    ('submit-options-time-short', W, {'cluster.steps.shear': {'submit_options': ['-t']}},
     'cluster.steps.shear.submit_options[0]', 'its walltime'),
    ('submit-options-time-glued', W, {'cluster.steps.pes': {'submit_options': ['-t01:00:00']}},
     'cluster.steps.pes.submit_options[0]', 'its walltime'),
    ('submit-options-time-spaced', W, {'cluster.steps.pes': {'submit_options': ['-t 01:00:00']}},
     'cluster.steps.pes.submit_options[0]', 'its walltime'),
    ('submit-options-time-min', W, {'cluster.steps.ppes': {'submit_options': ['--time-min=01:00:00']}},
     'cluster.steps.ppes.submit_options[0]', '--time-min'),
    ('submit-options-time-min-cut', W, {'cluster.steps.ppes': {'submit_options': ['--time-m=30']}},
     'cluster.steps.ppes.submit_options[0]', 'its walltime'),
    ('max-jobs-0', W, {'cluster.max_jobs': 0}, 'cluster.max_jobs', 'must be > 0'),
    # mlip
    ('mlip-type-missing', W, {'mlip': {'path': MLIP_PATH}}, 'mlip.type', 'required key missing'),
    ('mlip-path-missing', W, {'mlip': {'type': 'DP'}}, 'mlip.path', 'required key missing'),
    *[(f'mlip-type-{name!r}', W, {'mlip': {**MLIP, 'type': name}}, 'mlip.type',
       f"{name!r} is not a model type; allowed values: 'DP', 'MACE', 'MACE_MP'")
      for name in ('GRACE', 'Eqv2', 'ML/MACE', 'ML/DP', 'mace', 'Mace', 'MACE ', '')],
    ('mlip-type-number', W, {'mlip': {**MLIP, 'type': 5}}, 'mlip.type', 'expected str, got 5'),
    *[(f'mlip-path-{path!r}', W, {'mlip': {**MLIP, 'path': path}}, 'mlip.path',
       'give the absolute path of the model on the machine that runs the calculations')
      for path in ('', 'mace.model', './mace.model', '../models/mace.model', '~/mace.model',
                   'C:\\models\\mace.model')],
    ('mlip-path-number', W, {'mlip': {**MLIP, 'path': 5}}, 'mlip.path', 'expected str, got 5'),
    ('mlip-kwargs-device', W, {'mlip': {**MLIP, 'kwargs': {'default_dtype': 'float64', 'device': 'cpu'}}},
     'mlip.kwargs', "'device' is set by the workflow to 'cuda': remove it from kwargs"),
    ('mlip-kwargs-device-mp', W, {'mlip': {'type': 'MACE_MP', 'path': MLIP_PATH,
                                          'kwargs': {'device': 'cuda'}}},
     'mlip.kwargs', "'device' is set by the workflow to 'cuda'"),
    ('mlip-kwargs-model-path', W, {'mlip': {**MLIP, 'kwargs': {'model_path': '/other.model'}}},
     'mlip.kwargs', "'model_path' is the path of the model, which is set by \"path\""),
    ('mlip-kwargs-model', W, {'mlip': {'type': 'MACE_MP', 'path': MLIP_PATH,
                                      'kwargs': {'model': 'medium'}}},
     'mlip.kwargs', "'model' is the path of the model, which is set by \"path\""),
    ('mlip-kwargs-list', W, {'mlip': {**MLIP, 'kwargs': [1, 2]}}, 'mlip.kwargs',
     'expected a section, got [1, 2]'),
    *[(f'mlip-version-{version!r}', W, {'mlip': {**MLIP, 'version': version}}, 'mlip.version',
       'is not a version of the package of the model: give major.minor or major.minor.patch')
      for version in ('0.3b', 'v0.3', '3', '3.1.0rc1', '')],
    ('mlip-version-number', W, {'mlip': {**MLIP, 'version': 0.3}}, 'mlip.version',
     'expected str, got 0.3'),
    *[(f'mlip-fmax-{value!r}', W, {'mlip': {**MLIP, 'fmax': value}}, 'mlip.fmax',
       f'must be a finite number > 0, got {float(value)!r}')
      for value in (0, 0.0, -0.01, float('nan'), float('inf'))],
    ('mlip-fmax-str', W, {'mlip': {**MLIP, 'fmax': '0.01'}}, 'mlip.fmax', "expected float, got '0.01'"),
    ('mlip-fmax-bool', W, {'mlip': {**MLIP, 'fmax': True}}, 'mlip.fmax', 'expected float, got True'),
    *[(f'mlip-maxsteps-{value!r}', W, {'mlip': {**MLIP, 'maxsteps': value}}, 'mlip.maxsteps',
       f'must be >= 1, got {value}') for value in (0, -5)],
    ('mlip-maxsteps-float', W, {'mlip': {**MLIP, 'maxsteps': 500.0}}, 'mlip.maxsteps',
     'expected int, got 500.0'),
    ('mlip-maxsteps-bool', W, {'mlip': {**MLIP, 'maxsteps': True}}, 'mlip.maxsteps',
     'expected int, got True'),
    *[(f'mlip-key-{key}', W, {'mlip': {**MLIP, key: 'x'}}, f'mlip.{key}',
       'allowed keys: type, path, kwargs, version, fmax, maxsteps')
      for key in ('device', 'backend', 'head', 'default_dtype', 'model')],
    ('mlip-scalar', W, {'mlip': 'MACE'}, 'mlip', 'expected a section'),
    # Of the MLIP engines only mlip-torchsim runs the calculations of a workflow.
    ('engine-mlip', W, {'interface.engine': 'mlip-lammps'}, 'interface.engine',
     "'mlip-lammps' is not allowed"),
]


@pytest.mark.parametrize('base, edits, path, message', [case[1:] for case in ERRORS],
                         ids=[case[0] for case in ERRORS])
def test_validation_error(base, edits, path, message):
    with pytest.raises(SettingsError) as error:
        settings_from_dict(edited(base, edits))
    assert error.value.path == path
    assert message in error.value.message


def test_case_ids_unique():
    for cases in (ERRORS, ACCEPTED):
        ids = [case[0] for case in cases]
        assert len(ids) == len(set(ids))
