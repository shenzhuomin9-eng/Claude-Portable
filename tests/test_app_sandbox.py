import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'linux'))
import app_sandbox


class AppSandboxCommand(unittest.TestCase):
    def setUp(self):
        self.environment = {'HOME': '/home/runner', 'USER': 'runner', 'LOGNAME': 'runner'}

    def test_runtime_binds_only_explicit_user_data_directories(self):
        command = app_sandbox.command(self.environment)
        self.assertIn('--tmpfs', command)
        home_tmpfs = command.index('/home/runner')
        self.assertGreater(home_tmpfs, command.index('--tmpfs'))
        binds = [command[i + 1:i + 3] for i, value in enumerate(command[:-2])
                 if value == '--bind']
        self.assertEqual(binds, [[str(app_sandbox.HOME / item)] * 2
                                 for item in app_sandbox.WRITABLE])
        self.assertNotIn('/run/claude-portable-bind', command)

    def test_full_mount_probe_uses_runtime_mounts(self):
        command = app_sandbox.command(self.environment, probe=True, writable_mounts=True)
        binds = [command[i + 1:i + 3] for i, value in enumerate(command[:-2])
                 if value == '--bind']
        self.assertEqual(len(binds), len(app_sandbox.WRITABLE))
        self.assertTrue(command[-1].endswith('/sandbox_probe.py'))

    def test_basic_probe_remains_mount_free(self):
        command = app_sandbox.command(self.environment, probe=True)
        self.assertNotIn('--bind', command)
        self.assertTrue(command[-1].endswith('/sandbox_probe.py'))


if __name__ == '__main__':
    unittest.main()
