#!/usr/bin/python3 -I
"""Launch installed official Claude inside the outer Bubblewrap sandbox; never copy an old profile."""
import json
import os
import pathlib
import subprocess
import tempfile
import sys

STATE = pathlib.Path.home() / '.local/state/claude-portable/app'
def stage(name, **extra):
    (STATE / 'launch.json').write_text(json.dumps(dict(stage=name, **extra)))

def failure(error_type, error, traceback):
    stage('python_start_failed', error_type=error_type.__name__)
sys.excepthook = failure

stage('checking_isolation')

if os.getuid() != 1000 or os.environ.get('DISPLAY') != ':90':
    raise SystemExit('private_session_required')
if os.readlink('/proc/self/ns/net') != os.environ['CP_NETWORK_NAMESPACE']:
    stage('namespace_mismatch')
    raise SystemExit('network_namespace_mismatch')
proxy = os.environ['CP_PROXY']
expected = os.environ['CP_EXPECTED_EXIT']
success = False
stage('checking_exit')
for _ in range(5):
    p = subprocess.run(['curl', '--noproxy', '', '--proxy', proxy, '--fail', '--silent',
        '--connect-timeout', '5', '--max-time', '10', 'https://api.ipify.org'], capture_output=True, text=True)
    if p.returncode == 0 and p.stdout.strip() == expected:
        success = True
        break
if not success:
    stage('exit_verification_failed')
    raise SystemExit('expected_exit_not_verified_no_application_started')
binary = pathlib.Path('/usr/bin/claude-desktop').resolve()
stage('checking_binary')
if str(binary) != '/usr/lib/claude-desktop/claude-desktop':
    raise SystemExit('unexpected_claude_binary')
env = dict(os.environ)
for key in list(env):
    if key.startswith(('XPRA_', 'ANTHROPIC_')) or key in ('PYTHONPATH', 'LD_LIBRARY_PATH', 'GI_TYPELIB_PATH'):
        env.pop(key, None)
for key in ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'http_proxy', 'https_proxy', 'all_proxy'):
    env[key] = proxy
env.update(NO_PROXY='localhost,127.0.0.1,::1', no_proxy='localhost,127.0.0.1,::1',
           GTK_IM_MODULE='xim', XMODIFIERS='@im=fcitx', QT_IM_MODULE='fcitx',
           BROWSER='/opt/claude-portable/browser.py', XDG_CURRENT_DESKTOP='GNOME',
           ELECTRON_DISABLE_SANDBOX='1')
tmp = pathlib.Path.home() / '.cache/claude-portable/tmp'
tmp.mkdir(parents=True, mode=0o700, exist_ok=True)
tmp.chmod(0o700)
if __import__('shutil').disk_usage(tmp).free < 512 * 1024 * 1024:
    raise SystemExit('insufficient_temporary_disk_space')
env['TMPDIR'] = str(tmp)

keyrings_dir = pathlib.Path.home() / '.local/share/keyrings'
keyrings_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
default_file = keyrings_dir / 'default'
login_file = keyrings_dir / 'login.keyring'
if not default_file.exists():
    default_file.write_text('login')
    default_file.chmod(0o600)
if not login_file.exists():
    login_file.write_text(
        '[keyring]\nitem-type=0\ndisplay-name=Login keyring\nctime=0\nmtime=0\nlock-on-idle=false\nlock-after=false\n'
    )
    login_file.chmod(0o600)
keyrings_dir.chmod(0o700)

subprocess.Popen(['gnome-keyring-daemon', '--start', '--components=secrets'], env=env,
                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    subprocess.run(['gnome-keyring-daemon', '--unlock'], input=b'\n', env=env,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2)
except Exception:
    pass
subprocess.Popen(['fcitx5', '-D'], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
env['XDG_CONFIG_HOME'] = str(pathlib.Path.home() / '.config/claude-portable')
stage('exec_requested', sandbox_compatibility_flag=True)
os.execve(str(binary), [str(binary), '--no-sandbox', '--password-store=basic', '--proxy-server=' + proxy,
          '--proxy-bypass-list=localhost;127.0.0.1;[::1]', '--disable-dev-shm-usage'], env)
