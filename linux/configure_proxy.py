#!/usr/bin/python3 -I
"""Offline FlClash 0.9.2 profile provisioning. Supports proxy_line (IP:Port:User:Pass), YAML, or JSON."""
import ipaddress
import json
import os
import pathlib
import sys
import tempfile
import urllib.parse

DEFAULT_FLUTTER_CONFIG = {'currentProfileId': 1000000000001, 'hotKeyActions': [], 'appSettingProps': {'locale': None, 'dashboardWidgets': ['currentOutbound', 'outboundMode', 'profiles', 'proxyGroups', 'intranetIp'], 'onlyStatisticsProxy': False, 'showNotificationStopAction': True, 'autoLaunch': False, 'silentLaunch': True, 'autoRun': True, 'openLogs': False, 'closeConnections': True, 'delayTestTimeout': 8000, 'tabAnimation': 'fade', 'floatingNavigationBar': True, 'autoCheckUpdate': False, 'sidebarExpanded': True, 'acceptedDisclaimerVersion': 1, 'minimizeOnExit': True, 'hidden': False, 'developerMode': False, 'restoreStrategy': 'compatible', 'showTrayTitle': True, 'monochromeTrayIcon': True, 'checkCertificate': True, 'userAgents': ['clash-verge/v2.4.2', 'ClashforWindows/0.19.23'], 'filters': [{'label': 'Hong Kong', 'regex': '(?i)🇭🇰|港|(?<![a-z])hk(?![a-z])|hong\\s*kong'}, {'label': 'Taiwan', 'regex': '(?i)🇹🇼|台湾|台灣|台北|新北|彰化|(?<![a-z])tw(?![a-z])|taiwan'}, {'label': 'Japan', 'regex': '(?i)🇯🇵|日本|东京|東京|大阪|埼玉|(?<![a-z])jp(?![a-z])|japan|tokyo|osaka'}, {'label': 'Singapore', 'regex': '(?i)🇸🇬|新加坡|狮城|獅城|(?<![a-z])sg(?![a-z])|singapore'}, {'label': 'United States', 'regex': '(?i)🇺🇸|美国|美國|美西|美东|美東|洛杉矶|圣何塞|西雅图|硅谷|纽约|(?<![a-z])usa?(?![a-z])|united\\s*states'}, {'label': 'South Korea', 'regex': '(?i)🇰🇷|韩国|韓國|首尔|首爾|(?<![a-z])kr(?![a-z])|korea|seoul'}, {'label': 'United Kingdom', 'regex': '(?i)🇬🇧|英国|英國|伦敦|倫敦|(?<![a-z])(uk|gb)(?![a-z])|united\\s*kingdom|britain|london'}, {'label': 'Remaining Traffic', 'regex': '(?i)剩余|剩餘|已用|流量\\s*[:：]|traffic|remaining'}, {'label': 'Expiry Date', 'regex': '(?i)到期|过期|過期|有效期|expir'}, {'label': 'Traffic Reset', 'regex': '(?i)重置|reset'}, {'label': 'Website & Notices', 'regex': '(?i)官网|官網|网址|網址|域名|公告|套餐|客服|群组|群組|频道|頻道|website|telegram|(?<![a-z])tg(?![a-z])'}], 'hideIp': False, 'editorLineWrap': False, 'editorFontSize': 'standard', 'serviceOrder': [], 'disabledServices': [], 'tableColumnWidths': {}}, 'davProps': None, 'networkProps': {'systemProxy': False, 'bypassDomain': ['*zhihu.com', '*zhimg.com', '*jd.com', '100ime-iat-api.xfyun.cn', '*360buyimg.com', 'localhost', '*.local', '127.*', '10.*', '172.16.*', '172.17.*', '172.18.*', '172.19.*', '172.2*', '172.30.*', '172.31.*', '192.168.*'], 'bypassPrivateRoute': True, 'autoSetSystemDns': False, 'appendSystemDns': False, 'authentication': {'enable': False, 'username': '', 'password': ''}}, 'vpnProps': {'enable': False, 'systemProxy': False, 'ipv6': False, 'allowBypass': True, 'dnsHijacking': False, 'accessControlProps': {'enable': False, 'mode': 'rejectSelected', 'acceptList': [], 'rejectList': [], 'sort': 'none', 'isFilterSystemApp': True, 'isFilterNonInternetApp': True}}, 'themeProps': {'primaryColor': 4278221567, 'primaryColors': [4278221567, 4291506400, 4294913365, 4294916156, 4294937896, 4294953984, 4281648985, 4287532691], 'themeMode': 'system', 'colorStyle': 'vivid', 'pureBlack': False, 'sidebarBlur': False, 'liquidGlass': 'none', 'textScale': {'enable': False, 'scale': 1.0}, 'systemFontFamily': None}, 'proxiesStyleProps': {'type': 'list', 'sortType': 'none', 'layout': 'standard', 'iconStyle': 'filled', 'cardType': 'standard', 'hideTimeoutProxies': False}, 'windowGeometry': {'width': 1152.0, 'height': 720.0, 'top': 40.0, 'left': 64.0, 'scale': None}, 'patchClashConfig': {'mixed-port': 17990, 'socks-port': 0, 'port': 0, 'redir-port': 0, 'tproxy-port': 0, 'mode': 'rule', 'allow-lan': False, 'log-level': 'warning', 'ipv6': False, 'find-process-mode': 'off', 'interface-name-mode': 'clear', 'interface-name': '', 'keep-alive-interval': 30, 'keep-alive-idle': 15, 'disable-keep-alive': False, 'routing-mark': 0, 'unified-delay': True, 'tcp-concurrent': True, 'tun': {'enable': False, 'device': 'FlClash', 'stack': 'mips', 'route-address': [], 'mtu': 9000, 'congestion-controller': 'cubic', 'route-exclude-address': []}, 'dns': {'enable': False, 'listen': '', 'listen-routing-mark': 0, 'prefer-h3': False, 'use-hosts': True, 'use-system-hosts': True, 'respect-rules': False, 'ipv6': False, 'ipv6-timeout': 100, 'cache-algorithm': 'lru', 'cache-max-size': 4096, 'default-nameserver': ['114.114.114.114', '223.5.5.5', '8.8.8.8', '1.0.0.1'], 'enhanced-mode': 'redir-host', 'fake-ip-range': '198.18.0.1/16', 'fake-ip-range6': '', 'fake-ip-filter': ['dns.msftnsci.com', 'www.msftnsci.com', 'www.msftconnecttest.com'], 'fake-ip-filter-mode': 'blacklist', 'fake-ip-ttl': 1, 'nameserver-policy': {}, 'nameserver': ['https://doh.pub/dns-query', 'tls://223.5.5.5:853'], 'fallback': [], 'fallback-lazy-query': False, 'proxy-server-nameserver': [], 'proxy-server-nameserver-policy': {}, 'direct-nameserver': [], 'direct-nameserver-follow-policy': False, 'fallback-filter': {'geoip': True, 'geoip-code': '', 'geosite': [], 'ipcidr': [], 'domain': []}}, 'dns-override-keys': [], 'tun-override': {'mtu': 9000, 'congestion-controller': 'cubic', 'strict-route': False, 'route-address': [], 'route-exclude-address': [], 'dns-hijack': ['any:53'], 'udp-timeout': 300, 'disable-icmp-forwarding': False, 'gso': False, 'include-interface': [], 'exclude-interface': [], 'include-uid': [], 'exclude-uid': [], 'exclude-src-port': [], 'exclude-dst-port': []}, 'tun-override-keys': [], 'geox-url': {'mmdb': 'https://github.com/MetaCubeX/meta-rules-dat/releases/download/latest/geoip.metadb', 'asn': 'https://github.com/MetaCubeX/meta-rules-dat/releases/download/latest/GeoLite2-ASN.mmdb', 'geoip': 'https://github.com/MetaCubeX/meta-rules-dat/releases/download/latest/geoip.dat', 'geosite': 'https://github.com/MetaCubeX/meta-rules-dat/releases/download/latest/geosite.dat'}, 'geodata-loader': 'memconservative', 'global-ua': None, 'external-controller': '', 'secret': '', 'hosts': {}, 'geo-auto-update': False, 'geo-update-interval': 24, 'test-url': 'https://www.gstatic.com/generate_204', 'general-override-keys': []}, 'excludeSSIDs': []}

