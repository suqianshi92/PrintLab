"""No device or GUI. Studio counters are rounded and do not identify a job."""
import importlib.util
from pathlib import Path

import pytest

from printlab import core, linux_studio as studio

spec = importlib.util.spec_from_file_location('studio_dialog', Path(__file__).parents[1]/'studio_dialog.py')
ui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui)


def estimates(duration):
    return studio.slice_estimates('; BambuStudio\n; model printing time: 1m 0s; total estimated time: '
                                  + duration + '\n; total filament weight [g] : 90.93\n')


@pytest.mark.parametrize('exact,display,seconds', [
    ('1h 0m 0s', '1h0m', 3600), ('8h 35m 29s', '8h35m', 30929), ('8h 35m 30s', '8h36m', 30930),
    ('8h 35m 40s', '8h36m', 30940), ('8h 59m 59s', '9h0m', 32399), ('23h 59m 30s', '1d0h0m', 86370),
    ('1d 23h 59m 31s', '2d0h0m', 172771), ('1d 0h 10m 3s', '1d0h10m', 87003),
    ('8h 35m 40s', '8h35m', 30940), ('8h 35m 40s', '8h35m40s', 30940),
    ('59m 59s', '1h0m', 3599), ('24h 0m 1s', '1d0h0m', 86401), ('29m57s', '29m 57s', 1797),
    ('1 h 0 m', '1h1m', 3600), ('1h', None, 3600), ('1h', '1 小时', 3600),
])
def test_display_is_not_identity(exact, display, seconds):
    proof = dict(duration=display, weight='90,9 g', gcode_sha256='abc')
    values = estimates(exact)
    studio.check_display(proof, values)
    assert values['prediction_seconds'] == seconds and values['weight_grams'] == 90.93
    assert ui.dialog_identity(proof) == studio.dialog_identity(proof) == dict(gcode_sha256='abc')


@pytest.mark.parametrize('display', [dict(duration='8h37m'), dict(weight='93 g')])
def test_wrong_slice_blocks(display):
    with pytest.raises(core.WorkflowError):
        studio.check_display(display, estimates('8h 35m 40s'))


@pytest.mark.parametrize('bad', ['', '0m', '1h 2h', '3m junk', '-1h'])
def test_invalid_header(bad):
    with pytest.raises(core.WorkflowError):
        estimates(bad)
