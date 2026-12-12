"""Design states across project creation, model changes and simultaneous writers."""
import json
import struct
from concurrent.futures import ThreadPoolExecutor
import pytest

from printlab import core, colors


@pytest.fixture
def design(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    monkeypatch.setattr(colors, 'palette', lambda: [])
    core.new_project('双拼壳')
    return core.project_path('P001')


def model(p, names, rev='v001'):
    data = {'nodes':[{'mesh':0, 'name':n} for n in names],
            'scenes':[{'nodes':list(range(len(names)))}], 'meshes':[{'name':'shared'}]}
    js = json.dumps(data).encode()
    js += b' ' * (-len(js) % 4)
    file = p/'Exports'/rev/'model.glb'
    file.parent.mkdir(exist_ok=True, parents=True)
    file.write_bytes(struct.pack('<4sIII4s', b'glTF', 2, len(js)+20, len(js), b'JSON') + js)
    core.write_json(p/'project.json', {**core.read_json(p/'project.json'), 'current_revision':rev})
    return file


def update(state, action, actor='studio', **fields):
    return colors.edit('P001', dict(action=action,token=state['token'],**fields), actor)


def test_concept_to_changed_model(design):
    state = update(colors.get('P001'),'define','agent',names=['壳','盖'])
    state = update(state,'paint','agent',assignments={'p0':'#FFBB00','p1':'#116633'})
    state = update(state,'confirm')
    model(design, ['盖','壳'])
    m = colors.get('P001')
    assert m['previous']['confirmed'] and not m['assignments'] and not m['confirmed']
    assert update(m,'carry')['assignments']['n0']['hex']=='#116633'
    saved = update(colors.get('P001'),'confirm')
    assert not saved['print_authorized']
    model(design, ['新盖','壳'])
    assert colors.get('P001')['confirmed'] is None
    with pytest.raises(colors.Conflict):
        update(saved,'paint',assignments={'n1':'#203040'})
    with pytest.raises(core.WorkflowError):
        update(colors.get('P001'),'carry')
    assert not list((design/'Print').iterdir())


def test_confirmation_is_independent_of_proposals_and_undo(design):
    glb = model(design,['壳','壳'])
    original = glb.read_bytes()
    state = update(colors.get('P001'),'paint',assignments={'n0':'#222222'})
    with pytest.raises(core.WorkflowError):
        update(state,'confirm')
    state = update(state,'paint',assignments={'n1':'#eeeeee'})
    state = update(state,'snapshot',name='自选')
    confirmed = update(state,'confirm')
    with pytest.raises(core.WorkflowError):
        update(confirmed,'propose','agent',name='自选',assignments={'n1':'#334455'})
    changed = update(confirmed,'paint','agent',assignments={'n1':None})
    assert changed['confirmed'] == confirmed['confirmed'] and 'n1' not in changed['assignments']
    state = update(changed,'undo')
    assert state['assignments'] == confirmed['assignments']
    assert update(update(state,'reset'),'restore')['assignments'] == state['assignments']
    assert core.context('P001')['colors']['confirmed'] == confirmed['confirmed']
    assert original == glb.read_bytes()


def test_two_writers(design):
    state = colors.get('P001')
    def attempt(value):
        try:
            return update(state,'paint',assignments={'p0':value})['assignments']['p0']['hex']
        except colors.Conflict:
            return None
    with ThreadPoolExecutor(2) as workers:
        replies = list(workers.map(attempt,['#669944','#996644']))
    assert replies.count(None)==1
    assert colors.get('P001')['assignments']['p0']['hex'] in replies


def test_unknown_or_invalid_color_and_symlink(design):
    state = colors.get('P001')
    for values in ({'n1':'#FFFFFF'}, {'p0':'#GGGGGG'}, {'p0':'spool-x'}, {}):
        with pytest.raises(core.WorkflowError):
            update(state,'paint',assignments=values)
    assert not (design/'Review/colors.json').exists()
    try:
        (design/'Review/colors.json').symlink_to(design/'decisions.md')
    except OSError:
        pytest.skip('symlink unavailable')
    with pytest.raises(core.WorkflowError):
        update(state,'paint',assignments={'p0':'#FFFFFF'})


def test_palette_filters_and_identity(design,monkeypatch):
    row=dict(id=12,color_name='Almond',material='PLA',rgba='BADA55FF')
    item=colors._swatch(row,'stock','A1')
    assert item['hex']=='#BADA55' and item['id']==colors._swatch(row,'stock')['id']
    assert item['id']!=colors._swatch(dict(row,rgba='BADA66FF'),'stock')['id']
    for changes in [dict(material='Support for PLA'),dict(archived_at='yesterday'),dict(rgba='00000000'),dict(rgba=None)]:
        assert colors._swatch({**row,**changes},'stock') is None
    monkeypatch.setattr(colors,'palette',lambda:[item])
    state=update(colors.get('P001'),'paint',assignments={'p0':item['id']})
    assert 'loaded' not in state['assignments']['p0']
    monkeypatch.setattr(colors,'palette',lambda:[])
    assert colors.get('P001')['assignments']['p0']['unavailable']
    with pytest.raises(core.WorkflowError):
        update(state,'paint',assignments={'p0':item['id']})


def test_no_device_reference_colors(tmp_path,monkeypatch):
    monkeypatch.setattr(core, 'ROOT', tmp_path)
    monkeypatch.setattr(colors.bambuddy,'inventory',lambda:{'items':[]})
    monkeypatch.setattr(colors.bambuddy,'device',lambda:{'state':'offline'})
    core.new_project('纸灯')
    data=colors.get('P001')
    assert len(data['palette'])==12
    sample=data['palette'][0]
    assert sample['source']=='reference' and 'spool_id' not in sample
    changed=update(data,'paint','agent',assignments={'p0':sample['id']})
    assert changed['assignments']['p0']['source']=='reference'
