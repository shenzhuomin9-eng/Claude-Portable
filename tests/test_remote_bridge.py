import base64
import hashlib
import hmac
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import unittest
import urllib.parse


ROOT = Path(__file__).resolve().parents[1]
NODE = ROOT / 'runtime' / 'node.exe'


def free_display_port():
    for port in range(18900, 19000):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(('127.0.0.1', port))
                return port
            except OSError:
                continue
    raise RuntimeError('no free test display port')


@unittest.skipUnless(NODE.is_file(), 'bundled Node runtime is not present')
class RemoteBridgeHttp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = free_display_port()
        cls.directory = tempfile.TemporaryDirectory(prefix='cp-web-test-')
        base = Path(cls.directory.name)
        cls.token = 'a' * 64
        cls.bootstrap = 'b' * 64
        cls.session_key = 'c' * 64
        manifest = base / 'instance.json'
        config = base / 'web.json'
        manifest.write_text(json.dumps({
            'schema': 1,
            'name': 'Claude-Portable-Test',
            'port': cls.port,
            'directory': str(base),
            'workspacePath': str(base / 'workspace'),
            'configured': True,
        }), encoding='utf-8')
        config.write_text(json.dumps({
            'schema': 1,
            'name': 'Claude-Portable-Test',
            'bindHost': '127.0.0.1',
            'publicOrigin': 'https://claude.example.com',
            'accessToken': cls.token,
            'localBootstrap': cls.bootstrap,
            'sessionKey': cls.session_key,
            'trustProxy': True,
            'mode': 'remote',
        }), encoding='utf-8')
        creation = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        cls.process = subprocess.Popen(
            [str(NODE), 'display/local_server.js', str(manifest), str(config)],
            cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, creationflags=creation,
        )
        deadline = time.time() + 10
        while time.time() < deadline:
            line = cls.process.stdout.readline()
            if '"ready":true' in line:
                break
            if cls.process.poll() is not None:
                raise RuntimeError('bridge exited: ' + cls.process.stderr.read())
        else:
            raise RuntimeError('bridge did not become ready')

    @classmethod
    def tearDownClass(cls):
        cls.process.terminate()
        try:
            cls.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.process.kill()
        cls.directory.cleanup()

    def request(self, method, path, headers=None, body=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=3)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, response.getheaders(), response.read()
        finally:
            connection.close()

    def test_healthz_and_login_gate(self):
        status, _, body = self.request('GET', '/healthz', {'Host': f'127.0.0.1:{self.port}'})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)['authRequired'])
        status, headers, _ = self.request('GET', '/', {'Host': f'127.0.0.1:{self.port}'})
        self.assertEqual(status, 302)
        self.assertEqual(dict(headers).get('Location'), '/login')

    def test_public_login_sets_secure_session(self):
        body = urllib.parse.urlencode({'token': self.token})
        status, headers, _ = self.request('POST', '/login', {
            'Host': 'claude.example.com',
            'Origin': 'https://claude.example.com',
            'X-Forwarded-Proto': 'https',
            'Content-Type': 'application/x-www-form-urlencoded',
        }, body)
        self.assertEqual(status, 302)
        cookies = [value for name, value in headers if name.lower() == 'set-cookie']
        self.assertTrue(any(value.startswith('pilot_session=') and 'Secure' in value for value in cookies))
        self.assertTrue(any(value.startswith('cp_web=') and 'Secure' in value and 'Max-Age=2592000' in value
                            for value in cookies))

    def test_null_origin_login_from_chromium_lan_form(self):
        status, _, _ = self.request('POST', '/login', {
            'Host': f'127.0.0.1:{self.port}',
            'Origin': 'null',
            'Content-Type': 'application/x-www-form-urlencoded',
        }, urllib.parse.urlencode({'token': self.token}))
        self.assertEqual(status, 302)

    def test_host_and_origin_boundaries(self):
        status, _, _ = self.request('GET', '/healthz', {'Host': 'evil.example'})
        self.assertEqual(status, 403)
        status, _, _ = self.request('GET', '/healthz', {
            'Host': f'127.0.0.1:{self.port}', 'Sec-Fetch-Site': 'cross-site',
        })
        self.assertEqual(status, 403)
        status, _, _ = self.request('GET', '/login', {
            'Host': 'claude.example.com', 'Sec-Fetch-Site': 'cross-site',
        })
        self.assertEqual(status, 200)
        status, _, _ = self.request('POST', '/login', {
            'Host': 'claude.example.com',
            'Origin': 'https://evil.example',
            'Content-Type': 'application/x-www-form-urlencoded',
        }, urllib.parse.urlencode({'token': self.token}))
        self.assertEqual(status, 403)

    def test_local_bootstrap_and_static_page(self):
        status, headers, _ = self.request(
            'GET', f'/index.html?mode=claude&local={self.bootstrap}',
            {'Host': f'127.0.0.1:{self.port}'})
        self.assertEqual(status, 302)
        self.assertEqual(dict(headers).get('Location'), '/index.html?mode=claude')
        cookies = [value for name, value in headers if name.lower() == 'set-cookie']
        cookie_header = '; '.join(value.split(';', 1)[0] for value in cookies)
        status, _, body = self.request('GET', '/index.html?mode=claude', {
            'Host': f'127.0.0.1:{self.port}', 'Cookie': cookie_header,
        })
        self.assertEqual(status, 200)
        self.assertIn(b'window.location.hostname', body)
        self.assertIn(b'/pilot-input.js', body)

    def test_websocket_accepts_30_day_cookie_without_page_session(self):
        cp_web = base64.urlsafe_b64encode(
            hmac.new(bytes.fromhex(self.session_key), b'web-session', hashlib.sha256).digest()
        ).rstrip(b'=').decode()
        key = base64.b64encode(os.urandom(16)).decode()
        with socket.create_connection(('127.0.0.1', self.port), timeout=3) as sock:
            request = (
                'GET /xpra HTTP/1.1\r\n'
                'Host: claude.example.com\r\n'
                'Origin: https://claude.example.com\r\n'
                'Upgrade: websocket\r\n'
                'Connection: Upgrade\r\n'
                f'Sec-WebSocket-Key: {key}\r\n'
                'Sec-WebSocket-Version: 13\r\n'
                f'Cookie: cp_web={cp_web}\r\n\r\n'
            )
            sock.sendall(request.encode('ascii'))
            response = sock.recv(1024)
        self.assertIn(b'101 Switching Protocols', response)


if __name__ == '__main__':
    unittest.main()
