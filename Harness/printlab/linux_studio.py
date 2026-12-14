"""Official A2L external send through an already reviewed Linux Studio dialog."""
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
import zipfile

import httpx

from .machine_profiles import measurement as number
from . import bambuddy, confirmation, core, feeding, ingest, inspection, machine_profiles, manual_feed, materials, slicer_guard


def enabled():
    return os.environ.get('PRINTLAB_STUDIO_EXTERNAL') == '1'


def require(test, message):
    if not test:
        raise core.WorkflowError(message)


def bridge(action, **kwargs):
    require(enabled() and os.environ.get('PRINTLAB_STUDIO_SESSION'),
            '请在 SSH 工作空间使用宿主机 printlab 命令访问 Studio 窗口')
    print('@printlab-studio '+json.dumps(dict(action=action, **kwargs)), flush=True)
    response = json.loads(sys.stdin.readline())
    require(not response.get('error'), response.get('error'))
    return response


def is_dialog(job):
    return 'studio_dialog' in job.get('mapping', {})


def selected_bed(requested):
    installed = machine_profiles.installed_a2l_bed()
    bed = installed if requested is None else machine_profiles.bed_type(requested)
    require(bed in machine_profiles.STUDIO_BEDS, '请明确 A2L 当前使用的纹理 PEI 或增稳低温打印板')
    require(not installed or installed == bed, f'当前登记板型为 {installed}，请核对切片和实际安装的打印板')
    return bed


def validate_binding(job):
    m = job['mapping']
    proof = m['studio_dialog']
    bed = selected_bed(job.get('requested_bed_type'))
    require(all(machine_profiles.bed_type(v) == bed for v in
                (proof.get('bed_type'), job.get('curr_bed_type'), job.get('requested_bed_type'))),
            'Studio 窗口板型与登记任务不一致，请重新绑定当前切片')
    require(m.get('transport') == 'bambu_studio' and feeding.is_external(m)
            and machine_profiles.model_id(job['sliced_printer_model']) == 'A2L' and job['plate'] == 1
            and job['artifact'] == 'studio.gcode' and job['artifact_sha256'] == proof['gcode_sha256']
            and job['input_hashes'] == {'Input/project.3mf': proof['source_sha256']},
            'Studio 任务必须绑定单盘 A2L、外挂单卷和实际切片')


def dialog_identity(proof):
    # Only presentation changes when Studio rounds the counters. Keep legacy
    # approvals intact by filtering only during comparison, never on disk.
    return {k: v for k, v in proof.items() if k not in ('duration', 'display_duration', 'weight')}


def matches_dialog(current, saved):
    actual = dialog_identity(current)
    if 'manual_multi' not in saved and 'ext_count' not in saved and actual.get('manual_multi') is False and actual.get('ext_count') == 1:
        # Pre-upgrade approvals could only describe a single Ext tile.
        del actual['manual_multi'], actual['ext_count']
    return actual == dialog_identity(saved)


def seconds(value):
    match = re.fullmatch(r'\s*(?:(\d+)\s*d\s*)?(?:(\d+)\s*h\s*)?(?:(\d+)\s*m\s*)?(?:(\d+)\s*s\s*)?',
                         value or '', re.I)
    if match and any(match.groups()):
        return sum(int(n or 0)*scale for n, scale in zip(match.groups(), (86400, 3600, 60, 1)))


def slice_estimates(header):
    time_field = re.search(r'total estimated time:[ \t]*(.+)$', header, re.M | re.I)
    duration = seconds(time_field[1]) if time_field else None
    weight = round(sum(manual_feed.weights(header)), 3)
    require(duration and weight and math.isfinite(weight), '刀路缺少有效的预计时长或用量')
    return dict(prediction_seconds=duration, weight_grams=weight, kind='slicer_estimate', source='Studio G-code')


def check_display(proof, estimates):
    """Optional visual cross-check. A whole displayed minute/gram can be lost to formatting."""
    duration = seconds(proof.get('display_duration') or proof.get('duration'))
    weight = re.fullmatch(r'(\d+(?:[.,]\d+)?)\s*g', proof.get('weight') or '', re.I)
    if duration is not None:
        require(abs(duration - estimates['prediction_seconds']) <= 60, '窗口预计时长与刀路相差超过一分钟，请核对任务')
    if weight:
        require(abs(float(weight[1].replace(',', '.')) - estimates['weight_grams']) <= 1,
                '窗口预计用量与刀路相差超过一克，请核对任务')


