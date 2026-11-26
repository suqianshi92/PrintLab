"""Add a read-only status timestamp to the pinned Bambuddy image.

No API permissions, printer commands, persistence or queue semantics change.
Refuse changed upstream anchors instead of silently applying to another version.
"""
from pathlib import Path


def patch(root=Path('/app/backend/app')):
    changes = {
        'services/bambu_mqtt.py': [
            ('    last_ams_update: float = 0.0', '    last_ams_update: float = 0.0\n    last_print_update: float = 0.0'),
            ('                self._update_state(print_data)',
             '                self._update_state(print_data)\n'
             '                # PrintLab: only successfully processed status, not command ACKs.\n'
             '                if isinstance(print_data.get("gcode_state"), str):\n'
             '                    self.state.last_print_update = time.time()'),
        ],
        'schemas/printer.py': [('    last_ams_update: float = 0.0',
                                '    last_ams_update: float = 0.0\n    last_print_update: float = 0.0')],
        'api/routes/printers.py': [('        last_ams_update=state.last_ams_update,',
                                  '        last_ams_update=state.last_ams_update,\n        last_print_update=state.last_print_update,')],
    }
    outputs = {}
    for rel, replacements in changes.items():
        path = root / rel
        value = path.read_text()
        for before, after in replacements:
            if value.count(before) != 1 or after in value:
                raise RuntimeError(f'Bambuddy source changed: {rel}')
            value = value.replace(before, after)
        compile(value, str(path), 'exec')
        outputs[path] = value
    for path, value in outputs.items():
        path.write_text(value)


if __name__ == '__main__':
    patch()
