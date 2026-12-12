import datetime as dt
import importlib.util
from pathlib import Path
import httpx
import pytest

spec=importlib.util.spec_from_file_location('workbench_script',Path(__file__).parents[1]/'tools/workbench_print.py')
script=importlib.util.module_from_spec(spec);spec.loader.exec_module(script)

def fixture_client(*, ready=True, kind='bambu_native', start_timeout=False):
    calls=[]
    def handle(request):
        calls.append(request.url.path)
        if request.url.path.endswith('/session'):
            return httpx.Response(200,json={'csrf_token':'private-csrf'},headers={'Set-Cookie':'printlab_session=secret; Path=/'})
        assert request.headers['Origin']=='http://127.0.0.1:8018'
        assert request.headers['X-PrintLab-CSRF']=='private-csrf'
        assert 'printlab_session=secret' in request.headers['Cookie']
        if request.url.path.endswith('/check'):
            return httpx.Response(200,json={'project_id':'P015','job_id':'J1','ready':ready,
                'checks':[{'id':'files','status':'pass' if ready else 'blocked'}],
                'blockers':[] if ready else [{'id':'freshness'}], 'transport':{'kind':kind},
                'check_token':'private-check','expires_at':(dt.datetime.now(dt.timezone.utc)+dt.timedelta(seconds=120)).isoformat()})
        if request.url.path.endswith('/start'):
            if start_timeout: raise httpx.ReadTimeout('uncertain response')
            return httpx.Response(202,json={'id':'a'*32,'state':'preparing'})
        return httpx.Response(200,json={'id':'a'*32,'state':'observed'})
    client=httpx.Client(base_url='http://127.0.0.1:8018',headers={'Origin':'http://127.0.0.1:8018'},transport=httpx.MockTransport(handle))
    return client,calls

def test_default_checks_without_start_and_redacts_tokens():
    c,calls=fixture_client()
    result=script.run(c,'P015','J1')
    assert result['outcome']=='checked_ready' and len(calls)==2
    assert 'private-' not in str(result) and not result['start_called']

def test_execute_requires_plate_clear_before_network():
    c,calls=fixture_client()
    with pytest.raises(ValueError,match='plate-clear'):script.run(c,'P015','J1',execute=True)
    assert calls==[]

@pytest.mark.parametrize('ready,kind',[(False,'bambu_native'),(True,'bambu_studio'),(True,'unknown')])
def test_hardware_blocked_or_non_native_never_starts(ready,kind):
    c,calls=fixture_client(ready=ready,kind=kind)
    r=script.run(c,'P015','J1',execute=True,plate_clear=True)
    assert r['outcome']=='start_blocked' and len(calls)==2

def test_ready_executes_once_and_polls():
    c,calls=fixture_client()
    r=script.run(c,'P015','J1',execute=True,plate_clear=True,sleep=lambda _:None)
    assert r['outcome']=='observed'
    assert sum(p.endswith('/start') for p in calls)==1
    assert 'private-' not in str(r)

def test_uncertain_start_never_retries():
    c,calls=fixture_client(start_timeout=True)
    r=script.run(c,'P015','J1',execute=True,plate_clear=True)
    assert r['outcome']=='dispatch_unknown_do_not_resend'
    assert len(calls)==3 and r['request_id']


def test_unavailable_workbench_writes_no_start_receipt(tmp_path, monkeypatch):
    def unavailable(*a,**kw):raise httpx.ConnectError('synthetic offline')
    monkeypatch.setattr(script,'run',unavailable)
    output=tmp_path/'receipt.json'
    assert script.main(['P015','J1','--output',str(output)])==2
    result=script.json.loads(output.read_text())
    assert result['outcome']=='workbench_unavailable_before_start'
    assert result['start_called'] is False