def manual_slice(settings, fields, text, job, binding):
    mapping = job['mapping']
    expected = manual_feed.mapping_for(settings, text)
    if binding:
        mapping.update(expected)
        job['sliced_filament_types'] = expected['filament_types']
    else:
        require(all(mapping.get(k) == v for k,v in expected.items()), '手动换料计划与已核验刀路不一致')
    manual_feed.validate(mapping, job['sliced_printer_model'])
    ids = expected['project_filament_ids']
    proof = mapping['studio_dialog']
    require(proof.get('manual_multi') is (len(ids)>1) and proof.get('ext_count') == len(ids),
            '请按实际用色数核对 Ext 映射，仅多色任务勾选“外挂料多色打印”')
    for key, normalize, sep in [('filament_type', lambda x: x.strip().upper(), ';'),
                                ('filament_ids', str, ';'), ('filament_colour', materials.rgba, ';'),
                                ('filament_map', number, ',')]:
        actual = fields.get(key, '').split(sep)
        values = settings.get(key, [])
        require(all(i <= len(actual) and i <= len(values) and normalize(actual[i-1]) == normalize(values[i-1])
                    for i in ids), '工程与实际切片不符 '+key)
    require(all(str(settings['filament_map'][i-1]) == '1' for i in ids), '手动换料必须使用同一喷嘴')
    if job['requested_bed_type'] == 'Supertack Plate':
        for key in ('supertack_plate_temp_initial_layer', 'supertack_plate_temp'):
            values = settings.get(key, [])
            actual = fields.get(key, '').split(',')
            require(all(i <= len(values) and i <= len(actual) and number(actual[i-1]) == number(values[i-1])
                        and (number(actual[i-1]) or 0) > 0 for i in ids), '增稳低温板温度与工程不符 '+key)
    if len(ids)>1:
        matrix = [number(x) for x in fields.get('flush_volumes_matrix', '').split(',')]
        saved = [number(x) for x in settings.get('flush_volumes_matrix', [])]
        n = len(settings['filament_type'])
        require(len(matrix) == n*n and all(v is not None and v >= 0 for v in matrix)
                and saved == matrix, '冲刷矩阵缺失或与工程不一致，请在 Studio 重新计算并保存')
        for key in ('flush_multiplier', 'flush_multiplier_fast'):
            if key in settings:
                require([number(x) for x in settings[key]] == [number(x) for x in fields.get(key,'').split(',')],
                        '冲刷倍率与工程不符 '+key)


def read_slice(jd, job, *, binding=False):
    validate_binding(job)
    # Check the same bytes that are audited, without re-opening the toolpath.
    data = core.safe_path(jd, 'studio.gcode').read_bytes()
    project = core.safe_path(jd, 'Input/project.3mf')
    require(hashlib.sha256(data).hexdigest() == job['artifact_sha256']
            and core.digest(project) == job['input_hashes']['Input/project.3mf'], 'Studio 工程或切片已变化')
    with zipfile.ZipFile(project) as z:
        settings = json.loads(z.read('Metadata/project_settings.config'))
    text = data.decode('utf-8')
    header = text.split('; CONFIG_BLOCK_END', 1)[0]
    fields = dict(re.findall(r'^; (\w+) = (.*)$', header, re.M))
    bed = machine_profiles.bed_type(job['requested_bed_type'])
    for key, expected, normalize in [('printer_model', 'A2L', machine_profiles.model_id),
                                     ('curr_bed_type', bed, machine_profiles.bed_type)]:
        require(normalize(settings.get(key)) == normalize(fields.get(key)) == expected,
                '工程与实际切片不符 '+key)

    def single_value(key, normalize=str):
        values = settings.get(key)
        require(isinstance(values, list) and len(values) == 1 and key in fields
                and normalize(values[0]) == normalize(fields[key]), '工程与实际切片不符 '+key)
        return normalize(values[0])

    require(single_value('physical_extruder_map') == '0'
            and single_value('nozzle_diameter', number) == 0.4, '需要 0.4 mm 单喷嘴刀路')
    if manual_feed.manual(job['mapping']):
        manual_slice(settings, fields, text, job, binding)
    else:
        require(single_value('filament_map') == '1', '需要单卷映射')
        spool = feeding.bound_record(job['mapping'], job['printer_id'], 'A2L')
        require(single_value('filament_type', lambda v: str(v).strip().upper()) == spool['material']
                and single_value('filament_ids') == spool['profile_id'], '外挂料与实际切片不符')
        require(single_value('filament_colour', materials.rgba) == spool['color'], '外挂料颜色与实际切片不符')
        if bed == 'Supertack Plate':
            for key in ('supertack_plate_temp_initial_layer', 'supertack_plate_temp'):
                require((single_value(key, number) or 0) > 0, '增稳低温板温度缺失或与工程不符 '+key)
    for key in slicer_guard.FIELDS:
        require(key in settings and fields.get(key) == json.dumps(settings[key], ensure_ascii=False)[1:-1],
                '切片模板与保存工程不一致 '+key)
    return text, settings, slice_estimates(header)


