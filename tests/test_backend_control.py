import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]
NODE = Path(os.environ.get('CP_NODE', ROOT / 'runtime' / 'node.exe'))
INSTANCES = ROOT / 'instances'
NAME = 'Claude-Portable-WebTest'
DISPLAY_PORT = 18777


def free(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.bind(('127.0.0.1', port))
            return True
        except OSError:
            return False


@unittest.skipUnless(NODE.is_file(), 'bundled Node runtime is not present')
class BackendControl(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not free(DISPLAY_PORT):
            raise unittest.SkipTest('test display port is busy')
        cls.cleanup_files()
        (INSTANCES / (NAME + '.json')).write_text(json.dumps({
            'schema': 1,
            'name': NAME,
            'port': DISPLAY_PORT,
            'directory': str(ROOT / 'instances' / NAME),
            'workspacePath': str(ROOT / 'instances' / NAME / 'workspace'),
            'configured': False,
            'stage': 'installed',
            'edition': 'friend',
        }), encoding='utf-8')
        creation = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        cls.process = subprocess.Popen(
            [str(NODE), 'display/backend.js', '--instance', NAME],
            cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, creationflags=creation,
        )
        cls.control_port = None
        deadline = time.time() + 15
        while time.time() < deadline:
            config = INSTANCES / (NAME + '-backend.json')
            if config.is_file():
                try:
                    cls.control_port = int(json.loads(config.read_text(encoding='utf-8-sig'))['controlPort'])
                    break
                except (ValueError, KeyError, json.JSONDecodeError):
                    pass
            if cls.process.poll() is not None:
                raise RuntimeError('backend exited: ' + cls.process.stderr.read())
            time.sleep(0.2)
        if not cls.control_port:
            raise RuntimeError('backend did not allocate a control port')
        for _ in range(50):
            try:
                status = cls.request('GET', '/api/status')
                if status[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(0.2)
        else:
            raise RuntimeError('control console did not become ready')

    @classmethod
    def tearDownClass(cls):
        try:
            cls.request('POST', '/api/backend/shutdown', {})
        except OSError:
            pass
        try:
            cls.process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            cls.process.kill()
        cls.cleanup_files()

    @classmethod
    def cleanup_files(cls):
        for path in INSTANCES.glob(NAME + '*.json'):
            path.unlink(missing_ok=True)

    @classmethod
    def request(cls, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection('127.0.0.1', cls.control_port, timeout=5)
        payload = json.dumps(body or {}).encode('utf-8') if method == 'POST' else None
        request_headers = {
            'Host': f'127.0.0.1:{cls.control_port}',
            'Origin': f'http://127.0.0.1:{cls.control_port}',
            'X-CP-Control': '1',
            'Content-Type': 'application/json',
        }
        request_headers.update(headers or {})
        try:
            connection.request(method, path, body=payload, headers=request_headers)
            response = connection.getresponse()
            return response.status, response.read(), response.getheaders()
        finally:
            connection.close()

    def test_status_and_static_console(self):
        status, body, _ = self.request('GET', '/api/status')
        self.assertEqual(status, 200)
        value = json.loads(body)
        self.assertEqual(value['name'], NAME)
        self.assertEqual(value['displayPort'], DISPLAY_PORT)
        self.assertEqual(value['controlPort'], self.control_port)
        self.assertTrue(value['displayRunning'])
        self.assertTrue(value['controlRunning'])
        self.assertFalse(value['configured'])
        status, body, _ = self.request('GET', '/')
        self.assertEqual(status, 200)
        self.assertIn(b'Claude', body)
        self.assertIn('专用浏览器'.encode('utf-8'), body)

    def test_browser_and_access_config_for_no_key_instance(self):
        status, body, _ = self.request('GET', '/api/config')
        self.assertEqual(status, 200)
        value = json.loads(body)
        self.assertTrue(value['supportsBrowser'])
        self.assertFalse(value['supportsAccessInfo'])
        self.assertEqual(value['edition'], 'friend')
        status, body, _ = self.request('POST', '/api/browser/launch', {})
        self.assertEqual(status, 400)
        self.assertIn('专用浏览器启动失败', body.decode('utf-8'))

    def test_fixed_api_requires_control_header(self):
        status, _, _ = self.request('POST', '/api/app/start', {}, headers={'X-CP-Control': ''})
        self.assertEqual(status, 403)
        status, _, _ = self.request('POST', '/api/app/start', {})
        self.assertEqual(status, 400)

    def test_claude_version_endpoint_is_read_only(self):
        status, body, _ = self.request('GET', '/api/claude/version')
        self.assertEqual(status, 200)
        value = json.loads(body)
        self.assertTrue(value['supported'])
        self.assertIsNone(value['installed'])

    def test_token_rotation_and_origin_validation(self):
        status, body, _ = self.request('GET', '/api/display-token')
        self.assertEqual(status, 200)
        old = json.loads(body)['token']
        status, body, _ = self.request('POST', '/api/token/rotate', {})
        self.assertEqual(status, 200)
        new = json.loads(body)['token']
        self.assertNotEqual(old, new)
        status, _, _ = self.request('POST', '/api/config', {'publicOrigin': 'http://example.com'})
        self.assertEqual(status, 400)
        status, body, _ = self.request('POST', '/api/config', {'publicOrigin': 'https://claude.example.com'})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['config']['publicOrigin'], 'https://claude.example.com')


if __name__ == '__main__':
    unittest.main()
