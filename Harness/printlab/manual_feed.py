"""One physical A2L nozzle, an arbitrary Studio palette and a per-plate change plan."""
import re
from pathlib import Path
import zipfile
import json
from . import core, machine_profiles, materials, workspace


def enabled():
    from . import linux_studio
    if not linux_studio.enabled():
        return False
    card = core.read_json(core.ROOT / workspace.DOCUMENTS['device'], {})
    facts = card.get('user_confirmed', {})
    return (facts.get('feeding_mode') == 'manual'
            and machine_profiles.model_id(facts.get('model') or card.get('model')) == 'A2L')


def manual(mapping):
    return mapping.get('feeding_mode') == 'manual'


def require(ok, message):
    if not ok:
        raise core.WorkflowError(message)


def weights(header):
    match = re.search(r'^;[ \t]*total filament weight \[g\][ \t]*:[ \t]*(.+)$', header, re.M | re.I)
    values = [machine_profiles.measurement(x) for x in match[1].split(',')] if match else []
    require(values and all(x is not None and x >= 0 for x in values) and sum(values)>0, '刀路缺少有效耗材用量')
    return values


def sequence(text, count):
    """Studio brackets a real load with M620 / T / M621. Ignore vendor tool flags and final unload."""
    order, changes, pauses = [], [], []
    layer = 0
    pending = tool = None
    for match in re.finditer(r'^[ \t]*(M73\s+L\d+|M620\s+S\d+A?|M621\s+S\d+A?|T\d+|M400\s+U1)(?=[ \t;]|$)', text, re.M):
        command = match[1]
        value = int(re.search(r'\d+(?=A?$)', command)[0])
        if command.startswith('M73'):
            layer = value
        elif command.startswith('M400'):
            pauses.append(layer)
        elif command.startswith('M620'):
            pending = value
            tool = None
        elif command.startswith('T'):
            if value < count:
                require(pending == value, '刀路存在无对应换料指令的耗材选择')
                tool = value
        elif value < count:
            require(pending == tool == value, '刀路换料序列不完整')
            if order and order[-1] != value:
                changes.append(dict(layer=layer, from_id=order[-1]+1, to_id=value+1))
            if not order or order[-1] != value:
                order.append(value)
            pending = tool = None
    require(order and tool is None, '未找到完整的实际进料顺序')
    return list(dict.fromkeys(order)), changes, pauses


def mapping_for(settings, text):
    types = settings['filament_type']
    count = len(types)
    require(count and len(settings['filament_colour']) == len(settings['filament_ids']) == count,
            '工程耗材配置不完整')
    positions, changes, pauses = sequence(text, count)
    grams = weights(text.split('; CONFIG_BLOCK_END', 1)[0])
    # Studio writes only the used slots, sorted by project index, even
    # when the first load is a higher number. Also accept zero padding.
    if len(grams) == len(positions):
        usage = dict(zip(sorted(positions), grams))
    else:
        require(len(grams) <= count and max(positions) < len(grams)
                and all(i in positions or g == 0 for i,g in enumerate(grams)),
                '刀路用量与换料顺序不符')
        usage = dict(enumerate(grams))
    matrix = settings.get('flush_volumes_matrix', [])
    if len(matrix) == count*count:
        for change in changes:
            index = (change['from_id']-1)*count + change['to_id']-1
            change['matrix_mm3'] = machine_profiles.measurement(matrix[index])
    names = settings.get('filament_settings_id', [])
    entries = []
    for i in positions:
        color = materials.rgba(settings['filament_colour'][i])
        require(color and types[i] and settings['filament_ids'][i], '请在 Studio 中补齐本盘使用的耗材和颜色')
        entries.append(dict(id=i+1, material=str(types[i]).strip().upper(), color=color,
                            profile_id=settings['filament_ids'][i], name=names[i] if i<len(names) else types[i],
                            grams=usage[i]))
    # All project colours share the same external path. 254 is the Studio
    # external source ID and never an address of a physical dry box.
    return dict(transport='bambu_studio', feeding_mode='manual', use_ams=False,
                routing_verified=True, ams_mapping=[254]*len(entries), extruder_mapping=[0]*len(entries),
                project_filament_ids=[e['id'] for e in entries],
                filament_types=[e['material'] for e in entries], filament_colours=[e['color'] for e in entries],
                material_display_names=[e['name'] for e in entries],
                manual_plan=dict(filaments=entries, start_id=entries[0]['id'], changes=changes,
                                 change_count=len(changes), pause_layers=pauses))


