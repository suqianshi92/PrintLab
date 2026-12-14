"""Opt-in monitor-only guard for the pinned Bambuddy source; fail on anchor drift."""
import ast
from pathlib import Path


def patch(path=Path('/app/backend/app/services/bambu_mqtt.py')):
    text = path.read_text()
    if 'printlab_monitor' in text:
        raise RuntimeError('Monitor patch already present')
    anchor = 'import os\n'
    if text.count(anchor) != 1:
        raise RuntimeError('Bambuddy import anchor changed')
    text = text.replace(anchor, anchor + 'from . import printlab_monitor\n')
    anchor = '        self._client.max_inflight_messages_set(1000)'
    if text.count(anchor) != 1:
        raise RuntimeError('Bambuddy MQTT client anchor changed')
    text = text.replace(anchor, anchor + '\n'
        '        if printlab_monitor.enabled():\n'
        '            self._request_topic_supported = False\n'
        '            printlab_monitor.install(self._client, self.topic_publish)')
    tree = ast.parse(text)
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'BambuMQTTClient']
    if len(classes) != 1:
        raise RuntimeError('Bambuddy MQTT class changed')
    lines = text.splitlines(keepends=True)
    insertions = []
    for name, result in [('_prime_kprofile_request', ''), ('_probe_developer_mode', ''), ('get_kprofiles', ' []')]:
        nodes = [n for n in classes[0].body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name]
        if len(nodes) != 1:
            raise RuntimeError('Bambuddy monitor hook changed: ' + name)
        node = nodes[0]
        first = node.body[0]
        line = first.end_lineno if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str) else first.lineno - 1
        insertions.append((line, '        if printlab_monitor.enabled():\n            return' + result + '\n'))
    for line, addition in sorted(insertions, reverse=True):
        lines.insert(line, addition)
    output = ''.join(lines)
    compile(output, str(path), 'exec')
    path.write_text(output)


if __name__ == '__main__':
    patch()
