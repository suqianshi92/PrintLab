"""No Docker, network or device. Exercise approval, receipt, observer and click boundary."""
import datetime as dt
import hashlib
import json
import time
import zipfile
import pytest

from printlab import bambuddy, confirmation, core, dispatch_plan, feeding, linux_studio as studio, native, slicer_guard
from test_external_feeding import external
from test_queue_sender import queue_setup
from test_prepared import setup


@pytest.fixture
def dialog(external, monkeypatch, tmp_path, request):
    client, base, directory, _ = external
    p = directory.parents[1]
    session = tmp_path/'session'
    session.mkdir()
    monkeypatch.setenv('PRINTLAB_STUDIO_SESSION', str(session))
    monkeypatch.setenv('PRINTLAB_STUDIO_EXTERNAL', '1')
    core.write_json(core.ROOT/'Runtime/config.json', dict(printer_id=7, bambuddy_url=None))
    client.metadata.update(serial_number='dummy')
    base.live.update(nozzles=[dict(nozzle_diameter='0.4')], current_print='old', state='FINISH')
    manifest = dict(verified=True, checks={'synthetic':True},
                    source_sha256={'Design/v001/model.py':core.digest(p/'Design/v001/model.py')},
                    artifacts={'Exports/v001/model.stl':core.digest(p/'Exports/v001/model.stl')})
    core.write_json(p/'Exports/v001/build.json', manifest)
    source = p/'Print/v001/P001-v001-fixture.3mf'
    source.parent.mkdir()
    from printlab import workspace
    bed = getattr(request, 'param', 'Textured PEI Plate')
    workspace.update_device({'user_confirmed': {'build_plate_description':bed}}, 'fixture',
                            workspace.document('device')['sha256'])
    settings = dict(printer_model='Bambu Lab A2L', curr_bed_type=bed, filament_type=['PETG'],
                    filament_ids=['GFG00'], filament_colour=['#97D700'], physical_extruder_map=['0'],
                    filament_map=['1'], nozzle_diameter=['0.4'], **dict.fromkeys(slicer_guard.FIELDS, 'synthetic'))
    if bed == 'Supertack Plate':
        settings.update(supertack_plate_temp_initial_layer=['65'], supertack_plate_temp=['65'])
    with zipfile.ZipFile(source, 'w') as archive:
        archive.writestr('Metadata/project_settings.config', json.dumps(settings))
    gcode = session/'studio.gcode'
    gcode.write_text('; synthetic, never execute\n; total estimated time: 1m 3s\n; total filament weight [g] : 2.45\n'
                     + ''.join(f'; {k} = {v[0] if isinstance(v, list) else v}\n' for k,v in settings.items()))
    proof = dict(bed_type=bed, title=source.stem, source=str(source), source_sha256=core.digest(source),
                 gcode_sha256=core.digest(gcode), duration='1m3s', weight='2.45 g', window='dummy',
                 device_sha256=hashlib.sha256(b'dummy').hexdigest())
    clicks = []
    def fake(action, **kw):
        if action == 'click':
            jd = core.job_path('P001', kw['jid'])
            assert core.read_json(jd/'dispatch.json')['state'] == 'awaiting_ui_send'
            (jd/'studio-click.claim').write_text(kw['fingerprint'])
            clicks.append(action)
            base.live.update(state='RUNNING', current_print=source.stem, last_print_update=time.time())
            return {'clicked_send_once':True}
        return {'dialog':dict(proof)}
    monkeypatch.setattr(studio, 'bridge', fake)
    monkeypatch.setattr(slicer_guard, 'audit', lambda *_: dict(ok=True, issues=[]))
    def report(*_):
        return dict(ok=True, executed=False, inspection=dict(usedFilamentPositions=[0], filamentNozzleIndices=[0]))
    monkeypatch.setattr(studio.inspection, 'inspect', report)
    monkeypatch.setattr(native, 'run_client', report)
    args = ('P001', str(source), None if bed == 'Supertack Plate' else bed)
    dry = studio.bind(*args, check_only=True)
    assert not dry['registered'] and not (p/'Print'/dry['job_id']).exists()
    jid = studio.bind(*args)['job_id']
    assert jid == studio.bind(*args)['job_id']
    return client, base.live, core.job_path('P001', jid), proof, clicks


def approve(jid):
    event = confirmation.record('P001', jid, dict(print_authorized=True, plate_clear=True),
                                'Synthetic confirmation', 'test')
    core.approve('P001', jid, confirmation_event_id=event['id'])


