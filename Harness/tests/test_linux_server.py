"""External-workspace initialization, server binds and HTTPS proxy boundaries."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request

import pytest
from fastapi.testclient import TestClient

from printlab import core, platforms, workspace
from printlab.api import app

SOURCE = Path(__file__).resolve().parents[2]


def initialize(path, **extra):
    environment = {**os.environ, 'PYTHONPATH': str(SOURCE / 'Harness'),
                   'PRINTLAB_ROOT': str(path), **extra}
    subprocess.run([sys.executable, str(SOURCE / 'scripts/init_workspace.py')],
                   env=environment, check=True, capture_output=True, timeout=20)
    return environment


def test_external_workspace_init_and_real_cli(tmp_path):
    environment = initialize(tmp_path, PRINTLAB_CAD_PYTHON='/opt/cadquery-venv/bin/python',
                             PRINTLAB_BAMBUDDY_URL='http://bambuddy:8000',
                             PRINTLAB_BAMBUDDY_PUBLIC_URL='',
                             PRINTLAB_STUDIO_URL='https://printlab.home.wt')
    cfg = json.loads((tmp_path / 'Runtime/config.json').read_text())
    assert cfg['cad_python'] == '/opt/cadquery-venv/bin/python'
    assert cfg['bambuddy_url'] == 'http://bambuddy:8000'
    assert cfg['bambuddy_public_url'] == ''
    assert cfg['studio_url'] == 'https://printlab.home.wt'
    assert cfg['printer_id'] is None
    assert not (tmp_path / 'Harness').exists()
    assert not (tmp_path / 'config').exists()
    assert not (tmp_path / 'Templates').exists()
    device = json.loads((tmp_path / 'Library/Devices/X2D/device.json').read_text())
    assert device['model'] is None and device['verification_status'] == 'unconfigured'
    for name in ('AGENTS.md', 'Context/workflow.md', 'docs/PRINTING.md'):
        assert (tmp_path / name).is_file()
    command = [sys.executable, '-m', 'printlab.cli']
    context = subprocess.check_output([*command, 'context'], env=environment, timeout=20)
    assert json.loads(context)['missing'] == []
    created = subprocess.check_output([*command, 'new', 'Server fixture'], env=environment, timeout=20)
    project = json.loads(created)
    directory = tmp_path / 'Project' / f"{project['id']}-{project['slug']}"
    assert (directory / 'Review/team.md').is_file()
    (tmp_path / 'Context/workflow.md').write_text('User workflow')
    (tmp_path / 'Runtime/config.json').write_text('{"printer_id": 42}')
    initialize(tmp_path)
    assert (tmp_path / 'Context/workflow.md').read_text() == 'User workflow'
    assert json.loads((tmp_path / 'Runtime/config.json').read_text()) == {'printer_id': 42}


def test_separate_runtime_does_not_relax_public_file_boundary(tmp_path, monkeypatch):
    root = tmp_path / 'workspace'
    state = tmp_path / 'state'
    root.mkdir()
    state.mkdir()
    (root / 'Runtime').symlink_to(state, target_is_directory=True)
    monkeypatch.setattr(core, 'ROOT', root)
    core.write_json(state / 'config.json', {'bambuddy_url': 'http://bambuddy:8000', 'printer_id': None})
    initial = workspace.connection()
    configured = workspace.configure_connection('http://bambuddy:8000', 1, initial['sha256'])
    assert configured['printer_id'] == 1
    with pytest.raises(core.WorkflowError, match='Symbolic links'):
        core.safe_path(root, 'Runtime/config.json')
    assert TestClient(app).get('/api/documents/Runtime/config.json').status_code == 404


def test_external_workspace_project_deletion_through_https_proxy(tmp_path, monkeypatch):
    root = tmp_path / 'workspace'
    origin = 'https://printlab.home.wt'
    initialize(root, PRINTLAB_STUDIO_URL=origin)
    monkeypatch.setattr(core, 'ROOT', root)
    assert not (root / 'Runtime').is_symlink()
    assert not (root / 'Harness').exists()
    keep = core.new_project('Keep')
    target = core.new_project('Disposable deletion fixture')
    target_path = core.project_path(target['id'])
    configuration = (root / 'Runtime/config.json').read_bytes()
    # NPM terminates HTTPS and forwards HTTP with the original Host header.
    client = TestClient(app, base_url='http://printlab.home.wt')
    session = client.get('/api/prepared/session', headers={'Origin': origin})
    assert 'Secure' in session.headers['set-cookie']
    headers = {'Origin': origin, 'X-PrintLab-CSRF': session.json()['csrf_token'],
               'Cookie': 'printlab_session=' + session.cookies['printlab_session']}
    response = client.request('DELETE', '/api/projects/' + target['id'],
                              headers=headers, json={'confirm_id': target['id']})
    assert response.status_code == 200, response.text
    assert response.json() == {'deleted': True, 'project_id': target['id']}
    assert not target_path.exists()
    assert core.project_path(keep['id']).is_dir()
    assert (root / 'Runtime/config.json').read_bytes() == configuration
    assert int(core.new_project('Next')['id'][1:]) > int(target['id'][1:])


def test_https_proxy_origin_and_secure_cookie_without_trusting_forwarded_headers(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    core.write_json(tmp_path / 'Runtime/config.json', {'studio_url': 'https://printlab.home.wt'})
    # Actual backend traffic is HTTP. NPM keeps the browser Host header.
    client = TestClient(app, base_url='http://printlab.home.wt')
    response = client.get('/api/prepared/session', headers={'Origin': 'https://printlab.home.wt'})
    assert response.status_code == 200
    assert 'Secure' in response.headers['set-cookie']
    assert 'HttpOnly' in response.headers['set-cookie']
    for origin in ('http://printlab.home.wt', 'https://evil.example'):
        assert client.get('/api/prepared/session', headers={'Origin': origin}).status_code == 403
    assert client.get('/api/prepared/session', headers={
        'Host': 'evil.example', 'X-Forwarded-Host': 'printlab.home.wt',
        'X-Forwarded-Proto': 'https', 'Origin': 'https://printlab.home.wt',
    }).status_code == 403
    assert client.get('/api/prepared/session', headers={'Sec-Fetch-Site': 'cross-site'}).status_code == 403


def test_internal_bambuddy_address_has_no_browser_link(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    core.write_json(tmp_path / 'Runtime/config.json', {
        'bambuddy_url': 'http://bambuddy:8000', 'bambuddy_public_url': '', 'printer_id': None,
    })
    assert TestClient(app).get('/api/overview').json()['bambuddy_url'] == ''


def test_explicit_server_bind_reads_external_workspace(tmp_path):
    environment = initialize(tmp_path)
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    process = subprocess.Popen([sys.executable, str(SOURCE / 'Harness/serve.py'), 'studio',
                                '--host', '0.0.0.0', '--port', str(port)], env=environment,
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        for _ in range(80):
            if process.poll() is not None:
                pytest.fail(process.stderr.read())
            try:
                with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/device', timeout=1) as response:
                    assert json.load(response)['state'] == 'unconfigured'
                break
            except OSError:
                time.sleep(.1)
        else:
            pytest.fail('Server did not become ready')
    finally:
        process.terminate()
        process.wait(timeout=10)


def test_linux_defaults_do_not_use_mac_paths(monkeypatch):
    monkeypatch.setattr(platforms.sys, 'platform', 'linux')
    monkeypatch.setattr(platforms.shutil, 'which', lambda name: {'blender': '/opt/bin/blender', 'bambu-studio': '/opt/bin/bambu-studio'}.get(name))
    defaults = platforms.tool_defaults()
    assert defaults['blender_path'] == '/opt/bin/blender'
    assert defaults['slicer_path'] == '/opt/bin/bambu-studio'
    assert not defaults['slicer_profiles_path'].startswith('/Applications/')
