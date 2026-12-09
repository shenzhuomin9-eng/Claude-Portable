#!/usr/bin/python3 -I
"""Create only this instance's isolated network. Never flush host firewall rules."""
try:
    import fcntl
    import grp
except ImportError:
    fcntl = None
    grp = None
import hashlib
import ipaddress
import json
import os
import pathlib
import re
import socket
import subprocess
import sys
import uuid

BASE = pathlib.Path('/var/lib/claude-portable')


def ensure_host_user_guard(state):
    """Migrate our legacy shared rules without installing host-wide UID filters."""
    try:
        grp.getgrnam('cp-proxy')
    except KeyError:
        subprocess.run(['groupadd', '-r', 'cp-proxy'], check=False, capture_output=True)
    gid = grp.getgrnam('cp-proxy').gr_gid
    host_rules = '''table inet claude_portable_host
flush table inet claude_portable_host
table inet claude_portable_host {
 chain output {
  type filter hook output priority 0; policy accept;
  meta skuid 1000 meta skgid %d accept
  meta skuid 1000 oifname "lo" ip daddr 127.0.0.0/8 accept
  meta skuid 1000 oifname "lo" ip6 daddr ::1 accept
  meta skuid 1000 ip daddr %s accept
  meta skuid 1000 ct state established,related accept
  meta skuid 1000 counter reject with icmpx type admin-prohibited
 }
}
''' % (gid, state['subnet'])
    # Application traffic is contained by the instance's private network namespace.
    # Remove only an exact legacy table created by this version of our own code.
    previous = subprocess.run(['nft', '-s', 'list', 'table', 'inet', 'claude_portable_host'],
                              capture_output=True, text=True)
    if previous.returncode == 0:
        canonical = lambda value: re.sub(r'\s+', ' ', value).strip().replace(
            'priority 0;', 'priority filter;').replace('with icmpx type ', 'with icmpx ')
        expected = host_rules[host_rules.index('table inet claude_portable_host {'):]
        if canonical(previous.stdout) != canonical(expected):
            raise RuntimeError('legacy_host_rules_require_review')
        run(['nft', 'delete', 'table', 'inet', 'claude_portable_host'])
    profile_script = pathlib.Path('/etc/profile.d/claude-portable-proxy.sh')
    proxy_url = 'http://127.0.0.1:%d' % state.get('core_port', state['proxy_port'])
    profile_script.write_text(
        'export HTTP_PROXY="%s"\n'
        'export HTTPS_PROXY="%s"\n'
        'export ALL_PROXY="%s"\n'
        'export http_proxy="%s"\n'
        'export https_proxy="%s"\n'
        'export all_proxy="%s"\n'
        'export NO_PROXY="localhost,127.0.0.1,::1"\n'
        'export no_proxy="localhost,127.0.0.1,::1"\n' % ((proxy_url,) * 6)
    )
    profile_script.chmod(0o644)


def publish(state):
    # Non-secret topology only; proxy credentials are never published here.
    public = pathlib.Path('/etc/claude-portable')
    public.mkdir(mode=0o755, exist_ok=True)
    target = public / 'network.json'
    temporary = public / 'network.new'
    temporary.write_text(json.dumps(state))
    temporary.chmod(0o644)
    temporary.replace(target)
    ensure_host_user_guard(state)
    return state


def available_core_ports():
    # WSL distributions may share host networking. Never assume loopback ports are free.
    for port in range(17990, 18770, 2):
        leases = []
        try:
            for value in (port, port + 1):
                lease = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                leases.append(lease)
                lease.bind(('127.0.0.1', value))
            return port, port + 1
        except OSError:
            continue
        finally:
            for lease in leases:
                lease.close()
    raise RuntimeError('no_available_core_ports')


def verify(state):
    prefix = ['ip', 'netns', 'exec', state['namespace']]
    actual = run(prefix + ['nft', '-s', 'list', 'table', 'inet', 'claude_portable'])
    expected = '''table inet claude_portable {
 chain output {
 type filter hook output priority filter; policy drop;
 oifname "lo" ip daddr 127.0.0.0/8 accept
 ct state established,related accept
 ip daddr %s tcp dport %d accept
 counter reject with icmpx admin-prohibited
 }
 chain input {
 type filter hook input priority filter; policy drop;
 iifname "lo" ip saddr 127.0.0.0/8 accept
 ct state established,related accept
 }
}''' % (state['proxy_address'], state['proxy_port'])
    normalize = lambda value: re.sub(r'\s+', ' ', value).strip()
    if normalize(actual) != normalize(expected):
        raise RuntimeError('namespace_firewall_modified_refusing_launch')
    # An extra routing table or policy rule must not silently expand access.
    routes = json.loads(run(prefix + ['ip', '-j', 'route', 'show', 'table', 'all']))
    for route in routes:
        if route.get('dev') not in ('lo', state['app_interface']):
            raise RuntimeError('unexpected_namespace_interface')
        if route.get('dst') == 'default' or route.get('gateway'):
            raise RuntimeError('unexpected_namespace_gateway')
    link = json.loads(run(['ip', '-j', 'link', 'show', state['host_interface']]))[0]
    if link.get('ifalias') != state['instance']:
        raise RuntimeError('interface_ownership_mismatch')
    return state


