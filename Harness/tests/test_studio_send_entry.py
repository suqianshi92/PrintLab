"""Offline route selection and CLI safety; never launch Studio or contact a printer."""
import copy
import plistlib
from unittest.mock import patch

import pytest
from printlab import cli, core, studio_bridge as bridge


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    monkeypatch.setattr(bridge.sys, 'platform', 'darwin')
    bundle = tmp_path / 'Studio.app'
    (bundle / 'Contents').mkdir(parents=True)
    (bundle / 'Contents/Info.plist').write_bytes(plistlib.dumps({'CFBundleShortVersionString': bridge.STUDIO_VERSION}))
    monkeypatch.setattr(bridge, 'BUNDLE', str(bundle))
    jd = tmp_path / 'job'
    job = {'id':'J1','plate':1,'mapping':{'transport':'bambu_studio','use_ams':True,
        'ams_mapping':[1], 'extruder_mapping':[1], 'filament_types':['PLA']},
        'curr_bed_type':'Textured PEI Plate','sliced_printer_model':'Bambu Lab X2D'}
    core.write_json(jd / 'job.json', job)
    monkeypatch.setattr(core, 'job_path', lambda *a: jd)
    def forbidden(*a, **kw):
        raise AssertionError('diagnosis must not launch helper or contact printer')
    monkeypatch.setattr(bridge, '_run', forbidden)
    monkeypatch.setattr(bridge.bambuddy, 'Client', forbidden)
    return jd, job, bundle


def test_default_send_only_diagnoses(env):
    with patch.object(bridge, 'dispatch') as dispatch:
        result = bridge.send_approved('P1', 'J1')
    dispatch.assert_not_called()
    assert result['static_compatible'] and not result['live_readiness_checked']
    assert not result['command_sent'] and not result['headless']


def test_current_upgrade_and_dual_material_are_reported_together(env):
    jd, job, bundle = env
    (bundle / 'Contents/Info.plist').write_bytes(plistlib.dumps({'CFBundleShortVersionString':'02.09.01.70'}))
    job['mapping'].update(ams_mapping=[1,255], extruder_mapping=[1,0], filament_types=['PLA','PLA'])
    core.write_json(jd / 'job.json', job)
    result = bridge.diagnose('P1','J1')
    assert not result['static_compatible']
    assert '02.09.01.70' in result['message'] and '单主料' in result['message']
    with patch.object(bridge,'dispatch') as dispatch:
        with pytest.raises(bridge.BeforeSendError):
            bridge.send_approved('P1','J1',execute=True)
        dispatch.assert_not_called()


@pytest.mark.parametrize('marker', ['dispatch.json','studio-send-claimed.json','HOLD-DO-NOT-PRINT.md'])
def test_existing_send_or_hold_never_enters_helper(env, marker):
    jd, _, _ = env
    (jd / marker).write_text('{}')
    with patch.object(bridge, 'dispatch') as dispatch:
        with pytest.raises(bridge.BeforeSendError):
            bridge.send_approved('P1','J1',execute=True)
        dispatch.assert_not_called()


def test_execution_uses_existing_dispatch_and_does_not_make_approval(env):
    with patch.object(bridge, 'dispatch', return_value={'command_sent': True}) as dispatch, patch.object(core,'approve') as approve:
        assert bridge.send_approved('P1','J1',execute=True)['command_sent']
    dispatch.assert_called_once_with('P1','J1')
    approve.assert_not_called()


def test_existing_preflight_rejection_stops_before_gui(env):
    with patch.object(bridge.official,'submit',side_effect=core.WorkflowError('approval expired')) as preflight, patch.object(bridge,'_open_prepared') as opened:
        with pytest.raises(bridge.BeforeSendError, match='approval expired'):
            bridge.send_approved('P1','J1',execute=True)
        preflight.assert_called_once_with('P1','J1',execute=False)
        opened.assert_not_called()


@pytest.mark.parametrize('args', [
    ['send','--execute'],
    ['diagnose','--project','P1'],
    ['capability','--job','J1'],
    ['diagnose','--execute'],
])
def test_cli_rejects_incomplete_or_wrong_execution_args(env,args,capsys):
    with patch.object(bridge,'dispatch') as dispatch:
        assert cli.main(['studio-bridge']+args) != 0
        dispatch.assert_not_called()


def test_cli_default_send_is_offline(env,capsys):
    with patch.object(bridge,'dispatch') as dispatch:
        assert cli.main(['studio-bridge','send','--project','P1','--job','J1']) == 0
        dispatch.assert_not_called()
    assert 'static_compatible' in capsys.readouterr().out
