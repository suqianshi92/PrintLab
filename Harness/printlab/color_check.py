"""Compare confirmed design RGBs with one bound slice. No device or approval checks."""
from __future__ import annotations

import json
import math
import re
import xml.etree.ElementTree as ET
import zipfile
import zlib

from . import colors, core, three_mf


class Uncertain(ValueError):
    """A short explanation safe to show to the reviewer."""


def _rgb(value):
    if not isinstance(value, str) or not re.fullmatch(r'#?[0-9a-fA-F]{6}(?:[fF]{2})?', value):
        raise Uncertain('缺少有效颜色或含透明色，请检查切片色卡。')
    return '#' + value.lstrip('#')[:6].upper()


def _metadata(archive, plate):
    names = archive.namelist()
    gcode = f'Metadata/plate_{plate}.gcode'
    if len(names) != len(set(names)) or archive.getinfo(gcode).file_size == 0:
        raise Uncertain('本盘刀路为空或切片包内有重名文件。')
    info, settings = 'Metadata/slice_info.config', 'Metadata/project_settings.config'
    if any(archive.getinfo(k).file_size > 16 * 1024 * 1024 for k in (info, settings)):
        raise Uncertain('切片元数据过大，无法核对。')
    config = json.loads(archive.read(settings))
    plates = three_mf._xml(archive.read(info)).findall('.//plate')
    indexed = {}
    for item in plates:
        indexes = [m.get('value') for m in item.findall('metadata') if m.get('key') == 'index']
        if len(indexes) != 1 or not indexes[0] or indexes[0] in indexed:
            raise Uncertain('切片中缺少唯一对应的盘号。')
        indexed[indexes[0]] = item
    return indexed[str(plate)], config, len(plates) > 1


def _used_colors(plate, config):
    # Bambu Studio IDs refer to the whole project, not row positions on one plate.
    table = config.get('filament_colour')
    supports = config.get('filament_is_support')
    presets = config.get('filament_ids')
    if any(v is not None and not isinstance(v, list) for v in (table, supports, presets)):
        raise Uncertain('切片耗材表格式不完整。')
    ids, used, skipped = set(), [], False
    for row in plate.findall('.//filament'):
        fid = int(row.attrib['id'])
        amounts = [float(row.get(k)) for k in ('used_g', 'used_m') if k in row.attrib]
        if fid < 1 or fid in ids or not amounts or any(not math.isfinite(n) or n < 0 for n in amounts):
            raise Uncertain('耗材编号重复或用量不明，请核对本盘切片。')
        ids.add(fid)
        if not any(amounts):
            continue
        obj, support = row.get('used_for_object'), row.get('used_for_support')
        if obj == 'false' and support == 'true':
            skipped = True
            continue
        dedicated = (row.get('tray_info_idx', '').startswith('GFS') or
                     (presets is not None and str(presets[fid-1]).startswith('GFS')) or
                     (supports is not None and str(supports[fid-1]).lower() not in ('0', 'false')))
        declared = str(fid) in (str(config.get('support_filament')), str(config.get('support_interface_filament')))
        if (dedicated or obj not in (None, 'true') or support not in (None, 'true', 'false')
                or (obj is None and (support == 'true' or declared))):
            raise Uncertain('切片没有明确区分模型与支撑耗材，需查看本盘预览。')
        values = [row.get('color')]
        if table is not None:
            values.append(table[fid-1])
        rgb = {_rgb(v) for v in values if v is not None}
        if len(rgb) != 1:
            raise Uncertain('切片颜色缺失或与工程色卡冲突。')
        used.extend(rgb)
    if not used:
        raise Uncertain('本盘没有可核对的模型耗材用量。')
    return used, skipped


def _bound_archive(state, job, project, directory):
    revision = state['revision']
    if (not state['model_sha256'] or state['confirmed'].get('model_sha256') != state['model_sha256']
            or job.get('revision') != revision or job.get('project_id') != state['project_id']
            or job.get('id') != directory.name or not job.get('state') or job['state'] in ('slicing', 'slice_failed')):
        raise Uncertain('切片与当前确认的模型版本不一致，或切片尚未完成。')
    for category in ('Design', 'Exports'):
        core.safe_path(project, f'{category}/{revision}', require_file=False)
    sources = core.revision_files(project, revision)
    if sources != job.get('source_hashes') or sources.get(f'Exports/{revision}/model.glb') != state['model_sha256']:
        raise Uncertain('模型或源文件与切片时的记录不同。')
    for field, category in (('profile_hashes', 'Profiles'), ('input_hashes', 'Input')):
        for rel, expected in job.get(field, {}).items():
            rel = rel.replace('\\', '/')
            if (not rel.startswith(category + '/') or
                    core.digest(core.safe_path(directory / category, rel[len(category)+1:])) != expected):
                raise Uncertain('切片预设或输入文件已变化。')
    if not re.fullmatch(r'[^/\\]+\.3mf', job['artifact'], re.IGNORECASE):
        raise Uncertain('缺少受控的 3MF 切片文件。')
    path = core.safe_path(directory, job['artifact'])
    if core.digest(path) != job.get('artifact_sha256'):
        raise Uncertain('切片文件与任务记录不一致，请重新核验。')
    return path


def check(pid, job_id):
    """Report differences for the selected plate only. Never infer per-part correctness."""
    result = dict(job_id=job_id, status='unknown', missing=[], extra=[], print_authorized=False)
    try:
        state = colors.get(pid, with_palette=False)
        if not state.get('confirmed'):
            raise Uncertain('请先在工作台确认当前模型的配色。')
        assignments = state['confirmed']['assignments']
        if not assignments or set(assignments) != {p['id'] for p in state['parts']}:
            raise Uncertain('确认配色未覆盖当前模型的全部部件。')
        expected = [_rgb(a['hex']) for a in assignments.values()]
        project = core.project_path(pid)
        directory = core.job_path(pid, job_id)
        job = core.read_json(directory / 'job.json')
        path = _bound_archive(state, job, project, directory)
        plate = job['plate']
        if type(plate) is not int or plate < 1:
            raise Uncertain('切片任务缺少有效盘号。')
        with zipfile.ZipFile(path) as archive:
            selected, settings, multiple = _metadata(archive, plate)
            used, support = _used_colors(selected, settings)
        split = multiple or job.get('mapping', {}).get('plate_variant') not in (None, 'complete')
        design, actual = set(expected), set(used)
        missing, extra = sorted(design-actual), sorted(actual-design)
        result.update(plate=plate, missing=missing, extra=extra, design=sorted(design), actual=sorted(actual))
        if split and missing and not extra:
            message = f'第 {plate} 盘仅含部分设计色，请结合其他盘核对。'
        elif missing or extra:
            result['status'] = 'mismatch'
            message = f'第 {plate} 盘用色与确认配色有差异。'
        else:
            result['status'] = 'match'
            message = f'第 {plate} 盘的用色集合与确认配色一致。'
        if state['assignments'] != assignments:
            message += '草稿已变化，核对依据仍是已确认配色。'
        if support:
            message += '已排除仅用于支撑的耗材。'
        if len(used) != len(actual) or len(expected) != len(design):
            message += '同色合并统计。'
        result['message'] = message + '仅核对颜色，部件对应和实装耗材仍需核验，不代表打印授权。'
    except Uncertain as exc:
        result['message'] = str(exc)
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, RuntimeError,
            zipfile.BadZipFile, zlib.error, ET.ParseError):
        result['message'] = '模型或切片资料缺失、损坏或无法读取，暂不能核对。'
    return result