@pytest.mark.parametrize('dialog', ['Textured PEI Plate', 'Supertack Plate'], indirect=True)
def test_click_once_read_back_no_write_key(dialog):
    client, live, jd, proof, clicks = dialog
    assert feeding.default_mapping()['transport'] == 'bambu_studio'
    assert dispatch_plan.plan(model='A2L',feeding='external')['preferred_route'] == 'official_studio'
    approve(jd.name)
    assert bambuddy.submit('P001', jd.name)['ready']
    assert not clicks and not (jd/'dispatch.json').exists()
    assert bambuddy.submit('P001', jd.name, True)['printer_accepted']
    with pytest.raises(core.WorkflowError):
        bambuddy.submit('P001', jd.name, True)
    assert clicks == ['click'] and not client.posts
    live.update(state='FINISH')
    assert bambuddy.reconcile('P001', jd.name, client=client)['job']['state'] == 'awaiting_physical_review'


@pytest.mark.parametrize('case', ['no_event','no_clear','expired','withdrawn','window','device','file',
                                  'material','busy','name','queue','nozzle','ams','options','offline','heat','hold'])
def test_block_before_reservation(dialog, case):
    client, live, jd, proof, clicks = dialog
    if case == 'no_event':
        with pytest.raises(core.WorkflowError):
            core.approve('P001', jd.name, '确认打印', True)
        return
    if case == 'no_clear':
        event = confirmation.record('P001',jd.name,dict(print_authorized=True),'test','test')
        with pytest.raises(core.WorkflowError):
            core.approve('P001',jd.name, confirmation_event_id=event['id'])
        return
    approve(jd.name)
    if case == 'expired':
        row = core.read_json(jd/'approval.json')
        row['approved_at'] = (dt.datetime.now(dt.timezone.utc)-dt.timedelta(hours=1)).isoformat()
        core.write_json(jd/'approval.json',row)
    if case == 'withdrawn':
        confirmation.record('P001',jd.name,dict(plate_clear=False),'test','test')
    if case == 'window': proof['window'] = 'different'
    if case == 'options': proof['options'] = 'different'
    if case == 'device': client.metadata['serial_number'] = 'other'
    if case == 'file': (jd/'studio.gcode').write_text('changed')
    if case == 'material': live.update(vt_tray=[dict(id=254,tray_type='PLA')])
    if case == 'busy': live.update(state='RUNNING')
    if case == 'heat': live['temperatures']['bed_target'] = 55
    if case == 'hold': (jd/'HOLD-DO-NOT-PRINT.md').touch()
    if case == 'offline': live.update(connected=False)
    if case == 'name': live.update(current_print=proof['title'])
    if case == 'queue': client.queue = dict(status='pending')
    if case == 'nozzle': live.update(nozzles=[dict(nozzle_diameter='0.2')])
    if case == 'ams': live.update(ams=[dict(id=1)])
    with pytest.raises(core.WorkflowError):
        bambuddy.submit('P001',jd.name,True)
    assert not clicks and not client.posts and not (jd/'dispatch.json').exists()


def test_unknown_never_retries_and_stale_finish_never_matches(dialog, monkeypatch):
    client, live, jd, proof, clicks = dialog
    approve(jd.name)
    fake = studio.bridge
    def lost(action, **kw):
        if action == 'click':
            fake(action, **kw)
            raise OSError('lost response')
        return fake(action, **kw)
    monkeypatch.setattr(studio, 'bridge', lost)
    with pytest.raises(core.WorkflowError, match='禁止重发'):
        bambuddy.submit('P001', jd.name, True)
    assert core.read_json(jd/'dispatch.json')['command_sent'] is None
    live.update(state='FINISH')
    assert not bambuddy.reconcile('P001', jd.name, client=client)['matching_task']
    with pytest.raises(core.WorkflowError):
        bambuddy.submit('P001', jd.name, True)
    live.update(state='RUNNING', last_print_update=time.time())
    assert bambuddy.reconcile('P001', jd.name, client=client)['matching_task']
    assert clicks == ['click'] and not client.posts


