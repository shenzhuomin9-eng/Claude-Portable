from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class RemoteDisplayWiring(unittest.TestCase):
    def read(self, relative):
        return (ROOT / relative).read_text(encoding='utf-8')

    def test_bridge_supports_public_origin_and_token_login(self):
        server = self.read('display/local_server.js')
        for token in ('publicOrigin', 'accessToken', 'localBootstrap', '/healthz',
                      'allowedOrigin', 'Set-Cookie', 'REMOTE_MODE'):
            self.assertIn(token, server)
        self.assertIn('Remote access requires an access token', server)
        self.assertIn('isLoopback', server)

    def test_client_uses_current_origin_and_secure_websocket(self):
        page = self.read('display/www/index.html')
        self.assertIn('window.location.hostname', page)
        self.assertIn('document.location.protocol=="https:"', page)
        self.assertIn('getparam("path")', page)
        self.assertIn('fullscreen_button', page)
        self.assertIn('/pilot-input.js', page)
        pilot = self.read('display/pilot-input.js')
        self.assertIn('location.protocol==="https:"?"wss://":"ws://"', pilot)
        client = self.read('display/www/js/Client.js')
        self.assertIn('if (this.port)', client)

    def test_runner_exposes_remote_commands_and_config(self):
        runner = self.read('windows/Runner.ps1')
        for command in ("'web'", "'web-config'", "'web-status'", "'web-stop'", "'web-token'"):
            self.assertIn(command, runner)
        self.assertIn('-PublicOrigin', runner)
        self.assertIn('localBootstrap', runner)
        self.assertIn('StartHostBridge', runner)
        self.assertIn('CloseDedicatedEdgeWindow', runner)

    def test_backend_and_control_console_are_installed(self):
        backend = self.read('display/backend.js')
        self.assertIn('createControlServer', backend)
        self.assertIn('createDisplayServer', backend)
        self.assertIn('19776', backend)
        self.assertIn('20775', backend)
        self.assertIn('--parent-pid', backend)
        register = self.read('windows/RegisterInstance.ps1')
        for token in ('ClaudePortableBackend.exe', 'www-control', 'Claude 控制台', 'ClaudePortableBackend-', '19776', '20775'):
            self.assertIn(token, register)
        host = self.read('windows/BackendHost.cs')
        for token in ('ClaudePortableBackend-', '--parent-pid', 'restarting'):
            self.assertIn(token, host)
        cleaner = self.read('windows/CleanDistribution.ps1')
        for token in ('windows/ClaudePortableBackend.exe', 'display/backend.js', 'display/www-control/index.html'):
            self.assertIn(token, cleaner)
        self.assertTrue((ROOT / 'display' / 'control_server.js').is_file())
        self.assertTrue((ROOT / 'display' / 'www-control' / 'index.html').is_file())
        self.assertTrue((ROOT / 'windows' / 'BackendHost.cs').is_file())
        self.assertTrue((ROOT / 'windows' / 'Migrate-Backend.ps1').is_file())


if __name__ == '__main__':
    unittest.main()
