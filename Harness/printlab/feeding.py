"""User-confirmed external spool, separate from inventory and printer telemetry.

One record per selected printer. Its hash binds a slice/approval to the physical
load declaration; changing or unloading the spool invalidates older jobs.
"""
import re
from . import core, machine_profiles, workspace

DOCUMENT = 'Library/Materials/loaded-external.json'


def current():
    path = core.safe_path(core.ROOT, DOCUMENT, require_file=False)
    return {'path': DOCUMENT, 'sha256': core.digest(path) if path.is_file() else None,
            'record': core.read_json(path, {})}


def confirm(data, source, expected_sha256):
    if not isinstance(data, dict) or set(data) - {'loaded', 'material', 'color', 'name', 'profile_id', 'inventory_id'}:
        raise core.WorkflowError('Unsupported external spool fields')
    if type(data.get('loaded')) is not bool:
        raise core.WorkflowError('Explicit loaded:true or loaded:false is required')
    pid = core.config().get('printer_id')
    card = core.read_json(core.ROOT / workspace.DOCUMENTS['device'], {})
    model = card.get('user_confirmed', {}).get('model') or card.get('model')
    if type(pid) is not int or not machine_profiles.single_nozzle_model(model):
        raise core.WorkflowError('Select an actual supported single-nozzle printer before confirming a load')
    source = workspace.required_text(source, 'User confirmation source')
    record = {'printer_id': pid, 'bambuddy_url': core.config().get('bambuddy_url'), 'model': machine_profiles.model_id(model), 'loaded': data['loaded'],
              'basis': 'user_confirmation', 'source': source, 'confirmed_at': core.now()}
    if data['loaded']:
        for key in ('material', 'name', 'color', 'profile_id'):
            record[key] = workspace.required_text(data.get(key), key, 200)
        record['material'] = record['material'].upper()
        record['color'] = record['color'].lstrip('#').upper()
        if not re.fullmatch('[0-9A-F]{8}', record['color']):
            raise core.WorkflowError('Color must be an explicit eight-digit RGBA value')
        if data.get('profile_id') is not None:
            record['profile_id'] = workspace.required_text(data['profile_id'], 'profile_id', 200)
        if data.get('inventory_id') is not None:
            if type(data['inventory_id']) is not int or data['inventory_id'] <= 0:
                raise core.WorkflowError('inventory_id must be a positive existing spool ID')
            from .bambuddy import inventory
            ledger = inventory()
            spool = next((s for s in ledger['items'] if s.get('id') == data['inventory_id']), None)
            if not spool or spool.get('archived_at') or str(spool.get('material', '')).upper() != record['material'] or str(spool.get('rgba', '')).lstrip('#').upper() != record['color']:
                raise core.WorkflowError('Inventory spool is unavailable or differs from the confirmed material/color')
            record['inventory_id'] = data['inventory_id']
    # Same lock as dispatch: a load change cannot race an upload/start transaction.
    with core.lock('printer'), core.lock('shared-context'):
        path = core.safe_path(core.ROOT, DOCUMENT, require_file=False)
        workspace.check_version(path, expected_sha256)
        core.write_json(path, record)
    return current()


def is_external(mapping):
    return mapping.get('use_ams') is False


def default_mapping():
    card = core.read_json(core.ROOT / workspace.DOCUMENTS['device'], {})
    if card.get('user_confirmed', {}).get('feeding_mode') != 'external':
        return {}
    saved = current()
    record = saved['record']
    selected = card.get('user_confirmed', {}).get('model') or card.get('model')
    if (record.get('loaded') is not True or record.get('printer_id') != core.config().get('printer_id')
            or record.get('model') != machine_profiles.model_id(selected)
            or record.get('bambuddy_url') != core.config().get('bambuddy_url')):
        return {}
    from . import linux_studio
    transport = 'bambu_studio' if linux_studio.enabled() and record['model'] == 'A2L' else 'bambuddy_queue'
    return {'transport': transport, 'use_ams': False, 'ams_mapping': [254],
            'extruder_mapping': [0], 'routing_verified': True,
            'external_spool_sha256': saved['sha256'], 'filament_types': [record['material']],
            'filament_colours': [record['color']], 'material_display_names': [record['name']],
            'inventory_ids': [record.get('inventory_id')]}


def bound_record(mapping, printer_id=None, model=None):
    saved = current()
    record = saved['record']
    if (not saved['sha256'] or mapping.get('external_spool_sha256') != saved['sha256']
            or record.get('bambuddy_url') != core.config().get('bambuddy_url')
            or record.get('loaded') is not True
            or record.get('printer_id') != (printer_id if printer_id is not None else core.config().get('printer_id'))
            or model is not None and record.get('model') != machine_profiles.model_id(model)):
        raise core.WorkflowError('External spool changed, unloaded or unconfirmed; prepare this job with the current load')
    if mapping.get('ams_mapping') != [254] or mapping.get('extruder_mapping') != [0]:
        raise core.WorkflowError('External single-spool route requires one filament and one nozzle; automatic multi-material changes are unavailable')
    return record


def effective_status(status, mapping, model=None):
    """Validate reported conflicts, then supply explicitly labelled user evidence.

    Never refresh telemetry timestamps or synthesize sensor presence/quantity.
    """
    if not is_external(mapping):
        return status
    record = bound_record(mapping, status.get('id'), model)
    if not machine_profiles.single_nozzle_model(model or record['model']):
        raise core.WorkflowError('External adapter only covers supported single-nozzle machines')
    trays = status.get('vt_tray') or []
    if not isinstance(trays, list) or len(trays) > 1 or trays and trays[0].get('id') != 254:
        raise core.WorkflowError('Unexpected external feed identity; verify actual printer telemetry')
    tray = trays[0] if trays else {}
    if tray.get('exists') is False or tray.get('state') in (9, 10):
        raise core.WorkflowError('Device reports an empty external feed; reload or resolve the conflicting report')
    for key, expected in (('tray_type', record['material']), ('tray_color', record['color'])):
        value = tray.get(key)
        if value and str(value).lstrip('#').upper() != expected:
            raise core.WorkflowError('Device external material/color conflicts with user-confirmed load')
    if record.get('profile_id') and tray.get('tray_info_idx') and record['profile_id'] != tray['tray_info_idx']:
        raise core.WorkflowError('Device external filament preset conflicts with user confirmation')
    declared = {**tray, 'id': 254, 'tray_type': record['material'], 'tray_color': record['color'],
                'confirmation_basis': 'user_confirmation'}
    if record.get('profile_id'):
        declared['tray_info_idx'] = record['profile_id']
    return {**status, 'vt_tray': [declared]}
