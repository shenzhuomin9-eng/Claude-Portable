#!/usr/bin/python3 -I
"""Dedicated in-namespace Firefox for user initiated account login."""
import json
import os
import pathlib
import sys
import urllib.parse

if os.getuid() != 1000 or os.environ.get('CP_NETWORK_NAMESPACE') != os.readlink('/proc/self/ns/net'):
    raise SystemExit('isolated_browser_required')
if len(sys.argv) != 2 or urllib.parse.urlsplit(sys.argv[1]).scheme != 'https':
    raise SystemExit('https_url_required')
proxy = urllib.parse.urlsplit(os.environ['CP_PROXY'])
profile = pathlib.Path.home() / '.mozilla/claude-login'
profile.mkdir(parents=True, mode=0o700, exist_ok=True)
prefs = {'network.proxy.type': 1, 'network.proxy.http': proxy.hostname,
         'network.proxy.http_port': proxy.port, 'network.proxy.ssl': proxy.hostname,
         'network.proxy.ssl_port': proxy.port, 'network.proxy.no_proxies_on': 'localhost,127.0.0.1',
         'network.trr.mode': 5, 'network.dns.disablePrefetch': True,
         'network.prefetch-next': False, 'network.http.http3.enable': False,
         'browser.shell.checkDefaultBrowser': False,
         'security.sandbox.content.level': 0}
location = json.loads(os.environ.get('CP_LOCATION', 'null'))
if location:
    coordinates = {'location': {'lat': location['latitude'], 'lng': location['longitude']},
                   'accuracy': location['accuracy']}
    prefs.update({'geo.provider.network.url': 'data:application/json,' +
                  urllib.parse.quote(json.dumps(coordinates)),
                  'geo.provider.use_geoclue': False, 'geo.provider.use_gpsd': False})
(profile / 'user.js').write_text('\n'.join('user_pref(%s,%s);' % (json.dumps(k), json.dumps(v)) for k, v in prefs.items()))
os.environ['MOZ_DISABLE_CONTENT_SANDBOX'] = '1'
os.environ['MOZ_DISABLE_GMP_SANDBOX'] = '1'
os.environ['MOZ_DISABLE_RDD_SANDBOX'] = '1'
os.environ['MOZ_DISABLE_SOCKET_PROCESS_SANDBOX'] = '1'
os.execv('/usr/bin/firefox', ['firefox', '--no-remote', '--profile', str(profile), sys.argv[1]])
