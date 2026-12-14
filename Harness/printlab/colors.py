"""Local design colors shared by Studio, the CLI and MCP. Never edits a build or a spool."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import re
import struct
from . import bambuddy, core


class Conflict(core.WorkflowError):
    pass


def projects():
    return {'projects': [{k: p.get(k) for k in ('id', 'name', 'current_revision')}
                         for p in core.list_projects()]}


def _hash(data):
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _model(file):
    """Use node indices in the active glTF scene, even when meshes or names repeat."""
    try:
        with file.open('rb') as handle:
            magic, version, total, size, kind = struct.unpack('<4sIII4s', handle.read(20))
            if (magic != b'glTF' or version != 2 or kind != b'JSON' or size > 16*1024*1024
                    or total != file.stat().st_size or size + 20 > total):
                raise ValueError
            data = json.loads(handle.read(size))
        if any('uri' in item and not str(item['uri']).startswith('data:')
               for field in ('buffers', 'images') for item in data.get(field, [])):
            raise core.WorkflowError('Use a self-contained GLB for color preview.')
        nodes, meshes = data['nodes'], data['meshes']
        seen, result = set(), []
        stack = list(reversed(data['scenes'][data.get('scene', 0)]['nodes']))
        while stack:
            i = stack.pop()
            if type(i) is not int or i < 0 or i in seen:
                raise ValueError
            seen.add(i)
            node = nodes[i]
            stack.extend(reversed(node.get('children', [])))
            if 'mesh' not in node:
                continue
            index = node['mesh']
            if type(index) is not int or index < 0:
                raise ValueError
            mesh = meshes[index]
            name = node.get('name') or mesh.get('name') or f'部件 {len(result)+1}'
            result.append({'id': f'n{i}', 'name': str(name)[:120]})
        if not result:
            raise ValueError
        return result
    except core.WorkflowError:
        raise
    except (TypeError, IndexError, KeyError, ValueError, struct.error, AttributeError) as exc:
        raise core.WorkflowError('Cannot read model parts. Check the current GLB.') from exc


def _swatch(row, source, loaded=None):
    rgba = str(row.get('rgba') or '').lstrip('#').upper()
    if not re.fullmatch('[A-F0-9]{6}([A-F0-9]{2})?', rgba) or rgba[6:] == '00':
        return None
    material = str(row.get('material') or '')
    if ('support' in material.lower() or row.get('material_number') == '65102'
            or row.get('archived_at') or row.get('id') is None):
        return None
    item = {'name': row.get('color_name') or '#' + rgba[:6], 'hex': '#' + rgba[:6],
            'material': material, 'series': row.get('subtype'), 'number': row.get('material_number'),
            'spool_id': row['id'], 'source': source}
    item.update(id=f"{source}-{row['id']}-{_hash(item)[:10]}", loaded=loaded)
    return item


def palette():
    from . import manual_feed
    if manual_feed.enabled():
        stock, status = bambuddy.material_view(), {}
    else:
        with ThreadPoolExecutor(max_workers=2) as pool:
            stock, status = pool.submit(bambuddy.inventory), pool.submit(bambuddy.device)
            stock, status = stock.result(), status.result()
    slots = {}
    for group in (status.get('material_slots') or {}).get('modules', []):
        for slot in group.get('slots', []):
            if (slot.get('fresh') and slot.get('state') == 'loaded' and slot.get('assignment_matches')
                    and slot.get('spool_id') is not None and not status.get('stale') and status.get('state') == 'online'):
                slots[slot['spool_id']] = slot
    result = [dict(id='studio-'+_hash(c)[:16], name=c['name'], hex=c['color'],
                   material=c.get('material') or '', profile_id=c['profile_id'], source='studio', loaded=None)
              for c in stock.get('manual_feed', {}).get('colors', [])]
    for row in stock.get('items', []):
        slot = slots.get(row.get('id'))
        loaded = None
        if slot and all(row.get(k) == slot.get(k) for k in ('material', 'rgba', 'subtype')):
            loaded = f"{slot['route']['ams_label']} · {slot['slot_number']}"
        item = _swatch(row, 'stock', loaded)
        if item:
            result.append(item)
    # A local color chart is useful before onboarding or when the inventory is offline.
    chart = core.safe_path(core.ROOT, 'Library/Materials/colors.json', require_file=False)
    for row in core.read_json(chart, {}).get('items', []):
        item = _swatch(row, 'chart')
        if item:
            result.append(item)
    if not result:
        # Design references work before a printer, inventory or network is configured.
        references = [
            ('白瓷', '#F6F5EF'), ('浅灰', '#BBC2C7'), ('石墨', '#343B44'), ('黑色', '#16191A'),
            ('薄荷', '#A7D9C1'), ('青绿', '#238679'), ('海蓝', '#26669D'), ('群青', '#363877'),
            ('紫藤', '#AFA0DB'), ('珊瑚', '#DA6557'), ('橙黄', '#ECA93F'), ('暖沙', '#D7B792'),
        ]
        return [dict(id=rgb, name=name, hex=rgb, source='reference') for name,rgb in references]
    return sorted(result, key=lambda s: (not s['loaded'], s['material'], s['name']))


def _state(p):
    project = core.read_json(p/'project.json')
    rev = project.get('current_revision') or 'concept'
    if not isinstance(rev, str) or (rev != 'concept' and not re.fullmatch(r'v[0-9]+', rev)):
        raise core.WorkflowError('Invalid project revision')
    source = f'Exports/{rev}/model.glb'
    glb = core.safe_path(p, source, require_file=False)
    has_model = rev != 'concept' and glb.is_file()
    digest = core.digest(glb) if has_model else None
    binding = f'{rev}-{digest or "plan"}'
    file = core.safe_path(p, 'Review/colors.json', require_file=False)
    book = core.read_json(file, {'schema': 1, 'versions': {}})
    if book.get('schema') != 1:
        raise core.WorkflowError('Unknown design color record version')
    v = book['versions'].get(binding, {})
    parts = _model(glb) if has_model else v.get('parts', [{'id':'p0','name':'主体'}])
    previous = None
    if not v and book.get('last') and book['last'] != binding:
        prior = book['versions'][book['last']]
        previous = {k: prior.get(k) for k in ('revision','parts','assignments','confirmed','proposals')}
    state = dict(project_id=project['id'], project_name=project['name'], revision=rev,
                 model_sha256=digest, model_url=core.file_url(project['id'], source) if has_model else None,
                 up=project.get('model_up', 'y'), parts=parts, previous=previous,
                 assignments=v.get('assignments', {}), confirmed=v.get('confirmed'),
                 proposals=v.get('proposals', []), history=v.get('history', []),
                 token=_hash([project['id'], binding, v, previous]), print_authorized=False)
    return state, book, binding, file


def _present(state, swatches):
    available = {item['id']: item for item in swatches}
    for group in [state['assignments'], (state['confirmed'] or {}).get('assignments', {}),
                  *(p['assignments'] for p in state['proposals'])]:
        for item in group.values():
            if item['source'] in ('stock','chart') and item['id'] not in available:
                item['unavailable'] = True
    return {**state, 'palette': swatches}


def get(pid, *, with_palette=True, swatches=None):
    p = core.project_path(pid)
    state, *_ = _state(p)
    return _present(state, palette() if swatches is None else swatches) if with_palette else state


def _label(value, length=80):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= length:
        raise core.WorkflowError(f'Expected 1–{length} characters')
    return value.strip()


def _paint(parts, current, edits, swatches):
    if not isinstance(edits, dict) or not edits or not edits.keys() <= {p['id'] for p in parts}:
        raise core.WorkflowError('Use the part IDs in the latest color record')
    lookup = {item['id']: item for item in swatches}
    result = dict(current)
    for key, value in edits.items():
        if value is None:
            result.pop(key, None)
        elif isinstance(value, str) and value in lookup:
            result[key] = {k:v for k,v in lookup[value].items() if k != 'loaded'}
        elif isinstance(value, str) and re.fullmatch('#[0-9a-fA-F]{6}', value):
            result[key] = dict(id=value.upper(), name=value.upper(), hex=value.upper(), source='custom')
        else:
            raise core.WorkflowError('Refresh the palette or use a #RRGGBB design color')
    return result


def edit(pid, change, actor='agent', *, swatches=None):
    """Atomic compare-and-swap; a stale agent cannot silently undo an edit in Studio."""
    allowed = {'paint': {'assignments'}, 'propose': {'assignments','name'}, 'define': {'names'}}
    if actor == 'studio':
        allowed.update({'confirm': set(), 'apply': {'proposal'}, 'restore': set(), 'reset': set(),
                        'undo': set(), 'carry': set(), 'snapshot': {'name'}})
    if not isinstance(change, dict) or not isinstance(change.get('action'), str):
        raise core.WorkflowError('A color action is required')
    action = change['action']
    if action not in allowed or set(change) - {'token','action','note'} != allowed[action]:
        raise core.WorkflowError('Invalid color action or fields')
    note = _label(change['note'], 240) if change.get('note') != '' and 'note' in change else ''
    p = core.project_path(pid)
    if swatches is None:
        swatches = palette()
    with core.project_write_lock(p):
        state, book, binding, file = _state(p)
        if state['token'] != change.get('token'):
            raise Conflict('配色或模型已有更新，请重新查看后再操作。')
        parts, current, proposals = state['parts'], state['assignments'], state['proposals']
        confirmed, history = state['confirmed'], state['history']
        before = dict(current)
        if action in ('paint', 'propose', 'snapshot'):
            updated = current if action == 'snapshot' else _paint(parts, current, change['assignments'], swatches)
            if action == 'paint':
                current = updated
            else:
                name = _label(change['name'], 40)
                if not updated:
                    raise core.WorkflowError('A proposal needs at least one color')
                if any(r['name'] == name and (r['actor'] != actor or actor == 'studio') for r in proposals):
                    raise core.WorkflowError('已有同名方案，请换一个名字。')
                if len(proposals) >= 12 and all(r['name'] != name for r in proposals):
                    raise core.WorkflowError('最多保留 12 套方案。')
                proposal = dict(id=_hash([name, updated])[:16], name=name, assignments=updated,
                                note=note, actor=actor)
                proposals = [proposal] + [r for r in proposals if r['name'] != name][:11]
        elif action == 'define':
            names = change['names']
            if (state['model_sha256'] or not isinstance(names, list) or not 1 <= len(names) <= 64):
                raise core.WorkflowError('Define 1–64 parts before the model is built')
            names = [_label(name) for name in names]
            if len(names) != len(set(names)) or current or confirmed or proposals:
                raise core.WorkflowError('Define unique parts before assigning any colors')
            parts = [{'id':f'p{i}', 'name':name} for i,name in enumerate(names)]
        elif action == 'apply':
            item = next((r for r in proposals if r['id'] == change['proposal']), None)
            if not item:
                raise Conflict('方案已更新，请重新选择。')
            current = item['assignments']
        elif action == 'confirm':
            if set(current) != {part['id'] for part in parts}:
                raise core.WorkflowError('请先为每个部件选好颜色。')
            confirmed = dict(assignments=current, at=core.now(), model_sha256=state['model_sha256'])
        elif action == 'restore':
            if not confirmed:
                raise core.WorkflowError('还没有已确认的配色。')
            current = confirmed['assignments']
        elif action == 'carry':
            old = state['previous']
            if not old:
                raise Conflict('没有可沿用的配色。')
            by_name = {part['name']: part['id'] for part in old['parts']}
            if (len(by_name) != len(old['parts']) or len(parts) != len(by_name)
                    or set(by_name) != {part['name'] for part in parts}):
                raise core.WorkflowError('新旧分件名称不完全一致，请逐件重新选色。')
            original = (old.get('confirmed') or old)['assignments']
            current = {r['id']:original[by_name[r['name']]] for r in parts if by_name[r['name']] in original}
        elif action == 'reset':
            current = {}
        elif action == 'undo':
            if not state['history'] or not any('before' in h for h in history):
                raise core.WorkflowError('没有可撤销的改动。')
            event = next(h for h in reversed(history) if 'before' in h)
            current = event.pop('before')
        entry = dict(action=action, actor=actor, at=core.now(), note=note)
        if action in ('paint','reset','restore','apply','carry') and before != current:
            entry['before'] = before
        if action in ('snapshot', 'propose'):
            entry['name'] = name
        if action == 'confirm':
            entry['confirmed'] = confirmed
        book['versions'][binding] = dict(revision=state['revision'], parts=parts,
               assignments=current, proposals=proposals, confirmed=confirmed, history=history[-19:]+[entry])
        book['last'] = binding
        core.write_json(file, book)
        return _present(_state(p)[0], swatches)
