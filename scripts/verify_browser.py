"""Verify the actual server and browser using a temporary synthetic project."""
import json
import datetime as dt
import io
from PIL import Image
import os
from pathlib import Path
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent


def verify_project_creation(page, base, workspace, output):
    """Only exercise the local disposable workspace. Drop one committed response."""
    page.goto(base + '/#/overview')
    page.get_by_role('button', name='新想法', exact=True).click()
    dialog = page.get_by_role('dialog', name='让一个想法开始')
    name = dialog.get_by_label('想做什么')
    expect(name).to_be_focused()
    create = dialog.get_by_role('button', name='创建项目', exact=True)
    expect(create).to_be_disabled()
    name.fill('桌面花瓶 Vase')
    dialog.get_by_label('它要解决什么问题').fill('插花')
    dialog.get_by_label('已知尺寸或参考').fill('高度 160 mm')
    # Avoid modifying the system clipboard while checking both copy paths.
    page.evaluate("""Object.defineProperty(navigator, 'clipboard', {
        configurable:true, value:{writeText:async text => {window.copiedText = text}}
    })""")
    before = set((workspace / 'Project').glob('P*-*'))
    for label, kind in [('实用品', 'functional'), ('造型', 'sculpture')]:
        dialog.get_by_role('radio', name=label).check()
        dialog.get_by_role('button', name='复制需求到对话').click()
        expect(dialog.get_by_role('button', name='已复制，回到对话粘贴')).to_be_visible()
        prompt = page.evaluate('window.copiedText')
        assert '--kind ' + kind in prompt and '高度 160 mm' in prompt
    assert set((workspace / 'Project').glob('P*-*')) == before
    page.screenshot(path=str(output / 'project-create.png'), animations='disabled')

    attempts = []

    def lose_response(route):
        if route.request.method != 'POST':
            return route.continue_()
        attempts.append(route.request.post_data_json)
        if len(attempts) == 1:
            response = route.fetch()
            assert response.status == 201
            return route.abort()
        if len(attempts) == 2:
            return route.abort()
        return route.continue_()

    endpoint = base + '/api/projects'
    page.route(endpoint, lose_response)
    create.click()
    alert = dialog.get_by_role('alert')
    expect(alert).to_contain_text('未收到保存结果')
    retry = dialog.get_by_role('button', name='重新连接并重试')
    retry.click()
    expect(alert).to_contain_text('未收到保存结果')
    page.reload()
    expect(name).to_have_value('桌面花瓶 Vase')
    expect(dialog.get_by_role('radio', name='造型')).to_be_checked()
    assert len(attempts) == 2
    desktop = page.viewport_size
    page.set_viewport_size({'width': 320, 'height': 640})
    assert dialog.evaluate('el => el.scrollWidth <= el.clientWidth')
    retry.scroll_into_view_if_needed()
    page.screenshot(path=str(output / 'project-retry-mobile.png'), animations='disabled')
    retry.click()
    expect(dialog).not_to_be_visible()
    expect(page.get_by_role('heading', level=1, name='桌面花瓶 Vase', exact=True)).to_be_visible()
    page.unroute(endpoint, lose_response)
    assert len(attempts) == 3 and attempts[0] == attempts[1] == attempts[2], attempts
    saved, = set((workspace / 'Project').glob('P*-*')) - before
    data = json.loads((saved / 'project.json').read_text(encoding='utf-8'))
    assert data['kind'] == 'sculpture' and page.url.endswith('/projects/' + data['id'])
    assert data['creation_request']['id'] == attempts[0]['request_id']
    assert '高度 160 mm' in (saved / 'brief.md').read_text(encoding='utf-8')
    assert not list((saved / 'Print').iterdir())
    assert page.evaluate("sessionStorage.getItem('printlab-pending-project-v1')") is None
    page.set_viewport_size(desktop)
    page.goto(base + '/#/projects')
    page.get_by_role('button', name='新想法', exact=True).click()
    expect(name).to_have_value('')
    name.fill('---')
    create.click()
    expect(dialog.get_by_role('alert')).to_contain_text('文字或数字')
    assert page.evaluate("sessionStorage.getItem('printlab-pending-project-v1')") is None
    name.fill('普通挂钩')
    page.evaluate("Object.defineProperty(navigator, 'clipboard', {configurable:true, value:null})")
    dialog.get_by_role('button', name='复制需求到对话').click()
    assert '--kind functional' in dialog.get_by_label('复制下面的内容到对话').input_value()
    create.click()
    expect(page.get_by_role('heading', level=1, name='普通挂钩', exact=True)).to_be_visible()
    second, = set((workspace / 'Project').glob('P*-*')) - before - {saved}
    assert json.loads((second / 'project.json').read_text(encoding='utf-8'))['kind'] == 'functional'
    assert not list((second / 'Print').iterdir())

    # Try design colors before connecting a printer.
    page.get_by_role('link', name='设计配色').click()
    swatches = page.locator('.cs-swatch')
    expect(swatches).to_have_count(12)
    swatches.first.click()
    page.get_by_role('button', name='确认配色', exact=True).click()
    expect(page.get_by_role('button', name='已确认', exact=True)).to_be_disabled()
    swatches.nth(1).click()
    restore = page.get_by_role('button', name='还原已确认配色')
    expect(restore).to_be_visible()
    page.reload()
    restore.click()
    expect(swatches.first).to_have_attribute('aria-pressed', 'true')
    expect(page.get_by_role('button', name='已确认', exact=True)).to_be_disabled()
    book = json.loads((second / 'Review/colors.json').read_text(encoding='utf-8'))
    design = book['versions'][book['last']]
    assert design['assignments'] == design['confirmed']['assignments']
    assert not list((second / 'Print').iterdir())
    page.screenshot(path=str(output / 'design-colors.png'), animations='disabled')