def run(argv, **kw):
    return subprocess.run(argv, check=True, capture_output=True, text=True, **kw).stdout


def ensure():
    if os.geteuid() != 0:
        raise PermissionError('root_required')
    BASE.mkdir(mode=0o755, exist_ok=True)
    with (BASE / 'network.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        file = BASE / 'network.json'
        if file.exists():
            state = json.loads(file.read_text())
            state.setdefault('core_port', state['proxy_port'])
            state.setdefault('fixed_port', state['proxy_port'] + 1)
            # Reuse only an explicitly owned namespace and both marked interfaces.
            if pathlib.Path('/run/netns', state['namespace']).exists():
                for interface in (state['host_interface'],):
                    link = json.loads(run(['ip', '-j', 'link', 'show', interface]))[0]
                    if link.get('ifalias') != state['instance']:
                        raise RuntimeError('interface_ownership_mismatch')
                file.write_text(json.dumps(state, indent=2))
                return publish(verify(state))
            # WSL may discard named namespaces when its VM stops but keep this
            # instance's host-side veth. Recreate it only after proving ownership.
            stale_link = subprocess.run(['ip', '-j', 'link', 'show', state['host_interface']],
                                        capture_output=True, text=True)
            if stale_link.returncode == 0:
                links = json.loads(stale_link.stdout)
                if len(links) != 1 or links[0].get('ifalias') != state['instance']:
                    raise RuntimeError('stale_interface_ownership_mismatch')
                run(['ip', 'link', 'delete', state['host_interface']])
            file.write_text(json.dumps(state, indent=2))
            file.chmod(0o600)
        else:
            identity = str(uuid.uuid4())
            suffix = hashlib.sha256(identity.encode()).hexdigest()[:8]
            state = dict(schema=1, instance=identity, namespace='cp-' + suffix,
                         host_interface='cp' + suffix + 'h', app_interface='cp' + suffix + 'a',
                         proxy_port=17990)
            state['core_port'], state['fixed_port'] = available_core_ports()
            routes = json.loads(run(['ip', '-j', '-4', 'route', 'show', 'table', 'all']))
            occupied = [ipaddress.ip_network(r['dst'], strict=False) for r in routes
                        if r.get('dst') and r['dst'] != 'default']
            for index in range(1, 255):
                subnet = ipaddress.ip_network('10.231.%d.0/30' % index)
                if not any(subnet.overlaps(x) for x in occupied):
                    state.update(subnet=str(subnet), proxy_address=str(subnet[1]), app_address=str(subnet[2]))
                    break
            else:
                raise RuntimeError('no_unused_private_subnet')
            file.write_text(json.dumps(state, indent=2))
            file.chmod(0o600)
        namespace = state['namespace']
        if pathlib.Path('/run/netns', namespace).exists():
            raise RuntimeError('partial_namespace_state_requires_review')
        run(['ip', 'netns', 'add', namespace])
        try:
            run(['ip', 'link', 'add', state['host_interface'], 'type', 'veth', 'peer', 'name', state['app_interface']])
            run(['ip', 'link', 'set', state['host_interface'], 'alias', state['instance']])
            run(['ip', 'link', 'set', state['app_interface'], 'netns', namespace])
            run(['ip', 'addr', 'add', state['proxy_address'] + '/30', 'dev', state['host_interface']])
            run(['ip', 'link', 'set', state['host_interface'], 'up'])
            prefix = ['ip', 'netns', 'exec', namespace]
            run(prefix + ['ip', 'addr', 'add', state['app_address'] + '/30', 'dev', state['app_interface']])
            run(prefix + ['ip', 'link', 'set', state['app_interface'], 'up'])
            run(prefix + ['ip', 'link', 'set', 'lo', 'up'])
            rules = '''table inet claude_portable {
 chain output {
  type filter hook output priority 0; policy drop;
  oifname "lo" ip daddr 127.0.0.0/8 accept
  ct state established,related accept
  ip daddr %s tcp dport %d accept
  counter reject with icmpx type admin-prohibited
 }
 chain input {
  type filter hook input priority 0; policy drop;
  iifname "lo" ip saddr 127.0.0.0/8 accept
  ct state established,related accept
 }
}
''' % (state['proxy_address'], state['proxy_port'])
            run(prefix + ['nft', '-f', '-'], input=rules)
            # No default route, NAT, host forwarding, or host-wide rule changes.
        except Exception:
            # Only artifacts created by this transaction may be removed.
            subprocess.run(['ip', 'link', 'delete', state['host_interface']], capture_output=True)
            subprocess.run(['ip', 'netns', 'delete', namespace], capture_output=True)
            raise
        return publish(verify(state))


if __name__ == '__main__':
    if sys.argv[1:] != ['ensure']:
        raise SystemExit('only ensure is supported')
    print(json.dumps(ensure()))
