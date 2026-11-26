#!/usr/bin/env python3
"""Bootstrap a fresh internal Bambuddy with a read-only PrintLab credential.

Uses public v1.2.5.7 HTTP APIs only; no database edits or printer operations.
Auth must be enabled: Bambuddy deliberately bypasses API-key scopes otherwise.
Sources: backend/app/{api/routes/auth.py,api/routes/api_keys.py,
schemas/api_key.py,core/auth.py} in https://github.com/maziggy/bambuddy/tree/v1.2.5.7
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path
import secrets
import tempfile
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


KEY_NAME = 'PrintLab read-only'
SCOPES = {
    'can_read_status': True,
    'can_queue': False,
    'can_control_printer': False,
    'can_manage_library': False,
    'can_manage_inventory': False,
    'can_manage_maintenance': False,
    'can_manage_archives': False,
    'can_manage_projects': False,
    'can_access_cloud': False,
    'can_update_energy_cost': False,
    'can_send_notifications': False,
}


class BootstrapError(RuntimeError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, file, code, message, headers, new_url):
        return None


class API:
    def __init__(self, url):
        parsed = urlsplit(url)
        if (parsed.scheme not in {'http', 'https'} or not parsed.hostname
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or parsed.path not in {'', '/'}):
            raise BootstrapError('Use a bare Bambuddy HTTP(S) service URL without credentials')
        self.base = url.rstrip('/') + '/api/v1/'
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def request(self, method, path, body=None, *, bearer=None, key=None, expected=200):
        headers = {'Accept': 'application/json'}
        if bearer:
            headers['Authorization'] = 'Bearer ' + bearer
        if key:
            headers['X-API-Key'] = key
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers['Content-Type'] = 'application/json'
        request = Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with self.opener.open(request, timeout=30) as response:
                status, payload = response.status, response.read()
        except HTTPError as error:
            status, payload = error.code, error.read()
        if status != expected:
            # Never include a response body, credential, JWT, or request payload.
            raise BootstrapError(f'{method} {path}: HTTP {status}, expected {expected}')
        return json.loads(payload) if payload else None


def load_private(path):
    if path.is_symlink():
        raise BootstrapError(f'Refusing credential-file symlink: {path.name}')
    return json.loads(path.read_text()) if path.exists() else {}


def save_private(path, value):
    if path.is_symlink():
        raise BootstrapError(f'Refusing credential-file symlink: {path.name}')
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix='.bootstrap-', dir=path.parent)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, 'w') as stream:
            json.dump(value, stream, indent=2)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def verify_scopes(record):
    if any(record.get(name) is not value for name, value in SCOPES.items()):
        raise BootstrapError('Existing key permissions differ from the required read-only scopes')
    if any(value is True for name, value in record.items() if name.startswith('can_') and name not in SCOPES):
        raise BootstrapError('Existing key has an unknown enabled capability')
    if record.get('enabled') is not True:
        raise BootstrapError('The read-only key is disabled')


def bootstrap(api, admin_file, credentials_file, *, apply=False):
    status = api.request('GET', 'auth/status')
    if not apply:
        return {'dry_run': True, 'auth_enabled': status.get('auth_enabled'),
                'requires_setup': status.get('requires_setup'),
                'planned_key_name': KEY_NAME, 'planned_scopes': SCOPES,
                'printer_configuration_changed': False, 'printed': False}

    admin = load_private(admin_file)
    credentials = load_private(credentials_file)
    if status.get('auth_enabled') is not True:
        if status.get('requires_setup') is not True:
            raise BootstrapError('Existing auth-disabled installation requires manual review; no changes made')
        if not admin:
            admin = {'username': 'printlab-admin', 'password': 'Pl9!' + secrets.token_urlsafe(40)}
            # Save before the request so an interrupted successful setup is recoverable.
            save_private(admin_file, admin)
        result = api.request('POST', 'auth/setup', {
            'auth_enabled': True, 'admin_username': admin['username'],
            'admin_password': admin['password'],
        })
        if result.get('auth_enabled') is not True or result.get('admin_created') is not True:
            raise BootstrapError('Unexpected setup state; retain saved credentials and inspect before retrying')
    if not admin.get('username') or not admin.get('password'):
        raise BootstrapError('Authentication is enabled but bootstrap admin credentials are unavailable')

    login = api.request('POST', 'auth/login', {'username': admin['username'], 'password': admin['password']})
    token = login.get('access_token')
    if not token or login.get('requires_2fa'):
        raise BootstrapError('Administrator login requires manual completion')
    if credentials.get('read_api_key'):
        key_id = credentials.get('read_api_key_id')
        if not isinstance(key_id, int):
            raise BootstrapError('Existing read key lacks its bootstrap ID; refusing to rotate or overwrite it')
        metadata = api.request('GET', f'api-keys/{key_id}', bearer=token)
        verify_scopes(metadata)
        created = False
    else:
        existing = api.request('GET', 'api-keys/', bearer=token)
        if any(row.get('name') == KEY_NAME for row in existing):
            raise BootstrapError('Named key already exists without a saved secret; reconcile it before retrying')
        metadata = api.request('POST', 'api-keys/', {
            'name': KEY_NAME, **SCOPES, 'printer_ids': None, 'expires_at': None,
        }, bearer=token)
        # Persist before later verification; do not silently create a replacement on retry.
        credentials.update(read_api_key=metadata['key'], read_api_key_id=metadata['id'])
        credentials.setdefault('write_api_key', '')
        save_private(credentials_file, credentials)
        verify_scopes(metadata)
        created = True

    key = credentials['read_api_key']
    # These probes are all GETs. No device, spool, queue, or print is created.
    inventory = api.request('GET', 'inventory/spools', key=key)
    if not isinstance(inventory, list):
        raise BootstrapError('Unexpected inventory API response; connectivity was not accepted')
    api.request('GET', 'api-keys/', key=key, expected=403)
    api.request('GET', 'inventory/spools', expected=401)
    status = api.request('GET', 'auth/status')
    if status.get('auth_enabled') is not True:
        raise BootstrapError('Authentication is no longer enabled')
    return {'ok': True, 'auth_enabled': True, 'read_key_created': created,
            'inventory_readable': True, 'inventory_count': len(inventory),
            'key_administration_denied': True, 'anonymous_inventory_denied': True,
            'printer_configuration_changed': False, 'printed': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', required=True)
    parser.add_argument('--admin-file', required=True, type=Path,
                        help='Private administrator recovery file; keep outside the workbench mount when possible')
    parser.add_argument('--credentials-file', required=True, type=Path,
                        help='PrintLab Runtime/private/bambuddy.json')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    try:
        api = API(args.url)
        if args.apply:
            args.admin_file.parent.mkdir(parents=True, exist_ok=True)
            with (args.admin_file.parent / '.printlab-bootstrap.lock').open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                result = bootstrap(api, args.admin_file, args.credentials_file, apply=True)
        else:
            result = bootstrap(api, args.admin_file, args.credentials_file)
        print(json.dumps(result, indent=2))
    except BootstrapError as error:
        raise SystemExit(str(error)) from None
    except (OSError, ValueError, KeyError):
        # Do not emit exception bodies from HTTP/JSON libraries that may hold secrets.
        raise SystemExit('Bambuddy bootstrap failed; credentials were retained. Inspect service state before retrying.') from None


if __name__ == '__main__':
    main()
