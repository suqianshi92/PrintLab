"""A real stdio client in an empty workspace. No printer or credentials."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from printlab import core

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    core.new_project('双拼杯')
    return tmp_path


def run(root, *args, lines=(), status=0):
    env = dict(os.environ, PRINTLAB_ROOT=str(root), PYTHONPATH=str(ROOT/'Harness'), PYTHONUTF8='1')
    payload = ''.join((x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)) + '\n' for x in lines)
    completed = subprocess.run([sys.executable, '-m', 'printlab.cli', 'colors', *args], cwd=root,
                               input=payload, capture_output=True, encoding='utf-8', env=env, timeout=20)
    assert completed.returncode == status, completed.stderr
    if args == ('mcp',):
        return [json.loads(x) for x in completed.stdout.splitlines()]
    return json.loads(completed.stderr if status else completed.stdout)


def request(i, method, **params):
    return {'jsonrpc': '2.0', 'method': method, 'params': params, **({'id': i} if i is not None else {})}


def start(version='2025-11-25'):
    return [request(0, 'initialize', protocolVersion=version, capabilities={},
                    clientInfo={'name': 'test-client', 'version': '1'}),
            request(None, 'notifications/initialized')]


def tool(i, operation, **arguments):
    return request(i, 'tools/call', name='colors_' + operation, arguments=arguments)


def data(response):
    result = response['result']
    assert result['isError'] is False, result
    state = result['structuredContent']
    assert json.loads(result['content'][0]['text']) == state
    return state


def test_protocol_and_scope(workspace):
    messages = run(workspace, 'mcp', lines=[
        '{bad json', request(8, 'tools/list'), *start('unknown'),
        request(1, 'tools/list'), request(2, 'ping'), tool(3, 'confirm'),
        tool(4, 'paint', project_id='P001', token='test', assignments={'id': '#000000'}, actor='user'),
        tool(5, 'get', project_id='../Runtime'), tool(6, 'get', project_id='P001', confirmed=True),
        tool(None, 'paint', project_id='P001', token='test', assignments={'id': '#000000'}),
        request(7, 'ping')])
    assert [m['id'] for m in messages] == [None, 8, 0, 1, 2, 3, 4, 5, 6, 7]
    assert messages[0]['error']['code'] == -32700 and messages[1]['error']['code'] == -32002
    assert messages[2]['result']['protocolVersion'] == '2025-11-25'
    tools = messages[3]['result']['tools']
    assert {x['name'] for x in tools} == {'colors_projects', 'colors_get', 'colors_define',
                                          'colors_paint', 'colors_propose', 'colors_check'}
    assert all(x['inputSchema']['additionalProperties'] is False for x in tools)
    assert messages[5]['error']['code'] == -32602
    assert all(m['result']['isError'] for m in messages[6:9])
    assert messages[-1]['result'] == {}
    assert not list(core.project_path('P001').glob('Print/*'))


def test_non_agent_actions_denied(workspace):
    for change in ({'action': 'confirm'}, {'action': 'submit'}, {'action': 'get'},
                   {'action': 'define', 'project_id': 'P002'}, []):
        assert 'error' in run(workspace, 'edit', 'P001', '--json', json.dumps(change), status=2)


def test_agent_cli_and_studio_share_one_design(workspace, monkeypatch):
    project = {'project_id': 'P001'}
    init, projects, before = run(workspace, 'mcp', lines=[*start(), tool(1, 'projects'), tool(2, 'get', **project)])
    assert 'P001' in json.dumps(data(projects))
    assert 'P001' in json.dumps(run(workspace, 'projects'))
    state = data(before)
    assert state['revision'] == 'concept'
    after = run(workspace, 'edit', 'P001', '--json', json.dumps({
        'token': state['token'], 'action': 'define', 'names': ['杯身', '手柄']}))
    parts = {p['name']: p['id'] for p in after['parts']}
    paint = {**project, 'token': after['token'], 'assignments': {parts['杯身']: '#112233', parts['手柄']: '#FFCC99'}}
    init, changed, stale, reread = run(workspace, 'mcp', lines=[
        *start(), tool(1, 'paint', **paint, note='奶油色手柄'), tool(2, 'paint', **paint), tool(3, 'get', **project)])
    painted = data(changed)
    assert 'isError' in stale['result'] and stale['result']['isError']
    assert painted['token'] != after['token'] and painted['token'] == data(reread)['token']
    assert {k: painted['assignments'][k]['hex'] for k in parts.values()} == paint['assignments']
    assert painted['history'][-1]['actor'] == 'agent'
    init, scheme = run(workspace, 'mcp', lines=[*start(), tool(1, 'propose', **project,
        token=painted['token'], name='珊瑚', assignments={parts['杯身']: '#CC6655', parts['手柄']: '#FFEEDD'})])
    proposed = data(scheme)
    check = run(workspace, 'get', 'P001')
    assert proposed['token'] == check['token']
    assert check['proposals'] and '珊瑚' in json.dumps(check['proposals'], ensure_ascii=False)
    assert check['assignments'] == painted['assignments']
    assert not check['confirmed'] and check['print_authorized'] is False
    # Use Studio's real same-origin session and API to adopt the agent's proposal.
    from fastapi.testclient import TestClient
    from printlab.api import app
    monkeypatch.setenv('PRINTLAB_STUDIO_PORT', '8018')
    base, path = 'http://127.0.0.1:8018', '/api/projects/P001/colors'
    with TestClient(app, base_url=base) as client:
        csrf = client.get('/api/prepared/session').json()['csrf_token']
        assert client.get(path).json()['token'] == check['token']
        applied = client.post(path, headers={'origin': base, 'x-printlab-csrf': csrf}, json={
            'action': 'apply', 'proposal': check['proposals'][0]['id'], 'token': check['token']})
        assert applied.status_code == 200
        assert applied.json()['assignments'][parts['杯身']]['hex'] == '#CC6655'
    init, read = run(workspace, 'mcp', lines=[*start('2024-11-05'), tool(1, 'get', **project)])
    assert init['result']['protocolVersion'] == '2024-11-05'
    assert 'structuredContent' not in read['result']
    assert json.loads(read['result']['content'][0]['text'])['token'] == applied.json()['token']
    assert applied.json()['token'] != check['token']
    assert not list(core.project_path('P001').glob('Print/*'))


def test_agent_can_compare_but_not_send(workspace):
    result = run(workspace, 'check', 'P001', 'Jtest')
    _, mcp = run(workspace, 'mcp', lines=[*start(), tool(1, 'check', project_id='P001', job_id='Jtest')])
    assert data(mcp) == result
    assert result['status'] == 'unknown' and not result['print_authorized']
    assert not list(core.project_path('P001').glob('Print/*'))