@pytest.mark.parametrize('dialog', ['Textured PEI Plate', 'Supertack Plate'], indirect=True)
def test_plate_change_after_approval_blocks_send(dialog):
    from printlab import workspace
    client, live, jd, proof, clicks = dialog
    approve(jd.name)
    other = 'Textured PEI Plate' if proof['bed_type'] == 'Supertack Plate' else 'Supertack Plate'
    workspace.update_device({'user_confirmed': {'build_plate_description':other}}, 'fixture',
                            workspace.document('device')['sha256'])
    with pytest.raises(core.WorkflowError):
        bambuddy.submit('P001', jd.name, True)
    assert not clicks and not client.posts and not (jd/'dispatch.json').exists()


@pytest.mark.parametrize('dialog', ['Supertack Plate'], indirect=True)
@pytest.mark.parametrize('case', ['dialog','gcode','temperature','missing'])
def test_supertack_mismatch(dialog, case):
    client, live, jd, proof, clicks = dialog
    job = core.read_json(jd/'job.json')
    observed = job['mapping']['studio_dialog']
    if case == 'dialog':
        observed['bed_type'] = 'Textured PEI Plate'
    elif case == 'missing':
        observed.pop('bed_type')
    else:
        file = jd/'studio.gcode'
        field = 'curr_bed_type = Supertack Plate' if case == 'gcode' else 'supertack_plate_temp = 65'
        file.write_text(file.read_text().replace(field, field.split('=')[0]+'= 0'))
        job['artifact_sha256'] = observed['gcode_sha256'] = core.digest(file)
    with pytest.raises(core.WorkflowError):
        studio.read_slice(jd, job)
    assert not clicks and not client.posts


@pytest.mark.parametrize('name', ['Cool Plate SuperTack', 'Supertack Plate', '增稳低温打印板'])
def test_supertack_cli(name):
    from printlab import cli
    opts = ['P001','--machine','m','--process','p','--filament','f','--bed-type',name]
    for args in (['slice',*opts], ['export-project',*opts], ['studio-bind','P001','--file','test.3mf','--bed-type',name]):
        assert cli.parser().parse_args(args).bed_type == 'Supertack Plate'


def test_rounded_review_reuses_binding_and_reads_device_once(dialog, monkeypatch):
    client, live, jd, proof, clicks = dialog
    proof.update(duration='1m', weight='2.5 g')
    live.update(nozzles=[dict(nozzle_diameter=.4, nozzle_type='HA00'), dict(nozzle_diameter='', nozzle_type='')],
                vt_tray=[dict(id=254, tray_color='#97d700', tray_type='PETG')])
    live['temperatures'].update(bed_target='0.0', nozzle_target='0')
    assert studio.bind('P001', proof['source'], None)['job_id'] == jd.name
    calls, original = [], client.get

    def read(path):
        calls.append(path)
        return original(path)

    monkeypatch.setattr(client, 'get', read)
    approve(jd.name)
    proof.pop('duration')
    proof.pop('weight')
    assert bambuddy.submit('P001', jd.name)['ready']
    for path in ['printers/7', 'printers/7/status', 'queue/']:
        assert calls.count(path) == 1
    assert not clicks and not client.posts


@pytest.mark.parametrize('case', ['time', 'weight', 'nozzle', 'color', 'active_name'])
def test_contradictory_observations_still_block(dialog, case):
    client, live, jd, proof, clicks = dialog
    approve(jd.name)
    if case == 'time':
        proof.update(duration='2h')
    elif case == 'weight':
        proof.update(weight='100 g')
    elif case == 'nozzle':
        live['nozzles'].append(dict(nozzle_type='HA00', nozzle_diameter=''))
    elif case == 'color':
        live.update(vt_tray=[dict(id=254, tray_color='97D70000')])
    else:
        live.update(current_print=proof['title']+'.3mf')
    with pytest.raises(core.WorkflowError):
        bambuddy.submit('P001', jd.name, True)
    assert not clicks and not (jd/'dispatch.json').exists()


@pytest.mark.parametrize('response', ['fresh', 'stale', 'denied', 'offline', 'busy'])
def test_one_refresh_only_for_stale_idle_device(dialog, monkeypatch, response):
    client, live, jd, proof, clicks = dialog
    live['last_print_update'] = time.time()-115
    if response == 'offline':
        live.update(connected=False)
    if response == 'busy':
        live.update(state='RUNNING')
    requests = []

    def refresh(pid):
        requests.append(pid)
        if response == 'fresh':
            live['last_print_update'] = time.time()
        elif response == 'denied':
            raise studio.httpx.HTTPError('no permission')

    monkeypatch.setattr(client, 'request_status', refresh, raising=False)
    monkeypatch.setattr(studio.time, 'sleep', lambda _: None)
    approve(jd.name)
    if response == 'fresh':
        assert bambuddy.submit('P001', jd.name)['ready']
    else:
        with pytest.raises(core.WorkflowError):
            bambuddy.submit('P001', jd.name, True)
    assert requests == ([] if response in ('offline', 'busy') else [7])
    assert not clicks and not client.posts and not (jd/'dispatch.json').exists()


