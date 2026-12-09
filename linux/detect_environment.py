#!/usr/bin/python3 -I
"""Discover the fixed proxy's public IP and IANA timezone without direct fallback."""
import ipaddress
import json
import os
import pathlib
import subprocess
import sys
import tempfile
sys.path.insert(0, '/opt/claude-portable')
import network
import wait_proxy
from location_bridge import validate_location


class ProbeFailure(RuntimeError):
    def __init__(self, stage, curl_exit=None, metrics=None, error_type=None):
        self.stage = stage
        self.curl_exit = curl_exit
        self.metrics = metrics or {}
        self.error_type = error_type


def get_json(url, proxy, stage):
    with tempfile.TemporaryDirectory(prefix='cp-location-') as temporary:
        body = pathlib.Path(temporary) / 'response.json'
        result = subprocess.run([
            'curl', '--noproxy', '', '--proxy', proxy, '--fail', '--silent', '--show-error',
            '--connect-timeout', '6', '--max-time', '20', '--output', str(body),
            '--write-out', '%{json}', url,
        ], capture_output=True, text=True, timeout=22)
        try:
            raw = json.loads(result.stdout)
        except ValueError:
            raw = {}
        keep = ('http_connect', 'http_code', 'ssl_verify_result', 'time_connect',
                'time_appconnect', 'time_total')
        metrics = {key: raw.get(key) for key in keep}
        if result.returncode != 0 or not body.is_file():
            raise ProbeFailure(stage, result.returncode, metrics)
        try:
            return json.loads(body.read_text())
        except (OSError, ValueError) as error:
            raise ProbeFailure(stage, result.returncode, metrics, type(error).__name__) from None


def detect():
    if os.geteuid() != 0:
        raise PermissionError('fixed_root_probe_required')
    stage = 'load_topology'
    try:
        state = json.loads((network.BASE / 'network.json').read_text())
        stage = 'verify_firewall'
        network.verify(state)
        stage = 'verify_flclash_listener'
        if not wait_proxy.ready(state):
            raise ProbeFailure(stage)
        port_fn = getattr(wait_proxy, 'active_port', None)
        active = port_fn(state) if callable(port_fn) else None
        port = active if type(active) is int else state['fixed_port']
        proxy = 'http://127.0.0.1:%d' % port
        stage = 'query_ipify'
        ipify = get_json('https://api.ipify.org?format=json', proxy, stage)
        stage = 'query_ipwho'
        who = get_json('https://ipwho.is/', proxy, stage)
        stage = 'compare_exit'
        observed = str(ipaddress.ip_address(ipify['ip']))
        who_ip = str(ipaddress.ip_address(who['ip']))
        zone = who.get('timezone', {}).get('id')
        if observed != who_ip or who.get('success') is not True or not isinstance(zone, str):
            raise ProbeFailure(stage)
        if pathlib.Path('/usr/share/zoneinfo').is_dir():
            import zoneinfo
            zoneinfo.ZoneInfo(zone)
        elif not __import__('re').fullmatch(r'[A-Za-z_+-]+(/[A-Za-z_+-]+){1,2}', zone):
            raise ProbeFailure(stage)
        location = validate_location({'latitude': who.get('latitude'),
                                      'longitude': who.get('longitude'), 'accuracy': 25000})
        location.update(country=str(who.get('country', '')), region=str(who.get('region', '')),
                        city=str(who.get('city', '')), source='ipwho.is', ip=observed)
        return {'location': location, 'proxy_ready': True, 'observed_exit': observed,
                'timezone': zone, 'source': 'ipwho.is',
                'timezone_requires_user_confirmation': True}
    except ProbeFailure:
        raise
    except Exception as error:
        raise ProbeFailure(stage, error_type=type(error).__name__) from None


if __name__ == '__main__':
    try:
        print(json.dumps(detect(), sort_keys=True))
    except Exception as error:
        record = {'detected': False, 'error_type': type(error).__name__}
        if isinstance(error, ProbeFailure):
            record.update(stage=error.stage, curl_exit=error.curl_exit,
                          metrics=error.metrics, probe_error_type=error.error_type)
        print(json.dumps(record, sort_keys=True), file=sys.stderr)
        raise SystemExit(1)