def verify_project_deletion(page, base, workspace, project, sibling, output):
    def directory(item):
        return workspace / 'Project' / f"{item['id']}-{item['slug']}"

    target = directory(project)
    original = workspace / 'original.stl'
    original.write_bytes(b'solid original\nendsolid original\n')
    imported = target / 'Sources' / 'project-only-copy.stl'
    shutil.copyfile(original, imported)
    source = original.read_bytes()
    sibling_metadata = directory(sibling) / 'project.json'
    sibling_before = sibling_metadata.read_bytes()

    page.goto(base + '/#/projects')
    page.get_by_role('heading', name=project['name'], exact=True).click()
    delete = page.get_by_role('button', name='删除项目', exact=True)
    delete.click()
    dialog = page.get_by_role('dialog')
    expect(dialog).to_contain_text(project['name'])
    expect(dialog).to_contain_text(project['id'])
    cancel = dialog.get_by_role('button', name='取消', exact=True)
    expect(cancel).to_be_focused()
    dialog.screenshot(path=str(output / 'delete-project-confirmation.png'), animations='disabled')
    cancel.click()
    expect(dialog).not_to_be_visible()
    assert imported.read_bytes() == source

    desktop = page.viewport_size
    page.set_viewport_size({'width': 390, 'height': 844})
    # Emulate another local tab already checking a job. No printer is configured.
    operation = workspace / 'Runtime/workbench/operations' / ('a' * 32 + '.json')
    operation.parent.mkdir(parents=True, exist_ok=True)
    operation.write_text(json.dumps({'project_id': project['id'], 'state': 'checking'}),
                         encoding='utf-8')
    delete.click()
    confirm = dialog.get_by_role('button', name='永久删除', exact=True)
    confirm.click()
    expect(dialog.get_by_role('alert')).to_contain_text('暂时无法删除')
    assert imported.read_bytes() == source
    operation.unlink()
    confirm.click()
    page.wait_for_url(base + '/#/projects')
    expect(page.get_by_role('status')).to_contain_text(project['name'])
    sibling_card = page.get_by_role('heading', name=sibling['name'], exact=True)
    target_card = page.get_by_role('heading', name=project['name'], exact=True)
    expect(sibling_card).to_be_visible()
    expect(target_card).to_have_count(0)
    assert not target.exists()
    assert not list(workspace.rglob(imported.name)), 'Project source still on disk'
    assert original.read_bytes() == source
    assert sibling_metadata.read_bytes() == sibling_before
    page.reload()
    expect(sibling_card).to_be_visible()
    expect(target_card).to_have_count(0)
    page.set_viewport_size(desktop)