DRIFT_TABLES_SQL = '''
CREATE TABLE IF NOT EXISTS "profiles" ("id" INTEGER NOT NULL, "type" TEXT NOT NULL, "label" TEXT NOT NULL, "current_group_name" TEXT NULL, "url" TEXT NOT NULL, "age_secret_key" TEXT NULL, "last_update_date" INTEGER NULL, "extend_type" TEXT NOT NULL, "script_id" INTEGER NULL, "match_target" TEXT NULL, "auto_update_duration_millis" INTEGER NOT NULL, "subscription_info" TEXT NULL, "auto_update" INTEGER NOT NULL CHECK ("auto_update" IN (0, 1)), "selected_map" TEXT NOT NULL, "unfold_set" TEXT NOT NULL, "order" INTEGER NULL, "overrides" TEXT NULL, PRIMARY KEY ("id"));
CREATE TABLE IF NOT EXISTS "scripts" ("id" INTEGER NOT NULL, "label" TEXT NOT NULL, "last_update_time" INTEGER NOT NULL, "url" TEXT NULL, "order" INTEGER NULL, PRIMARY KEY ("id"));
CREATE TABLE IF NOT EXISTS "rules" ("id" INTEGER NOT NULL, "profile_id" INTEGER NULL REFERENCES profiles (id) ON DELETE CASCADE, "rule_action" TEXT NOT NULL, "content" TEXT NULL, "rule_target" TEXT NULL, "rule_provider" TEXT NULL, "sub_rule" TEXT NULL, "no_resolve" INTEGER NOT NULL DEFAULT 0 CHECK ("no_resolve" IN (0, 1)), "src" INTEGER NOT NULL DEFAULT 0 CHECK ("src" IN (0, 1)), "order" TEXT NULL, PRIMARY KEY ("id"));
CREATE TABLE IF NOT EXISTS "disabled_rules" ("profile_id" INTEGER NOT NULL REFERENCES profiles (id) ON DELETE CASCADE, "rule_id" INTEGER NOT NULL REFERENCES rules (id) ON DELETE CASCADE, PRIMARY KEY ("profile_id", "rule_id"));
CREATE TABLE IF NOT EXISTS "proxy_groups" ("id" INTEGER NOT NULL, "profile_id" INTEGER NOT NULL REFERENCES profiles (id) ON DELETE CASCADE, "name" TEXT NOT NULL, "type" TEXT NOT NULL, "proxies" TEXT NULL, "use" TEXT NULL, "definition" TEXT NOT NULL DEFAULT '{}', "order" TEXT NULL, PRIMARY KEY ("id"));
CREATE TABLE IF NOT EXISTS "icon_records" ("url" TEXT NOT NULL, "last_accessed" INTEGER NOT NULL, PRIMARY KEY ("url"));
CREATE TABLE IF NOT EXISTS "icon_sets" ("id" INTEGER NOT NULL, "name" TEXT NOT NULL, "url" TEXT NOT NULL, "icons" TEXT NOT NULL, "last_update_time" INTEGER NULL, "order" INTEGER NULL, PRIMARY KEY ("id"));
CREATE TABLE IF NOT EXISTS "clash_providers" ("id" INTEGER NOT NULL, "kind" TEXT NOT NULL, "label" TEXT NOT NULL, "url" TEXT NOT NULL, "behavior" TEXT NULL, "format" TEXT NULL, "order" INTEGER NULL, PRIMARY KEY ("id"));
CREATE TABLE IF NOT EXISTS "custom_proxies" ("id" INTEGER NOT NULL, "definition" TEXT NOT NULL, "order" TEXT NULL, "empty_options" TEXT NULL, PRIMARY KEY ("id"));
CREATE TABLE IF NOT EXISTS "proxy_dialers" ("profile_id" INTEGER NOT NULL REFERENCES profiles (id) ON DELETE CASCADE, "proxy_id" INTEGER NOT NULL REFERENCES custom_proxies (id) ON DELETE CASCADE, "target" TEXT NOT NULL, PRIMARY KEY ("profile_id", "proxy_id"));
CREATE TABLE IF NOT EXISTS "ip_qualities" ("ip" TEXT NOT NULL, "quality" TEXT NOT NULL, "checked_at" INTEGER NOT NULL, PRIMARY KEY ("ip"));
CREATE INDEX IF NOT EXISTS idx_rule_target ON rules (rule_target);
CREATE INDEX IF NOT EXISTS idx_rules_profile_order ON rules (profile_id, "order");
CREATE INDEX IF NOT EXISTS idx_proxy_groups_profile_order ON proxy_groups (profile_id, "order");
CREATE INDEX IF NOT EXISTS last_accessed_url ON icon_records (last_accessed, url);
'''
PROFILES_TABLE_SQL = DRIFT_TABLES_SQL