def audit(jd, job, *, binding=False):
    text, settings, estimates = read_slice(jd, job, binding=binding)
    if binding:
        job['estimates'] = estimates
    else:
        require(all((job.get('estimates') or {}).get(k) == estimates[k]
                    for k in ('prediction_seconds', 'weight_grams')), '登记的切片预计用量或时长已变化')
    if manual_feed.manual(job['mapping']):
        result = slicer_guard.audit(text, settings, job['mapping']['project_filament_ids'])
    else:
        result = slicer_guard.audit(text, settings)
    require(result['ok'], 'Studio 启动检查未通过 '+', '.join(result['issues']))
    return result


def fresh_status(client, job):
    printer_id = job['printer_id']
    path = f'printers/{printer_id}/status'
    status = client.get(path)
    age = bambuddy.telemetry_age(status)
    if not status.get('connected') or age is None or age <= 30 or status.get('state') not in ('IDLE', 'FINISH'):
        return status
    # Idle machines can be quiet for minutes. Ask for one telemetry report
    # using the read credential. validate_ready still requires a fresh stamp.
    if not hasattr(client, 'request_status'):
        return status
    try:
        client.request_status(printer_id)
    except httpx.HTTPError:
        return client.get(path)
    for _ in range(10):
        time.sleep(0.5)
        status = client.get(path)
        age = bambuddy.telemetry_age(status)
        if not status.get('connected') or age is None or age <= 30:
            break
    return status


def validate_device(device, job, status):
    proof = job['mapping']['studio_dialog']
    require(status.get('id') == job['printer_id'] and status.get('last_print_update'),
            '缺少目标设备的实时状态')
    temps = status.get('temperatures', {})
    require(number(temps.get('bed_target')) == 0 and number(temps.get('nozzle_target')) == 0, '设备仍在加热或状态不明')
    serial = device.get('serial_number')
    require(serial and hashlib.sha256(serial.encode()).hexdigest() == proof['device_sha256'],
            'Studio 选中设备与已登记打印机不一致')
    nozzles = machine_profiles.active_nozzles(status, 'A2L')
    require(len(nozzles) == 1 and number(nozzles[0].get('nozzle_diameter')) == 0.4 and status.get('ams') == [], '需要 A2L 0.4 mm 单喷嘴且未接入 AMS')
    require(not matches_name(status, proof['title']), '设备已有同名任务，请给新工程使用唯一名称以便对账')


def matches_name(status, title):
    name = Path(str(status.get('current_print') or '')).name
    return name in {title, title+'.3mf', title+'.gcode', title+'.gcode.3mf'}


def verify_inspection(report, mapping):
    info = report['inspection']
    positions = sorted(i-1 for i in mapping.get('project_filament_ids', [1]))
    indices = info.get('filamentNozzleIndices') or []
    require(report.get('ok') is True and report.get('executed') is False
            and info.get('usedFilamentPositions') == positions
            and all(0 <= i < len(indices) and indices[i] == 0 for i in positions),
            '独立检查识别的耗材或喷嘴与刀路不符')


