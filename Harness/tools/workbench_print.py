#!/usr/bin/env python3
"""Native workbench client. Default: check only. No printer credentials or GUI."""
import argparse
import datetime as dt
import json
from pathlib import Path
import re
import time
from urllib.parse import urlsplit
import uuid

import httpx

SECRET_KEYS = {'csrf_token', 'check_token', 'owner', 'cookie', 'access_code', 'password', 'token'}


def public(value):
    if isinstance(value, dict):
        return {k: public(v) for k, v in value.items() if k.lower() not in SECRET_KEYS}
    if isinstance(value, list):
        return [public(v) for v in value]
    return value


def run(client, pid, jid, *, execute=False, plate_clear=False, timeout=600, sleep=time.sleep):
    if execute and not plate_clear:
        raise ValueError('--execute requires a fresh --plate-clear confirmation')
    if not re.fullmatch(r'P\d{3,}', pid) or not re.fullmatch(r'J[A-Za-z0-9_-]+', jid):
        raise ValueError('Invalid project/job identifier')
    receipt = {'project_id': pid, 'job_id': jid, 'mode': 'execute' if execute else 'check-only',
               'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'start_called': False}
    session = client.get('/api/prepared/session')
    session.raise_for_status()
    client.headers['X-PrintLab-CSRF'] = session.json()['csrf_token']
    receipt['session_status'] = session.status_code
    response = client.post(f'/api/prepared/{pid}/{jid}/check')
    receipt['check_status'] = response.status_code
    receipt['check'] = public(response.json())
    if response.is_error:
        receipt['outcome'] = 'check_rejected'
        return receipt
    check = response.json()
    if not execute:
        receipt['outcome'] = 'checked_ready' if check.get('ready') is True else 'checked_blocked'
        return receipt
    checks = check.get('checks', [])
    expires = dt.datetime.fromisoformat(check.get('expires_at') or '1970-01-01T00:00:00+00:00')
    if (check.get('project_id') != pid or check.get('job_id') != jid
            or check.get('transport', {}).get('kind') != 'bambu_native'
            or check.get('ready') is not True or check.get('blockers') != []
            or not checks or any(x.get('status') != 'pass' for x in checks)
            or not check.get('check_token') or expires.tzinfo is None
            or expires <= dt.datetime.now(dt.timezone.utc)):
        receipt['outcome'] = 'start_blocked'
        return receipt
    request_id = str(uuid.uuid4())
    receipt.update(start_called=True, request_id=request_id)
    # Never retry a start request: a timeout can mean dispatch already happened.
    try:
        response = client.post(f'/api/prepared/{pid}/{jid}/start', json={
            'check_token': check['check_token'], 'request_id': request_id, 'plate_clear': True})
        receipt['start_status'] = response.status_code
        receipt['operation'] = public(response.json())
        if response.is_error:
            receipt['outcome'] = 'start_rejected'
            return receipt
        opid = response.json()['id']
        if not re.fullmatch(r'[a-f0-9]{32}', opid):
            raise ValueError('Invalid operation receipt')
        deadline = time.monotonic() + timeout
        while receipt['operation'].get('state') not in {'observed', 'blocked', 'unknown'}:
            if time.monotonic() >= deadline:
                receipt['outcome'] = 'observation_timeout_do_not_resend'
                return receipt
            sleep(2)
            response = client.get(f'/api/prepared/operations/{opid}')
            response.raise_for_status()
            receipt['operation'] = public(response.json())
        receipt['outcome'] = receipt['operation']['state']
    except (httpx.HTTPError, ValueError, KeyError):
        receipt['outcome'] = 'dispatch_unknown_do_not_resend'
    return receipt


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('project'); p.add_argument('job')
    p.add_argument('--url', default='http://127.0.0.1:8018')
    modes = p.add_mutually_exclusive_group()
    modes.add_argument('--check-only', action='store_true')
    modes.add_argument('--execute', action='store_true')
    p.add_argument('--plate-clear', action='store_true')
    p.add_argument('--output', type=Path)
    p.add_argument('--poll-timeout', type=float, default=600)
    a = p.parse_args(argv)
    origin = urlsplit(a.url)
    if (origin.scheme not in {'http', 'https'} or not origin.hostname or origin.username
            or origin.password or origin.path not in {'', '/'} or origin.query or origin.fragment):
        p.error('--url must be a workbench origin without credentials or path')
    if a.execute and not a.plate_clear:
        p.error('--execute requires --plate-clear for this specific run')
    base = f'{origin.scheme}://{origin.netloc}'
    with httpx.Client(base_url=base, headers={'Origin': base}, timeout=120,
                      follow_redirects=False, trust_env=False) as client:
        try:
            receipt = run(client, a.project, a.job, execute=a.execute,
                          plate_clear=a.plate_clear, timeout=a.poll_timeout)
        except httpx.HTTPError as error:
            # run() handles every uncertain outcome after start separately.
            receipt = {'project_id': a.project, 'job_id': a.job,
                       'mode': 'execute' if a.execute else 'check-only',
                       'outcome': 'workbench_unavailable_before_start',
                       'start_called': False, 'error_type': type(error).__name__}
    payload = json.dumps(receipt, ensure_ascii=False, indent=2) + '\n'
    if a.output:
        a.output.parent.mkdir(parents=True, exist_ok=True)
        a.output.write_text(payload, encoding='utf-8')
    print(payload, end='')
    return 0 if receipt['outcome'] in {'checked_ready', 'observed'} else 2


if __name__ == '__main__':
    raise SystemExit(main())
