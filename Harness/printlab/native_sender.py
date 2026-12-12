"""Workbench access to the approved X2D native eMMC dispatch adapter."""
from pathlib import Path
from . import core, native


def capability(report):
    blockers = []
    pid, jid = report.get('project_id'), report.get('job_id')
    if not pid or not jid:
        return {'available': False, 'kind': 'bambu_native', 'message': '请选择已绑定具体设备的待打印任务'}
    job = core.read_json(core.job_path(pid, jid) / 'job.json', {})
    if job.get('mapping', {}).get('transport') != 'bambu_native':
        blockers.append('任务尚未明确绑定原生内置 eMMC 通道（bambu_native）')
    from .machine_profiles import model_id
    if model_id(job.get('sliced_printer_model')) != 'X2D':
        blockers.append('Native workbench dispatch is limited to an explicitly identified X2D')
    dev_mode = report.get('transport', {}).get('developer_mode')
    if dev_mode is not True:
        blockers.append('设备未报告开发者模式已启用，原生通道不可用')
    device_state = report.get('device', {}).get('state')
    if device_state not in {'IDLE', 'FINISH'}:
        blockers.append(f'原生通道需要设备处于 IDLE 或已清板的 FINISH 状态（当前：{device_state or "未知"}）')
    if any(c.get('id') == 'diagnostics' and c.get('status') == 'blocked' for c in report.get('checks', [])):
        blockers.append('设备存在活动 HMS 故障告警，请先清除后再发打印')
    client_path = core.ROOT / 'Harness/native-client.mjs'
    toolchain = core.read_json(core.ROOT / 'Harness/native-toolchain.json', {})
    node_path = toolchain.get('node', {}).get('path')
    helper_path = toolchain.get('helper_path')
    if not client_path.is_file() or not toolchain:
        blockers.append('原生适配器或工具链锁定文件缺失')
    elif not node_path or not Path(node_path).is_file():
        blockers.append('锁定的 Node 运行时不可用')
    elif not helper_path or not Path(helper_path).is_file():
        blockers.append('原生发送助手二进制（bambu-native-print）缺失')
    return {
        'available': not blockers,
        'kind': 'bambu_native',
        'blockers': blockers,
        'message': '；'.join(blockers) if blockers else '可通过 X2D 原生内置 eMMC 通道发送（不依赖 Studio 窗口），设备接受与首层须另行读回',
        'independent_dispatch_verified': False,
        'limitations': [
            '要求 X2D 保持 LAN Only + 开发者模式开启且无活动 HMS 告警',
            '要求本机工作台服务具备 macOS 本地网络访问权限',
            '发送结果未知时先对账，严禁自动重发',
        ],
    }


def dispatch(pid, jid):
    # Reuses approval, file binding, offline audit, printer lock and durable receipts.
    receipt_path = core.job_path(pid, jid) / 'dispatch.json'
    try:
        result = native.submit(pid, jid, execute=True)
    except Exception as exc:
        if not receipt_path.exists():
            from .studio_bridge import BeforeSendError
            raise BeforeSendError(str(exc)) from exc
        raise
    receipt = core.read_json(receipt_path, {})
    return {
        'command_sent': receipt.get('state') in {'submitted', 'unknown'},
        'executed': False,
        'transport': 'bambu_native',
        'storage': receipt.get('storage', 'internal'),
        'printer_accepted': result.get('matching_task') is True and result.get('fresh') is True,
    }
