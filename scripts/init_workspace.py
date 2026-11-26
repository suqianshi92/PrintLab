"""Initialize an empty local workspace while preserving every existing file."""
from __future__ import annotations
import json
import os
from pathlib import Path
from printlab.platforms import venv_python, tool_defaults, protect_directory

SOURCE_ROOT = Path(__file__).resolve().parent.parent
ROOT = Path(os.environ.get('PRINTLAB_ROOT', SOURCE_ROOT)).expanduser().resolve()


def copy_new(source, destination):
    """Seed shipped context without replacing user edits or following links."""
    if not source.is_file() or source.is_symlink():
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with destination.open('xb') as stream:
            stream.write(source.read_bytes())
    except FileExistsError:
        pass


def seed_context():
    if SOURCE_ROOT == ROOT:
        return
    for name in ('AGENTS.md', 'README.md'):
        copy_new(SOURCE_ROOT / name, ROOT / name)
    # Copy only shipped guidance, not arbitrary documents/device records from
    # a source checkout that may itself have been used as a workspace.
    for name in ('workflow.md', 'lessons.md', 'image-to-print.md',
                 'cad-master-design.md', 'official-studio-dispatch.md', 'x2d-final-review.md'):
        copy_new(SOURCE_ROOT / 'Context' / name, ROOT / 'Context' / name)
    for name in ('Materials', 'Publishing', 'References', 'Shopping', 'Taste'):
        relative = Path('Library') / name / 'README.md'
        copy_new(SOURCE_ROOT / relative, ROOT / relative)
    for source in (SOURCE_ROOT / 'docs').rglob('*.md'):
        copy_new(source, ROOT / source.relative_to(SOURCE_ROOT))


def write_new(path, value, private=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = 0o600 if private else 0o644
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    except FileExistsError:
        return False
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        stream.write(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    return True


def main():
    seed_context()
    for folder in ('Project', 'Runtime/private', 'Runtime/logs', 'Library/Devices/X2D',
                   'Library/Materials', 'Library/References', 'Library/Shopping',
                   'Library/Taste/Selections', 'Library/Prepared', 'Context'):
        (ROOT / folder).mkdir(parents=True, exist_ok=True)
    protect_directory(ROOT / 'Runtime/private')
    for name in ('profile.md', 'taste.md', 'agent-policy.json', 'team.md'):
        destination = ROOT / 'Context' / name
        if not destination.exists():
            with destination.open('x', encoding='utf-8') as stream:
                stream.write((SOURCE_ROOT / 'config' / (name + '.example')).read_text(encoding="utf-8").replace('{{workspace_root}}', str(ROOT)))
    configuration = {
        'bambuddy_url': os.environ.get('PRINTLAB_BAMBUDDY_URL', 'http://127.0.0.1:8017'), 'printer_id': None,
        'cad_python': os.environ.get('PRINTLAB_CAD_PYTHON', str(venv_python(ROOT / 'Runtime/venv'))),
        **tool_defaults(),
        'studio_printer_name': None, 'tailscale_ip': None,
    }
    for environment, key in (
        ('PRINTLAB_STUDIO_URL', 'studio_url'),
        ('PRINTLAB_BAMBUDDY_PUBLIC_URL', 'bambuddy_public_url'),
    ):
        if environment in os.environ:
            configuration[key] = os.environ[environment]
    write_new(ROOT / 'Runtime/config.json', configuration)
    write_new(ROOT / 'Runtime/private/bambuddy.json', {'read_api_key': '', 'write_api_key': ''}, private=True)
    write_new(ROOT / 'Library/Devices/X2D/device.json', {
        'schema_version': 1, 'name': '待配置的拓竹打印机', 'model': None,
        'verification_status': 'unconfigured', 'user_confirmed': {},
        'installed': {}, 'unverified': ['机型、喷嘴、打印板、供料连接与材料待核对'],
    })
    installed = ROOT / 'Library/Devices/X2D/installed.md'
    if not installed.exists():
        installed.write_text('# 本机设备\n\n尚未连接。按 docs/SETUP.md 核对设备与耗材。\n', encoding="utf-8")
    print('工作空间已初始化，现有配置与项目已保留。')


if __name__ == '__main__':
    main()
