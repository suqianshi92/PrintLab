"""Boundary tests for the real subprocess/HTTP bridge, without printer access."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler

MODULE = Path(__file__).resolve().parents[1] / 'slicer_bridge.py'
spec = importlib.util.spec_from_file_location('slicer_bridge', MODULE)
bridge = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = bridge
spec.loader.exec_module(bridge)


class SlicerBridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.project = self.root / 'Project'
        self.project.mkdir()
        self.model = self.project / 'part.stl'
        self.model.write_text('test mesh')
        self.profile = self.project / 'profile.json'
        self.profile.write_text('{}')
        self.output = self.project / 'result.3mf'
        self.args = ['--load-settings', str(self.profile), '--load-filaments', str(self.profile),
                     '--arrange', '1', '--slice', '1', '--export-3mf', str(self.output), str(self.model)]
        self.fake = self.root / 'fake-studio'
        self.fake.write_text('#!' + sys.executable + '\n'
            'import json,os,pathlib,sys,time\n'
            'a=sys.argv[1:]\n'
            'print(json.dumps({"args":a,"home":os.environ["HOME"]}),flush=True)\n'
            'if "--info" in a: time.sleep(5)\n'
            'if "--export-3mf" in a: pathlib.Path(a[a.index("--export-3mf")+1]).write_text("artifact")\n')
        self.fake.chmod(0o755)
        self.settings = bridge.Settings((self.project,), 'x' * 48, self.fake, self.fake,
                                        self.root / 'private-jobs', timeout=1)
        self.service = bridge.Bridge(self.settings)

    def request(self, args=None):
        return {'args': args or self.args, 'engine_sha256': self.service.identity['engine_sha256']}

    def test_subprocess_exports_with_isolated_datadir(self):
        result, status = self.service.run(self.request())
        self.assertEqual((status, result['returncode']), (200, 0))
        self.assertEqual(self.output.read_text(), 'artifact')
        invocation = json.loads(result['stdout'])
        self.assertEqual(invocation['args'][0], '--datadir')
        self.assertTrue(invocation['home'].startswith(str(self.settings.temporary)))
        self.assertNotEqual(invocation['home'], os.environ.get('HOME'))
        self.assertFalse(Path(invocation['home']).exists())

    def test_rejects_arbitrary_options_and_gui_launch(self):
        for args in ([], [str(self.model)], ['--datadir', '/config', '--info', str(self.model)],
                     ['--outputdir', '/config', str(self.model)], ['--pipe', 'remote', str(self.model)],
                     ['--info', '--slice', '1', str(self.model)], self.args + ['--slice', '1'],
                     ['--help', '--datadir', '/config']):
            with self.subTest(args=args), self.assertRaises(bridge.Rejected):
                bridge.validate_args(args, self.settings.roots)

    def test_rejects_outside_paths_symlinks_and_existing_outputs(self):
        outside = self.root / 'outside.stl'
        outside.write_text('private')
        symlink = self.project / 'link.stl'
        symlink.symlink_to(outside)
        for path in (outside, symlink, self.project / '..' / 'outside.stl'):
            with self.subTest(path=path), self.assertRaises(bridge.Rejected):
                bridge.validate_args(['--info', str(path)], self.settings.roots)
        self.output.write_text('original')
        with self.assertRaises(bridge.Rejected):
            self.service.run(self.request())
        self.assertEqual(self.output.read_text(), 'original')

    def test_rejects_unknown_engine_and_modified_executable(self):
        request = self.request()
        request['engine_sha256'] = '0' * 64
        with self.assertRaisesRegex(bridge.Rejected, 'differs'):
            self.service.run(request)
        self.fake.write_text(self.fake.read_text() + '\n# changed\n')
        with self.assertRaisesRegex(bridge.Rejected, 'changed'):
            self.service.run(self.request())
        self.assertFalse(self.output.exists())

    def test_busy_does_not_start_second_process(self):
        self.service.lock.acquire()
        try:
            result, status = self.service.run(self.request())
            self.assertEqual(status, 409)
            self.assertIn('no second task', result['error'])
            self.assertFalse(self.output.exists())
        finally:
            self.service.lock.release()

    def test_timeout_returns_failure_and_releases_lock(self):
        result, status = self.service.run(self.request(['--info', str(self.model)]))
        self.assertEqual((status, result['returncode'], result['timed_out']), (200, 124, True))
        self.assertIn('terminated', result['stderr'])
        self.assertFalse(self.service.lock.locked())
        result, _ = self.service.run(self.request())
        self.assertEqual(result['returncode'], 0)

    def test_success_without_artifact_is_failure(self):
        self.fake.write_text('#!' + sys.executable + '\nprint("no artifact")\n')
        self.service = bridge.Bridge(self.settings)
        result, _ = self.service.run(self.request())
        self.assertEqual(result['returncode'], 74)

    def test_http_client_preserves_result_and_auth_is_required(self):
        server = bridge.ThreadingHTTPServer(('127.0.0.1', 0), bridge.make_handler(self.service))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = 'http://127.0.0.1:' + str(server.server_port)
        token_file = self.root / 'token'
        token_file.write_text(self.settings.token)
        opener = build_opener(ProxyHandler({}))
        with self.assertRaises(HTTPError) as caught:
            opener.open(Request(url + '/run', data=json.dumps(self.request()).encode()))
        self.assertEqual(caught.exception.code, 401)
        caught.exception.close()
        env = {'PRINTLAB_SLICER_URL': url, 'PRINTLAB_SLICER_TOKEN_FILE': str(token_file),
               'PRINTLAB_SLICER_ENGINE_SHA256': self.service.identity['engine_sha256'],
               'HTTP_PROXY': 'http://127.0.0.1:1'}
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, env), contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            self.assertEqual(bridge.client(self.args), 0)
        self.assertIn('--export-3mf', stdout.getvalue())
        self.assertEqual(stderr.getvalue(), '')
        self.assertEqual(self.output.read_text(), 'artifact')


if __name__ == '__main__':
    unittest.main()