def parse_proxy_line(raw_line):
    """Parse 'IP:Port:User:Pass', 'IP:Port', or 'http(s)/socks5://user:pass@ip:port'."""
    if not isinstance(raw_line, str):
        raise ValueError('invalid_proxy_line')
    lines = [line.strip() for line in raw_line.splitlines()
             if line.strip() and not line.strip().startswith('#')]
    if not lines:
        raise ValueError('empty_proxy_line')
    line = lines[0]
    protocol = 'http'
    tls = False
    if '://' in line:
        parsed = urllib.parse.urlsplit(line)
        scheme = parsed.scheme.lower()
        if scheme in ('http', 'https', 'socks5', 'socks5h'):
            protocol = 'socks5' if scheme.startswith('socks5') else 'http'
            tls = (scheme == 'https')
            server = parsed.hostname or ''
            port = int(parsed.port or 0)
            username = urllib.parse.unquote(parsed.username or '')
            password = urllib.parse.unquote(parsed.password or '')
        else:
            raise ValueError('unsupported_fixed_proxy_protocol')
    else:
        parts = line.split(':')
        if len(parts) == 4:
            server, port_str, username, password = parts
            port = int(port_str)
        elif len(parts) == 2:
            server, port_str = parts
            port = int(port_str)
            username, password = '', ''
        elif len(parts) == 5 and parts[0].lower() in ('http', 'https', 'socks5'):
            proto_raw, server, port_str, username, password = parts
            protocol = 'socks5' if proto_raw.lower() == 'socks5' else 'http'
            tls = (proto_raw.lower() == 'https')
            port = int(port_str)
        else:
            raise ValueError('invalid_proxy_line_format')
    ipaddress.ip_address(server)
    if not 0 < port < 65536:
        raise ValueError('invalid_upstream_port')
    proxy = {'name': 'Fixed-Exit', 'type': protocol, 'server': server, 'port': port}
    if username:
        proxy['username'] = username
    if password:
        proxy['password'] = password
    if protocol == 'http' and tls:
        proxy['tls'] = True
    return proxy


