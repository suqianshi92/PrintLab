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
