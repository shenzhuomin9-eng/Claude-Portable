import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class NoKeyRuntimeGuards(unittest.TestCase):
    def read(self, relative):
        return (ROOT / relative).read_text(encoding='utf-8-sig')

    def test_update_refuses_while_claude_runs(self):
        source = self.read('linux/update_app.py')
        self.assertIn("'error': 'claude_running'", source)
        self.assertIn("pathlib.Path('/proc')", source)
        self.assertIn('proc.stat().st_uid != 1000', source)
        self.assertIn("b'/usr/lib/claude-desktop/claude-desktop'", source)
        self.assertIn("'/run/netns/'", source)
        # The target marker must not advertise a bundle before the deb exists.
        self.assertLess(source.index('if not DEB.is_file():'),
                        source.index('TARGET.write_text(requested'))

    def test_browser_launch_reports_missing_network_and_hardens_mozilla(self):
        source = self.read('linux/browser_launch.py')
        self.assertIn("fail('network_channel_not_ready')", source)
        self.assertIn('security.sandbox.content.level', source)
        self.assertIn('network.trr.mode', source)
        self.assertIn('MOZ_DISABLE_CONTENT_SANDBOX', source)
        self.assertIn('setpriv', source)
        self.assertIn("'netns', 'exec'", source)

    def test_browser_tools_installer_updates_index_and_marks_failure(self):
        source = (ROOT / 'linux' / 'ensure-browser-tools.sh').read_text(encoding='utf-8')
        self.assertIn('apt-get', source)
        self.assertIn('-o Acquire::http::Timeout=20', source)
        self.assertIn('update >/dev/null', source)
        self.assertIn('browser-clipboard-unavailable', source)

    def test_runner_bundled_claude_install_is_fail_closed(self):
        runner = self.read('windows/Runner.ps1')
        block = runner.split('function InstallBundledClaude', 1)[1].split('function InstallFlClash', 1)[0]
        self.assertIn("throw '内置 Claude 组件元数据缺失，安装中止。'", block)
        self.assertIn("throw '内置 Claude 组件文件缺失，安装中止。'", block)
        self.assertIn("$meta.sha256) -notmatch '^[a-fA-F0-9]{64}$'", block)


if __name__ == '__main__':
    unittest.main()