def build_profile(data, core_port=17990, fixed_port=17991):
    if isinstance(data, dict) and data.get('yaml_content'):
        return build_profile_from_yaml(data['yaml_content'], core_port, fixed_port)
    if isinstance(data, dict) and data.get('proxy_line'):
        parsed_proxy = parse_proxy_line(data['proxy_line'])
        data = dict(data, fixed_proxy=parsed_proxy)
    upstream = dict(data['fixed_proxy'])
    if upstream.get('type') not in ('http', 'socks5'):
        raise ValueError('unsupported_fixed_proxy_protocol')
    upstream['name'] = 'Fixed-Exit'
    ipaddress.ip_address(upstream['server'])  # No bootstrap DNS ambiguity in v1.
    if type(upstream.get('port')) is not int or not 0 < upstream['port'] < 65536:
        raise ValueError('invalid_upstream_port')
    if upstream.get('skip-cert-verify'):
        raise ValueError('certificate_verification_required')
    upstream.pop('dialer-proxy', None)
    fronts = data.get('front_proxies', [])
    proxies = [upstream]
    groups = []
    if fronts:
        names = []
        for index, front in enumerate(fronts):
            front = dict(front)
            if front.get('type') not in ('ss', 'trojan', 'vmess', 'vless', 'hysteria2', 'tuic'):
                raise ValueError('encrypted_front_required')
            if front.get('dialer-proxy') or front.get('skip-cert-verify'):
                raise ValueError('invalid_front_chain')
            if front.get('type') in ('vmess', 'vless') and front.get('tls') is not True:
                raise ValueError('tls_required_for_front')
            if front.get('type') == 'ss' and front.get('cipher') in ('none', 'dummy', 'plain', ''):
                raise ValueError('encrypted_cipher_required')
            front['name'] = 'Front-%d' % (index + 1)
            names.append(front['name'])
            proxies.append(front)
        groups.append({'name': 'Front', 'type': 'select', 'proxies': names})
        upstream['dialer-proxy'] = 'Front'
    groups.append({'name': 'Fixed-Only', 'type': 'select', 'proxies': ['Fixed-Exit']})
    return {'mixed-port': core_port, 'bind-address': '127.0.0.1', 'allow-lan': False,
            'mode': 'rule', 'ipv6': False, 'log-level': 'warning',
            'tun': {'enable': False}, 'dns': {'enable': False},
            'listeners': [{'name': 'Claude-Fixed-In', 'type': 'mixed',
                           'listen': '127.0.0.1', 'port': fixed_port, 'proxy': 'Fixed-Exit'}],
            'profile': {'store-selected': True}, 'proxies': proxies,
            'proxy-groups': groups, 'rules': ['MATCH,Fixed-Only']}