def bind(pid, filename, bed_type, check_only=False):
    """Snapshot before recording any user approval. Never operate the machine."""
    with core.lock('printer'):
        p = core.project_path(pid)
        project = core.read_json(p/'project.json')
        rev = project['current_revision']
        require(rev and project['status'] not in ('completed', 'archived'), '请选择当前有效设计版本')
        manifest = core.read_json(p/'Exports'/rev/'build.json', {})
        require(manifest.get('verified') is True and manifest.get('checks')
                and all(v is True for v in manifest['checks'].values()), '当前版本尚未通过模型检查')
        core.validate_build_lineage(p, rev, manifest)
        ingest.require_preview(p, rev)
        source = core.safe_path(p, str(Path(filename).relative_to(p)) if Path(filename).is_absolute() else filename)
        require(source.parent == p/'Print'/rev and source.suffix.lower() == '.3mf',
                '需要当前 Print/版本/ 目录内的 3MF 工程')
        bed_type = selected_bed(bed_type)
        manual = manual_feed.enabled()
        mapping = dict(feeding_mode='manual', use_ams=False) if manual else feeding.default_mapping()
        require(mapping and enabled(), '请检查设备供料模式及 Linux Studio 设置')
        snapshot = bridge('snapshot')['dialog']
        proof = dialog_identity(snapshot)
        if not manual:
            require(not proof.get('manual_multi') and proof.get('ext_count',1)==1, '旧单卷任务不允许多色映射')
        require(proof.get('bed_type') == bed_type, f'Studio 最终窗口未选中 {bed_type}，请核对板型并重新切片')
        require(proof['source'] == str(source) and proof['source_sha256'] == core.digest(source)
                and proof['title'] == source.stem, 'Studio 当前窗口与指定工程不一致')
        mapping.update(transport='bambu_studio', studio_dialog=proof)
        jid = 'JStudio-'+hashlib.sha256(json.dumps(mapping, sort_keys=True).encode()).hexdigest()[:20]
        jd = p/'Print'/jid
        stamp = core.now()
        cfg = core.config()
        job = dict(id=jid, project_id=pid, revision=rev, state='awaiting_approval', created_at=stamp,
                   updated_at=stamp, plate=1, mapping=mapping, source_hashes=core.revision_files(p, rev),
                   printer_id=cfg['printer_id'], bambuddy_url=cfg['bambuddy_url'], profile_hashes={},
                   input_hashes={'Input/project.3mf':proof['source_sha256']}, artifact='studio.gcode',
                   artifact_sha256=proof['gcode_sha256'], requested_bed_type=bed_type, curr_bed_type=bed_type,
                   sliced_printer_model='Bambu Lab A2L', sliced_filament_types=mapping.get('filament_types', []))
        bambuddy.ensure_no_active_dispatches(jd)
        with tempfile.TemporaryDirectory(dir=os.environ['PRINTLAB_STUDIO_SESSION']) as temp:
            stage = Path(temp)
            (stage/'Input').mkdir()
            shutil.copyfile(source, stage/'Input/project.3mf')
            shutil.copyfile(stage.parent/'studio.gcode', stage/'studio.gcode')
            job['startup_audit'] = audit(stage, job, binding=True)
            require(not core.print_configuration_issues(job), '打印配置不完整或已变化')
            check_display(snapshot, job['estimates'])
            report = inspection.inspect(stage, job)
            verify_inspection(report, mapping)
            client = bambuddy.Client()
            try:
                status = fresh_status(client, job)
                device = bambuddy.verify_machine_identity(client, job)
                validate_device(device, job, status)
                # FINISH is eligible for review only. Actual dispatch requires fresh clear-plate evidence.
                bambuddy.validate_ready(status, mapping, cleared_finished=True, printer_model='A2L')
                bambuddy.validate_native_filaments(status, mapping)
                details = (dict(manual_plan=manual_feed.summary(mapping['manual_plan']), **manual_feed.advice(status, mapping))
                           if manual else {})
                require(not any(x.get('status') in ('pending', 'printing') for x in client.get('queue/')),
                        '队列中有其他任务')
            finally:
                client.close()
            fingerprint = core.job_fingerprint(p, stage, job)
            require(dialog_identity(bridge('check')['dialog']) == proof, 'Studio 窗口在检查期间发生变化')
            if not check_only:
                if jd.exists():
                    old = core.read_json(jd/'job.json')
                    require(not (jd/'dispatch.json').exists() and old['state'] in ('awaiting_approval', 'approved')
                            and core.job_fingerprint(p, jd, old) == fingerprint, '该任务已派发或发生变化，请先对账')
                else:
                    core.write_json(stage/'job.json', job)
                    core.write_json(stage/'official-inspection.json', report)
                    # Cache and workspace can be separate Docker bind mounts.
                    with tempfile.TemporaryDirectory(dir=p/'Print', prefix='.studio-') as tmp:
                        shutil.copytree(stage, Path(tmp)/jid)
                        (Path(tmp)/jid).rename(jd)
                    project.update(current_job_id=jid, status='awaiting_approval', updated_at=core.now())
                    core.write_json(p/'project.json', project)
        return dict(job_id=jid, task=proof['title'], bed_type=bed_type, estimates=job['estimates'], check_only=check_only,
                    transport='bambu_studio', registered=not check_only, executed=False, sha256=job['artifact_sha256'], **details)


