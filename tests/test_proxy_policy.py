import pathlib
import sys
import unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'linux'))
from configure_proxy import build_profile, parse_proxy_line


class ProxyPolicy(unittest.TestCase):
    def data(self):
        return {'fixed_proxy': {'type': 'http', 'server': '192.0.2.1', 'port': 12323,
                                'username': 'synthetic', 'password': 'test-only'}}

    def test_single_hop_has_forced_outbound_and_no_direct_member(self):
        config = build_profile(self.data(), 18200, 18201)
        self.assertEqual(config['listeners'][0]['proxy'], 'Fixed-Exit')
        self.assertEqual(config['listeners'][0]['listen'], '127.0.0.1')
        self.assertEqual(config['listeners'][0]['port'], 18201)
        self.assertEqual(config['rules'], ['MATCH,Fixed-Only'])
        self.assertFalse(config['allow-lan'])
        self.assertNotIn('DIRECT', [name for group in config['proxy-groups'] for name in group['proxies']])

    def test_front_failure_has_no_direct_or_exit_bypass(self):
        data = self.data()
        data['front_proxies'] = [{'type': 'trojan', 'server': 'front.invalid', 'port': 443,
                                  'password': 'test-only'}]
        config = build_profile(data)
        self.assertEqual(config['proxies'][0]['dialer-proxy'], 'Front')
        self.assertEqual(config['proxy-groups'][0]['proxies'], ['Front-1'])
        self.assertEqual(config['proxy-groups'][1]['proxies'], ['Fixed-Exit'])
        self.assertEqual(config['listeners'][0]['proxy'], 'Fixed-Exit')

    def test_unencrypted_front_and_invalid_tls_rejected(self):
        for front in ({'type': 'vless', 'tls': False}, {'type': 'http'},
                      {'type': 'ss', 'cipher': 'none'}, {'type': 'trojan', 'skip-cert-verify': True}):
            data = self.data()
            data['front_proxies'] = [dict(front, server='front.invalid', port=443)]
            with self.assertRaises(ValueError):
                build_profile(data)

    def test_yaml_import_wires_fixed_listener_and_rejects_direct(self):
        yaml_text = """
proxies:
  - name: IPRoyal-US
    type: http
    server: 192.0.2.1
    port: 12323
    username: synthetic
    password: test-only
proxy-groups:
  - name: Claude-Network
    type: select
    proxies:
      - IPRoyal-US
rules:
  - MATCH,Claude-Network
"""
        config = build_profile({'yaml_content': yaml_text}, 17990, 17991)
        self.assertEqual(config['mixed-port'], 17990)
        self.assertEqual(config['listeners'][0]['port'], 17991)
        self.assertEqual(config['listeners'][0]['proxy'], 'IPRoyal-US')
        self.assertFalse(config['allow-lan'])
        bad_yaml = yaml_text.replace('MATCH,Claude-Network', 'MATCH,DIRECT')
        with self.assertRaises(ValueError):
            build_profile({'yaml_content': bad_yaml}, 17990, 17991)

    def test_proxy_line_txt_format_builds_valid_profile(self):
        line = '192.0.2.1:12323:user123:pass456'
        parsed = parse_proxy_line(line)
        self.assertEqual(parsed['server'], '192.0.2.1')
        self.assertEqual(parsed['port'], 12323)
        self.assertEqual(parsed['username'], 'user123')
        self.assertEqual(parsed['password'], 'pass456')
        config = build_profile({'proxy_line': line}, 17990, 17991)
        self.assertEqual(config['listeners'][0]['port'], 17991)
        self.assertEqual(config['proxies'][0]['server'], '192.0.2.1')


if __name__ == '__main__':
    unittest.main()