@pytest.mark.parametrize('accepted_at', [0, 14, 59, 60, 61, None])
def test_wait_for_acceptance_never_repeats_click(dialog, monkeypatch, accepted_at):
    from types import SimpleNamespace
    client, live, jd, proof, clicks = dialog
    approve(jd.name)
    clock = [0]
    polls = []
    original_get = client.get

    def read(path):
        if path == 'printers/7/status' and clicks:
            polls.append(clock[0])
            if clock[0] == 4:
                raise studio.httpx.ReadTimeout('temporary monitor outage')
            if accepted_at is None or clock[0] < accepted_at:
                return dict(live, state='FINISH', current_print='old')
        return original_get(path)

    def sleep(delay):
        clock[0] += delay

    monkeypatch.setattr(client, 'get', read)
    monkeypatch.setattr(studio, 'time', SimpleNamespace(
        sleep=sleep, monotonic=lambda: clock[0]))
    result = bambuddy.submit('P001', jd.name, True)
    cutoff = accepted_at if accepted_at in (0, 14) else 60
    assert polls == list(range(0, cutoff + 1, 2))
    matched = accepted_at is not None and accepted_at <= 60
    assert result['printer_accepted'] is matched
    receipt = core.read_json(jd/'dispatch.json')
    assert receipt['command_sent'] is True
    assert receipt['state'] == ('observed' if matched else 'ui_sent')
    assert core.read_json(jd/'official-observation.json')['matching_task'] is matched
    assert clicks == ['click'] and not client.posts
    with pytest.raises(core.WorkflowError):
        bambuddy.submit('P001', jd.name, True)
    assert clicks == ['click']


@pytest.fixture
def multi(dialog, monkeypatch):
    import os
    from pathlib import Path
    from printlab import workspace
    client, live, jd, proof, clicks = dialog
    workspace.update_device({'user_confirmed':{'feeding_mode':'manual'}}, 'fixture',
                            workspace.document('device')['sha256'])
    source = Path(proof['source'])
    with zipfile.ZipFile(source) as archive:
        data = json.loads(archive.read('Metadata/project_settings.config'))
    data.update(filament_type=['PETG']*3, filament_ids=['GFG03']*3, filament_map=['1']*3,
                filament_colour=['#FFFFFF','#000000','#A7A4E0'],
                flush_volumes_matrix=['0','128','118','608','0','501','335','141','0'])
    with zipfile.ZipFile(source, 'w') as archive:
        archive.writestr('Metadata/project_settings.config',json.dumps(data))
    gcode = Path(os.environ['PRINTLAB_STUDIO_SESSION'])/'studio.gcode'
    def value(k,v):
        sep = ';' if k in ('filament_type','filament_ids','filament_colour') else ','
        return sep.join(v) if isinstance(v,list) else v
    gcode.write_text('; synthetic, never execute\n; total estimated time: 1m 3s\n; total filament weight [g] : 1.20,1.25\n'
                     + ''.join(f'; {k} = {value(k,v)}\n' for k,v in data.items())
                     + ' M620 S2A\n T2\n M621 S2A\nM73 L7\nM620 S1A\nT1\nM621 S1A\n'
                       'M73 L10\nM620 S2A\nT2\nM621 S2A\nM620 S65535\nT65535\nM621 S65535\n')
    proof.update(source_sha256=core.digest(source),gcode_sha256=core.digest(gcode),manual_multi=True,ext_count=2)
    def report(*_):
        return dict(ok=True,executed=False,inspection=dict(usedFilamentPositions=[1,2],filamentNozzleIndices=[0,0,0]))
    monkeypatch.setattr(studio.inspection,'inspect',report)
    monkeypatch.setattr(native,'run_client',report)
    live.update(vt_tray=[dict(id=254,tray_type='PETG',tray_color='FFFF00FF',tray_info_idx='GFG00')])
    return client,live,proof,clicks,('P001',str(source),proof['bed_type'])


