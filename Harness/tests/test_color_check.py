"""Files in a temporary workspace only. No real slicing or device access."""
import json
import struct
import zipfile

import pytest

from printlab import colors, color_check, core


FIRST = '<filament id="1" color="#1100aaFF" used_g="3" used_for_object="true"/>'
SECOND = '<filament id="3" used_m="1" used_for_object="true"/>'
SUPPORT = '<filament id="2" used_g="0.5" used_for_object="false" used_for_support="true"/>'
TABLE = {'filament_colour': ['#1100AA', '#EEEEEE', '#FFFF00', '#753FA6'],
         'filament_is_support': ['0', '1', '0', '0']}


@pytest.fixture
def sample(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    monkeypatch.setattr(colors, 'palette', lambda: [])
    project = core.new_project('配色测试')
    p = core.project_path('P001')
    core.write_json(p/'project.json', {**project, 'current_revision': 'v001'})
    (p/'Design/v001').mkdir()
    (p/'Exports/v001').mkdir()
    model = {'asset': {'version':'2.0'}, 'scenes':[{'nodes':[0, 1]}], 'meshes':[{}],
             'nodes':[{'mesh':0, 'name':'Handle'}, {'mesh':0, 'name':'Body'}]}
    data = json.dumps(model).encode('utf-8')
    data += b' ' * (-len(data) % 4)
    (p/'Exports/v001/model.glb').write_bytes(struct.pack('<4sIII4s', b'glTF', 2, len(data)+20, len(data), b'JSON') + data)
    jd = p/'Print/Jone'
    (jd/'Profiles').mkdir(parents=True)
    profile = jd/'Profiles/test.json'
    core.write_json(profile, {'synthetic': True})
    job = {'id':'Jone', 'plate':2, 'state':'awaiting_approval', 'revision':'v001',
           'project_id':'P001', 'artifact':'job.gcode.3mf', 'source_hashes':core.revision_files(p, 'v001'),
           'profile_hashes':{'Profiles\\test.json':core.digest(profile)}}

    def archive(rows=FIRST+SECOND, extra='', settings=TABLE, **overrides):
        target = jd / job['artifact']
        with zipfile.ZipFile(target, 'w') as z:
            z.writestr('Metadata/plate_2.gcode', '; Non-printable test data only')
            z.writestr('Metadata/project_settings.config', json.dumps(settings))
            z.writestr('Metadata/slice_info.config',
                       f'<config>{extra}<plate><metadata key="index" value="2"/>{rows}</plate></config>')
        core.write_json(jd/'job.json', {**job,'artifact_sha256':core.digest(target), **overrides})

    def confirm(second='#FFFF00'):
        state = colors.get('P001', with_palette=False)
        paint = colors.edit('P001', {'action':'paint','token':state['token'],
                           'assignments':{'n0':'#1100AA','n1':second}}, actor='studio')
        colors.edit('P001', {'action':'confirm','token':paint['token']}, actor='studio')

    archive()
    return p, jd, archive, confirm


def inspect():
    result = color_check.check('P001', 'Jone')
    assert result['job_id'] == 'Jone' and result['print_authorized'] is False
    return result


def test_only_used_model_colors_on_selected_plate_and_no_writes(sample, monkeypatch):
    p, jd, archive, confirm = sample
    assert inspect()['status'] == 'unknown'
    confirm()
    archive(FIRST+SECOND+SUPPORT+'<filament id="4" used_g="0"/>',
            '<plate><metadata key="index" value="1"/><filament id="4" used_g="8"/></plate>')
    monkeypatch.setattr(colors, 'palette', lambda: pytest.fail('No inventory access allowed'))
    snapshot = {f: core.digest(f) for f in p.rglob('*') if f.is_file()}
    result = inspect()
    assert result['status'] == 'match' and result['plate'] == 2
    assert result['actual'] == ['#1100AA', '#FFFF00'] and '支撑' in result['message']
    assert {f: core.digest(f) for f in p.rglob('*') if f.is_file()} == snapshot
    assert '打印授权' in result['message']


def test_differences_and_split_plate(sample):
    p, jd, archive, confirm = sample
    confirm()
    archive(FIRST+'<filament id="4" used_g="8"/>')
    result = inspect()
    assert result['status'] == 'mismatch'
    assert result['missing'] == ['#FFFF00'] and result['extra'] == ['#753FA6']
    archive(FIRST, f'<plate><metadata key="index" value="1"/>{SECOND}</plate>')
    assert inspect()['status'] == 'unknown' and inspect()['missing'] == ['#FFFF00']
    confirm('#1100AA')
    archive(FIRST)
    assert inspect()['status'] == 'match' and '同色' in inspect()['message']


@pytest.mark.parametrize('rows', [
    FIRST+FIRST+SECOND, FIRST+SECOND+'<filament id="4"/>', FIRST+SECOND+'<filament id="4" used_g="nan"/>',
    FIRST+SECOND+'<filament id="2" used_g="1"/>', FIRST+SECOND.replace('used_m="1"', 'used_m="-1"'),
    FIRST.replace('1100aa', '5500aa')+SECOND, '<filament id="1" used_g="0"/>', SUPPORT])
def test_insufficient_or_ambiguous_usage(sample, rows):
    p, jd, archive, confirm = sample
    confirm()
    archive(rows)
    assert inspect()['status'] == 'unknown'


@pytest.mark.parametrize('change', [
    {'plate':1}, {'plate':False}, {'id':'Jother'}, {'project_id':'P006'}, {'revision':'v002'},
    {'artifact_sha256':'0'*64}, {'source_hashes':{}}, {'state':'slice_failed'}, {'artifact':'../other.3mf'}])
def test_unbound_tasks_cannot_match(sample, change):
    p, jd, archive, confirm = sample
    confirm()
    archive(**change)
    assert inspect()['status'] == 'unknown'


@pytest.mark.parametrize('path', ['Print/Jone/job.gcode.3mf', 'Print/Jone/Profiles/test.json',
                                  'Exports/v001/model.glb', 'Design/v001/source.py'])
def test_changed_files_cannot_match(sample, path):
    p, jd, archive, confirm = sample
    confirm()
    (p / path).write_bytes(b'changed')
    assert inspect()['status'] == 'unknown'



def test_api_compares_confirmed_colors_not_new_draft(sample):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from printlab import color_api
    _, _, archive, confirm = sample
    confirm()
    state = colors.get('P001', with_palette=False)
    colors.edit('P001', {'token':state['token'], 'action':'paint', 'assignments':{'n0':'#FFFFFF'}})
    app = FastAPI()
    app.include_router(color_api.router)
    with TestClient(app) as client:
        url = '/api/projects/P001/colors/check/Jone'
        result = client.get(url).json()
        assert result['status'] == 'match' and '草稿' in result['message']
        archive(settings={**TABLE, 'filament_ids':['GFS05', 'GFS05', 'GFA00']})
        assert client.get(url).json()['status'] == 'unknown'
        archive(extra='<plate><metadata key="index" value="2"/></plate>')
        assert client.get(url).json()['status'] == 'unknown'
