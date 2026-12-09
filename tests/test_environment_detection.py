import json
import pathlib
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'linux'))
import detect_environment


class EnvironmentDetection(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = {'fixed_port': 17991}
        self.network_root = pathlib.Path(self.temp.name)
        (self.network_root / 'network.json').write_text(json.dumps(self.state))

    def run_with_results(self, who_ip='89.38.229.180'):
        responses = {
            'https://api.ipify.org?format=json': {'ip': '89.38.229.180'},
            'https://ipwho.is/': {'success': True, 'ip': who_ip,
                                  'timezone': {'id': 'America/Chicago'},
                                  'latitude': 41.88, 'longitude': -87.63, 'city': 'Chicago'},
        }
        commands = []

        def fake_curl(command, **kwargs):
            commands.append(command)
            output = pathlib.Path(command[command.index('--output') + 1])
            output.write_text(json.dumps(responses[command[-1]]))
            return types.SimpleNamespace(returncode=0, stdout='{}')

        with mock.patch.object(detect_environment, 'network') as network_mock, \
             mock.patch.object(detect_environment, 'wait_proxy') as proxy_mock, \
             mock.patch.object(detect_environment.os, 'geteuid', return_value=0, create=True), \
             mock.patch.object(detect_environment.subprocess, 'run', side_effect=fake_curl):
            network_mock.BASE = self.network_root
            proxy_mock.ready.return_value = True
            result = detect_environment.detect()
        self.assertEqual(len(commands), 2)
        for command in commands:
            self.assertEqual(command[command.index('--noproxy') + 1], '')
            self.assertEqual(command[command.index('--proxy') + 1], 'http://127.0.0.1:17991')
        return result

    def test_reports_only_matching_public_ip_and_confirmable_timezone(self):
        result = self.run_with_results()
        self.assertEqual(result['observed_exit'], '89.38.229.180')
        self.assertEqual(result['timezone'], 'America/Chicago')
        self.assertTrue(result['timezone_requires_user_confirmation'])
        self.assertEqual(result['location']['latitude'], 41.88)
        self.assertEqual(result['location']['longitude'], -87.63)
        self.assertEqual(result['location']['ip'], result['observed_exit'])
        self.assertEqual(result['location']['city'], 'Chicago')

    def test_disagreed_exit_results_fail(self):
        with self.assertRaises(RuntimeError):
            self.run_with_results(who_ip='198.51.100.7')

    def test_unowned_proxy_listener_fails_before_http_requests(self):
        with mock.patch.object(detect_environment, 'network') as network_mock, \
             mock.patch.object(detect_environment, 'wait_proxy') as proxy_mock, \
             mock.patch.object(detect_environment.os, 'geteuid', return_value=0, create=True), \
             mock.patch.object(detect_environment.subprocess, 'run') as curl:
            network_mock.BASE = self.network_root
            proxy_mock.ready.return_value = False
            with self.assertRaises(RuntimeError):
                detect_environment.detect()
            curl.assert_not_called()


if __name__ == '__main__':
    unittest.main()
