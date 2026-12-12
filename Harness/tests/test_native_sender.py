"""Unit tests for the X2D native eMMC workbench sender (offline, no printer calls)."""
import json
from pathlib import Path
import pytest
from printlab import core, native_sender, workbench


def _setup_native_workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    (tmp_path / 'Harness').mkdir(parents=True)
    node = tmp_path / 'node'
    helper = tmp_path / 'bambu-native-print'
    node.write_text('#!/bin/sh\n')
    helper.write_text('#!/bin/sh\n')
    (tmp_path / 'Harness/native-client.mjs').write_text('// stub\n')
    core.write_json(tmp_path / 'Harness/native-toolchain.json', {
        'node': {'path': str(node)},
        'helper_path': str(helper),
    })
    core.new_project('Native sender test')
    p = core.project_path('P001')
    jd = p / 'Print/Jtest'
    jd.mkdir(parents=True)
    core.write_json(jd / 'job.json', {
        'id': 'Jtest',
        'sliced_printer_model': 'Bambu Lab X2D',
        'project_id': 'P001',
        'mapping': {'transport': 'bambu_native'},
    })
    return p, jd


def _report(*, dev_mode=True, state='IDLE', hms_blocked=False):
    checks = [{'id': 'diagnostics', 'status': 'blocked' if hms_blocked else 'pass'}]
    return {
        'project_id': 'P001',
        'job_id': 'Jtest',
        'device': {'state': state},
        'transport': {'kind': 'bambu_native', 'developer_mode': dev_mode},
        'checks': checks,
    }


def test_native_sender_capability_passes_when_dev_mode_and_no_hms(tmp_path, monkeypatch):
    _setup_native_workspace(tmp_path, monkeypatch)
    cap = workbench.capability(_report(dev_mode=True, state='IDLE', hms_blocked=False))
    assert cap['available'] is True
    assert cap['kind'] == 'bambu_native'


def test_native_sender_capability_blocks_when_dev_mode_off_or_hms_active(tmp_path, monkeypatch):
    _setup_native_workspace(tmp_path, monkeypatch)
    cap_off = workbench.capability(_report(dev_mode=False, state='IDLE', hms_blocked=False))
    assert cap_off['available'] is False
    assert any('开发者模式' in b for b in cap_off['blockers'])

    cap_hms = workbench.capability(_report(dev_mode=True, state='IDLE', hms_blocked=True))
    assert cap_hms['available'] is False
    assert any('HMS' in b for b in cap_hms['blockers'])


def test_native_sender_dispatch_raises_before_send_if_no_receipt(tmp_path, monkeypatch):
    _setup_native_workspace(tmp_path, monkeypatch)
    from printlab import native, studio_bridge
    monkeypatch.setattr(native, 'submit', lambda *a, **k: (_ for _ in ()).throw(core.WorkflowError('preflight failed')))
    with pytest.raises(studio_bridge.BeforeSendError, match='preflight failed'):
        native_sender.dispatch('P001', 'Jtest')