def build_profile_from_yaml(yaml_text, core_port=17990, fixed_port=17991):
    import yaml
    if not isinstance(yaml_text, str) or not yaml_text.strip():
        raise ValueError('empty_yaml_profile')
    parsed = yaml.safe_load(yaml_text)
    if not isinstance(parsed, dict):
        # Allow a raw IP:Port:User:Pass text file to be passed to YAML import too!
        try:
            proxy = parse_proxy_line(yaml_text)
            return build_profile({'fixed_proxy': proxy}, core_port, fixed_port)
        except Exception:
            raise ValueError('invalid_yaml_profile') from None
    proxies = parsed.get('proxies')
    if not isinstance(proxies, list) or not proxies:
        raise ValueError('yaml_missing_proxies')
    clean_proxies = []
    for item in proxies:
        if not isinstance(item, dict) or not item.get('name') or not item.get('server'):
            raise ValueError('invalid_proxy_entry')
        entry = dict(item)
        if entry.get('skip-cert-verify') is True:
            raise ValueError('certificate_verification_required')
        if type(entry.get('port')) is not int or not 0 < entry['port'] < 65536:
            raise ValueError('invalid_upstream_port')
        clean_proxies.append(entry)
    first_proxy_name = str(clean_proxies[0]['name'])
    raw_groups = parsed.get('proxy-groups')
    groups = []
    if isinstance(raw_groups, list) and raw_groups:
        for g in raw_groups:
            if not isinstance(g, dict) or not g.get('name') or not isinstance(g.get('proxies'), list):
                raise ValueError('invalid_proxy_group')
            members = [str(m) for m in g['proxies'] if str(m).upper() != 'DIRECT']
            if not members:
                raise ValueError('direct_group_not_allowed')
            group_copy = dict(g)
            group_copy['proxies'] = members
            groups.append(group_copy)
        primary_group = str(groups[0]['name'])
    else:
        primary_group = 'Fixed-Only'
        groups = [{'name': primary_group, 'type': 'select', 'proxies': [first_proxy_name]}]
    raw_rules = parsed.get('rules')
    rules = []
    if isinstance(raw_rules, list) and raw_rules:
        for r in raw_rules:
            rule_str = str(r).strip()
            parts = [p.strip() for p in rule_str.split(',')]
            if any(p.upper() == 'DIRECT' for p in parts):
                raise ValueError('direct_rule_not_allowed')
            rules.append(rule_str)
    if not any(r.upper().startswith('MATCH,') for r in rules):
        rules.append('MATCH,' + primary_group)
    return {
        'mixed-port': core_port,
        'bind-address': '127.0.0.1',
        'allow-lan': False,
        'mode': 'rule',
        'ipv6': False,
        'log-level': 'warning',
        'geoip-update-interval': 0,
        'geodata-mode': False,
        'tun': {'enable': False},
        'dns': {'enable': False},
        'listeners': [{'name': 'Claude-Fixed-In', 'type': 'mixed',
                       'listen': '127.0.0.1', 'port': fixed_port, 'proxy': first_proxy_name}],
        'profile': {'store-selected': True},
        'proxies': clean_proxies,
        'proxy-groups': groups,
        'rules': rules,
    }


