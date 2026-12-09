import importlib.util
import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


def load_license_guard():
    sys.path.insert(0, str(ROOT / 'linux'))
    spec = importlib.util.spec_from_file_location(
        'license_guard_friend_test', ROOT / 'linux' / 'license_guard.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class OpenSourceEdition(unittest.TestCase):
    def test_runtime_lock_always_passes(self):
        guard = load_license_guard()
        self.assertTrue(guard.check_runtime_lock())
        self.assertTrue(guard.friend_edition())

    def test_license_guard_has_no_cloud_or_hardware_dependency(self):
        source = (ROOT / 'linux' / 'license_guard.py').read_text(encoding='utf-8')
        for forbidden in ('online_' + 'license', 'authorization_' + 'config', 'hw' + '.token',
                          'hardware' + '.lock', 'seal_source_to_' + 'hardware', 'request_' + 'receipt'):
            self.assertNotIn(forbidden, source)

    def test_runner_and_wizard_ship_only_the_open_source_edition(self):
        runner = (ROOT / 'windows' / 'Runner.ps1').read_text(encoding='utf-8-sig')
        self.assertIn("[ValidateSet('friend')][string]$Edition='friend'", runner)
        self.assertNotIn('personal', runner)
        self.assertIn('function SetEdition', runner)
        self.assertIn("SetEdition 'friend'", runner)
        for forbidden in ('Activation' + 'Key', 'SyncHardware' + 'RamToken',
                          'Cloud' + 'Authorization', 'seal_source_to_' + 'hardware',
                          'DeployRuntime $true'):
            self.assertNotIn(forbidden, runner)
        wizard = (ROOT / 'windows' / 'Wizard.ps1').read_text(encoding='utf-8-sig')
        self.assertIn("-Edition friend", wizard)
        self.assertNotIn('激活' + '码', wizard)
        self.assertNotIn('Require' + 'Activation', wizard)

    def test_claude_dev_adapter_is_not_shipped(self):
        for relative in ('windows/Install-ClaudeDevAdapter.ps1',
                         'display/claude_dev_proxy.py',
                         'linux/claude_dev_outbox.py'):
            with self.subTest(path=relative):
                self.assertFalse((ROOT / relative).exists(), relative + ' is keyed-edition residue')
        for relative in ('display/backend.js', 'display/local_server.js',
                         'display/www-control/app.js'):
            with self.subTest(path=relative):
                source = (ROOT / relative).read_text(encoding='utf-8-sig')
                self.assertNotIn('ADAPTER', source)
                self.assertNotIn('claude-dev', source)
        app = (ROOT / 'display' / 'www-control' / 'app.js').read_text(encoding='utf-8')
        self.assertNotIn('自用适配版', app)

    def test_launcher_never_requests_elevation(self):
        launcher = (ROOT / 'windows' / 'SetupLauncher.cs').read_text(encoding='utf-8-sig')
        self.assertNotIn('runas', launcher)
        self.assertIn('UseShellExecute = false', launcher)

    def test_friend_builder_writes_marker_and_removes_admin_tools(self):
        builder = (ROOT / 'windows' / 'BuildFriendPackage.ps1').read_text(encoding='utf-8-sig')
        self.assertIn("edition='friend'", builder)
        self.assertIn('一键修复卡死服务.exe', builder)
        self.assertIn("Join-Path $root 'windows\\SetupLauncher.cs'", builder)
        self.assertIn("$SourcePackage=(Join-Path (Split-Path $PSScriptRoot -Parent) 'dist\\Claude-Portable')", builder)
        self.assertIn("$OutputPackage=(Join-Path (Split-Path $PSScriptRoot -Parent) 'dist\\Claude-Portable')", builder)
        self.assertIn('跳过整包复制', builder)
        self.assertNotIn("'Install-ClaudeDevAdapter.ps1',", builder.split('$windowsFiles', 1)[1].split(')', 1)[0])
        self.assertNotIn('claude_dev_proxy.py', builder)
        self.assertNotIn('claude_dev_outbox.py', builder)

    def test_cleaner_has_no_keyed_edition_residue(self):
        cleaner = (ROOT / 'windows' / 'CleanDistribution.ps1').read_text(encoding='utf-8-sig')
        for relative in ('windows/CloudAuthorization.ps1', 'windows/Install-ClaudeDevAdapter.ps1',
                         'linux/online_license.py', 'linux/authorization_config.py',
                         'display/claude_dev_proxy.py', 'linux/claude_dev_outbox.py'):
            self.assertNotIn(relative, cleaner)
        self.assertIn('artifacts/desktop.ini', cleaner)
        self.assertNotIn('请先阅读！！！.pdf', cleaner)
        self.assertIn("edition -ne 'friend'", cleaner)


if __name__ == '__main__':
    unittest.main()