def main():
    output = ROOT / 'Runtime/verification'
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='PrintLab browser 中文 ') as temporary:
        workspace = Path(temporary).resolve()
        for name in ('Context', 'config', 'Templates'):
            shutil.copytree(ROOT / name, workspace / name)
        for name in ('profile.md', 'taste.md', 'team.md', 'agent-policy.json'):
            target = workspace / 'Context' / name
            if not target.exists():
                target.write_text((workspace / 'config' / (name + '.example')).read_text(encoding='utf-8'), encoding='utf-8')
        (workspace / 'Harness/studio').mkdir(parents=True)
        shutil.copytree(ROOT / 'Harness/studio/dist', workspace / 'Harness/studio/dist')
        shutil.copy2(ROOT / 'AGENTS.md', workspace / 'AGENTS.md')
        environment = {**os.environ, 'PRINTLAB_ROOT': str(workspace), 'PYTHONUTF8': '1',
                       'PYTHONPATH': str(ROOT / 'Harness')}
        subprocess.run([sys.executable, str(ROOT / 'scripts/init_workspace.py')],
                       env=environment, check=True, capture_output=True)
        command = [sys.executable, '-X', 'utf8', '-m', 'printlab.cli']
        created = subprocess.check_output([*command, 'new', 'Windows 中文工作流验收',
                                          '--brief', '验证用途与尺寸记录'], env=environment)
        project = json.loads(created)
        disposable = json.loads(subprocess.check_output(
            [*command, 'new', '待删除的临时作品'], env=environment))
        # Synthetic recovered images exercise the real document route and Gallery rendering.
        preview_dir = workspace / 'Library/References/PrintHistory/CloudPreviews'
        preview_dir.mkdir(parents=True)
        image = io.BytesIO()
        Image.new('RGB', (8, 8), 'red').save(image, format='PNG')
        (preview_dir / 'fixture.png').write_bytes(image.getvalue())
        config_path = workspace / 'Runtime/config.json'
        config = {}
        config['printer_id'] = 2
        config_path.write_text(json.dumps(config), encoding='utf-8')
        rows = [{'id': f'archive-{i}', 'archive_id': i, 'printer_id': 2, 'name': kind,
                 'status': 'completed', 'is_print_event': True,
                 'model_preview': {'kind': kind, 'url': '/api/documents/Library/References/PrintHistory/CloudPreviews/fixture.png'}}
                for i, kind in enumerate(['cloud_plate', 'reference_plate', 'sliced_plate'], 1)]
        cache = workspace / 'Runtime/history/latest.json'
        cache.parent.mkdir(parents=True)
        cache.write_text(json.dumps({'printer_id': 2, 'updated_at': dt.datetime.now(dt.timezone.utc).isoformat(),
                                     'items': rows, 'counts': {'prints': 3}, 'coverage': {'cloud_history_synced': False}}), encoding='utf-8')
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            port = listener.getsockname()[1]
        log = (output / 'server.log').open('w', encoding='utf-8')
        process = subprocess.Popen([sys.executable, '-X', 'utf8', str(ROOT / 'Harness/serve.py'),
                                    'studio', '--port', str(port)], env=environment, stdout=log, stderr=log)
        base = f'http://127.0.0.1:{port}'
        try:
            for attempt in range(100):
                if process.poll() is not None:
                    raise RuntimeError('Server exited before becoming healthy')
                try:
                    with urllib.request.urlopen(base + '/api/health', timeout=1) as response:
                        assert json.load(response)['ok']
                    break
                except OSError:
                    time.sleep(.2)
            else:
                raise RuntimeError('Server startup timed out')
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                page = browser.new_page(viewport={'width': 1440, 'height': 1000})
                failures = []
                page.on('pageerror', lambda error: failures.append(str(error)))
                page.goto(base)
                page.get_by_role('heading', name='把想法，做成实物。', exact=True).wait_for()
                page.get_by_role('heading', name='我的打印图册', exact=True).scroll_into_view_if_needed()
                page.get_by_text('配置板预览', exact=True).wait_for()
                page.get_by_text('原模型参考', exact=True).wait_for()
                page.get_by_text('切片模型预览', exact=True).wait_for()
                page.wait_for_function("Array.from(document.querySelectorAll('.gallery-cover img')).filter(i => i.complete && i.naturalWidth === 8).length === 3")
                page.screenshot(path=str(output / 'recovered-previews.png'), full_page=True, animations='disabled')
                checked = []
                for route, title in [('onboarding', '配置与队伍'), ('projects', '项目图册'), ('prepared', '待打印'),
                                     ('history', '每一次打印，都在这里。'), ('favorites', '灵感收藏'),
                                     ('shop', '购物清单'), ('library', '资料与经验'), ('device', '设备与材料')]:
                    page.goto(base + '/#/' + route)
                    page.get_by_role('heading', name=title, exact=True).wait_for()
                    checked.append(route)
                page.goto(base + '/#/onboarding')
                page.get_by_role('heading', name='Sarah · 3D 打印顾问', exact=True).wait_for()
                page.get_by_role('heading', name='Mike · 工作流设计师', exact=True).wait_for()
                assert page.get_by_role('button', name='让 Agent 接着配置').count() == 1
                page.get_by_role('button', name='Context/profile.md', exact=True).click()
                page.get_by_role('dialog').wait_for()
                assert '加载失败' not in page.get_by_role('dialog').inner_text()
                page.keyboard.press('Escape')
                page.screenshot(path=str(output / 'onboarding-desktop.png'), full_page=True, animations='disabled')
                page.goto(base + '/#/projects/' + project['id'])
                page.get_by_role('heading', name='Windows 中文工作流验收', exact=True).wait_for()
                assert '验证用途与尺寸记录' in page.locator('main').inner_text()
                page.screenshot(path=str(output / 'project-desktop.png'), full_page=True, animations='disabled')
                verify_project_deletion(page, base, workspace, disposable, project, output)
                verify_project_creation(page, base, workspace, output)
                page.goto(base + '/#/prepared')
                # An empty shelf has no Studio task and must not ask for desktop permissions.
                assert page.get_by_role('button', name='启用发送助手', exact=True).count() == 0
                page.screenshot(path=str(output / 'prepared-desktop.png'), full_page=True, animations='disabled')
                page.set_viewport_size({'width': 390, 'height': 844})
                page.goto(base + '/#/onboarding')
                page.get_by_role('heading', name='配置与队伍', exact=True).wait_for()
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                page.screenshot(path=str(output / 'onboarding-mobile.png'), full_page=True, animations='disabled')
                page.goto(base + '/#/projects')
                page.get_by_role('heading', name='项目图册', exact=True).wait_for()
                page.screenshot(path=str(output / 'projects-mobile.png'), full_page=True, animations='disabled')
                assert failures == [], failures
                browser.close()
            result = {'ok': True, 'os': platform.platform(), 'python': sys.version,
                      'pages': checked, 'unicode_project': True, 'recovered_preview_images': 3, 'browser_errors': failures,
                      'project_create': 'copied both kinds, replayed lost response across reload, checked disk',
                      'design_colors': 'offline swatches, confirm, change, reload, restore, checked disk',
                      'project_delete': 'cancelled, blocked while busy, confirmed, verified on disk and after reload',
                      'printing': 'synthetic data only'}
            (output / 'browser.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
            print(json.dumps(result, ensure_ascii=False))
        finally:
            process.terminate()
            process.wait(timeout=20)
            log.close()


if __name__ == '__main__':
    main()
    subprocess.run([sys.executable, str(ROOT / 'scripts/verify_prepared_browser.py')], check=True)
