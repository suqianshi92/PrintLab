"""Bambuddy bootstrap scope and interrupted-initialization guards; no live service."""
import importlib.util
import json
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('bambuddy_bootstrap', SOURCE / 'deploy/linux/bootstrap_bambuddy.py')
bootstrap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bootstrap)


class FreshAPI:
    def __init__(self):
        self.auth = False
        self.keys = []
        self.calls = []

    def request(self, method, path, body=None, **kwargs):
        self.calls.append((method, path))
        if path == 'auth/status':
            return {'auth_enabled': self.auth, 'requires_setup': not self.auth}
        if path == 'auth/setup':
            assert body['auth_enabled'] is True
            assert len(body['admin_password']) > 40
            self.auth = True
            return {'auth_enabled': True, 'admin_created': True}
        if path == 'auth/login':
            return {'access_token': 'synthetic-admin-token'}
        if path == 'api-keys/' and method == 'POST':
            assert body['can_read_status'] is True
            assert all(value is False for name, value in body.items()
                       if name.startswith('can_') and name != 'can_read_status')
            row = {**body, 'id': 1, 'key': 'synthetic-read-key', 'enabled': True}
            self.keys.append(row)
            return row
        if path == 'api-keys/' and kwargs.get('key'):
            assert kwargs['expected'] == 403
            return {'detail': 'forbidden'}
        if path == 'api-keys/':
            return self.keys
        if path == 'api-keys/1':
            return self.keys[0]
        if path == 'inventory/spools':
            if not kwargs.get('key'):
                assert kwargs['expected'] == 401
                return {'detail': 'authentication required'}
            return []
        pytest.fail(f'Unexpected API operation: {method} {path}')


def test_fresh_bootstrap_is_read_only_idempotent_and_secret_free(tmp_path):
    api = FreshAPI()
    admin, credentials = tmp_path / 'admin.json', tmp_path / 'bambuddy.json'
    result = bootstrap.bootstrap(api, admin, credentials, apply=True)
    assert result['ok'] and result['read_key_created']
    assert result['inventory_readable'] and result['inventory_count'] == 0
    assert result['printer_configuration_changed'] is False and result['printed'] is False
    saved = json.loads(credentials.read_text())
    assert saved['write_api_key'] == ''
    assert saved['read_api_key'] == 'synthetic-read-key'
    assert credentials.stat().st_mode & 0o777 == 0o600
    assert admin.stat().st_mode & 0o777 == 0o600
    again = bootstrap.bootstrap(api, admin, credentials, apply=True)
    assert again['read_key_created'] is False
    assert api.calls.count(('POST', 'auth/setup')) == 1
    assert api.calls.count(('POST', 'api-keys/')) == 1
    output = json.dumps([result, again])
    assert saved['read_api_key'] not in output
    assert json.loads(admin.read_text())['password'] not in output


def test_dry_run_creates_no_files_or_api_mutations(tmp_path):
    api = FreshAPI()
    result = bootstrap.bootstrap(api, tmp_path / 'admin.json', tmp_path / 'bambuddy.json')
    assert result['dry_run']
    assert not list(tmp_path.iterdir())
    assert api.calls == [('GET', 'auth/status')]


def test_lost_key_secret_does_not_create_duplicate(tmp_path):
    api = FreshAPI()
    admin, credentials = tmp_path / 'admin.json', tmp_path / 'bambuddy.json'
    bootstrap.bootstrap(api, admin, credentials, apply=True)
    credentials.unlink()
    with pytest.raises(bootstrap.BootstrapError, match='already exists'):
        bootstrap.bootstrap(api, admin, credentials, apply=True)
    assert api.calls.count(('POST', 'api-keys/')) == 1


def test_existing_key_cannot_silently_gain_write_access(tmp_path):
    api = FreshAPI()
    admin, credentials = tmp_path / 'admin.json', tmp_path / 'bambuddy.json'
    bootstrap.bootstrap(api, admin, credentials, apply=True)
    api.keys[0]['can_queue'] = True
    with pytest.raises(bootstrap.BootstrapError, match='permissions differ'):
        bootstrap.bootstrap(api, admin, credentials, apply=True)


def test_configured_auth_disabled_installation_is_not_changed(tmp_path):
    class ExistingAPI:
        def request(self, method, path):
            assert (method, path) == ('GET', 'auth/status')
            return {'auth_enabled': False, 'requires_setup': False}
    with pytest.raises(bootstrap.BootstrapError, match='manual review'):
        bootstrap.bootstrap(ExistingAPI(), tmp_path / 'admin.json', tmp_path / 'bambuddy.json', apply=True)
    assert not list(tmp_path.iterdir())