def test_manual_feed_dialog(multi):
    client,live,proof,clicks,args = multi
    assert dispatch_plan.plan()['preferred_route'] == 'official_studio'
    result = studio.bind(*args)
    plan = result['manual_plan']
    assert plan['start_id']==3 and plan['change_count']==2
    assert [(c['layer'],c['matrix_mm3']) for c in plan['changes']] == [(7,141),(10,501)]
    assert [f['grams'] for f in plan['filaments']] == [1.25,1.20]
    assert result['notes'] and not result['material_check_required']
    jid = result['job_id']
    approve(jid)
    feeding.confirm({'loaded':False},'legacy only',feeding.current()['sha256'])
    assert bambuddy.submit('P001',jid)['ready']
    assert bambuddy.submit('P001',jid,True)['printer_accepted']
    assert clicks==['click'] and not client.posts


@pytest.mark.parametrize('case',['unchecked','extra_tile','empty','ams','changed','material'])
def test_manual_feed_safeguards(multi,case):
    client,live,proof,clicks,args = multi
    if case in ('unchecked','extra_tile'):
        proof.update(manual_multi=case!='unchecked',ext_count=3 if case=='extra_tile' else 2)
        with pytest.raises(core.WorkflowError,match='Ext'):
            studio.bind(*args)
    else:
        jid = studio.bind(*args)['job_id']
        approve(jid)
        if case=='empty':
            live['vt_tray'][0]['exists']=False
        elif case=='ams':
            live.update(ams=[dict(id=0)])
        elif case=='changed':
            proof.update(manual_multi=False)
        else:
            live['vt_tray'][0]['tray_type']='PLA'
        with pytest.raises(core.WorkflowError):
            bambuddy.submit('P001',jid,True)
        if case=='material':
            event=confirmation.record('P001',jid,dict(material_loaded=True,print_authorized=True,plate_clear=True),
                                      'confirmed PETG','test')
            core.approve('P001',jid,confirmation_event_id=event['id'])
            assert confirmation.card('P001',jid,dict(printer=live))['can_approve']
            assert bambuddy.submit('P001',jid)['ready']
    assert not clicks and not client.posts


def test_manual_palette_and_pause(multi,tmp_path):
    from printlab import manual_feed
    path=tmp_path/'petg.json'
    core.write_json(path,dict(filament_id='GFG03'))
    rows=[dict(profile_id='GFG03',name=str(i),color='#%06X'%i) for i in range(8)]
    core.write_json(core.ROOT/'Library/Materials/studio-palette.json',dict(colors=rows))
    from printlab import colors as design_colors
    assert bambuddy.material_view()['kind']=='studio_palette'
    assert len([c for c in design_colors.palette() if c['source']=='studio' and not c['loaded']])==8
    profiles,colors=manual_feed.palette([path],['#000004'],True)
    assert len(profiles)==len(colors)==8 and colors[0]=='#000004'
    assert manual_feed.sequence('M620 S3A\nT3\nM621 S3A\nM73 L7\nM400 U1\n',8)==([3],[],[7])
    assert studio.matches_dialog(dict(manual_multi=False,ext_count=1,slot='a'),dict(slot='a'))
    assert not studio.matches_dialog(dict(manual_multi=True,ext_count=1,slot='a'),dict(slot='a'))


def test_manual_only_second_colour_with_standby(multi,monkeypatch):
    import os
    from pathlib import Path
    client,live,proof,clicks,args = multi
    gcode = Path(os.environ['PRINTLAB_STUDIO_SESSION'])/'studio.gcode'
    header = gcode.read_text().split(' M620 S2A')[0].replace('1.20,1.25','2.45')
    gcode.write_text(header+'  M620 S1A\n  T1\n  M621 S1A\nM73 L7\nM400 U1\n')
    proof.update(manual_multi=False,ext_count=1,gcode_sha256=core.digest(gcode))
    def report(*_):
        return dict(ok=True,executed=False,inspection=dict(usedFilamentPositions=[1],filamentNozzleIndices=[0,0,0]))
    monkeypatch.setattr(studio.inspection,'inspect',report)
    monkeypatch.setattr(native,'run_client',report)
    live.update(vt_tray=[])
    result=studio.bind(*args)
    plan=result['manual_plan']
    assert plan['change_count']==0 and plan['pause_layers']==[7]
    assert [f['id'] for f in plan['filaments']]==[2] and plan['filaments'][0]['grams']==2.45
    approve(result['job_id'])
    assert bambuddy.submit('P001',result['job_id'])['ready']
    assert not clicks and not client.posts
