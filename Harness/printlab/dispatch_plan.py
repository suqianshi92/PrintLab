"""Offline route advice before permissions or task creation; never a print preflight."""
from . import core, machine_profiles


def queue_adapter_issues(model, use_ams):
    issues = []
    if not machine_profiles.single_nozzle_model(model):
        issues.append('当前队列适配范围为 A1、A1 mini、A2L、P1S 和 X1 Carbon。')
    if type(use_ams) is not bool:
        issues.append('必须明确选择 AMS 或外挂单卷供料。')
    return issues


def plan(*, model=None, feeding='unknown', permission='unknown', keep_cloud=False):
    """Use explicit facts only; presence of an AMS does not select its feeding route."""
    if feeding not in {'ams', 'external', 'manual', 'unknown'} or permission not in {'unknown', 'granted', 'declined'}:
        raise core.WorkflowError('Invalid route preference')
    source = 'explicit_argument'
    if not model:
        card = core.read_json(core.ROOT / 'Library/Devices/X2D/device.json', {})
        model = card.get('user_confirmed', {}).get('model') or card.get('model')
        source = 'device_card_not_live'
    if feeding == 'unknown':
        card = core.read_json(core.ROOT / 'Library/Devices/X2D/device.json', {})
        saved_model = card.get('user_confirmed', {}).get('model') or card.get('model')
        if machine_profiles.model_id(saved_model) == machine_profiles.model_id(model):
            feeding = card.get('user_confirmed', {}).get('feeding_mode') or 'unknown'
    result = {
        'scope': 'setup_advice_only', 'executed': False, 'ready_to_print': False,
        'model': machine_profiles.model_id(model) or None, 'model_source': source,
        'feeding': feeding, 'permission_choice': permission,
        'preferred_route': None, 'reasons': [], 'permissions_to_recommend': [],
        'fallback': ['official_studio', 'manual_studio'],
        'before_dispatch': [
            '先核对旧任务、回执和队列；结果未知时停止发送，不能换通道重发。',
            '按具体任务核对文件、设备、材料和清板确认，再通过统一批准与发送入口执行。',
        ],
        'limits': '仅判断本版路线范围；未检查网络、实际权限、设备状态或切片，未修改任务。',
    }
    if not model or feeding == 'unknown':
        result.update(next_step='confirm_missing_facts',
                      reasons=['读取已有记录，补齐机型和本次供料方式；不能把检测到 AMS 当作选用 AMS。'])
        return result
    from . import linux_studio
    if linux_studio.enabled() and result['model'] == 'A2L' and feeding in {'external', 'manual'}:
        result.update(preferred_route='official_studio', next_step='studio-bind', fallback=[],
                      reasons=['A2L 手动供料由 SSH Agent 绑定官方 Studio 窗口，确认打印和清板后自动发送一次。Bambuddy 只读。'])
        return result
    if feeding == 'manual':
        result.update(next_step='prepare_studio_fallback', preferred_route='manual_studio',
                      reasons=['自动手动供料流程仅支持 Linux A2L 官方 Studio。'])
        return result
    issues = queue_adapter_issues(model, feeding == 'ams')
    if issues or permission == 'declined' or keep_cloud:
        result.update(preferred_route='official_studio', next_step='prepare_studio_fallback')
        result['reasons'] = issues or [
            '用户拒绝 Bambuddy 控制授权。' if permission == 'declined'
            else '用户要求保留云功能；优先沿用官方 Studio，保持现有网络模式。']
        result['studio_permissions'] = '需要自动操作时才建议对应系统权限；用户拒绝或恢复一次仍失败时交接人工发送。'
        return result
    result.update(preferred_route='bambuddy_queue', next_step=(
        'check_connection_readonly' if permission == 'granted' else 'explain_required_permissions'))
    result['permissions_to_recommend'] = [
        '配置专用写入凭据，授予文件上传、队列管理与启动权限；保留只读凭据。',
        '核对机型和固件的 LAN Only / Developer Mode 要求，说明云功能影响后由用户选择。',
    ] if permission == 'unknown' else []
    result['reasons'] = ['本版有此机型与供料方式的适配；外挂单卷需确认当前装料，实际发送仍须预检和实机验收。']
    return result
