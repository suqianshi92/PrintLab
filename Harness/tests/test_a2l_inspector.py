"""Run the real attributed A2L extension, without network or device credentials."""
import json
import zipfile
import pytest
from printlab import core, inspection


def artifact(tmp_path, command='G1 X320 Y310 Z0.2 E1'):
    path = tmp_path / 'synthetic.gcode.3mf'
    settings = {'printer_model': 'Bambu Lab A2L', 'nozzle_diameter': ['0.4'],
                'nozzle_type': ['hardened_steel'], 'filament_type': ['PLA'],
                'physical_extruder_map': ['0'], 'filament_map': ['1']}
    gcode = ('; synthetic; never print\nM109 S220\nM140 S65\n'
             'G390.7 M6 G6 C3\nM975 S1 R1 M1\nSYNC R0 T120\n'
             f'{command}\nM104 S0\nM140 S0\n')
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('Metadata/project_settings.config', json.dumps(settings))
        z.writestr('Metadata/plate_1.gcode', gcode)
    return {'artifact': path.name, 'artifact_sha256': core.digest(path), 'plate': 1}


@pytest.mark.parametrize('command', ['G1 X320 Y310 Z0.2 E1', 'G390.7 M6 G4 C3', 'M104 T0 S220 N0 W'])
def test_a2l_retains_own_identity_and_extension_provenance(tmp_path, command):
    result = inspection.inspect(tmp_path, artifact(tmp_path, command))
    assert result['ok'] and not result['executed']
    assert result['receipt']['selection']['bambu_model'] == 'a2l'
    assert result['receipt']['printlab_extension']['version'] == 'printlab-a2l-2'
    assert result['inspection']['nozzleDiameters'] == [.4]


@pytest.mark.parametrize('command', [
    'M104 T0 S301 N0 W', 'M104 T0 S220 N1 W', 'M104 T0 S220 N0 W M104 S400',
    'M104 S301', 'M140 S81',
    'G390.7 M6 G6 C3 M104 S400', 'G390.7 M6 G6 C99',
    'M975 S1 R1 M104 S400', 'SYNC R1 T120',
])
def test_a2l_rejects_limits_and_unrecognised_vendor_forms(tmp_path, command):
    with pytest.raises(core.WorkflowError):
        inspection.inspect(tmp_path, artifact(tmp_path, command))
