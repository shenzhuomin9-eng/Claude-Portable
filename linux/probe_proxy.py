#!/usr/bin/python3 -I
"""Public, unauthenticated endpoint checks in the real application namespace."""
import concurrent.futures
import ipaddress
import json
import pathlib
import subprocess
import sys
import tempfile
sys.path.insert(0, '/opt/claude-portable')
import network

TARGETS = ('https://api.ipify.org', 'https://example.com', 'https://claude.ai',
           'https://api.anthropic.com', 'https://downloads.claude.ai/claude-desktop/key.asc')


def probe(state, url):
    records = []
    prefix = ['ip', 'netns', 'exec', state['namespace'], 'setpriv', '--reuid=runner',
              '--regid=runner', '--init-groups', '--bounding-set=-all', '--no-new-privs']
    for attempt in range(5):
        # Body stays in an isolated temporary file and is discarded, except a validated IP.
        with tempfile.TemporaryDirectory(prefix='cp-probe-') as directory:
            folder = pathlib.Path(directory)
            import os
            os.chown(folder, 1000, 1000)
            body = folder / 'response'
            p = subprocess.run(prefix + ['curl', '--noproxy', '', '--proxy',
                'http://%s:%d' % (state['proxy_address'], state['proxy_port']),
                '--silent', '--show-error', '--connect-timeout', '8', '--max-time', '18',
                '--output', str(body), '--write-out', '%{json}', url],
                capture_output=True, text=True, timeout=22)
            try:
                data = json.loads(p.stdout)
            except ValueError:
                data = {}
            keep = ('http_connect', 'http_code', 'ssl_verify_result', 'time_connect',
                    'time_appconnect', 'time_starttransfer', 'time_total', 'size_download')
            record = {key: data.get(key) for key in keep}
            record.update(attempt=attempt + 1, curl_exit=p.returncode,
                          tls_completed=bool(data.get('time_appconnect', 0)),
                          http_received=bool(data.get('http_code', 0)))
            if url == TARGETS[0] and p.returncode == 0 and body.exists():
                try:
                    record['exit_ip'] = str(ipaddress.ip_address(body.read_text().strip()))
                except ValueError:
                    pass
            records.append(record)
    return dict(target=url, samples=records, tls_successes=sum(r['tls_completed'] for r in records),
                http_responses=sum(r['http_received'] for r in records))


if __name__ == '__main__':
    state = json.loads((network.BASE / 'network.json').read_text())
    network.verify(state)
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        result = list(pool.map(lambda target: probe(state, target), TARGETS))
    print(json.dumps({'targets': result, 'account_login_tested': False}, indent=2))
