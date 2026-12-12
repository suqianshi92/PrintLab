"""Exercise only the disposable CI wrapper. No Studio or printer is needed."""
import importlib.util
from pathlib import Path
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock
import pytest


@pytest.fixture
def probe(tmp_path, monkeypatch):
    path = Path(__file__).resolve().parents[2]/'scripts/verify_studio_install.py'
    spec = importlib.util.spec_from_file_location('offline_studio', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.ROOT = tmp_path
    module.sys = SimpleNamespace(platform='win32')
    monkeypatch.setenv('GITHUB_ACTIONS', 'true')
    root = tmp_path/'P1S'
    output = tmp_path/'Runtime/verification/P1S'
    root.mkdir()
    output.mkdir(parents=True)
    return module, (root, 'studio', 'profiles', output, [('machine', 'P1S')])


def test_isolated_timeout(probe):
    mod, args = probe
    timeout = subprocess.TimeoutExpired(['studio', '--slice'], 180)
    mod.slice_probe = Mock(side_effect=[timeout, {'verified': True}, timeout])
    result = mod.verify_probe(*args)
    assert result['verified'] and result['recovered_offline_timeout']['stage'] == 'slice'
    retry = mod.slice_probe.call_args.args
    assert retry[0] != args[0] and retry[3] != args[3] and retry[4] == args[4]
    with pytest.raises(subprocess.TimeoutExpired):
        mod.verify_probe(*args)
    assert mod.slice_probe.call_count == 3


@pytest.mark.parametrize('platform,ci,error', [
    ('darwin', 'true', subprocess.TimeoutExpired(['studio'], 180)),
    ('win32', 'false', subprocess.TimeoutExpired(['studio'], 180)),
    ('win32', 'true', subprocess.CalledProcessError(1, ['studio'])),
    ('win32', 'true', AssertionError('archive mismatch'))])
def test_no_retry(probe, monkeypatch, platform, ci, error):
    mod, args = probe
    mod.sys = SimpleNamespace(platform=platform)
    monkeypatch.setenv('GITHUB_ACTIONS', ci)
    mod.slice_probe = Mock(side_effect=error)
    with pytest.raises(type(error)):
        mod.verify_probe(*args)
    assert mod.slice_probe.call_count == 1
