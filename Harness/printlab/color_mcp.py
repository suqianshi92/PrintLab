"""Design-only MCP over stdio. The CLI shares this exact agent allowlist."""
from __future__ import annotations

import json
import sys

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import __version__, core

VERSIONS = ('2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05')
MAX_LINE = 1024 * 1024


class Projects(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Get(Projects):
    project_id: str = Field(pattern=r'^P[0-9]{3,}$', description='ID returned by colors_projects.')


class Check(Get):
    job_id: str = Field(pattern=r'^J[\w-]+$', description='Existing print job ID for an offline slice color comparison.')


class Change(Get):
    token: str = Field(min_length=1, description='Latest token from colors_get. On conflict, reread before editing.')
    note: str = Field(default='', max_length=240, description='Optional explanation for the person reviewing the colors.')


class Define(Change):
    names: list[str] = Field(min_length=1, max_length=64, description='Unique names (up to 80 characters each) before modeling or assigning colors.')


class Paint(Change):
    assignments: dict[str, str | None] = Field(
        min_length=1, description='Part ID to palette ID or #RRGGBB. Use null to clear a draft color.')


class Propose(Paint):
    name: str = Field(min_length=1, max_length=40, description='Short name for the proposed color scheme.')


TOOLS = {
    'colors_projects': (Projects, 'List local PrintLab project IDs and revisions.'),
    'colors_check': (Check, 'Compare confirmed colors with one existing sliced plate. Read only. Never verifies part placement or grants approval.'),
    'colors_get': (Get, 'Read current part IDs, palette, choices, proposals and token. Use palette IDs or #RRGGBB strings in edits, never entire swatch objects.'),
    'colors_define': (Define, 'Define named parts during concept design, before modeling. Read back their IDs.'),
    'colors_paint': (Paint, 'Update selected draft parts. Prefer available palette IDs. Never approves colors or prints.'),
    'colors_propose': (Propose, 'Suggest a named color scheme for review in the workbench. Never approves it.'),
}


def call(name, arguments):
    schema, _ = TOOLS[name]
    try:
        args = schema.model_validate(arguments).model_dump(exclude_defaults=True)
    except ValidationError as exc:
        issue = exc.errors(include_input=False, include_url=False)[0]
        field = '.'.join(map(str, issue['loc'])) or 'arguments'
        raise core.WorkflowError(f"{field}: {issue['msg']}") from None
    from . import colors
    if name == 'colors_projects':
        return colors.projects()
    pid = args.pop('project_id')
    if name == 'colors_check':
        from . import color_check
        return color_check.check(pid, args['job_id'])
    if name == 'colors_get':
        return colors.get(pid)
    return colors.edit(pid, {'action': name.removeprefix('colors_'), **args}, actor='agent')


def edit(pid, change):
    if not isinstance(change, dict) or 'project_id' in change:
        raise core.WorkflowError('Use a JSON change object and the positional project ID.')
    action = change.get('action')
    if action not in ('define', 'paint', 'propose'):
        raise core.WorkflowError('Allowed agent actions are define, paint and propose.')
    fields = dict(change)
    fields.pop('action')
    return call('colors_' + action, {'project_id': pid, **fields})


def _tool(name, params, version):
    try:
        result = call(name, params.get('arguments', {}))
    except ValueError as exc:
        return {'isError': True, 'content': [{'type': 'text', 'text': str(exc)}]}
    except OSError:
        return {'isError': True, 'content': [{'type': 'text', 'text': 'Workspace unavailable. Reread before retrying.'}]}
    out = {'isError': False, 'content': [{'type': 'text', 'text': json.dumps(result, ensure_ascii=False)}]}
    if version in ('2025-11-25', '2025-06-18'):
        out['structuredContent'] = result
    return out


def _error(request_id, code, message):
    return {'jsonrpc': '2.0', 'id': request_id, 'error': {'code': code, 'message': message}}


class Session:
    version = None
    ready = False

    def handle(self, request):
        if not isinstance(request, dict) or request.get('jsonrpc') != '2.0' or not isinstance(request.get('method'), str):
            return _error(None, -32600, 'Invalid request')
        method = request['method']
        params = request.get('params', {})
        # Notifications never dispatch a tool, even when given a tools/call method.
        if 'id' not in request:
            if method == 'notifications/initialized' and self.version:
                self.ready = True
            return None
        request_id = request['id']
        if type(request_id) not in (int, str):
            return _error(None, -32600, 'Invalid request ID')
        if not isinstance(params, dict):
            return _error(request_id, -32602, 'Expected named parameters')
        if method == 'initialize':
            requested = params.get('protocolVersion')
            if self.version or not isinstance(requested, str):
                return _error(request_id, -32602, 'Initialize once with a protocolVersion')
            self.version = requested if requested in VERSIONS else VERSIONS[0]
            result = {'protocolVersion': self.version, 'capabilities': {'tools': {'listChanged': False}},
                      'serverInfo': {'name': 'printlab-colors', 'version': __version__},
                      'instructions': 'Read colors_get before edits. Preserve user choices. Only the workbench can confirm colors.'}
        elif method == 'ping':
            result = {}
        elif not self.ready:
            return _error(request_id, -32002, 'Initialize the session before using tools')
        elif method == 'tools/list':
            result = {'tools': [
                {'name': name, 'description': description, 'inputSchema': model.model_json_schema(),
                 'annotations': {'readOnlyHint': name in ('colors_projects', 'colors_get', 'colors_check')}}
                for name, (model, description) in TOOLS.items()]}
        elif method == 'tools/call':
            name = params.get('name')
            if not isinstance(name, str) or name not in TOOLS:
                return _error(request_id, -32602, 'Unknown color tool')
            result = _tool(name, params, self.version)
        else:
            return _error(request_id, -32601, 'Method not found')
        return {'jsonrpc': '2.0', 'id': request_id, 'result': result}


def serve():
    session = Session()
    stream = sys.stdin.buffer
    while line := stream.readline(MAX_LINE + 1):
        if len(line) > MAX_LINE:
            while line and not line.endswith(b'\n'):
                line = stream.readline(MAX_LINE + 1)
            response = _error(None, -32600, 'Message exceeds 1 MiB')
        else:
            try:
                request = json.loads(line.decode('utf-8'))
            except (ValueError, RecursionError):
                response = _error(None, -32700, 'Invalid JSON')
            else:
                try:
                    response = session.handle(request)
                except Exception:
                    # Never put host paths, private data or tracebacks onto stdout.
                    response = _error(request.get('id') if isinstance(request, dict) else None,
                                      -32603, 'Workspace error. Reread before retrying.')
        if response is not None:
            sys.stdout.buffer.write(json.dumps(response, allow_nan=False).encode('utf-8') + b'\n')
            sys.stdout.buffer.flush()
    return 0