def archive_mapping(path):
    with zipfile.ZipFile(path) as z:
        return mapping_for(json.loads(z.read('Metadata/project_settings.config')),
                           z.read('Metadata/plate_1.gcode').decode())


def validate(mapping, model):
    ids = mapping.get('project_filament_ids', [])
    require(enabled() and machine_profiles.model_id(model) == 'A2L'
            and mapping.get('transport') == 'bambu_studio' and mapping.get('use_ams') is False
            and ids and mapping.get('ams_mapping') == [254]*len(ids)
            and mapping.get('extruder_mapping') == [0]*len(ids)
            and mapping.get('routing_verified') is True and 'external_spool_sha256' not in mapping,
            '手动供料需要 A2L 官方 Studio 外挂路线，请核对供料模式')


def advice(status, mapping):
    """The printer reports editable Ext metadata, never a live inventory of standby spools."""
    tray = next((t for t in status.get('vt_tray') or [] if t.get('id') == 254), {})
    start = mapping['manual_plan']['filaments'][0]
    hints = []
    material = str(tray.get('tray_type') or '').strip().upper()
    conflict = bool(material and material not in ('UNKNOWN', 'N/A') and material != start['material'])
    if conflict:
        hints.append(f"设备记录 {material}，起始耗材为 {start['material']}，请核实实际材质")
    if tray.get('tray_color') and not materials.same_color(tray['tray_color'], start['color']):
        hints.append('设备记录的颜色与起始颜色不同，请按本盘配色备料')
    if tray.get('tray_info_idx') and tray['tray_info_idx'] != start['profile_id']:
        hints.append('设备记录的预设与切片不同，请核对起始耗材预设')
    return dict(material_check_required=conflict, notes=hints)


def validate_feed(status, mapping):
    validate(mapping, 'A2L')
    require(status.get('ams') == [], '当前手动供料任务要求使用无 AMS 的 A2L')
    trays = status.get('vt_tray') or []
    require(not any(t.get('id') == 254 and (t.get('exists') is False or t.get('state') in (9,10))
                    for t in trays), '设备报告外挂缺料，请检查实际进料状态')


def check_material(status, mapping, facts):
    fact = facts.get('material_loaded', {})
    require(fact.get('value') is not False, '本次任务已明确未装料，请先核实')
    if advice(status, mapping)['material_check_required']:
        require(fact.get('value') is True and fact.get('fresh'),
                '设备记录与起始材质不一致，请核实本次实际装料并记录 material_loaded，无需登记库存')


def overview():
    # Optional swatches are Studio choices. They never drive approvals or
    # imply that there is a physical spool in a particular feed position.
    card = core.read_json(core.ROOT / workspace.DOCUMENTS['device'], {})
    colors = []
    path = core.ROOT / 'Library/Materials/studio-palette.json'
    try:
        for row in core.read_json(path, {}).get('colors', []):
            color = materials.rgba(row.get('color'))
            if color and row.get('profile_id') and row.get('name'):
                colors.append(dict(color='#'+color[:6], name=row['name'], material=row.get('material'),
                                   profile_id=row['profile_id']))
    except (OSError, ValueError, AttributeError, TypeError):
        colors = []
    return dict(mode='manual', colors=colors, plate=machine_profiles.installed_a2l_bed(card))


def palette(filaments, colors=None, standby=False):
    """Expand an editable project palette, never the physical feed configuration."""
    if not colors and not standby:
        return filaments, []
    require(enabled() and filaments, '请选择 A2L 手动供料，并指定耗材预设')
    swatches = []
    for raw in colors or []:
        color = materials.rgba(raw)
        require(color, '请使用 RGB 或 RGBA 十六进制色值')
        swatches.append('#'+color[:6])
    if standby:
        require(len(filaments)==1, '常用色扩展适用于同一耗材预设')
        preset = core.read_json(Path(filaments[0]))
        for row in overview()['colors']:
            if row['profile_id'] == preset.get('filament_id') and row['color'] not in swatches:
                swatches.append(row['color'])
    if not swatches:
        return filaments, []
    require(len(filaments) in (1,len(swatches)), '请为每个预设指定一个颜色或共用一个预设')
    return (filaments*len(swatches) if len(filaments)==1 else filaments), swatches


def summary(plan):
    if len(plan['changes']) <= 12:
        return plan
    return {**plan, 'changes':plan['changes'][:12], 'more_changes':len(plan['changes'])-12}
