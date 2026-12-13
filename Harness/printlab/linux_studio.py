"""Official A2L single-spool send through an already reviewed Linux Studio dialog."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
import zipfile

import httpx

from . import bambuddy, confirmation, core, feeding, ingest, inspection, machine_profiles, slicer_guard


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


def validate_artifact(jd, job):
    m = job['mapping']
    proof = m['studio_dialog']
    bed = selected_bed(job.get('requested_bed_type'))
    require(proof.get('bed_type') == job.get('curr_bed_type') == job.get('requested_bed_type') == bed,
            'Studio 窗口板型与登记任务不一致，请重新绑定当前切片')
    require(m.get('transport') == 'bambu_studio' and feeding.is_external(m)
            and job['sliced_printer_model'] == 'Bambu Lab A2L' and job['plate'] == 1
            and job['artifact'] == 'studio.gcode' and job['artifact_sha256'] == proof['gcode_sha256']
            and job['input_hashes'] == {'Input/project.3mf': proof['source_sha256']},
            'Studio 任务必须绑定单盘 A2L、外挂单卷和实际切片')
    require(core.digest(core.safe_path(jd, job['artifact'])) == proof['gcode_sha256']
            and core.digest(core.safe_path(jd, 'Input/project.3mf')) == proof['source_sha256'],
            'Studio 工程或切片已变化')


def read_slice(jd, job):
    validate_artifact(jd, job)
    proof = job['mapping']['studio_dialog']
    spool = feeding.bound_record(job['mapping'], job['printer_id'], 'A2L')
    with zipfile.ZipFile(jd/'Input/project.3mf') as z:
        settings = json.loads(z.read('Metadata/project_settings.config'))
    text = (jd/'studio.gcode').read_text()
    header = text.split('; CONFIG_BLOCK_END', 1)[0]
    fields = dict(re.findall(r'^; (\w+) = (.*)$', header, re.M))
    required = dict(printer_model='Bambu Lab A2L', curr_bed_type=job['requested_bed_type'],
                    physical_extruder_map=['0'], filament_map=['1'], nozzle_diameter=['0.4'],
                    filament_type=[spool['material']], filament_ids=[spool['profile_id']])
    if job['requested_bed_type'] == 'Supertack Plate':
        for key in ('supertack_plate_temp_initial_layer', 'supertack_plate_temp'):
            value = fields.get(key, '')
            require(value.isdecimal() and int(value) > 0 and settings.get(key) == [value],
                    '增稳低温板温度缺失或与工程不符 '+key)
    for key, value in required.items():
        require(settings.get(key) == value and fields.get(key) == (value[0] if isinstance(value, list) else value),
                '工程、外挂料与实际切片不符 '+key)
    for key in slicer_guard.FIELDS:
        require(key in settings and fields.get(key) == json.dumps(settings[key], ensure_ascii=False)[1:-1],
                '切片模板与保存工程不一致 '+key)
    color = fields.get('filament_colour', '')
    rgba = color.lstrip('#').upper()
    require(settings.get('filament_colour') == [color]
            and (rgba+'FF' if len(rgba) == 6 else rgba) == spool['color'], '外挂料颜色与实际切片不符')
    duration = re.search(r'total estimated time: ([0-9dhms ]+)$', header, re.M)
    weight = re.search(r'^; total filament weight \[g\] : ([0-9.]+)$', header, re.M)
    require(duration and weight and duration[1].replace(' ', '') == proof['duration']
            and float(weight[1]) == float(proof['weight'].split()[0]) > 0, '窗口用量或时间与实际切片不一致')
    seconds = sum(int(n)*{'d':86400, 'h':3600, 'm':60, 's':1}[u]
                  for n, u in re.findall(r'(\d+)([dhms])', proof['duration']))
    return text, settings, dict(prediction_seconds=seconds, weight_grams=float(weight[1]),
                                kind='slicer_estimate', source='Studio G-code')


def audit(jd, job):
    text, settings, estimates = read_slice(jd, job)
    require(estimates == job.get('estimates') and job['curr_bed_type'] == settings['curr_bed_type'],
            'Studio 用量、时间或板型已变化')
    result = slicer_guard.audit(text, settings)
    require(result['ok'], 'Studio 启动检查未通过 '+', '.join(result['issues']))
    return result


def fresh_status(client, job):
    deadline = time.monotonic()+70
    while True:
        status = client.get(f"printers/{job['printer_id']}/status")
        age = bambuddy.telemetry_age(status)
        if not status.get('connected') or age is None or age <= 30 or time.monotonic() >= deadline:
            return status
        time.sleep(2)  # Wait for passive telemetry, never send a refresh or printer command.


def validate_device(client, job, status):
    proof = job['mapping']['studio_dialog']
    require(status.get('id') == job['printer_id'] and status.get('last_print_update'),
            '缺少目标设备的实时状态')
    temps = status.get('temperatures', {})
    require(temps.get('bed_target') == 0 and temps.get('nozzle_target') == 0, '设备仍在加热或状态不明')
    device = client.get(f"printers/{job['printer_id']}")
    serial = device.get('serial_number')
    require(serial and hashlib.sha256(serial.encode()).hexdigest() == proof['device_sha256'],
            'Studio 选中设备与已登记打印机不一致')
    nozzles = [n.get('nozzle_diameter') for n in status.get('nozzles', []) if n.get('nozzle_diameter')]
    require(nozzles == ['0.4'] and status.get('ams') == [], '需要 A2L 0.4 mm 单喷嘴且未接入 AMS')
    require(not matches_name(status, proof['title']), '设备已有同名任务，请给新工程使用唯一名称以便对账')


def matches_name(status, title):
    return Path(str(status.get('current_print') or '')).name in {title, title+'.gcode', title+'.gcode.3mf'}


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
        require(source.parent == p/'Print'/rev and source.stem.startswith(f'{pid}-{rev}-'),
                '需要当前 Print/版本/项目号-版本-名称.3mf')
        bed_type = selected_bed(bed_type)
        mapping = feeding.default_mapping()
        require(mapping and enabled(), '请检查 A2L 外挂单卷登记及 Linux Studio 设置')
        proof = bridge('snapshot')['dialog']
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
                   sliced_printer_model='Bambu Lab A2L', sliced_filament_types=mapping['filament_types'])
        require(not core.print_configuration_issues(job), '打印配置不完整或已变化')
        bambuddy.ensure_no_active_dispatches(jd)
        with tempfile.TemporaryDirectory(dir=os.environ['PRINTLAB_STUDIO_SESSION']) as temp:
            stage = Path(temp)
            (stage/'Input').mkdir()
            shutil.copyfile(source, stage/'Input/project.3mf')
            shutil.copyfile(stage.parent/'studio.gcode', stage/'studio.gcode')
            job['estimates'] = read_slice(stage, job)[2]
            job['startup_audit'] = audit(stage, job)
            report = inspection.inspect(stage, job)
            require(report['ok'] and report['inspection']['usedFilamentPositions'] == [0]
                    and report['inspection']['filamentNozzleIndices'] == [0], '独立切片检查未通过')
            client = bambuddy.Client()
            try:
                status = fresh_status(client, job)
                bambuddy.verify_machine_identity(client, job)
                validate_device(client, job, status)
                # FINISH is eligible for review only. Actual dispatch requires fresh clear-plate evidence.
                bambuddy.validate_ready(status, mapping, cleared_finished=True, printer_model='A2L')
                bambuddy.validate_native_filaments(status, mapping)
                require(not any(x.get('status') in ('pending', 'printing') for x in client.get('queue/')),
                        '队列中有其他任务')
            finally:
                client.close()
            fingerprint = core.job_fingerprint(p, stage, job)
            require(bridge('check')['dialog'] == proof, 'Studio 窗口在检查期间发生变化')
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
                    transport='bambu_studio', registered=not check_only, executed=False, sha256=job['artifact_sha256'])


def verify_before_reserve(pid, jid, job, approval, report):
    jd = core.job_path(pid, jid)
    require(job.get('project_id') == pid and job.get('id') == jid and approval.get('job_id') == jid,
            '打印任务标识与当前工程不一致')
    require(not any((jd/name).exists() for name in ('studio-click.claim', 'HOLD-DO-NOT-PRINT.md',
                'studio-send-claimed.json', 'official-ui-send.json')), '任务处于暂缓状态或已有发送记录')
    require(core.is_current_attempt(core.project_path(pid), job), '请使用当前打印任务')
    event = approval.get('confirmation_event_id')
    require(event, '需要本次打印和清板的对话确认记录')
    confirmation.approval_facts(pid, jid, event)
    info = report['inspection']
    require(info['usedFilamentPositions'] == [0] and info['filamentNozzleIndices'] == [0]
            and report.get('executed') is False, '独立切片检查不符合单卷要求')
    require(bridge('check')['dialog'] == job['mapping']['studio_dialog'],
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
    for delay in (0, 2, 3, 5):
        time.sleep(delay)
        try:
            observation = official.reconcile(pid, jid, client=client)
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