def verify_before_reserve(pid, jid, job, approval, report):
    jd = core.job_path(pid, jid)
    require(job.get('project_id') == pid and job.get('id') == jid and approval.get('job_id') == jid,
            '打印任务标识与当前工程不一致')
    require(not any((jd/name).exists() for name in ('studio-click.claim', 'HOLD-DO-NOT-PRINT.md',
                'studio-send-claimed.json', 'official-ui-send.json')), '任务处于暂缓状态或已有发送记录')
    require(core.is_current_attempt(core.project_path(pid), job), '请使用当前打印任务')
    event = approval.get('confirmation_event_id')
    require(event, '需要本次打印和清板的对话确认记录')
    confirmation.require_facts(jd, job, approval['fingerprint'], event)
    verify_inspection(report, job['mapping'])
    current = bridge('check')['dialog']
    check_display(current, job['estimates'])
    require(matches_dialog(current, job['mapping']['studio_dialog']),
            '任务、窗口、设备、选项或切片已变化，未发送')


def send(jd, job, receipt, client):
    """Caller holds the printer lock. Reserve durably before I/O. Never retry UI input."""
    from . import official
    pid, jid = job['project_id'], job['id']
    result = dict(job_id=jid, transport='bambu_studio', reserved=True, executed=None,
                  printer_accepted=False, next='发送结果待核实，只能 reconcile，禁止重发')
    try:
        response = bridge('click', pid=pid, jid=jid, directory=str(jd), fingerprint=receipt['fingerprint'])
        require(response.get('clicked_send_once') is True, '缺少点击回执')
    except (OSError, ValueError, KeyError) as error:
        receipt.update(state='unknown', command_sent=None)
        core.write_json(jd/'dispatch.json', receipt)
        job.update(state='dispatch_unknown', updated_at=core.now())
        core.write_json(jd/'job.json', job)
        raise core.WorkflowError(result['next']+'。'+str(error)) from error
    stamp = core.now()
    core.write_json(jd/'official-ui-send.json', dict(clicked_send_once=True, at=stamp,
                    task_name=receipt['expected_task_name'], fingerprint=receipt['fingerprint']))
    receipt.update(command_sent=True, state='ui_sent', clicked_at=stamp)
    core.write_json(jd/'dispatch.json', receipt)
    result.update(executed=True, clicked_send_once=True)
    # This window starts after the click. send_deadline only limits when
    # the UI may click. Never repeat the click, even on a telemetry timeout.
    started = time.monotonic()
    for offset in range(0, 61, 2):
        remaining = started + offset - time.monotonic()
        if remaining > 0:
            time.sleep(remaining)
        elif offset and remaining <= -2:
            continue  # Slow GET: skip missed ticks rather than issuing a burst.
        try:
            observation = official.reconcile(pid, jid, client=client, record_unmatched=offset in (0, 60))
        except httpx.TransportError:
            continue
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code >= 500:
                continue
            break
        except (OSError, ValueError, KeyError, httpx.HTTPError):
            break
        if observation['fresh'] and observation['matching_task']:
            result.update(printer_accepted=True, device_state=observation['device_state'],
                          next='设备已读回本次任务，继续观察实际出料和首层')
            break
    return result


def match_observation(jd, job, receipt, live):
    title = job['mapping']['studio_dialog']['title']
    previous = receipt.get('execution_binding', {})
    if (not matches_name(live, title) or title != receipt.get('expected_task_name')
            or receipt.get('artifact_sha256') != job['artifact_sha256']
            or not (jd/'studio-click.claim').is_file()
            or (jd/'studio-click.claim').read_text() != receipt.get('fingerprint')):
        return None
    if previous.get('method') == 'studio_dialog_transition':
        return previous
    # Bind a new, active task, never infer a send from an old FINISH or an idle printer.
    stamp = live.get('last_print_update')
    if (type(stamp) in (int, float) and stamp > receipt['baseline_update']
            and dt.datetime.fromisoformat(receipt['created_at']).timestamp()-5 <= stamp
            <= dt.datetime.fromisoformat(receipt['send_deadline']).timestamp()+180
            and live.get('state') in {'PREPARE','PREPARING','HEATING','RUNNING','PAUSE','PAUSED'}):
        return dict(method='studio_dialog_transition', print_name=title, observed_update=stamp)
    return None
