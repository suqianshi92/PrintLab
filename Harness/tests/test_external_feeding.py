"""External-spool transactions use simulated hardware; never contact a printer."""
import copy
import time
import pytest
from printlab import bambuddy, core, feeding, prepared, workbench, workspace, dispatch_plan
from test_queue_sender import queue_setup, start_once
from test_prepared import setup


@pytest.fixture
def external(queue_setup):
    client, base, directory = queue_setup
    card = workspace.document('device')
    workspace.update_device({'model': 'A2L', 'user_confirmed': {'feeding_mode': 'external'}}, 'Synthetic', card['sha256'])
    result = feeding.confirm({'loaded': True, 'name': 'Synthetic PETG', 'material': 'PETG',
                              'color': '97D700FF', 'profile_id': 'GFG00'}, 'Synthetic user load', None)
    job = core.read_json(directory / 'job.json')
    job.update(sliced_printer_model='Bambu Lab A2L', mapping=feeding.default_mapping())
    import zipfile, json
    with zipfile.ZipFile(directory / job['artifact']) as archive:
        contents = {n: archive.read(n) for n in archive.namelist()}
    settings = json.loads(contents['Metadata/project_settings.config'])
    settings.update(printer_model='Bambu Lab A2L', filament_colour=['97D700FF'])
    contents['Metadata/project_settings.config'] = json.dumps(settings)
    with zipfile.ZipFile(directory / job['artifact'], 'w') as archive:
        for n, data in contents.items():
            archive.writestr(n, data)
    job['artifact_sha256'] = core.digest(directory / job['artifact'])
    core.write_json(directory / 'job.json', job)
    base.live.update(ams=[], vt_tray=[], last_ams_update=0, last_print_update=time.time())
    client.metadata['model'] = 'A2L'
    # Model replacement intentionally cleared the old device's installed facts.
    workspace.update_device({'user_confirmed': {'build_plate_description': 'Textured PEI Plate'}},
                            'Synthetic', workspace.document('device')['sha256'])
    prepared.register('P001', 'Jone')
    return client, base, directory, result


def test_external_workbench_transaction_uses_false_and_external_feed(external):
    client, base, directory, _ = external
    report = workbench.check('P001', 'Jone')
    assert report['ready'], report['blockers']
    warning = next(c for c in report['checks'] if c['id'] == 'quantity')
    assert warning['status'] == 'warning'
    assert report['materials'][0]['estimated_available_grams'] is None
    operation = start_once()
    assert operation['state'] == 'observed', operation
    assert client.posts == ['library/files', 'queue/', 'queue/9/start']
    assert client.queue['use_ams'] is False
    assert client.queue['ams_mapping'] == [254]


@pytest.mark.parametrize('change', ['unload', 'replace', 'stale', 'empty', 'wrong_material', 'wrong_color', 'wrong_preset', 'wrong_id'])
def test_external_conflicts_block_before_any_upload(external, change):
    client, base, directory, saved = external
    if change == 'unload':
        feeding.confirm({'loaded': False}, 'Synthetic unload', saved['sha256'])
    elif change == 'replace':
        feeding.confirm({'loaded': True, 'name': 'New white', 'material': 'PETG', 'color': 'FFFFFFFF',
                         'profile_id': 'GFG00'}, 'Synthetic new spool', saved['sha256'])
    elif change == 'stale':
        base.live['last_print_update'] = time.time() - 100
        base.live['last_ams_update'] = time.time()  # must not rescue stale device status
    else:
        fields = {'empty': {'exists': False}, 'wrong_material': {'tray_type': 'PLA'},
                  'wrong_color': {'tray_color': 'FFFFFFFF'}, 'wrong_preset': {'tray_info_idx': 'OTHER'},
                  'wrong_id': {'id': 255}}
        base.live['vt_tray'] = [{'id': 254, **fields[change]}]
    assert not workbench.check('P001', 'Jone')['ready']
    assert client.posts == []


def test_external_upload_rechecks_material_before_start(external):
    client, base, directory, _ = external
    post = client.post
    def changed(path, **kwargs):
        result = post(path, **kwargs)
        if path == 'queue/':
            base.live['vt_tray'] = [{'id': 254, 'tray_type': 'PLA'}]
        return result
    client.post = changed
    result = start_once()
    assert result['state'] == 'unknown'
    assert client.posts == ['library/files', 'queue/']
    assert (directory / 'dispatch.json').exists()


def test_external_queue_cannot_silently_turn_ams_on(external):
    client, _, _, _ = external
    get = client.get
    def altered(path):
        result = get(path)
        if path == 'queue/9':
            result['use_ams'] = True
        return result
    client.get = altered
    assert start_once()['state'] == 'unknown'
    assert client.posts == ['library/files', 'queue/']


def test_external_multiple_material_route_rejected(external):
    _, base, directory, _ = external
    job = core.read_json(directory / 'job.json')
    job['mapping'].update(ams_mapping=[254, 254], extruder_mapping=[0, 0])
    with pytest.raises(core.WorkflowError, match='one filament'):
        bambuddy.validate_ready(base.live, job['mapping'], printer_model='A2L')


def test_default_route_and_confirmation_are_version_checked(external):
    _, _, _, saved = external
    assert dispatch_plan.plan()['feeding'] == 'external'
    assert feeding.default_mapping()['external_spool_sha256'] == saved['sha256']
    with pytest.raises(core.WorkflowError, match='changed'):
        feeding.confirm({'loaded': False}, 'Stale editor', '0' * 64)
    assert feeding.current()['sha256'] == saved['sha256']


@pytest.mark.parametrize('value', [None, 0, True, float('nan'), float('inf'), time.time() + 100])
def test_invalid_status_timestamp_never_falls_back_to_recent_ams(value):
    assert bambuddy.telemetry_age({'last_print_update': value, 'last_ams_update': time.time()}) is None


def test_device_status_clock_works_without_ams():
    assert 0 <= bambuddy.telemetry_age({'last_print_update': time.time(), 'last_ams_update': 0}) < 1


def test_single_nozzle_prepared_review_is_separate_from_dispatch(external, monkeypatch):
    client, base, directory, _ = external
    monkeypatch.setenv('PRINTLAB_STUDIO_EXTERNAL', '1')
    job = core.read_json(directory/'job.json')
    job.update(mapping=feeding.default_mapping())
    core.write_json(directory/'job.json', job)
    prepared.register('P001', 'Jone')
    base.live.update(nozzles=[dict(nozzle_type='HA00', nozzle_diameter='0.40'),
                              dict(nozzle_type='', nozzle_diameter='')])
    info = dict(nozzleDiameters=[.4])

    def check():
        return prepared.check('P001', 'Jone', client=client,
                              inspector=lambda *_: dict(ok=True, executed=False, inspection=info))

    assert check()['ready']
    with pytest.raises(core.WorkflowError):
        bambuddy.validate_ready(base.live, job['mapping'], printer_model='A2L')
    info.update(nozzleTypes=['stainless_steel'])
    assert 'nozzles' in {x['id'] for x in check()['blockers']}
    assert not client.posts


def test_rgb_normalized_with_alpha_preserved(external):
    from printlab import materials
    assert materials.same_color('#abcdef', 'ABCDEFFF')
    assert not materials.same_color('ABCDEF00', 'ABCDEF')
    assert not materials.same_color('abcd', 'abcd')
    assert not materials.same_color(None, None)
    saved = feeding.confirm(dict(loaded=True, name='Demo', material='PETG', color='#abcDEF',
                                 profile_id='GFG00'), 'test', feeding.current()['sha256'])
    assert saved['record']['color'] == 'ABCDEFFF'