def ensure_flclash_storage(base, core_port):
    """Auto-initialize FlClash database, GeoIP assets and preferences if absent, enabling 1-click zero-GUI setup."""
    import shutil
    import sqlite3
    base.mkdir(parents=True, mode=0o700, exist_ok=True)
    base.chmod(0o700)

    # Ensure GeoIP assets
    assets_dir = pathlib.Path('/opt/FlClash/data/flutter_assets/assets/data')
    for name in ('ASN.mmdb', 'GEOIP.dat', 'GEOIP.metadb', 'GEOSITE.dat'):
        src = assets_dir / name
        dst = base / name
        if src.is_file() and not dst.is_file():
            try:
                shutil.copy2(src, dst)
                dst.chmod(0o644)
            except OSError:
                pass

    prefs = base / 'shared_preferences.json'
    database = base / 'database.sqlite'
    with sqlite3.connect(database) as conn:
        conn.executescript(DRIFT_TABLES_SQL)
    database.chmod(0o600)
    if not prefs.is_file():
        cfg = json.loads(json.dumps(DEFAULT_FLUTTER_CONFIG))
        cfg['patchClashConfig']['mixed-port'] = core_port
        raw = {'flutter.config': json.dumps(cfg), 'flutter.version': 1, 'flutter.upgradeVersion': 4}
        prefs.write_text(json.dumps(raw))
        prefs.chmod(0o600)
    else:
        try:
            raw = json.loads(prefs.read_text())
            changed = False
            if not isinstance(raw.get('flutter.version'), int):
                raw['flutter.version'] = 1
                changed = True
            if not isinstance(raw.get('flutter.upgradeVersion'), int):
                raw['flutter.upgradeVersion'] = 4
                changed = True
            if changed:
                prefs.write_text(json.dumps(raw))
                prefs.chmod(0o600)
        except Exception:
            pass


