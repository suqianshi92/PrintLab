"""Run PrintLab's small Blender CLI subset with the official bpy wheel."""
import runpy
import sys


def main():
    import bpy
    args = sys.argv[1:]
    if args == ['--version']:
        print('Blender ' + bpy.app.version_string + ' (headless bpy)')
        return
    try:
        split = args.index('--')
    except ValueError:
        split = len(args)
    options, trailing = args[:split], args[split + 1:]
    script = None
    index = 0
    while index < len(options):
        flag = options[index]
        if flag in {'--background', '-b'}:
            index += 1
        elif flag == '--factory-startup':
            bpy.ops.wm.read_factory_settings(use_empty=False)
            index += 1
        elif flag in {'--python', '--python-exit-code'} and index + 1 < len(options):
            if flag == '--python':
                script = options[index + 1]
            index += 2
        else:
            raise SystemExit(f'Unsupported headless Blender option: {flag}')
    if not script:
        raise SystemExit('The headless Blender launcher requires --python SCRIPT')
    # Blender scripts conventionally consume only arguments after --.
    sys.argv = ['blender', '--', *trailing]
    runpy.run_path(script, run_name='__main__')


if __name__ == '__main__':
    main()
