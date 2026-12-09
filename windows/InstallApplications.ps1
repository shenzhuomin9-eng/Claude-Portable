param([Parameter(Mandatory=$true)][string]$Name)
$ErrorActionPreference='Stop'
if($Name -notmatch '^Claude-Portable(-[A-Za-z0-9-]+)?$'){throw 'Invalid instance name'}
& (Join-Path $PSScriptRoot 'Runner.ps1') -Command start -Name $Name -Background
if($LASTEXITCODE){throw 'Background initialization failed'}
& wsl.exe -d $Name -u root --exec python3 -I /opt/claude-portable/wait_proxy.py
if($LASTEXITCODE){throw 'Owned fixed-egress proxy is not ready'}
$py='import json;print(json.load(open("/etc/claude-portable/network.json"))["fixed_port"])'
$pyB64=[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($py))
$port=& wsl.exe -d $Name -u root --exec python3 -I -c "import base64;exec(base64.b64decode('$pyB64'))"
if($LASTEXITCODE -or ($port -join '').Trim() -notmatch '^\d{4,5}$'){throw 'Invalid proxy topology'}
$proxy='http://127.0.0.1:'+($port -join '').Trim()
& wsl.exe -d $Name -u root --exec env ('https_proxy='+$proxy) bash /opt/claude-portable/install-apps.sh
if($LASTEXITCODE){throw 'Signed application installation incomplete; no application was launched'}
