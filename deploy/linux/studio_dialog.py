"""Inside LinuxServer Studio, as abc. No network, coordinates or commands from callers."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path('/data/printlab/workspace/Project')
TITLE = '发送打印任务'
# Studio 2.9.2.62, zh_CN, dark, 100%. Custom wx panels have no accessibility action.
# Match only the foreground controls, never an absolute screen position.
# Reviewed 80x32 enabled 发送 buttons, including both observed font sizes
# and two observed fill colours. Never accept a button by its colour or location.
SEND_BUTTONS = {
    'd2c8ae6b782acca7845edcf72e07cfa990cb7df40dd6ba7adef358fca6cd5326',
    'c661a9e6a973f881d65a387686299a76c2b1a386a98606a4b4f63d845b3cd977',
    'bdd1fa4d7f39f1c9b3b8478c5de524e6f0981b6a35092c2941a0509bb3e996af',
}
DEVICE = '4245c05bfcd9be3154c958723583763b9148a00c5c37ef262c0f6a191d3de76e'
EXT = '5c1da8e5a8bd841c379a060cc4683926dcf30557c960044089c68406ff5541d5'
# Dark spools change the contrast of the Ext caption. Match the entire
# reviewed black PETG tile (67 x 52), including material and slot.
BLACK_PETG_EXT_TILE = 'ec977fda29e0b31af537aeb773cc9c3080f55ed0fa30d98e0c079802075aea69'
OFF = '131e70ebe2a406271e7d0426e48f7063408c83786f4cbe9b5a61afa3702f8dc6'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def command(*args):
    return subprocess.check_output(args, text=True, timeout=3).strip()


def digest(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def single(items, label):
    items = list(items)
    require(len(items) == 1, '无法唯一识别 '+label)
    return items[0]


def active():
    return command('xdotool', 'getactivewindow')


def dialog_bed(labels):
    # wx truncates the translated plate label according to font metrics.
    names = {'纹理PEI打印板': 'Textured PEI Plate', '增稳低温打印板': 'Supertack Plate'}
    matches = []
    for label in labels:
        compact = ''.join(label.split()).replace('…', '...')
        for name, bed in names.items():
            if compact == name or (compact.endswith('...') and len(compact[:-3]) >= 2
                                   and name.startswith(compact[:-3])):
                matches.append(bed)
    return single(set(matches), '纹理 PEI 或增稳低温打印板')


def send_button_matches(rgb):
    """Allow up to four pixels of label displacement inside the same control.

    Move only the text, retaining the entire border and every non-background
    pixel. A candidate must reconstruct a reviewed button byte for byte.
    """
    if len(rgb) != 80*32*3:
        return False
    if hashlib.sha256(rgb).hexdigest() in SEND_BUTTONS:
        return True
    rows = [rgb[i:i+240] for i in range(0, len(rgb), 240)]
    fill = rows[16][24:27]
    ink = [(x, y) for y, row in enumerate(rows) for x in range(8, 72)
           if row[3*x:3*x+3] != fill]
    if not ink:
        return False
    xs, ys = zip(*ink)
    left, top = min(xs), min(ys)
    width, height = max(xs)-left+1, max(ys)-top+1
    label = [row[left*3:(left+width)*3] for row in rows[top:top+height]]
    frame = [row[:24] + fill*64 + row[-24:] for row in rows]
    for y in range(max(0, top-4), min(top+4, 32-height)+1):
        for x in range(max(8, left-4), min(left+4, 72-width)+1):
            candidate = frame.copy()
            for i, line in enumerate(label, y):
                candidate[i] = frame[i][:x*3] + line + frame[i][(x+width)*3:]
            if hashlib.sha256(b''.join(candidate)).hexdigest() in SEND_BUTTONS:
                return True
    return False


def manual_checkbox(rgb):
    """Recognize the pinned 18px check_on.svg, not just a green background."""
    require(len(rgb) == 18*18*3, '无法读取外挂多色开关')
    if hashlib.sha256(rgb).hexdigest() == OFF:
        return False

    def color(x,y):
        i = (y*18+x)*3
        return rgb[i:i+3]

    def green(x,y):
        r,g,b = color(x,y)
        return g > 115 and g-r > 60 and g-b > 38

    # The check mark runs from (4,8) via (9,12) to (15,6).
    def white(x,y):
        return any(min(color(u,v)) > 175 for u in range(x-1,x+2) for v in range(y-1,y+2))

    require(all(green(x,y) for x,y in ((3,3),(14,3),(3,14),(14,14),(8,5)))
            and all(white(x,y) for x,y in ((4,8),(6,10),(8,11),(11,10),(13,7),(14,6)))
            and sum(green(x,y) for x in range(1,17) for y in range(1,17)) >= 190,
            '无法确认外挂料多色开关，请核对选项、缩放和遮挡')
    return True


def ext_tile(rgb):
    require(len(rgb) == 67*52*3, '无法读取耗材映射')
    digest = hashlib.sha256(rgb).hexdigest()
    caption = b''.join(rgb[(67*y+5)*3:(67*y+62)*3] for y in range(24,47))
    # Dark backgrounds change antialiasing and icon contrast. Match the Ext
    # lettering separately, then bind the full tile, including its colour.
    mask = bytes(int(rgb[(67*y+x)*3] > 145) for y in range(26,42) for x in range(26,51))
    require(digest == BLACK_PETG_EXT_TILE or hashlib.sha256(caption).hexdigest() == EXT
            or hashlib.sha256(mask).hexdigest() == '7680c21283bb9dfef9c0972e1a19cfa717aa9b660c932b997fe9466750e8b562',
            '请核对所有实际使用的耗材均映射到 Ext')
    return digest


def panel(pid, title):
    env = Path('/proc', pid, 'environ').read_bytes().split(b'\0')
    for bus in env:
        if bus.startswith(b"DBUS_SESSION_BUS_ADDRESS="):
            os.environ['DBUS_SESSION_BUS_ADDRESS'] = bus.decode().split('=', 1)[1]
    import gi
    gi.require_version('Atspi', '2.0')
    gi.require_version('Gdk', '3.0')
    from gi.repository import Atspi as A, Gdk
    A.init()

    def children(node):
        for i in range(node.get_child_count()):
            child = node.get_child_at_index(i)
            if child:
                yield child

    frame = single((f for app in children(A.get_desktop(0)) if app.get_process_id() == int(pid)
                    for f in children(app) if f.get_name() == TITLE), TITLE)
    labels, boxes = [], {}

    def walk(node):
        if node.get_component_iface():
            r = node.get_extents(A.CoordType.SCREEN)
            if r.x >= 0 and r.y >= 0:
                role = node.get_role_name()
                if role == 'label':
                    labels.append(node.get_name())
                if role in ('panel', 'toggle button'):
                    boxes.setdefault((r.width, r.height), []).append((r.x, r.y))
        for child in children(node):
            walk(child)

    walk(frame)
    require(title in labels, '任务标题不符')
    # Labels may be rounded, translated or hidden. Only use unambiguous
    # readings as a cross-check, never as an identifier.
    def reading(pattern):
        values = {v for v in labels if re.fullmatch(pattern, v, re.I)}
        return values.pop() if len(values) == 1 else None

    weight = reading(r'[0-9]+(?:[.,][0-9]+)?\s*g')
    duration = reading(r'(?:\d+\s*[dhms]\s*)+')
    screen = Gdk.get_default_root_window()

    def capture(size, name, origin=None):
        x, y = origin or single(set(boxes.get(size, [])), name)
        w, h = size
        pic = Gdk.pixbuf_get_from_window(screen, x, y, w, h)
        require(pic and pic.get_n_channels() == 3 and (pic.get_width(), pic.get_height()) == size,
                name+' 控件被遮挡或超出屏幕')
        data, stride = pic.get_pixels(), pic.get_rowstride()
        return b''.join(data[i*stride:i*stride+w*3] for i in range(h))

    def pixels(size, name):
        return hashlib.sha256(capture(size, name)).hexdigest()

    def tiles():
        positions = sorted(set(boxes.get((67,52), [])), key=lambda xy: (xy[1], xy[0]))
        require(positions, '缺少 Ext 耗材映射')
        return [ext_tile(capture((67,52), '耗材', xy)) for xy in positions]

    require(pixels((300,60), 'A2L 0.4 mm') == DEVICE, '设备控件校验失败，请检查型号、缩放和遮挡')
    slots = tiles()
    multi = manual_checkbox(capture((18,18), '外挂多色'))
    require(not multi or '外挂料多色打印' in labels, '未找到官方外挂料多色打印选项')
    require(send_button_matches(capture((80,32), '发送')), '未识别已启用的发送按钮，请检查缩放和遮挡')
    require(slots == tiles(), '校验期间耗材控件已变化')
    proof = dict(bed_type=dialog_bed(labels), duration=duration, weight=weight,
                 slot=slots[0] if len(slots)==1 else slots, ext_count=len(slots), manual_multi=multi,
                 options=pixels((670, 85), '选项'), preview=pixels((198, 198), '预览'))
    return proof, boxes[(80, 32)][0]


def dialog_identity(proof):
    return {k: v for k, v in proof.items() if k not in ('duration', 'display_duration', 'weight')}


def matches_dialog(current, saved):
    actual = dialog_identity(current)
    if 'manual_multi' not in saved and 'ext_count' not in saved and actual.get('manual_multi') is False and actual.get('ext_count') == 1:
        # Pre-upgrade approvals could only describe a single Ext tile.
        del actual['manual_multi'], actual['ext_count']
    return actual == dialog_identity(saved)


def snapshot():
    window = active()
    pid = command('xdotool', 'getwindowpid', window)
    require(os.readlink('/proc/'+pid+'/exe') == '/opt/bambustudio/bin/bambu-studio'
            and command('xdotool', 'getwindowname', window) == TITLE, '请将官方 Studio 最终发送窗口置于前台')
    parent = command('xprop', '-id', window, 'WM_TRANSIENT_FOR').split()[-1]
    require(parent.startswith('0x') and command('xdotool', 'getwindowpid', parent) == pid,
            '找不到当前 Studio 工程')
    title = command('xdotool', 'getwindowname', parent)
    model = single((d for d in Path('/tmp/bamboo_model').glob('*/*#'+pid+'#*')
                    if (d/'lock.txt').is_file() and (d/'lock.txt').read_text().strip() == pid), 'Studio 工程')
    source = Path((model/'origin.txt').read_text().strip()).resolve(strict=True)
    require(source.is_relative_to(ROOT) and source.suffix.lower() == '.3mf' and source.stem == title,
            '工程路径或任务标题不符，请从项目 Print/版本 目录打开已保存的 3MF')
    gcode = single((model/'Metadata').glob('.'+pid+'.*.gcode'), '本次切片')
    require(gcode.is_file() and not gcode.is_symlink() and gcode.stat().st_size > 0, 'Studio 切片无效')
    config = json.loads(Path('/config/.config/BambuStudio/BambuStudio.conf').read_text())
    serial = config['app']['user_last_selected_machine']
    require(serial, 'Studio 尚未选择打印机')
    proof = dict(pid=pid, window=window, title=title, source=str(source), source_sha256=digest(source),
                 gcode_sha256=digest(gcode), device_sha256=hashlib.sha256(serial.encode()).hexdigest())
    ui, origin = panel(pid, title)
    require(active() == window, '前台窗口已改变')
    return {**proof, **ui}, gcode, origin


def pointer_target(x11, display, window, x, y):
    """Resolve the topmost X client at the button, allowing a WM decoration parent."""
    import ctypes as c
    root = c.c_ulong(x11.XDefaultRootWindow(display))
    target = root
    for _ in range(12):
        child = c.c_ulong()
        ok = x11.XTranslateCoordinates(display, root, target, x, y, c.byref(c.c_int()),
                                       c.byref(c.c_int()), c.byref(child))
        require(ok and child.value, '发送控件被遮挡')
        if child.value == int(window):
            return
        target = child
    raise ValueError('发送窗口层级异常')


def verify_target(window, origin, *, click=False):
    """Validate even on a dry run. Do not let another client steal focus between check and click."""
    import ctypes as c
    x, y = origin[0]+40, origin[1]+16
    x11, xtest = c.CDLL('libX11.so.6'), c.CDLL('libXtst.so.6')
    x11.XOpenDisplay.restype = c.c_void_p
    display = c.c_void_p(x11.XOpenDisplay(None))
    require(display.value, '无法连接 Studio 桌面')
    try:
        focus = int(command('xdotool', 'getwindowfocus', '-f'))
        require(active() == window and command('xdotool', 'getwindowfocus') == window, '发送窗口失去焦点')
        x11.XGrabServer(display)
        try:
            current = c.c_ulong()
            x11.XGetInputFocus(display, c.byref(current), c.byref(c.c_int()))
            require(current.value == focus, '发送窗口焦点发生变化')
            pointer_target(x11, display, window, x, y)
            if click:
                require(xtest.XTestFakeMotionEvent(display, -1, x, y, 0), '无法定位发送控件')
                down = xtest.XTestFakeButtonEvent(display, 1, 1, 0)
                up = xtest.XTestFakeButtonEvent(display, 1, 0, 0)
                x11.XSync(display, 0)
                require(down and up, '无法确认发送控件点击结果')
        finally:
            x11.XUngrabServer(display)
    finally:
        x11.XCloseDisplay(display)


def run(request):
    proof, gcode, origin = snapshot()
    verify_target(proof['window'], origin)
    if request['action'] == 'snapshot':
        temp = Path(request['temp']).resolve(strict=True)
        require(temp.parent == Path('/data/printlab/cache/tmp'), '快照路径无效')
        with gcode.open('rb') as src, (temp/'studio.gcode').open('xb') as dest:
            shutil.copyfileobj(src, dest)
    elif request['action'] == 'click':
        jd = Path(request['directory']).resolve(strict=True)
        require(jd.parent.name == 'Print' and jd.parents[2] == ROOT and jd.name == request['jid']
                and jd.parent.parent.name.startswith(request['pid']+'-'), '打印记录目录不匹配')
        job, approval, receipt = [json.loads((jd/name).read_text()) for name in
                                  ('job.json', 'approval.json', 'dispatch.json')]
        require(not (jd/'HOLD-DO-NOT-PRINT.md').exists() and job['state'] == 'dispatching'
                and matches_dialog(proof, job['mapping']['studio_dialog'])
                and job['id'] == receipt['job_id'] == approval['job_id'] == jd.name
                and receipt['state'] == 'awaiting_ui_send' and receipt['command_sent'] is False
                and receipt['artifact_sha256'] == job['artifact_sha256'] == proof['gcode_sha256']
                and receipt['fingerprint'] == approval['fingerprint'] == request['fingerprint']
                and approval.get('confirmation_event_id') and approval['plate_clear'] is True
                and not approval.get('revoked') and job['mapping']['use_ams'] is False
                and job['mapping']['transport'] == receipt['transport'] == 'bambu_studio'
                and dt.datetime.now(dt.timezone.utc) < dt.datetime.fromisoformat(receipt['send_deadline']),
                '发送授权、窗口或切片已变化')
        with (jd/'studio-click.claim').open('x') as claim:
            claim.write(receipt['fingerprint'])
        verify_target(proof['window'], origin, click=True)
        return {'clicked_send_once': True}
    else:
        require(request['action'] == 'check', '未知操作')
    return {'dialog': proof}


if __name__ == '__main__':
    try:
        print(json.dumps(run(json.load(sys.stdin))))
    except ValueError as error:
        print(json.dumps({'error': str(error)}))
    except Exception as error:
        print(json.dumps({'error': 'Studio 检查失败 '+type(error).__name__}))