def configure(data):
    import sqlite3
    import yaml
    if os.getuid() == 0:
        raise PermissionError('normal_instance_user_required')
    for proc in pathlib.Path('/proc').iterdir():
        if not proc.name.isdigit():
            continue
        try:
            if proc.stat().st_uid == os.getuid() and os.readlink(proc / 'exe') in (
                    '/opt/FlClash/FlClash', '/opt/FlClash/FlClashCore'):
                raise RuntimeError('close_instance_flclash_before_offline_configuration')
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            pass
    topology = json.loads(pathlib.Path('/etc/claude-portable/network.json').read_text())
    profile = build_profile(data, topology['core_port'], topology['fixed_port'])
    base = pathlib.Path.home() / '.local/share/com.follow.clash'
    ensure_flclash_storage(base, topology['core_port'])
    prefs = base / 'shared_preferences.json'
    database = base / 'database.sqlite'
    parent = base / 'profiles'
    parent.mkdir(mode=0o700, exist_ok=True)
    parent.chmod(0o700)
    target = parent / '1000000000001.yaml'
    overwrite = bool(data.get('overwrite') or data.get('yaml_content') or data.get('proxy_line'))
    if target.exists() and not overwrite:
        raise RuntimeError('profile_already_provisioned_use_flclash_to_edit')
    target.write_text(yaml.safe_dump(profile, allow_unicode=True, sort_keys=False))
    target.chmod(0o600)

    # Pre-render merged config.yaml so FlClashCore has direct ready-to-use startup config
    merged_cfg = dict(profile)
    merged_cfg['mixed-port'] = topology['core_port']
    (base / 'config.yaml').write_text(yaml.safe_dump(merged_cfg, allow_unicode=True, sort_keys=False))
    (base / 'config.yaml').chmod(0o644)

    selected_map = {}
    for group in profile.get('proxy-groups', []):
        if group.get('name') and group.get('proxies'):
            selected_map[group['name']] = group['proxies'][0]
    label = str(data.get('label') or 'Claude fixed exit')[:64]
    with sqlite3.connect(database) as conn:
        conn.executescript(DRIFT_TABLES_SQL)
        conn.execute('PRAGMA user_version = 21')
        conn.execute(
            'INSERT OR REPLACE INTO profiles '
            '(id,type,label,url,extend_type,auto_update_duration_millis,auto_update,selected_map,unfold_set,"order") '
            'VALUES (?,?,?,?,?,?,?,?,?,?)',
            (1000000000001, 'file', label, '', 'standard', 0, 0,
             json.dumps(selected_map), '[]', 0)
        )
        conn.commit()
    raw = json.loads(prefs.read_text())
    config = json.loads(raw.get('flutter.config', json.dumps(DEFAULT_FLUTTER_CONFIG)))
    config['currentProfileId'] = 1000000000001
    config['hotKeyActions'] = []
    config.setdefault('networkProps', {}).update(systemProxy=False, autoSetSystemDns=False)
    config.setdefault('vpnProps', {}).update(enable=False, systemProxy=False)
    config.setdefault('appSettingProps', {}).update(
        autoRun=True,
        silentLaunch=True,
        minimizeOnExit=True,
        acceptedDisclaimerVersion=1,
        autoCheckUpdate=False,
        openLogs=False,
        dashboardWidgets=['outboundMode', 'profiles', 'proxyGroups', 'intranetIp'],
    )
    config.setdefault('patchClashConfig', {}).update({
        'mixed-port': topology['core_port'],
        'allow-lan': False,
        'ipv6': False,
        'mode': 'rule',
        'log-level': 'warning',
    })
    raw['flutter.config'] = json.dumps(config)
    if not isinstance(raw.get('flutter.version'), int):
        raw['flutter.version'] = 1
    if not isinstance(raw.get('flutter.upgradeVersion'), int):
        raw['flutter.upgradeVersion'] = 4
    fd, temporary = tempfile.mkstemp(dir=base, prefix='.prefs-')
    with os.fdopen(fd, 'w') as stream:
        json.dump(raw, stream)
    os.chmod(temporary, 0o600)
    os.replace(temporary, prefs)
    database.chmod(0o600)
    mode = ('proxy-line' if data.get('proxy_line') else
            'yaml-import' if data.get('yaml_content') else
            'double-hop' if data.get('front_proxies') else 'single-hop')
    print(json.dumps({'profile_created': True, 'mode': mode,
                      'credentials_printed': False, 'disclaimer_accepted_by_script': False}))


if __name__ == '__main__':
    try:
        configure(json.load(sys.stdin))
    except Exception as error:
        print(json.dumps({'configured': False, 'error_type': type(error).__name__,
                          'reason': str(error)[:120]}), file=sys.stderr)
        raise SystemExit(1)
